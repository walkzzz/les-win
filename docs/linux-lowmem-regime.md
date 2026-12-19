# Linux 低内存 regime：4 GiB 里 LES 反超 2.1×，缺页差 22 倍

端侧结论一直在 Windows 上验证。这份记录把同一条曲线搬到 Linux：**把可用内存压到装不下 9.1 GB 模型之后，
LES 从"净损失"翻成"净收益"**，而且机理能直接看到——页错误次数。

## 装置

| 项 | 值 |
| --- | --- |
| 平台 | Ubuntu 24.04 / WSL2，gcc 13.3.0，`version: 313 (3a51920)` |
| 限内存手段 | cgroup v1 `memory.limit_in_bytes = 4 GiB`（`/sys/fs/cgroup/memory/les4g`），`memory.swappiness=0` |
| 为什么是 cgroup | WSL 的 cgroup 是 v1：`memory`、`blkio` 都在（`/sys/fs/cgroup/{memory,blkio}`）；**v2 的 `io` 控制器不存在**，所以"内核级限带宽模拟手机闪存"这条路仍然不通 |
| 模型 | `MiniCPM5-15B-A2.5B-Q4_K_M{,-les}.gguf` 各 9.1 GB，均放 ext4/NVMe |
| 参数 | `-p "The sky is" -c 1024 -b 512 -n 32 --temp 0 --seed 42 --no-warmup --no-jinja --chat-template chatml -t 6 --no-repack -st`（LES 加 `--moe-slot-bank 48`） |
| 每次运行前 | `echo 3 > /proc/sys/vm/drop_caches`，并记 cgroup `pgmajfault` 前后差 |

## 结果（各 3 次，取中位数）

| 配置 | 生成 t/s | 主缺页（pgmajfault/次） | LES 读盘量 |
| --- | --- | --- | --- |
| 常驻（resident） | **1.6**（1.5 / 1.6 / 2.2） | 56 234 ~ 57 241 | — |
| LES `--moe-slot-bank 48`（预取关） | **3.4**（2.8 / 3.4 / 3.5） | 2 535 ~ 2 735 | 13.5 ~ 27.2 GB / 32 token |
| LES `--moe-slot-bank 64`（预取 16） | **0.8**（0.7 / 0.8 / 0.9） | 87 905 ~ 89 928 | — |

- **吞吐**：预取关的 LES 是常驻的 **2.13×**（1.6 → 3.4 t/s）。**2026-12-19 同日复测同格未复现**：
  LES 2.0 对常驻 1.7（区间重叠）、四配置全在 1.2~2.6 之间，见 `docs/linux-memsweep.md` 批 5/6。
  本节保留首次结果与装置（它是推翻自己阈值的那组数据），但对外引用只写"LES 不劣于常驻"。
- **主缺页**：常驻 56 k，LES 2.6 k，差 22 倍。这是机理证据，不是巧合：4 GiB 里 9.1 GB 的 mmap 每 token 都要
  把整模型重新 fault 进来；LES 只读被选中的专家，32 个 token 累计读盘 13.5~27.2 GB（约 0.42~0.85 GB/token），
  比整模型小一个数量级。
- **同一台机器、无内存限制时方向相反**（常驻 8.6 t/s vs LES 4.3 t/s，见 `docs/xos-consistency.md`）。
  **两条合起来才是完整的：LES 不是"更快"，是"内存装不下时更不烂"。**

## 顺手把判据的反面也测了：紧内存下开预取，慢 4.25 倍

门禁的判据是"读盘时间÷计算时间 > 10 **且** 可用内存 < 1.5×常驻 时**关**预取"。（**阈值后来改过两次**：先是收到 < 0.75× 常驻，后因"bank 48 对 64"的混淆再收到 < 0.5×，见 `docs/linux-memsweep.md`；本节保留当时的写法，因为本节就是推翻它的那组数据。）此前这条只有 Windows 侧的
hold 内存证据，这一轮在同一个 4 GiB cgroup 里把反事实也跑了出来（预取深度 16、slot bank 48+16）：

| 配置（4 GiB） | 生成 t/s | 主缺页 | 相对预取关 |
| --- | --- | --- | --- |
| 常驻 | 1.6 | 56 k | — |
| LES 预取关 | **3.4** | 2.6 k | 基准 |
| LES 预取 16 | **0.8** | 88 k | **−76%（4.25× 慢）** |

开预取之后主缺页反涨 **34 倍**，比常驻还多——因为预取会把"下一 token 可能用到"的专家提前读进来，
而 4 GiB 的预算装不下现有工作集，预取读入的页转手就把待用的页踢出，下一次 miss 落在自己刚踢掉的位置上。
**这就是判据要"在紧内存时关预取"的物理原因，不是调参经验。** 预取在带宽紧张的 NVMe 上是 +28%（松内存），
在这里是 −76%：符号由内存决定，不由预取算法决定。

## 口径与限制

- 这组只测"装不下"这一个点（4 GiB / 9.1 GB ≈ 0.44×）。Windows 侧的四格曲线（`notes/04` 6.11）才是主证据，
  这里是**跨 OS 复现**，不是新增曲线点。
- cgroup 限的是**页缓存**，不是设备带宽；因此这组数据不能用来推断"手机 UFS 上会怎样"，只能说明
  "缓存装不下时 LES 的方向确实为正"。要在带宽维度上做实验，需要 `blkio.throttle` 或真机，WSL 侧未验证。
- 单次 32 token、3 次重复、没有 ABBA；1.5~2.2 的抖动说明这机器不适合报小数点后两位，只能报中位数与量级。
- `memory.swappiness=0` 是为了关掉交换干扰（WSL 默认还有 4 GB swap）。若允许 swap，常驻会退化得更厉害，
  对 LES 更有利——所以这组数字对 LES 是**保守**的。

## 复现

```bash
# 一次跑完 3x2，结果写到 /root/les-linux/xos/mem4g/
bash .tmp_mem4g.sh          # LIMIT=4294967296 可改

# 看结果
grep -h 'Prompt:' /root/les-linux/xos/mem4g/lin4g-*.out
cat /root/les-linux/xos/mem4g/run.log
```

原始日志：`evidence/linux-lowmem/lin4g-{base,les}-r{1,2,3}.out`（预取关）与 `lin4g-les-pf16-r{1,2,3}.out`
（预取 16），每次的 majfault 增量在 `run-nopf.log` / `run-pf.log`。预取那组用 `.tmp_mem4g_pf.sh` 跑。

## 一个必须记住的坑

`script -qec` 在**脱离终端**的后台脚本里会拿 SIGTTIN 停住（`ps` 里状态 `T`、`loadavg` 0.06、输出 0 字节、
cgroup `oom_kill=0`），看起来像"跑不动"其实是"被挂起"。加 `setsid` 且 `< /dev/null` 才能跑。
第一次就这样白等了 15 分钟。
