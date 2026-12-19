"""LES 判决器（纯逻辑，不依赖 gradio）—— 两个问题、两条阈值。

第一问：**要不要开预取？**
    内存低于 0.75 x 常驻  -> 关（实测：4 GiB −76%，6 GiB −26%）
    内存高于 0.75 x 常驻  -> 开（8~10 GiB 中性、15 GiB +10%~+20%）

第二问：**该用常驻还是 LES？** 按实测四档：
    >= 1.5x 常驻       -> 常驻（有余量）
    1.0x ~ 1.5x 常驻   -> 常驻（10 GiB 实测 4.8 t/s，LES 只有 2.5）
    0.6x ~ 1.0x 常驻   -> 打平（6 GiB 2.7 对 2.7；8 GiB 2.9 对 2.9），默认常驻
    < 0.6x 常驻        -> 才轮到 LES（4 GiB：3.4 对 1.6 = 2.13x）

阈值来源见 docs/linux-memsweep.md（6~14 GiB 扫描，n=2~5）与 docs/linux-lowmem-regime.md（4 GiB，n=3）。
`0.75` 是"6 GiB 负、8 GiB 中性"两点之间的取值；`0.6` 是 0.47x 与 0.71x 两个实测点的几何中点。
**这两个数是插值，不是测量值**，报告里必须这么写。

常驻口径 = 模型文件 + slot 表 = 8.48 GiB（进程实测 RSS 12.7 GiB 含 KV 与缓冲，两者不可混用）。
"""

BYTES_PER_TOKEN_MB = 644.0   # cap32 实测 643.7~650.9 MiB/token；cap48 是 520
BYTES_PER_TOKEN_CAP48 = 520.0
RESIDENT_GIB = 8.48
RSS_GIB = 12.7
MARGIN = 1.5                 # "有余量"的分界
LES_WIN = 0.6                # LES 明确占优的分界（插值）
PF_OFF = 0.75                # 预取该关的分界（插值）
RATIO_TH = 10.0              # 读盘/计算 比值阈值（只用于解释收益大小）
GRID_BW = [25, 50, 100, 250, 414, 1000, 2000, 4700]

MEASURED = {
    "roomy": ("8.4~9.3 t/s（常驻）", "WSL2 / ext4 NVMe / 15 GiB，3 次中位数（docs/xos-consistency.md）"),
    "fits": ("4.2~5.6 t/s（常驻，n=5）", "cgroup 10 GiB / 9.1 GB 模型（docs/linux-memsweep.md）"),
    "tie": ("2.7~2.9 t/s（两者打平，n=5）", "cgroup 6~8 GiB（docs/linux-memsweep.md）"),
    "overflow": ("2.8~3.5 t/s（LES 关预取）", "cgroup 4 GiB / 9.1 GB 模型，3 次中位数（docs/linux-lowmem-regime.md）"),
}


def judge(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    """返回 (读盘秒, 比值, 是否内存偏低, 是否关预取)。关不关预取只看内存，带宽只解释收益。"""
    read_s = BYTES_PER_TOKEN_MB / float(bw_mbps)
    ratio = read_s / (compute_ms / 1000.0)
    low = avail_gib < PF_OFF * resident_gib
    return read_s, ratio, low, low


def flip_bandwidth(compute_ms, resident_gib=RESIDENT_GIB):
    """读盘/计算恰好等于 10 的那个带宽（MB/s），仅用于说明"盘多慢才算慢"。"""
    return BYTES_PER_TOKEN_MB * 1000.0 / (RATIO_TH * compute_ms)


def report(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    read_s, ratio, low, off = judge(bw_mbps, compute_ms, avail_gib, resident_gib)
    verdict = "关掉预取" if off else "打开预取"
    head = (f"| 读盘 | 计算 | 比值 | 可用/常驻 | 判决 |\n|---|---|---|---|---|\n"
            f"| {read_s*1000:.0f} ms/tok | {compute_ms:.0f} ms/tok | {ratio:.1f}x | "
            f"{avail_gib:.1f}/{resident_gib:.2f} GiB = {avail_gib/resident_gib:.2f}x | **{verdict}** |")
    if off:
        why = (f"可用内存 {avail_gib:.1f} GiB 低于 {PF_OFF:.2f}x 常驻（{PF_OFF*resident_gib:.1f} GiB）："
               "预取读进来的页会踢掉待用页，下一次 miss 正好落在自己刚踢的位置。实测：4 GiB 下预取 16 "
               "只剩 0.8 t/s（关预取 3.4，慢 4.25 倍，缺页 88 k 对 2.6 k）；6 GiB 下 2.0 对 2.7（−26%）。"
               f"此时读盘 {read_s*1000:.0f} ms/token（{ratio:.1f}x 计算）再多也没用。")
    elif avail_gib < MARGIN * resident_gib:
        why = (f"内存 {avail_gib/resident_gib:.2f}x 常驻、还没到 {MARGIN:.1f}x 的余量线，但已高于 "
               f"{PF_OFF:.2f}x：8~10 GiB 实测预取中性（3.2 对 2.9、2.8 对 2.5，区间重叠），"
               f"开着不亏，读盘 {read_s*1000:.0f} ms/token 时还能盖住一部分。")
    else:
        why = (f"内存 {avail_gib/resident_gib:.2f}x 常驻，页缓存兜得住重复读；预取实测 +10%~+20%"
               f"（15 GiB：7.25 对 6.05 t/s）。读盘 {read_s*1000:.0f} ms/token 是计算的 {ratio:.1f} 倍，"
               "盘越慢这一项越值。")
    return head + "\n\n" + why


def phase_diagram(compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    rows = ["| 有效带宽 | 读盘 ms/tok | 比值（>10 即盘主导） | 判决 |", "|---|---|---|---|"]
    for bw in GRID_BW:
        read_s, ratio, low, off = judge(bw, compute_ms, avail_gib, resident_gib)
        rows.append(f"| {bw} MB/s | {read_s*1000:.0f} | {ratio:.1f}x | {'关' if off else '开'} |")
    if avail_gib < PF_OFF * resident_gib:
        note = (f"当前 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻：整列都关——内存是闸，"
                "带宽再快也不翻案。")
    else:
        note = (f"当前 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻：整列都开；"
                f"带宽低于约 {flip_bandwidth(compute_ms, resident_gib):.0f} MB/s 时收益最明显。")
    return "\n".join(rows) + "\n\n" + note


def choose_config(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    """返回 (regime, 推荐配置, 期望区间, 依据, 说明)。"""
    read_s, ratio, low, _ = judge(bw_mbps, compute_ms, avail_gib, resident_gib)
    x = avail_gib / resident_gib
    if x >= MARGIN:
        return ("roomy", "常驻（resident）", *MEASURED["roomy"],
                f"{x:.2f}x 常驻，页缓存兜得住整模型：常驻最快，LES 是净损失（Win −33% / Linux −50%）。")
    if x >= 1.0:
        return ("fits", "常驻 + 开预取", *MEASURED["fits"],
                f"{x:.2f}x 常驻：装得下但没 50% 余量。实测 10 GiB 常驻 4.8 t/s、LES 2.5，"
                "所以仍用常驻；预取在这一档中性，可开。")
    if x >= LES_WIN:
        return ("tie", "常驻（默认）/ LES 均可", *MEASURED["tie"],
                f"{x:.2f}x 常驻：两台配置打平（6 GiB 2.7 对 2.7；8 GiB 2.9 对 2.9）。"
                "默认选常驻——少一个变体、少一份风险；只有必须腾出内存给别的进程时才换 LES。")
    if ratio > RATIO_TH:
        return ("overflow-storage", "LES（slot bank）+ 关预取", *MEASURED["overflow"],
                f"{x:.2f}x 常驻且盘主导（{ratio:.1f} > {RATIO_TH:.0f}）：只有 LES 能活，且预取必须关"
                "（4 GiB 实测 3.4 对开预取的 0.8）。")
    return ("overflow-compute", "LES（slot bank）+ 开预取", "该组合未满额测量", "只给方向，不报点值",
            f"{x:.2f}x 常驻，但盘不主导（{ratio:.1f} <= {RATIO_TH:.0f}）：预取的读取能被计算盖住，"
            "应保持开启；绝对值请按 docs/ 协议实机复测。")


def choose_report(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    regime, pick, interval, basis, why = choose_config(bw_mbps, compute_ms, avail_gib, resident_gib)
    return (f"**{pick}**　期望：{interval}\n\n档位 `{regime}`　依据：{basis}\n\n{why}")


def choose_selftest():
    """两问 + 四档的 7 条断言。"""
    cases = [
        ((414, 130, 32, 8.48), "roomy"),
        ((414, 130, 15, 8.48), "roomy"),
        ((414, 130, 10, 8.48), "fits"),
        ((414, 130, 8, 8.48), "tie"),
        ((414, 130, 6, 8.48), "tie"),
        ((414, 130, 4, 8.48), "overflow-storage"),
        ((3000, 130, 4, 8.48), "overflow-compute"),
    ]
    ok = all(choose_config(b, c, a, r)[0] == want for (b, c, a, r), want in cases)
    gate_ok = (judge(4700, 130, 4, 8.48)[3] is True      # 内存低时，超快盘也要关
               and judge(4700, 130, 10, 8.48)[3] is False)
    return ok and gate_ok
