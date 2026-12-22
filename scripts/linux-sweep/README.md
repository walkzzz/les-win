# 内存扫描脚本（批 1~8）

这八个脚本是 `docs/linux-memsweep.md` 的原始装置。它们**硬编码了作者机器的路径**，搬到别处要先改三行：

```
BIN=/root/les-linux/build-linux/bin/llama-cli
MODEL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M.gguf
MODELL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf
```

依赖：cgroup v1（`/sys/fs/cgroup/memory/`）、`drop_caches` 可写（root）、`script`（util-linux）。
WSL2 默认满足；容器里通常不行（没有 cgroup 写权限）。若 `memory.limit_in_bytes` 写不进去，脚本会打印
`SKIP` 而不是硬跑——**不要**在没限住内存的情况下采信结果。

| 脚本 | 覆盖 | 用途 |
|---|---|---|
| `sweep_mem.sh` | 6/8/10/12/14 GiB × {常驻, LES48, LES64+预取} | 批 1：主扫描 |
| `sweep_mem2.sh` | 6/8/10 GiB × 三配置，rep 3~5 | 批 2：补到 n=5 |
| `sweep_mem3.sh` | 5/7 GiB × 三配置 | 批 3：夹紧换班点 |
| `sweep_mem4.sh` | 5/6/7/8 GiB × LES64 **关**预取 | 批 4：把预取从 bank 解耦 |
| `sweep_mem5.sh` | 4/10/15 GiB × LES64 **关**预取 | 批 5：解耦实验两端 |
| `sweep_mem6.sh` | 4/15 GiB × 三配置 | 批 6：同一会话复核两端 |
| `sweep_mem7.sh` | 6/7 GiB × 四配置，ABBA 交替，3 区块 | 批 7：压次序效应；⚠️ `les64` 分支漏写，那一列跑成常驻（majfault 高段可辨），勿采信其 LES64 数 |
| `sweep_mem8.sh` | 5.5/6/7 GiB × 四配置，ABBA 交替，3 区块 | 批 8：修正分支，补 5.5 GiB 格，重跑真 LES64 列 |

每行输出 `limit \t cfg \t rep \t tps \t majfault \t wall \t rc`，直接喂给
`scripts/mem_sweep_summary.py`。

**空输出不等于"关预取更快"**：非 TTY 下 `llama-cli` 不写 stdout，所以脚本用
`setsid script -qec ... /dev/null < /dev/null` 造一个 pty。若某行 `tps=NA` 且 `wall` 很短，先查
pty 是否起来了，别当成结论。
