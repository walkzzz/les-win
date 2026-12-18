#!/usr/bin/env python
"""Final factor: --repack.

Every run in shape/* used --no-repack and agreed regardless of cache width, window width,
prefetch depth, hit rate (0%-91%) and n_ctx (512/1024/2048).

rep1/* (the original divergence) did NOT pass --no-repack. This reruns cache32 vs cache48
with repacking left ON, everything else identical to shape/*.
"""
import os
import subprocess

CLI = r"D:\les\build\bin\llama-cli.exe"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
OUT = r"D:\les\runs\shape"

BASE = ["-m", LES, "-p", "The sky is", "-c", "1024", "--temp", "0", "--seed", "42",
        "--no-warmup", "--no-jinja", "--chat-template", "chatml",
        "-t", "6", "-b", "512", "-n", "128"]

RUNS = {
    "rpk_pf_c32": dict(cache=32, repack=True),
    "rpk_pf_c48": dict(cache=48, repack=True),
    "rpk_pf_c32_b": dict(cache=32, repack=True),
}


def main():
    os.makedirs(OUT, exist_ok=True)
    for tag, cfg in RUNS.items():
        env = dict(os.environ)
        env["LLAMA_MOE_DECODE_WINDOW"] = str(cfg["cache"])
        env["LLAMA_MOE_LOOKAHEAD_PREFETCH"] = os.environ.get("PF", "0")
        env["LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH"] = os.environ.get("PFD", "16")
        env["LLAMA_MOE_LOG_EVERY_STEP"] = "1"
        cmd = [CLI] + BASE + ["--moe-slot-bank", str(cfg["cache"] + (16 if os.environ.get("PF") == "1" else 0))]
        if os.environ.get("NR") == "1":
            cmd.append("--no-repack")
        p = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                           encoding="utf-8", errors="replace", env=env)
        log = (p.stdout or "") + (p.stderr or "")
        open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8").write(log)
        print("%-22s cache=%d repack=%s ok=%s"
              % (tag, cfg["cache"], cfg["repack"], "[ Prompt:" in log), flush=True)


if __name__ == "__main__":
    main()


