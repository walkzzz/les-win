#!/usr/bin/env python
"""Does the LES-vs-resident ppl gap shrink with batch width?

If the gap is a gather/matmul-shape artefact it will move with -b; if it is a data error
it will not care.
"""
import os
import re
import subprocess

EXE = r"D:\les\build\bin\llama-perplexity.exe"
RES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
TXT = r"D:\les\runs\ppl\text4.txt"
OUT = r"D:\les\runs\ppl"


def run(tag, model, extra, env_extra, bs):
    env = dict(os.environ)
    env.update(env_extra)
    cmd = [EXE, "-m", model, "-f", TXT, "-c", "512", "-b", str(bs),
           "--chunks", "1", "-t", "6"] + extra
    p = subprocess.run(cmd, input="", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    log = (p.stdout or "") + (p.stderr or "")
    open(os.path.join(OUT, "%s_b%d.log" % (tag, bs)), "w", encoding="utf-8").write(log)
    m = re.findall(r"Final estimate: PPL = ([0-9.]+)", log)
    print("%-20s b=%-4d PPL=%s" % (tag, bs, m[0] if m else "FAILED"), flush=True)
    return float(m[0]) if m else None


for bs in (512, 128, 32):
    run("B_norepack", RES, ["--no-repack"], {}, bs)
    run("D_les_c48_nopf", LES, ["--moe-slot-bank", "48"],
        {"LLAMA_MOE_DECODE_WINDOW": "48", "LLAMA_MOE_LOOKAHEAD_PREFETCH": "0"}, bs)
