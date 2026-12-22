$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

function Fail($m) { Write-Host "[FAIL] $m" -ForegroundColor Red; exit 1 }

# Python >= 3.11
$py = Get-Command python -ErrorAction SilentlyContinue
if (-not $py) { Fail "Python not found. Install Python 3.11+ from python.org." }
$ver = & python -c "import sys; print('%d.%d' % sys.version_info[:2])"
if ([version]$ver -lt [version]"3.11") { Fail "Python $ver found; 3.11+ required." }
Write-Host "[OK] Python $ver"

if (-not (Test-Path ".venv")) { python -m venv .venv }
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"
& $venvPy -m pip install --upgrade pip
& $venvPy -m pip install -r backend\requirements.txt
if ($LASTEXITCODE -ne 0) { Fail "Backend dependency install failed." }
& $venvPy -m pip check
& $venvPy -m pip freeze | Out-File -Encoding ascii backend\requirements.lock

# Node
$node = Get-Command node -ErrorAction SilentlyContinue
$npm = Get-Command npm -ErrorAction SilentlyContinue
if (-not $node -or -not $npm) { Fail "Node.js/npm not found. Install Node 20+ LTS." }
Write-Host "[OK] Node $(node --version), npm $(npm --version)"
Push-Location frontend
npm install
if ($LASTEXITCODE -ne 0) { Pop-Location; Fail "npm install failed." }
Pop-Location

foreach ($d in "data\database","data\firmware","data\reports","data\model_artifacts","data\backups","sample_data") {
  New-Item -ItemType Directory -Force -Path $d | Out-Null
}
if (-not (Test-Path ".env")) { Copy-Item ".env.example" ".env" }

# Migrations (initializes SQLite in WAL mode via the engine's connect hook)
Push-Location backend
& $venvPy -m alembic upgrade head
if ($LASTEXITCODE -ne 0) { Pop-Location; Fail "Alembic migration failed." }
Pop-Location

& $venvPy scripts\generate_sample_data.py
Write-Host "[DONE] Setup complete. Next: .\scripts\doctor.ps1 then .\scripts\run.ps1" -ForegroundColor Green
