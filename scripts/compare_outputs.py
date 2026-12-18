"""Compare the text actually produced by different LES configurations.

The runtime interleaves `[les]` accounting lines into the token stream, so the raw log
is not directly diffable. Strip those lines, drop loader noise, and compare what each
run decoded. This matters because the competition scores submissions on *identical
per-token output* — if changing the decode window changes the answer, that is a bug or
a numerics problem, not a tuning knob.

    python compare_outputs.py run1.log run2.log ...
"""
import re
import sys

LES_LINE = re.compile(r"\[les\][^\n]*")
NOISE = re.compile(
    r"(llama_|llm_load|load time|Loading model|Failed to load|system_info|"
    r"print_info|sampling|generate:|main:|srv |common_|encode|decode:|"
    r"^>|Exiting|build:|model type|model params|modalities|available commands|"
    r"^\s*$)")

PROMPT_END = re.compile(r"\[ Prompt:")


def clean(path):
    text = open(path, "rb").read().decode("utf-8", "replace")
    body = PROMPT_END.split(text)[0]
    body = LES_LINE.sub("", body)
    lines = body.splitlines()
    # everything before the last "Loading model..." is banner/loader chatter
    start = 0
    for i, line in enumerate(lines):
        if "Loading model" in line:
            start = i + 1
    keep = []
    for line in lines[start:]:
        s = line.strip()
        if not s or NOISE.search(line):
            continue
        if ".gguf" in line or "/exit" in line or "Ctrl+C" in line:
            continue
        keep.append(line)
    return "".join(keep)


def main():
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    outs = {}
    for p in sys.argv[1:]:
        parts = p.replace("/", "\\").split("\\")
        key = "\\".join(parts[-2:]) if len(parts) > 1 else parts[-1]
        outs[key] = clean(p)

    names = list(outs)
    base = names[0]
    print("baseline: %s (%d chars)" % (base, len(outs[base])))
    print("  text: %r" % outs[base][:160])
    for n in names[1:]:
        a, b = outs[base], outs[n]
        i = 0
        while i < min(len(a), len(b)) and a[i] == b[i]:
            i += 1
        same = a == b
        print("\n%-28s len=%d  %s  common prefix=%d" %
              (n, len(b), "IDENTICAL" if same else "DIFFERS", i))
        if not same:
            print("  base : ...%r" % a[max(0, i - 30):i + 40])
            print("  other: ...%r" % b[max(0, i - 30):i + 40])


if __name__ == "__main__":
    main()
