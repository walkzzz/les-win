# 换机交接

W1 侦察阶段的可迁移资产都在这个包里。目标：在一台干净机器上从零复现全部结论，然后接续赛期工程。

包不含模型和构建产物，这两样必须在新机上重建 —— 原因见第二节。



***

## 一、包里有什么



| 目录            | 内容                                                   | 用途                           |
| ------------- | ---------------------------------------------------- | ---------------------------- |
| `notes/`      | `01-build-and-baseline.md`、`02-upstream-feedback.md` | 全部实测数据、根因分析、两条上游 issue 草稿    |
| `scripts/`    | 26 个 Python 脚本                                       | 打补丁、构建、一致性门禁、吞吐矩阵、PPL、内存受限复核 |
| `patches/`    | 两个 `.patch`                                          | 仓库的全部改动，`git am` 直接落         |
| `runs/`       | 5.1 MB 原始日志                                          | 每一张表的证据来源，含 gate JSON 报告     |
| `logs/`       | 0.8 MB                                               | 早期构建与冒烟日志                    |
| `README.md`   | 复现入口                                                 | 构建、模型准备、运行命令、四个坑             |
| `HANDOVER.md` | 本文件                                                  | 换机流程与自检                      |



***

## 二、包里没有的东西，以及为什么

**两枚 GGUF（共 17 GB）。** 原版 `MiniCPM5-15B-A2.5B-Q4_K_M.gguf`（8.49 GiB）需要从发布方重新下载；LES 版由 `tools/moe/convert_les_gguf.py pack` 从原版现场生成，别拷 —— 生成过程只做重排，结果是确定的，但传输 8 GB 比重跑一遍更慢。

`build/`**（192 MB）。** 编译产物和机器、编译器版本绑定。更要紧的是第八节的结论：同样的源码重编译一次，输出落点就会移动。跨机拷二进制既跑不起来（ABI 一致也许能跑），也破坏一致性论证的前提。

**上游仓库（605 MB）。** `git clone` 上游后 checkout `76819dd`，再 `git am` 两个补丁即可，不需要拷贝 `.git`。

**工具链。** 见第三节。



***

## 三、本机环境（新机对照用）



| 项      | 值                                             |
| ------ | --------------------------------------------- |
| CPU    | Intel i5-11400F，6 核 12 线程                     |
| 内存     | 32 GiB                                        |
| 系统     | Windows 11                                    |
| GCC    | 15.2.0 (x86\_64-posix-seh-rev0, MinGW-Builds) |
| 工具链路径  | `C:\ProgramData\mingw64\mingw64\bin`          |
| CMake  | 4.2.3                                         |
| Ninja  | 1.13.2                                        |
| Python | 3.14.7                                        |
| 模型盘    | SATA HDD，顺序写 111 MB/s                         |

门禁产物的 `llama-cli.exe` SHA256：`449204c89733f2876dda63dc56583aecf8cccdb8726d9455c5385859b9ff539a`

新机如果编译器版本不同，这个哈希一定不同，属于正常 —— 它只用于标记 "本次门禁用的是哪一份产物"。



***

## 四、新机五步

### 1. 装工具链

MinGW-w64 GCC（需要支持 `posix` 线程模型，`seh` 异常），CMake ≥ 3.28，Ninja，Python ≥ 3.10。



```
\$env:PATH = "<你的 mingw64>\bin;\$env:PATH"

gcc --version     # 应 >= 13
```

### 2. 仓库与补丁



```
git clone https://github.com/tc-mb/llama.cpp-omni.git

cd llama.cpp-omni

git checkout 76819dd

git checkout -b w1/portability-gcc-windows

git am <包里>/patches/0001-\*.patch <包里>/patches/0002-\*.patch

git log --oneline -3
```

预期看到两条提交：`port: build and run LES on non-Apple hosts`、`les: disable CPU weight repacking while the slot bank streams`。

补丁已包含 `scripts/patch_*.py` 的全部改动（含 Windows 上 `preadv` 的替代实现），**不要再跑那三个 patch 脚本**，它们会因找不到原文而报错。

### 3. 构建

必须 out-of-source，且只构建需要的目标：



```
cmake -S . -B D:\les\build -G Ninja -DCMAKE\_BUILD\_TYPE=Release

ninja -C D:\les\build -j 8 bin\llama-cli.exe bin\llama-perplexity.exe bin\llama-gguf.exe
```

不要跑裸 `ninja`。`tools/omni/perf/perf-duplex.cpp` 用了 POSIX `sigaction`，全量构建会在那里失败，且和主路径无关。

**换 winlibs 工具链时必加两个宏**（MinGW-Builds 不用加）。否则 `vendor/cpp-httplib/httplib.h` 会以 `_WIN32_WINNT` 太低为由直接 `#error`：

```
cmake -S . -B D:\les\build -G Ninja -DCMAKE_BUILD_TYPE=Release `
  "-DCMAKE_C_FLAGS=-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00" `
  "-DCMAKE_CXX_FLAGS=-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00"
```

### 4. 模型



```
\# 原版下载到 D:\les\models\\

python -m pip install gguf numpy   # 3.13 默认环境里没有这两个

python tools\moe\convert\_les\_gguf.py pack --model D:\les\models\MiniCPM5-15B-A2.5B-Q4\_K\_M.gguf --out D:\les\models\MiniCPM5-15B-A2.5B-Q4\_K\_M-les.gguf

python tools\moe\convert\_les\_gguf.py probe --packed D:\les\models\MiniCPM5-15B-A2.5B-Q4\_K\_M-les.gguf
```

`probe` 应报出：arch `minicpm5_moe`、layout\_version 1、expert\_major\_packed、n\_layer 27、bytes\_per\_slot\_total 51290112、每层 160 专家 /top-16。

**不要用&#x20;**`llama-quantize --les-experts`**。** 它产出的文件能加载、缓存也命中，但输出是重复填充字符，且缺 `les.moe.requires` / `les.moe.pipeline` 元数据。

### 5. 自检

见第六节。



***

## 五、路径不一致怎么办

脚本里 `D:\les` 是硬编码的（17 个文件）。新机若用别的盘符，一条命令改完：



```
cd <包>\scripts

Get-ChildItem \*.py | ForEach-Object {

&#x20; \$c = Get-Content $\_ -Raw -Encoding utf8

&#x20; Set-Content $\_ -Value \$c.Replace('D:\les', 'X:\les') -Encoding utf8 -NoNewline

}
```

`patch_cpu_alloc_only.py`、`patch_les_norepack.py` 里的 `E:\AA_WP` 指向旧仓库，这两个脚本在新机用不上（补丁已含改动），可以不管。



***

## 六、首次自检清单

按顺序跑，任一不过就不要往下。



| 步 | 命令                                            | 预期                                  |
| - | --------------------------------------------- | ----------------------------------- |
| 1 | `python scripts\gate.py`                      | 4 配置全 IDENTICAL，退出码 0，生成 JSON 报告    |
| 2 | `python scripts\gate_multi.py`                | 3 prompt × 3 配置 = 9/9 IDENTICAL     |
| 3 | `python scripts\acceptance.py`                | 四组全 IDENTICAL，ppl 分支数值与 resident 一致 |
| 4 | `python scripts\ppl_six.py`                  | 六条路径：2–6 同一个四位数（2026-12-26 本机 1.8184），1（resident+repack）是唯一偏离项 |
| 5 | `python scripts\scan_prefetch_consistency.py` | pf=0/8/16/24 四档全 IDENTICAL          |
| 6 | `python scripts\lowmem_probe.py`              | 受限下 t/s 明显低于 warm，pread 涨十几倍        |

第 4 步的绝对值新机可能不是 1.8383（编译器和 CPU 变了），**要看的是六条路径是否彼此相等**，以及开了 repack 的那条是否唯一偏离。



***

## 七、四条会让人白忙的坑



1. **旧数字不能直接比。** 本机历史上同一份代码只重编译一次，baseline 输出就从 1089 字符变成 1106 字符。所以 "逐 token 一致" 只在同构建产物内成立。新机必须自己重建 baseline，跨机只比 "同机内 LES 与 resident 是否一致"，不要拿本机的字符数或哈希去对。

2. **只构建所需目标。** 见第四节。

3. **中文 prompt 不能走 argv。** MinGW 的 `main()` 按 ANSI 代码页转换，中文进模型前就变成 U+FFFD。用 `-f` 传 UTF-8 文件。

4. `--direct-io`**&#x20;在 Windows 上是空操作。** 想控缓存只能靠冲刷或 hold 内存，别指望这个参数。

5. **空输出会伪装成"完美一致"。** 新 shell 里没把 `D:\les\toolchain\mingw64\bin` 放进 PATH，`llama-cli` 会因缺 DLL 瞬间退出（退出码 `-1073741511`），8 次运行全返回空串——于是 `text_sha` 全等、极差 0，门禁判 PASS。`gate_ts.py` 已加 R0 装置自检（`--version` 起不来就退出码 5、不写报告）、空输出判 FAIL、自己前置 PATH。**手写脚本时也要照抄这三条**，否则你测到的"一致"可能只是"什么都没跑"。

6. **同一个常数会漂成两个值。** 每 token 专家读取量曾在公开面上写成 `51.3 MB`（正确是 `644 MiB`，cap32），
   叠加旧版"与门"判据，低带宽格子会被误判成"开预取"。现在 CI 会同时跑 `decide_config --selftest`、
   `studio` 的 `choose_selftest()`，notebook 第 4 节也带断言；改这个数要四处一起改（`notes/01`、
   `scripts/judge_prefetch.py`、`studio/gate_logic.py`、notebook）。

7. **创空间上传 ≠ 生效，且前后端版本必须对齐。** 文件列表里 `app.py` 的 sha 已经是新的，容器仍跑旧代码；
   重建接口是 `POST /openapi/v1/studios/{ns}/{name}/deploy`（状态/日志接口同前缀），早先 `/api/v1/studio/.../restart`
   全 404 只是路径猜错。另一个坑：空间配置 `sdk_version` 与容器内 gradio 错位时，`/config` 仍 200，但页面一直
   停在「加载中…」；本 Space 两侧都钉 5.49.1。验收两条：`/config` 约 24.8 KB（含 `0.50`、`644`），且首页内嵌
   `sdkVersion` 与 `/config` 的 `version` 同号。见 `docs/decision-table.md` §五。



***

## 八、没做完的事



* **上游两条 issue 未提交。** 草稿在 `notes/02-upstream-feedback.md`。A 条（repack× 预取导致输出依赖 cache 宽度）改了默认行为，对方可能更愿意接受 "让回落读绕开 repack 副本" 的改法，提交前值得先想想措辞。

* ~~**GitHub 侧只有一个本地分支。**~~ **已上线（2026-12-18）。** 分支 `w1/portability-gcc-windows` 推在 `github.com/walkzzz/llama.cpp-omni`（upstream `tc-mb/llama.cpp-omni` 的 fork，基线 `76819dd`），四个提交：`port:` 移植 → `les:` 流式关 repack → `les-win:` 证据目录与 workflow → `les-win:` 判据可执行化。`les-win/` 里是与代码同仓的补丁、门禁脚本与四份笔记。**CI 已真跑通两次**：`gate-selftest` 在 `windows-latest` 上跑 `gate_ts.py --selftest`，run #1 / #2 均 success（`actions/runs/50301359512`、`50302930001`）。注意 push 到分支时上游自带的 `build-cann` / `build-sycl` 会因缺自托管 runner 失败，那是上游 workflow，与本分支无关。

* ~~**Linux 未验证。**~~ **已补（2026-12-18，`docs/xos-consistency.md`）。** Ubuntu 24.04/WSL2 + gcc 13.3：两枚补丁 `git apply --check` CLEAN、`git am` 干净落地（`3a51920` → `01e146b` → `76819dd`），`ninja` **307/307** 通过；LES 路径真跑出 `total[decode] miss=5044 bytes=9148.8 MiB pread=14303 ms`、单层 1.2~3.9 GiB/s、`zerocopy 99.5%`。顺带把**跨 OS 一致性**这条也结了：同平台 LES 与常驻逐字符相同（Win `bf129d0f…` 136 字符；Linux `5c6a92f0…` 141 字符），**跨平台在第 61 字符分叉**（`ask?` vs `continue?`），且常驻与 LES 同步分叉——分叉来自编译器/SIMD 的浮点归约顺序，不是 LES。口径从此写成"同构建产物内逐 token 相同，跨 OS 只承诺语义级"。复跑用 `scripts/xos_compare.py`，吞吐汇总用 `scripts/xos_bench_summary.py`（`evidence/xos/`）。

* **三个新踩的坑（Linux 侧会反复咬人）。** ① Linux 下非 TTY 的 `llama-cli` 不往 stdout 写正文，管道进 `wc` 只会看到 0 字节，必须 `script -qec "..." /dev/null` 给 pty；② 本构建**不支持 `-no-cnv`**，报错 82 字符会被比对逻辑当成"IDENTICAL"——假绿，单轮请用 `-st`；③ prompt 会被回显两次（`> The sky is` 与模型自己引用的 `"The sky is"`），用 `rfind` 锚定会截掉前半句。另外 `LLAMA_MOE_LOG_EVERY_STEP=1` 会吃掉一半吞吐（Windows 6.4 → 2.5 t/s），**测吞吐必须关遥测并在数字旁标注**。

* **低内存 regime 已在 Linux 复现（`docs/linux-lowmem-regime.md`）。** cgroup v1 `memory.limit_in_bytes=4 GiB` + `swappiness=0` 把 9.1 GB 模型挤出页缓存后：**LES 3.4 t/s vs 常驻 1.6 t/s**，主缺页 2.6 k vs 56 k（22 倍）。方向与 `notes/04` 一致，且机理（缺页数）能直接看到。**但同日复测同格只有 2.0 对 1.7**（`docs/linux-memsweep.md` 批 5/6），所以对外只写"LES 不劣于常驻"。**限制：cgroup 限的是页缓存不是带宽**，WSL 只有 cgroup v1 且**没有 v2 的 `io` 控制器**，"内核级限速模拟手机闪存"这条路仍然不通。另：`script -qec` 在脱离终端的后台脚本里会被 SIGTTIN 停住（状态 `T`、load 0.06、输出 0 字节），必须 `setsid` + `< /dev/null`——第一次为此白等 15 分钟。

* **Android 能编不能跑。** NDK 27.2 + `ANDROID_PLATFORM=android-28` 已把 `llama-cli` 与 `libllama*.so` 交叉编译出来（API 24 会因 `vendor/sheredom/subprocess.h` 要 `posix_spawn_file_actions_*` 而失败）；但本机 SDK **没有 emulator 二进制**，且 9.1 GB 模型远大于模拟器/真机可用内存，所以只到"可移植性冒烟"，**不能给任何吞吐结论**。HarmonyOS 侧同理，native 工具链尚未验证。

* ~~**真实 NVMe 未测。**~~ **已补（2026-12-18，`notes/03-nvme-and-repro.md`）。** 换成 1.9 GB/s 的 NVMe 重跑四组：冷态 3.9~5.8 t/s（HDD 是 0.80），预取重新变成正收益，没有反号。结论修正为："预取反向"是机械盘饱和的产物，判据应写成带宽阈值而不是机型黑白名单。日志在 `runs/nvme/`。

* ~~**冷态只有区间、进不了门禁。**~~ **已补（R4，`notes/04` 6.9）。** 冷/暖比成为可判定度量：四格 2 rep 得 0.688~0.730，门禁端到端两轮 0.808 / 0.872；θ_cold=0.35 由 HDD 0.14~0.18 与 NVMe 0.64~0.87 两类切成。`gate_ts.py --cold c48-nopf` 约 90 秒加一条腿，`cold_ratio.py` 做四格扫描。**它的限制要一起转述：比值只判"盘是否主导"，不能当性能指标跨机器比大小；预取收益只在 cap 32 上存在（cap 48 +1% 属噪声）。**

* **PPL 的绝对值必须连考卷一起报（`notes/04` 6.10）。** 默认 `ppl_text.txt` 是同一句话重复，PPL 1.8184（`-c 512`）/ 1.0013（`-c 1024`）衡量的只是"多久学会重复"，**不能和外部 PPL 对比**。换中文散文（`ppl_text3.txt`）后四格全 18.1383、gap 0.000%，等价性不变而灵敏度提高十倍。门禁已加 `--ppl-text`，正式引用请用散文考卷。

* **R4 的暖/冷比有前提：内存得装得下常驻集（`notes/04` 6.11）。** 用 hold 内存模拟端侧时比值失效：hold 12 GiB 得 1.27 / 1.50（盘没饱和，冷跑反而更快），hold 20 GiB 得 3.75 / 0.54（两个状态都不成立）。门禁已改为 `可用 < 1.5 × 常驻（12.7 GiB）` 时置 `valid=false`、`storage_bound=null`，只报 pread ms/token 与等效带宽。**端侧口径只能写"0.8~3.0 t/s、比值不可判"，不许给单点。**



***

## 九、接下去做什么

提案正文。口径建议：



* 吞吐章节用 7.7 打头（内存受限才是端侧真实工况），7.2b 的 warm 数据作对照

* 一致性章节写 "构建产物级一致"，附 `gate.py` 里把二进制 SHA256 入报告的做法 —— 这本身就是一个可写进方案的方法学细节

* 性能改进点只提一条：预取开关随实测带宽自适应。判据是启动时做顺序读锚点，带宽低于 "每 token 读量 ÷ 目标 t/s" 就关预取

* 负结果（按层窗口）不用藏，写进 "已排除路径" 反而显得扎实

* 吞吐章节现在可以并列两条盘：HDD 冷态 0.80 t/s（下界）、NVMe 冷态 3.9~5.8 t/s（端侧可达区间），中间用带宽判据串起来。别再只报 7.7 的 hold 表 —— 那组是 HDD 上的受限值，换到闪存上会好 10 倍以上（`notes/03` 第四、五节）

* 判据是"内存一条线"，别再用"带宽单条件"：**`可用内存 < 0.5 × resident` 关预取**，`< 0.6 × resident` 才换 LES（`docs/linux-memsweep.md` 八批）。带宽（`ratio = 读盘 ÷ 计算`）只用来解释"盘多慢、收益多大"，不参与开关判定。**0.5 与 0.6 都是插值**；0.75 那一版已被推翻（当初"6 GiB −26%"的对照里 bank 48 对 64，减出来的不是预取），详见 `docs/decision-table.md` §二/§四

* 报预取收益必须 ABBA 交替。单次"开→关"扫描给出的 +113%（争抢）与 −70%（争抢+hold）在换顺序后都能反号，纯次序效应。hold 内存这个代理本身也不稳：同一格隔一轮会话能从 4.00 变 5.30、从 1.65 变 0.80（`notes/03` 4.1、5.3）。**能报符号，别报点值。**

* 绝对 t/s 会随宿主负载漂 20~40%。冷态 cap32 首轮 5.00、ABBA 复测 3.1；当场查过 CPU 满频，是桌面另有 36% 的占用让 `-t 6` 抢不到整核。**报数必须带宿主条件，跨会话不混算。** 另外冷态下预取 3.1 对 3.2 不显著，首轮那个 +16% 已撤回（`notes/03` 4.2）。

***

## 十、2026-12-18 二次换机复现（可用于回到干净环境的验证）

在一台 i5-12600KF / 31.8 GiB / NVMe 1.9 GB/s 的机器上，从空目录走完第四节五步，六步自检全过：

| 项 | 值 |
|---|---|
| 工具链 | winlibs GCC 15.2.0 posix-seh（msvcrt r6），装在 `D:\les\toolchain\mingw64` |
| 构建 | 三个目标，需加 `-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00`（见第四节） |
| `llama-cli.exe` SHA256 | `7a7ddd620b88426173da7c9c5b8dfcdd18e39ae0bc9806650891f464dd58b880` |
| 一致性 | 18 组逐字符对撞全 IDENTICAL + 10 次 PPL 测量同值 |
| PPL 绝对值 | **1.8184**（旧机 1.8383，六路径彼此仍相等） |
| baseline 输出 | **1068 字符**（旧机 1089 / 1106） |

两条经验：**换编译器后所有绝对值都会动，只比同机内的 LES vs resident**；**冷态单 rep 有 ±10% 波动，报数要带 rep 数**。详见 `notes/03-nvme-and-repro.md`。