#!/usr/bin/env python
"""准出判据的自检门（AC-6 / AC-4 的落地钉子，定律 7）。

两个缺陷各钉一条，都不需要模型，可进 CI：

  1. HANDOVER 曾写「一条命令给六条路径」，而 `run_ppl_cap.py` 一次只跑一条 ——
     文档指着一条做不到的判据，跑完 rc=0 就成了假绿。这里断言
     `scripts/ppl_six.py` 的 PATHS 真的是 6 条，且 `docs/准出判据.md` 的 AC-4 指向它。
  2. 阈值散落在 `scripts/decide_config.py` 与 `studio/gate_logic.py` 两处，
     改一处忘另一处，网页版和命令行版会给出相反的判决。这里逐项比数值。

判据文档里提到的每个脚本都必须存在——否则「可复现」只是一句口号。

退出码：0 通过；1 有不一致（逐条打印）；2 缺文件/解析失败（不是「没问题」）。
"""
import ast
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# 两处必须一致的名字 -> (decide_config 里的名字, gate_logic 里的名字)
THRESHOLDS = {
    "LES_WIN": ("LES_WIN_RATIO", "LES_WIN"),
    "PF_OFF": ("PF_OFF_RATIO", "PF_OFF"),
    "MARGIN": ("MARGIN_RATIO", "MARGIN"),
    "RESIDENT_GIB": ("RESIDENT_GIB", "RESIDENT_GIB"),
    "RSS_GIB": ("RSS_GIB", "RSS_GIB"),
    "STORAGE_RATIO": ("STORAGE_RATIO", "RATIO_TH"),
}
BYTES_PAIR = ("BYTES_PER_TOKEN_MIB", "BYTES_PER_TOKEN_MB")


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def const(path, name):
    """按 AST 取模块级数值常量，取不到返回 None（不猜）。"""
    tree = ast.parse(read(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            t = node.targets[0]
            if isinstance(t, ast.Name) and t.id == name:
                v = node.value
                if isinstance(v, ast.Constant) and isinstance(v.value, (int, float)):
                    return float(v.value)
    return None


def doc_script_refs(doc_text):
    refs = set()
    for m in re.finditer(r"`([^`]*scripts[\\/][^`]+?\.py)`", doc_text):
        for tok in m.group(1).split():
            tok = tok.replace("\\", "/").strip()
            if tok.endswith(".py") and "scripts/" in tok:
                refs.add(tok)
    return sorted(refs)


def ppl_six_paths(path):
    """数 PATHS 里到底有几条腿（结构化解析，不靠 grep 行数）。"""
    tree = ast.parse(read(path))
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            t = node.targets[0]
            if isinstance(t, ast.Name) and t.id == "PATHS":
                return [n for n in ast.walk(node.value) if isinstance(n, ast.Tuple)
                        and isinstance(n.elts[0], ast.Constant)]
    return []


def check(root=None):
    """返回 (rc, fails)。root 可指向临时副本，供 --selftest 在副本上造缺陷。"""
    root = root or ROOT
    fails = []
    doc = os.path.join(root, "docs", "准出判据.md")
    six = os.path.join(root, "scripts", "ppl_six.py")
    decide = os.path.join(root, "scripts", "decide_config.py")
    studio = os.path.join(root, "studio", "gate_logic.py")
    for p in (doc, six, decide, studio):
        if not os.path.exists(p):
            print("缺文件: " + p)
            return 2, ["缺文件: " + p]

    # 1. 六路径判据：腿数 + 文档指向
    legs = ppl_six_paths(six)
    if len(legs) != 6:
        fails.append("ppl_six.py 的 PATHS 是 %d 条，判据要求 6 条" % len(legs))
    doc_text = read(doc)
    ac4 = [ln for ln in doc_text.splitlines() if ln.startswith("| AC-4")]

    def refs_of(text):
        # 去掉反引号之前的 \ 转义，统一成 / 方便比
        return [x.replace("\\", "/") for x in re.findall(r"`([^`]+)`", text)]

    if not ac4 or not any("scripts/ppl_six.py" in r for r in refs_of(ac4[0])):
        fails.append("docs/准出判据.md 的 AC-4 没有指向 scripts/ppl_six.py")

    # 2. 判据文档里点名的脚本都得在
    for r in doc_script_refs(doc_text):
        if not os.path.exists(os.path.join(root, r)):
            fails.append("判据文档引用了不存在的脚本: " + r)

    # 3. 阈值两侧同号
    for label, (a, b) in THRESHOLDS.items():
        va, vb = const(decide, a), const(studio, b)
        if va is None or vb is None:
            fails.append(f"阈值取不到: {label}({a}={va}) / ({b}={vb})")
        elif abs(va - vb) > 1e-9:
            fails.append("阈值不一致 %s: decide_config.%s=%s vs gate_logic.%s=%s"
                         % (label, a, va, b, vb))
    va, vb = const(decide, BYTES_PAIR[0]), const(studio, BYTES_PAIR[1])
    if va is None or vb is None or abs(va - vb) > 1e-9:
        fails.append("每 token 读取量不一致: %s=%s vs %s=%s" % (BYTES_PAIR[0], va, BYTES_PAIR[1], vb))

    if fails:
        print("不一致 %d 项：" % len(fails))
        for f in fails:
            print("  - " + f)
        return 1, fails
    print("六路径腿数 6 / AC-4 指向正确 / 判据文档引用脚本皆存在 / 阈值两侧同号")
    print("PASS")
    return 0, []


def selftest():
    """在临时副本上造四种缺陷，证明这枚钉子会真的红（不做橡皮章）。"""
    import shutil
    import tempfile
    src = ["docs", "scripts", "studio"]
    tmp = tempfile.mkdtemp(prefix="dg_selftest_")
    try:
        for rel in src:
            shutil.copytree(os.path.join(ROOT, rel), os.path.join(tmp, rel),
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        rc_clean, _ = check(tmp)
        if rc_clean != 0:
            print("SELFTEST FAIL: 干净副本应当 PASS")
            return 1
        # 缺陷 A：少一条腿
        p = os.path.join(tmp, "scripts", "ppl_six.py")
        txt = read(p)
        lines = txt.splitlines(True)
        dropped = False
        skipping = False
        out = []
        for ln in lines:
            if skipping:
                if ln.strip().endswith("),"):
                    skipping = False
                continue
            if not dropped and ln.lstrip().startswith('("6 les_c48_pf16"'):
                dropped = True
                if ln.strip().endswith("),"):
                    continue          # 单行条目，直接丢掉
                skipping = True        # 多行条目，丢到对应括号闭合为止
                continue
            out.append(ln)
        open(p, "w", encoding="utf-8").write("".join(out))
        rc_a, _ = check(tmp)
        if rc_a != 1:
            print("SELFTEST FAIL: 删掉一条腿后应当判红（rc=%s）" % rc_a)
            return 1
        # 缺陷 B：阈值被改成不同值
        shutil.copy2(os.path.join(ROOT, "scripts", "ppl_six.py"), p)
        d = os.path.join(tmp, "scripts", "decide_config.py")
        drifted = read(d).replace("LES_WIN_RATIO = 0.6", "LES_WIN_RATIO = 0.55")
        if "LES_WIN_RATIO = 0.55" not in drifted:
            print("SELFTEST FAIL: 没能在副本里改到 LES_WIN_RATIO（判据口径变了，改这里）")
            return 1
        with open(d, "w", encoding="utf-8") as f:
            f.write(drifted)
        rc_b, _ = check(tmp)
        if rc_b != 1:
            print("SELFTEST FAIL: 阈值改成 0.55 后应当判红（rc=%s）" % rc_b)
            return 1
        # 缺陷 C：常量被改名（取不到值）。2026-12-26 变异测试暴露的盲区：
        # 原来只造「两个值都存在但不相等」，`va is None or vb is None` 这一支从没被跑到，
        # `or` 改成 `and` 也就不会红——而现实里最常见的漂移恰恰是常量被重命名。
        shutil.copy2(os.path.join(ROOT, "scripts", "decide_config.py"), d)
        g = os.path.join(tmp, "studio", "gate_logic.py")
        renamed = read(g).replace("LES_WIN = 0.6", "LES_WIN_RENAMED = 0.6")
        if "LES_WIN_RENAMED" not in renamed:
            print("SELFTEST FAIL: 没能在副本里改名 LES_WIN（判据口径变了，改这里）")
            return 1
        with open(g, "w", encoding="utf-8") as f:
            f.write(renamed)
        rc_c, fails_c = check(tmp)
        if rc_c != 1 or not any("阈值取不到" in f for f in fails_c):
            print("SELFTEST FAIL: 常量改名后应当以「阈值取不到」判红（rc=%s）" % rc_c)
            return 1
        # 缺陷 D：`BYTES_PAIR` 那一对常量也被改名——同一支缺值判定的第二个分支，
        # 变异测试里 `or` 改 `and` 只有在这里才会红（两个 None 都命中）。
        shutil.copy2(os.path.join(ROOT, "studio", "gate_logic.py"), g)
        renamed_d = read(d).replace("BYTES_PER_TOKEN_MIB = 644.0", "BYTES_PER_TOKEN_MIB_X = 644.0")
        if "BYTES_PER_TOKEN_MIB_X" not in renamed_d:
            print("SELFTEST FAIL: 没能在副本里改名 BYTES_PER_TOKEN_MIB（判据口径变了，改这里）")
            return 1
        with open(d, "w", encoding="utf-8") as f:
            f.write(renamed_d)
        rc_d, fails_d = check(tmp)
        if rc_d != 1 or not any("每 token 读取量不一致" in f for f in fails_d):
            print("SELFTEST FAIL: 每 token 读取量改名后应当判红（rc=%s）" % rc_d)
            return 1
        print("SELFTEST PASS: 干净=PASS / 少一条腿=红 / 阈值漂移=红 / 常量改名=红 / 读取量缺值=红")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _utf8_stdout():
    """Windows 控制台默认 cp1252/gbk，直接 print 中文会 UnicodeEncodeError 并被当成失败。"""
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


if __name__ == "__main__":
    _utf8_stdout()
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    sys.exit(check()[0])
