# 事后复盘报告 · gate-recheck-20261226

- 时间: 2026-12-26T08:14:55Z  档位: M  未关问题: 3（已关闭 0，台账共 3）
- 严重度: 阻塞 0 / 重大 2 / 次要 1 / 建议 0
- 是否阻断自我迭代: 是（存在未关闭的阻塞/重大问题）

| # | 严重度 | 阶段 | 归属 | 摘要 |
|---|--------|------|------|------|
| 1 | major | RETRO | project | 四组一致性门本周未重跑，cΔ/e 不可测，H 只能为 null |
| 2 | major | VERIFY | project | HANDOVER 称 run_ppl_cap.py 给出六条路径，实际一次只跑一条，rc=0 会被读成六路径已验证 |
| 3 | minor | INIT | skill | CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符） |

## 明细

### ISS-issuesjsonl-5b45ac6d [major] RETRO

四组一致性门本周未重跑，cΔ/e 不可测，H 只能为 null

```

```
- 来源: issues.jsonl  建议: （无）

### ISS-issuesjsonl-9af6fd10 [major] VERIFY

HANDOVER 称 run_ppl_cap.py 给出六条路径，实际一次只跑一条，rc=0 会被读成六路径已验证

```

```
- 来源: issues.jsonl  建议: （无）

### ISS-issuesjsonl-bf7c9a00 [minor] INIT

CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符）

```

```
- 来源: issues.jsonl  建议: （无）
