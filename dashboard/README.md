# Auto-Annotate Control Panel — local run

```bash
# from G:/Project/Insite/Auto_annotate
python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
# open http://127.0.0.1:8123
python -m pytest tests/test_dashboard_*.py -q
```

Note: PowerShell 5.1 does not expand globs for native commands, so in PowerShell use `python -m pytest tests -q -k dashboard` (or pass the explicit file list) instead of the glob form above.

Binds to 127.0.0.1 only. No CDN, no external fonts, no telemetry.
Control actions are preview-then-confirm and write `dashboard/events.jsonl`.
GPU snapshots are refreshed only by the explicit `gpu_status` action — SSH is never polled.
The model-comparison panel reads `reports/model_comparison/<class>/results.json` if present.
