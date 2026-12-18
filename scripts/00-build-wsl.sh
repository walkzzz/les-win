#!/usr/bin/env bash
# W1 recon · build llama.cpp-omni (LES runtime) inside WSL2 Ubuntu.
# Pinned to the commit recorded in ../notes. Re-runnable: configure is idempotent.
set -euo pipefail

REPO="${REPO:-/mnt/e/AA_WP/forModelScope/AIHT2027-赛事资料/w1-recon/repos/llama.cpp-omni}"
BUILD="$REPO/build-linux"
JOBS="${JOBS:-12}"

cd "$REPO"
echo "[build] repo   : $REPO"
echo "[build] commit : $(git rev-parse --short HEAD)"
echo "[build] status : $(git status --porcelain | wc -l) modified files"

cmake -B "$BUILD" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DGGML_NATIVE=ON \
  -DLLAMA_CURL=OFF \
  -DLLAMA_BUILD_TESTS=OFF \
  -DLLAMA_BUILD_EXAMPLES=ON

ninja -C "$BUILD" -j "$JOBS"

echo "[build] done. binaries:"
ls -l "$BUILD/bin" | head -20
