#!/usr/bin/env python
"""Teacher-forced perplexity on a fixed text: the cheapest way to quantify how far two
execution paths drift numerically, without the token-for-token divergence problem.

Both paths score the SAME text, so no autoregressive feedback is involved.  Any ppl gap is
pure floating-point path difference.
"""
import os
import re
import subprocess

EXE = r"D:\les\build\bin\llama-perplexity.exe"
RES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
TXT = r"D:\les\runs\ppl\text4.txt"
OUT = r"D:\les\runs\ppl"

CASES = {
    "A_resident_repack": (RES, [], {}),
    "A_resident_repack_2": (RES, [], {}),
    "B_resident_norepack": (RES, ["--no-repack"], {}),
    "D_les_c48_nopf": (LES, ["--moe-slot-bank", "48"],
                       {"LLAMA_MOE_DECODE_WINDOW": "48", "LLAMA_MOE_LOOKAHEAD_PREFETCH": "0"}),
}


def main():
    for key, (model, extra, env_extra) in CASES.items():
        env = dict(os.environ)
        env.update(env_extra)
        cmd = [EXE, "-m", model, "-f", TXT, "-c", "512", "-b", "512",
               "--chunks", "1", "-t", "6"] + extra
        proc = subprocess.run(cmd, input="", capture_output=True, text=True,
                              encoding="utf-8", errors="replace", env=env)
        log = (proc.stdout or "") + (proc.stderr or "")
        open(os.path.join(OUT, key + ".log"), "w", encoding="utf-8").write(log)
        m = re.findall(r"Final estimate: PPL = ([0-9.]+)", log)
        print("%-22s PPL=%s" % (key, m[0] if m else "FAILED"), flush=True)


if __name__ == "__main__":
    main()

