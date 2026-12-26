# 事后复盘报告 · sim-vs-measured-20261226

- 时间: 2026-12-26T08:34:52Z  档位: M  未关问题: 2（已关闭 3，台账共 5）
- 严重度: 阻塞 0 / 重大 1 / 次要 1 / 建议 0
- 是否阻断自我迭代: 是（存在未关闭的阻塞/重大问题）

| # | 严重度 | 阶段 | 归属 | 摘要 |
|---|--------|------|------|------|
| 1 | major | VERIFY | scripts/sim_vs_measured.py | 仿真器把逻辑读当 IO 成本，六格全偏低 MAPE 59.5% |
| 2 | minor | INIT | skill | CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符） |

## 明细

### ISS-issuesjsonl-a6806840 [major] VERIFY

仿真器把逻辑读当 IO 成本，六格全偏低 MAPE 59.5%

```
零拟合合成模型对六格实测全偏低、MAPE 59.5%（预测 1.2~2.9 t/s vs 实测 3.9~5.1 t/s）。
根因：用计数器口径的 MiB/token 当 IO 成本；实测同机冷跑设备实读只有 228.7 MiB/token（逻辑读 520.3），热跑 18.8 → 0，slot/repack 缓存吸收 56%~96% 的逻辑读。
处置：换设备口径后 MAPE 31.4%（误差变号：冷 -31%、热 +29%/+35%），并写出「缺重叠项」的诊断与下一步（分层流水 + 175 ms 计算基准实测）。
沉淀：AC-12 判据 + CI 两步（--max-mape 0.70、--selftest）+ docs/离线仿真对照.md；原始输出 evidence/linux-devioread/。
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
| 3 | major | VERIFY | CI Windows 作业因 cp1252 打中文 UnicodeEncodeError 误红（判据门无法作放行证据） | 已修：doc_gate_consistency.py 加 _utf8_stdout() 把 stdout/stderr 重配为 utf-8；沉淀为两条 CI 门禁 step（判据-实现一致性 / 该自检本身会红）与用例 doc_gate_c |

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
