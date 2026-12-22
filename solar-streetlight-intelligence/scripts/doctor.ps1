$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$script:bad = 0
function Check($name, $ok, $detail = "", $optional = $false) {
  if ($ok) { Write-Host "[OK]   $name $detail" -ForegroundColor Green }
  elseif ($optional) { Write-Host "[WARN] $name (optional) $detail" -ForegroundColor Yellow }
  else { Write-Host "[FAIL] $name $detail" -ForegroundColor Red; $script:bad++ }
}
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"
Check "Virtual environment" (Test-Path $venvPy)
if (Test-Path $venvPy) {
  $v = & $venvPy -c "import sys; print('%d.%d' % sys.version_info[:2])"
  Check "Python >= 3.11" ([version]$v -ge [version]"3.11") $v
  foreach ($m in "fastapi","sqlalchemy","alembic","pydantic","uvicorn") {
    & $venvPy -c "import $m" 2>$null
    Check "Package $m" ($LASTEXITCODE -eq 0)
  }
  foreach ($m in "sklearn","reportlab","serial","elftools","intelhex","esptool") {
    & $venvPy -c "import $m" 2>$null
    Check "Package $m" ($LASTEXITCODE -eq 0) "" $true
  }
  $out = & $venvPy scripts\db_check.py 2>$null
  Check "SQLite WAL / integrity / tables" ($out -match "^wal ok 16") $out
}
Check "Node" ($null -ne (Get-Command node -ErrorAction SilentlyContinue))
Check "npm" ($null -ne (Get-Command npm -ErrorAction SilentlyContinue))
Check "Frontend packages" (Test-Path "frontend\node_modules")
foreach ($p in 8000,5173) {
  $inUse = Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue
  Check "Port $p free" ($null -eq $inUse) "" $true
}
Check "PlatformIO" ($null -ne (Get-Command pio -ErrorAction SilentlyContinue)) "" $true
$ports = Get-CimInstance Win32_SerialPort -ErrorAction SilentlyContinue
Check "COM ports" ($null -ne $ports) "" $true
if ($script:bad -gt 0) { Write-Host "$script:bad required check(s) failed." -ForegroundColor Red; exit 1 }
Write-Host "All required checks passed." -ForegroundColor Green
