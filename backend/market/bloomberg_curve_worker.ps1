# Read-only dated SGD SORA analytics. One session amortizes VM/API startup.
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$session = $null
function Wait-Ready([string]$kind) {
    $until = [DateTime]::UtcNow.AddSeconds(20)
    while ([DateTime]::UtcNow -lt $until) {
        foreach ($m in $session.NextEvent(500)) {
            $t = $m.MessageType.ToString()
            if ($t -eq $kind) { return }
            if ($t -in @('SessionStartupFailure','SessionTerminated','ServiceOpenFailure')) { throw $m.ToString() }
        }
    }
    throw "Bloomberg $kind timed out"
}
try {
    $p = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payloadBase64)) | ConvertFrom-Json
    if ($p.operation -ne 'curve_history' -or $p.security -ne 'YCSW0527 Index') { throw 'Unsupported curve request' }
    if (@($p.days).Count -lt 1 -or @($p.days).Count -gt 60) { throw 'Invalid date batch size' }
    foreach ($day in $p.days) { [void][DateTime]::ParseExact([string]$day, 'yyyy-MM-dd', [Globalization.CultureInfo]::InvariantCulture) }
    [void][Reflection.Assembly]::LoadFrom($p.dll_path)
    $o = New-Object Bloomberglp.Blpapi.SessionOptions
    $o.ServerHost = '127.0.0.1'; $o.ServerPort = 8194; $o.NumStartAttempts = 1
    $session = New-Object Bloomberglp.Blpapi.Session -ArgumentList $o
    $session.StartAsync(); Wait-Ready 'SessionStarted'
    [void]$session.OpenServiceAsync('//blp/refdata'); Wait-Ready 'ServiceOpened'
    $pending = @{}; $completed = @{}; $index = 0
    foreach ($day in $p.days) {
        $index++; $key = [long]$index
        $pending[$key] = @{day=[string]$day; messages=(New-Object System.Collections.ArrayList)}
        $r = $session.GetService('//blp/refdata').CreateRequest('ReferenceDataRequest')
        $r.GetElement('securities').AppendValue([string]$p.security)
        $r.GetElement('fields').AppendValue('INTEREST_RATE_CURVE_ANALYTICS')
        $ov = $r.GetElement('overrides').AppendElement()
        $ov.SetElement('fieldId','REFERENCE_DATE'); $ov.SetElement('value',([string]$day).Replace('-',''))
        [void]$session.SendRequest($r,[Bloomberglp.Blpapi.CorrelationID]::new($key))
    }
    $until = [DateTime]::UtcNow.AddSeconds(60)
    while ($completed.Count -lt $pending.Count -and [DateTime]::UtcNow -lt $until) {
        $ev = $session.NextEvent(500); $et = $ev.Type.ToString()
        foreach ($m in $ev) {
            if ($et -eq 'REQUEST_STATUS') { throw $m.ToString() }
            if ($m.MessageType.ToString() -in @('SessionStartupFailure','SessionTerminated')) { throw $m.ToString() }
            if ($et -notin @('RESPONSE','PARTIAL_RESPONSE')) { continue }
            if (!$m.CorrelationID) { throw 'Missing curve response correlation' }
            $key = [long]$m.CorrelationID.Value
            if (!$pending.ContainsKey($key) -or $completed.ContainsKey($key)) { throw 'Unexpected curve response correlation' }
            [void]$pending[$key].messages.Add($m.ToString())
            if ($et -eq 'RESPONSE') { $completed[$key] = $true }
        }
    }
    if ($completed.Count -ne $pending.Count) { throw 'Curve batch timed out' }
    $records = New-Object System.Collections.ArrayList
    for ($index = 1; $index -le $pending.Count; $index++) {
        $row = $pending[[long]$index]
        [void]$records.Add(@{day=$row.day; messages=@($row.messages.ToArray())})
    }
    $body = ConvertTo-Json -InputObject @($records.ToArray()) -Depth 5 -Compress
    $memory = [IO.MemoryStream]::new()
    $gzip = [IO.Compression.GZipStream]::new($memory,[IO.Compression.CompressionMode]::Compress,$true)
    $bytes = [Text.Encoding]::UTF8.GetBytes($body)
    $gzip.Write($bytes,0,$bytes.Length); $gzip.Dispose()
    $result = @{version=1; ok=$true; body_gzip_base64=[Convert]::ToBase64String($memory.ToArray())}
    $memory.Dispose()
} catch { $result = @{version=1; ok=$false; error=$_.Exception.Message} }
finally { if ($session) { try { $session.StopAsync() } catch {} } }
[Console]::WriteLine('RATES_BBG_JSON:' + ($result | ConvertTo-Json -Depth 4 -Compress))
[Console]::Out.Flush()
[Environment]::Exit($(if ($result.ok) {0} else {1}))
