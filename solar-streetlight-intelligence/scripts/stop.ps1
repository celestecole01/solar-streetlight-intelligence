$Root = Split-Path -Parent $PSScriptRoot
$f = Join-Path $Root ".pids\pids.json"
if (-not (Test-Path $f)) { Write-Host "No project processes recorded."; exit 0 }
$pids = Get-Content $f | ConvertFrom-Json
foreach ($name in "backend","frontend") {
  $id = $pids.$name
  if ($id -and (Get-Process -Id $id -ErrorAction SilentlyContinue)) {
    # taskkill /T stops only this process tree (e.g. cmd -> node), not unrelated Python/Node
    taskkill /PID $id /T 2>$null | Out-Null
    Start-Sleep -Seconds 2
    if (Get-Process -Id $id -ErrorAction SilentlyContinue) { taskkill /PID $id /T /F | Out-Null }
    Write-Host "Stopped $name (PID $id)"
  }
}
Remove-Item $f -Force
