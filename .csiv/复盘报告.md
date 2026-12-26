# 事后复盘报告 · controlled-sdd-tdd-cybernetics-engineering

- 时间: 2026-12-26T11:44:43Z  档位: internal  未关问题: 3（已关闭 5，台账共 8）
- 严重度: 阻塞 0 / 重大 1 / 次要 2 / 建议 0
- 是否阻断自我迭代: 是（存在未关闭的阻塞/重大问题）

| # | 严重度 | 阶段 | 归属 | 摘要 |
|---|--------|------|------|------|
| 1 | major | pre-release | skill:evidence_checksums.py | 证据自检把整仓 copytree 当单元测试：单次 236 s，定律 5 的多轮采样跑不完（被测对象拖垮了测量本身） |
| 2 | minor | INIT | skill | CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符） |
| 3 | minor | VERIFY | skill:巡检.py | 巡检把 H 的 4 位舍入差(0.0001)报成证据不符，预警可信度受损 |

## 明细

### ISS-issuesjsonl-be277448 [major] pre-release

证据自检把整仓 copytree 当单元测试：单次 236 s，定律 5 的多轮采样跑不完（被测对象拖垮了测量本身）

```
# 缺陷：证据自检把「单元测试」写成了「性能测试」

- 发现于：2026-12-26，pre-release；发现方式：为定律 5（信噪比）补 f 时，连续跑 5 轮自检采样，第一轮就卡死。
- 现象：`python scripts/evidence_checksums.py --selftest` 单次耗时 **236 s**。`flaky_probe.py --repeat 5` 总预算 600 s，只产出 `run1.xml`，后四轮全部被工具超时打断。
- 根因：自检的实现方式是 `shutil.copytree(整个仓)` + `git init/commit`，在副本上造「证据被改」「幽灵条目」两个反例。证据目录当时 564 个文件，`copytree` + `git add` 的 IO 成本落在被测路径上——测的不是脚本逻辑，是磁盘。
- 影响面：定律 5 从「不可测」变成「测不完」，等于没测；同时 CI 里每加一次自检就多 4 分钟门禁时长。
- 修法：反例不需要整仓，只需要「一个清单 + 两个文件」的小仓 fixture。改成临时目录里造两文件小仓 + 两个反例（内容被改 → 红；清单里多一条不存在的文件 → 红；干净 → 绿），**236 s → 2 s**，性质不变（三条断言逐条覆盖），并保留 `--selftest` 作为 CI 门禁的一步。
- 沉淀：判据 **AC-13**「自检层不许有噪声」——同一提交连跑多轮必须全部同结果，用例级 f ≤ 0.02；`scripts/flaky_probe.py` 把 6 个纯计算自检当用例跑 N 轮并落 JUnit，CI 跑 `--repeat 3`。
- 度量后果：f 从「缺」变成 **0.0**（6 用例 × 5 轮全绿），七维齐全，H 分母补完。
- 教训（写给下一个人）：**自检的耗时也是判据的一部分**。一条要跑 4 分钟的自检，在「多轮采样」这类场景里等价于不可执行；测缺陷的 fixture 越小越好，越像真实使用越好。

```
- 来源: issues.jsonl  建议: （无）

### ISS-issuesjsonl-bf7c9a00 [minor] INIT

CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符）

```

```
- 来源: issues.jsonl  建议: （无）

### ISS-issuesjsonl-b59d6c32 [minor] VERIFY

巡检把 H 的 4 位舍入差(0.0001)报成证据不符，预警可信度受损

```
现象：巡检「历史 H 与证据不符」报 H=0.3308 复算=0.3309，差 1e-4，属 4 位小数的舍入，不是证据冲突。
影响：巡检 verdict 因此=预警；真出现 0.1 级偏差时这条报警会被当成同一种噪声，告警可信度下降。
建议（给 skill）：容忍 max(1e-4, 0.5*末位) 或直接存 6 位；本项目侧不改 skill 代码，只登记。
```
- 来源: issues.jsonl  建议: （无）

## 已关闭（不计入上面统计，列出来供核对）

| # | 严重度 | 阶段 | 摘要 | 处置 |
|---|--------|------|------|------|
| 1 | major | RETRO | 四组一致性门本周未重跑，cΔ/e 不可测，H 只能为 null | 2026-12-26 复跑五道门全绿：gate 4/4、gate_multi 9/9、acceptance IDENTICAL、scan_prefetch 4/4、ppl_six 5 条核心同值 1.8184；沉淀为 docs/准出判据.m |
| 2 | major | VERIFY | HANDOVER 称 run_ppl_cap.py 给出六条路径，实际一次只跑一条，rc=0 会被读成六路径已验证 | 新增 scripts/ppl_six.py：一次跑六条并自判等，退出码 0/1/2 系于核心路径是否同值；HANDOVER 第 4 步与准出判据 AC-4 均改指该脚本，本次实测 2-6=1.8184、repack=1.8437 |
| 3 | major | VERIFY | CI Windows 作业因 cp1252 打中文 UnicodeEncodeError 误红（判据门无法作放行证据） | 已修：doc_gate_consistency.py 加 _utf8_stdout() 把 stdout/stderr 重配为 utf-8；沉淀为两条 CI 门禁 step（判据-实现一致性 / 该自检本身会红）与用例 doc_gate_c |
| 4 | major | VERIFY | 仿真器把逻辑读当 IO 成本，六格全偏低 MAPE 59.5% | 已修口径：改用 /proc/diskstats 设备实读（228.7 MiB/token 冷、18.8 热、0 全命中）替代逻辑读量，MAPE 59.5% -> 31.4%，误差变号即重叠项缺失的证据；沉淀为用例 scripts/sim_v |
| 5 | major | VERIFY | AC-8 的 sha256sum -c 因 CRLF/LF 在 CI 全线假红，证据完整性门禁一度失效 | 已修：改用 git blob 计算哈希，与 checkout 换行无关；沉淀为用例 scripts/evidence_checksums.py --selftest（内容被改 / 幽灵条目两个反例）与 CI 两条门禁 step（校验 + 反 |

### 已关闭明细

#### ISS-issuesjsonl-5b45ac6d [major] RETRO（closed）

四组一致性门本周未重跑，cΔ/e 不可测，H 只能为 null

- 处置: 2026-12-26 复跑五道门全绿：gate 4/4、gate_multi 9/9、acceptance IDENTICAL、scan_prefetch 4/4、ppl_six 5 条核心同值 1.8184；沉淀为 docs/准出判据.md AC-2..AC-5 + evidence/recheck-20261226 六份日志

#### ISS-issuesjsonl-9af6fd10 [major] VERIFY（closed）

HANDOVER 称 run_ppl_cap.py 给出六条路径，实际一次只跑一条，rc=0 会被读成六路径已验证

- 处置: 新增 scripts/ppl_six.py：一次跑六条并自判等，退出码 0/1/2 系于核心路径是否同值；HANDOVER 第 4 步与准出判据 AC-4 均改指该脚本，本次实测 2-6=1.8184、repack=1.8437

#### ISS-issuesjsonl-2b9a6f97 [major] VERIFY（closed）

CI Windows 作业因 cp1252 打中文 UnicodeEncodeError 误红（判据门无法作放行证据）

- 处置: 已修：doc_gate_consistency.py 加 _utf8_stdout() 把 stdout/stderr 重配为 utf-8；沉淀为两条 CI 门禁 step（判据-实现一致性 / 该自检本身会红）与用例 doc_gate_consistency.py --selftest 的两个反例；阈值/腿数口径仍由同一脚本断言，证据 commit 5f7534f 双平台绿

#### ISS-issuesjsonl-a6806840 [major] VERIFY（closed）

仿真器把逻辑读当 IO 成本，六格全偏低 MAPE 59.5%

- 处置: 已修口径：改用 /proc/diskstats 设备实读（228.7 MiB/token 冷、18.8 热、0 全命中）替代逻辑读量，MAPE 59.5% -> 31.4%，误差变号即重叠项缺失的证据；沉淀为用例 scripts/sim_vs_measured.py --selftest 与门禁 CI 两步（--max-mape 0.70），判据 AC-12 写进 docs/准出判据.md，全文 docs/离线仿真对照.md

#### ISS-issuesjsonl-a1247d1a [major] VERIFY（closed）

AC-8 的 sha256sum -c 因 CRLF/LF 在 CI 全线假红，证据完整性门禁一度失效

- 处置: 已修：改用 git blob 计算哈希，与 checkout 换行无关；沉淀为用例 scripts/evidence_checksums.py --selftest（内容被改 / 幽灵条目两个反例）与 CI 两条门禁 step（校验 + 反例自检）；判据 AC-8 改口径，回归索引补一行；证据 CI afb355e 双平台 10 步全绿
