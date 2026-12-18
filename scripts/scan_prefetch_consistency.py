#!/usr/bin/env python
"""How often does the streamed path stay token-identical to the baseline?

Fixed working point: --no-repack, -b 512, cache 48, greedy, seed 42, n=128.
Variable: prefetch depth (0 = deterministic IO).  depth 0 is the reference for "the data in
the slots is right"; any divergence at depth > 0 means the miss pattern itself can flip a
token through floating-point path differences.
"""
import os
import re
import subprocess

CLI = r"D:\les\build\bin\llama-cli.exe"
RES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
OUT = r"D:\les\runs\pfscan"

BASE = ["-p", "The sky is", "-c", "1024", "--temp", "0", "--seed", "42",
        "--no-warmup", "--no-jinja", "--chat-template", "chatml",
        "-t", "6", "-b", "512", "-n", "128"]
NOISE = re.compile(r"llama-cli\.exe\s*:|CategoryInfo|FullyQualifiedErrorId|RemoteException"
                   r"|所在位置|^\s*\+|^\s*$")


def strip(text):
    body = text.split("[ Prompt:")[0]
    body = re.sub(r"(?m)^\[les\].*$\n?", "", body)
    lines = body.splitlines()
    start = max((i for i, l in enumerate(lines) if "Loading model" in l), default=0)
    keep = []
    for line in lines[start:]:
        if NOISE.search(line) or ".gguf" in line or "/exit" in line or "Ctrl+C" in line:
            continue
        keep.append(line)
    return "".join(keep)


def run(model, extra, env_extra, tag):
    env = dict(os.environ)
    env.update(env_extra)
    p = subprocess.run([CLI, "-m", model] + BASE + extra, input="/exit\n",
                       capture_output=True, text=True, encoding="utf-8",
                       errors="replace", env=env)
    log = (p.stdout or "") + (p.stderr or "")
    open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8").write(log)
    return strip(log)


def main():
    os.makedirs(OUT, exist_ok=True)
    base = run(RES, ["--no-repack"], {}, "baseline")
    print("baseline: %d chars" % len(base), flush=True)
    for depth in (0, 8, 16, 24):
        env = {"LLAMA_MOE_LOG_EVERY_STEP": "1",
               "LLAMA_MOE_DECODE_WINDOW": "48",
               "LLAMA_MOE_LOOKAHEAD_PREFETCH": "1" if depth else "0",
               "LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH": str(depth or 16)}
        bank = 48 + (depth if depth else 0)
        les = run(LES, ["--no-repack", "--moe-slot-bank", str(bank)], env, "pf%d" % depth)
        common = 0
        for x, y in zip(base, les):
            if x != y:
                break
            common += 1
        print("pf%-3d len=%-5d common=%-5d %s"
              % (depth, len(les), common, "IDENTICAL" if base == les else "DIVERGED"),
              flush=True)


if __name__ == "__main__":
    main()
