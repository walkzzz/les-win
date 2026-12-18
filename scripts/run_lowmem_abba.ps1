$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH
$py = "D:\les\src\w1-scripts\lowmem_probe.py"

# order-controlled check of the hold-12 claim (no background contention)
foreach ($pf in @(16, 0, 16, 0)) {
    "=== hold12 cap32 pf$pf ==="
    python $py --hold-gib 12 --cache 32 --prefetch $pf --n 24 --reps 1 2>&1 | Select-String "rep0"
    Start-Sleep 5
}
