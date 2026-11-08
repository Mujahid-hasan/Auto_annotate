# 06 — Dry run and token measurement

**What to build:** Run twenty crops — the ten largest and ten median — through both prompts and
record real prompt token counts and latency. Delivers a go/no-go on the context window and a
wall-clock estimate for the full run.

**Blocked by:** 02 (One crop, end to end), 05 (Staged set, split and label-free manifests).

**Status:** resolved (2026-11-08)

- [x] Real prompt token usage is recorded per crop for both prompts
- [x] Both prompts fit the context window, or the ticket fails loudly and stops
- [x] Estimated full-run duration is printed
- [x] No image is silently truncated or downscaled without being reported
- [x] The larger of the two arms is identified explicitly

## Results (reports/phase0/telehandler/dry_run.jsonl, dry_run_summary.json)

40/40 requests succeeded (20 crops x 2 arms), all replies valid JSON. Arm B sends the
definition prompt + 10 example images + crop per PHASE-0-PLAN.md §6; prompt hashes verified
against prompts.json before sending.

| arm | prompt tokens max | avg | latency avg | fits 4096 |
|---|---|---|---|---|
| A (definition only) | 1556 | 1089 | 1.42s | yes |
| B (definition + 10 example images) | 2494 | 2027 | 1.47s | yes |

Worst case prompt+completion budget: 2494 + 512 = 3006 of 4096 (1090 tokens headroom).
Larger arm: **B**. One crop downscaled and reported: c0919 (1335x665 -> 1024x510, the
largest-area crop, so the token ceiling is covered). Full run = 823 working crops x 2 arms
= 1646 requests: **~40 min** at avg latency (1.45s), worst case ~88 min at max observed
(3.22s). Held-back set never sent.

Runner: scripts/dry_run.py (resumable; skips already-logged crop/arm pairs).
