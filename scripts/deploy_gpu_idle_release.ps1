# Deploy the GPU idle-release watchdog to the GPU box.
# A deploy is exactly ONE remote connection: copy script + config, restart the
# tmux session, show the first log lines. -Status is one read-only connection.
[CmdletBinding()]
param(
    [string]$SshHost = '192.168.55.23',
    [string]$SshUser = 'muja',
    [string]$ConfigPath,
    [string]$Session = 'gpu-idle-release',
    [switch]$Status,
    [switch]$DryRun
)

$ErrorActionPreference = 'Stop'
$target = "$SshUser@$SshHost"

if ($Status) {
    $remote = "tmux has-session -t $Session 2>/dev/null && echo 'tmux: running' || echo 'tmux: not running'; tail -n 20 ~/tools/gpu_idle_release.log 2>/dev/null || true"
    Write-Host "=== watchdog status: one read-only connection ==="
    if ($DryRun) { Write-Host "ssh $target <status script>"; exit 0 }
    $remote | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 $target "bash -s"
    exit $LASTEXITCODE
}

$script = Join-Path $PSScriptRoot 'gpu_idle_release.py'
if (-not $ConfigPath) { $ConfigPath = Join-Path $PSScriptRoot 'gpu_idle_release.example.json' }
$config = Get-Content $ConfigPath -Raw
$code = Get-Content $script -Raw

$remote = @"
mkdir -p ~/tools
cat > ~/tools/gpu_idle_release.py <<'PY'
$code
PY
cat > ~/tools/gpu_idle_release.json <<'JSON'
$config
JSON
tmux kill-session -t $Session 2>/dev/null
tmux new-session -d -s $Session "python3 ~/tools/gpu_idle_release.py --config ~/tools/gpu_idle_release.json --log-file ~/tools/gpu_idle_release.log"
sleep 1
tail -n 5 ~/tools/gpu_idle_release.log 2>/dev/null || true
"@
$remote = ($remote -replace "`r", '')

Write-Host "=== deploying the GPU idle-release watchdog: one remote connection ==="
if ($DryRun) {
    Write-Host "ssh $target <remote script>"
    exit 0
}
$remote | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 $target "bash -s"
if ($LASTEXITCODE -ne 0) {
    Write-Warning "ssh returned $LASTEXITCODE - the watchdog may not be running."
}
Write-Host "check with: .\scripts\deploy_gpu_idle_release.ps1 -Status"
