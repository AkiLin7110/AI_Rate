$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$root = $PSScriptRoot
$logs = Join-Path $root '.runtime\logs'
$python = Join-Path $root '.runtime\python\python.exe'
if (-not (Test-Path $python) -or -not (Test-Path (Join-Path $root '.runtime\node\node.exe'))) {
    throw '缺少專案內的 Windows 執行環境，請先依 docs/environment/local-environment.md 準備 .runtime。'
}
New-Item -ItemType Directory -Force $logs | Out-Null
if (-not (Get-NetTCPConnection -LocalPort 8765 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $python -ArgumentList '-B', '-X', 'utf8', "`"$(Join-Path $root 'manage.py')`"", 'api' -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'api.log') -RedirectStandardError (Join-Path $logs 'api-error.log')
}
if (-not (Get-NetTCPConnection -LocalPort 7110 -State Listen -ErrorAction SilentlyContinue)) {
    Start-Process -FilePath $python -ArgumentList '-B', '-X', 'utf8', "`"$(Join-Path $root 'manage.py')`"", 'dev' -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $logs 'frontend.log') -RedirectStandardError (Join-Path $logs 'frontend-error.log')
}
Write-Host 'Dashboard: http://localhost:7110/'
Write-Host 'API: http://127.0.0.1:8765/api/health'
Write-Host '啟動紀錄：.runtime\logs\'
Write-Host '關閉工作台：.\stop_dashboard.ps1'
Start-Process 'http://localhost:7110/'
