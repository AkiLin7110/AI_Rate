# Read-only verification requests; retain native errors and documentation.
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$session = $null
function Wait-Ready([string]$type) {
    $until = [DateTime]::UtcNow.AddSeconds(20)
    while ([DateTime]::UtcNow -lt $until) {
        foreach ($m in $session.NextEvent(500)) {
            $t = $m.MessageType.ToString()
            if ($t -eq $type) { return }
            if ($t -in @('SessionStartupFailure','SessionTerminated','ServiceOpenFailure')) { throw $m.ToString() }
        }
    }
    throw "Bloomberg $type timed out"
}
try {
    $p = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payloadBase64)) | ConvertFrom-Json
    if ($p.operation -notin @('field_info','field_search','reference_override','date_history')) { throw 'Unsupported verification request' }
    [void][Reflection.Assembly]::LoadFrom($p.dll_path)
    $o = New-Object Bloomberglp.Blpapi.SessionOptions
    $o.ServerHost = '127.0.0.1'; $o.ServerPort = 8194; $o.NumStartAttempts = 1
    $session = New-Object Bloomberglp.Blpapi.Session -ArgumentList $o
    $session.StartAsync(); Wait-Ready 'SessionStarted'
    $service = if ($p.operation -in @('field_info','field_search')) { '//blp/apiflds' } else { '//blp/refdata' }
    [void]$session.OpenServiceAsync($service); Wait-Ready 'ServiceOpened'
    $kind = switch ($p.operation) {
        'field_info' { 'FieldInfoRequest' }
        'field_search' { 'FieldSearchRequest' }
        'date_history' { 'HistoricalDataRequest' }
        default { 'ReferenceDataRequest' }
    }
    $r = $session.GetService($service).CreateRequest($kind)
    if ($p.operation -in @('field_info','field_search')) {
        if ($p.operation -eq 'field_info') {
            foreach ($f in $p.fields) { $r.GetElement('id').AppendValue([string]$f) }
        } else { $r.Set('searchSpec',[string]$p.search) }
        $r.Set('returnFieldDocumentation', $true)
    } else {
        foreach ($s in $p.securities) { $r.GetElement('securities').AppendValue([string]$s) }
        foreach ($f in $p.fields) { $r.GetElement('fields').AppendValue([string]$f) }
        if ($p.operation -eq 'date_history') {
            $r.Set('startDate', ([string]$p.start).Replace('-',''))
            $r.Set('endDate', ([string]$p.end).Replace('-',''))
            $r.Set('periodicitySelection','DAILY')
        }
        foreach ($v in $p.overrides) {
            $e = $r.GetElement('overrides').AppendElement()
            $e.SetElement('fieldId',[string]$v.fieldId)
            $e.SetElement('value',[string]$v.value)
        }
    }
    [void]$session.SendRequest($r,$null)
    $messages = New-Object System.Collections.ArrayList
    $rows = New-Object System.Collections.ArrayList
    $done = $false; $until = [DateTime]::UtcNow.AddSeconds(60)
    while (!$done -and [DateTime]::UtcNow -lt $until) {
        $ev = $session.NextEvent(1000); $et = $ev.Type.ToString()
        foreach ($m in $ev) {
            if ($et -eq 'REQUEST_STATUS') { throw $m.ToString() }
            if ($et -notin @('RESPONSE','PARTIAL_RESPONSE')) { continue }
            [void]$messages.Add($m.ToString())
            if ($p.operation -eq 'reference_override' -and $m.HasElement('securityData')) {
                $a = $m.GetElement('securityData')
                for ($i=0; $i -lt $a.NumValues; $i++) {
                    $s = $a.GetValueAsElement($i)
                    $row = @{ security=$s.GetElementAsString('security'); fields=@{}; errors=@() }
                    if ($s.HasElement('securityError')) { $row.errors += $s.GetElement('securityError').ToString() }
                    $e = $s.GetElement('fieldExceptions')
                    for ($j=0; $j -lt $e.NumValues; $j++) { $row.errors += $e.GetValueAsElement($j).ToString() }
                    $d = $s.GetElement('fieldData')
                    for ($j=0; $j -lt $d.NumElements; $j++) {
                        $f = $d.GetElement($j)
                        if (!$f.IsArray) { $row.fields[$f.Name.ToString()] = $f.GetValueAsString() }
                    }
                    [void]$rows.Add($row)
                }
            }
        }
        if ($et -eq 'RESPONSE') { $done = $true }
    }
    if (!$done) { throw 'Bloomberg verification request timed out' }
    $result = @{ version=1; ok=$true; messages=@($messages.ToArray()); rows=@($rows.ToArray()); request_type=$kind }
} catch { $result = @{ version=1; ok=$false; error=$_.Exception.Message } }
finally { if ($session) { try { $session.StopAsync() } catch {} } }
[Console]::WriteLine('RATES_BBG_JSON:' + ($result | ConvertTo-Json -Depth 8 -Compress))
[Console]::Out.Flush()
[Environment]::Exit($(if ($result.ok) { 0 } else { 1 }))
