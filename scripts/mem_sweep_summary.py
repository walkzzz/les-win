"""把内存扫描的 summary.tsv 汇总成一张表，并标出 LES 反超的那一格。

输入（`/root/les-linux/sweep_mem.sh` 产出）：

    limit_gib  cfg  rep  tps  majfault  wall_s  rc

用法：
    python scripts/mem_sweep_summary.py evidence/linux-memsweep/summary.tsv
    python scripts/mem_sweep_summary.py evidence/linux-memsweep/summary.tsv --json out.json

规矩：
- 每组取**中位数**，并同时打印 min~max 与 rep 数——2 个 rep 的中位数不叫"稳定值"，表里要能看见它有多不稳。
- 反超判定用中位数比较，且要求 LES 的 min 也 >= 常驻的 max 才敢写"成立"；否则只写"在噪声内"。
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import defaultdict


def _utf8_stdout() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


def load(path: str) -> dict:
    cells = defaultdict(list)
    with open(path, encoding="utf-8") as fh:
        header = fh.readline().rstrip("\n").split("\t")
        idx = {k: i for i, k in enumerate(header)}
        for line in fh:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < len(header):
                continue
            lim = float(parts[idx["limit_gib"]])
            cfg = parts[idx["cfg"]]
            try:
                tps = float(parts[idx["tps"]])
            except ValueError:
                continue
            cells[(lim, cfg)].append(
                {"tps": tps, "majfault": int(parts[idx["majfault"]]), "wall_s": int(parts[idx["wall_s"]])}
            )
    return cells


def summarize(cells: dict) -> dict:
    out = {}
    for (lim, cfg), rows in cells.items():
        tps = sorted(r["tps"] for r in rows)
        out.setdefault(lim, {})[cfg] = {
            "n": len(tps),
            "median": statistics.median(tps),
            "min": tps[0],
            "max": tps[-1],
            "majfault_median": statistics.median(r["majfault"] for r in rows),
        }
    return dict(sorted(out.items()))


def render(summary: dict) -> str:
    cfgs = ["base", "les", "les64", "lespf"]
    name = {"base": "常驻", "les": "LES48 关预取", "les64": "LES64 关预取", "lespf": "LES64+预取16"}
    rows = ["| 可用内存 GiB | 常驻 t/s (min~max, n) | LES48 关预取 | LES64 关预取 | LES64+预取16 | LES 中位/常驻 中位 | 判决 |",
            "|---|---|---|---|---|---|---|"]
    verdicts = []
    for lim, cell in summary.items():
        line = [f"{lim:g}"]
        for cfg in cfgs:
            c = cell.get(cfg)
            if c:
                line.append(f"**{c['median']:.2f}** ({c['min']:.1f}~{c['max']:.1f}, n={c['n']})")
            else:
                line.append("—")
        b, l = cell.get("base"), cell.get("les")
        if b and l:
            ratio = l["median"] / b["median"]
            if l["min"] >= b["max"]:
                v = f"LES 胜 {ratio:.2f}x（区间不重叠）"
            elif b["min"] >= l["max"]:
                v = f"常驻胜 {1/ratio:.2f}x（区间不重叠）"
            else:
                v = f"噪声内（{ratio:.2f}x，区间重叠）"
            line.append(f"{ratio:.2f}x")
            line.append(v)
            verdicts.append((lim, ratio, v))
        else:
            line.extend(["—", "—"])
        rows.append("| " + " | ".join(line) + " |")
    return "\n".join(rows), verdicts


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("tsv")
    ap.add_argument("--json", help="把汇总另存为 JSON")
    a = ap.parse_args()
    _utf8_stdout()

    summary = summarize(load(a.tsv))
    table, verdicts = render(summary)
    print(table)
    print()
    wins = [v for v in verdicts if v[2].startswith("LES 胜")]
    if wins:
        print(f"LES 明确反超的格子：{', '.join(f'{lim:g} GiB' for lim, _, _ in wins)}")
    else:
        print("没有一格满足「LES 的 min >= 常驻的 max」——反超只在噪声里，别写成结论。")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(summary, fh, ensure_ascii=False, indent=2)
        print(f"[json] {a.json}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
