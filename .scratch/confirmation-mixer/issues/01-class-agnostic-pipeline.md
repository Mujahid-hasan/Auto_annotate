# 01 — Class-agnostic pipeline (prefactor)

**What to build:** every pipeline script (preflight, design-set, staging, dry run,
runner, scorer, sealed variants) takes the class, dataset, and output location from
config/CLI instead of hardcoded telehandler values — so the mixer run uses the exact
same code path Phase 0 used, with zero math changes.

**Blocked by:** None — but the GLOBAL GATE applies (see index.md): owner must approve
`docs/verification/CONFIRMATION-PLAN.md` before any ticket starts.

**Status:** ready-for-agent

- [ ] TDD: write failing tests first for class parameterization (config-driven class
      name, output base, decision-bar path, expected counts), then make them pass.
- [ ] Grep gate: no hardcoded `telehandler` string remains in script *logic*
      (docstrings/history notes allowed). Paste the grep output proving it.
- [ ] **Byte-identical regression:** re-score the committed Phase 0 raw logs
      read-only with the refactored code; sha256 of regenerated `scores.json` and
      `sealed_scores.json` must equal the committed files. Paste both hash pairs.
      Any difference = ticket FAILS, no exceptions.
- [ ] All existing tests pass (`python -m pytest tests/ -q`, 43 at last count) plus
      the new ones. Paste the summary line.
- [ ] `datasets_root` resolution still works for both classes (smoke output pasted).
- [ ] No sends, no server started, nothing written inside any dataset folder.
- [ ] One commit, message starts `01:`.