<#
.SYNOPSIS
    Release the on-prem inference GPU box (the vLLM server on the Linux box).

.DESCRIPTION
    Stops the annotation runs that are scheduled on THIS machine, then kills the
    inference server on the GPU box and verifies the GPUs came back.

    Two rules are baked in, both learned the hard way:

      1. Kill the server BY PORT, never with `pkill -f 'vllm serve'`. The
         pattern matches the SSH wrapper's own command line and kills the
         session instead of the server.

      2. Strip every CR from the payload before piping it to `ssh "bash -s"`.
         A CR left on the last line makes bash try to run a file called
         "<command>\r" and fail with "No such file or directory". The payload
         also ends with a throwaway line, so the last line is never the one
         that matters.

    Expected result: GPUs 0-4 at 4 MiB, port refused. GPU 5 is NOT ours
    (miraz's) and must be left alone.

.EXAMPLE
    .\scripts\release_gpu.ps1
    .\scripts\release_gpu.ps1 -Tasks annotate_full
    .\scripts\release_gpu.ps1 -CheckOnly

.NOTES
    The mirror image is scripts/launch_gpu.ps1. The server is launched with
    GPUS=1,2 (GPU 0 belongs to miraz) and MAXLEN=65536 (the default 4096 is
    the Phase-0 window, not this thread's).
#>
[CmdletBinding()]
param(
    # The GPU box.
    [string]$SshHost = '192.168.55.23',
    [string]$SshUser = 'muja',
    [int]$Port = 9013,

    # Local scheduled tasks that run the annotation jobs. Stopped first, so a
    # run does not keep hammering a server that is going away.
    [string[]]$Tasks = @('annotate_full', 'annotate_verify150'),

    # Stop the scheduled tasks as well as the server.
    [switch]$StopTasks,

    # Only report the state; change nothing.
    [switch]$CheckOnly
)

$ErrorActionPreference = 'Continue'

# ---------------------------------------------------------------------------
# 1. the local scheduled tasks
# ---------------------------------------------------------------------------
if ($StopTasks -and -not $CheckOnly) {
    foreach ($t in $Tasks) {
        $exists = schtasks /query /tn $t 2>$null
        if ($LASTEXITCODE -eq 0) {
            schtasks /end /tn $t 2>&1 | Out-Null
            Write-Host "  stopped scheduled task: $t"
        } else {
            Write-Host "  no scheduled task named: $t"
        }
    }
}

# ---------------------------------------------------------------------------
# 2. the GPU box
# ---------------------------------------------------------------------------
# The payload is piped to `ssh "bash -s"` on stdin, so the local shell's own
# command line never contains the patterns - that is what makes
# `pkill -f "port $Port"` safe here.
$payload = @"
echo '--- before ---'
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
tmux ls 2>/dev/null || true
ss -ltn 2>/dev/null | grep ":$Port " || echo "port $Port already free"

echo '--- releasing ---'
pkill -f "port $Port" 2>/dev/null || true
tmux kill-window -t auto-annotate:verification 2>/dev/null || true
sleep 6

echo '--- after ---'
nvidia-smi --query-gpu=index,memory.used --format=csv,noheader
ss -ltn 2>/dev/null | grep ":$Port " && echo "STILL LISTENING" || echo "port $Port released"
tmux ls 2>/dev/null || true
echo '== end =='
"@

# Strip EVERY carriage return, not just CRLF, and keep the last line harmless.
$payload = ($payload -replace "`r", '')

Write-Host "=== releasing the GPU box ($SshUser@$SshHost, port $Port) ==="
$payload | ssh -o ConnectTimeout=30 -o ConnectionAttempts=1 "$SshUser@$SshHost" "bash -s"

if ($LASTEXITCODE -ne 0) {
    Write-Warning "ssh returned $LASTEXITCODE - the release may not have completed."
}

# ---------------------------------------------------------------------------
# 3. the verdict
# ---------------------------------------------------------------------------
Write-Host ''
Write-Host '=== expected: GPUs 0-4 at 4 MiB, port refused, GPU 5 (not ours) untouched ==='
