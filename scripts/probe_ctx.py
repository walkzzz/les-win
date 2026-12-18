#!/usr/bin/env python
"""Third factor: does n_ctx move the numerics?

shape/* ran at -c 1024 with cache32 and cache48 and agreed character for character.
rep1/* ran at -c 2048 (run_matrix default) and cache32 vs cache48 diverged at 498 chars.
This reruns the pair at -c 2048 with n=128 so the comparison is apples to apples.
"""
import os
import subprocess

CLI = r"D:\les\build\bin\llama-cli.exe"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
OUT = r"D:\les\runs\shape"

BASE = ["-m", LES, "-p", "The sky is", "--temp", "0", "--seed", "42",
        "--no-warmup", "--no-jinja", "--chat-template", "chatml",
        "-t", "6", "-b", "512", "--no-repack", "-n", "128"]

RUNS = {
    "ctx2048_c32": dict(ctx=2048, cache=32),
    "ctx2048_c48": dict(ctx=2048, cache=48),
    "ctx512_c32":  dict(ctx=512,  cache=32),
    "ctx512_c48":  dict(ctx=512,  cache=48),
}


def main():
    os.makedirs(OUT, exist_ok=True)
    for tag, cfg in RUNS.items():
        env = dict(os.environ)
        env["LLAMA_MOE_DECODE_WINDOW"] = str(cfg["cache"])
        env["LLAMA_MOE_LOOKAHEAD_PREFETCH"] = "0"
        env["LLAMA_MOE_LOG_EVERY_STEP"] = "1"
        cmd = [CLI] + BASE + ["-c", str(cfg["ctx"]), "--moe-slot-bank", str(cfg["cache"])]
        p = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        log = (p.stdout or "") + (p.stderr or "")
        open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8").write(log)
        print("%-14s ctx=%d cache=%d ok=%s"
              % (tag, cfg["ctx"], cfg["cache"], "[ Prompt:" in log), flush=True)


if __name__ == "__main__":
    main()
