$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root
$venvPy = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path $venvPy)) { Write-Host "Run setup.ps1 first." -ForegroundColor Red; exit 1 }
New-Item -ItemType Directory -Force -Path .pids | Out-Null
$be = Start-Process -PassThru -WindowStyle Minimized -WorkingDirectory "$Root\backend" -FilePath $venvPy `
  -ArgumentList "-m","uvicorn","app.main:app","--host","127.0.0.1","--port","8000"
$fe = Start-Process -PassThru -WindowStyle Minimized -WorkingDirectory "$Root\frontend" -FilePath "cmd.exe" `
  -ArgumentList "/c","npm run dev -- --host 127.0.0.1 --port 5173"
@{ backend = $be.Id; frontend = $fe.Id } | ConvertTo-Json | Set-Content .pids\pids.json
$ok = $false
foreach ($i in 1..30) {
  Start-Sleep -Seconds 1
  try { $r = Invoke-RestMethod http://127.0.0.1:8000/api/v1/health -TimeoutSec 2; if ($r.status -eq "ok") { $ok = $true; break } } catch {}
}
if ($ok) { Write-Host "[OK] Backend  http://127.0.0.1:8000/docs" -ForegroundColor Green }
else { Write-Host "[FAIL] Backend did not become healthy in 30s." -ForegroundColor Red }
try { Invoke-WebRequest http://127.0.0.1:5173 -UseBasicParsing -TimeoutSec 5 | Out-Null; Write-Host "[OK] Frontend http://127.0.0.1:5173" -ForegroundColor Green }
catch { Write-Host "[WARN] Frontend not responding yet (Vite may still be starting)." -ForegroundColor Yellow }
