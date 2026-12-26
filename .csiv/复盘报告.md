# 事后复盘报告 · checksums-ci-20261226

- 时间: 2026-12-26T09:02:27Z  档位: M  未关问题: 3（已关闭 4，台账共 7）
- 严重度: 阻塞 0 / 重大 1 / 次要 2 / 建议 0
- 是否阻断自我迭代: 是（存在未关闭的阻塞/重大问题）

| # | 严重度 | 阶段 | 归属 | 摘要 |
|---|--------|------|------|------|
| 1 | major | VERIFY | scripts/evidence_checksums.py | AC-8 的 sha256sum -c 因 CRLF/LF 在 CI 全线假红，证据完整性门禁一度失效 |
| 2 | minor | INIT | skill | CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符） |
| 3 | minor | VERIFY | skill:巡检.py | 巡检把 H 的 4 位舍入差(0.0001)报成证据不符，预警可信度受损 |

## 明细

### ISS-issuesjsonl-a1247d1a [major] VERIFY

AC-8 的 sha256sum -c 因 CRLF/LF 在 CI 全线假红，证据完整性门禁一度失效

```
现象：CI 新增「证据清单自校验」首跑双平台 FAILED，30+/564 条，看起来像 evidence 被篡改。
根因：AC-8 的命令是 `sha256sum -c CHECKSUMS.txt`，清单按本地工作区（core.autocrlf=true → CRLF）生成，而 CI checkout 是 LF，文本文件哈希必然不同。
处置：新脚本 scripts/evidence_checksums.py 按 git blob 算哈希（--write 重建、默认校验、--selftest 造「内容被改」「幽灵条目」两反例）；CI 两步；AC-8 口径改写并注明别再拿 sha256sum -c。
证据：本地 564 文件一致；CI afb355e 双平台 10 步全绿。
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
