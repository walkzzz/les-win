$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH
$cli = "D:\les\build\bin\llama-cli.exe"
$les = "D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
$dummy = "D:\les\runs\_dummy24g.bin"
$out = "D:\les\runs\contend"

foreach ($level in @(@(1.0, 'max'), @(0.0, 'none'))) {
    $duty = $level[0]; $name = $level[1]
    $job = $null
    if ($duty -gt 0) {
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
        } -ArgumentList $dummy, $duty
        Start-Sleep 8
    }
    foreach ($pf in @(16, 0, 16, 0)) {
        $env:LLAMA_MOE_LOG_EVERY_STEP = "1"
        $env:LLAMA_MOE_DECODE_WINDOW = "32"
        $env:LLAMA_MOE_LOOKAHEAD_PREFETCH = if ($pf) { "1" } else { "0" }
        $env:LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH = "16"
        $log = "$out\rev_${name}_pf${pf}_$([guid]::NewGuid().ToString('N').Substring(0,4)).log"
        "/exit" | & $cli -m $les -p "The sky is" -c 1024 --temp 0 --seed 42 `
            --no-warmup --no-jinja --chat-template chatml -t 6 -b 512 -n 24 --ignore-eos --no-repack `
            --moe-slot-bank (32 + $pf) *> $log
        $txt = Get-Content $log -Raw
        $gen = [regex]::Match($txt, "Generation:\s*([0-9.]+) t/s").Groups[1].Value
        "{0,-6} pf{1,-3} gen={2,5} t/s" -f $name, $pf, $gen
    }
    if ($job) { Stop-Job $job -ErrorAction SilentlyContinue; Remove-Job $job -Force -ErrorAction SilentlyContinue }
    Start-Sleep 10
}
