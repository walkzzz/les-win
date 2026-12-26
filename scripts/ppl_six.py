#!/usr/bin/env python
"""Six-path PPL check (AC-4).

HANDOVER 曾写「`run_ppl_cap.py` 给出六条路径」，但那个脚本一次只跑一条
（默认 les / cache 48 / no-repack）。判据要可复现，就必须有一条命令真的跑完六条，
所以这里把六条路径显式列出来、逐条跑、最后自己判等。

六条路径（同文本、同 ctx/batch/chunks/线程）：
  1 resident_repack     常驻权重 + repack（历史上是唯一允许偏离的一条）
  2 resident_norepack   常驻权重 + --no-repack
  3 les_c32             流式 c32 / 关预取
  4 les_c48             流式 c48 / 关预取
  5 les_c96             流式 c96 / 关预取
  6 les_c48_pf16        流式 c48 / 预取 16（bank 64）

判据：2–6 必须同一个值（逐字符相同）；1 允许偏离，但必须显式报出来。
退出码：0 = 2–6 相等；1 = 有不相等；2 = 缺可执行文件/文本/任一腿失败。
"""
import os
import re
import subprocess
import sys
import time

PPL = r"D:\les\build\bin\llama-perplexity.exe"
RES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
TXT = r"D:\les\runs\acceptance\ppl_text.txt"
OUT = r"D:\les\runs\ppl_six"

PATHS = [
    ("1 resident_repack", RES, [], {}),
    ("2 resident_norepack", RES, ["--no-repack"], {}),
    ("3 les_c32", LES, ["--no-repack", "--moe-slot-bank", "32"],
     {"LLAMA_MOE_DECODE_WINDOW": "32", "LLAMA_MOE_LOOKAHEAD_PREFETCH": "0"}),
    ("4 les_c48", LES, ["--no-repack", "--moe-slot-bank", "48"],
     {"LLAMA_MOE_DECODE_WINDOW": "48", "LLAMA_MOE_LOOKAHEAD_PREFETCH": "0"}),
    ("5 les_c96", LES, ["--no-repack", "--moe-slot-bank", "96"],
     {"LLAMA_MOE_DECODE_WINDOW": "96", "LLAMA_MOE_LOOKAHEAD_PREFETCH": "0"}),
    ("6 les_c48_pf16", LES, ["--no-repack", "--moe-slot-bank", "64"],
     {"LLAMA_MOE_DECODE_WINDOW": "48", "LLAMA_MOE_LOOKAHEAD_PREFETCH": "1",
      "LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH": "16"}),
]


def run_one(name, model, extra, env_extra, ctx=512, batch=32, threads=6):
    env = dict(os.environ)
    env.update(env_extra)
    tag = name.split(" ", 1)[1]
    cmd = [PPL, "-m", model, "-f", TXT, "-c", str(ctx), "-b", str(batch),
           "--chunks", "1", "-t", str(threads)] + extra
    t0 = time.time()
    p = subprocess.run(cmd, input="", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    dt = time.time() - t0
    log = (p.stdout or "") + (p.stderr or "")
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, tag + ".log"), "w", encoding="utf-8") as f:
        f.write(log)
    m = re.findall(r"Final estimate: PPL = ([0-9.]+)", log)
    val = m[0] if m else None
    print("%-22s ppl=%-10s rc=%d %6.1fs" % (name, val or "n/a", p.returncode, dt), flush=True)
    return val, p.returncode


def main():
    for p in (PPL, TXT):
        if not os.path.exists(p):
            print("missing: " + p)
            return 2
    results = []
    for name, model, extra, extra_env in PATHS:
        val, rc = run_one(name, model, extra, extra_env)
        results.append((name, val, rc))

    bad = [r for r in results if r[1] is None or r[2] != 0]
    if bad:
        print("\nFAIL: 这些腿没跑出 PPL: " + ", ".join(r[0] for r in bad))
        return 2

    core = [(n, v) for n, v, _ in results if not n.startswith("1 ")]
    uniq = sorted(set(v for _, v in core))
    repack = dict((n, v) for n, v, _ in results)["1 resident_repack"]

    print("\n%-22s %s" % ("path", "ppl"))
    for n, v, _ in results:
        print("%-22s %s" % (n, v))
    print("\ncore(2-6) unique: %s" % (", ".join(uniq) or "-"))
    print("resident_repack : %s  (%s)" % (repack,
          "唯一偏离" if repack not in uniq else "与其余同值"))
    if len(uniq) == 1:
        print("verdict: PASS  (%d 条核心路径同值 %s)" % (len(core), uniq[0]))
        return 0
    print("verdict: FAIL  (核心路径出现多个值: %s)" % ", ".join(uniq))
    return 1


if __name__ == "__main__":
    sys.exit(main())
