$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Write-Host '正在重新啟動工作台…'
$LASTEXITCODE = 0
& (Join-Path $PSScriptRoot 'stop_dashboard.ps1')
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# Windows may return from Stop-Process before the listening sockets are released.
$deadline = [DateTime]::UtcNow.AddSeconds(10)
while (Get-NetTCPConnection -LocalPort 7110, 8765 -State Listen -ErrorAction SilentlyContinue) {
    if ([DateTime]::UtcNow -ge $deadline) {
        throw '等待 10 秒後服務仍未停止，已中止重啟。請查看 .runtime\logs\ 與程序狀態。'
    }
    Start-Sleep -Milliseconds 200
}

& (Join-Path $PSScriptRoot 'launch_dashboard.ps1')
exit $LASTEXITCODE
