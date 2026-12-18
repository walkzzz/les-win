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
| LES（`--moe-slot-bank 48`） | **3.4**（2.8 / 3.4 / 3.5） | 2 535 ~ 2 735 | 13.5 ~ 27.2 GB / 32 token |

- **吞吐：LES 是常驻的 2.13×**（1.6 → 3.4 t/s）。
- **主缺页：常驻 56 k，LES 2.6 k，差 22 倍**。这是机理证据，不是巧合：4 GiB 里 9.1 GB 的 mmap 每 token 都要
  把整模型重新 fault 进来；LES 只读被选中的专家，32 个 token 累计读盘 13.5~27.2 GB（约 0.42~0.85 GB/token），
  比整模型小一个数量级。
- 同一台机器、无内存限制时方向相反（常驻 8.6 t/s vs LES 4.3 t/s，见 `docs/xos-consistency.md`）。
  **两条合起来才是完整的：LES 不是"更快"，是"内存装不下时更不烂"。**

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

原始日志：`evidence/linux-lowmem/lin4g-{base,les}-r{1,2,3}.out` 与 `run.log`。

## 一个必须记住的坑

`script -qec` 在**脱离终端**的后台脚本里会拿 SIGTTIN 停住（`ps` 里状态 `T`、`loadavg` 0.06、输出 0 字节、
cgroup `oom_kill=0`），看起来像"跑不动"其实是"被挂起"。加 `setsid` 且 `< /dev/null` 才能跑。
第一次就这样白等了 15 分钟。
