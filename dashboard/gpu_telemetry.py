"""HTTP-first GPU telemetry: the agent URL, one bounded probe and honest labels.

Port 22 on the GPU box rate-limits after a handful of connections and every
retry refreshes the block (``docs/REMOTE_SERVERS.md`` §3), so the dashboard
reads GPU state from the read-only HTTP agent (``scripts/gpu_agent.py``) and
spends SSH only as an explicit, cooldown-gated fallback. This module holds the
single I/O seam and the pure wording; ``dashboard.operators`` owns the
persisted fallback state and the stored sample history.
"""

from __future__ import annotations

import json
import urllib.request
from datetime import datetime, timezone

from dashboard import config


class AgentUnreachable(RuntimeError):
    """The HTTP agent did not answer with a usable status payload."""


def agent_url(host):
    """The agent URL for one registry host.

    Built server-side from the host registry, exactly like the SSH allowlist:
    the browser never chooses a host, port or command.
    """
    return f"http://{host['address']}:{config.GPU_AGENT_PORT}/status"


def fetch_status(host, opener=urllib.request.urlopen, timeout=None):
    """One bounded ``GET /status``; no retry.

    Any transport failure, non-200 answer, invalid JSON or non-object payload
    raises :class:`AgentUnreachable` - the caller then treats it exactly like a
    missing agent (honest failure, never invented values).
    """
    url = agent_url(host)
    seconds = config.GPU_AGENT_TIMEOUT_S if timeout is None else timeout
    try:
        response = opener(url, timeout=seconds)
    except (OSError, ValueError) as exc:  # URLError/HTTPError/timeout are OSError
        raise AgentUnreachable(f"agent did not answer at {url}") from exc
    try:
        body = response.read()
    except OSError as exc:
        raise AgentUnreachable(f"agent did not answer at {url}") from exc
    finally:
        close = getattr(response, "close", None)
        if callable(close):
            close()
    try:
        payload = json.loads(body)
    except (TypeError, ValueError) as exc:
        raise AgentUnreachable("agent answered with invalid JSON") from exc
    if not isinstance(payload, dict):
        raise AgentUnreachable("agent payload must be a JSON object")
    return payload


def _parse_ts(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def retry_label(retry_at):
    """ISO UTC timestamp -> ``"14:05 UTC"`` for the button and the error note."""
    parsed = _parse_ts(retry_at)
    if parsed is None:
        return None
    return parsed.astimezone(timezone.utc).strftime("%H:%M UTC")


def fallback_reason(retry_at=None, attempted=False):
    """One honest sentence: what failed and when SSH may be tried again."""
    label = retry_label(retry_at)
    if attempted:
        return ("agent unreachable; SSH fallback failed"
                + (f"; next retry at {label}" if label else ""))
    if label:
        return f"agent unreachable; SSH retry at {label}"
    return "agent unreachable; SSH fallback available on request"
