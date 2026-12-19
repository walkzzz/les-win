#!/usr/bin/env python
"""Token-consistency acceptance check: baseline vs LES streaming, fixed and reproducible.

The赛题 asks for "逐 token 输出一致".  Chapter 8 of notes/01-build-and-baseline.md shows that
upstream llama.cpp itself flips greedy output when you change --repack or the batch width, so
the only meaningful check pins every such knob:

    binary, prompt, seed, temp, threads, batch width, --repack state

This script runs both sides with that pinning, then reports
  * the longest common prefix of the generated text (chars and a token-count estimate)
  * whether the two paths agree over the whole generation

Usage: python acceptance.py [--n 128] [--skip-ppl]
Exit code 0 if identical, 2 if they diverge (so CI can gate on it).
"""
import argparse
import os
import re
import subprocess
import sys

CLI = os.environ.get("LES_CLI_BIN", r"D:\les\build\bin\llama-cli.exe")
PPL = os.environ.get("LES_PPL_BIN", r"D:\les\build\bin\llama-perplexity.exe")
RES = os.environ.get("LES_MODEL", r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf")
LES = os.environ.get("LES_MODEL_LES", r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf")
OUT = os.environ.get("LES_OUT", r"D:\les\runs\acceptance")

PINNED = ["-p", "The sky is", "-c", "1024", "--temp", "0", "--seed", "42",
          "--no-warmup", "--no-jinja", "--chat-template", "chatml",
          "-t", "6", "--no-repack"]
# NOTE (Linux): do NOT add "-no-cnv" here. This build rejects it ("--no-conversation is not
# supported by llama-cli"), and because the harness compares whatever text came back, the
# rejection message reads as a 82-char "IDENTICAL" pair -- a false green. If llama-cli ever
# loops on a non-TTY stdin, feed "/exit\n" (as generate() does) instead of a flag.
BATCH = 512  # pinned; overridden by --batch
LES_LINE = re.compile(r"(?m)^\[les\].*$\n?")
NOISE = re.compile(r"llama-cli\.exe\s*:|CategoryInfo|FullyQualifiedErrorId|RemoteException"
                   r"|所在位置|^\s*\+|^\s*$")
# The Linux build writes its generated text only when stdout is a pty; on a plain pipe it
# produces an empty file (the model loads, decode runs, `[les]` goes to stderr, text vanishes).
# So on POSIX we run through `script -qec`, add `-st` (single turn) and clean the pty chrome.
POSIX = os.name != "nt"
PTY_SPINNER = re.compile(r"\|[-\\/]\s*")
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\?\[[0-9;?]*[A-Za-z]")
LES_ANY = re.compile(r"\x1b?\[les\][^\n]*")     # telemetry can start mid-line after a spinner


def _pty_clean(text):
    """Undo the damage a merged pty stream does: telemetry, escapes, backspaces, spinner frames."""
    text = LES_ANY.sub("", text)
    text = ANSI.sub("", text).replace("\x08", "").replace("\r", "")
    text = PTY_SPINNER.sub("", text)
    text = re.sub(r"^[^\w\"<\[]+", "", text)     # leading spinner debris
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"\s+([.,?!;:])", r"\1", text)
    text = re.sub(r'"\s+', '"', text)
    return re.sub(r'\s+"', '"', text)


def _posix_cmd(cmd):
    """Wrap an argv in `setsid script -qec ...` so the child gets a pty and cannot be stopped."""
    import shlex
    inner = " ".join(shlex.quote(c) for c in cmd)
    return ["setsid", "script", "-qec", inner, "/dev/null"]


def strip_les_noise(text, prompt="The sky is"):
    body = text.split("[ Prompt:")[0]
    if POSIX:                        # pty merges stderr: telemetry lands mid-word
        body = _pty_clean(body)
    lines = body.splitlines()
    start = 0
    for i, line in enumerate(lines):
        if "Loading model" in line:
            start = i + 1
    keep = []
    for line in lines[start:]:
        if NOISE.search(line) or ".gguf" in line or "/exit" in line or "Ctrl+C" in line:
            continue
        keep.append(line)
    out = "".join(keep)
    if out.strip() and not POSIX:
        return out
    # POSIX: the banner sits after the "Loading model" line on Windows but before the chat
    # prompt on Linux, so cut from the prompt echo instead of trusting the banner offset.
    marker_idx = body.rfind("> " + prompt)
    if marker_idx != -1:
        tail = body[marker_idx + 2 + len(prompt):]
        cleaned = "".join(l for l in tail.splitlines()
                          if not NOISE.search(l) and ".gguf" not in l
                          and "/exit" not in l and "Ctrl+C" not in l)
        if cleaned.strip():
            return _pty_clean(cleaned) if POSIX else cleaned
    if out.strip():
        return out
    # Fallback for builds that do not print "Loading model" (e.g. the Linux binary):
    # the generated text is what follows the last echo of the prompt.
    marker = body.rfind(prompt)
    if marker == -1:
        return out
    tail = body[marker + len(prompt):]
    return "".join(l for l in tail.splitlines()
                   if not NOISE.search(l) and ".gguf" not in l
                   and "/exit" not in l and "Ctrl+C" not in l)


def generate(model, extra, env_extra, n, tag, batch):
    env = dict(os.environ)
    env.update(env_extra)
    cmd = [CLI, "-m", model] + PINNED + ["-b", str(batch), "-n", str(n)] + extra
    if POSIX:
        cmd = cmd[:3] + ["-st"] + cmd[3:] if "-st" not in cmd else cmd
        cmd = _posix_cmd(cmd)
    p = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    log = (p.stdout or "") + (p.stderr or "")
    path = os.path.join(OUT, tag + ".log")
    open(path, "w", encoding="utf-8").write(log)
    return strip_les_noise(log)


def ppl(model, extra, env_extra, tag):
    txt = os.path.join(OUT, "ppl_text.txt")
    if not os.path.exists(txt):
        return None
    env = dict(os.environ)
    env.update(env_extra)
    cmd = [PPL, "-m", model, "-f", txt, "-c", "512", "-b", "32",
           "--chunks", "1", "-t", "6", "--no-repack"] + extra
    p = subprocess.run(cmd, input="", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=env)
    log = (p.stdout or "") + (p.stderr or "")
    open(os.path.join(OUT, tag + "_ppl.log"), "w", encoding="utf-8").write(log)
    m = re.findall(r"Final estimate: PPL = ([0-9.]+)", log)
    return float(m[0]) if m else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=128)
    ap.add_argument("--les-cache", type=int, default=48)
    ap.add_argument("--skip-ppl", action="store_true")
    ap.add_argument("--batch", type=int, default=512)
    ap.add_argument("--prefetch", type=int, default=0, help="prefetch depth; 0 = off")
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)

    les_env = {"LLAMA_MOE_LOG_EVERY_STEP": "1",
               "LLAMA_MOE_DECODE_WINDOW": str(a.les_cache),
               "LLAMA_MOE_LOOKAHEAD_PREFETCH": "1" if a.prefetch else "0",
               "LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH": str(a.prefetch or 16)}

    base = generate(RES, [], {}, a.n, "baseline", a.batch)
    les = generate(LES, ["--moe-slot-bank", str(a.les_cache)], les_env, a.n, "les", a.batch)

    common = 0
    if not base or not les:
        # 0-byte output is not "two different answers", it is a dead instrument: the usual
        # cause on Windows is a CLI whose DLLs are not on PATH (STATUS_DLL_NOT_FOUND), on Linux
        # a non-TTY stdout. Reporting this as DIVERGED hides a setup bug behind a verdict.
        print("baseline    : %d chars (resident mmap)" % len(base))
        print("les         : %d chars (streamed, cache %d, prefetch %d)"
              % (len(les), a.les_cache, a.prefetch))
        print("verdict     : BROKEN  empty output - check toolchain on PATH / pty, not the model")
        return 5
    for x, y in zip(base, les):
        if x != y:
            break
        common += 1

    print("prompt      : 'The sky is', greedy, seed 42, t=6, b=%d, --no-repack" % a.batch)
    print("baseline    : %d chars (resident mmap)" % len(base))
    print("les         : %d chars (streamed, cache %d, prefetch %d)" % (len(les), a.les_cache, a.prefetch))
    print("common      : %d chars" % common)
    verdict = "IDENTICAL" if base == les and base else "DIVERGED"
    print("verdict     : %s" % verdict)
    if verdict == "DIVERGED" and common < min(len(base), len(les)):
        print("  at        : ...%r" % base[max(0, common - 40):common])
        print("  baseline  : %r" % base[common:common + 40])
        print("  les       : %r" % les[common:common + 40])

    if not a.skip_ppl:
        pb = ppl(RES, [], {}, "baseline")
        pl = ppl(LES, ["--moe-slot-bank", str(a.les_cache)], les_env, "les")
        if pb and pl:
            print("ppl (b=32)  : baseline %.4f | les %.4f | gap %.3f%%"
                  % (pb, pl, (pl - pb) / pb * 100))

    return 0 if verdict == "IDENTICAL" else 2


if __name__ == "__main__":
    sys.exit(main())



