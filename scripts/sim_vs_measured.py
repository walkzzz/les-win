#!/usr/bin/env python
"""离线仿真 vs 实机：把「每 token 读多少、命中率多少」合成成吞吐，再与实测比。

课题 7.3 要求「离线仿真与实机对照」。这里刻意做成**零拟合**：模型里出现的每个数
都来自 evidence 里的实测，没有一个是为了对上曲线调出来的。

    tps_pred = 1 / ( compute_ms
                     + bytes_per_token * (1-hit) / BW_DEV     # 真落盘的那部分
                     + bytes_per_token * hit      / BW_HOT )   # 命中页缓存的那部分

参数来源（都在仓库里，可复核）：
    bytes_per_token, hit   evidence/nvme/anchor/capcurve.log（同一次运行里由计数器量出）
    BW_DEV  739 MiB/s      evidence/nvme/anchor/summary.txt（SEQ 2 GiB / 2.8 s）
    BW_HOT  7577 MiB/s     evidence/nvme/contend/summary.txt（none/pf16 的 avg_realio）
    compute_ms 130         docs/decision-table.md 的纯计算耗时口径

输出逐格 pred / measured / 误差，以及 MAPE。**误差大不许调用方偷偷放宽**：
判据是 `--max-mape`，超过就退 1，说明「这个合成方式在解释实机」这件事不成立。

退出码：0 误差在界内；1 超界；2 缺输入（不是「没问题」）。
"""
import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPCURVE = os.path.join(ROOT, "evidence", "nvme", "anchor", "capcurve.log")

BW_DEV = 739.0      # MiB/s，SEQ（anchor 的 2 MiB 顺序锚点，保守下界）
BW_HOT = 7577.0     # MiB/s，命中页缓存时的等效带宽
BW_DIRECT = 954.0   # MiB/s，dd iflag=direct bs=4M 三轮中位（2026-12-26 WSL 实测 1.0–1.4 GB/s）
COMPUTE_MS = 130.0

ROW = re.compile(
    r"^(c\d+(?:nopf|pf\d+))\s+(warm|cold)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s*$")


def parse_curve(path):
    rows = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for ln in f:
            m = ROW.match(ln.strip())
            if not m:
                continue
            cfg, mode, tps, mib, _pread, hit = m.groups()
            rows.append({
                "cfg": cfg, "mode": mode,
                "tps": float(tps), "mib": float(mib), "hit": float(hit) / 100.0,
            })
    return rows


def predict(mib, hit, compute_ms=COMPUTE_MS, bw_dev=BW_DEV, bw_hot=BW_HOT):
    if mib <= 0:
        return None
    sec = compute_ms / 1000.0 + mib * (1.0 - hit) / bw_dev + mib * hit / bw_hot
    return 1.0 / sec


def compare(rows, max_mape=None):
    """只比 warm 且真跑起来的格；cold 全 0 是跑挂的（capcurve 里 gen=0.00）。"""
    cells, errs = [], []
    for r in rows:
        if r["mode"] != "warm" or r["tps"] <= 0 or r["mib"] <= 0:
            continue
        p = predict(r["mib"], r["hit"])
        err = (p - r["tps"]) / r["tps"]
        cells.append((r["cfg"], r["tps"], p, err))
        errs.append(abs(err))
    mape = sum(errs) / len(errs) if errs else None
    ok = None if mape is None else (max_mape is None or mape <= max_mape)
    return cells, mape, ok


def selftest():
    """三条不许破的性质：单调、有界、缺输入不许当通过。"""
    a = predict(643.7, 0.216)
    b = predict(643.7, 0.216)
    assert abs(a - b) < 1e-12, "同参数两次预测必须相同"
    assert predict(643.7, 0.9) > predict(643.7, 0.1), "命中率越高必须越快"
    assert predict(1000.0, 0.2) < predict(500.0, 0.2), "读得越多必须越慢"
    assert 0 < predict(643.7, 0.216) < 20, "预测值必须落在人类可读范围"
    assert predict(0, 0.5) is None, "零读取应判不可算而不是除零"
    rows = [{"cfg": "c32nopf", "mode": "warm", "tps": 4.0, "mib": 643.7, "hit": 0.216},
            {"cfg": "c48nopf", "mode": "warm", "tps": 4.6, "mib": 520.3, "hit": 0.366},
            {"cfg": "c24nopf", "mode": "cold", "tps": 0.0, "mib": 0.0, "hit": 0.0}]
    cells, mape, _ = compare(rows)
    assert len(cells) == 2, "cold / 零吞吐的格不许进统计（那是跑挂的）"
    assert 0 <= mape, "MAPE 必须非负"
    print("SELFTEST PASS: 单调性 / 有界性 / 除零 / 冷格剔除 四条性质成立")
    return 0


def _utf8_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def device_mode(path):
    """用「设备实读字节」而不是「逻辑 pread 字节」再算一遍。

    2026-12-26 实测（evidence/linux-devioread/summary.tsv）：c48 冷跑 32 token，
    设备只读了 7318 MiB，即 228.7 MiB/token，而逻辑读到的是 520.3 MiB/token；
    紧接着的第二次只剩 18.8 MiB/token、第三次 0。也就是说 slot/repack 缓存
    把「逻辑读」吸收掉 56%（冷）到 96%（热）——逻辑读量不能直接当 IO 成本。
    """
    if not os.path.exists(path):
        print("缺输入: %s" % path)
        return 2
    rows = []
    with open(path, encoding="utf-8") as f:
        head = f.readline().rstrip("\n").split("\t")
        for ln in f:
            v = ln.rstrip("\n").split("\t")
            if len(v) < 6:
                continue
            d = dict(zip(head, v))
            rows.append((d["cfg"], float(d["tps"]), float(d["per_tok_MiB"])))
    if not rows:
        print("设备读量表是空的")
        return 2
    print("cfg            measured  pred(dev)  err")
    errs = []
    for cfg, meas, per_tok in rows:
        sec = COMPUTE_MS / 1000.0 + per_tok / BW_DIRECT
        pred = 1.0 / sec
        errs.append(abs(pred - meas) / meas)
        print("%-14s %7.2f  %8.2f  %+6.1f%%" % (cfg, meas, pred, (pred - meas) / meas * 100))
    print("MAPE %.1f%%（%d 格；BW_DIRECT=%.0f MiB/s 由 dd iflag=direct 实测）"
          % (sum(errs) / len(errs) * 100, len(rows), BW_DIRECT))
    return 0


def main():
    ap = argparse.ArgumentParser(description="离线合成模型对实测吞吐的对照")
    ap.add_argument("--capcurve", default=CAPCURVE)
    ap.add_argument("--device", default=None,
                    help="切到「设备实读字节」模式：传 evidence/linux-devioread/summary.tsv")
    ap.add_argument("--max-mape", type=float, default=None,
                    help="允许的平均绝对百分比误差（不传只看数，不判红）")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.device:
        return device_mode(a.device)
    if not os.path.exists(a.capcurve):
        print("缺输入: %s（缺证据不许当通过）" % a.capcurve)
        return 2
    rows = parse_curve(a.capcurve)
    cells, mape, ok = compare(rows, a.max_mape)
    if not cells:
        print("没有可比的 warm 格，判不可算")
        return 2
    print("cfg          measured  pred    err")
    for cfg, meas, pred, err in cells:
        print("%-12s %7.2f  %6.2f  %+6.1f%%" % (cfg, meas, pred, err * 100))
    print("MAPE %.1f%%（%d 格；参数全来自实测，未拟合）" % (mape * 100, len(cells)))
    if a.max_mape is not None:
        print("判据 max-mape=%.0f%% -> %s" % (a.max_mape * 100, "PASS" if ok else "FAIL"))
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    _utf8_stdout()
    sys.exit(main())
