---
license: mit
tags:
  - moe
  - edge-ai
  - llama.cpp
  - streaming
  - measurement
---

# les-win-repro：LES 端侧专家流式推理的复现资产

**这不是权重仓库。** 这里放的是一套可复现的**补丁、脚本、证据与判据**，用来回答一个问题：

> MoE 的专家权重放不进端侧内存时，从闪存流式读取到底能做到多少吞吐，以及**缓存、预取、调度该怎么定**。

权重（MiniCPM5-15B-A2.5B，Q4_K_M，9.1 GB）不在这里——那是上游的事，本仓库不托管 9 GB 二进制。

- 代码主仓（GitHub，赛事交付形态）：<https://github.com/walkzzz/les-win>
- 交互 demo（创空间）：<https://modelscope.cn/studios/MScope622614/les-win-gate>
- 上游：`tc-mb/llama.cpp-omni` @ `76819dd4b11132bc73cb0a5c0855571a6ea3999f`（MIT）

## 包里是什么

| 路径 | 内容 |
|---|---|
| `patches/` | 两枚补丁：①移植到非 Apple 主机（三处根因修复）②流式期间关闭 CPU 权重重排 |
| `scripts/` | 46 个脚本：`gate_ts.py`（四态门禁）、`analyze_trace.py`（专家读盘追踪）、`cold_ratio.py`、`judge_prefetch.py` 等 |
| `evidence/` | 一次完整实验的原始日志、门禁 JSON、`CHECKSUMS.txt`（可逐文件校验） |
| `notebooks/les_gate_repro.ipynb` | 不开模型就能跑：12 例判决逻辑回归 + 读回真实门禁报告 + 判据相图 |
| `docs/decision-table.md` | 两问拆解（该不该用 LES / 要不要预取）、常驻口径 8.48 vs RSS 12.7、一处已修的公开错误 |
| `docs/linux-memsweep.md` | 4~15 GiB 八批内存扫描：换班点、打平档、预取符号、以及三条口径限制 |
| `docs/准出判据.md` | 十条可判定验收项（AC-1..AC-10）：构建、逐 token 一致、PPL 六路径同值、阈值两侧同号、证据哈希、双开源同步、实验口径；每条带验证命令与当前证据 |
| `docs/` | `HANDOVER.md`（口径与负结果）、`repro-clean-clone.md`（干净目录复现记录） |

## 三分钟验证（不需要权重）

```bash
git clone https://github.com/walkzzz/les-win
cd les-win
python scripts/gate_ts.py --selftest     # 12 例判决逻辑，退出码 0
```

或者直接打开 `les_gate_repro.ipynb`。这两件事都不碰模型、不碰盘，只验证**判决逻辑与已录证据自洽**。

## 关键结果（随条件报，勿外推）

| 量 | 值 | 条件 |
|---|---|---|
| 逐 token 一致 | 四配置 `chars=1089` 全 `IDENTICAL` | 同机、同构建、greedy、seed 42 |
| PPL 差 | −0.16%（1.8419 → 1.8389） | 散文考卷，`-c 1024` |
| 冷态吞吐 | 0.80 t/s | HDD |
| 冷态吞吐 | 3.9~5.8 t/s | NVMe |
| 内存受限（12 GiB hold） | 0.2~0.5 t/s | 仅量级可读，0.1 t/s 打印分辨率不足以比大小 |
| 预取判据 | 只看内存：可用 < 0.5× 常驻 才关；带宽只解释收益 | 八批扫描 + `--selftest` 9 例进 CI；旧版「带宽>10 且 <1.5×」与「<0.75×」均已撤回 |
| Linux 可移植 | 两补丁 CLEAN 落地、`ninja` 307/307；LES 单层 1.2~3.9 GiB/s、`zerocopy 99.5%` | Ubuntu 24.04/WSL2、gcc 13.3、ext4 NVMe |
| 跨 OS 一致性 | **同平台相同、跨平台不同**：Win 136 字符 / Linux 141 字符，第 61 字符分叉 | 同一颗 CPU、同一组 flags，只换编译器（MinGW 15.2 vs gcc 13.3） |
| Linux 低内存 | LES **2.0 t/s** vs 常驻 **1.7 t/s**：4 GiB 下 LES 不劣于常驻；早前一次测得 3.4 对 1.6（2.13×）**未复现** | cgroup 4 GiB、9.1 GB 模型装不下、n=3；两次会话差 1.7× |
| 紧内存开预取（反事实） | 4 GiB 开预取 16 → **0.8 t/s**（首次）／1.6 t/s（复测），关预取 3.4／2.0；缺页 88 k 对 2.6 k | 预取为负只锁在 4 GiB（0.47×）这一格，5 GiB 已翻正（同 bank +24%） |
| 判决表（可执行） | 给定可用内存 + 读锚点 → regime / 推荐配置 / 预取开关 / **带出处的区间**；窄带与未测格显式标「外推」 | `python scripts/decide_config.py --avail-gib 4`；9 条 `--selftest` 进 CI |
| 内存扫描（4~15 GiB，八批） | 换班点夹在 5.5~7 GiB：5 GiB LES 3.8 对常驻 1.3、7 GiB 常驻 5.6 对 LES 4.7（区间不重叠）；批 8 复测 5.5 GiB 平手、6/7 GiB 常驻 0.68×（区间重叠）；6/8 GiB 打平、10 GiB 常驻 4.8 对 2.5；主缺页 8 k → 130 | `docs/linux-memsweep.md`；同 (内存,配置) 跨批最多差 2.8×，故表格按批分块 |

内存充裕时方向相反（Linux 常驻 8.60 / LES 4.30 t/s）——所以口径是：**LES 不是更快，是内存装不下时更不烂。**

## 特意没做的事（写在明处，免得后来者重走）

- ~~没做 Linux 构建~~ **已补**：两枚补丁在 Linux 上干净落地、`llama-cli`/`llama-perplexity` 构建通过，LES 路径真跑出统计；
  但**跨 OS bitwise 一致已被实测否定**（同一份源码换编译器就在第 61 个字符分叉），所以只承诺"同构建产物内逐 token 相同"；
- Android 只做到"能编"（NDK 27.2 / api-28 / bionic / 297/297），**没有 emulator 也就没有运行验证**，不作为性能证据；
- 没做预训练预测器（数据量不够，拟合不出可信曲线）；
- 没做按层窗口（`LLAMA_MOE_LAYER_WINDOWS` 必须在 `LLAMA_MOE_DECODE_WINDOW` 已开时才有意义，单独设会静默全程 miss）；
- 没有 Windows 冷读（`--direct-io` 在 Windows 上是空操作，绕不过页缓存）；
- 没定 cap 24 字节口径（证据不足，宁可不写）。

## 引用与归属

补丁是对 `tc-mb/llama.cpp-omni`（MIT）的派生，版权归上游作者；本仓库新增的脚本、证据与文档同样以 MIT 发布，
见 `LICENSE` / `NOTICE`。如果你用这套装置做端侧测量，欢迎开 issue 报你的盘与内存组合——**尤其是与这里结论相反的情况**。
