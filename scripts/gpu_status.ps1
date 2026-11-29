[CmdletBinding()]
param(
    [string]$SshHost = '192.168.55.23',
    [string]$SshUser = 'muja'
)

# ONE read-only connection. No pkill, no tmux, no scheduled tasks, no writes on the GPU box.
$ErrorActionPreference = 'Stop'
$payload = @'
nvidia-smi --query-gpu=index,memory.used,utilization.gpu --format=csv,noheader
'@
$payload = ($payload -replace "`r", '')

Write-Host '=== GPU snapshot: one read-only SSH connection ==='
$payload | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 "$SshUser@$SshHost" "bash -s"
if ($LASTEXITCODE -ne 0) {
    Write-Warning "ssh returned $LASTEXITCODE - snapshot not updated."
}
Write-Host '== end =='
