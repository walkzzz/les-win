<#
Build the three targets this project actually uses.

Deliberately not a bare `ninja`: `tools/omni/perf/perf-duplex.cpp` uses POSIX `sigaction` and
breaks a full build on Windows for reasons unrelated to the streaming path.

The two `_WIN32_WINNT` defines are required on winlibs/MinGW (not on MinGW-Builds): without them
`vendor/cpp-httplib/httplib.h` hits `#error` on a too-low target version.

  powershell -File scripts\build.ps1 -Src D:\les\src\llama.cpp-omni -Build D:\les\build
  powershell -File scripts\build.ps1 -Src . -Build .\build -Jobs 12 -Mingw C:\mingw64\bin
#>
param(
  [Parameter(Mandatory = $true)][string]$Src,
  [Parameter(Mandatory = $true)][string]$Build,
  [int]$Jobs = 8,
  [string]$Mingw = "D:\les\toolchain\mingw64\bin"
)

$ErrorActionPreference = 'Stop'

if (Test-Path $Mingw) {
  $env:PATH = "$Mingw;" + $env:PATH
  Write-Host "toolchain: $Mingw"
} else {
  Write-Warning "toolchain path not found: $Mingw (falling back to PATH)"
}
foreach ($tool in 'cmake', 'ninja') {
  $c = Get-Command $tool -ErrorAction SilentlyContinue
  if (-not $c) { throw "$tool not on PATH" }
}

$Src = (Resolve-Path $Src).Path
Write-Host "configure -> $Build"
cmake -S $Src -B $Build -G Ninja -DCMAKE_BUILD_TYPE=Release `
  "-DCMAKE_C_FLAGS=-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00" `
  "-DCMAKE_CXX_FLAGS=-D_WIN32_WINNT=0x0A00 -DWINVER=0x0A00"
if ($LASTEXITCODE -ne 0) { throw "cmake configure failed ($LASTEXITCODE)" }

Write-Host "build 3 targets, -j $Jobs"
ninja -C $Build -j $Jobs bin\llama-cli.exe bin\llama-perplexity.exe bin\llama-gguf.exe
if ($LASTEXITCODE -ne 0) { throw "ninja failed ($LASTEXITCODE)" }

$bin = Join-Path $Build 'bin'
Get-ChildItem $bin -Filter 'llama-*.exe' | ForEach-Object {
  $h = (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower()
  "{0,-24} {1,10} bytes  sha256 {2}" -f $_.Name, $_.Length, $h
}
Write-Host "`n下一步: python scripts\gate_ts.py --selftest  然后 python scripts\gate_ts.py"
