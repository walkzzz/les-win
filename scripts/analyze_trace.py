"""Offline analysis of an LES expert-access trace (LLAMA_MOE_SWEEP dump).

Trace format, one line per record (src/llama-moe-slot.cpp, sweep_write):

    L<layer> E:<experts the step actually used> P:<experts layer-1 predicted for it>
    P<layer> E:<experts of the LAST prefill token>          # prefill seeds, optional

Decode records appear in graph order, so one new step starts whenever the layer index
does not increase. Everything here is pure replay: no model, no disk, CPU only.

    python analyze_trace.py sweep.txt [--bytes-per-expert N] [--json out.json]

Reports:
  1. basic shape (steps, layers, accesses per layer)
  2. routing skew per layer  (top-16 mass, distinct experts touched / n_expert)
  3. per-layer LRU hit-rate sweep -> the cache-size vs hit-rate curve
  4. lookahead prediction quality (set recall / precision of P: against E:)
  5. reuse-distance histogram -> how far apart a layer's reuses are in steps
  6. read-traffic model: MiB per decoded token at each capacity
"""
import argparse
import json
import os
import re
import sys
from collections import Counter, defaultdict

RE_DECODE = re.compile(r"^L(\d+) E:([\d,]*) P:([\d,]*)$")
RE_PREFILL = re.compile(r"^P(\d+) E:([\d,]*)$")


def ids_of(s):
    return [int(x) for x in s.split(",") if x]


def parse(path):
    decode = []          # [(step, layer, [ids])]
    prefill = []         # [(layer, [ids])]
    step = -1
    last_layer = 1 << 30
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            m = RE_DECODE.match(line)
            if m:
                layer = int(m.group(1))
                if layer <= last_layer:
                    step += 1
                last_layer = layer
                decode.append((step, layer, ids_of(m.group(2)), ids_of(m.group(3))))
                continue
            m = RE_PREFILL.match(line)
            if m:
                prefill.append((int(m.group(1)), ids_of(m.group(2))))
    return decode, prefill


def lru_hits(seq_by_layer, cap, lru=None):
    """Replay one layer's access sequence through an LRU of `cap` entries.

    `lru` (most recent last) lets a caller start warm, e.g. from a prefill seed.
    """
    lru = [] if lru is None else list(lru)
    hits = 0
    total = 0
    for ids in seq_by_layer:
        for e in ids:
            total += 1
            if e in lru:
                hits += 1
                lru.remove(e)
                lru.append(e)
            else:
                if len(lru) >= cap:
                    lru.pop(0)
                lru.append(e)
    return hits, total


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trace")
    ap.add_argument("--bytes-per-expert", type=float, default=0.0,
                    help="one expert's gate+up+down bytes, for the traffic model")
    ap.add_argument("--bytes-per-layer-json", default="",
                    help="optional JSON {layer: bytes_per_expert} from inspect_gguf.py")
    ap.add_argument("--json", default="")
    ap.add_argument("--caps", default="8,12,16,24,32,40,48,64,80,96,128")
    ap.add_argument("--warmup", type=int, default=4,
                    help="drop the first N decode steps when reporting steady-state hit rate")
    args = ap.parse_args()

    layer_bytes = {}
    if args.bytes_per_layer_json:
        raw = json.load(open(args.bytes_per_layer_json, encoding="utf-8"))
        src = raw.get("bytes_per_expert_per_layer", raw)
        layer_bytes = {int(k): float(v) for k, v in src.items() if str(k).isdigit()}
    bpe = args.bytes_per_expert or (sum(layer_bytes.values()) / len(layer_bytes) if layer_bytes else 0.0)

    decode, prefill = parse(args.trace)
    if not decode:
        sys.exit("no decode records in %s" % args.trace)

    steps = max(d[0] for d in decode) + 1
    layers = sorted({d[1] for d in decode})
    n_expert = max(max(d[2]) for d in decode) + 1

    seq = defaultdict(list)                  # layer -> [ids] per step
    per_step_layers = defaultdict(set)
    for s, layer, used, pred in decode:
        seq[layer].append(used)
        per_step_layers[s].add(layer)

    print("trace      : %s" % args.trace)
    print("decode     : %d records / %d steps x %d layers, n_expert=%d" %
          (len(decode), steps, len(layers), n_expert))
    print("prefill    : %d seed records" % len(prefill))
    per_layer_used = [len(used) for _, _, used, _ in decode]
    print("top-k seen : min=%d max=%d avg=%.2f" %
          (min(per_layer_used), max(per_layer_used), sum(per_layer_used) / len(per_layer_used)))

    # ── 2. routing skew ────────────────────────────────────────────────────────
    print("\n[1] routing skew per layer")
    print("  layer  distinct/total   top16 mass   entropy(bits)")
    skew_rows = []
    for layer in layers[:6] + layers[-2:]:
        c = Counter()
        for used in seq[layer]:
            c.update(used)
        n = sum(c.values())
        top = sum(v for _, v in c.most_common(16)) / n
        import math
        ent = -sum((v / n) * math.log2(v / n) for v in c.values())
        skew_rows.append({"layer": layer, "distinct": len(c), "total": n,
                          "top16_mass": top, "entropy": ent})
        print("  %5d  %6d/%-6d   %8.1f%%   %10.2f" % (layer, len(c), n_expert, 100 * top, ent))

    # ── 3. LRU sweep ───────────────────────────────────────────────────────────
    caps = [int(x) for x in args.caps.split(",")]
    print("\n[2] per-layer LRU hit rate (uniform capacity, replay of %d steps)" % steps)
    print("   cap   hit%%   steady%%   miss(experts)/step   MiB/token")
    sweep_rows = []
    n_layers = len(layers)
    for cap in caps:
        h = t = 0
        misses_b = 0.0
        sh = st = 0
        for layer in layers:
            hh, tt = lru_hits(seq[layer], cap)
            h += hh
            t += tt
            lb = layer_bytes.get(layer, bpe)
            misses_b += (tt - hh) * lb
            # 冷启动会压低下限：稳态（丢掉前 warmup 步）才可比运行时的 [les] 命中率
            if args.warmup and len(seq[layer]) > args.warmup:
                lru = []
                for ids in seq[layer][:args.warmup]:
                    for e in ids:
                        if e not in lru:
                            lru.append(e)
                        if len(lru) > cap:
                            lru.pop(0)
                hh2, tt2 = lru_hits(seq[layer][args.warmup:], cap, lru)
                sh += hh2
                st += tt2
        hit = h / t if t else 0.0
        steady = sh / st if st else 0.0
        miss_per_step = (t - h) / steps
        mib = (misses_b / steps / 2**20) if (layer_bytes or bpe) else 0.0
        sweep_rows.append({"cap": cap, "hit": hit, "steady_hit": steady,
                           "miss_per_step": miss_per_step, "mib_per_token": mib})
        print("  %4d  %6.2f%%  %6.2f%%   %16.1f   %12.2f" % (cap, 100 * hit, 100 * steady,
                                                             miss_per_step, mib))

    # marginal value of one more slot per layer
    print("  marginal hit gain per +8 slots:")
    prev = None
    for row in sweep_rows:
        if prev is not None and row["cap"] == prev["cap"] + 8:
            print("    %3d -> %3d : +%.2f pt" % (prev["cap"], row["cap"], 100 * (row["hit"] - prev["hit"])))
        prev = row

    # ── 4. lookahead prediction quality ────────────────────────────────────────
    print("\n[3] lookahead prediction (P: from the previous layer's router)")
    per_layer_pred = defaultdict(lambda: [0, 0, 0])   # hits, |E|, |P|
    for s, layer, used, pred in decode:
        if not pred:
            continue
        su, sp = set(used), set(pred)
        r = per_layer_pred[layer]
        r[0] += len(su & sp)
        r[1] += len(su)
        r[2] += len(sp)
    th = sum(v[0] for v in per_layer_pred.values())
    te = sum(v[1] for v in per_layer_pred.values())
    tp = sum(v[2] for v in per_layer_pred.values())
    print("  overall   recall=%.1f%%  precision=%.1f%%  (predicted %d ids, of which %d useful)" %
          (100 * th / te if te else 0, 100 * th / tp if tp else 0, tp, th))
    print("  layers with no prediction: %s" % sorted(set(layers) - set(per_layer_pred)))

    # ── 5. reuse distance ──────────────────────────────────────────────────────
    print("\n[4] reuse distance (in decode steps, per layer+expert)")
    last_seen = {}
    dist_hist = Counter()
    for s, layer, used, _p in decode:
        for e in used:
            k = (layer, e)
            if k in last_seen:
                d = s - last_seen[k]
                dist_hist[min(d, 64)] += 1
            last_seen[k] = s
    total_reuse = sum(dist_hist.values())
    within = 0
    print("  distance<=  1 step : %6.1f%%" % (100 * dist_hist.get(1, 0) / total_reuse if total_reuse else 0))
    for d in (2, 4, 8, 16, 32, 64):
        within = sum(v for k, v in dist_hist.items() if k <= d)
        print("  distance<=%3d steps: %6.1f%%  (cumulative)" %
              (d, 100 * within / total_reuse if total_reuse else 0))

    out = {
        "trace": os.path.abspath(args.trace),
        "steps": steps, "layers": len(layers), "n_expert": n_expert,
        "records": len(decode), "prefill_records": len(prefill),
        "bytes_per_expert": bpe, "layer_bytes": {str(k): v for k, v in sorted(layer_bytes.items())},
        "skew": skew_rows,
        "lru_sweep": sweep_rows,
        "prediction": {"recall": th / te if te else 0, "precision": th / tp if tp else 0},
        "reuse": {str(k): v for k, v in sorted(dist_hist.items())},
    }
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        print("\njson -> %s" % args.json)


if __name__ == "__main__":
    main()
