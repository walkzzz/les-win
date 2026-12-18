"""LES 预取判决器的纯逻辑（不依赖 gradio，便于本地自测）。

判据是一条与门：

    关预取  <=>  读盘时间/计算时间 > 10  且  可用内存 < 1.5 x 常驻

只满足一个条件就关，会白扔收益（内存充裕时预取实测 +10%~+28%）；该关不关，会把读盘暴露到关键路径上。
数字来源：https://github.com/walkzzz/les-win
"""

BYTES_PER_TOKEN_MB = 51.3   # 每 token 的专家读取量（27 层 x 160 专家 top-16，Q4_K_M）
RESIDENT_GIB = 8.48         # 常驻模型 + slot 表
RATIO_TH = 10.0             # 读盘/计算 比值阈值
MEM_TH = 1.5                # 可用内存 / 常驻 的阈值倍数
GRID_BW = [25, 50, 100, 250, 500, 1000, 2000, 4700]


def judge(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    """返回 (读盘秒, 比值, 是否内存紧, 是否关预取)。判据就是那条与门，没有别的分支。"""
    read_s = BYTES_PER_TOKEN_MB / float(bw_mbps)
    ratio = read_s / (compute_ms / 1000.0)
    tight = avail_gib < MEM_TH * resident_gib
    return read_s, ratio, tight, (ratio > RATIO_TH) and tight


def flip_bandwidth(compute_ms, resident_gib=RESIDENT_GIB):
    """在给定计算时间下，读盘/计算比值恰好等于阈值的那个带宽（MB/s）。"""
    return BYTES_PER_TOKEN_MB * 1000.0 / (RATIO_TH * compute_ms)


def report(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    read_s, ratio, tight, off = judge(bw_mbps, compute_ms, avail_gib, resident_gib)
    verdict = "关掉预取" if off else "打开预取"
    if off:
        why = (f"读盘 {read_s*1000:.0f} ms/token 是计算 {compute_ms:.0f} ms 的 {ratio:.1f} 倍（> {RATIO_TH:.0f}），"
               f"且可用内存 {avail_gib:.1f} GiB 低于 {MEM_TH:.1f}x 常驻（{MEM_TH*resident_gib:.1f} GiB）——"
               "预取只会抢走本该留给缓存的页。两个条件同时成立才关。")
    elif tight and ratio <= RATIO_TH:
        why = (f"内存是紧的，但读盘（{read_s*1000:.0f} ms/token）相对计算（{compute_ms:.0f} ms）"
               f"还不到 {RATIO_TH:.0f} 倍：盘足够快，预取盖得住，不该关。")
    elif (not tight) and ratio > RATIO_TH:
        why = (f"盘很慢（比值 {ratio:.1f}），但可用内存 {avail_gib:.1f} GiB 有 "
               f"{avail_gib/resident_gib:.1f}x 常驻，页缓存能兜住重复读，关预取等于白扔收益。")
    else:
        why = f"盘快（比值 {ratio:.1f}）且内存宽裕（{avail_gib/resident_gib:.1f}x 常驻），预取的收益大于代价。"
    head = ("| 读盘 | 计算 | 比值 | 可用/常驻 | 判决 |\n|---|---|---|---|---|\n"
            f"| {read_s*1000:.0f} ms/tok | {compute_ms:.0f} ms/tok | {ratio:.1f}x | "
            f"{avail_gib:.1f}/{resident_gib:.2f} GiB = {avail_gib/resident_gib:.2f}x | **{verdict}** |")
    return head + "\n\n" + why


def phase_diagram(compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    rows = ["| 有效带宽 | 读盘 ms/tok | 比值 | 判决 |", "|---|---|---|---|"]
    for bw in GRID_BW:
        read_s, ratio, tight, off = judge(bw, compute_ms, avail_gib, resident_gib)
        rows.append(f"| {bw} MB/s | {read_s*1000:.0f} | {ratio:.1f}x | {'关' if off else '开'} |")
    tight = avail_gib < MEM_TH * resident_gib
    if not tight:
        note = (f"当前内存 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻，**宽裕**："
                "整列都不会关 —— 这就是与门里「内存」那一半在起作用。")
    else:
        note = (f"当前内存 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻，**紧**："
                f"带宽低于约 {flip_bandwidth(compute_ms, resident_gib):.0f} MB/s 才关。")
    return "\n".join(rows) + "\n\n" + note
