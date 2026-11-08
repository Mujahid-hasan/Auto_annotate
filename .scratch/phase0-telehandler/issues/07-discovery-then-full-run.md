# 07 — Discovery pass, then full run, both arms

**What to build:** First a discovery pass whose only job is to surface rejection categories the
definition is missing, then the measurement run that produces the reported numbers. Both send one
crop per request and write every raw reply to disk.

The discovery pass reports no number. If its false accepts show no cluster, discovery and
measurement are the same run and nothing is repeated.

**Blocked by:** 01 (Fix the decision bar), 06 (Dry run and token measurement).

**Status:** ready-for-agent (01 and 06 both resolved 2026-11-08)

- [ ] The discovery pass runs on the working set and renders every false accept with the model's
      own account of what it saw
- [ ] False accepts are clustered into categories and the counts are printed
- [ ] If a category is missing from the definition, the definition is amended before measuring
- [ ] Every working crop has exactly one record per arm in the measurement run
- [ ] Raw replies are stored verbatim with prompt hash, arm, crop identity and token usage
- [ ] Failures are retried and counted; a non-zero count is reported, never hidden
- [ ] Requests are sent at a fixed temperature and the setting is recorded
- [ ] The run records the dated decision bar from ticket 01
- [ ] The held-back set is never read during any of these passes
