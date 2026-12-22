#!/usr/bin/env bash
# 第八批：修正批 7 的四配置分支（批 7 的 case 漏了 les64，那一列实际跑成常驻，
# 靠 majfault 高段可辨，见 docs/decision-table.md §五）；ABBA 交替压次序效应，
# 复测 6/7 GiB，另补 5.5 GiB 一格夹紧 0.6 换班点。n=3。
set -u

SRC=/root/les-linux/xos/memsweep
BIN=/root/les-linux/build-linux/bin/llama-cli
MODEL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M.gguf
MODELL=/root/les-models/MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf
export LD_LIBRARY_PATH=/root/les-linux/build-linux/bin
mkdir -p "$SRC"
SUM=$SRC/summary-abba2.tsv

gib_bytes() { awk -v g="$1" 'BEGIN{printf "%d", g*1024*1024*1024}'; }

run_one() {
  lim=$1; cfg=$2; rep=$3
  bytes=$(gib_bytes "$lim")
  cg=/sys/fs/cgroup/memory/sweep8-${lim}-${cfg}-${rep}
  mkdir -p "$cg" 2>/dev/null
  if ! echo "$bytes" > "$cg/memory.limit_in_bytes" 2>/dev/null; then
    echo "SKIP lim=$lim cfg=$cfg"; return
  fi
  echo 0 > "$cg/memory.swappiness" 2>/dev/null || true
  echo 3 > /proc/sys/vm/drop_caches

  mdl=$MODEL; extra=""; pf=0; depth=0
  case "$cfg" in
    base)  mdl=$MODEL ;;
    les)   mdl=$MODELL; extra="--moe-slot-bank 48" ;;
    les64) mdl=$MODELL; extra="--moe-slot-bank 64" ;;
    lespf) mdl=$MODELL; extra="--moe-slot-bank 64"; pf=1; depth=16 ;;
  esac
  export LLAMA_MOE_LOOKAHEAD_PREFETCH=$pf
  export LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH=$depth
  export LLAMA_MOE_LOG_EVERY_STEP=0

  runner=/tmp/sweep8_run_${lim}_${cfg}_${rep}.sh
  {
    echo '#!/bin/bash'
    echo "exec \"$BIN\" -m \"$mdl\" -p \"The sky is\" -c 1024 -b 512 -n 32 --temp 0 --seed 42 --no-warmup --no-jinja --chat-template chatml -t 6 -st --no-repack $extra"
  } > "$runner"
  chmod +x "$runner"

  out=$SRC/abba2-lim${lim}-${cfg}-b${rep}.out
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

for lim in 5.5 6 7; do
  for blk in 1 2 3; do
    if [ $((blk % 2)) -eq 1 ]; then order="base les les64 lespf"; else order="lespf les64 les base"; fi
    for cfg in $order; do run_one "$lim" "$cfg" "$blk"; done
  done
done
echo "ALL DONE"
