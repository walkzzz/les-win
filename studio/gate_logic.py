"""LES 判决器与"该用常驻还是 LES"两问的纯逻辑（不依赖 gradio，便于本地自测）。

第一问（预取开关）——一条与门，但**内存是闸，带宽是第二意见**：

    内存紧（可用 < 1.5 x 常驻）           -> 关预取（带宽再快也不改变这条）
    内存够 且 读盘/计算 > 10              -> 开预取（收益 +10% 量级）
    内存够 且 读盘/计算 <= 10             -> 开预取（窗口越窄，收益越大）

第二问（配置选择）——按实测三段切：

    可用 >= 1.5x 常驻     -> 常驻最快，LES 是净损失
    1.0x ~ 1.5x 常驻      -> 仍用常驻，但关预取（该档未做满额实测，只给方向）
    < 1.0x 常驻           -> LES 才成立；此时预取必须关（4 GiB 实测：关 3.4 t/s，开 0.8 t/s）

数字来源：https://github.com/walkzzz/les-win

**一个必须写明的口径**：`RESIDENT_GIB = 8.48` 是"模型文件 + slot 表"（9.1 GB ≈ 8.48 GiB）；
实测进程 RSS 是 12.7 GiB（还含 KV cache 与缓冲）。判据用哪一个会改变边界，这里统一用 8.48，
并在文档里同时给出 12.7 的保守口径。
"""

BYTES_PER_TOKEN_MB = 644.0   # cap32 实测 643.7~650.9 MiB/token；cap48 是 520
BYTES_PER_TOKEN_CAP48 = 520.0
RESIDENT_GIB = 8.48          # 模型文件 + slot 表（实测 RSS 12.7 GiB，见模块 docstring）
RSS_GIB = 12.7
RATIO_TH = 10.0              # 读盘/计算 比值阈值
MEM_TH = 1.5                 # 可用内存 / 常驻 的阈值倍数
GRID_BW = [25, 50, 100, 250, 414, 1000, 2000, 4700]


def judge(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    """返回 (读盘秒, 比值, 是否内存紧, 是否关预取)。内存是闸：紧就关，与带宽无关。"""
    read_s = BYTES_PER_TOKEN_MB / float(bw_mbps)
    ratio = read_s / (compute_ms / 1000.0)
    tight = avail_gib < MEM_TH * resident_gib
    return read_s, ratio, tight, tight


def flip_bandwidth(compute_ms, resident_gib=RESIDENT_GIB):
    """在给定计算时间下，读盘/计算比值恰好等于阈值的那个带宽（MB/s）。仅供参考。"""
    return BYTES_PER_TOKEN_MB * 1000.0 / (RATIO_TH * compute_ms)


def report(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    read_s, ratio, tight, off = judge(bw_mbps, compute_ms, avail_gib, resident_gib)
    verdict = "关掉预取" if off else "打开预取"
    if tight:
        why = (f"可用内存 {avail_gib:.1f} GiB 低于 {MEM_TH:.1f}x 常驻（{MEM_TH*resident_gib:.1f} GiB）——"
               f"内存这一半先否决：预取只会抢走本该留给缓存的页，读盘 {read_s*1000:.0f} ms/token"
               f"（{ratio:.1f}x 计算）再好看也救不回来。实测反例：同 4 GiB 预算开预取 16 只剩 0.8 t/s，"
               "比关预取慢 4.25 倍。")
    elif ratio > RATIO_TH:
        why = (f"内存够（{avail_gib/resident_gib:.1f}x 常驻），但盘慢：读盘 {read_s*1000:.0f} ms/token "
               f"是计算 {compute_ms:.0f} ms 的 {ratio:.1f} 倍（> {RATIO_TH:.0f}）——预取值得开，"
               "收益 +10% 量级。")
    else:
        why = (f"内存够（{avail_gib/resident_gib:.1f}x 常驻）且盘不算慢：读盘 {read_s*1000:.0f} ms/token "
               f"（{ratio:.1f}x 计算），预取盖得住，收益随窗口变窄而变大。")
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
    if tight:
        note = (f"当前内存 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻，**紧**："
                "整列都关——内存是闸，带宽再快也不翻案。")
    else:
        note = (f"当前内存 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻，**够**："
                f"整列都开；带宽低于约 {flip_bandwidth(compute_ms, resident_gib):.0f} MB/s 时收益更大。")
    return "\n".join(rows) + "\n\n" + note


# --- 第二问：内存装不下时，到底该用常驻还是 LES？ ---------------------------------------
MEASURED = {
    "roomy": ("8.4~9.3 t/s（常驻）", "WSL2 / ext4 NVMe / 15 GiB，3 次中位数（docs/xos-consistency.md）"),
    "overflow": ("2.8~3.5 t/s（LES 关预取）", "cgroup 4 GiB / 9.1 GB 模型，3 次中位数（docs/linux-lowmem-regime.md）"),
}


def choose_config(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    """返回 (regime, 推荐配置, 期望区间, 依据, 说明)。三段划分，缺测的档不外推点值。"""
    read_s, ratio, tight, _ = judge(bw_mbps, compute_ms, avail_gib, resident_gib)
    overflows = avail_gib < resident_gib
    if not tight:
        return ("roomy", "常驻（resident）", *MEASURED["roomy"],
                f"可用 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻，页缓存能兜住整模型："
                "常驻最快，LES 只会更慢（Win −33% / Linux −50%）。")
    if not overflows:
        return ("tight-fits", "常驻 + 关预取", "该档未做满额实测",
                "Windows `hold 12 GiB` 那组是人为逐出，不等价；这里只给方向",
                f"可用 {avail_gib:.1f} GiB = {avail_gib/resident_gib:.2f}x 常驻：装得下但没有 50% 余量，"
                "仍用常驻并关预取。要报点值必须实机复测这一档。")
    if ratio > RATIO_TH:
        return ("overflow-storage", "LES（slot bank）+ 关预取", *MEASURED["overflow"],
                f"装不下（{avail_gib:.1f} < {resident_gib:.1f} GiB）且盘主导（比值 {ratio:.1f} > {RATIO_TH:.0f}）："
                "只有 LES 能活，且预取必须关——同 4 GiB 预算开预取 16 实测 0.8 t/s，比关预取慢 4.25 倍。")
    return ("overflow-compute", "LES（slot bank）+ 开预取", "该组合未满额测量",
            "只给方向，不报点值",
            f"装不下，但盘不主导（比值 {ratio:.1f} <= {RATIO_TH:.0f}）：预取的读取能被计算盖住，"
            "应保持开启；绝对值请按 docs/ 里的协议实机复测。")


def choose_report(bw_mbps, compute_ms, avail_gib, resident_gib=RESIDENT_GIB):
    regime, pick, interval, basis, why = choose_config(bw_mbps, compute_ms, avail_gib, resident_gib)
    return (f"**{pick}**　期望：{interval}\n\n"
            f"档位 `{regime}`　依据：{basis}\n\n{why}")


def choose_selftest():
    """三段划分 + 内存闸的 6 条断言。"""
    cases = [
        ((414, 130, 32, 8.48), "roomy"),
        ((80, 130, 32, 8.48), "roomy"),          # 盘慢但内存够，仍常驻
        ((414, 130, 10, 8.48), "tight-fits"),    # 1.18x 常驻
        ((414, 130, 4, 8.48), "overflow-storage"),
        ((3000, 130, 4, 8.48), "overflow-compute"),
        ((414, 130, 7, 8.48), "overflow-storage"),
    ]
    ok = all(choose_config(b, c, a, r)[0] == want for (b, c, a, r), want in cases)
    gate_ok = (judge(4700, 130, 4, 8.48)[3] is True      # 内存紧时，超快盘也要关
               and judge(4700, 130, 32, 8.48)[3] is False)
    return ok and gate_ok
