"""Baseline matrix for the LES runtime: resident vs streamed, per-capacity, prefetch on/off.

Every run is one llama-cli process. Three kinds of numbers come back:

  * decode speed   - the CLI's `[ Prompt: .. | Generation: .. ]` summary
  * read traffic   - the runtime's per-step `[les]` lines (misses, bytes, pread wall time)
  * expert trace   - LLAMA_MOE_SWEEP dump, replayed offline by analyze_trace.py

The `[les]` lines come in two shapes and must not be mixed: prefill ubatches read whole
layers (`tok=32`), decode reads one token (`tok=1`). Only the `tok=1` lines describe the
per-token streaming cost, so they are aggregated separately.

Capacity semantics (src/llama-moe-slot.cpp, src/llama-model.cpp):

  LLAMA_MOE_DECODE_WINDOW=c      per-layer decode cache width, unset/0 = cache off
  --moe-slot-bank c+K            per-layer resident slots; the window must fit inside it
  LLAMA_MOE_LOOKAHEAD_PREFETCH=1 + _DEPTH=K   lookahead prefetch, K ids per layer

K defaults to 8 upstream, which is one whole top-k for a top-8 model (MiniCPM-V 4.7).
This model is top-16, so K=16 is the like-for-like setting; both are measured.

The resident baseline must use the ORIGINAL gguf: an LES file cannot be mapped in place
(`mapping an LES model in place is not supported with buffer type CPU_REPACK`).

    python run_matrix.py --exe <llama-cli.exe> --model <les.gguf> \
        --resident-model <orig.gguf> --outdir runs --caps 32,48 --n-predict 32 --trace

`--direct-io` is what makes the numbers storage-bound on a machine whose page cache is
bigger than the model; without it the expert reads are served from RAM.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

RE_EVAL = re.compile(r"eval time\s*=\s*([\d.]+)\s*ms\s*/\s*(\d+)\s*runs.*?([\d.]+)\s*tokens per second")
RE_PROMPT = re.compile(r"prompt eval time\s*=\s*([\d.]+)\s*ms\s*/\s*(\d+)\s*tokens")
RE_SUMMARY = re.compile(r"Prompt:\s*([\d.]+)\s*t/s\s*\|\s*Generation:\s*([\d.]+)\s*t/s")
RE_STEP = re.compile(
    r"\[les\]\s+(\w+)\s+#(\d+)\s+tok=(\d+)\s+used=(\d+)\s+layers=(\d+)\s+unique/l=(\d+)\s+"
    r"miss=(\d+)\s+hit=(\d+).*?pread_wall=([\d.]+)ms.*?bytes=([\d.]+)MiB.*?par=([\d.]+)")
RE_LAYER = re.compile(r"\[les\]\s+layer\s+l=(\d+)\s+tok=(\d+).*?miss=(\d+)\s+hit=(\d+)")
RE_LOAD = re.compile(r"load time\s*=\s*([\d.]+)\s*ms")

DEFAULT_PROMPT = "Explain in three sentences why on-device MoE decoding is limited by storage bandwidth rather than by compute."


def run_one(exe, model, outdir, name, prompt, ctx, n_predict, extra, env_extra, trace, timeout=7200):
    log_path = os.path.join(outdir, name + ".log")
    trace_path = os.path.join(outdir, name + ".trace")
    env = os.environ.copy()
    env.update(env_extra)
    if trace:
        env["LLAMA_MOE_SWEEP"] = trace_path
    cmd = [exe, "-m", model, "-p", prompt, "-n", str(n_predict), "-c", str(ctx),
           "--temp", "0", "--seed", "42", "--no-warmup", "--no-jinja",
           "--chat-template", "chatml", "-t", "6"] + extra
    t0 = time.time()
    rc = 0
    interrupted = ""
    # 这个 fork 的 llama-cli 生成完会进交互提示符；stdin 给 /exit 让它自己退，
    # 比 DEVNULL 干净（DEVNULL 的 EOF 会连带把 Ctrl+C 事件发给整个控制台进程组）。
    stdin_path = os.path.join(outdir, "_exit.stdin")
    with open(stdin_path, "w", encoding="utf-8") as fh:
        fh.write("/exit\n")
    with open(log_path, "wb") as f, open(stdin_path, "rb") as stdin_f:
        try:
            proc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT, env=env,
                                  stdin=stdin_f, timeout=timeout)
            rc = proc.returncode
        except subprocess.TimeoutExpired:
            rc, interrupted = -1, "timeout"
        except KeyboardInterrupt:
            rc, interrupted = -2, "KeyboardInterrupt"
        except Exception as exc:                     # noqa: BLE001 - log it, keep the matrix going
            rc, interrupted = -3, type(exc).__name__
    wall = time.time() - t0
    text = open(log_path, "rb").read().decode("utf-8", "replace")

    rec = {"run": name, "cmd": " ".join(cmd), "env": {k: v for k, v in env_extra.items() if v != ""},
           "exit": rc, "wall_s": round(wall, 1)}
    if interrupted:
        rec["driver_note"] = interrupted

    m = RE_EVAL.search(text)
    if m:
        rec["decode_tokens"] = int(m.group(2))
        rec["tok_s"] = float(m.group(3))
    m = RE_SUMMARY.search(text)
    if m:
        rec["prompt_tps"] = float(m.group(1))
        rec["gen_tps"] = float(m.group(2))
        rec.setdefault("tok_s", float(m.group(2)))
    m = RE_PROMPT.search(text)
    if m:
        rec["prompt_tokens"] = int(m.group(2))
    m = RE_LOAD.search(text)
    if m:
        rec["load_s"] = float(m.group(1)) / 1000.0

    dec_miss = dec_hit = dec_steps = 0
    dec_mib = dec_wall = 0.0
    pre_miss = pre_mib = 0.0
    for kind, _step, tok, _used, _layers, _uniq, miss, hit, wall_ms, mib, _par in RE_STEP.findall(text):
        if int(tok) == 1:
            dec_steps += 1
            dec_miss += int(miss)
            dec_hit += int(hit)
            dec_mib += float(mib)
            dec_wall += float(wall_ms)
        else:
            pre_miss += int(miss)
            pre_mib += float(mib)
    if dec_steps:
        n = dec_steps
        rec.update({
            "decode_steps": n,
            "decode_miss": dec_miss,
            "decode_hit_rate": dec_hit / (dec_hit + dec_miss) if (dec_hit + dec_miss) else 0.0,
            "decode_mib": round(dec_mib, 1),
            "decode_mib_per_token": round(dec_mib / n, 1),
            "decode_pread_wall_ms_per_token": round(dec_wall / n, 1),
        })
    if pre_mib:
        rec["prefill_mib"] = round(pre_mib, 1)

    notes = [l.strip() for l in text.splitlines()
             if ("lookahead-prefetch" in l or "decode-cache" in l or l.startswith("[les] sweep"))]
    if notes:
        rec["notes"] = notes[:10]
    if trace and os.path.exists(trace_path):
        rec["trace"] = trace_path
        rec["trace_mib"] = round(os.path.getsize(trace_path) / 2**20, 2)

    # 成功判据看日志本身：汇总行出现即说明生成跑完了，退出码可能被收尾阶段的
    # 交互提示污染（见上面的 KeyboardInterrupt 处理）。
    rec["ok"] = bool(RE_SUMMARY.search(text) or RE_EVAL.search(text))
    if not rec["ok"]:
        rec["error_tail"] = [l.strip() for l in text.splitlines() if l.strip()][-6:]

    print("  %-18s ok=%-5s gen=%-5s hit=%-6s MiB/tok=%-7s wall=%.0fs" % (
        name, rec["ok"], rec.get("gen_tps", "-"),
        ("%.1f%%" % (100 * rec["decode_hit_rate"])) if dec_steps else "-",
        rec.get("decode_mib_per_token", "-"), wall))
    for n in notes[:4]:
        print("      " + n)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--model", required=True, help="LES (expert-major packed) gguf")
    ap.add_argument("--resident-model", default="", help="original gguf for the resident baseline")
    ap.add_argument("--outdir", default="runs")
    ap.add_argument("--caps", default="16,24,32,48")
    ap.add_argument("--depth", type=int, default=16)
    ap.add_argument("--n-predict", type=int, default=128)
    ap.add_argument("--ctx", type=int, default=2048)
    ap.add_argument("--prompt", default=DEFAULT_PROMPT)
    ap.add_argument("--skip-resident", action="store_true")
    ap.add_argument("--skip-no-prefetch", action="store_true")
    ap.add_argument("--direct-io", action="store_true", help="bypass the page cache (cold-disk numbers)")
    ap.add_argument("--only", default="", help="comma list of run names to execute")
    ap.add_argument("--trace", action="store_true", help="dump LLAMA_MOE_SWEEP traces")
    args = ap.parse_args()

    os.makedirs(args.outdir, exist_ok=True)
    K = args.depth
    dio = ["--direct-io"] if args.direct_io else []
    runs = []
    if not args.skip_resident:
        runs.append(dict(name="resident", model=args.resident_model or args.model,
                         extra=list(dio), env={}, trace=False))
    for cap in [int(x) for x in args.caps.split(",") if x]:
        runs.append(dict(name="les_cap%d" % cap, model=args.model,
                         extra=["--moe-slot-bank", str(cap + K)] + dio,
                         env={"LLAMA_MOE_DECODE_WINDOW": str(cap),
                              "LLAMA_MOE_LOOKAHEAD_PREFETCH": "1",
                              "LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH": str(K),
                              "LLAMA_MOE_LOG_EVERY_STEP": "1"},
                         trace=args.trace))
        if not args.skip_no_prefetch:
            runs.append(dict(name="les_cap%d_nopf" % cap, model=args.model,
                             extra=["--moe-slot-bank", str(cap)] + dio,
                             env={"LLAMA_MOE_DECODE_WINDOW": str(cap),
                                  "LLAMA_MOE_LOOKAHEAD_PREFETCH": "0",
                                  "LLAMA_MOE_LOG_EVERY_STEP": "1"},
                             trace=False))

    only = [x for x in args.only.split(",") if x]
    results = []
    for r in runs:
        if only and r["name"] not in only:
            continue
        results.append(run_one(args.exe, r.get("model") or args.model, args.outdir, r["name"],
                               args.prompt, args.ctx, args.n_predict, r["extra"], r["env"], r["trace"]))

    out = os.path.join(args.outdir, "matrix.json")
    prev = {}
    if os.path.exists(out):
        try:
            prev = {r["run"]: r for r in json.load(open(out, encoding="utf-8")).get("runs", [])}
        except Exception:
            prev = {}
    for r in results:
        prev[r["run"]] = r
    with open(out, "w", encoding="utf-8") as f:
        json.dump({"model": args.model, "resident_model": args.resident_model,
                   "n_predict": args.n_predict, "direct_io": args.direct_io,
                   "runs": list(prev.values())}, f, indent=2)
    print("\nresults -> %s" % out)

    print("\n%-18s %7s %7s %12s %9s %10s" % (
        "run", "gen t/s", "hit%", "MiB/token", "miss/step", "pread ms/tok"))
    for r in results:
        print("%-18s %7s %7.1f %12.1f %9.1f %10.1f" % (
            r["run"], r.get("gen_tps", "-"), 100 * r.get("decode_hit_rate", 0.0),
            r.get("decode_mib_per_token", 0.0),
            (r.get("decode_miss", 0) / r["decode_steps"]) if r.get("decode_steps") else 0.0,
            r.get("decode_pread_wall_ms_per_token", 0.0)))


if __name__ == "__main__":
    main()
