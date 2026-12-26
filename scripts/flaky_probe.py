#!/usr/bin/env python
"""把「重跑同一套自检」变成多份 junit 报告，好让 采集.py 算出真 flaky 率 f。

定律 5 要的是**用例级** f：同一提交、同一套用例、跑多轮，逐用例比对。项目里现成的
自检全是纯确定性脚本（gate_ts / decide_config / gate_logic / doc_gate_consistency /
sim_vs_measured / evidence_checksums），跑一轮几秒，正好适合「多轮」这个前提。

    python scripts\\flaky_probe.py                 # 默认 5 轮，写 .csiv/runs/run{1..5}.xml
    python scripts\\flaky_probe.py --repeat 3 --out .csiv/runs

不做的事（写清楚，免得被当成覆盖了）：这里测的是**纯计算层**的 flakiness。
真正会抖的是吞吐类门（gate.py / acceptance.py，一轮 3~4 分钟），它们没被本脚本重跑，
所以 f=0 只证明「不需要模型的那层没有噪声」，不能替吞吐门背书。

退出码：0 全部轮次成功；1 有轮次失败（先把红修掉，不要拿 f 讨论噪声）；2 环境问题。
"""
import argparse
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (suite, 参数, 工作目录相对 ROOT)
CASES = [
    ("gate_ts", ["scripts/gate_ts.py", "--selftest"], "."),
    ("decide_config", ["scripts/decide_config.py", "--selftest"], "."),
    ("gate_logic", ["-c", "import sys; sys.path.insert(0, 'studio'); import gate_logic as g; "
                          "assert g.choose_selftest(); print('space ok')"], "."),
    ("doc_gate_consistency", ["scripts/doc_gate_consistency.py", "--selftest"], "."),
    ("sim_vs_measured", ["scripts/sim_vs_measured.py", "--selftest"], "."),
    ("evidence_checksums", ["scripts/evidence_checksums.py", "--selftest"], "."),
]


def _xml_escape(s):
    return (s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
             .replace('"', "&quot;"))


def run_round(idx, outdir, timeout=600):
    cases = []
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8")
    for name, args, cwd in CASES:
        t0 = time.time()
        try:
            p = subprocess.run([sys.executable] + args, cwd=os.path.join(ROOT, cwd),
                               capture_output=True, timeout=timeout, env=env)
            ok = p.returncode == 0
            msg = "" if ok else (p.stdout + p.stderr).decode("utf-8", "replace")[-400:]
        except subprocess.TimeoutExpired:
            ok, msg = False, "timeout"
        cases.append((name, ok, time.time() - t0, msg))
    fails = sum(1 for c in cases if not c[1])
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<testsuite name="les-win-cheap" tests="%d" failures="%d" errors="0">'
             % (len(cases), fails)]
    for name, ok, dur, msg in cases:
        lines.append('  <testcase classname="les_win.cheap" name="%s" time="%.3f">'
                     % (_xml_escape(name), dur))
        if not ok:
            lines.append('    <failure message="rc!=0">%s</failure>' % _xml_escape(msg))
        lines.append("  </testcase>")
    lines.append("</testsuite>")
    path = os.path.join(outdir, "run%d.xml" % idx)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    return path, fails


def _utf8_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="多轮跑纯计算自检，产出 junit 供 采集.py 算 f")
    ap.add_argument("--repeat", type=int, default=5)
    ap.add_argument("--out", default=os.path.join(ROOT, ".csiv", "runs"))
    a = ap.parse_args()
    if a.repeat < 2:
        print("f 的定义要求至少两轮")
        return 2
    os.makedirs(a.out, exist_ok=True)
    total_fail = 0
    for i in range(1, a.repeat + 1):
        path, fails = run_round(i, a.out)
        total_fail += fails
        print("round %d/%d -> %s  failures=%d" % (i, a.repeat, os.path.basename(path), fails))
    print("用例数=%d 轮数=%d 失败=%d" % (len(CASES), a.repeat, total_fail))
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    _utf8_stdout()
    sys.exit(main())
