$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$python = Join-Path $PSScriptRoot '.runtime\python\python.exe'
if (-not (Test-Path $python)) {
    throw '缺少專案內的 Windows 執行環境，請先依 docs/environment/local-environment.md 準備 .runtime。'
}
& $python -B -X utf8 (Join-Path $PSScriptRoot 'scripts\development\launch_dashboard.py')
exit $LASTEXITCODE
