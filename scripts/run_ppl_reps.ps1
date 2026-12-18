# R3 repeatability probe: run the resident and streamed PPL legs several times each
# in ABBA order, so we can measure the PPL leg's own spread before trusting a single gap.
$ErrorActionPreference = 'Stop'
$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH

$PPL = "D:\les\build\bin\llama-perplexity.exe"
$RES = "D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf"
$LES = "D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
$TXT = "D:\les\runs\acceptance\ppl_text.txt"
$OUT = "D:\les\runs\ppl_reps"
New-Item -ItemType Directory -Force -Path $OUT | Out-Null

$common = @('-f', $TXT, '-c', '512', '-b', '32', '--chunks', '1', '-t', '6', '--no-repack')
$order  = @('res','les','les','res','res','les','les','res')
$csv    = Join-Path $OUT 'ppl_reps.csv'
if (Test-Path $csv) { Remove-Item $csv -Force }
'seq,leg,ppl,wall_s,host_load_pct,stamp' | Set-Content $csv -Encoding utf8

$seq = 0
foreach ($leg in $order) {
    $seq++
    $stamp = Get-Date -Format 'HHmmss'
    $log = Join-Path $OUT ("{0}_{1}_{2}.log" -f $seq, $leg, $stamp)
    $sw = [Diagnostics.Stopwatch]::StartNew()
    if ($leg -eq 'res') {
        $args = @('-m', $RES) + $common
        & $PPL @args *> $log
    } else {
        $env:LLAMA_MOE_DECODE_WINDOW = '48'
        $env:LLAMA_MOE_LOOKAHEAD_PREFETCH = '0'
        $args = @('-m', $LES) + $common + @('--moe-slot-bank', '48')
        & $PPL @args *> $log
        Remove-Item Env:\LLAMA_MOE_DECODE_WINDOW -ErrorAction SilentlyContinue
        Remove-Item Env:\LLAMA_MOE_LOOKAHEAD_PREFETCH -ErrorAction SilentlyContinue
    }
    $sw.Stop()
    $load = [math]::Round((Get-Counter '\Processor(_Total)\% Processor Time' -SampleInterval 1 -MaxSamples 1).CounterSamples[0].CookedValue, 1)
    $txt = Get-Content -LiteralPath $log -Raw
    $m = [regex]::Match($txt, 'Final estimate: PPL = ([0-9.]+)')
    $pplVal = if ($m.Success) { $m.Groups[1].Value } else { 'NA' }
    "{0},{1},{2},{3},{4},{5}" -f $seq, $leg, $pplVal, [math]::Round($sw.Elapsed.TotalSeconds,1), $load, $stamp | Add-Content $csv -Encoding utf8
    "seq=$seq leg=$leg ppl=$pplVal wall=$([math]::Round($sw.Elapsed.TotalSeconds,1))s load=$load%" | Write-Host
}
"done -> $csv"
