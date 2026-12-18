# LES 预取判决器（创空间）

一个**不跑模型**的 Space：把端侧 MoE 专家流式推理里"要不要预取"的那条与门摊开，参数可调，判决实时翻。

```
关预取  <=>  读盘时间 / 计算时间 > 10   且   可用内存 < 1.5 x 常驻
```

## 为什么值得单独做一个 demo

这条判据是这个项目里唯一一条**可以直接被别人用**的结论：它不依赖我的机器、我的盘、我的模型，
只依赖四个能测的量（每 token 读盘字节、有效带宽、计算时间、可用内存）。把两个条件拆开看，
就知道为什么"一刀切关预取"和"一刀切开预取"都会掉性能：

| 条件 | 只满足它 | 两个都满足 |
|---|---|---|
| 盘慢（比值 > 10） | 内存宽裕时关预取＝白扔 +10%~+28% | 关 |
| 内存紧（< 1.5x 常驻） | 快盘上关预取＝把能盖住的读盘暴露出来 | 关 |

## 文件

- `app.py` —— Gradio 界面，纯 UI，所有判断走 `gate_logic`
- `gate_logic.py` —— 纯函数（`judge` / `report` / `phase_diagram`），无 gradio 依赖，可单独 import 测试
- `requirements.txt` —— 只有 gradio

本地跑：`pip install -r requirements.txt && python app.py`

## 口径说明

- 每 token 读盘量 51.3 MB 来自 `convert_les_gguf.py pack` 的几何：27 层 × 160 专家 top-16，Q4_K_M；
- 常驻 8.48 GiB 是模型常驻部分 + slot 表；
- 带宽锚点（随机 2 MiB QD1 414 MB/s、争抢 274 MB/s、顺序热读 4700 MB/s）与阈值 10 / 1.5x 都来自
  [les-win](https://github.com/walkzzz/les-win) 的实机测量与 8 组条件回归，不是这个 demo 拟合的；
- 计算时间的默认值 60 ms/token 是**占位**，换机器请填实测值——判据只有在四个量都来自同一台机器时才有意义。

## 它不证明什么

不证明某块盘该关预取（那要实机跑四组，见 `QUICKSTART.md`）；不证明端侧最优 cap；
不证明跨机器逐 token 一致。这些都写在仓库的 README 和 `docs/HANDOVER.md` 里。
