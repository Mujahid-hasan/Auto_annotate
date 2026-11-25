# Synthetic dataset fixture (model-comparison ticket #12)

A committed, GPU-free stand-in for the conventional per-class crop export. Tests
call `scripts/model_comparison/build_dataset.py` as a subprocess against
`dataset/`; no GPU, network or downloaded excavator data is needed.

`frozen/` holds the pinned `split_manifest.json` and `negative_set.json` that
later tickets run against. A test compares CLI output to these golden files
byte-for-byte, so the split cannot drift silently.

## Shape

`dataset/<class>/` for three classes — `excavator` (the default target in tests),
`bobcat` and `forklift`. Each folder has `classes.txt`, `annotations.json` and
`crops/{good,bad,unjudged}/<class>/<name>.jpg` (tiny valid JPEG bytes). The
`unjudged` files and boxes are deliberately excluded from the dataset identity:
the fingerprint hashes only judged boxes and `crops/{good,bad}` bytes, normalised
to LF so a CRLF checkout produces the same split id.

Six site/camera groups are shared across the classes:

- `dump/api/batch_a`, `dump/api/batch_b`
- `dump/grounded/clustered-data`, `dump/grounded/construction-site-detection`
- `inf/cv2_a`, `inf/cv2_b`

Per class, per group there are 2 `good`, 1 `bad` and 1 `unjudged` box, so each
class has 12 positives, 6 human bad labels and 6 unjudged boxes that must be
excluded — 18 unjudged boxes in total, reconciled per class in the manifest.
With `excavator` as the target, the other two classes contribute 24
`good` candidates, of which 18 (1.5 × 12) are frozen into the negative set at
seed 1337, plus the 6 target-class bad labels.

The exact group-to-split assignment is deliberately not recorded here: the
tool assigns whole groups with a sha256 ordering keyed by seed 1337 and the
target class. Tests assert disjointness and reconciliation, not a particular
split member.
