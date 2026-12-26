# 事后复盘报告 · les-win

- 时间: 2026-12-26T11:58:46Z  档位: internal  未关问题: 3（已关闭 6，台账共 9）
- 严重度: 阻塞 0 / 重大 1 / 次要 2 / 建议 0
- 是否阻断自我迭代: 是（存在未关闭的阻塞/重大问题）

| # | 严重度 | 阶段 | 归属 | 摘要 |
|---|--------|------|------|------|
| 1 | major | pre-release | skill:decide_config.py | 自检只测格子中心：变异测试 MS=0.25，分界线/派生量/格子归属三类盲区，覆盖率达标但断言没盯住 |
| 2 | minor | INIT | skill | CSIV 同步报 same-version-different-content（1.36.0 本地内容与回执指纹不符） |
| 3 | minor | VERIFY | skill:巡检.py | 巡检把 H 的 4 位舍入差(0.0001)报成证据不符，预警可信度受损 |

## 明细

### ISS-issuesjsonl-bd2a6524 [major] pre-release

自检只测格子中心：变异测试 MS=0.25，分界线/派生量/格子归属三类盲区，覆盖率达标但断言没盯住

```
# 缺陷：自检只测「格子中心」，分界线与缺值分支全在盲区

- 发现于：2026-12-26，pre-release；发现方式：`变异.py` 第一次对本项目的决策层抽样（8 个语义变异，seed 7 / 4 个）。
- 现象：`decide_config.py` **MS = 0.25**（4 个有效变异活了 3 个）。三个存活者分别是 `+ → -`、`>= → >`、`== → !=`。
- 根因：`selftest()` 的 9 条用例全取「格子中心」（32/15/10/8/6/5/4 GiB），只在算推荐配置与预取开关。于是：
  1. **分界线在哪一侧**没人测——`x >= 1.0` 改成 `x > 1.0`，只有恰好 `x == 1.0` 的输入会变结论，而用例里没有这种输入；
  2. **派生量**没人测——`read_ms = bytes / anchor * 1000` 里的 `*`/`/` 被换位，只要不改变 regime 就不红；
  3. **查哪一格**没人测——`cell = "lin-5g" if x >= PF_OFF_RATIO else "lin-overflow"` 改 `>` 只影响区间与出处，regime/配置不变，用例看不出来。
- 影响面：这不是「用例少」，是「判据的可信度虚高」——覆盖率（cΔ=0.71）一直是达标的，但达标的覆盖率没有断言支撑，属于定律 3 说的「必要不充分」。
- 修法（分三步，每步都用变异重测，不靠感觉）：
  1. 补四条分界线的两侧（1.5x / 1.0x / 0.6x / 0.5x），以及盘主导线（495 vs 495.4 MiB/s）；→ MS 0.25 → 0.50
  2. 补派生量（`read_ms_per_token`、`ratio`、`mem_ratio`）、常量表、格子归属与区间断言；→ MS 0.50 → 0.75
  3. 扩样到 8 个变异（seed 31）→ **MS 0.875**，唯一存活者是 `selftest` 里的容差比较 `<=`（变异落在测试代码自身，属等价变异）。
- 同批还修了门禁脚本：`doc_gate_consistency.py` 的 `va is None or vb is None` 改成 `and` 不红——因为自检只造过「两个值都在但不相等」，没造过「常量被改名、取不到值」。补两个反例（`LES_WIN` 改名、`BYTES_PER_TOKEN_MIB` 改名）后 MS **0.60 → 1.0**。
- 沉淀：判据 **AC-14**「充分性要有变异证据」——决策层/门禁层抽样 ≥5 个语义变异，MS ≥ 0.60，存活者必须写清是不是等价变异；回归索引补三行。
- 度量后果：定律 3 从「边界（断言密度=—）」变成「**成立**（cΔ=0.71，MS=0.88）」，七定律首次全部成立。
- 教训：**覆盖率告诉你「代码被跑到过」，变异才告诉你「断言有没有盯住」**。前者便宜，所以容易被当成结论；后者要花时间，但它才是充分性。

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
| 6 | major | pre-release | 证据自检把整仓 copytree 当单元测试：单次 236 s，定律 5 的多轮采样跑不完（被测对象拖垮了测量本身） | 改为两文件小仓 fixture（236 s -> 2 s，三条断言不变）；沉淀为判据 AC-13 自检层无噪声 + scripts/flaky_probe.py 多轮采样 + CI 门禁一步 --repeat 3，回归索引补一行 |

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

#### ISS-issuesjsonl-be277448 [major] pre-release（closed）

证据自检把整仓 copytree 当单元测试：单次 236 s，定律 5 的多轮采样跑不完（被测对象拖垮了测量本身）

- 处置: 改为两文件小仓 fixture（236 s -> 2 s，三条断言不变）；沉淀为判据 AC-13 自检层无噪声 + scripts/flaky_probe.py 多轮采样 + CI 门禁一步 --repeat 3，回归索引补一行
