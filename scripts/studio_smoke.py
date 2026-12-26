"""创空间冒烟：证明「页面在转圈」不是后端挂了。

背景（2026-12-26）：用户打开 https://modelscope.cn/studios/MScope622614/les-win-gate 一直停在「加载中…」。
但「加载中」这句话本身不区分三件事：后端没起来 / 前端 bundle 没对上 / 用户浏览器缓存了旧壳。
这个脚本把第一件排除掉：直接打后端的 /config 与 /gradio_api/call/<api>，
拿回真实的判决 markdown。后端答得出结果，问题就在前端或代理层，不必再动代码。

用法：
    python scripts/studio_smoke.py                      # 默认打创空间 app host
    python scripts/studio_smoke.py --host http://127.0.0.1:7860   # 本地先 run studio/app.py
    python scripts/studio_smoke.py --json               # 机器可读（给 CI / 台账用）

退出码：0 全绿 / 1 有失败 / 2 参数或网络错误。
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request

DEFAULT_HOST = "https://mscope622614-les-win-gate.ms.show"
API = "report"
# (带宽 MB/s, 计算 ms/token, 可用 GiB, 常驻 GiB)：故意选 4 GiB 那一格，判据在这里有明确结论
PAYLOAD = [250, 130, 4.0, 8.48]


def _utf8_stdout() -> None:
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass


def _get(url: str, timeout: int = 40) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "les-win-studio-smoke/1.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _post(url: str, payload: dict, timeout: int = 60) -> dict:
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers={
        "User-Agent": "les-win-studio-smoke/1.0",
        "Content-Type": "application/json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def check(host: str) -> dict:
    host = host.rstrip("/")
    out = {"host": host, "checks": [], "ok": False}

    def add(name, ok, detail):
        out["checks"].append({"name": name, "ok": bool(ok), "detail": detail})

    # 1. /config：前端壳能不能拿到组件树（这一步 200 说明 gradio 后端起来了）
    try:
        cfg = json.loads(_get(host + "/config").decode())
        ver = cfg.get("version")
        ncomps = len(cfg.get("components") or [])
        ndeps = len(cfg.get("dependencies") or [])
        add("config", ncomps > 0, "version=%s components=%s dependencies=%s" % (ver, ncomps, ndeps))
    except Exception as e:  # noqa: BLE001
        add("config", False, "取不到 /config: %s" % e)
        return out

    # 2. 一次真实调用：POST 拿 event_id，再 GET SSE 拿判决正文
    try:
        ev = _post(host + "/gradio_api/call/" + API, {"data": PAYLOAD}).get("event_id")
        add("call", bool(ev), "event_id=%s" % ev)
        if not ev:
            return out
        body = ""
        for _ in range(12):            # 后端要算表格，给 12 次轮询
            raw = _get(host + "/gradio_api/call/%s/%s" % (API, ev)).decode()
            if "event: complete" in raw or "event: error" in raw:
                body = raw
                break
            time.sleep(1.5)
        ok = "event: complete" in body
        snippet = ""
        if '"' in body:
            try:
                first = body.split("data: ", 1)[1].strip().splitlines()[0]
                arr = json.loads(first)
                snippet = (arr[0] or "").splitlines()[0][:60]
            except Exception:  # noqa: BLE001
                snippet = body[:60]
        add("result", ok, "首行=%r" % snippet if ok else "没有 complete 事件：%r" % body[:120])
    except Exception as e:  # noqa: BLE001
        add("call", False, "调用失败: %s" % e)
        return out

    out["ok"] = all(c["ok"] for c in out["checks"])
    return out


def main() -> int:
    _utf8_stdout()
    ap = argparse.ArgumentParser(description="创空间后端冒烟（排除「加载中」= 后端挂了）")
    ap.add_argument("--host", default=DEFAULT_HOST)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    try:
        r = check(a.host)
    except urllib.error.URLError as e:
        print("网络错误：%s" % e)
        return 2
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
    else:
        print("host: %s" % r["host"])
        for c in r["checks"]:
            print("  [%s] %-7s %s" % ("ok" if c["ok"] else "FAIL", c["name"], c["detail"]))
        print("结论：%s" % ("后端正常（若浏览器仍转圈，问题在前端/代理/缓存）" if r["ok"]
                          else "后端有问题，看上面 FAIL 那一行"))
    return 0 if r["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
