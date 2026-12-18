"""Solve the per-layer decode-window allocation offline, from an LES trace.

`LLAMA_MOE_LAYER_WINDOWS="il:w,..."` (src/llama-model.cpp:2311) lets every routed
layer carry its own decode-cache width. Widths are clamped to [top_k, 1024] and the
runtime window of a layer is `w + K` (K = prefetch depth). Total base capacity is the
*sum* over layers (moe_layer_windows_total), so a fixed budget can be redistributed
instead of being spread evenly.

This script answers: given the same total slot budget as a uniform `cap`, which
per-layer split maximises hits, and how much is left on the table?

    python optimize_windows.py trace1 [trace2 ...] --budget 864 --k 16 \
        --bytes-per-layer-json bytes_per_expert.json --json out.json

Model: multi-choice knapsack. Each layer picks one width from `cands`; the objective
is summed hits over all layers (steady state, first `--warmup` steps dropped), the
constraint is sum(width) <= budget. DP over (layer, spent). 27 layers x 864 slots x
~30 candidates is trivial.

The reported `LAYER_WINDOWS` string is what to feed the runtime; `bank` is the
per-layer slot count the runtime needs, which must cover the widest layer plus K.
"""
import argparse
import json
import sys
from collections import defaultdict

sys.path.insert(0, __file__.rsplit("\\", 1)[0])
from analyze_trace import parse, lru_hits  # noqa: E402


def load_traces(paths, warmup):
    """Merge several traces: layer -> [(ids, is_steady)] plus the total step count."""
    seq = defaultdict(list)
    total_steps = 0
    for p in paths:
        decode, _prefill = parse(p)
        if not decode:
            continue
        last = 1 << 30
        step = -1
        for _s, layer, used, _pred in decode:
            if layer <= last:
                step += 1
            last = layer
            seq[layer].append((used, step >= warmup))
        total_steps += step + 1
    return seq, total_steps


def layer_curves(seq, cands, warmup):
    """layer -> {cap: (hits, total)} replaying only the post-warmup steps."""
    out = {}
    for layer, records in seq.items():
        ids_all = [r[0] for r in records]
        ids_ss = [r[0] for r in records if r[1]]
        if not ids_ss:
            ids_ss = ids_all
        # warm the LRU on the discarded prefix so steady state starts realistically
        warm = []
        for ids in ids_all[:len(ids_all) - len(ids_ss)]:
            for e in ids:
                if e not in warm:
                    warm.append(e)
        curve = {}
        for cap in cands:
            h, t = lru_hits(ids_ss, cap, warm[:cap])
            curve[cap] = (h, t)
        out[layer] = curve
    return out


def solve(curves, layers, cands, budget):
    """DP: max total hits with sum(cap) <= budget, cap >= min(cap)."""
    n = len(layers)
    NEG = -1
    # dp[i][b] = best hits using first i layers with budget b
    dp = [[NEG] * (budget + 1) for _ in range(n + 1)]
    choice = [[0] * (budget + 1) for _ in range(n)]
    dp[0][0] = 0
    for i, layer in enumerate(layers):
        curve = curves[layer]
        rows = dp[i]
        nxt = dp[i + 1]
        ch = choice[i]
        for b in range(budget + 1):
            cur = rows[b]
            if cur < 0:
                continue
            for cap in cands:
                nb = b + cap
                if nb > budget:
                    break
                val = cur + curve[cap][0]
                if val > nxt[nb]:
                    nxt[nb] = val
                    ch[nb] = cap
    best_b = max(range(budget + 1), key=lambda b: dp[n][b])
    # walk back
    alloc = {}
    b = best_b
    for i in range(n - 1, -1, -1):
        cap = choice[i][b]
        alloc[layers[i]] = cap
        b -= cap
    return alloc, dp[n][best_b], best_b


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("traces", nargs="+")
    ap.add_argument("--budget", type=int, default=864,
                    help="total base slots across layers (uniform cap * n_layers)")
    ap.add_argument("--k", type=int, default=16, help="prefetch depth (window = w + K)")
    ap.add_argument("--warmup", type=int, default=4)
    ap.add_argument("--min-cap", type=int, default=16)
    ap.add_argument("--max-cap", type=int, default=128)
    ap.add_argument("--step", type=int, default=4)
    ap.add_argument("--layer-offset", type=int, default=-1,
                    help="ordinal = model_layer + offset (layer 0 is dense)")
    ap.add_argument("--bytes-per-layer-json", default="")
    ap.add_argument("--eval-traces", nargs="*", default=[],
                    help="held-out traces: score the train-fitted alloc there instead")
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    seq, steps = load_traces(args.traces, args.warmup)
    layers = sorted(seq)
    if not layers:
        sys.exit("no decode records")

    cands = list(range(args.min_cap, args.max_cap + 1, args.step))
    if cands[-1] != args.max_cap:
        cands.append(args.max_cap)

    curves = layer_curves(seq, cands, args.warmup)

    layer_bytes = {}
    if args.bytes_per_layer_json:
        raw = json.load(open(args.bytes_per_layer_json, encoding="utf-8"))
        src = raw.get("bytes_per_expert_per_layer", raw)
        layer_bytes = {int(k): float(v) for k, v in src.items() if str(k).isdigit()}

    uniform = args.budget // len(layers)
    u_hits = sum(curves[l][min(uniform, args.max_cap)][0] for l in layers)
    u_tot = sum(curves[l][min(uniform, args.max_cap)][1] for l in layers)
    alloc, best, spent = solve(curves, layers, cands, args.budget)
    o_hits = sum(curves[l][alloc[l]][0] for l in layers)

    print("trace      : %s" % ", ".join(args.traces))
    print("steps      : %d decode steps x %d layers, warmup dropped = %d" %
          (steps, len(layers), args.warmup))
    print("budget     : %d slots (uniform cap = %d)" % (args.budget, uniform))
    print("\n%-8s %8s %8s %10s %12s" % ("layer", "uniform", "optimal", "delta", "miss/step"))
    for l in layers:
        u = curves[l][min(uniform, args.max_cap)]
        o = curves[l][alloc[l]]
        print("%-8d %8.1f%% %8.1f%% %9.1fpt %12.1f" % (
            l, 100 * u[0] / u[1], 100 * o[0] / o[1],
            100 * (o[0] / o[1] - u[0] / u[1]) if u[1] else 0.0,
            (o[1] - o[0]) / max(steps - args.warmup, 1)))
    print("\noverall uniform : %.2f%%" % (100 * u_hits / u_tot))
    print("overall optimal : %.2f%%  (+%.2f pt, spent %d/%d slots)" % (
        100 * o_hits / u_tot, 100 * (o_hits - u_hits) / u_tot, spent, args.budget))

    windows = ",".join("%d:%d" % (l + args.layer_offset, alloc[l]) for l in layers)
    widest = max(alloc.values())
    print("\nLLAMA_MOE_LAYER_WINDOWS=%s" % windows)
    print("bank needed = widest layer %d + K %d = %d" % (widest, args.k, widest + args.k))

    if args.eval_traces:
        # Held-out check: an allocation fitted on one prompt's routing may simply be
        # overfitting. Replay it against a trace it never saw.
        eseq, esteps = load_traces(args.eval_traces, args.warmup)
        ecurves = layer_curves(eseq, cands, args.warmup)
        shared = [l for l in layers if l in ecurves]
        eu = eo = et = 0
        for l in shared:
            u = ecurves[l][min(uniform, args.max_cap)]
            o = ecurves[l][min(alloc[l], args.max_cap)]
            eu += u[0]
            eo += o[0]
            et += u[1]
        print("\nheld-out   : %s (%d steps)" % (", ".join(args.eval_traces), esteps))
        print("uniform     : %.2f%%" % (100 * eu / et))
        print("train-fitted: %.2f%%  (%+.2f pt on unseen routing)" %
              (100 * eo / et, 100 * (eo - eu) / et))
        uniform_eval = {"uniform": eu / et, "fitted": eo / et, "layers": len(shared)}

    out = {
        "traces": args.traces, "steps": steps, "layers": len(layers),
        "budget": args.budget, "uniform_cap": uniform, "warmup": args.warmup,
        "uniform_hit": u_hits / u_tot, "optimal_hit": o_hits / u_tot,
        "alloc": {str(l): alloc[l] for l in layers},
        "windows_env": windows, "bank": widest + args.k,
        "per_layer": {str(l): {"uniform": curves[l][min(uniform, args.max_cap)][0] /
                               curves[l][min(uniform, args.max_cap)][1],
                               "optimal": curves[l][alloc[l]][0] / curves[l][alloc[l]][1],
                               "cap": alloc[l]} for l in layers},
    }
    if args.json:
        if args.eval_traces:
            out["held_out"] = uniform_eval
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(out, f, indent=2)
        print("json -> %s" % args.json)


if __name__ == "__main__":
    main()
