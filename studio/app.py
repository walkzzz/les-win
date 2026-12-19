"""LES 判决器 —— 一个不跑模型的 Space，回答两个问题。

第一问：**要不要预取？** 不是靠感觉，而是一条与门，且内存是闸：

    内存紧（可用 < 1.5 x 常驻）        -> 关预取（带宽再快也不翻案）
    内存够                             -> 开预取（慢盘收益 +10% 以上，窗口越窄越大）

第二问：**这套配置该不该存在？** 内存装不下时，常驻和 LES 之间只有一条分界：

    可用 >= 1.5x 常驻  -> 常驻最快，LES 是净损失
    1.0x ~ 1.5x 常驻   -> 仍用常驻，但关预取（该档缺满额实测，只给方向）
    < 1.0x 常驻        -> LES 才成立；且预取必须关（4 GiB 实测 3.4 t/s vs 开预取 0.8 t/s）

这个 Space 不下载任何权重，只把判据摊开给你按。逻辑在 gate_logic.py（纯函数，可单独导入测试）。

数字来源：https://github.com/walkzzz/les-win
"""

import gradio as gr

from gate_logic import (BYTES_PER_TOKEN_MB, MEM_TH, RATIO_TH, RESIDENT_GIB, RSS_GIB,
                        choose_report, phase_diagram, report)

INTRO = f"""
# LES 判决器：预取开关 + 该不该用 LES

端侧 MoE 专家流式推理里，专家的权重放不进内存时只能边算边从闪存读。两个决定都别靠感觉：

**第一问（预取）** —— 内存是闸，带宽只是第二意见：

    内存紧（可用 < {MEM_TH:.1f} x 常驻 {RESIDENT_GIB:.2f} GiB）  -> 关预取
    内存够                                                  -> 开预取

每 token 读 {BYTES_PER_TOKEN_MB:.0f} MiB 专家权重（cap32 实测 643.7~650.9；cap48 是 520）。
只按带宽判会白扔收益（内存充裕时预取实测 +10%~+28%）；该关不关，会把读盘压到关键路径上。

**第二问（配置）** —— 装不下时才轮到 LES，而且此时必须关预取：

| 可用内存 / 常驻 | 结论 | 实测 |
|---|---|---|
| ≥ 1.5x | 常驻，最快 | 8.4~9.3 t/s（15 GiB / NVMe） |
| 1.0~1.5x | 常驻 + 关预取 | 该档缺满额实测，只给方向 |
| < 1.0x，盘主导 | LES + 关预取 | 2.8~3.5 t/s（4 GiB，2.13× 于常驻） |
| < 1.0x，盘主导，开预取 | 不要这么配 | 0.8 t/s，比关预取慢 4.25 倍 |

**这个 Space 不跑模型**，阈值与结论来自 [les-win](https://github.com/walkzzz/les-win) 在 8 组条件上的回归（0 冲突）。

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
