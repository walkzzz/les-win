#!/usr/bin/env python
"""Clone the upstream repo at the pinned commit and apply les-win's patches.

The patches are `git format-patch` output, so `git am` keeps the original authorship and
commit messages; `git apply` is the fallback when the tree is dirty or `am` refuses.
Idempotent: a patch that is already in the tree is reported and skipped, not re-applied.

  python scripts/apply_patches.py --dest D:\\les\\src\\llama.cpp-omni
  python scripts/apply_patches.py --dest .\\upstream --check-only
"""
import argparse
import os
import shutil
import subprocess
import sys

PINNED = "76819dd4b11132bc73cb0a5c0855571a6ea3999f"
UPSTREAM = "https://github.com/tc-mb/llama.cpp-omni"
HERE = os.path.dirname(os.path.abspath(__file__))
PATCH_DIR = os.path.join(os.path.dirname(HERE), "patches")


def run(cmd, cwd=None, check=True, capture=True):
    r = subprocess.run(cmd, cwd=cwd, shell=False,
                       stdout=subprocess.PIPE if capture else None,
                       stderr=subprocess.STDOUT if capture else None,
                       text=True, encoding="utf-8", errors="replace")
    if check and r.returncode != 0:
        sys.exit("FAILED (%d): %s\n%s" % (r.returncode, " ".join(cmd), r.stdout or ""))
    return r


def is_repo(path):
    return os.path.isdir(os.path.join(path, ".git"))


def already_applied(repo, patch_path):
    """git apply --reverse --check succeeds only if the patch is already in the tree."""
    r = run(["git", "apply", "--reverse", "--check", patch_path], cwd=repo, check=False)
    return r.returncode == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--upstream", default=UPSTREAM)
    ap.add_argument("--commit", default=PINNED)
    ap.add_argument("--dest", required=True)
    ap.add_argument("--patch-dir", default=PATCH_DIR)
    ap.add_argument("--check-only", action="store_true")
    a = ap.parse_args()

    dest = os.path.abspath(a.dest)
    patches = sorted(f for f in os.listdir(a.patch_dir) if f.endswith(".patch"))
    if not patches:
        sys.exit("no .patch files in %s" % a.patch_dir)

    if not is_repo(dest):
        if os.path.exists(dest) and os.listdir(dest):
            sys.exit("%s exists and is not a git repo; refusing to touch it" % dest)
        print("[1/3] clone %s" % a.upstream)
        run(["git", "clone", "--quiet", a.upstream, dest])
    else:
        print("[1/3] reuse existing repo %s" % dest)

    print("[2/3] checkout %s" % a.commit[:12])
    run(["git", "checkout", "--quiet", a.commit], cwd=dest)

    print("[3/3] apply %d patch(es)" % len(patches))
    for name in patches:
        path = os.path.join(a.patch_dir, name)
        if already_applied(dest, path):
            print("  - %-58s already applied, skip" % name)
            continue
        check = run(["git", "apply", "--check", path], cwd=dest, check=False)
        if check.returncode != 0:
            sys.exit("  ! %s does not apply cleanly:\n%s" % (name, check.stdout))
        if a.check_only:
            print("  - %-58s would apply" % name)
            continue
        am = run(["git", "am", "--quiet", path], cwd=dest, check=False)
        if am.returncode != 0:
            run(["git", "am", "--abort"], cwd=dest, check=False)
            run(["git", "apply", path], cwd=dest)
            print("  - %-58s applied via git apply (am refused)" % name)
        else:
            print("  - %-58s applied via git am" % name)

    head = run(["git", "log", "--oneline", "-3"], cwd=dest).stdout.strip()
    print("\nHEAD:\n%s" % head)
    print("\n下一步: powershell -File scripts/build.ps1 -Src %s" % dest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
