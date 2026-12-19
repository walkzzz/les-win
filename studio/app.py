"""LES 判决器 —— 一个不跑模型的 Space，回答两个问题。

第一问：**要不要预取？** 只看内存（带宽只解释收益）：

    可用 < 0.5 x 常驻   -> 关（唯一反复为负的是 4 GiB = 0.47x）
    否则                -> 开（bank 固定后：5 GiB +24%、8 GiB +23%、15 GiB +91%，7/10 GiB 中性）

第二问：**该用常驻还是 LES？** 按"可用 / 常驻"四档：

    >= 1.5x   -> 常驻（有余量）
    1.0~1.5x  -> 常驻（10 GiB 实测 4.8 vs LES 2.5）
    0.6~1.0x  -> 打平（6/7/8 GiB；ABBA 批四配置 1.4~2.2），默认常驻
    < 0.6x    -> LES（5 GiB 3.8 对 1.3；4 GiB 复测不复现 2.13x）

这个 Space 不下载任何权重，只把判据摊开给你按。逻辑在 gate_logic.py（纯函数，可单独导入测试）。

数字来源：https://github.com/walkzzz/les-win
"""

import gradio as gr

from gate_logic import (BYTES_PER_TOKEN_MB, MARGIN, PF_OFF, RESIDENT_GIB, RSS_GIB,
                        choose_report, phase_diagram, report)

INTRO = f"""
# LES 判决器：预取开关 + 该不该用 LES

端侧 MoE 专家流式推理里，专家的权重放不进内存时只能边算边从闪存读。两个决定都别靠感觉：

**第一问（预取）** —— 只看内存，带宽只解释收益：

    可用内存 < {PF_OFF:.2f} x 常驻（{PF_OFF*RESIDENT_GIB:.1f} GiB）  -> 关预取
    否则                                                    -> 开预取

每 token 读 {BYTES_PER_TOKEN_MB:.0f} MiB 专家权重（cap32 实测 643.7~650.9；cap48 是 520）。
实测（把 slot bank 固定之后）：4 GiB 开预取 −20%~−76%；5 GiB +24%、8 GiB +23%、15 GiB +91%；7/10 GiB 中性。

**第二问（配置）** —— 按"可用 / 常驻"四档：

| 可用 / 常驻(8.48 GiB) | 结论 | 实测 |
|---|---|---|
| ≥ {MARGIN:.1f}x（≥12.7 GiB） | 常驻，最快 | 8.4~9.3 t/s（15 GiB / NVMe） |
| 1.0~1.5x（8.5~12.7 GiB） | 常驻 | 4.2~5.6 t/s（10 GiB，n=5） |
| 0.6~1.0x（5.1~8.5 GiB） | **打平**，默认常驻 | 2.7 对 2.7（6 GiB）、2.9 对 2.9（8 GiB）；ABBA 批四配置 1.4~2.2 |
| < 0.6x（<5.1 GiB） | LES；< 0.5x 才关预取 | 5 GiB 3.8 对 1.3（批 3）、4 GiB 2.0 对 1.7（复测） |

**这个 Space 不跑模型**，阈值来自 [les-win](https://github.com/walkzzz/les-win) 的实机扫描（`docs/linux-memsweep.md`）。
`0.6` 与 `{PF_OFF}` 是插值（0.6 夹在 5 GiB 的 LES 胜与 7 GiB 的常驻胜之间；0.5 夹在 4 GiB 的负与 5 GiB 的正之间），不是测量值。
**同一 (内存, 配置) 跨批次能差 2.8x**，所以这里只承诺方向，不承诺点值。

口径：`常驻` 这里指模型文件 + slot 表 = {RESIDENT_GIB:.2f} GiB；进程实测 RSS 是 {RSS_GIB} GiB（含 KV 与缓冲），
换用后者边界会右移，判据会更容易判"紧"。
"""

FOOT = """
---

**它不证明什么**：不证明某块盘该关预取（那要实机跑四组），不证明端侧最优 cap，也不证明跨机器一致。
这四组协议在仓库的 `QUICKSTART.md`、`notebooks/les_gate_repro.ipynb` 里。

证据与代码：GitHub [walkzzz/les-win](https://github.com/walkzzz/les-win) ｜ 魔搭模型仓库
[MScope622614/les-win-repro](https://modelscope.cn/models/MScope622614/les-win-repro)
"""


def wire(bw, compute, avail, resident, out, grid):
    for comp in (bw, compute, avail, resident):
        comp.change(report, [bw, compute, avail, resident], out)
        comp.change(phase_diagram, [compute, avail, resident], grid)


def wire_choose(bw2, compute2, avail2, resident2, out2):
    for comp in (bw2, compute2, avail2, resident2):
        comp.change(choose_report, [bw2, compute2, avail2, resident2], out2)


with gr.Blocks(title="LES 判决器") as demo:
    gr.Markdown(INTRO)
    gr.Markdown("## 第一问：这个盘上要不要开预取")
    with gr.Row():
        with gr.Column():
            bw = gr.Slider(10, 6000, value=250, step=10, label="有效读带宽 (MB/s)",
                           info="随机 2 MiB QD1 实测 414；争抢降到 274；顺序热读 4700")
            compute = gr.Slider(5, 500, value=130, step=5, label="计算时间 (ms/token)",
                                info="换成你自己那台机器的实测值，判据才有意义（本机实测 130）")
            avail = gr.Slider(4, 64, value=12, step=0.5, label="可用内存 (GiB)")
            resident = gr.Slider(4, 32, value=RESIDENT_GIB, step=0.01, label="常驻内存 (GiB)",
                                 info="模型常驻 + slot 表；MiniCPM5-15B-A2.5B Q4_K_M 约 8.48（RSS 12.7）")
        with gr.Column():
            out = gr.Markdown()
            grid = gr.Markdown()

    gr.Markdown("## 第二问：这套内存下，该用常驻还是 LES")
    with gr.Row():
        with gr.Column():
            bw2 = gr.Slider(10, 6000, value=414, step=10, label="有效读带宽 (MB/s)")
            compute2 = gr.Slider(5, 500, value=130, step=5, label="计算时间 (ms/token)")
            avail2 = gr.Slider(4, 64, value=4, step=0.5, label="可用内存 (GiB)")
            resident2 = gr.Slider(4, 32, value=RESIDENT_GIB, step=0.01, label="常驻内存 (GiB)")
        with gr.Column():
            out2 = gr.Markdown()

    wire(bw, compute, avail, resident, out, grid)
    wire_choose(bw2, compute2, avail2, resident2, out2)
    demo.load(report, [bw, compute, avail, resident], out)
    demo.load(phase_diagram, [compute, avail, resident], grid)
    demo.load(choose_report, [bw2, compute2, avail2, resident2], out2)
    gr.Markdown(FOOT)

if __name__ == "__main__":
    demo.launch()
