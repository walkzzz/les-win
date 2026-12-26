# 事后复盘报告 · csiv-hardening-20261226

- 时间: 2026-12-26T08:25:49Z  档位: M  未关问题: 2（已关闭 2，台账共 4）
- 严重度: 阻塞 0 / 重大 1 / 次要 1 / 建议 0
- 是否阻断自我迭代: 是（存在未关闭的阻塞/重大问题）

| # | 严重度 | 阶段 | 归属 | 摘要 |
|---|--------|------|------|------|
| 1 | major | VERIFY | scripts/doc_gate_consistency.py | CI Windows 作业因 cp1252 打中文 UnicodeEncodeError 误红（判据门无法作放行证据） |
| 2 | minor | INIT | skill | CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符） |

## 明细

### ISS-issuesjsonl-2b9a6f97 [major] VERIFY

CI Windows 作业因 cp1252 打中文 UnicodeEncodeError 误红（判据门无法作放行证据）

```
CI windows-latest 上的「判据-实现一致性」step 首跑即红：doc_gate_consistency.py 用 print 打中文，Windows 控制台默认 cp1252 → UnicodeEncodeError，进程 rc=1。
后果：判据门在 Linux 绿、在 Windows 红，双平台 CI 不能作为放行证据；且失败原因与「判据真的不一致」共用同一个退出码，属误把编码错误读成缺陷。
处置后证据：commit 5f7534f，双平台两 job 全绿（run 51920785922 之后的最新 run）。

```
- 来源: issues.jsonl  建议: （无）

### ISS-issuesjsonl-bf7c9a00 [minor] INIT

CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符）

```

```
- 来源: issues.jsonl  建议: （无）

## 已关闭（不计入上面统计，列出来供核对）

| # | 严重度 | 阶段 | 摘要 | 处置 |
|---|--------|------|------|------|
| 1 | major | RETRO | 四组一致性门本周未重跑，cΔ/e 不可测，H 只能为 null | 2026-12-26 复跑五道门全绿：gate 4/4、gate_multi 9/9、acceptance IDENTICAL、scan_prefetch 4/4、ppl_six 5 条核心同值 1.8184；沉淀为 docs/准出判据.m |
| 2 | major | VERIFY | HANDOVER 称 run_ppl_cap.py 给出六条路径，实际一次只跑一条，rc=0 会被读成六路径已验证 | 新增 scripts/ppl_six.py：一次跑六条并自判等，退出码 0/1/2 系于核心路径是否同值；HANDOVER 第 4 步与准出判据 AC-4 均改指该脚本，本次实测 2-6=1.8184、repack=1.8437 |

### 已关闭明细

#### ISS-issuesjsonl-5b45ac6d [major] RETRO（closed）

四组一致性门本周未重跑，cΔ/e 不可测，H 只能为 null

- 处置: 2026-12-26 复跑五道门全绿：gate 4/4、gate_multi 9/9、acceptance IDENTICAL、scan_prefetch 4/4、ppl_six 5 条核心同值 1.8184；沉淀为 docs/准出判据.md AC-2..AC-5 + evidence/recheck-20261226 六份日志

#### ISS-issuesjsonl-9af6fd10 [major] VERIFY（closed）

HANDOVER 称 run_ppl_cap.py 给出六条路径，实际一次只跑一条，rc=0 会被读成六路径已验证

- 处置: 新增 scripts/ppl_six.py：一次跑六条并自判等，退出码 0/1/2 系于核心路径是否同值；HANDOVER 第 4 步与准出判据 AC-4 均改指该脚本，本次实测 2-6=1.8184、repack=1.8437
