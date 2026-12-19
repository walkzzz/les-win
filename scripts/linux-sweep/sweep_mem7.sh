#!/usr/bin/env bash
# 第七批：ABBA 交替 + 四配置（base/les48/les64/lespf），压次序效应；6 与 7 GiB，3 个区块
# 目的：判清 6->8 GiB 的反常（base 变慢）与 LES 反超是否成立。
set -u

SRC=/root/les-linux/xos/memsweep
BIN=/root/les-linux/build-linux/bin/llama-cli
MODEL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M.gguf
MODELL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf
export LD_LIBRARY_PATH=/root/les-linux/build-linux/bin
mkdir -p "$SRC"
SUM=$SRC/summary-abba.tsv

run_one() {
  lim=$1; cfg=$2; rep=$3
  cg=/sys/fs/cgroup/memory/sweep7-${lim}-${cfg}-${rep}
  mkdir -p "$cg" 2>/dev/null
  if ! echo $((lim * 1024 * 1024 * 1024)) > "$cg/memory.limit_in_bytes" 2>/dev/null; then
    echo "SKIP lim=$lim cfg=$cfg"; return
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

  runner=/tmp/sweep2_run_${lim}_${cfg}_${rep}.sh
  {
    echo '#!/bin/bash'
    echo "exec \"$BIN\" -m \"$mdl\" -p \"The sky is\" -c 1024 -b 512 -n 32 --temp 0 --seed 42 --no-warmup --no-jinja --chat-template chatml -t 6 -st --no-repack $extra"
  } > "$runner"
  chmod +x "$runner"

  out=$SRC/abba-lim${lim}-${cfg}-b${rep}.out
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

for lim in 6 7; do
  for blk in 1 2 3; do
    if [ $((blk % 2)) -eq 1 ]; then order="base les les64 lespf"; else order="lespf les64 les base"; fi
    for cfg in $order; do run_one "$lim" "$cfg" "$blk"; done
  done
done
echo "ALL DONE"
