# 跨 OS 一致性：同平台逐 token 相同，跨平台在第 61 字符分叉

这份文档回答一个之前一直悬着的问题：**"逐 token 一致"到底是代码的性质，还是环境的性质？**

结论先说：

1. **同一平台内，LES 与常驻（resident）逐字符相同**——Windows 与 Linux 各自成立。
2. **跨平台不相同**——同一份源码、同一颗 CPU、同一组参数，Windows/MinGW 与 Linux/gcc 在第 61 个生成字符处
   分叉（`ask?` vs `continue?`），而且**常驻与 LES 同步分叉**。
3. 因此 LES 的等价性属于"平台内可证"，跨平台只能是**语义级近似**，不能承诺 bitwise。任何"两端一模一样"
   的说法都必须带上构建产物指纹。

## 装置

| 项 | Windows | Linux |
| --- | --- | --- |
| 源码 | `3a51920`（`0001`+`0002` 已 `git am`） | 同左，同一对补丁 `git apply --check` CLEAN |
| 构建 | MinGW-w64 gcc 15.2.0，`llama-cli.exe` | gcc 13.3.0（Ubuntu 24.04 / WSL2），`llama-cli` |
| 版本行 | `version: 313 (3a51920)` | `version: 313 (3a51920)` |
| CPU | i5-12600KF（宿主） | 同一个宿主，WSL2 直通 |
| 参数 | `-p "The sky is" -c 1024 -b 512 -n 32 --temp 0 --seed 42 --no-warmup --no-jinja --chat-template chatml -t 6 --no-repack` | 同左，另加 `-st` |
| 模型 | `MiniCPM5-15B-A2.5B-Q4_K_M{,-les}.gguf` | 同两份，字节数已核对 |

Windows 与 Linux 的线程数都是 6，步长 512，上下文 1024，温度 0（贪心），种子 42。**不是线程数差异。**

## 结果

四条链路对撞（`scripts/xos_compare.py`，输出存档在 `evidence/xos/compare.txt`）：

| 运行 | 字符数 | text_sha16 | 结论 |
| --- | --- | --- | --- |
| win-base | 136 | `bf129d0f7bd006b2` | 基准 |
| win-les | 136 | `bf129d0f7bd006b2` | **与 win-base 完全相同** |
| lin-base | 141 | `5c6a92f0e5b94578` | 与 win-base **第 61 字符分叉** |
| lin-les | 141 | `5c6a92f0e5b94578` | **与 lin-base 完全相同** |

分叉点上下文：

```
win : ... incomplete. Need likely ask?      We need respond maybe complete sentence? ...
lin : ... incomplete. Need likely continue? We need respond maybe ask clarification? ...
                          ^ char 61
```

两点必须一起读：

- 平台内两条链路（常驻 / LES）**同生共死**：要么都出 `ask?`，要么都出 `continue?`。这正好证明分叉不来自
  LES 的流式路径，而来自"哪台机器上算的"。
- 跨平台差异出现在第 13~14 个生成 token，属于典型的浮点归约顺序差异（`-O3` 下 FMA 收缩、不同 SIMD 内核
  选择、mingw 与 glibc 的 `expf/ldexpf` 实现差异），不是量化误差累积爆炸——后续 token 仍然成句、语法正常。

所以口径必须写成：

> LES 数值路径等价性 = **同构建产物内**逐 token 相同（Windows 18 组 / Linux 两条链路都验过）。
> 跨 OS / 跨编译器 = 语义级近似，首分叉位置可测量，但不承诺 bitwise。

## 吞吐（顺带修正一个被遥测污染的旧数字）

每格 3 次、`n=32`、`t=6`、`LLAMA_MOE_LOG_EVERY_STEP=0`，取中位数：

| 平台 | 常驻 | LES | LES 相对损失 |
| --- | --- | --- | --- |
| Windows | 9.60 t/s（9.50~9.60） | 6.40 t/s（4.70~6.40） | −33% |
| Linux (ext4/NVMe) | 8.60 t/s（8.40~9.30） | 4.30 t/s（4.20~4.50） | −50% |

原始 `[ Prompt: x | Generation: y ]` 逐跑记录在 `evidence/xos/{win,lin}-repeat.txt`，
汇总由 `scripts/xos_bench_summary.py` 生成 `evidence/xos/summary.json`。

**这里要修正一个旧数字**：之前 Windows 那组 LES 报 2.5~2.9 t/s，是因为开着
`LLAMA_MOE_LOG_EVERY_STEP=1`——每步打印一行 `[les] decode ...` 本身就吃掉一半以上吞吐。
关掉遥测后同一台机器是 6.4 t/s。**任何吞吐结论都必须标注遥测开关状态**，否则数字不可比。

同时这也复现了"内存充裕regime 下 LES 是净损失"的结论：9.1 GB 模型在 15~32 GB 内存的机器上能被页缓存吃住，
流式读取纯属额外开销。LES 的价值区间仍是"常驻装不下"的低内存端——与 `notes/04` 的判据一致，这次是在两个
操作系统上分别复现的。

## 附带战果：门禁本身也搬得动了

把 `acceptance.py` / `gate_ts.py` 在 Linux 上真跑了一遍（不是 `--selftest`，是全链）：

| 装置 | Linux 结果 |
| --- | --- |
| `acceptance.py --n 16` | `IDENTICAL`，62 字符；PPL 两条腿都 **18.8298**，gap 0.000% |
| `gate_ts.py --n 24 --reps 2 --ppl-cells c48-nopf` | 8 次运行（4 格 × 2 rep）`text_sha` **全是 `0eca9d5c53ac9a84`**，PPL 18.8298 = 常驻；判决 **UNCERTAIN**（rc=3） |

那个 UNCERTAIN 恰恰是装置健康的表现：`c32-nopf` 第 1 rep 是 4.60 t/s、第 2 rep 7.50 t/s，自重复性 47.9%，
超过 ±25% 容差——首 rep 还在冷读。门禁没有把这两次平均成"一个漂亮的数"，而是拒绝下结论。
四格中位 t/s：`c32-nopf 6.05`、`c48-nopf 6.80`、`c32-pf16 7.25`、`c48-pf16 7.15`——NVMe 上预取为正，
与 Windows 侧 NVMe 结论一致。

为此对 `scripts/acceptance.py` 做了三处**不影响 Windows 行为**的改动（都有注释）：

1. POSIX 下把 CLI 包成 `setsid script -qec ... /dev/null` 并注入 `-st`——否则 stdout 是 0 字节；
2. POSIX 下清理 pty 合并流（`[les]` 整段、ANSI、退格、`|-/` 帧、标点/引号旁的空格）；
3. **空输出不再报 DIVERGED，而是 `BROKEN` + 退出码 5**。0 字节不是"两配置不同"，是仪器坏了
   （Windows 上最常见的原因是 DLL 不在 PATH，`STATUS_DLL_NOT_FOUND`）。这条是这一轮最该留下的改动：
   它把"装置没起来"与"结论不一致"分开了。

## 复现

```bash
# 1) 两条链路各跑一次（Linux 侧必须给 pty，见下节）
bash .tmp_repeat.sh                      # 3x{resident, LES}，写 /root/les-linux/xos/rep/

# 2) 对撞
python scripts/xos_compare.py --ref win-base=evidence/xos/win-base.log \
       --other win-les=evidence/xos/win-les.log \
               lin-base=evidence/xos/pty-base.out \
               lin-les=evidence/xos/pty-les.out
# 退出码 0 = 全部 IDENTICAL；1 = 有分叉（本例即预期为 1，分叉在第 61 字符）

# 3) 吞吐汇总
python scripts/xos_bench_summary.py
```

## 踩过的坑（都写进脚本注释了，别再走一遍）

1. **Linux 下非 TTY 的 `llama-cli` 不往 stdout 写正文**。管道进 `wc`/`tail` 会得到 0 字节，看起来像"没生成"，
   其实推理在跑、`[les]` 统计在 stderr 里一路滚。必须套 `script -qec "..." /dev/null` 给一个 pty 才拿得到文本。
   第一次踩坑时它在非 TTY 下进了对话模式，100 秒写出 176 MB 的 `> ` 洪水。
2. **`-no-cnv` 在本构建会被拒绝**：`--no-conversation is not supported by llama-cli`。若把错误输出当正文比对，
   两配置会"一致"在那 82 个字符的报错上——**假绿**。单轮用 `-st/--single-turn`。
3. **prompt 会被回显两次**：一次是 `> The sky is`（chat 提示符），一次是模型自己把引号里的 `"The sky is"`
   说出来。用 `rfind("The sky is")` 锚定会切掉前半句，128 字的回答被截成 101 字，还"恰好"两边一样长。
   正确锚点是 `> The sky is`。
4. **LES 遥测会插进单词中间**（pty 合并了 stdout/stderr）：`We[les] decode #27 ... need`。清理时必须先删
   `\[les\][^\n]*` 整段，再删 ANSI/退格，最后补 `\s+([.,?!;:])` 与引号两侧的空格，否则文本对不齐。
5. **`wsl.exe` 回传 stdout 是 UTF-16LE**，按 UTF-8 解会得到空串。

## 能确立 / 不能确立

- 能确立：补丁在 Linux 上干净落地；Linux 上 LES 路径可跑并给出与 Windows 同量级的 I/O 统计
  （单层 1.2~3.9 GiB/s）；LES 在同一构建产物内不改一个 token；跨平台分叉点可定位、可解释。
- 不能确立：跨 OS bitwise 一致（已被本实验否定）；WSL 的 ext4 代表不了手机 UFS/eMMC 的随机读特征——
  这里的 8~9 t/s 是"页缓存能装下模型"的 regime，端侧结论仍以 `notes/04` 的低内存四格为准。
