# LES 判决器（创空间）

一个**不跑模型**的 Space：把端侧 MoE 专家流式推理里两个决定摊开，参数可调，判决实时翻。

**第一问：要不要开预取？** 只看内存（带宽只解释收益）：

```
可用内存 < 0.5 x 常驻   ->  关预取（唯一反复为负的是 4 GiB = 0.47x）
否则                    ->  开预取（同 bank：5 GiB +24%、8 GiB +23%、15 GiB +91%；7/10 GiB 中性）
```

**第二问：该用常驻还是 LES？**

| 可用 / 常驻(8.48 GiB) | 结论 | 实测 |
|---|---|---|
| ≥ 1.5x（≥12.7 GiB） | 常驻，最快 | 8.4~9.3 t/s（15 GiB） |
| 1.0~1.5x | 常驻 | 4.8 对 2.5 t/s（10 GiB，n=5） |
| 0.6~1.0x | **打平**，默认常驻 | 2.7 对 2.7（6 GiB）、2.9 对 2.9（8 GiB）；ABBA 批四配置 1.4~2.2 |
| < 0.6x | LES（< 0.5x 才关预取） | 5 GiB 3.8 对 1.3（批 3）；4 GiB 2.0 对 1.7（复测，2.13x 未复现） |

`0.6` 与 `0.5` 是插值（0.6 夹在 5 GiB 的 LES 胜与 7 GiB 的常驻胜之间，0.5 夹在 4 GiB 的负与 5 GiB 的正之间），不是测量值。

## 为什么值得单独做一个 demo

判据是这个项目里唯一一条**可以直接被别人用**的结论：它不依赖我的机器、我的盘、我的模型，
只依赖四个能测的量（每 token 读盘字节、有效带宽、计算时间、可用内存）。

第一版写成"带宽 > 10 **且** 内存紧"的与门，又用 1.5x 当内存线；后来三批实验把它一路推翻到只剩"内存一条线"：
4 GiB 反事实说明带宽没有否决权，6~14 GiB 扫描说明 8~10 GiB 开预取其实中性，
而把 slot bank 固定之后 5/8/15 GiB 的预取全是正的——所以关预取的线从 0.75x 收到 0.5x，
只守 4 GiB 那一格；换 LES 的线仍是 0.6x（夹在 5 GiB 的 LES 胜与 7 GiB 的常驻胜之间）。见 `docs/linux-memsweep.md`。
**批次漂移比配置效应大**（同格跨批最多 2.8x），所以这个 demo 只承诺方向，不承诺点值。

## 文件

- `app.py` —— Gradio 界面，两问各一组滑杆，所有判断走 `gate_logic`
- `gate_logic.py` —— 纯函数（`judge` / `report` / `phase_diagram` / `choose_config` / `choose_selftest`），无 gradio 依赖
- `requirements.txt` —— 只有 gradio

本地跑：`pip install -r requirements.txt && python app.py`

## 口径说明

- 每 token 读盘量 **644 MiB**（cap32 实测 643.7~650.9；cap48 是 520）。
  **注意**：第一版这里写的是 51.3 MB（小 12.5 倍），会把低带宽格子误判成"开预取"，已修正并加了 CI 断言；
- 常驻 8.48 GiB = 模型文件 + slot 表；进程实测 RSS 12.7 GiB（含 KV 与缓冲）。
  两者数值上满足 `1.5 × 8.48 = 12.72 ≈ 12.7`，所以"1.5 倍余量"和"RSS 刚好装下"是同一条边界；
- 带宽锚点（随机 2 MiB QD1 414 MB/s、争抢 274 MB/s、顺序热读 4700 MB/s）与阈值 10 / 1.5x 都来自
  [les-win](https://github.com/walkzzz/les-win) 的实机测量与 8 组条件回归，不是这个 demo 拟合的；
- 计算时间默认 130 ms/token（本机实测），换机器请填实测值——判据只有在四个量都来自同一台机器时才有意义。

## 部署注意（吃过两次）

1. **容器不热加载**：上传新 `app.py` 后文件列表已是新 sha，app host `/config` 仍是旧版，要触发一次重建。
   平台开放的接口是 `POST /openapi/v1/studios/{ns}/{name}/deploy`（状态 `GET .../studios/{ns}/{name}`，
   日志 `.../logs/{build|run}`）；早先记录的 `/api/v1/studio/.../restart` 全 404 是路径猜错，不是没有接口。
2. **两侧 gradio 版本必须一致**：空间配置里的 `sdk_version` 决定前端去 CDN 取哪个 bundle，
   容器内 pip 装的 gradio 是后端；两者错位时 `/config` 仍 200，但页面一直停在「加载中…」，后端本身没坏。
   本 Space 在 `requirements.txt` 钉 `gradio==5.49.1`，空间 sdk_version 也 PATCH 到 5.49.1，两边对齐。

验收看两点：`/config` 约 24.8 KB（含 `0.50`、`644`）；首页 HTML 内嵌 `sdkVersion` 与 `/config` 的 `version` 同号。
只看字节数会漏掉版本错位这种加载页。

## 它不证明什么

不证明某块盘该关预取（那要实机跑四组，见 `QUICKSTART.md`）；不证明端侧最优 cap；
不证明跨机器逐 token 一致。这些都写在仓库的 README 和 `docs/HANDOVER.md` 里。
