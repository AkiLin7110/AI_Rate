$ErrorActionPreference = 'Stop'
$command = 'dev'
$commandArgs = @()
if ($args.Count -gt 0) {
    $command = $args[0]
    if ($args.Count -gt 1) { $commandArgs = $args[1..($args.Count - 1)] }
}
$python = Join-Path $PSScriptRoot '.runtime\python\python.exe'
if (-not (Test-Path $python)) { throw '請先依 docs/environment/local-environment.md 準備核准的 Windows 離線執行環境。' }
& $python -B -X utf8 (Join-Path $PSScriptRoot 'manage.py') $command @commandArgs
exit $LASTEXITCODE
