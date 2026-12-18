# 干净目录复现记录（2026-12-18）

一次**从空目录开始**的完整复现，用来证明 `apply_patches.py` + `build.ps1` 这两条命令不是"照着文档应该能跑"，
而是当场跑过。

| 步 | 命令 | 结果 |
|---|---|---|
| 1 | `python scripts\apply_patches.py --dest .tmp_upstream` | clone 上游 → checkout `76819dd4b111` → 两枚补丁 `git am` 干净落地 |
| 2 | `powershell -File scripts\build.ps1 -Src .tmp_upstream -Build .tmp_build -Jobs 10` | `[303/303]` 全绿，三目标产出 |
| 3 | `python scripts\gate_ts.py --selftest` | 12 例全 ok，退出码 0 |

产物（**本次**构建）：

| 二进制 | 字节 | SHA256 |
|---|---|---|
| `llama-cli.exe` | 14 583 657 | `1ef5064d55eb7c92828761497c822ce315fa07c7e04322ee3fce0f12aae4b81c` |
| `llama-perplexity.exe` | 11 881 723 | `0c6949e3713f070c3cf83bd7e77eacc4303d9676ed3abf78f15de0ff0b530a4a` |
| `llama-gguf.exe` | 960 731 | `8e3124a029e191cab1e2cb10be580121ce76768fd55d4f986e77f5b348835875` |

## 为什么和 `notes/` 里记的 SHA256 不一样

`notes/01` 记的是 `llama-cli.exe` = 14 582 121 B / `7a7ddd62…58b880`。这次是 14 583 657 B / `1ef5064d…`，
**同一台机器、同一份工具链、同一组补丁**，差 1 536 字节。

原因：Release 构建仍会把源文件路径编进断言字符串，`D:\les\src\llama.cpp-omni` 与
`D:\forLean\les-win\.tmp_upstream` 路径长度不同，产物就不同。所以：

- **SHA256 只能在同一构建目录内比对**，用来确认"这次跑的确实是这一份产物"；
- 不能拿它跨机器、跨目录当"同一份二进制"的证据；
- "逐 token 一致"的结论仍然成立，因为比的是**同一次构建产出的两个配置**（LES vs resident），不是跨构建。

这条本身就是测量口径的一部分：`gate_ts.py` 把二进制 SHA256 写进报告，是为了回答"这次测的是哪个产物"，
而不是为了证明"和上次是同一个产物"。
