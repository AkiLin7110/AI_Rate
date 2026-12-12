# One-minute bars in UTC. Each request uses a fixed instrument from the host catalogue.
$ErrorActionPreference = 'Stop'
$env:PSModulePath = "$PSHOME\Modules"
[Console]::OutputEncoding = [Text.Encoding]::UTF8
$session = $null
function Wait-Ready([string]$kind) {
    $until = [DateTime]::UtcNow.AddSeconds(15)
    while ([DateTime]::UtcNow -lt $until) {
        foreach ($m in $session.NextEvent(500)) {
            $t = $m.MessageType.ToString()
            if ($t -eq $kind) { return }
            if ($t -in @('SessionStartupFailure','SessionTerminated','ServiceOpenFailure')) { throw $t }
        }
    }
    throw "Bloomberg $kind timed out"
}
try {
    $p = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($payloadBase64)) | ConvertFrom-Json
    if ($p.operation -ne 'surprise_moves' -or @($p.tickers).Count -notin @(2,3)) { throw 'Invalid event request' }
    [void][Reflection.Assembly]::LoadFrom($p.dll_path)
    $o = New-Object Bloomberglp.Blpapi.SessionOptions
    $o.ServerHost = '127.0.0.1'; $o.ServerPort = 8194; $o.NumStartAttempts = 1
    $session = New-Object Bloomberglp.Blpapi.Session -ArgumentList $o
    $session.StartAsync(); Wait-Ready 'SessionStarted'
    [void]$session.OpenServiceAsync('//blp/refdata'); Wait-Ready 'ServiceOpened'
    $rows = New-Object System.Collections.ArrayList
    $until = [DateTime]::UtcNow.AddSeconds(30)
    foreach ($ticker in $p.tickers) {
        $r = $session.GetService('//blp/refdata').CreateRequest('IntradayBarRequest')
        $r.Set('security',[string]$ticker)
        $r.Set('eventType','TRADE')
        $r.Set('interval',1)
        $r.Set('startDateTime',[string]$p.start)
        $r.Set('endDateTime',[string]$p.end)
        [void]$session.SendRequest($r,$null)
        $done = $false
        while (!$done -and [DateTime]::UtcNow -lt $until) {
            $ev = $session.NextEvent(500); $et = $ev.Type.ToString()
            foreach ($m in $ev) {
                if ($et -eq 'REQUEST_STATUS') { throw 'Bloomberg bar request failed' }
                if ($et -notin @('RESPONSE','PARTIAL_RESPONSE')) { continue }
                if ($m.HasElement('responseError')) { continue }
                $bars = $m.GetElement('barData').GetElement('barTickData')
                for ($i=0; $i -lt $bars.NumValues; $i++) {
                    $b = $bars.GetValueAsElement($i)
                    [void]$rows.Add(@{ticker=$ticker; time=$b.GetElementAsString('time'); close=$b.GetElementAsFloat64('close')})
                }
            }
            if ($et -eq 'RESPONSE') { $done = $true }
        }
        if (!$done) { throw 'Bloomberg minute bars timed out' }
    }
    $result = @{version=1; ok=$true; rows=@($rows.ToArray())}
} catch { $result = @{version=1; ok=$false; error=$_.Exception.Message} }
finally { if ($session) { try { $session.StopAsync() } catch {} } }
[Console]::WriteLine('RATES_BBG_JSON:' + ($result | ConvertTo-Json -Depth 4 -Compress))
[Console]::Out.Flush()
[Environment]::Exit($(if ($result.ok) {0} else {1}))
