#!/usr/bin/env python
"""证据清单：按 **git blob** 生成和校验 evidence/ 下每个文件的 SHA256。

为什么不用 `sha256sum -c`：`core.autocrlf` 会让工作区里的文本文件是 CRLF、
仓库里是 LF，于是本地算出来的哈希在 CI（Linux checkout）上全线 FAILED——
2026-12-26 实测 564 条里 30+ 条这样挂掉，看起来像「证据被改了」，
其实是换行符。按 blob 算就跟 checkout 端无关。

    python scripts\\evidence_checksums.py            # 校验（默认）
    python scripts\\evidence_checksums.py --write     # 重写 evidence/CHECKSUMS.txt
    python scripts\\evidence_checksums.py --selftest  # 证明它会红

退出码：0 全匹配；1 有缺失/不符/未登记；2 环境问题（不是「没问题」）。
"""
import argparse
import hashlib
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVID = os.path.join(ROOT, "evidence")
SUMS = os.path.join(EVID, "CHECKSUMS.txt")


def _git(*args, **kw):
    return subprocess.run(["git"] + list(args), cwd=ROOT, capture_output=True, check=True, **kw)


def tracked_eval_files(rev="HEAD"):
    """返回 {相对路径: blob_sha}，只含 evidence/ 下、且不是 CHECKSUMS.txt 的文件。"""
    out = _git("ls-tree", "-r", "--full-tree", rev, "evidence").stdout.decode()
    m = {}
    for ln in out.splitlines():
        if not ln.strip():
            continue
        meta, path = ln.split("\t", 1)
        mode, typ, sha = meta.split()
        if typ != "blob":
            continue
        rel = path[len("evidence/"):]
        if rel == "CHECKSUMS.txt":
            continue
        m[rel] = sha
    return m


def blob_bytes(sha):
    return _git("cat-file", "blob", sha).stdout


def build(rev="HEAD"):
    lines = []
    for rel, sha in sorted(tracked_eval_files(rev).items()):
        h = hashlib.sha256(blob_bytes(sha)).hexdigest()
        lines.append("%s  %s" % (h, rel))
    return "\n".join(lines) + "\n"


def parse(path=None):
    path = path or SUMS
    m = {}
    with open(path, encoding="utf-8") as f:
        for ln in f:
            ln = ln.rstrip("\n")
            if not ln.strip():
                continue
            h, rel = ln.split("  ", 1)
            m[rel] = h
    return m


def verify(rev="HEAD"):
    want = parse() if os.path.exists(SUMS) else {}
    have = {}
    for rel, sha in tracked_eval_files(rev).items():
        have[rel] = hashlib.sha256(blob_bytes(sha)).hexdigest()
    fails = []
    for rel in sorted(set(want) - set(have)):
        fails.append("清单里有、仓库里没有: %s" % rel)
    for rel in sorted(set(have) - set(want)):
        fails.append("仓库里有、清单没登记: %s" % rel)
    for rel in sorted(set(want) & set(have)):
        if want[rel] != have[rel]:
            fails.append("哈希不符: %s（清单 %s… / 实际 %s…）" % (rel, want[rel][:12], have[rel][:12]))
    return fails, len(have)


def selftest():
    """在**小到能秒回**的临时仓库里造两个缺陷，证明校验会红。

    早先的写法是 copytree(整个仓) + git commit，一次 236 秒——它把一个单元自检
    变成了性能测试，五轮 flaky 采样直接跑不完。改成两个小文件即可证明同样的性质。
    """
    global ROOT, EVID, SUMS
    import shutil
    import tempfile
    tmp = tempfile.mkdtemp(prefix="evid-")
    old = (ROOT, EVID, SUMS)
    try:
        dst = os.path.join(tmp, "r")
        os.makedirs(os.path.join(dst, "evidence", "sub"))
        for rel, body in (("a.log", "alpha\n"), ("sub/b.tsv", "x\ty\n")):
            with open(os.path.join(dst, "evidence", rel), "w", encoding="utf-8", newline="\n") as f:
                f.write(body)
        subprocess.run(["git", "init", "-q"], cwd=dst, check=True)
        subprocess.run(["git", "add", "evidence"], cwd=dst, check=True)
        subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=a",
                        "commit", "-qm", "t"], cwd=dst, check=True)
        ROOT, EVID, SUMS = dst, os.path.join(dst, "evidence"), os.path.join(dst, "evidence", "CHECKSUMS.txt")
        with open(SUMS, "w", encoding="utf-8", newline="\n") as f:
            f.write(build())
        fails, n = verify()
        if fails or n != 2:
            print("SELFTEST FAIL: 刚写完的清单应通过（n=%s, fails=%r）" % (n, fails[:2]))
            return 1
        # 缺陷 1：改内容
        with open(os.path.join(EVID, "a.log"), "a", encoding="utf-8", newline="\n") as f:
            f.write("tampered\n")
        subprocess.run(["git", "-C", dst, "add", "evidence"], check=True)
        subprocess.run(["git", "-C", dst, "-c", "user.email=a@b", "-c", "user.name=a",
                        "commit", "-qm", "t2"], check=True)
        fails, _ = verify()
        if not any("哈希不符" in x for x in fails):
            print("SELFTEST FAIL: 改了内容却没判哈希不符 -> %r" % fails[:2])
            return 1
        # 缺陷 2：清单里塞不存在的路径
        with open(SUMS, "a", encoding="utf-8", newline="\n") as f:
            f.write("%s  ghost.bin\n" % ("0" * 64))
        fails, _ = verify()
        if not any("仓库里没有" in x for x in fails):
            print("SELFTEST FAIL: 幽灵条目没被判定")
            return 1
        print("SELFTEST PASS: 干净=通过 / 内容被改=红 / 幽灵条目=红（小仓，秒回）")
        return 0
    finally:
        ROOT, EVID, SUMS = old
        shutil.rmtree(tmp, ignore_errors=True)


def _utf8_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def main():
    ap = argparse.ArgumentParser(description="evidence/ 的 git-blob 级校验")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--rev", default="HEAD")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.write:
        text = build(a.rev)
        with open(SUMS, "w", encoding="utf-8", newline="\n") as f:
            f.write(text)
        print("written %d 条 -> evidence/CHECKSUMS.txt" % (text.count("\n")))
        return 0
    fails, n = verify(a.rev)
    if fails:
        print("不一致 %d 项（共 %d 文件）：" % (len(fails), n))
        for f in fails[:20]:
            print("  -", f)
        return 1
    print("evidence ok：%d 文件与清单一致（blob 级，与 checkout 换行无关）" % n)
    return 0


if __name__ == "__main__":
    _utf8_stdout()
    sys.exit(main())
