$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH
$cli = "D:\les\build\bin\llama-cli.exe"
$les = "D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
$dummy = "D:\les\runs\_dummy24g.bin"
$out = "D:\les\runs\contend"
New-Item -ItemType Directory -Force $out | Out-Null

# 24 GiB dummy (larger than usable RAM -> cannot be cached whole)
if (-not (Test-Path $dummy) -or (Get-Item $dummy).Length -lt 24GB) {
    $fs = [IO.File]::Open($dummy, 'Create', 'Write', 'None')
    $chunk = New-Object byte[] (16MB)
    for ($i = 0; $i -lt (24 * 64); $i++) { $fs.Write($chunk, 0, $chunk.Length) }
    $fs.Flush($true); $fs.Close()
}

function Start-Reader([double]$duty) {
    Start-ThreadJob -ScriptBlock {
        param($path, $duty)
        $fs = [IO.File]::Open($path, 'Open', 'Read', 'Read')
        $buf = New-Object byte[] (4MB)
        $pass = 0; $sw = [Diagnostics.Stopwatch]::StartNew()
        while ($true) {
            $fs.Seek(0, 'Begin') | Out-Null
            for ($i = 0; $i -lt 6144; $i++) {          # 24 GiB / 4 MiB
                $fs.Read($buf, 0, $buf.Length) | Out-Null
                if ($duty -lt 1.0 -and ($i % 64 -eq 0)) {
                    $expect = ($i + 1) * 4 / 1024 / $duty     # seconds of wall time owed
                    $el = $sw.Elapsed.TotalSeconds
                    if ($expect -gt $el) { Start-Sleep -Milliseconds ([int](($expect - $el) * 1000)) }
                }
            }
            $pass++
        }
    } -ArgumentList $dummy, $duty
}

foreach ($level in @(@(1.0, 'max'), @(0.5, 'half'), @(0.25, 'quarter'), @(0.0, 'none'))) {
    $duty = $level[0]; $name = $level[1]
    $job = $null
    if ($duty -gt 0) { $job = Start-Reader $duty; Start-Sleep 8 }

    foreach ($pf in @(0, 16)) {
        $env:LLAMA_MOE_LOG_EVERY_STEP = "1"
        $env:LLAMA_MOE_DECODE_WINDOW = "32"
        $env:LLAMA_MOE_LOOKAHEAD_PREFETCH = if ($pf) { "1" } else { "0" }
        $env:LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH = "16"
        $log = "$out\${name}_pf${pf}.log"
        $sw = [Diagnostics.Stopwatch]::StartNew()
        "/exit" | & $cli -m $les -p "The sky is" -c 1024 --temp 0 --seed 42 `
            --no-warmup --no-jinja --chat-template chatml -t 6 -b 512 -n 24 --ignore-eos --no-repack `
            --moe-slot-bank (32 + $pf) *> $log
        $sw.Stop()
        $txt = Get-Content $log -Raw
        $gen = [regex]::Match($txt, "Generation:\s*([0-9.]+) t/s").Groups[1].Value
        $io = [regex]::Matches($txt, "realio=([0-9.]+)MiB/s")
        $ioAvg = 0; foreach ($m in $io) { $ioAvg += [double]$m.Groups[1].Value }
        if ($io.Count -gt 0) { $ioAvg = $ioAvg / $io.Count }
        "{0,-8} pf{1,-3} wall={2,5:N1}s  gen={3,-5}  avg_realio={4,6:N0} MiB/s" -f $name, $pf, $sw.Elapsed.TotalSeconds, $gen, $ioAvg
    }

    if ($job) { Stop-Job $job -ErrorAction SilentlyContinue; Remove-Job $job -Force -ErrorAction SilentlyContinue }
}
