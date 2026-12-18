#!/usr/bin/env python
"""Run llama-cli with a per-layer window allocation produced by optimize_windows.py.

The allocation json carries `windows_env` ("il:w,...") and `bank`.  LAYER_WINDOWS is only
honoured once the decode cache is switched on, so LLAMA_MOE_DECODE_WINDOW must be set too;
we set it to the JSON's `uniform_cap` so uncovered layers fall back to the uniform width.
"""
import argparse
import json
import os
import subprocess
import sys

EXE = r"D:\les\build\bin\llama-cli.exe"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", required=True, help="output of optimize_windows.py")
    ap.add_argument("--out", required=True, help="log path")
    ap.add_argument("--bank", type=int, default=0, help="override --moe-slot-bank")
    ap.add_argument("--n", type=int, default=24)
    ap.add_argument("--prompt", default="The sky is")
    ap.add_argument("--depth", type=int, default=16)
    ap.add_argument("--threads", type=int, default=6)
    ap.add_argument("--model", default=LES)
    ap.add_argument("--uniform", action="store_true", help="ignore windows, plain uniform cache")
    ap.add_argument("--no-prefetch", action="store_true",
                    help="prefetch off: hit rate becomes fully deterministic (no pfskip jitter)")
    a = ap.parse_args()

    cfg = json.load(open(a.json, encoding="utf-8"))
    windows = cfg["windows_env"]
    bank = a.bank or cfg["bank"]
    fallback = cfg.get("uniform_cap", 32)

    env = dict(os.environ)
    env["LLAMA_MOE_DECODE_WINDOW"] = str(fallback)
    env["LLAMA_MOE_LOOKAHEAD_PREFETCH"] = "0" if a.no_prefetch else "1"
    env["LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH"] = str(a.depth)
    env["LLAMA_MOE_LOG_EVERY_STEP"] = "1"
    if a.no_prefetch and not a.bank:
        widest = max(int(kv.split(":")[1]) for kv in windows.split(","))
        bank = widest
    if a.uniform:
        env.pop("LLAMA_MOE_LAYER_WINDOWS", None)
    else:
        env["LLAMA_MOE_LAYER_WINDOWS"] = windows

    cmd = [EXE, "-m", a.model, "-p", a.prompt, "-n", str(a.n), "-c", "1024",
           "--temp", "0", "--seed", "42", "--no-warmup", "--no-jinja",
           "--chat-template", "chatml", "-t", str(a.threads),
           "--moe-slot-bank", str(bank)]
    print("bank=%d uniform_cap=%d layers=%d" % (bank, fallback, len(windows.split(","))), flush=True)
    proc = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env)
    log = (proc.stdout or "") + (proc.stderr or "")
    open(a.out, "w", encoding="utf-8").write(log)
    ok = "[ Prompt:" in log
    print("saved %s ok=%s" % (a.out, ok), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
