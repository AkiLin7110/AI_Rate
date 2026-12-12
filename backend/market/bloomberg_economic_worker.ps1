# One Bloomberg session for all stages. Keep the statistical period as the BDH
# index. Combining observations with RELEASE_DATE_OVERRIDE can mix two dates.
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
    if ($p.operation -ne 'economic_history') { throw 'Unsupported operation' }
    [void][Reflection.Assembly]::LoadFrom($p.dll_path)
    $o = New-Object Bloomberglp.Blpapi.SessionOptions
    $o.ServerHost = '127.0.0.1'; $o.ServerPort = 8194; $o.NumStartAttempts = 1
    $session = New-Object Bloomberglp.Blpapi.Session -ArgumentList $o
    $session.StartAsync(); Wait-Ready 'SessionStarted'
    [void]$session.OpenServiceAsync('//blp/refdata'); Wait-Ready 'ServiceOpened'
    $rows = New-Object System.Collections.ArrayList
    foreach ($group in $p.groups) {
        $r = $session.GetService('//blp/refdata').CreateRequest('HistoricalDataRequest')
        foreach ($s in $group.securities) { $r.GetElement('securities').AppendValue([string]$s) }
        foreach ($f in $p.fields) { $r.GetElement('fields').AppendValue([string]$f) }
        $r.Set('startDate', [string]$p.start)
        $r.Set('endDate', [string]$p.end)
        $r.Set('periodicitySelection','DAILY')
        if ($group.stage) {
            $ov = $r.GetElement('overrides').AppendElement()
            $ov.SetElement('fieldId','RELEASE_STAGE_OVERRIDE')
            $ov.SetElement('value',[string]$group.stage)
        }
        [void]$session.SendRequest($r,$null)
        $done = $false; $until = [DateTime]::UtcNow.AddSeconds(50)
        while (!$done -and [DateTime]::UtcNow -lt $until) {
            $ev = $session.NextEvent(500); $et = $ev.Type.ToString()
            foreach ($m in $ev) {
                if ($et -eq 'REQUEST_STATUS') { throw $m.ToString() }
                if ($et -notin @('RESPONSE','PARTIAL_RESPONSE')) { continue }
                if ($m.HasElement('responseError')) { throw $m.GetElement('responseError').ToString() }
                $sd = $m.GetElement('securityData')
                if ($sd.HasElement('securityError')) { continue }
                $ticker = $sd.GetElementAsString('security')
                $d = $sd.GetElement('fieldData')
                for ($i=0; $i -lt $d.NumValues; $i++) {
                    $point = $d.GetValueAsElement($i)
                    if (!$point.HasElement('ECO_RELEASE_DT')) { continue }
                    $row = @{ticker=$ticker; stage=[string]$group.stage}
                    for ($j=0; $j -lt $point.NumElements; $j++) {
                        $f = $point.GetElement($j)
                        if (!$f.IsNull) { $row[$f.Name.ToString()] = $f.GetValueAsString() }
                    }
                    [void]$rows.Add($row)
                }
            }
            if ($et -eq 'RESPONSE') { $done = $true }
        }
        if (!$done) { throw 'Bloomberg economic request timed out' }
    }
    $result = @{version=1; ok=$true; rows=@($rows.ToArray())}
} catch { $result = @{version=1; ok=$false; error=$_.Exception.Message} }
finally { if ($session) { try { $session.StopAsync() } catch {} } }
[Console]::WriteLine('RATES_BBG_JSON:' + ($result | ConvertTo-Json -Depth 6 -Compress))
[Console]::Out.Flush()
[Environment]::Exit($(if ($result.ok) { 0 } else { 1 }))
