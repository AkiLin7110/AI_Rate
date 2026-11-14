# Standalone Windows contract for the production lifecycle event wait.
# No Bloomberg SDK, network, compiler, database or child process is used.
param([string]$WorkerPath = "$PSScriptRoot\..\..\backend\market\bloomberg_worker.ps1")
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"
$worker = [IO.File]::ReadAllText((Resolve-Path $WorkerPath))
$tokens = $null
$errors = $null
$ast = [Management.Automation.Language.Parser]::ParseInput($worker, [ref]$tokens, [ref]$errors)
if ($errors.Count) { throw 'The production worker has PowerShell syntax errors' }
$definition = $ast.Find({param($node) $node -is [Management.Automation.Language.FunctionDefinitionAst] -and $node.Name -eq 'Wait-BbgReady'}, $true)
if (!$definition) { throw 'Production lifecycle wait function is missing' }
. ([ScriptBlock]::Create($definition.Extent.Text))
$cases = @(
    @{name='success';target='SessionStarted';events=@('SessionConnectionUp','SessionStarted');error=''}
    @{name='service-success';target='ServiceOpened';events=@('ServiceOpened');error=''}
    @{name='start-failure';target='SessionStarted';events=@('SessionStartupFailure');error='SessionStartupFailure'}
    @{name='service-failure';target='ServiceOpened';events=@('ServiceOpenFailure');error='ServiceOpenFailure'}
    @{name='disconnect';target='SessionStarted';events=@('SessionConnectionDown');error='SessionConnectionDown'}
    @{name='start-timeout';target='SessionStarted';events=@('SessionConnectionUp');error='SessionStarted'}
    @{name='service-timeout';target='ServiceOpened';events=@();error='ServiceOpened'}
)
foreach ($case in $cases) {
    $queue = [Collections.Generic.Queue[string]]::new()
    foreach ($event in $case.events) { $queue.Enqueue($event) }
    $session = [pscustomobject]@{Events=$queue}
    $session | Add-Member ScriptMethod NextEvent {
        param($milliseconds)
        if (!$this.Events.Count) { [Threading.Thread]::Sleep([Math]::Min($milliseconds,100)); return ,@() }
        $message = [pscustomobject]@{MessageType=$this.Events.Dequeue()}
        $message | Add-Member ScriptMethod ToString { return $this.MessageType } -Force
        return ,@($message)
    }
    $failure = ''
    $elapsed = [Diagnostics.Stopwatch]::StartNew()
    try { Wait-BbgReady $case.target 'contract' 1 } catch { $failure = $_.Exception.Message }
    $elapsed.Stop()
    if ($case.error) {
        if (!$failure.Contains($case.error)) { throw "Expected lifecycle failure: $($case.name); actual: $failure" }
    } elseif ($failure) { throw "Unexpected lifecycle failure: $($case.name); actual: $failure" }
    if ($elapsed.Elapsed.TotalSeconds -gt 3) { throw "Lifecycle deadline exceeded: $($case.name)" }
    [Console]::WriteLine("PASS $($case.name)")
}
