# payloadBase64 is set by the host. No request text is evaluated as code.
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
# Shared Windows profiles can put an unavailable Mac UNC folder first. Load
# only Windows' own modules so JSON conversion never waits on that share.
$env:PSModulePath = "$PSHOME\Modules"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$session = $null
$result = $null
try {
    $inputData = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payloadBase64)) | ConvertFrom-Json
    if ($inputData.operation -notin @('status', 'history')) { throw 'Unknown Bloomberg operation' }
    if (!(Test-Path -LiteralPath $inputData.dll_path -PathType Leaf)) {
        throw 'Bloomberg .NET API is missing. Install Bloomberg Office Tools or configure dll_path.'
    }
    [void][Reflection.Assembly]::LoadFrom($inputData.dll_path)
    $options = New-Object Bloomberglp.Blpapi.SessionOptions
    $options.ServerHost = '127.0.0.1'
    $options.ServerPort = 8194
    $session = New-Object Bloomberglp.Blpapi.Session -ArgumentList $options
    if (!$session.Start()) { throw 'Bloomberg session unavailable. Open and log in to Terminal.' }
    if (!$session.OpenService('//blp/refdata')) { throw 'Bloomberg reference-data service unavailable.' }
    $rows = New-Object System.Collections.ArrayList
    if ($inputData.operation -eq 'history') {
        $request = $session.GetService('//blp/refdata').CreateRequest('HistoricalDataRequest')
        foreach ($ticker in $inputData.tickers) { $request.GetElement('securities').AppendValue([string]$ticker) }
        $request.GetElement('fields').AppendValue([string]$inputData.field)
        $request.Set('startDate', ([string]$inputData.start).Replace('-', ''))
        $request.Set('endDate', ([string]$inputData.end).Replace('-', ''))
        $request.Set('periodicitySelection', 'DAILY')
        if (!$inputData.trading_days_only) {
            $request.Set('nonTradingDayFillOption', 'NON_TRADING_WEEKDAYS')
            $request.Set('nonTradingDayFillMethod', 'PREVIOUS_VALUE')
        }
        [void]$session.SendRequest($request, $null)
        $complete = $false
        $deadline = [DateTime]::UtcNow.AddSeconds(60)
        while ([DateTime]::UtcNow -lt $deadline) {
            $event = $session.NextEvent(1000)
            $eventType = $event.Type.ToString()
            foreach ($message in $event) {
                if ($eventType -eq 'REQUEST_STATUS' -or ($eventType -eq 'SESSION_STATUS' -and $message.MessageType.ToString() -in @('SessionTerminated', 'SessionConnectionDown'))) {
                    throw $message.ToString()
                }
                if ($eventType -notin @('RESPONSE', 'PARTIAL_RESPONSE')) { continue }
                if ($message.HasElement('responseError')) { throw $message.GetElement('responseError').ToString() }
                if (!$message.HasElement('securityData')) { throw 'Bloomberg response has no securityData' }
                $security = $message.GetElement('securityData')
                if ($security.HasElement('securityError')) { throw $security.GetElement('securityError').ToString() }
                if ($security.GetElement('fieldExceptions').NumValues -gt 0) { throw $security.GetElement('fieldExceptions').ToString() }
                # Keep the requested alias, as xbbg does on native Windows.
                $sequence = $security.GetElementAsInt32('sequenceNumber')
                $requested = @($inputData.tickers)
                if ($sequence -lt 0 -or $sequence -ge $requested.Count) { throw 'Unexpected Bloomberg security sequence' }
                $ticker = [string]($requested[$sequence])
                $data = $security.GetElement('fieldData')
                for ($i = 0; $i -lt $data.NumValues; $i++) {
                    $point = $data.GetValueAsElement($i)
                    if (!$point.HasElement([string]$inputData.field)) { continue }
                    $value = $point.GetElementAsFloat64([string]$inputData.field)
                    if ([Double]::IsNaN($value) -or [Double]::IsInfinity($value)) { throw 'Bloomberg returned a non-finite value' }
                    [void]$rows.Add(@{
                        ticker = $ticker
                        date = $point.GetElementAsString('date')
                        value = $value
                    })
                }
            }
            if ($eventType -eq 'RESPONSE') { $complete = $true; break }
        }
        if (!$complete) { throw 'Bloomberg historical request timed out' }
        if ($rows.Count -eq 0) { throw 'Bloomberg returned no observations' }
    }
    $result = @{ version = 1; ok = $true; rows = @($rows.ToArray()) }
} catch {
    $result = @{ version = 1; ok = $false; error = $_.Exception.Message }
} finally {
    if ($session) {
        try { $session.Stop(); $session.Dispose() } catch { }
    }
}
[Console]::WriteLine('RATES_BBG_JSON:' + ($result | ConvertTo-Json -Depth 8 -Compress))
if (!$result.ok) { exit 1 }
