# Deploy or check the read-only GPU telemetry agent on the GPU box.
# A deploy is exactly ONE remote connection; -Status is HTTP only.
[CmdletBinding()]
param(
    [string]$SshHost = '192.168.55.23',
    [string]$SshUser = 'muja',
    [int]$Port = 9014,
    [switch]$Status,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$url = "http://${SshHost}:$Port/status"

if ($Status) {
    Write-Host "=== GPU agent status (HTTP only): $url ==="
    if ($DryRun) { Write-Host "curl $url"; exit 0 }
    try { (Invoke-WebRequest -Uri $url -TimeoutSec 5 -UseBasicParsing).Content }
    catch { Write-Warning "the agent is not answering: $url" }
    exit 0
}

$agent = Join-Path $PSScriptRoot 'gpu_agent.py'
$remote = @"
mkdir -p ~/tools && cat > ~/tools/gpu_agent.py <<'PY'
$(Get-Content $agent -Raw)
PY
tmux kill-session -t gpu-agent 2>/dev/null
tmux new-session -d -s gpu-agent "python3 ~/tools/gpu_agent.py --port $Port"
sleep 1
curl -s --max-time 3 http://127.0.0.1:$Port/status | head -c 300
"@
$remote = ($remote -replace "`r", '')

Write-Host "=== deploying the GPU agent: one remote connection ==="
if ($DryRun) {
    Write-Host "ssh $SshUser@$SshHost <remote script>"
    exit 0
}
$remote | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 "$SshUser@$SshHost" "bash -s"
if ($LASTEXITCODE -ne 0) {
    Write-Warning "ssh returned $LASTEXITCODE - the agent may not be running."
}
Write-Host "check with: .\scripts\deploy_gpu_agent.ps1 -Status"
