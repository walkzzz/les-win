#!/usr/bin/env python
"""Long-generation A/B: does LES streaming reproduce the baseline token-for-token?

Runs the same prompt with greedy decoding over several paths and keeps every log so
compare_outputs.py can locate the first divergence.

  A  resident, repack ON          (llama.cpp default CPU path)
  B  resident, repack OFF         (no CPU weight repacking)
  C  LES, cache 48 + prefetch 16  (the streaming path we benchmark)
  D  LES, cache 48, no prefetch   (same window, deterministic IO)
  E  LES, cache 32 + prefetch 16  (smaller window)

Usage: python run_long_ab.py [--n 128] [--only A,C]
"""
import argparse
import os
import subprocess
import sys

EXE = r"D:\les\build\bin\llama-cli.exe"
RES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
OUT = r"D:\les\runs\long"

BASE = ["-p", "The sky is", "-c", "1024", "--temp", "0", "--seed", "42",
        "--no-warmup", "--no-jinja", "--chat-template", "chatml"]


def runs(n, threads=6, tag=""):
    base = BASE + ["-t", str(threads)]
    les_env = {"LLAMA_MOE_LOG_EVERY_STEP": "1"}
    return {
        "A_resident_repack": (RES, base + ["-n", str(n)], {}),
        "B_resident_norepack": (RES, base + ["-n", str(n), "--no-repack"], {}),
        "C_les_c48_pf16": (LES, base + ["-n", str(n), "--moe-slot-bank", "64"],
                           dict(les_env, LLAMA_MOE_DECODE_WINDOW="48",
                                LLAMA_MOE_LOOKAHEAD_PREFETCH="1",
                                LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH="16")),
        "D_les_c48_nopf": (LES, base + ["-n", str(n), "--moe-slot-bank", "48"],
                           dict(les_env, LLAMA_MOE_DECODE_WINDOW="48",
                                LLAMA_MOE_LOOKAHEAD_PREFETCH="0")),
        "E_les_c32_pf16": (LES, base + ["-n", str(n), "--moe-slot-bank", "48"],
                           dict(les_env, LLAMA_MOE_DECODE_WINDOW="32",
                                LLAMA_MOE_LOOKAHEAD_PREFETCH="1",
                                LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH="16")),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=128)
    ap.add_argument("--only", default="")
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--tag", default="", help="subdirectory suffix, e.g. _t1")
    a = ap.parse_args()
    outdir = OUT + a.tag
    os.makedirs(outdir, exist_ok=True)
    table = runs(a.n, a.threads, a.tag)
    wanted = [k.strip() for k in a.only.split(",") if k.strip()]
    for key, (model, extra, env_extra) in table.items():
        if wanted and not any(key.startswith(w) for w in wanted):
            continue
        env = dict(os.environ)
        env.update(env_extra)
        out = os.path.join(outdir, key + ".log")
        proc = subprocess.run([EXE, "-m", model] + extra, input="/exit\n",
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env)
        log = (proc.stdout or "") + (proc.stderr or "")
        open(out, "w", encoding="utf-8").write(log)
        ok = "[ Prompt:" in log
        print("%-22s ok=%s -> %s" % (key, ok, out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
