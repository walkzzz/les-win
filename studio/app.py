"""LES 预取判决器 —— 一个不跑模型的 Space。

MoE 的专家权重放不进端侧内存时，只能边算边从闪存读；此时"要不要预取"不是靠感觉，而是一条与门：

    关预取  <=>  读盘时间/计算时间 > 10  且  可用内存 < 1.5 x 常驻

这个 Space 只做一件事：把这条判据摊开给你按着玩，参数全部可改，不下载任何权重。
判据逻辑在 gate_logic.py（纯函数，可单独导入测试）。

数字来源：https://github.com/walkzzz/les-win
"""

import gradio as gr

from gate_logic import (BYTES_PER_TOKEN_MB, MEM_TH, RATIO_TH, RESIDENT_GIB,
                        phase_diagram, report)

INTRO = f"""
# LES 预取判决器

端侧 MoE 专家流式推理里，「要不要预取」是一条**与门**，不是单条件：

    关预取  <=>  读盘时间/计算时间 > {RATIO_TH:.0f}   且   可用内存 < {MEM_TH:.1f} x 常驻

每 token 读 {BYTES_PER_TOKEN_MB} MB 专家权重。只满足一个条件就关，会白扔收益（内存充裕时预取实测 +10%~+28%）；
该关不关，会把读盘暴露到关键路径上。

**这个 Space 不跑模型**，只把判据摊开给你按。阈值与结论来自 [les-win](https://github.com/walkzzz/les-win)
在 8 组条件上的回归（0 冲突），不是这里拟合出来的。
"""

FOOT = """
---

**它不证明什么**：不证明某块盘该关预取（那要实机跑四组），不证明端侧最优 cap，也不证明跨机器一致。
这些在仓库的 `QUICKSTART.md`、`notebooks/les_gate_repro.ipynb` 里。

证据与代码：GitHub [walkzzz/les-win](https://github.com/walkzzz/les-win) ｜ 魔搭模型仓库
[MScope622614/les-win-repro](https://modelscope.cn/models/MScope622614/les-win-repro)
"""


def wire(bw, compute, avail, resident, out, grid):
    for comp in (bw, compute, avail, resident):
        comp.change(report, [bw, compute, avail, resident], out)
        comp.change(phase_diagram, [compute, avail, resident], grid)


with gr.Blocks(title="LES 预取判决器") as demo:
    gr.Markdown(INTRO)
    with gr.Row():
        with gr.Column():
            bw = gr.Slider(10, 6000, value=250, step=10, label="有效读带宽 (MB/s)",
                           info="随机 2 MiB QD1 实测 414；争抢降到 274；顺序热读 4700")
            compute = gr.Slider(5, 500, value=60, step=5, label="计算时间 (ms/token)",
                                info="换成你自己那台机器的实测值，判据才有意义")
            avail = gr.Slider(4, 64, value=12, step=0.5, label="可用内存 (GiB)")
            resident = gr.Slider(4, 32, value=RESIDENT_GIB, step=0.01, label="常驻内存 (GiB)",
                                 info="模型常驻 + slot 表；MiniCPM5-15B-A2.5B Q4_K_M 约 8.48")
        with gr.Column():
            out = gr.Markdown()
            grid = gr.Markdown()
    wire(bw, compute, avail, resident, out, grid)
    demo.load(report, [bw, compute, avail, resident], out)
    demo.load(phase_diagram, [compute, avail, resident], grid)
    gr.Markdown(FOOT)

if __name__ == "__main__":
    demo.launch()
