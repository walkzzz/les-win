$env:PATH = "D:\les\toolchain\mingw64\bin;" + $env:PATH
$cli = "D:\les\build\bin\llama-cli.exe"
$les = "D:\les\models\MiniCPM5-15B-A2.5B-Q4_K_M-les.gguf"
$out = "D:\les\runs\coldhot_latin"
$flushFile = "D:\les\runs\_flush_latin.tmp"
New-Item -ItemType Directory -Force $out | Out-Null

function Flush-Cache([int]$gib) {
    if (Test-Path -LiteralPath $flushFile) { Remove-Item -LiteralPath $flushFile -Force }
    $chunk = New-Object byte[] (16MB)
    $fs = [IO.File]::Open($flushFile, 'Create', 'Write', 'None')
    for ($i = 0; $i -lt ($gib * 64); $i++) { $fs.Write($chunk, 0, $chunk.Length) }
    $fs.Flush($true); $fs.Close()
    Remove-Item -LiteralPath $flushFile -Force
}

function Run-One([int]$cap, [int]$pf, [string]$tag) {
    $env:LLAMA_MOE_LOG_EVERY_STEP = "1"
    $env:LLAMA_MOE_DECODE_WINDOW = "$cap"
    $env:LLAMA_MOE_LOOKAHEAD_PREFETCH = if ($pf) { "1" } else { "0" }
    $env:LLAMA_MOE_LOOKAHEAD_PREFETCH_DEPTH = "16"
    $log = Join-Path $out "$tag.log"
    "/exit" | & $cli -m $les -p "The sky is" -c 1024 --temp 0 --seed 42 `
        --no-warmup --no-jinja --chat-template chatml -t 6 -b 512 -n 24 --ignore-eos --no-repack `
        --moe-slot-bank ($cap + $pf) *> $log
    $txt = Get-Content $log -Raw
    $gen = [regex]::Match($txt, "Generation:\s*([0-9.]+) t/s").Groups[1].Value
    $load = (Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average
    "$tag  gen=$gen  host_cpu=$load%"
}

# Latin square: two passes, second pass reverses the cell order so every cell sits once in each half.
$pass1 = @(@(32,0), @(48,0), @(48,16), @(32,16))
$pass2 = @(@(32,16), @(48,16), @(48,0), @(32,0))
$n = 0
foreach ($pass in @($pass1, $pass2)) {
    $n++
    foreach ($cell in $pass) {
        Flush-Cache 20
        Run-One $cell[0] $cell[1] ("cold_c{0}_pf{1}_p{2}" -f $cell[0], $cell[1], $n)
    }
}
