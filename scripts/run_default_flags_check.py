import os, subprocess, sys
sys.path.insert(0, ".")
from scan_prefetch_consistency import run, OUT
env = {"LLAMA_MOE_LOG_EVERY_STEP": "1", "LLAMA_MOE_DECODE_WINDOW": "48",
       "LLAMA_MOE_LOOKAHEAD_PREFETCH": "1", "LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH": "16"}
les = run(r"D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf",
          ["--moe-slot-bank", "64"], env, "default_flags_pf16")
print("default flags (repack guard active): %d chars" % len(les))
