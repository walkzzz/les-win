"""Summarise the cross-OS repeat benchmark into evidence/xos/summary.json.

Inputs: the `[ Prompt: x t/s | Generation: y t/s ]` footer that llama-cli prints at
exit, harvested from the per-run logs of the Windows and Linux repeat benches.

The point of a separate summariser is that the numbers in the report are derived
from files, not typed by hand: rerun the benches, rerun this, and the report can be
regenerated. Medians are used because single 32-token runs on a laptop are noisy
(the first run also pays for reading 9 GB of weights).
"""

from __future__ import annotations

import json
import re
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
XOS = ROOT / ".tmp_xos"
OUT = ROOT / "evidence" / "xos"

FOOTER = re.compile(r"\[ Prompt:\s*([\d.]+)\s*t/s\s*\|\s*Generation:\s*([\d.]+)\s*t/s\s*\]")


def harvest(paths: list[Path]) -> dict[str, dict]:
    runs: dict[str, dict] = {}
    for path in paths:
        text = path.read_text(encoding="utf-8", errors="replace")
        matches = FOOTER.findall(text)
        if not matches:
            continue
        prompt, gen = matches[-1]
        tag = path.stem
        platform = "windows" if tag.startswith("win") else "linux"
        config = "les" if "-les" in tag else "resident"
        runs[tag] = {"platform": platform, "config": config,
                     "prompt_tps": float(prompt), "gen_tps": float(gen),
                     "source": str(path.relative_to(ROOT))}
    return runs


def group(runs: dict[str, dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for platform in ("windows", "linux"):
        for config in ("resident", "les"):
            gens = [r["gen_tps"] for r in runs.values()
                    if r["platform"] == platform and r["config"] == config]
            if not gens:
                continue
            out[f"{platform}/{config}"] = {
                "gen_tps_median": statistics.median(gens),
                "gen_tps_min": min(gens),
                "gen_tps_max": max(gens),
                "n": len(gens),
            }
    return out


def main() -> int:
    rep = sorted(XOS.glob("win-rep/*.log")) + sorted(XOS.glob("rep/lin-*.out"))
    runs = harvest(rep)
    if not runs:
        raise SystemExit(f"no timing footers found under {XOS}")
    groups = group(runs)

    OUT.mkdir(parents=True, exist_ok=True)
    payload = {"runs": runs, "groups": groups,
               "note": "gen_tps is tokens/s reported by llama-cli at exit; "
                       "LLAMA_MOE_LOG_EVERY_STEP=0 for every run in this table"}
    (OUT / "summary.json").write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
                                      encoding="utf-8")

    print(f"wrote {OUT / 'summary.json'}")
    print(f"{'group':<18} {'median':>7} {'min':>6} {'max':>6}  n")
    for key, g in groups.items():
        print(f"{key:<18} {g['gen_tps_median']:>7.2f} {g['gen_tps_min']:>6.2f} "
              f"{g['gen_tps_max']:>6.2f}  {g['n']}")

    for key, g in groups.items():
        platform = key.split("/")[0]
        base = groups.get(f"{platform}/resident", {}).get("gen_tps_median")
        if base and key.endswith("/les"):
            print(f"LES penalty on {platform}: "
                  f"{100 * (g['gen_tps_median'] / base - 1):+.0f}% vs resident")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
