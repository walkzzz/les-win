$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH
$dummy = "D:\les\runs\_dummy24g.bin"
$py = "D:\les\src\w1-scripts\lowmem_probe.py"

$job = Start-ThreadJob -ScriptBlock {
    param($path, $duty)
    $fs = [IO.File]::Open($path, 'Open', 'Read', 'Read')
    $buf = New-Object byte[] (4MB)
    $sw = [Diagnostics.Stopwatch]::StartNew()
    while ($true) {
        $fs.Seek(0, 'Begin') | Out-Null
        for ($i = 0; $i -lt 6144; $i++) {
            $fs.Read($buf, 0, $buf.Length) | Out-Null
            if ($i % 64 -eq 0) {
                $expect = ($i + 1) * 4 / 1024 / $duty
                $el = $sw.Elapsed.TotalSeconds
                if ($expect -gt $el) { Start-Sleep -Milliseconds ([int](($expect - $el) * 1000)) }
            }
        }
    }
} -ArgumentList $dummy, 0.5
Start-Sleep 8

# reversed order: pf16 first, then pf0, under the same half-rate contention + hold12
foreach ($pf in @(16, 0)) {
    "=== half hold12 cap32 pf$pf (reversed order) ==="
    python $py --hold-gib 12 --cache 32 --prefetch $pf --n 24 --reps 2 2>&1 | Select-String "rep[01]"
}

Stop-Job $job -ErrorAction SilentlyContinue; Remove-Job $job -Force -ErrorAction SilentlyContinue
