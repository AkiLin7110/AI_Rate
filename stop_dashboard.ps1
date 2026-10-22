$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$runtime = Join-Path $PSScriptRoot '.runtime'
$status = 0
foreach ($service in @(@{ Label = '前端'; Port = 7110 }, @{ Label = 'API'; Port = 8765 })) {
    $listeners = Get-NetTCPConnection -LocalPort $service.Port -State Listen -ErrorAction SilentlyContinue
    if (-not $listeners) {
        Write-Host "$($service.Label)（$($service.Port)）未執行。"
        continue
    }
    foreach ($processId in ($listeners.OwningProcess | Sort-Object -Unique)) {
        $process = Get-Process -Id $processId -ErrorAction SilentlyContinue
        # Only stop the project's own Python/Node executables.
        if ($process -and $process.Path -and $process.Path.StartsWith($runtime, [System.StringComparison]::OrdinalIgnoreCase)) {
            Stop-Process -Id $processId
            Write-Host "$($service.Label)（$($service.Port)，PID $processId）已停止。"
        } elseif ($process) {
            Write-Warning "$($service.Label)（$($service.Port)）：PID $processId 不屬於本專案，未停止。"
            $status = 1
        }
    }
}
exit $status
