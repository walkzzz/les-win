$ErrorActionPreference = 'Continue'
$repo = 'D:\forLean\les-win'
$out  = Join-Path $repo 'evidence\recheck-20261226'
New-Item -ItemType Directory -Force -Path $out | Out-Null
$env:PATH = 'D:\les\toolchain\mingw64\bin;' + $env:PATH
Set-Location $repo

$jobs = @(
  @{ name = '1-gate';          cmd = 'python scripts\gate.py' },
  @{ name = '2-gate-multi';    cmd = 'python scripts\gate_multi.py' },
  @{ name = '3-acceptance';    cmd = 'python scripts\acceptance.py' },
  @{ name = '4-scan-prefetch'; cmd = 'python scripts\scan_prefetch_consistency.py' },
  @{ name = '5-ppl-cap';       cmd = 'python scripts\run_ppl_cap.py' }
)

$summary = @()
foreach ($j in $jobs) {
  $log = Join-Path $out ($j.name + '.log')
  $t0 = Get-Date
  Write-Output ("START {0} {1}" -f $j.name, $t0.ToString('HH:mm:ss'))
  $env:PYTHONIOENCODING = 'utf-8'
  cmd /c "$($j.cmd) 1> `"$log`" 2>&1"
  $rc = $LASTEXITCODE
  $dt = [int]((Get-Date) - $t0).TotalSeconds
  Write-Output ("END   {0} rc={1} {2}s" -f $j.name, $rc, $dt)
  $summary += ("{0}`trc={1}`t{2}s" -f $j.name, $rc, $dt)
}
$summary | Set-Content -Path (Join-Path $out 'rc.txt') -Encoding utf8
# 收尾把脚本自己产出的报告也归到这里
Get-ChildItem $repo -Filter '*gate*report*.json' -Recurse -ErrorAction SilentlyContinue |
  Where-Object { $_.FullName -notlike '*recheck*' } |
  ForEach-Object { Copy-Item $_.FullName (Join-Path $out $_.Name) -Force }
Write-Output 'ALL DONE'
