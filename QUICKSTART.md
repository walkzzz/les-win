# QUICKSTART — 从空目录到四态判决

三步能跑判决逻辑，五步能出新数据。默认按 `D:\les` 布局；换路径用 `LES_*` 环境变量覆盖
（`LES_MODEL` / `LES_CLI_BIN` / `LES_PPL_BIN` / `LES_OUT` / `LES_PPL_TEXT` / `LES_MINGW`）。

**只想先看看它是怎么回事**：不用装工具链、不用下模型，开
[`notebooks/les_gate_repro.ipynb`](notebooks/les_gate_repro.ipynb)（CPU 几分钟），
或者点魔搭创空间 [les-win-gate](https://modelscope.cn/studios/MScope622614/les-win-gate) 按那个判决器。

## 0. 前置

| 项 | 本仓库验证过的配置 |
|---|---|
| 工具链 | winlibs GCC 15.2.0 posix-seh（msvcrt r6），解到 `D:\les\toolchain\mingw64` |
| 构建 | CMake ≥ 3.20 + Ninja |
| Python | 3.10+，仅标准库 |
| 磁盘 | 模型 ~8.5 GiB + 冷态冲刷需要 20 GiB 空闲 |
| 模型 | `MiniCPM5-15B-A2.5B-Q4_K_M.gguf`（9 115 883 936 B） |

## 1. 拿上游 + 打补丁

```powershell
python scripts\apply_patches.py --dest D:\les\src\llama.cpp-omni
```

固定基线 `76819dd4b11132bc73cb0a5c0855571a6ea3999f`（上游 `tc-mb/llama.cpp-omni`）。
脚本会先 `git apply --check`，再 `git am`（失败回落 `git apply`），已打过的补丁自动跳过。

## 2. 构建三个目标

```powershell
powershell -File scripts\build.ps1 -Src D:\les\src\llama.cpp-omni -Build D:\les\build
```

产物 `D:\les\build\bin\{llama-cli,llama-perplexity,llama-gguf}.exe`；脚本结束会打印 SHA256。
本机验证过的 `llama-cli.exe`：`7a7ddd620b88426173da7c9c5b8dfcdd18e39ae0bc9806650891f464dd58b880`（14 582 121 B）。

## 3. 出 LES 版模型

```powershell
python scripts\inspect_gguf.py D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf
# 用上游的 convert_les_gguf.py pack；不要走 llama-quantize --les-experts（有坑，见 README）
```

## 4. 判决逻辑回归（不需要模型，10 秒）

```powershell
python scripts\gate_ts.py --selftest
```

12 例，覆盖：干净 / 噪声 / 分叉 / 漂移 / 腿噪声 / 配置不一致 / 装置死亡 / 缺腿 / 冷态四例。
CI（`.github/workflows/gate.yml`）跑的就是这一层。

## 5. 真测量

```powershell
$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH
python scripts\gate_ts.py                       # 四格 x 2 rep，ABBA，暖态，约 9 分钟
python scripts\gate_ts.py --reps 3 --n 24        # 更稳
python scripts\gate_ts.py --cold c48-nopf        # 加一条冷态腿（+90 秒，写穿 20 GiB）
python scripts\gate_ts.py --ppl-text D:\les\runs\acceptance\ppl_text3.txt   # 散文考卷
```

判读：`PASS` 退 0，`FAIL` 退 2（一致性破裂），`UNCERTAIN` 退 3（重复性超出 θ=0.25），
`PARTIAL` 退 4（部分腿缺证据），装置没起来退 5 且**不写报告**。

补几条容易踩的：

- **报冷/暖比前先看前提**：可用内存低于 `1.5 × 常驻`（12.7 GiB）时二态失效，门禁会把 `storage_bound` 置 `null`，
  只准报 `pread` ms/token 与等效带宽（`--cold` 已内建）。
- **绝对 PPL 必须连考卷一起报**：默认 `ppl_text.txt` 是重复句，`-c 512` vs `-c 1024` 能从 1.8184 掉到 1.0013。
- **中文 prompt 不能走 argv**：MinGW 按 ANSI 转换，中文进模型前变 U+FFFD，必须 `-f` 传 UTF-8 文件。
- **冷态必定要独立会话跑**：`Start-Process -WindowStyle Hidden -PassThru`，别在前台等。

## 6. 看 trace（赛题要的逐 token 专家访问）

```powershell
$env:LLAMA_MOE_SWEEP = "D:\les\runs\trace.csv"
python scripts\analyze_trace.py D:\les\runs\trace.csv
```

上游有 `LLAMA_MOE_SWEEP` 这个 dump 开关，但**没有配套分析脚本**（注释里提到的 `analyze_hits.py` 不在仓库里）；
`analyze_trace.py` 是本仓库补的：按层统计命中/跨层预测准确度、每 token 读盘量、冷/热层分布。
