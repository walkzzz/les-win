#!/usr/bin/env python
"""Second factor: does the CACHE width change numerics at a pinned batch width?

Previous runs (rep1) compared cache32 vs cache48 at the *default* batch width and diverged.
This reruns both at -b 512, which is the working point where baseline matches LES.
"""
import os
import subprocess

CLI = r"D:\les\build\bin\llama-cli.exe"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
OUT = r"D:\les\runs\shape"

BASE = ["-m", LES, "-p", "The sky is", "-c", "1024", "--temp", "0", "--seed", "42",
        "--no-warmup", "--no-jinja", "--chat-template", "chatml",
        "-t", "6", "-b", "512", "--no-repack", "-n", "128"]

RUNS = {
    "c48_pf0":  dict(cache=48, pf=0,  bank=48),
    "c48_pf16": dict(cache=48, pf=16, bank=64),
    "c32_pf0_b128": dict(cache=32, pf=0, bank=32),
}


def main():
    os.makedirs(OUT, exist_ok=True)
    for tag, cfg in RUNS.items():
        env = dict(os.environ)
        env["LLAMA_MOE_DECODE_WINDOW"] = str(cfg["cache"])
        env["LLAMA_MOE_LOOKAHEAD_PREFETCH"] = "1" if cfg["pf"] else "0"
        env["LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH"] = str(cfg["pf"] or 16)
        env["LLAMA_MOE_LOG_EVERY_STEP"] = "1"
        cmd = [CLI] + BASE + ["--moe-slot-bank", str(cfg["bank"])]
        p = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        log = (p.stdout or "") + (p.stderr or "")
        open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8").write(log)
        print("%-14s cache=%d window=%d ok=%s"
              % (tag, cfg["cache"], cfg["cache"] + cfg["pf"], "[ Prompt:" in log), flush=True)


if __name__ == "__main__":
    main()
