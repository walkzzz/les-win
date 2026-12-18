#!/usr/bin/env python
"""Publish the two ModelScope-side artifacts (model repo + studio).

    set MODELSCOPE_API_TOKEN=ms-xxxxxxxx      # 或 --token ms-xxxx
    python scripts\\publish_modelscope.py --dry-run     # 只建构件，不上传
    python scripts\\publish_modelscope.py               # 建仓 + 上传

What gets published (both public, MIT):

    models/MScope622614/les-win-repro   复现资产：补丁/脚本/证据/notebook/模型卡 + 一个 zip
    studios/MScope622614/les-win-gate   不跑模型的「预取判决器」demo（gradio，CPU 即可）

The GitHub side stays the canonical code repo; these two only carry what ModelScope
needs so the two ends can cross-link.
"""
import argparse
import os
import shutil
import subprocess
import sys
import zipfile

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIST = os.path.join(REPO_ROOT, "dist")
PACK_DIRS = ["patches", "scripts", "notes", "docs", "evidence", "notebooks", "studio"]
PACK_FILES = ["README.md", "QUICKSTART.md", "LICENSE", "NOTICE"]


def stage_model_repo(ns: str) -> str:
    out = os.path.join(DIST, "ms-model")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)

    # 1) the card
    shutil.copy2(os.path.join(REPO_ROOT, "modelscope", "README.md"), os.path.join(out, "README.md"))

    # 2) one zip with everything needed to reproduce, so people can grab a single file
    zpath = os.path.join(out, "les-win-repro-pack.zip")
    n = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for d in PACK_DIRS:
            base = os.path.join(REPO_ROOT, d)
            for root, _, files in os.walk(base):
                for f in files:
                    src = os.path.join(root, f)
                    rel = os.path.relpath(src, REPO_ROOT)
                    z.write(src, rel)
                    n += 1
        for f in PACK_FILES:
            src = os.path.join(REPO_ROOT, f)
            if os.path.exists(src):
                z.write(src, f)
                n += 1

    # 3) the notebook on its own, so ModelScope's notebook viewer can open it directly
    shutil.copy2(os.path.join(REPO_ROOT, "notebooks", "les_gate_repro.ipynb"),
                 os.path.join(out, "les_gate_repro.ipynb"))
    shutil.copy2(os.path.join(REPO_ROOT, "LICENSE"), os.path.join(out, "LICENSE"))
    if os.path.exists(os.path.join(REPO_ROOT, "NOTICE")):
        shutil.copy2(os.path.join(REPO_ROOT, "NOTICE"), os.path.join(out, "NOTICE"))

    size = os.path.getsize(zpath)
    print(f"[stage] {out}: {n} files in zip, zip = {size/1024/1024:.2f} MB")
    return out


def stage_studio(ns: str) -> str:
    out = os.path.join(DIST, "ms-studio")
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out, exist_ok=True)
    for f in ("app.py", "gate_logic.py", "requirements.txt"):
        shutil.copy2(os.path.join(REPO_ROOT, "studio", f), os.path.join(out, f))
    # studio README doubles as the space description
    shutil.copy2(os.path.join(REPO_ROOT, "studio", "README.md"), os.path.join(out, "README.md"))
    print(f"[stage] {out}: {sorted(os.listdir(out))}")
    return out


def publish(token: str, ns: str, model_id: str, studio_id: str, model_dir: str, studio_dir: str):
    from modelscope.hub.api import HubApi

    # 不要用 GET /api/v1/users/me 校验令牌：它不吃 Bearer（新签的写令牌也回 400 10010104001）。
    # 直接调要用的接口，让真实错误暴露出来。
    api = HubApi(token=token)

    for repo_id, rtype, folder, kwargs in (
        (model_id, "model", model_dir, dict(license="mit", chinese_name="LES 端侧专家流式推理复现资产")),
        (studio_id, "studio", studio_dir, dict(chinese_name="LES 预取判决器")),
    ):
        try:
            print(f"[repo] create {rtype} {repo_id}")
            api.create_repo(repo_id, repo_type=rtype, visibility=5, exist_ok=True, **kwargs)
            print(f"[push] {folder} -> {repo_id}")
            api.upload_folder(repo_id, folder_path=folder, repo_type=rtype,
                              commit_message="les-win: repro pack + prefetch-gate demo")
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            hint = ("401 -> 令牌无效/过期；403 -> 令牌对该 namespace 没有建仓权限"
                    if any(k in msg for k in ("401", "403", "unauthorized", "Unauthorized")) else "")
            print(f"[fail] {repo_id}: {type(e).__name__}: {msg[:300]}\n       {hint}", file=sys.stderr)
            raise

    print("\nmodel  : https://modelscope.cn/models/" + model_id)
    print("studio : https://modelscope.cn/studios/" + studio_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token", default=os.environ.get("MODELSCOPE_API_TOKEN", ""))
    ap.add_argument("--namespace", default="MScope622614")
    ap.add_argument("--model-name", default="les-win-repro")
    ap.add_argument("--studio-name", default="les-win-gate")
    ap.add_argument("--dry-run", action="store_true", help="只建构件，不上传")
    a = ap.parse_args()

    os.makedirs(DIST, exist_ok=True)
    model_dir = stage_model_repo(a.namespace)
    studio_dir = stage_studio(a.namespace)

    if a.dry_run:
        print("\n[dry-run] 构件事就绪；设 MODELSCOPE_API_TOKEN 后去掉 --dry-run 即上传")
        return 0
    if not a.token:
        print("\n[stop] 没有 token：设 MODELSCOPE_API_TOKEN=ms-xxxx（modelscope.cn → 头像 → 访问令牌）",
              file=sys.stderr)
        return 2

    publish(a.token, a.namespace, f"{a.namespace}/{a.model_name}",
            f"{a.namespace}/{a.studio_name}", model_dir, studio_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
