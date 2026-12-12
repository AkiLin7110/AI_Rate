# Reference data (BDP/BDS) worker. Kept separate and small: the Parallels guest
# command must stay under ~4096 characters including the request payload.
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$session = $null
function Wait-Bbg([string]$ready) {
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    while ([DateTime]::UtcNow -lt $deadline) {
        foreach ($m in $session.NextEvent(500)) {
            $t = $m.MessageType.ToString()
            if ($t -eq $ready) { return }
            if ($t -in @('SessionStartupFailure', 'SessionTerminated', 'ServiceOpenFailure')) { throw $m.ToString() }
        }
    }
    throw "Bloomberg $ready 逾時"
}
try {
    $in = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payloadBase64)) | ConvertFrom-Json
    if ($in.operation -ne 'reference') { throw 'Unknown Bloomberg operation' }
    [void][Reflection.Assembly]::LoadFrom($in.dll_path)
    $o = New-Object Bloomberglp.Blpapi.SessionOptions
    $o.ServerHost = '127.0.0.1'; $o.ServerPort = 8194; $o.NumStartAttempts = 1
    $session = New-Object Bloomberglp.Blpapi.Session -ArgumentList $o
    $session.StartAsync(); Wait-Bbg 'SessionStarted'
    [void]$session.OpenServiceAsync('//blp/refdata'); Wait-Bbg 'ServiceOpened'
    $req = $session.GetService('//blp/refdata').CreateRequest('ReferenceDataRequest')
    foreach ($s in $in.securities) { $req.GetElement('securities').AppendValue([string]$s) }
    foreach ($f in $in.fields) { $req.GetElement('fields').AppendValue([string]$f) }
    foreach ($v in $in.overrides) {
        $ov = $req.GetElement('overrides').AppendElement()
        $ov.SetElement('fieldId',[string]$v.fieldId)
        $ov.SetElement('value',[string]$v.value)
    }
    [void]$session.SendRequest($req, $null)
    $rows = New-Object System.Collections.ArrayList
    $done = $false; $deadline = [DateTime]::UtcNow.AddSeconds(60)
    while (!$done -and [DateTime]::UtcNow -lt $deadline) {
        $ev = $session.NextEvent(1000); $et = $ev.Type.ToString()
        foreach ($m in $ev) {
            if ($et -eq 'REQUEST_STATUS') { throw $m.ToString() }
            if ($et -notin @('RESPONSE', 'PARTIAL_RESPONSE')) { continue }
            if ($m.HasElement('responseError')) { throw $m.GetElement('responseError').ToString() }
            $all = $m.GetElement('securityData')
            for ($i = 0; $i -lt $all.NumValues; $i++) {
                $sd = $all.GetValueAsElement($i)
                $row = @{ security = $sd.GetElementAsString('security'); fields = @{}; invalid = @() }
                if ($sd.HasElement('securityError')) { $row.error = $sd.GetElement('securityError').GetElementAsString('message') }
                $fe = $sd.GetElement('fieldExceptions')
                for ($x = 0; $x -lt $fe.NumValues; $x++) { $row.invalid += $fe.GetValueAsElement($x).GetElementAsString('fieldId') }
                $fd = $sd.GetElement('fieldData')
                for ($j = 0; $j -lt $fd.NumElements; $j++) {
                    $f = $fd.GetElement($j)
                    if ($f.IsArray) {
                        $items = @()
                        for ($k = 0; $k -lt $f.NumValues; $k++) {
                            $e = $f.GetValueAsElement($k); $item = @{}
                            for ($c = 0; $c -lt $e.NumElements; $c++) { $item[$e.GetElement($c).Name.ToString()] = $e.GetElement($c).GetValueAsString() }
                            $items += $item
                        }
                        $row.fields[$f.Name.ToString()] = $items
                    } else { $row.fields[$f.Name.ToString()] = $f.GetValueAsString() }
                }
                [void]$rows.Add($row)
            }
        }
        if ($et -eq 'RESPONSE') { $done = $true }
    }
    if (!$done) { throw 'Bloomberg reference request timed out' }
    $result = @{ version = 1; ok = $true; rows = @($rows.ToArray()) }
} catch { $result = @{ version = 1; ok = $false; error = $_.Exception.Message } }
finally { if ($session) { try { $session.StopAsync() } catch { } } }
[Console]::WriteLine('RATES_BBG_JSON:' + ($result | ConvertTo-Json -Depth 8 -Compress))
[Console]::Out.Flush()
[Environment]::Exit($(if ($result.ok) { 0 } else { 1 }))
