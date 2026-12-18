"""Cross-OS / cross-config continuation comparison for the LES gate.

Why this exists
---------------
The gate answer on Windows is "resident and LES produce the identical token stream".
That is a *within-platform* claim.  This script answers the next question: does the
same greedy decode produce the same token stream *across operating systems*
(Windows/MSVC-mingw vs Linux/gcc), and does the LES path still match resident
inside each platform?

It compares the generated continuation, not the whole console log, because:

* the LES build writes `[les] ...` telemetry to stderr, and under a pty those lines
  land in the middle of words;
* llama-cli echoes the prompt twice (`> The sky is` chat echo, and the model often
  quotes the prompt back), so anchoring on the last literal occurrence of the
  prompt silently truncates the answer -- a false "IDENTICAL" of 101 vs 106 chars.

Anchoring is therefore on the chat echo marker `> <prompt>`, and everything after
it up to the `[ Prompt:` timing line is the continuation.

Usage
-----
    python scripts/xos_compare.py --ref win-base=log1.txt \
                                  --other win-les=log2.txt linux=log3.txt

Each pair is reported as IDENTICAL, or DIVERGED together with the byte offset of
the first difference and the two diverging tails, so a divergence can be quoted
in a report instead of being summarised as "looks the same".
"""

from __future__ import annotations

import argparse
import hashlib
import re

LES_SPAN = re.compile(r"\x1b?\[les\][^\n]*")          # LES telemetry, whole span
ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\?\[[0-9;?]*[A-Za-z]")
SPINNER = re.compile(r"\|[-\\/]\s*")                   # '|-\|/-\' progress frames


def scrub(text: str) -> str:
    """Remove LES telemetry, ANSI escapes, backspaces and carriage returns."""
    text = LES_SPAN.sub("", text)
    text = ANSI.sub("", text)
    return text.replace("\x08", "").replace("\r", "")


def continuation(text: str, prompt: str = "The sky is") -> str:
    """Return the generated continuation of `prompt` from a llama-cli console log."""
    text = scrub(text)
    marker = f"> {prompt}"
    i = text.rfind(marker)                       # chat echo, not the quoted prompt
    if i < 0:
        raise SystemExit(f"prompt echo {marker!r} not found in log")
    seg = text[i + len(marker):]
    seg = seg.split("[ Prompt:")[0]              # drop the timing footer
    seg = SPINNER.sub("", seg)
    seg = re.sub(r"</?think>", "", seg)
    seg = re.sub(r"^[^\w\"]+", "", seg)          # leading spinner debris
    seg = re.sub(r"\s+", " ", seg)
    seg = re.sub(r"\s+([.,?!;:])", r"\1", seg)   # telemetry split inside a token
    seg = re.sub(r'"\s+', '"', seg)              # ditto around quotes
    seg = re.sub(r'\s+"', '"', seg)
    return seg.strip()


def sha16(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()[:16]


def first_diff(a: str, b: str) -> int:
    for i, (x, y) in enumerate(zip(a, b)):
        if x != y:
            return i
    return min(len(a), len(b))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ref", required=True, metavar="TAG=PATH",
                    help="reference run, e.g. win-base=runs/win-base.log")
    ap.add_argument("--other", required=True, nargs="+", metavar="TAG=PATH")
    ap.add_argument("--prompt", default="The sky is")
    args = ap.parse_args()

    def load(spec: str) -> tuple[str, str]:
        tag, _, path = spec.partition("=")
        if not path:
            raise SystemExit(f"expected TAG=PATH, got {spec!r}")
        with open(path, encoding="utf-8", errors="replace") as fh:
            return tag, continuation(fh.read(), args.prompt)

    ref_tag, ref = load(args.ref)
    runs = [(ref_tag, ref)] + [load(s) for s in args.other]

    width = max(len(t) for t, _ in runs)
    print(f"{'run':<{width}}  chars  sha16             continuation")
    for tag, txt in runs:
        print(f"{tag:<{width}}  {len(txt):<5}  {sha16(txt):<16}  {txt[:64]!r}")

    print()
    diverged = 0
    for tag, txt in runs[1:]:
        if txt == ref:
            print(f"{tag} vs {ref_tag}: IDENTICAL ({len(txt)} chars, sha16 {sha16(txt)})")
        else:
            diverged += 1
            off = first_diff(ref, txt)
            print(f"{tag} vs {ref_tag}: DIVERGED at char {off}")
            print(f"    {ref_tag}: ...{ref[max(0, off - 20):off + 40]!r}")
            print(f"    {tag}: ...{txt[max(0, off - 20):off + 40]!r}")

    print(f"\ndistinct continuations: {len({t for _, t in runs})} / {len(runs)}")
    return 0 if diverged == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
