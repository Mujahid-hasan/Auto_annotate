# Gold set — disk autosave for the standalone annotation page

**Date:** 2026-11-27
**Status:** design approved by owner; implementation plan pending
**Scope:** `reports/annotation/gold_set/annotate.html` only

## 1. Problem

The standalone gold-set tool at `http://127.0.0.1:8766/reports/annotation/gold_set/annotate.html`
stores progress only in `localStorage["gold_annotation_v1"]`, keyed to the origin
`127.0.0.1:8766`. The server is an ad-hoc `python -m http.server 8766` process with no
supervisor. Twice the process stopped and the owner lost substantial annotation work:
the only recovery was a manually exported `gold_annotation.json`. The dashboard was
offered as an alternative, but it is still work in progress and its shell layout is
broken (the full-width `.rail` pushes all content below one viewport), so it is not a
usable replacement.

## 2. Goals

1. Keep the existing page, URL, UI and export format unchanged.
2. Write every annotation change to a local JSON file on disk, automatically.
3. Survive a stopped/restarted 8766 server and a browser restart.
4. Keep recoverable history, not just the latest write.
5. Never claim "saved" when the disk write failed.

## 3. Non-goals

- No changes to the dashboard or any file under `dashboard/`.
- No changes to the server command or port.
- No automatic cross-origin migration or import of old browser storage.
- No remote/hosted storage; all data stays on this machine.

## 4. Architecture

A single self-contained module inside `annotate.html`, `DiskStore`:

- **Folder handle:** a one-time "Enable autosave" button calls `showDirectoryPicker()`.
  The chosen `FileSystemDirectoryHandle` is persisted in IndexedDB under
  `gold_disk_store/v1`. On subsequent loads the handle is reopened and
  `queryPermission()` is checked. If permission must be re-granted, a small
  "Resume autosave" button appears; no silent prompts.
- **Files in the chosen folder:**
  - `gold_annotation.json` — current progress, same schema as browser state plus
    `saved_at`.
  - `gold_annotation.backups/gold_annotation.<n>.json` — three rolling backups,
    newest at `n = 1`, rotated on every write.
- **Writes:** `save()` continues to write `localStorage` synchronously, then calls
  `DiskStore.write(state)` debounced 300 ms. Writes are serialized (a write chain)
  so a slow write cannot be overtaken by a newer one.
- **Reads:** on load, if a granted handle exists, read the disk file. Compare its
  `saved_at` with the browser copy's `saved_at`; the newer wins. A tie favours disk.
  If the disk read fails, keep the browser copy and show the warning chip.

## 5. Data format

Disk file is the browser state plus a timestamp:

```json
{
  "schema": 1,
  "saved_at": "2026-11-27T06:00:00Z",
  "frames": { "<frame id>": { "done": false, "none": {}, "boxes": [], "states": {} } }
}
```

`buildExport()` and the Import button remain byte-for-byte compatible with the
existing export (the export wrapped this state in `annotation`, `manifest` and
`references`). Importing sets `saved_at` to now so the imported state wins over stale
copies.

## 6. Error handling

- `showDirectoryPicker()` unsupported or cancelled: no autosave; keep localStorage;
  show a neutral "browser storage only" chip, not an error.
- `queryPermission()` returns `prompt`: show "Resume autosave" button; require a
  user gesture before `requestPermission()`.
- Any write failure (permission, disk full, missing folder): show a visible warning
  chip "DISK SAVE FAILED — EXPORT NOW"; never set a "saved" chip. The next successful
  write clears the warning.
- Backup rotation failure must not prevent writing the main file.
- A corrupt or invalid disk file is ignored; the browser copy is used and a warning
  is shown. The file is never silently overwritten with an empty state.

## 7. Testing

Hermetic browser checks against a local server on 8766:

1. Enable autosave on a temp folder; confirm `gold_annotation.json` appears.
2. Draw a box; confirm it is in the file within ~1 s.
3. Reload the page; confirm the box is still shown.
4. Stop and restart the 8766 server; reopen the page; confirm the box is still shown.
5. Make three more saves; confirm three numbered backups exist and rotate.
6. Revoke/deny permission; confirm the warning chip appears and no "saved" claim is made.
7. Import the existing `gold_annotation (1).json`; confirm 13/30 frames and 166 boxes
   render and the disk copy is updated.
8. `node --check` equivalent for the inline script is not applicable; use a browser
   console-error check instead.

## 8. Risks

- File System Access API is Chromium-only. The owner uses Chromium; other browsers
  fall back to browser storage with a visible notice.
- Permission may need re-granting after a browser restart; the "Resume autosave"
  button handles this explicitly.
- The chosen folder must stay on this machine. The existing manual Export remains
  the portable escape hatch.

## 9. Verification gate

- [ ] Browser checks 1–8 pass, observed in the running page.
- [ ] No dashboard files changed.
- [ ] Owner confirms the 13/30-frame backup still imports after the change.
