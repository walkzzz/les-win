# 变异测试证据（判据 AC-14）

为什么放这里：`.csiv/` 是工具目录，打包时会跳过点开头目录；判据 AC-14 要的证据得跟着成品走，所以在这里留一份。

## 文件

| 文件 | 内容 | MS |
|---|---|---|
| `变异-decide_config-seed31.json` | `scripts/decide_config.py`，8 个语义变异（seed 31） | **0.875**（7/8，存活者是 `selftest` 内的容差比较，等价变异） |
| `变异-decide_config-seed7.json` | 同一文件，补断言**之前**的 4 个变异（seed 7） | 0.25（4 个活 3 个：分界线、派生量、格子归属） |
| `变异-doc_gate-seed22.json` | `scripts/doc_gate_consistency.py`，补缺值反例**之前**（seed 22） | 0.60（5 个活 2 个：`or → and` 两支） |
| `变异-doc_gate-seed22-final.json` | 同一文件，补两个缺值反例**之后** | **1.0**（5/5） |

## 怎么复算

```bash
# 需要 CSIV skill 的 变异.py（不是本仓的脚本）
变异.py <项目根> --files scripts/decide_config.py \
        --cmd "python scripts/flaky_probe.py --repeat 2" \
        --max 8 --seed 31 --write
```

`--seed` 固定 ⇒ 抽到的变异位置固定 ⇒ MS 可复现。`--cmd` 用的是判据 AC-13 那套多轮自检，所以"变异被杀死"的含义很具体：**改坏一行语义，自检必须从绿变红**。

## 读法

- MS（变异得分）= 被杀死的有效变异 ÷ 全部有效变异；语法坏掉的变异记为 invalid，不进分母。
- MS 低不代表覆盖率低。本项目就是例子：cΔ = 0.71 一直达标，MS 只有 0.25——代码被跑到过，断言没盯住。
- 存活者一律先当缺陷看。唯一可接受的存活是「变异落在测试代码自身且语义等价」，且必须在台账 `issues.json` 里写清理由。
