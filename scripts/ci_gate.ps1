# One entry point for CI. Exit codes:
#   0 PASS      2 FAIL      3 UNCERTAIN      4 PARTIAL      5 instrument not ready
#  10 the gate's own logic regressed (selftest)  11 python missing
param(
    [switch]$SkipPpl,        # generation leg only -> verdict becomes PARTIAL (4)
    [switch]$SelftestOnly,   # logic regression only, no model needed (runs in seconds)
    [int]$Reps = 2,
    [int]$Warmup = 1,
    [string]$PplCells = ""
)

$ErrorActionPreference = 'Stop'
$here = Split-Path -Parent $MyInvocation.MyCommand.Path
Push-Location $here
try {
    if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
        Write-Host 'ci: python not found on PATH'
        exit 11
    }

    # 1) The gate must still judge correctly before it is trusted with a measurement.
    python gate_ts.py --selftest
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'ci: selftest failed -> the verdict logic itself regressed, not the model'
        exit 10
    }
    if ($SelftestOnly) {
        Write-Host 'ci: selftest only, done'
        exit 0
    }

    # 2) The measurement. Fail/Uncertain/Partial all propagate as-is.
    $gateArgs = @('--reps', $Reps, '--warmup', $Warmup)
    if ($SkipPpl) { $gateArgs += '--no-ppl' }
    if ($PplCells) { $gateArgs += @('--ppl-cells', $PplCells) }

    python gate_ts.py @gateArgs
    $code = $LASTEXITCODE
    Write-Host ("ci: gate exit {0}" -f $code)
    exit $code
}
finally {
    Pop-Location
}
