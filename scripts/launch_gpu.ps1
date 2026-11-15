<#
.SYNOPSIS
    Launch the on-prem inference GPU box (the vLLM server on the Linux box).

.DESCRIPTION
    Starts Qwen3-VL on the GPU box inside its own tmux window and waits until
    it answers.

    Two traps are baked in, both of which cost real time:

      1. `launch_vl_only.sh` DEFAULTS TO GPUS=0,1 - and GPU 0 belongs to
         miraz. This script always passes GPUS=1,2 explicitly. Override with
         -Gpus only if you know why.

      2. `launch_vl_only.sh` DEFAULTS TO MAXLEN=4096, which is the Phase-0
         window, not this thread's. This script always passes MAXLEN=65536.

    The launch script itself kills the port and the tmux window before it
    starts, so this is the mirror of scripts/release_gpu.ps1: to stop, run
    the release script; to start again, run this one.

.EXAMPLE
    .\scripts\launch_gpu.ps1
    .\scripts\launch_gpu.ps1 -WaitSeconds 600

.NOTES
    Full frames (and tiles) are sent to this box for the proposal stage, and
    crops for the verification stage. Labels never leave the local machine.
#>
[CmdletBinding()]
param(
    [string]$SshHost = '192.168.55.23',
    [string]$SshUser = 'muja',
    [int]$Port = 9013,
    [int]$MaxLen = 65536,

    # GPU 0 belongs to miraz. Do not put it in this list without asking him.
    [string]$Gpus = '1,2',

    # How long to wait for the server to answer before giving up.
    [int]$WaitSeconds = 900
)

$ErrorActionPreference = 'Continue'

# The launch runs detached in its own tmux window on the box, so the SSH
# session does not have to stay open for the life of the server.
$payload = @"
tmux new-window -t auto-annotate -n launch "GPUS=$Gpus PORT=$Port MAXLEN=$MaxLen bash ~/auto-annotate/launch_vl_only.sh"
tmux ls
echo '== end =='
"@

# Strip EVERY carriage return, not just CRLF: a CR on the last line makes bash
# try to run a file whose name ends in CR.
$payload = ($payload -replace "`r", '')

Write-Host "=== launching the GPU box (GPUS=$Gpus PORT=$Port MAXLEN=$MaxLen) ==="
$payload | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 "$SshUser@$SshHost" "bash -s"

# ---------------------------------------------------------------------------
# wait for it to answer
# ---------------------------------------------------------------------------
$url = "http://${SshHost}:$Port/v1/models"
Write-Host ''
Write-Host "waiting for $url (up to $WaitSeconds s) ..."
$deadline = (Get-Date).AddSeconds($WaitSeconds)
while ((Get-Date) -lt $deadline) {
    Start-Sleep -Seconds 10
    try {
        $r = Invoke-WebRequest -Uri $url -TimeoutSec 10 -UseBasicParsing
        if ($r.StatusCode -eq 200) {
            Write-Host ''
            Write-Host "=== server UP ==="
            $r.Content
            exit 0
        }
    } catch {
        # still booting
    }
}

Write-Warning "the server did not answer within $WaitSeconds s."
Write-Host "check the log on the box:  ssh $SshUser@$SshHost 'tail -n 40 /tmp/vllm_verification.log'"
exit 1
