import re,sys
pat = re.compile(r"decode #(\d+) tok=(\d+) .*?miss=(\d+) hit=(\d+)")
for p in sys.argv[1:]:
    H=M=0; steps=0
    for line in open(p, encoding="utf-8", errors="replace"):
        m = pat.search(line)
        if not m: continue
        tok=int(m.group(2))
        if tok != 1: continue
        steps+=1; M+=int(m.group(3)); H+=int(m.group(4))
    print(f"{p}: steps={steps} hit={H} miss={M} hit_rate={H/max(1,H+M):.2%}")
