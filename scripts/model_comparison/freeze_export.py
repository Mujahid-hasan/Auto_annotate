"""Extract an app export safely and fingerprint it. Never edits the source."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path, PurePosixPath


class ExportError(Exception):
    """The export is unsafe or unreadable."""


def _normalise(name: str) -> str:
    return name.replace("\\", "/")


def _safe_member(name: str) -> bool:
    """Reject absolute, parent-relative, drive-relative and ADS member names."""
    normalised = _normalise(name)
    if not normalised or normalised.startswith("/"):
        return False
    path = PurePosixPath(normalised)
    if not path.parts or ".." in path.parts:
        return False
    return ":" not in path.parts[0]  # drive anchor (C:) or NTFS alternate stream


def _validated_members(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    """Check every member before anything is written; return (name, normalised)."""
    members: list[tuple[str, str]] = []
    seen: set[str] = set()
    for name in archive.namelist():
        if name.endswith("/"):
            continue  # directory entry: nothing to extract
        normalised = _normalise(name)
        if not _safe_member(name):
            raise ExportError(f"unsafe path in export: {name!r}")
        if normalised in seen:
            raise ExportError(f"duplicate member in export: {name!r}")
        seen.add(normalised)
        if "unjudged" in normalised.lower():
            raise ExportError(f"unjudged box in export: {name!r} - exclude it")
        members.append((name, normalised))
    return members


def freeze_export(src_zip, dest_dir) -> dict:
    src_zip, dest_dir = Path(src_zip), Path(dest_dir)
    try:
        with zipfile.ZipFile(src_zip) as archive:
            members = _validated_members(archive)
            resolved_dest = dest_dir.resolve()
            for name, normalised in members:
                if not (dest_dir / normalised).resolve().is_relative_to(resolved_dest):
                    raise ExportError(f"unsafe path in export: {name!r}")
            # Only now may the destination appear: a refused export leaves
            # no output directory behind.
            dest_dir.mkdir(parents=True, exist_ok=True)
            entries = []
            for name, normalised in members:
                target = dest_dir / normalised
                target.parent.mkdir(parents=True, exist_ok=True)
                data = archive.read(name)
                target.write_bytes(data)
                entries.append((normalised, hashlib.sha256(data).hexdigest()))
    except (OSError, zipfile.BadZipFile) as exc:
        raise ExportError(f"cannot read export {src_zip}: {exc}") from exc
    entries.sort()
    fingerprint = hashlib.sha256(
        "\n".join(f"{name}\0{digest}" for name, digest in entries).encode()).hexdigest()
    manifest = {"source_zip": src_zip.name,
                "source_sha256": hashlib.sha256(src_zip.read_bytes()).hexdigest(),
                "dataset_fingerprint": fingerprint, "files": len(entries),
                "entries": [{"path": name, "sha256": digest} for name, digest in entries]}
    (dest_dir / "export_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8", newline="\n")
    return manifest
