# les-win

**把 `llama.cpp-omni` 的分层专家流式推理（LES, Layer-wise Expert Streaming）从 Apple 独占搬到 x86/Windows，
并给"它到底跑得多快"这件事配一套可判定的测量装置。**

上游 LES 只在 macOS/Apple Silicon 上被验证过；在 Linux/Windows 上连编译都过不去，更没有任何工具能回答
"每 token 到底从盘上读了多少专家、命中率多少、预取值不值得开"。本仓库给出三件事：

| # | 产出 | 一句话 |
|---|---|---|
| 1 | `patches/` | 两枚补丁（三处修复）让 GCC/MinGW 下能构建、能加载 LES、流式时数值路径不被 CPU 权重重排打断 |
| 2 | `scripts/analyze_trace.py` | 上游有 `LLAMA_MOE_SWEEP` 的 dump，但**没有配套分析脚本**（文档提到的 `analyze_hits.py` 并不在仓库里）——这里补上 |
| 3 | `scripts/gate_ts.py` | 四态判决门禁：`PASS / FAIL / UNCERTAIN / PARTIAL`，退出码 `0/2/3/4`，装置没起来返回 `5` 且**不写报告** |

它不是"跑分脚本集合"。核心主张是：**在端侧，性能数字的可信度低于测量装置的可信度**，所以先把装置做实，
再谈优化。

## 关键结果（同机内比较，条件随数字一起报）

| 项 | 值 | 条件 |
|---|---|---|
| 逐 token 输出一致性 | 18 组对撞全 IDENTICAL，`text_sha = b64d117c192e6a46` | 同构建产物内（`llama-cli.exe` SHA256 `7a7ddd62…58b880`） |
| 跨 OS 一致性 | **同平台相同、跨平台不同**：Win 136 字符 / Linux 141 字符，第 61 字符处 `ask?` vs `continue?` | 同一颗 i5-12600KF、同一份源码 `313 (3a51920)`、同一组 flags，只是 MinGW 15.2 与 gcc 13.3 两个编译器；见 `docs/xos-consistency.md` |
| 冷态吞吐 | SATA HDD **0.80 t/s** ／ NVMe **3.9~5.8 t/s** | 换盘前后同一份代码，冷 = 写穿 20 GiB + fsync |
| 冷/暖比 | 0.688 / 0.690 / 0.692 / 0.730（四格） | 2 rep、ABBA；θ_cold = 0.35 |
| 读锚点 | 顺序热 4719 ／ 冲刷后立即 1025 ／ 静置 25 s 1466 ／ 随机 2 MiB QD1 414 MiB/s | NVMe 1.9 TB |
| 预取收益 | 暖态 cap32 **+28%**，cap48 **+1%**（噪声） | 冷态符号见 `notes/03` 4.2，已撤回首轮的 +16% |
| 争抢下预取 | 带宽压到 274 MiB/s（−93%）仍是 **+10%** | 说明"带宽单项"压不出负收益 |
| 判据 | `可用内存 < 0.5×常驻` 才关预取；`< 0.6×` 才换 LES（两阈值均为插值） | 4/5/5.5/6/7/8/10/15 GiB 八批实测；旧版「比值>10 **且** <1.5×」与「<0.75× 关预取」都被后续实验推翻，见 `docs/linux-memsweep.md` |
| Linux 可移植性 | 两枚补丁 `git apply --check` CLEAN、`git am` 干净落地；`ninja` **307/307** 通过；LES 路径给出 `total[decode] miss=5044 bytes=9148.8 MiB pread=14303 ms`、单层 1.2~3.9 GiB/s、`zerocopy 99.5%` | Ubuntu 24.04 / WSL2、gcc 13.3.0、ext4 NVMe、`version: 313 (3a51920)` |
| Linux 低内存 regime | 首次（2026-12-19 上午）**LES 3.4 t/s vs 常驻 1.6 t/s**，主缺页 2.6 k vs 56 k；同日复测同格只有 **2.0 对 1.7**（见下条"内存扫描"） | cgroup v1 `memory.limit_in_bytes=4 GiB`、`swappiness=0`、9.1 GB 模型、各 3 次取中位数；见 `docs/linux-lowmem-regime.md` |
| 门禁在 Linux 端到端 | `acceptance` IDENTICAL（62 字符、PPL 18.8298 gap 0.000%）；`gate_ts` 8 次运行 `text_sha` 全 `0eca9d5c53ac9a84`，判决 **UNCERTAIN**（首 rep 冷读导致 `c32-nopf` 自重复性 47.9% > 25%） | 全链不是 selftest；UNCERTAIN 是装置拒绝把噪声平均成结论，`docs/xos-consistency.md` 末节 |
| 判决表（可执行） | `scripts/decide_config.py`：给定可用内存 + 读锚点，输出 regime（roomy / tight-fits / overflow-storage / overflow-compute）、推荐配置、预取开关与**带出处的区间**；窄带与未测格显式标「外推，不是该档测量值」 | 判据与 `gate_ts.py`、`studio/gate_logic.py` 同源；9 条 `--selftest` 进 CI；见 `docs/decision-table.md` |
| 内存扫描（4~15 GiB，八批） | 换班点夹在 **5.5~7 GiB**：5 GiB LES 3.8 对常驻 1.3、7 GiB 常驻 5.6 对 LES 4.7（区间不重叠）；批 8 复测 5.5 GiB 平手、6/7 GiB 常驻中位数 0.68×（区间重叠）；6/8 GiB 打平、**10 GiB 常驻 4.8 对 2.5**；主缺页在 10 GiB 从 8 k 掉到 **130**。**4 GiB 的 2.13× 未复现**（复测 LES 2.0 对 1.7）。**预取解耦后符号翻转**：同 bank 下 5 GiB +24%、8 GiB +23%、15 GiB +91%，6 GiB 各批互斥 ⇒ 关预取线从 0.75× 收到 0.5× | cgroup v1 限内存、swappiness=0、每次 drop_caches；6/8/10 GiB n=5、5/7 GiB n=3、6/7 GiB 另有两批 ABBA（批 7 les64 列误标，批 8 修正）；见 `docs/linux-memsweep.md` |
| 批次漂移 | 同 (内存, 配置) 跨批最多差 **2.8×**（7 GiB 常驻 5.6 → 2.2） | 因此表格按批分块、跨批只比方向，不比起绝对值 |

**Linux 侧一并报的吞吐口径**（每格 3 次、`n=32`、`t=6`、遥测关）：内存充裕时（15 GB 可容纳 9.1 GB 模型、
页缓存吃住）常驻 8.60 t/s、LES 4.30 t/s（−50%）；同机 Windows 常驻 9.60、LES 6.40（−33%）；
**把 cgroup 压到 4 GiB 让模型装不下之后方向反转**：LES 3.4 t/s vs 常驻 1.6 t/s，主缺页差 22 倍；
同日复测同格只剩 2.0 对 1.7（区间重叠），所以这一格只能报"不劣于"，不能报倍数。
一句话：LES 不是"更快"，是"内存装不下时更不烂"。旧数字 2.5~2.9 t/s 是开着
`LLAMA_MOE_LOG_EVERY_STEP=1` 测的，已作废。

**判据的反面也测了，而且被自己推翻过一次**：4 GiB 里开预取 16，第一次只剩 **0.8 t/s**（关预取 3.4），
同日复测是 1.6 对 2.0——方向一致、幅度差 5 倍。把 slot bank 固定（都 64）之后，5/8 GiB 的预取是
**+24% / +23%**、15 GiB 是 **+91%**，只有 4 GiB 仍为负。所以"内存低于 0.75× 就关预取"这条线是错的，
收到 **0.5×**，只守 4 GiB 那一格。

**一张表里最容易骗人的是批**：同一个 (内存, 配置)，批 3 测 7 GiB 常驻是 5.6 t/s，批 7 的 ABBA 只有 2.2。
所以本仓所有内存表都按批分块；跨批只允许比方向，谁要是把两次不同批次的中位数相减得出"19% 提升"，
那不是发现，是排班。

**一处必须一起报的坑**：默认 PPL 考卷是同一句重复，`-c 512` 得 1.8184、`-c 1024` 得 **1.0013**——分数掉 45%
只因重复句被锁定。换 12 002 字散文后四格全 **18.1383**。所以绝对 PPL 必须连考卷一起报。

## 快速开始

```powershell
git clone https://github.com/walkzzz/les-win.git
cd les-win
python scripts\apply_patches.py --upstream https://github.com/tc-mb/llama.cpp-omni --dest D:\les\src\llama.cpp-omni
powershell -File scripts\build.ps1 -Src D:\les\src\llama.cpp-omni -Build D:\les\build
python scripts\gate_ts.py --selftest          # 12 例判决逻辑回归，不需要模型
```

**这两条命令当场跑过**，不是"照着文档应该能跑"：空目录 clone 上游 `76819dd` → 两枚补丁 `git am` 干净落地
→ `[303/303]` 构建全绿，三目标产出。记录与产物哈希见 [`docs/repro-clean-clone.md`](docs/repro-clean-clone.md)。

> 那里的哈希和 `notes/01` 记的不一样，**这是对的**：Release 构建把源文件路径编进断言字符串，换个 checkout
> 目录产物就不同。SHA256 只用来回答"这次测的是哪个产物"，不能跨机器/跨目录当同一份二进制的证据。

完整复现（含模型、盘、内存 hold）见 [`QUICKSTART.md`](QUICKSTART.md)。不想碰权重就先开
[`notebooks/les_gate_repro.ipynb`](notebooks/les_gate_repro.ipynb)：5 个单元，CPU 几分钟，验证判决逻辑与已录证据自洽。

## 两处落点（赛事要求双开源、互附链接）

| 位置 | 是什么 |
|---|---|
| GitHub `walkzzz/les-win`（本仓） | 主仓：补丁、脚本、证据、文档、CI |
| 魔搭 [`MScope622614/les-win-repro`](https://modelscope.cn/models/MScope622614/les-win-repro) | 模型侧落点（已发布、public/MIT）：模型卡 + `les-win-repro-pack.zip`（2.05 MB，523 文件）+ 单独 notebook；不托管 9.1 GB 权重 |
| 魔搭 [`MScope622614/les-win-gate`](https://modelscope.cn/studios/MScope622614/les-win-gate) | 创空间（已部署运行）：**不跑模型**的「预取判决器」demo，把与门判据摊开给人按（CPU basic 即可） |

发布用一条命令，见 [`docs/modelscope.md`](docs/modelscope.md)：`python scripts\publish_modelscope.py`。

## 目录

| 路径 | 内容 |
|---|---|
| `patches/` | `0001` 移植（MinGW 可移植性 / CPU alloc-only buft），`0002` 流式时关 CPU 权重重排 |
| `scripts/` | 判据查表 `decide_config.py`、内存扫描汇总 `mem_sweep_summary.py`、门禁 `gate_ts.py`、追踪分析 `analyze_trace.py`、冷/暖比 `cold_ratio.py`、低内存 `lowmem_cold.py`、判据回归 `judge_prefetch.py`、预取 ABBA `prefetch_hold.py`、发布 `publish_modelscope.py`、跨 OS 对撞 `xos_compare.py` 与复跑汇总 `xos_bench_summary.py`，`linux-sweep/` 八批扫描脚本，以及历史探针 |
| `notebooks/` | `les_gate_repro.ipynb`：12 例判决逻辑回归 + 读回真实门禁报告 + 判据相图，不需要模型 |
| `studio/` | 魔搭创空间源码：`app.py`（Gradio，**两问**：要不要开预取 / 该不该用 LES）+ `gate_logic.py`（纯函数，可单测，`choose_selftest()` 进 CI） |
| `modelscope/` | 模型侧模型卡 |
| `notes/` | 01 构建与基线 · 02 上游反馈草稿 · 03 换盘与复现 · 04 测量装置加固（6.1~6.13） |
| `evidence/` | 原始 JSON/日志：九轮门禁报告、冷/暖比、低内存、PPL 考卷对照、`xos/`（跨 OS 四跑日志 + `summary.json` + 对撞输出），附 `CHECKSUMS.txt` |
| `docs/` | `HANDOVER.md` 操作者交接、`repro-clean-clone.md` 干净复现记录、`modelscope.md` 魔搭侧交法、`xos-consistency.md` 跨 OS 一致性实测、`linux-lowmem-regime.md` 4 GiB 下的首次反超实验（复测未复现，已标注）、`android-smoke.md` 安卓侧"能编不能跑"的边界、`decision-table.md` 判决表与两轮被推翻的公开错误、`linux-memsweep.md` 4~15 GiB 八批扫描（含 bank 解耦与 ABBA）、`准出判据.md` 十条可判定验收项（AC-1..AC-10，每条带验证命令与当前证据） |
| `.github/workflows/gate.yml` | CI 只守逻辑（12 + 9 + 两问自测），不测模型；Windows 与 Linux 双平台 |

## 我们特意没做的事

负结果全部留在 `notes/` 里，因为它们比结论更能说明边界：

- **按层窗口**（`LLAMA_MOE_LAYER_WINDOWS`）不投入：只在 `LLAMA_MOE_DECODE_WINDOW` 已开时生效，且只设前者会
  "decode-cache: off" 然后全程 miss 照跑（0.7 t/s），不报错。
- **`--les-experts` 量化路径**走不通：产出 `@@@` 填充且缺 LES 元数据，只能走 `convert_les_gguf.py pack`。
- **`--direct-io` 在 Windows 是空操作**（`src/llama-mmap.cpp:86`），控缓存只能靠冲刷或 hold 内存。
- **cap 32 反快 cap 48** 那组已撤回：是 page cache 噪声。
- **跨 OS bitwise 一致**：已实测否定，不要再承诺。同一份源码、同一颗 CPU、同一组 flags，换编译器就在第 61
  个字符分叉（见 `docs/xos-consistency.md`）。能承诺的是"同构建产物内逐 token 相同"。
- **开着 `LLAMA_MOE_LOG_EVERY_STEP=1` 测吞吐**：每步一行 `[les] decode ...` 会吃掉一半吞吐（Windows 6.4 → 2.5 t/s）。

## 上游归属

本项目**不是** `llama.cpp` / `llama.cpp-omni` 的 fork，而是以补丁 + 工具形式叠加在上游之上的独立项目：

- 上游：`https://github.com/tc-mb/llama.cpp-omni`（基线 commit `76819dd`），MIT。
- 补丁里的改动按上游条款同样以 MIT 提供；`patches/` 保留 `git format-patch` 的原始署名与提交信息。
- 模型：`MiniCPM5-15B-A2.5B`（面壁智能），不在本仓库分发。

## 状态

用于魔搭 AI 公开赛 2027 · 方向七 端侧 AI · 课题 7.3「端侧 MoE 专家流式推理的软硬协同优化」。
当前进度：移植与一致性已收口，测量装置已能出四态判决；魔搭与 GitHub 两侧均已发布、互附链接；
**Linux 侧已从"未验证"变为"已构建、已跑通"**（两枚补丁干净落地、`llama-cli`/`llama-perplexity` 构建通过，
跨 OS 对撞给出"同平台相同、跨平台第 61 字符分叉"的明确口径，见 `docs/xos-consistency.md`）；
下一步是把 `LLAMA_MOE_SWEEP` 的 trace 做成离线仿真器的输入，做"内存预算 → 最优配置"的决策表。
路线见 `notes/04` 与仓库 issue。
