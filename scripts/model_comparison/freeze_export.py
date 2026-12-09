"""Extract an app export safely and fingerprint it. Never edits the source."""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path


class ExportError(Exception):
    """The export is unsafe or incomplete."""


def _safe_member(name: str) -> bool:
    path = Path(name)
    return bool(name) and not path.is_absolute() and ".." not in path.parts


def freeze_export(src_zip, dest_dir) -> dict:
    src_zip, dest_dir = Path(src_zip), Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    entries = []
    with zipfile.ZipFile(src_zip) as archive:
        names = archive.namelist()
        for name in names:
            if not _safe_member(name):
                raise ExportError(f"unsafe path in export: {name!r}")
            if "unjudged" in Path(name).parts:
                raise ExportError(f"unjudged box in export: {name!r} - exclude it")
        for name in names:
            target = dest_dir / name
            target.parent.mkdir(parents=True, exist_ok=True)
            data = archive.read(name)
            target.write_bytes(data)
            entries.append((name.replace("\\", "/"),
                            hashlib.sha256(data).hexdigest()))
    entries.sort()
    fingerprint = hashlib.sha256(
        "\n".join(f"{name}\0{digest}" for name, digest in entries).encode()).hexdigest()
    manifest = {"source_zip": src_zip.name,
                "source_sha256": hashlib.sha256(src_zip.read_bytes()).hexdigest(),
                "dataset_fingerprint": fingerprint, "files": len(entries),
                "entries": [{"path": name, "sha256": digest} for name, digest in entries]}
    (dest_dir / "export_manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest
