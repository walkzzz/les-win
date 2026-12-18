#!/usr/bin/env python
"""PPL sweep across cache width and thread count, to test whether the streamed path's score
depends on how many experts stay resident or on the thread split.

Teacher-forcing perplexity does not suffer the autoregressive blow-up that token comparison
does, so it is the quantitative half of the acceptance pair (see notes 8.3 / 10.2).

    python run_ppl_cap.py --cache 96 --threads 6
    python run_ppl_cap.py --resident --threads 1
"""
import argparse
import os
import re
import subprocess
import time

PPL = r"D:\les\build\bin\llama-perplexity.exe"
RES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
TXT = r"D:\les\runs\acceptance\ppl_text.txt"
OUT = r"D:\les\runs\ppl"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--cache", type=int, default=48)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--ctx", type=int, default=512)
    ap.add_argument("--resident", action="store_true")
    ap.add_argument("--prefetch", type=int, default=0)
    ap.add_argument("--tag", default=None)
    a = ap.parse_args()

    os.makedirs(OUT, exist_ok=True)
    env = dict(os.environ)
    if a.resident:
        model, extra, tag = RES, ["--no-repack"], a.tag or "res_t%d_b%d" % (a.threads, a.batch)
    else:
        model = LES
        extra = ["--no-repack", "--moe-slot-bank", str(a.cache + a.prefetch)]
        env.update({"LLAMA_MOE_DECODE_WINDOW": str(a.cache),
                    "LLAMA_MOE_LOOKAHEAD_PREFETCH": "1" if a.prefetch else "0",
                    "LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH": str(a.prefetch or 16)})
        tag = a.tag or "les_c%d_t%d_b%d%s" % (a.cache, a.threads, a.batch,
                                              "" if not a.prefetch else "_pf%d" % a.prefetch)

    cmd = [PPL, "-m", model, "-f", TXT, "-c", str(a.ctx), "-b", str(a.batch),
           "--chunks", "1", "-t", str(a.threads)] + extra
    t0 = time.time()
    p = subprocess.run(cmd, input="", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    dt = time.time() - t0
    log = (p.stdout or "") + (p.stderr or "")
    open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8").write(log)
    m = re.findall(r"Final estimate: PPL = ([0-9.]+)", log)
    val = m[0] if m else "n/a"
    print("%-22s ppl=%-8s %5.1fs" % (tag, val, dt), flush=True)


if __name__ == "__main__":
    main()
