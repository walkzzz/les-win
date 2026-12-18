import os, subprocess, sys
sys.path.insert(0, ".")
from acceptance import strip_les_noise
CLI = r"D:\les\build\bin\llama-cli.exe"
RES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
LES = r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
OUT = r"D:\les\runs\multiprompt"
PIN = ["-p","The sky is","-c","1024","--temp","0","--no-warmup","--no-jinja",
       "--chat-template","chatml","-t","6","-b","512","-n","256","--no-repack"]
def run(model, extra, env, tag, seed):
    e = dict(os.environ); e.update(env)
    cmd = [CLI,"-m",model] + PIN + ["--seed",str(seed)] + extra
    p = subprocess.run(cmd, input="/exit\n", capture_output=True, text=True,
                       encoding="utf-8", errors="replace", env=e)
    log = (p.stdout or "") + (p.stderr or "")
    open(os.path.join(OUT, tag+".log"),"w",encoding="utf-8").write(log)
    return strip_les_noise(log)
for seed in (7, 1234):
    b = run(RES, [], {}, "seed%d_base" % seed, seed)
    env = {"LLAMA_MOE_LOG_EVERY_STEP":"1","LLAMA_MOE_DECODE_WINDOW":"48",
           "LLAMA_MOE_LOOKAHEAD_PREFETCH":"1","LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH":"16"}
    l = run(LES, ["--moe-slot-bank","64"], env, "seed%d_les" % seed, seed)
    common = 0
    for x, y in zip(b, l):
        if x != y: break
        common += 1
    print("seed %-5d base=%-5d les=%-5d common=%-5d %s"
          % (seed, len(b), len(l), common, "IDENTICAL" if b==l else "DIVERGED"), flush=True)
