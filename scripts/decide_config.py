"""把判据变成可执行的选择：给定设备条件，输出该用哪种配置、以及它会落在哪个区间。

为什么不是"预测器"：这个项目测过的格子有限（松内存/紧内存、NVMe/HDD、两个平台），
用四五个点拟合一条吞吐曲线只会得到一条看起来精确的假曲线。所以这里做的是**判据 + 查表**：
先用与门判据判断"盘是否主导"，再落回实测最近的那一格，并把区间与出处一起打印出来。
落在实测包络之外的输入会明确标记 `extrapolated`，不假装那是测量值。

用法：
    python scripts/decide_config.py --avail-gib 4 --model-gib 9.1 --read-anchor-mib 414
    python scripts/decide_config.py --selftest

判据（与 gate_ts.py 同源）：
    storage_bound = 读盘时间 ÷ 计算时间 > 10
    tight         = 可用内存 < 1.5 × 常驻内存
    装不下         = 可用内存 < 1.0 × 常驻内存
    装不下 且 storage_bound -> LES，且**关预取**；
    装得下但 tight          -> 仍用常驻，但**关预取**（1.5× 是安全余量，不是"装不下"）；
    其它情况预取为正，可开。

三级分开写，是因为 15 GiB 那台机器实测常驻 8.6 t/s（装得下），1.0~1.5x 这一窄带却真实存在
（8.48~12.7 GiB 可用）：窄带里"用常驻"仍然成立，但"开预取"不成立。判据的结论是
"选谁"和"开不开预取"两件事，不是一件事。

**常驻口径（一处必须钉死的数）**：判据里的"常驻"统一取**模型文件 + slot 表 = 8.48 GiB**
（9 115 883 936 B ≈ 8.49 GiB）。进程实测 RSS 是 12.7 GiB（含 KV 与缓冲），二者数值上恰好是
1.5 x 8.48 = 12.72 的关系——所以"1.5 倍余量"与"RSS 刚好装下"其实是同一条边界。
15 GiB 落在 1.77x 那一侧，与"该机预取实测为正（+10%~+20%）"一致；4 GiB 落在 0.47x 那一侧，
与"开预取 −76%"一致。换用 RSS 当分母会把 15 GiB 判成紧，与实测矛盾，故不采用。
"""

from __future__ import annotations

import argparse
import sys

# 实测格子。每个点都带出处，避免"数字从天上掉下来"。
# tps 用区间的形式保存：单次 32 token 的运行不足以支持一位小数以外的精度。
MEASURED = {
    "win-roomy": {"tps": (9.5, 9.6), "resident": (9.5, 9.6), "les": (4.7, 6.4),
                  "src": "README 关键结果：Windows i5-12600KF / NVMe / 32 GiB / 遥测关，3 次"},
    "lin-roomy": {"tps": (8.4, 9.3), "resident": (8.4, 9.3), "les": (4.2, 4.5),
                  "src": "docs/xos-consistency.md：WSL2 ext4 NVMe / 15 GiB / 遥测关，3 次"},
    "lin-tight": {"tps": (1.5, 2.2), "resident": (1.5, 2.2), "les": (2.8, 3.5),
                  "les_pf": (0.7, 0.9),
                  "src": "docs/linux-lowmem-regime.md：cgroup 4 GiB / 9.1 GB 模型 / 3 次"},
}

MODEL_GIB = 9.1          # MiniCPM5-15B-A2.5B-Q4_K_M 的实际字节数
RESIDENT_GIB = 8.48      # 常驻口径：模型文件 + slot 表（RSS 12.7 是含 KV 的实测上界，见 docstring）
RSS_GIB = 12.7           # 仅用于打印对照，不参与判决
COMPUTE_MS = 130.0       # 单 token 纯计算，来自 notes/04 的 7.3~7.7 t/s 折算
BYTES_PER_TOKEN_MIB = 644.0   # LES 每 token 专家读取量（NVMe 实测 643.7~650.9）

# 判据阈值，与 gate_ts.py 保持一致
STORAGE_RATIO = 10.0
MEM_RATIO = 1.5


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
    """返回一个判决 dict：regime / storage_bound / 推荐配置 / 期望区间 / 出处。"""
    read_ms = bytes_per_token_mib / read_anchor_mib * 1000.0
    ratio = read_ms / compute_ms
    storage_bound = ratio > STORAGE_RATIO
    tight = avail_gib < MEM_RATIO * resident_gib
    overflows = avail_gib < resident_gib

    if not tight:
        regime = "roomy"                       # 模型能被页缓存吃住，且有余量
        pick, expect, prefetch = "resident", "resident", "on (若用 LES)"
        cell = "lin-roomy"
        caveat = None
        note = "内存装得下整模型且有余量：常驻最快，LES 是净损失（-33%~-50%）。只有必须省内存时才选 LES。"
    elif not overflows:
        regime = "tight-fits"                  # 装得下，但余量不足 50%
        pick, expect, prefetch = "resident", "resident", "off"
        cell = "lin-roomy"
        caveat = "该档（8.48~12.7 GiB）未做满额实测：区间借用 15 GiB 常驻的上界，只作参考，不是该档的测量值"
        note = ("装得下但没有余量：仍用常驻（15 GiB 那台实测 8.6 t/s），但要**关预取**——"
                "余量不足时预取会把待用页踢出去。")
    elif storage_bound:
        regime = "overflow-storage"
        pick, expect, prefetch = "les-nopf", "les", "off"
        cell = "lin-tight"
        caveat = None
        note = ("内存装不下且盘主导：选 LES 且**关预取**。同一 4 GiB 预算下开预取 16 实测 0.8 t/s，"
                "比关预取慢 4.25 倍，主缺页 88 k vs 2.6 k。")
    else:
        regime = "overflow-compute"
        pick, expect, prefetch = "les-pf", "les", "on"
        cell = "lin-tight"
        caveat = "该组合（装不下 + 盘不主导）未满额测量：区间沿用 4 GiB 那一格，只作参考"
        note = ("内存装不下但盘不主导（读取快/计算慢）：LES + 预取为正（NVMe 侧实测 +9%~+38%）。"
                "该格未做满额测量，区间沿用紧内存经验，保守看待。")

    return {"regime": regime, "storage_bound": storage_bound, "mem_tight": tight,
            "overflows": overflows,
            "read_ms_per_token": round(read_ms, 1), "ratio": round(ratio, 1),
            "config": pick, "prefetch": prefetch,
            "tps_interval": MEASURED[cell][expect],
            "tps_basis": cell, "source": MEASURED[cell]["src"], "note": note,
            "interval_caveat": caveat,
            "extrapolated": caveat is not None}


def selftest() -> int:
    """7 条断言：判据映射不许悄悄改。"""
    _utf8_stdout()
    cases = [
        # (avail, anchor, 期望 regime, 期望推荐, 期望预取)
        (32.0, 414, "roomy", "resident", "on (若用 LES)"),   # 3.8x，余量足
        (15.0, 414, "roomy", "resident", "on (若用 LES)"),   # 1.77x：实测 8.6 t/s，且该机预取为正
        (10.0, 414, "tight-fits", "resident", "off"),         # 1.18x，装得下但无余量
        (9.0, 414, "tight-fits", "resident", "off"),          # 1.06x，刚好装得下
        (4.0, 414, "overflow-storage", "les-nopf", "off"),    # 0.47x，4 GiB 实测格
        (4.0, 3000, "overflow-compute", "les-pf", "on"),      # 盘极快时不主导
        (32.0, 80, "roomy", "resident", "on (若用 LES)"),     # 盘慢但装得下，仍选常驻
    ]
    bad = 0
    for avail, anchor, want_regime, want_pick, want_pf in cases:
        d = decide(avail, read_anchor_mib=anchor)
        ok = d["regime"] == want_regime and d["config"] == want_pick and d["prefetch"] == want_pf
        bad += 0 if ok else 1
        print(f"selftest avail={avail:>5} anchor={anchor:<5} -> {d['regime']:<16} "
              f"{d['config']:<9} pf={d['prefetch']:<12} {'ok' if ok else 'MISMATCH'}")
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
    print(f"内存判定  : {'装不下（< 1.0× 常驻）' if d['overflows'] else ('余量不足（< 1.5× 常驻）' if d['mem_tight'] else '装得下且有余量')}")
    print(f"口径对照  : 常驻取模型+slot 表 {RESIDENT_GIB:.2f} GiB -> {a.avail_gib/RESIDENT_GIB:.2f}x；"
          f"若改用实测 RSS {RSS_GIB} GiB 则为 {a.avail_gib/RSS_GIB:.2f}x（会更早判紧）")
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
