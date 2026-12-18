#!/usr/bin/env python
"""Isolate WHICH knob moves the numerics: the decode window *width* (slot count) or the
cache portion inside it?

cache stays at 32 in all three runs; only the window width changes via prefetch depth:
    cache32 + pf0   -> window 32
    cache32 + pf16  -> window 48
    cache32 + pf32  -> window 64

If output tracks the window width, the culprit is the `.dec` tensor shape / buffer address
alignment rather than the cache hit set.  A fourth run repeats pf32 for determinism.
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
    "w32_pf0":  dict(pf=0,  bank=32),
    "w48_pf16": dict(pf=16, bank=48),
    "w64_pf32": dict(pf=32, bank=64),
    "w64_pf32_repeat": dict(pf=32, bank=64),
}


def main():
    os.makedirs(OUT, exist_ok=True)
    for tag, cfg in RUNS.items():
        env = dict(os.environ)
        env["LLAMA_MOE_DECODE_WINDOW"] = "32"
        env["LLAMA_MOE_LOOKAHEAD_PREFETCH"] = "1" if cfg["pf"] else "0"
        env["LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH"] = str(cfg["pf"] or 16)
        env["LLAMA_MOE_LOG_EVERY_STEP"] = "1"
        cmd = [CLI] + BASE + ["--moe-slot-bank", str(cfg["bank"])]
        p = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        log = (p.stdout or "") + (p.stderr or "")
        open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8").write(log)
        print("%-18s window=%d bank=%d ok=%s"
              % (tag, 32 + cfg["pf"], cfg["bank"], "[ Prompt:" in log), flush=True)


if __name__ == "__main__":
    main()
