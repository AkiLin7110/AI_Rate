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
    if ($p.operation -ne 'surprise_moves' -or @($p.windows).Count -notin (1..48)) { throw 'Invalid event request' }
    [void][Reflection.Assembly]::LoadFrom($p.dll_path)
    $o = New-Object Bloomberglp.Blpapi.SessionOptions
    $o.ServerHost = '127.0.0.1'; $o.ServerPort = 8194; $o.NumStartAttempts = 1
    $session = New-Object Bloomberglp.Blpapi.Session -ArgumentList $o
    $session.StartAsync(); Wait-Ready 'SessionStarted'
    [void]$session.OpenServiceAsync('//blp/refdata'); Wait-Ready 'ServiceOpened'
    $tasks = New-Object System.Collections.ArrayList
    $rows = New-Object System.Collections.ArrayList
    $index = 0
    foreach ($window in $p.windows) {
        if (@($window.tickers).Count -notin @(2,3)) { throw 'Invalid instrument count' }
        $start = [DateTime]::Parse($window.start, [Globalization.CultureInfo]::InvariantCulture)
        # Bloomberg timestamps the start of a bar. Only send the four bars
        # closing at T-5, T+5, T+30, and T+120 back to the host.
        $times = foreach ($n in 0,10,35,125) { $start.AddMinutes($n).ToString('yyyy-MM-ddTHH:mm') }
        foreach ($ticker in $window.tickers) {
            [void]$tasks.Add(@{index=$index;ticker=$ticker;start=$window.start;end=$window.end;times=$times})
        }
        $index++
    }
    $pending = @{}
    $next = 0
    $until = [DateTime]::UtcNow.AddSeconds(75)
    while ($next -lt $tasks.Count -or $pending.Count -gt 0) {
        if ([DateTime]::UtcNow -gt $until) { throw 'Bloomberg minute bars timed out' }
        while ($next -lt $tasks.Count -and $pending.Count -lt 8) {
            $task = $tasks[$next]; $next++
            $key = [long]$next
            $pending[$key] = $task
            $r = $session.GetService('//blp/refdata').CreateRequest('IntradayBarRequest')
            $r.Set('security',[string]$task.ticker)
            $r.Set('eventType','TRADE')
            $r.Set('interval',1)
            $r.Set('startDateTime',[string]$task.start)
            $r.Set('endDateTime',[string]$task.end)
            [void]$session.SendRequest($r,[Bloomberglp.Blpapi.CorrelationID]::new($key))
        }
        $ev = $session.NextEvent(500); $et = $ev.Type.ToString()
        foreach ($m in $ev) {
            if ($et -eq 'REQUEST_STATUS' -or $m.MessageType.ToString() -in @('SessionTerminated','SessionConnectionDown')) { throw 'Bloomberg bar request failed' }
            if ($et -notin @('RESPONSE','PARTIAL_RESPONSE')) { continue }
            $key = [long]$m.CorrelationID.Value
            if (!$pending.ContainsKey($key)) { throw 'Unknown bar request' }
            $task = $pending[$key]
            if ($m.HasElement('responseError')) { throw $m.GetElement('responseError').ToString() }
            $bars = $m.GetElement('barData').GetElement('barTickData')
            for ($i=0; $i -lt $bars.NumValues; $i++) {
                $b = $bars.GetValueAsElement($i)
                $stamp = $b.GetElementAsString('time')
                if ($stamp.Substring(0,16) -notin $task.times) { continue }
                [void]$rows.Add(@{index=$task.index; ticker=$task.ticker; time=$stamp; close=$b.GetElementAsFloat64('close')})
            }
            if ($et -eq 'RESPONSE') { $pending.Remove($key) }
        }
    }
    $result = @{version=1; ok=$true; rows=@($rows.ToArray()); completed=$next}
} catch { $result = @{version=1; ok=$false; error=$_.Exception.Message} }
finally { if ($session) { try { $session.StopAsync() } catch {} } }
[Console]::WriteLine('RATES_BBG_JSON:' + ($result | ConvertTo-Json -Depth 4 -Compress))
[Console]::Out.Flush()
[Environment]::Exit($(if ($result.ok) {0} else {1}))
