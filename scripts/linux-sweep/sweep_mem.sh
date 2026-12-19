#!/usr/bin/env bash
# 内存扫描：可用内存 6 -> 14 GiB，看常驻 / LES / LES+预取 三条曲线在哪相交。
# 协议同 docs/linux-lowmem-regime.md：cgroup v1 memory.limit_in_bytes + swappiness=0 + 每次 drop_caches。
set -u

SRC=/root/les-linux/xos/memsweep
BIN=/root/les-linux/build-linux/bin/llama-cli
MODEL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M.gguf
MODELL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf
export LD_LIBRARY_PATH=/root/les-linux/build-linux/bin
mkdir -p "$SRC"

SUM=$SRC/summary.tsv
[ -f "$SUM" ] || printf 'limit_gib\tcfg\trep\ttps\tmajfault\twall_s\trc\n' > "$SUM"

run_one() {
  lim=$1; cfg=$2; rep=$3
  cg=/sys/fs/cgroup/memory/sweep-${lim}-${cfg}-${rep}
  mkdir -p "$cg" 2>/dev/null
  if ! echo $((lim * 1024 * 1024 * 1024)) > "$cg/memory.limit_in_bytes" 2>/dev/null; then
    echo "SKIP lim=$lim cfg=$cfg: cannot set cgroup limit"; return
  fi
  echo 0 > "$cg/memory.swappiness" 2>/dev/null || true
  echo 3 > /proc/sys/vm/drop_caches

  mdl=$MODEL; extra=""; pf=0; depth=0
  case "$cfg" in
    base)  mdl=$MODEL ;;
    les)   mdl=$MODELL; extra="--moe-slot-bank 48" ;;
    lespf) mdl=$MODELL; extra="--moe-slot-bank 64"; pf=1; depth=16 ;;
  esac
  export LLAMA_MOE_LOOKAHEAD_PREFETCH=$pf
  export LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH=$depth
  export LLAMA_MOE_LOG_EVERY_STEP=0

  runner=/tmp/sweep_run_${lim}_${cfg}_${rep}.sh
  {
    echo '#!/bin/bash'
    echo "exec \"$BIN\" -m \"$mdl\" -p \"The sky is\" -c 1024 -b 512 -n 32 --temp 0 --seed 42 --no-warmup --no-jinja --chat-template chatml -t 6 -st --no-repack $extra"
  } > "$runner"
  chmod +x "$runner"

  out=$SRC/lim${lim}-${cfg}-r${rep}.out
  before=$(awk '/^total_pgmajfault /{print $2}' "$cg/memory.stat")
  t0=$(date +%s)
  sh -c "echo \$\$ > $cg/cgroup.procs; exec setsid script -qec 'bash $runner' /dev/null < /dev/null" > "$out" 2>&1
  rc=$?
  t1=$(date +%s)
  after=$(awk '/^total_pgmajfault /{print $2}' "$cg/memory.stat")
  tps=$(tr -d '\r' < "$out" | grep -o 'Generation: *[0-9.]* t/s' | tail -1 | grep -o '[0-9.]*')
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$lim" "$cfg" "$rep" "${tps:-NA}" "$((after - before))" "$((t1 - t0))" "$rc" >> "$SUM"
  echo "done lim=${lim} cfg=${cfg} rep=${rep} tps=${tps:-NA} majfault=$((after - before)) wall=$((t1 - t0))s rc=$rc"
  rmdir "$cg" 2>/dev/null || true
}

for lim in 6 8 10 12 14; do
  for cfg in base les; do
    for rep in 1 2; do run_one "$lim" "$cfg" "$rep"; done
  done
done
for lim in 8 10 12 14; do run_one "$lim" lespf 1; done
echo "ALL DONE"
