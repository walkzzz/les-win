# PPL robustness probes: (A) does thread count move the score? (B) does cache state move it?
# Both matter for R3: theta_ppl is only meaningful at a pinned configuration.
$ErrorActionPreference = 'Continue'
$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH

$EXE = 'D:\les\build\bin\llama-perplexity.exe'
$RES = 'D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M.gguf'
$LES = 'D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf'
$TXT = 'D:\les\runs\acceptance\ppl_text.txt'
$OUT = 'D:\les\runs\ppl_probe'
New-Item -ItemType Directory -Force -Path $OUT | Out-Null
$csv = Join-Path $OUT 'ppl_probe.csv'
'phase,tag,threads,cold,ppl,wall_s,stamp' | Set-Content $csv -Encoding utf8

function Flush([int]$gib) {
    $f = 'D:\les\runs\_flush.tmp'
    $chunk = New-Object byte[] (16MB)
    $fs = [IO.File]::Open($f, 'Create', 'Write', 'None')
    for ($i = 0; $i -lt ($gib * 64); $i++) { $fs.Write($chunk, 0, $chunk.Length) }
    $fs.Flush($true); $fs.Close(); Remove-Item $f -Force
}

function RunPpl([string]$model, [string[]]$extra, [string]$tag, [string]$phase, [int]$threads, [int]$cold) {
    $log = Join-Path $OUT ("{0}.log" -f $tag)
    $sw = [Diagnostics.Stopwatch]::StartNew()
    & $EXE -m $model -f $TXT -c 512 -b 32 --chunks 1 -t $threads --no-repack @extra 2>&1 |
        Out-File -LiteralPath $log -Encoding utf8
    $sw.Stop()
    $txt = Get-Content -LiteralPath $log -Raw
    $m = [regex]::Match($txt, 'Final estimate: PPL = ([0-9.]+)')
    $val = if ($m.Success) { $m.Groups[1].Value } else { 'NA' }
    $ub = [regex]::Match($txt, 'n_ubatch (\d+) -> (\d+)').Groups[2].Value
    "{0},{1},{2},{3},{4},{5},{6}" -f $phase, $tag, $threads, $cold, $val,
        [math]::Round($sw.Elapsed.TotalSeconds, 1), (Get-Date -Format 'HHmmss') | Add-Content $csv -Encoding utf8
    "phase=$phase tag=$tag t=$threads cold=$cold ppl=$val ubatch=$ub wall=$([math]::Round($sw.Elapsed.TotalSeconds,1))s"
}

$lesArgs = @('--moe-slot-bank', '48')
$env:LLAMA_MOE_DECODE_WINDOW = '48'
$env:LLAMA_MOE_LOOKAHEAD_PREFETCH = '0'

# A. thread sweep, warm cache, resident path
foreach ($t in 6, 3, 1) { RunPpl $RES @() ("A_res_t$t") 'threads' $t 0 }

# B. cache-state sweep on the streamed path, threads pinned at 6
Flush 20
RunPpl $LES $lesArgs 'B_les_cold' 'cache' 6 1
Flush 20
RunPpl $RES @() 'B_res_cold' 'cache' 6 1
RunPpl $LES $lesArgs 'B_les_warm_again' 'cache' 6 0

'done'
