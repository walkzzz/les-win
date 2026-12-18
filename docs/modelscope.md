# 魔搭侧交付（赛事要求的另一半）

赛事的硬性要求是**魔搭社区与 GitHub 双开源、两处互附链接**。GitHub 那侧是主仓
[`walkzzz/les-win`](https://github.com/walkzzz/les-win)；魔搭这侧只承担"能被找到、能被点开跑"的两件事，
不重复托管权重。

| 魔搭仓库 | 类型 | 放什么 | 为什么是它 |
|---|---|---|---|
| `MScope622614/les-win-repro` | 模型 | 模型卡 + `les-win-repro-pack.zip`（补丁/脚本/证据/notebook，1.95 MB）+ 单独一份 `les_gate_repro.ipynb` | 赛事要求"模型"侧有落点；权重 9.1 GB 不托管，卡里写明指向上游，避免拿别人的权重冒充自己的交付 |
| `MScope622614/les-win-gate` | 创空间 | `studio/app.py` + `gate_logic.py`（Gradio，CPU 即可） | 一个**不跑模型**的判据 demo：把"预取该不该关"的与门摊开给人按，比贴一段 Markdown 更有说服力 |

## 一条命令发布

```powershell
$env:MODELSCOPE_API_TOKEN = "ms-..."      # modelscope.cn → 头像 → 访问令牌（只显示一次）
python scripts\publish_modelscope.py --dry-run   # 先看构件：dist\ms-model、dist\ms-studio
python scripts\publish_modelscope.py             # 建仓（public、MIT）+ 上传
```

脚本做三件事：建仓（`create_repo`，`exist_ok=True`，可重复跑）、上传（`upload_folder`，不用配 git-lfs）、
打印两个 URL。失败时最常见的两种：`401` = token 无效或过期；`403` = token 没有该 namespace 的建仓权限
（换账号或让 owner 授权）。

## 已经验证过的部分（不需要 token）

- 构件生成：`--dry-run` 跑通，zip 523 文件 / 2 046 934 B；
- 创空间代码：`import app` 建出 Blocks（12 个组件），`launch()` 后本机 `HTTP 200`、29 334 B；
- notebook：5 个代码单元按顺序执行全过（`--selftest` 12 例 + 读回门禁报告 + 低内存四格 + 判据相图）；
- 判据纯函数：`gate_logic.judge/report/phase_diagram` 单测过（与门语义、随带宽单调翻转）。

## 还没做的

- **实际上传**：等一个有效的 `MODELSCOPE_API_TOKEN`。没有它，两个仓库都建不出来；
- 创空间的硬件规格：默认 CPU basic 够用（这个 demo 不推理）；若想跑 `les_gate_repro.ipynb` 里的
  真实门禁，需要能放下 9.1 GB 权重 + 盘上 LES GGUF 的实例，那属于另一档。
