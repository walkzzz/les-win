"""把判据变成可执行的选择：给定设备条件，输出该用哪种配置、以及它落在哪个区间。

为什么不是"预测器"：这个项目测过的格子有限（4/6/8/10/12/14/15/32 GiB、NVMe/HDD、两个平台），
用几个点拟合吞吐曲线只会得到一条看起来精确的假曲线。所以这里做的是**判据 + 查表**：
先判"内存相对模型的比例"决定形态，再判"盘是否主导"解释收益，最后落回最近的那一格实测，
并把区间与出处一起打印。窄带（只有插值没有实测）与未测格一律标 `extrapolated`。

用法：
    python scripts/decide_config.py --avail-gib 4
    python scripts/decide_config.py --avail-gib 10 --read-anchor-mib 414
    python scripts/decide_config.py --selftest

两问、两条阈值（都由实测定，见 docs/linux-memsweep.md 的八批扫描）：

    第一问：关预取  <=>  可用内存 < 0.5 × 常驻        （唯一反复为负的是 4 GiB = 0.47×）
    第二问：
        >= 1.5× 常驻  -> 常驻（有余量；15 GiB 批 6：常驻 4.7 对 LES 4.1）
        1.0~1.5×      -> 常驻（10 GiB 批 1：常驻 4.8，LES 2.5）
        0.6~1.0×      -> 打平（6/7/8 GiB；6/7 GiB 的 ABBA 批四配置 1.4~2.2），默认常驻
        < 0.6×       -> LES（5 GiB 批 3：3.8 对 1.3；4 GiB 复测不复现 2.13×）

`0.6` 与 `0.5` 都是**插值**：0.6 夹在 5 GiB（0.59×，LES 胜）与 7 GiB（0.83×，常驻胜）之间；
0.5 夹在 4 GiB（0.47×，负）与 5 GiB（0.59×，正）之间。报告里必须写明这一点。
批次漂移：同一 (限制, 配置) 跨批最多差 2.8×（7 GiB 常驻 5.6 -> 2.2），跨批绝对值不可比。

**常驻口径（一处必须钉死的数）**：判据里的"常驻"统一取**模型文件 + slot 表 = 8.48 GiB**
（9 115 883 936 B ≈ 8.49 GiB）。进程实测 RSS 是 12.7 GiB（含 KV 与缓冲），二者数值上恰好是
1.5 × 8.48 = 12.72 的关系——所以"1.5 倍余量"与"RSS 刚好装下"是同一条边界。换用 RSS 当分母会把
15 GiB 判成紧，与"该机预取实测为正"矛盾，故不采用。
"""

from __future__ import annotations

import argparse
import sys

# 实测格子。每个点都带出处，避免"数字从天上掉下来"。
MEASURED = {
    "win-roomy": {"tps": (9.5, 9.6), "resident": (9.5, 9.6), "les": (4.7, 6.4),
                  "src": "README 关键结果：Windows i5-12600KF / NVMe / 32 GiB / 遥测关，3 次"},
    "lin-roomy": {"tps": (8.4, 9.3), "resident": (8.4, 9.3), "les": (4.2, 4.5),
                  "src": "docs/xos-consistency.md：WSL2 ext4 NVMe / 15 GiB / 遥测关，3 次"},
    "lin-fits": {"tps": (4.2, 5.6), "resident": (4.2, 5.6), "les": (2.3, 3.4), "les_pf": (2.5, 3.4),
                 "src": "docs/linux-memsweep.md：cgroup 10 GiB，n=5"},
    "lin-tie": {"tps": (2.3, 4.4), "resident": (2.3, 4.4), "les": (2.2, 3.7), "les_pf": (2.0, 3.6),
                "src": "docs/linux-memsweep.md：cgroup 6~8 GiB 批 1/2 n=5；ABBA 批 1.4~2.2"},
    "lin-overflow": {"tps": (1.4, 2.0), "resident": (1.4, 2.0), "les": (1.5, 3.4), "les_pf": (1.2, 2.6),
                     "src": "docs/linux-memsweep.md 批 5/6：cgroup 4 GiB，n=3；2.13× 未复现"},
    "lin-5g": {"tps": (1.3, 2.1), "resident": (1.3, 2.1), "les": (1.9, 4.1), "les_pf": (4.0, 4.1),
               "src": "docs/linux-memsweep.md 批 3：cgroup 5 GiB，n=3"},
}

MODEL_GIB = 9.1          # MiniCPM5-15B-A2.5B-Q4_K_M 的实际字节数
RESIDENT_GIB = 8.48      # 常驻口径：模型文件 + slot 表（RSS 12.7 是含 KV 的实测上界，见 docstring）
RSS_GIB = 12.7           # 仅用于打印对照，不参与判决
COMPUTE_MS = 130.0       # 单 token 纯计算，来自 notes/04 的 7.3~7.7 t/s 折算
BYTES_PER_TOKEN_MIB = 644.0   # LES 每 token 专家读取量（NVMe 实测 643.7~650.9）

# 阈值（与 studio/gate_logic.py 同源）
STORAGE_RATIO = 10.0     # 读盘/计算；只解释"盘多慢"，不决定"换不换 LES"
MARGIN_RATIO = 1.5       # "有余量"
LES_WIN_RATIO = 0.6      # LES 明确占优（插值）
PF_OFF_RATIO = 0.5       # 预取该关（0.47× 与 0.59× 之间，插值）


def _utf8_stdout() -> None:
    """Windows 控制台默认 cp1252/charmap，直接打印中文会 UnicodeEncodeError。
    CI 的 windows-latest 就栽在这上面（2026-12-19 run 50462445862），所以入口先改编码。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001 —— 老 Python 或被重定向的流，忽略即可
            pass


def decide(avail_gib: float, model_gib: float = MODEL_GIB, resident_gib: float = RESIDENT_GIB,
           read_anchor_mib: float = 414.0, compute_ms: float = COMPUTE_MS,
           bytes_per_token_mib: float = BYTES_PER_TOKEN_MIB) -> dict:
    """返回判决 dict：regime / 是否盘主导 / 推荐配置 / 期望区间 / 出处。"""
    read_ms = bytes_per_token_mib / read_anchor_mib * 1000.0
    ratio = read_ms / compute_ms
    storage_bound = ratio > STORAGE_RATIO
    x = avail_gib / resident_gib
    prefetch_off = x < PF_OFF_RATIO

    if x >= MARGIN_RATIO:
        regime = "roomy"
        pick, expect, cell = "resident", "resident", "lin-roomy"
        prefetch = "on (若用 LES)"
        caveat = None
        note = "内存有余量：常驻最快，LES 是净损失（−33%~−50%）。只有必须省内存时才选 LES。"
    elif x >= 1.0:
        regime = "fits"
        pick, expect, cell = "resident", "resident", "lin-fits"
        prefetch = "off" if prefetch_off else "on"
        caveat = None
        note = ("装得下但没有 50% 余量：仍用常驻（10 GiB 实测 4.8 t/s，同格 LES 只有 2.5）。"
                "预取在这一档实测中性，可开。")
    elif x >= LES_WIN_RATIO:
        regime = "tie"
        pick, expect, cell = "resident", "resident", "lin-tie"
        prefetch = "off" if prefetch_off else "on"
        caveat = "打平档：6 GiB 2.7 对 2.7、8 GiB 2.9 对 2.9；默认常驻，区间只说明“不亏”"
        note = ("两者打平：默认选常驻——少一个变体、少一份风险。只有需要把内存让给别的进程时才换 LES。")
    elif storage_bound:
        regime = "overflow-storage"
        cell = "lin-5g" if x >= PF_OFF_RATIO else "lin-overflow"
        pick, expect = ("les-nopf", "les") if prefetch_off else ("les-pf", "les")
        prefetch = "off" if prefetch_off else "on"
        caveat = None
        note = ("装不下且盘主导：只有 LES 能活。"
                + ("预取在此档为负（4 GiB 开 16 实测 0.8/1.6 t/s，关预取 3.4/2.0），必须关。"
                   if prefetch_off else
                   "预取在此档实测不劣（5 GiB 同 bank +24%），保持开。"))
    else:
        regime = "overflow-compute"
        pick, expect, cell = "les-pf", "les", "lin-overflow"
        prefetch = "on"
        caveat = "该组合（装不下 + 盘不主导）未满额测量：区间沿用 4 GiB 那一格，只作参考"
        note = ("装不下但盘不主导（读取快/计算慢）：LES + 预取为正（NVMe 侧实测 +9%~+38%）。"
                "该格未做满额测量，保守看待。")

    return {"regime": regime, "storage_bound": storage_bound, "mem_ratio": round(x, 2),
            "prefetch_off": prefetch_off, "overflows": x < 1.0,
            "read_ms_per_token": round(read_ms, 1), "ratio": round(ratio, 1),
            "config": pick, "prefetch": prefetch,
            "tps_interval": MEASURED[cell][expect],
            "tps_basis": cell, "source": MEASURED[cell]["src"], "note": note,
            "interval_caveat": caveat,
            "extrapolated": caveat is not None or regime == "tie"}


def selftest() -> int:
    """判据映射 + 边界 + 派生量：三块都要钉。

    2026-12-26 变异测试跑出 MS=0.25（4 个变异活了 3 个），活下来的全是边界与算术：
    `>=` 改 `>`、`+` 改 `-`、`==` 改 `!=` 都不红——说明原来自检只测了「格子中心」，
    没测「分界线在哪一侧」。这里补三类断言：格子中心、四条分界线的两侧、派生量的数值。
    """
    _utf8_stdout()
    cases = [
        # (avail, anchor, 期望 regime, 期望推荐, 期望预取)
        (32.0, 414, "roomy", "resident", "on (若用 LES)"),
        (15.0, 414, "roomy", "resident", "on (若用 LES)"),
        (10.0, 414, "fits", "resident", "on"),
        (8.0, 414, "tie", "resident", "on"),
        (6.0, 414, "tie", "resident", "on"),           # 0.71x：打平；预取符号三批互斥，按 0.5x 线判开
        (5.0, 414, "overflow-storage", "les-pf", "on"),   # 0.59x：换 LES，预取翻正
        (4.0, 414, "overflow-storage", "les-nopf", "off"),
        (4.0, 3000, "overflow-compute", "les-pf", "on"),
        (32.0, 80, "roomy", "resident", "on (若用 LES)"),
    ]
    # 四条分界线的两侧：判据写的是 >= / > / <，所以「恰好等于」与「差 0.01」结果必须相反。
    boundary = [
        (RESIDENT_GIB * MARGIN_RATIO, 414, "roomy", "resident", "on (若用 LES)"),      # 1.50x 恰好有余量
        (RESIDENT_GIB * MARGIN_RATIO - 0.01, 414, "fits", "resident", "on"),           # 差一点就没余量
        (RESIDENT_GIB, 414, "fits", "resident", "on"),                                 # 1.00x 恰好装得下
        (RESIDENT_GIB - 0.01, 414, "tie", "resident", "on"),                           # 差一点就装不下
        (RESIDENT_GIB * LES_WIN_RATIO, 414, "tie", "resident", "on"),                  # 0.60x 恰好打平
        (RESIDENT_GIB * LES_WIN_RATIO - 0.01, 414, "overflow-storage", "les-pf", "on"),
        (RESIDENT_GIB * PF_OFF_RATIO, 414, "overflow-storage", "les-pf", "on"),         # 预取线是严格 <
        (RESIDENT_GIB * PF_OFF_RATIO - 0.01, 414, "overflow-storage", "les-nopf", "off"),
        # 盘主导线是严格 >：495 MiB/s 略高于 10.0 倍，495.4 略低于 10.0 倍，判的必须是"盘"
        (4.0, 495, "overflow-storage", "les-nopf", "off"),
        (4.0, 495.4, "overflow-compute", "les-pf", "on"),
    ]
    bad = 0
    for avail, anchor, want_regime, want_pick, want_pf in cases + boundary:
        d = decide(avail, read_anchor_mib=anchor)
        ok = d["regime"] == want_regime and d["config"] == want_pick and d["prefetch"] == want_pf
        bad += 0 if ok else 1
        print(f"selftest avail={avail:>7.2f} anchor={anchor:<6} -> {d['regime']:<16} "
              f"{d['config']:<9} pf={d['prefetch']:<12} {'ok' if ok else 'MISMATCH'}")

    # 派生量：算术一变就得红（`+` 改 `-`、除数换位都藏在这几个数里）。
    d = decide(32.0, read_anchor_mib=414.0)
    numeric = [
        ("read_ms_per_token@414", d["read_ms_per_token"], 1555.6),
        ("ratio@414", d["ratio"], 12.0),
        ("mem_ratio@32", d["mem_ratio"], 3.77),
    ]
    for name, got, want in numeric:
        ok = abs(float(got) - float(want)) <= 0.05
        bad += 0 if ok else 1
        print(f"selftest {name}={got} want={want} {'ok' if ok else 'MISMATCH'}")

    # 常量与区间：改常量、指错格子，这里必须炸。
    constants = [
        ("MODEL_GIB", MODEL_GIB, 9.1),
        ("RESIDENT_GIB", RESIDENT_GIB, 8.48),
        ("COMPUTE_MS", COMPUTE_MS, 130.0),
        ("BYTES_PER_TOKEN_MIB", BYTES_PER_TOKEN_MIB, 644.0),
        ("STORAGE_RATIO", STORAGE_RATIO, 10.0),
        ("MARGIN_RATIO", MARGIN_RATIO, 1.5),
        ("LES_WIN_RATIO", LES_WIN_RATIO, 0.6),
        ("PF_OFF_RATIO", PF_OFF_RATIO, 0.5),
    ]
    for name, got, want in constants:
        ok = abs(float(got) - float(want)) <= 1e-9
        bad += 0 if ok else 1
        print(f"selftest {name}={got} want={want} {'ok' if ok else 'MISMATCH'}")

    d = decide(4.0, read_anchor_mib=3000.0)
    want_iv = MEASURED["lin-overflow"]["les"]
    ok = d["tps_basis"] == "lin-overflow" and tuple(d["tps_interval"]) == want_iv
    bad += 0 if ok else 1
    print(f"selftest 格子归属={d['tps_basis']}/{d['tps_interval']} want=lin-overflow/{want_iv} "
          f"{'ok' if ok else 'MISMATCH'}")

    # 0.5x 那条线还决定「查哪一格」（5 GiB 格 与 4 GiB 格差一个预取结论），
    # 所以区间本身必须断言——否则 `>=` 改 `>` 这种变异不会被 regime 抓到。
    d_hi = decide(RESIDENT_GIB * PF_OFF_RATIO, read_anchor_mib=414.0)
    d_lo = decide(RESIDENT_GIB * PF_OFF_RATIO - 0.01, read_anchor_mib=414.0)
    cells = [
        ("0.50x 取 5GiB 格", d_hi["tps_basis"], "lin-5g",
         tuple(d_hi["tps_interval"]), MEASURED["lin-5g"]["les"]),
        ("0.49x 取 4GiB 格", d_lo["tps_basis"], "lin-overflow",
         tuple(d_lo["tps_interval"]), MEASURED["lin-overflow"]["les"]),
    ]
    for name, got_cell, want_cell, got_iv, want_iv in cells:
        ok = got_cell == want_cell and got_iv == want_iv
        bad += 0 if ok else 1
        print(f"selftest {name}: {got_cell}/{got_iv} want={want_cell}/{want_iv} "
              f"{'ok' if ok else 'MISMATCH'}")
    for key in ("source", "note", "prefetch_off", "storage_bound", "overflows", "extrapolated"):
        if key not in d:
            bad += 1
            print(f"selftest 缺字段 {key} MISMATCH")
    return 0 if bad == 0 else 2


def main() -> int:
    ap = argparse.ArgumentParser(description="判据 + 查表：这台设备该用哪种配置")
    ap.add_argument("--avail-gib", type=float, help="可用内存 GiB")
    ap.add_argument("--model-gib", type=float, default=MODEL_GIB)
    ap.add_argument("--resident-gib", type=float, default=RESIDENT_GIB)
    ap.add_argument("--read-anchor-mib", type=float, default=414.0,
                    help="随机 2 MiB / QD=4 的读锚点，MiB/s（NVMe 414，HDD ~45）")
    ap.add_argument("--compute-ms", type=float, default=COMPUTE_MS)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    _utf8_stdout()

    if a.selftest:
        return selftest()
    if a.avail_gib is None:
        ap.error("--avail-gib 必填（或使用 --selftest）")

    d = decide(a.avail_gib, a.model_gib, a.resident_gib, a.read_anchor_mib, a.compute_ms)
    print(f"输入      : 可用 {a.avail_gib} GiB | 常驻 {a.resident_gib} GiB | 读锚点 {a.read_anchor_mib} MiB/s"
          f" | 计算 {a.compute_ms} ms/token")
    print(f"读盘折算  : {d['read_ms_per_token']} ms/token，比值 {d['ratio']}（> {STORAGE_RATIO} 即盘主导）")
    print(f"内存判定  : {d['mem_ratio']}x 常驻 -> "
          f"{'装不下' if d['overflows'] else ('无余量' if d['mem_ratio'] < MARGIN_RATIO else '有余量')}"
          f"；预取{'该关（< ' + str(PF_OFF_RATIO) + 'x）' if d['prefetch_off'] else '可开'}")
    print(f"口径对照  : 常驻取模型+slot 表 {RESIDENT_GIB:.2f} GiB；若改用实测 RSS {RSS_GIB} GiB "
          f"则为 {a.avail_gib/RSS_GIB:.2f}x（会更早判紧）")
    print(f"判决      : {d['regime']}")
    print(f"推荐配置  : {d['config']}，预取 {d['prefetch']}")
    lo, hi = d["tps_interval"]
    print(f"期望区间  : {lo}~{hi} t/s   （依据：{d['tps_basis']}"
          f"{'，外推' if d['extrapolated'] else ''}）")
    if d["interval_caveat"]:
        print(f"区间限制  : {d['interval_caveat']}")
    print(f"出处      : {d['source']}")
    print(f"说明      : {d['note']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
