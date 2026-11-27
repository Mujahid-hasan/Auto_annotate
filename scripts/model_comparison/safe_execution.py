#!/usr/bin/env python3
"""Ticket #17 — safety gate for model-comparison execution on the GPU box.

This CLI is the single entry point for authorising a real run. It announces the
owner go-ahead request in advance and refuses to authorise a launch unless the
announced plan is matched by an explicit owner go-ahead. It never contacts a
remote host itself: execution belongs to the later authorised-run ticket.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import posixpath
import sys
from pathlib import Path

SCHEMA_VERSION = 1
SCRATCH_ROOT = "/home/muja/model_comparison_scratch"
READ_ONLY_TARGETS = (
    "miraz@192.168.55.23",
    "miraz@192.168.55.22",
    "http://192.168.55.23:8090",  # miraz's web app; read-only
    "/home/miraz/ai-research",
    "/home/miraz/flask-ai-server",
    "/home/miraz/annotaion",
    "/home/muja/auto-annotate",  # VLM verification service repository
)

# The gate enforces the *process* (advance announcement plus an explicit,
# matching go-ahead artifact), but a local JSON file cannot prove who wrote it.
# State that limit instead of implying cryptographic owner identity.
GO_AHEAD_PROVENANCE = (
    "owner go-ahead is a locally supplied JSON matched to an advance announcement; "
    "owner identity is not cryptographically verified — approval is a procedural "
    "control outside this tool, not proof of identity"
)

ANNOUNCEMENT_FIELDS = ("announcement_id", "class", "gpu_ids", "scratch_root", "profile")

# The default profile preserves ticket #17 exactly. The miraz profile is the
# owner's explicit 2026-11-26 scope change for this experiment only: GPU 0 on
# miraz@192.168.55.22 and ONE dedicated subfolder of its muja working folder.
PROFILES = {
    "muja-gpus1-4": {"gpus": (1, 2, 3, 4), "scratch_root": SCRATCH_ROOT},
    "miraz-gpu0": {"gpus": (0,), "scratch_root": "/home/miraz/muja/comparison"},
}
DEFAULT_PROFILE = "muja-gpus1-4"
MIRAZ_PROFILE = "miraz-gpu0"
MIRAZ_READ_ONLY = READ_ONLY_TARGETS + ("/home/miraz/muja",)


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def read_json(path: Path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def parse_gpus(value: str) -> list[int]:
    return [int(part) for part in value.split(",") if part.strip()]


def profile_scratch(profile: str) -> str:
    return PROFILES[profile]["scratch_root"]


def profile_read_only(profile: str) -> list[str]:
    return list(MIRAZ_READ_ONLY if profile == MIRAZ_PROFILE else READ_ONLY_TARGETS)


def scratch_in_profile(value: object, profile: str = DEFAULT_PROFILE) -> bool:
    """One containment predicate, shared by the gate and the benchmark launcher."""
    root = profile_scratch(profile)
    normalized = posixpath.normpath(value) if isinstance(value, str) else ""
    return normalized == root or normalized.startswith(root + "/")


def validate_gpus(value: str, profile: str = DEFAULT_PROFILE) -> list[int]:
    """Per profile: GPUs 1-4 by default, or only GPU 0 under the miraz profile."""
    allowed = PROFILES[profile]["gpus"]
    readable = ",".join(map(str, allowed))
    try:
        gpus = parse_gpus(value)
    except ValueError:
        sys.exit(f"FATAL: GPU ids must be integers; this profile allows {readable}")
    if not gpus:
        sys.exit(f"FATAL: no GPU selected; this profile allows {readable}")
    invalid = [gpu for gpu in gpus if gpu not in allowed]
    if invalid:
        sys.exit(f"FATAL: GPU {','.join(map(str, invalid))} is not selectable and is "
                 f"refused by profile {profile!r}; allowed: {readable}")
    return gpus


def validate_scratch(value: str, profile: str = DEFAULT_PROFILE) -> str:
    """Writes stay inside the profile's ONE dedicated scratch subfolder."""
    if not scratch_in_profile(value, profile):
        sys.exit(f"FATAL: remote writes are refused outside the dedicated scratch "
                 f"{profile_scratch(profile)} for profile {profile!r}; got {value!r}. "
                 "The parent folder, port 8090 and the production repositories "
                 "are read-only")
    return posixpath.normpath(value)


def announcement_text(request: dict) -> str:
    return (
        "OWNER GO-AHEAD REQUIRED before any model-comparison GPU launch. "
        f"Announced in advance at {request['announced_at']}: class={request['class']} "
        f"profile={request['profile']} "
        f"GPUs={request['gpu_ids']} scratch={request['scratch_root']} "
        "read-only=" + ",".join(request["read_only"]) + ". "
        "No launch is authorised until the owner supplies a matching go-ahead."
    )


def cmd_announce(args) -> int:
    gpus = validate_gpus(args.gpu, args.profile)
    scratch = validate_scratch(args.scratch_root or profile_scratch(args.profile), args.profile)
    request = {
        "schema_version": SCHEMA_VERSION,
        "class": args.class_name,
        "gpu_ids": gpus,
        "scratch_root": scratch,
        "profile": args.profile,
        "announced_at": now_iso(),
        "read_only": profile_read_only(args.profile),
    }
    canonical = json.dumps(request, sort_keys=True, separators=(",", ":"))
    request["announcement_id"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    write_json(Path(args.out_dir) / "go_ahead_request.json", request)
    print(announcement_text(request))
    print(f"wrote {Path(args.out_dir) / 'go_ahead_request.json'}")
    return 0


def cmd_check(args) -> int:
    gpus = validate_gpus(args.gpu, args.profile)
    scratch = validate_scratch(args.scratch_root or profile_scratch(args.profile), args.profile)
    if not args.owner_go_ahead:
        sys.exit("FATAL: a run cannot launch without an explicit owner go-ahead; "
                 "use 'announce' first and supply --owner-go-ahead")
    try:
        go_ahead = read_json(args.owner_go_ahead)
    except (OSError, ValueError) as exc:
        sys.exit(f"FATAL: the owner go-ahead could not be read: {exc}")
    if go_ahead.get("approved_by") != "owner":
        sys.exit("FATAL: the go-ahead must be explicitly approved by the owner")
    request_path = Path(args.out_dir) / "go_ahead_request.json"
    try:
        request = read_json(request_path)
    except (OSError, ValueError):
        sys.exit("FATAL: no announced go-ahead request was found; a launch must be "
                 "announced in advance with the 'announce' command")
    # Profile must be stated explicitly on both sides and match --profile exactly.
    # There is no silent default/fallback here: a missing or mismatched profile
    # is a procedural failure and must be refused.
    if "profile" not in request:
        sys.exit("FATAL: the advance announcement must explicitly carry 'profile'; refused")
    if request["profile"] != args.profile:
        sys.exit(f"FATAL: the announced profile {request['profile']!r} does not match "
                 f"--profile {args.profile!r}; refused")
    if "profile" not in go_ahead:
        sys.exit("FATAL: the owner go-ahead must explicitly carry 'profile'; refused")
    if go_ahead["profile"] != args.profile:
        sys.exit(f"FATAL: the go-ahead profile {go_ahead['profile']!r} does not match "
                 f"--profile {args.profile!r}; refused")
    announced = {key: request.get(key) for key in ANNOUNCEMENT_FIELDS}
    approved = {key: go_ahead.get(key) for key in announced}
    selected = {"class": args.class_name, "gpu_ids": gpus,
                "scratch_root": scratch, "profile": args.profile}
    if (approved != announced
            or any(approved[key] != value for key, value in selected.items())):
        sys.exit("FATAL: the owner go-ahead does not match the announced plan "
                 "(class, GPUs, scratch and announcement id must match); refused")
    if go_ahead.get("approved_at", "") <= request.get("announced_at", ""):
        sys.exit("FATAL: the go-ahead must be announced in advance: its approval "
                 "time must be later than the announcement; refused")
    decision = {
        "schema_version": SCHEMA_VERSION,
        "class": args.class_name,
        "profile": args.profile,
        "gpu_ids": gpus,
        "scratch_root": scratch,
        "writes": [scratch],
        "authorised": True,
        "announcement_id": request["announcement_id"],
        "announced_at": request["announced_at"],
        "approved_at": go_ahead["approved_at"],
        "approved_by": "owner",
        "go_ahead_provenance": GO_AHEAD_PROVENANCE,
        "launched": False,
        "execution_mode": "dry-run" if args.dry_run else "not executed",
        "remote_contacts": [],
        "remote_commands": [],
        "read_only": profile_read_only(args.profile),
    }
    write_json(Path(args.out_dir) / "launch_decision.json", decision)
    print(announcement_text({"class": args.class_name, "gpu_ids": gpus,
                             "scratch_root": scratch, "profile": args.profile,
                             "announced_at": request["announced_at"],
                             "read_only": decision["read_only"]}))
    print(f"Note: {GO_AHEAD_PROVENANCE}")
    print("owner go-ahead accepted; this gate never launches: no GPU, no network, "
          "no remote writes")
    print(f"wrote {Path(args.out_dir) / 'launch_decision.json'}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", required=True, type=Path,
                        help="local directory for the announcement and decision artifacts")
    sub = parser.add_subparsers(dest="command", required=True)

    announce = sub.add_parser("announce", help="announce an owner go-ahead request in advance")
    announce.add_argument("--class", dest="class_name", required=True)
    announce.add_argument("--gpu", required=True, help="comma-separated GPU ids")
    announce.add_argument("--scratch-root", default=None,
                          help="defaults to the profile's dedicated scratch subfolder")
    announce.add_argument("--profile", choices=sorted(PROFILES), default=DEFAULT_PROFILE,
                          help="execution profile; miraz-gpu0 is the owner-authorised scope change")
    announce.set_defaults(handler=cmd_announce)

    check = sub.add_parser("check", help="authorise a launch or fail closed")
    check.add_argument("--class", dest="class_name", required=True)
    check.add_argument("--gpu", required=True, help="comma-separated GPU ids")
    check.add_argument("--scratch-root", default=None,
                       help="defaults to the profile's dedicated scratch subfolder")
    check.add_argument("--profile", choices=sorted(PROFILES), default=DEFAULT_PROFILE)
    check.add_argument("--owner-go-ahead", type=Path, default=None,
                       help="owner-supplied JSON matching the announced request")
    check.add_argument("--dry-run", action="store_true",
                       help="validate and record a decision; never contact a remote host")
    check.set_defaults(handler=cmd_check)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
