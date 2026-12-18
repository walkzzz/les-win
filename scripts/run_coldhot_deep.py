#!/usr/bin/env python
"""Cold/hot throughput matrix: the proposal's throughput table.

Hot = page cache already holds the expert set (32 GiB RAM > 7.6 GiB experts, so one warm-up run
saturates it). Cold = page cache forcibly flushed before every single run by writing a large
sequential file, which is the only honest way to get repeated cold samples on this machine
(one cold run immediately makes the next one hot).

    python run_coldhot_deep.py --cold-reps 2

Work point: --no-repack, -b 512, ctx 1024, n=24, greedy, seed 42, threads 6.
Records generation t/s, MiB moved per token, pread time per token and the miss count.
"""
import argparse
import os
import re
import subprocess
import time

CLI = r"D:\les\build\bin\llama-cli.exe"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
OUT = r"D:\les\runs\coldhot"
FLUSH = r"D:\les\runs\_flush.tmp"

TOTAL_MIB = 820.6          # full-miss bytes per token for this model (measured earlier)
AVG = re.compile(r"\[ Prompt:\s*([0-9.]+) t/s \| Generation:\s*([0-9.]+) t/s \]")
TOT = re.compile(r"total\[final\]: miss=(\d+) bytes=([0-9.]+) MiB pread=(\d+)ms")
STEPS = re.compile(r"miss/layer \(avg over (\d+) steps\)")


def flush_cache(gib=12):
    chunk = b"\0" * (16 << 20)
    total = gib << 30
    with open(FLUSH, "wb") as f:
        written = 0
        while written < total:
            f.write(chunk)
            written += len(chunk)
        f.flush()
        os.fsync(f.fileno())
    os.remove(FLUSH)


def run(cache, depth, tag):
    env = dict(os.environ)
    env.update({"LLAMA_MOE_LOG_EVERY_STEP": "1",
                "LLAMA_MOE_DECODE_WINDOW": str(cache),
                "LLAMA_MOE_LOOKAHEAD_PREFETCH": "1" if depth else "0",
                "LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH": str(depth or 16)})
    cmd = [CLI, "-m", LES, "-p", "The sky is", "-c", "1024", "--temp", "0", "--seed", "42",
           "--no-warmup", "--no-jinja", "--chat-template", "chatml", "-t", "6",
           "-b", "512", "-n", "24", "--ignore-eos", "--no-repack",
           "--moe-slot-bank", str(cache + depth)] + []
    t0 = time.time()
    p = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    wall = time.time() - t0
    log = (p.stdout or "") + (p.stderr or "")
    open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8").write(log)

    m_avg = AVG.search(log)
    m_tot = TOT.search(log)
    m_steps = STEPS.search(log)
    gen = float(m_avg.group(2)) if m_avg else 0.0
    steps = int(m_steps.group(1)) if m_steps else 0
    mib = float(m_tot.group(2)) if m_tot else 0.0
    pread = int(m_tot.group(3)) if m_tot else 0
    miss = int(m_tot.group(1)) if m_tot else 0
    per_tok = mib / steps if steps else 0.0
    return {"gen": gen, "steps": steps, "mib": mib, "per_tok": per_tok,
            "pread_ms": pread / steps if steps else 0, "miss": miss,
            "hit": 100.0 * (1 - per_tok / TOTAL_MIB) if per_tok else 0.0,
            "wall": wall, "ok": "[ Prompt:" in log}


def median(xs):
    s = sorted(xs)
    n = len(s)
    if not n:
        return 0.0
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--caps", default="24,32,40,48")
    ap.add_argument("--depths", default="0,16")
    ap.add_argument("--warm-reps", type=int, default=3)
    ap.add_argument("--cold-reps", type=int, default=2)
    ap.add_argument("--flush-gib", type=int, default=12)
    a = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    caps = [int(x) for x in a.caps.split(",")]
    depths = [int(x) for x in a.depths.split(",")]

    print("%-14s %-6s %-8s %-10s %-9s %-8s" %
          ("config", "mode", "gen t/s", "MiB/token", "pread/tok", "hit%"))
    print("-" * 66, flush=True)

    for cap in caps:
        for depth in depths:
            name = "c%02d%s" % (cap, "pf%d" % depth if depth else "nopf")

            warm = [run(cap, depth, "%s_w%d" % (name, i)) for i in range(a.warm_reps)]
            gw = [r["gen"] for r in warm if r["ok"]]
            hw = [r["hit"] for r in warm if r["ok"]]
            mw = [r["per_tok"] for r in warm if r["ok"]]
            pw = [r["pread_ms"] for r in warm if r["ok"]]
            print("%-14s %-6s %-8.2f %-10.1f %-9.1f %-8.1f"
                  % (name, "warm", median(gw), median(mw), median(pw), median(hw)), flush=True)

            cold = []
            for i in range(a.cold_reps):
                flush_cache(a.flush_gib)
                cold.append(run(cap, depth, "%s_c%d" % (name, i)))
            gc = [r["gen"] for r in cold if r["ok"]]
            hc = [r["hit"] for r in cold if r["ok"]]
            mc = [r["per_tok"] for r in cold if r["ok"]]
            pc = [r["pread_ms"] for r in cold if r["ok"]]
            print("%-14s %-6s %-8.2f %-10.1f %-9.1f %-8.1f"
                  % (name, "cold", median(gc), median(mc), median(pc), median(hc)), flush=True)

    print("")
    print("done -> %s" % OUT)


if __name__ == "__main__":
    main()
