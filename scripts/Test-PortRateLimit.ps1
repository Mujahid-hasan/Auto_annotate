# Empirical test: is port 22 rate-limited while port 8090 is not?
# Opens N rapid TCP connections with a short timeout and reports outcomes.

function Test-PortBurst {
    param(
        [string]$Target,
        [int]$Port,
        [int]$Count = 20,
        [int]$TimeoutMs = 3000
    )
    $results = @()
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    for ($i = 0; $i -lt $Count; $i++) {
        $client = New-Object System.Net.Sockets.TcpClient
        try {
            $task = $client.ConnectAsync($Target, $Port)
            if ($task.Wait($TimeoutMs)) {
                $results += "OK"
            } else {
                $results += "TIMEOUT"
            }
        } catch {
            $results += "FAIL"
        } finally {
            $client.Close()
        }
    }
    $sw.Stop()
    $ok = ($results | Where-Object { $_ -eq "OK" }).Count
    $to = ($results | Where-Object { $_ -eq "TIMEOUT" }).Count
    $fa = ($results | Where-Object { $_ -eq "FAIL" }).Count
    Write-Output "port $Port : OK=$ok TIMEOUT=$to FAIL=$fa  (elapsed $([math]::Round($sw.Elapsed.TotalSeconds,1))s)"
    Write-Output ("  sequence: " + ($results -join ' '))
}

$target = "192.168.55.23"

Write-Output "=== Baseline: port 8090 (should all succeed) ==="
Test-PortBurst -Target $target -Port 8090 -Count 20

Write-Output ""
Write-Output "=== Test: port 22 (rate-limited if limiter present) ==="
Test-PortBurst -Target $target -Port 22 -Count 20
