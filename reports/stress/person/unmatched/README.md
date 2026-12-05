# Unmatched proposals - adjudication kit

392 boxes the VLM drew in the 20 densest person frames that matched **no** human
box (best IoU < 0.5). The reference is not frame-complete, so these are
**unknown**, not wrong - this kit exists to find out which.

- `u01.jpg .. u392.jpg` - clean crops, box padded ~10%, squared, 160x160.
  Nothing drawn on them on purpose: the box is in `unmatched.json`, not the picture.
- `unmatched_sheet_01..33.png` - 12 per sheet, 6 per row, index under each crop
- `unmatched.json` - index -> image, box, best IoU, page
- `unmatched_answers.csv` - fill this in
- `README.md` - this file

## How to judge

Fill the `label` column with exactly one of:

| label | means |
|---|---|
| `real_person` | a person is there. The human reference simply never boxed it. |
| `not_person` | not a person: machine, cone, shadow, reflection, double-box of a person already counted, ground texture. |
| `unusable` | cannot tell: too small, too blurred, too occluded. Excluded from the fraction. |

Judge the crop, not the intent. A person in the padding but not near the centre
still counts as `real_person` - the box is loose, not wrong.

Rows with `sample=1` are a 40-crop stratified sample (u01, u11, u21, ... u391). Do those
first; they are enough for the call.

## Decision rule

Precision today is 487/879 = 55.4% on boxes that did match, and unknown on the
392, which are the only unknown left.

    precision = (487 + real_share * 392) / 879

| real-person share of the sample | implied precision | call |
|---|---|---|
| **>= 70%** | **86.6%** | **usable** - precision clears 85% |
| 40-70% | 73.2% - 86.6% | inconclusive, read the rest |
| < 40% | < 73.2% | not usable |

The 85% line sits at about 66% real, so 70% is the conservative threshold.

`unusable` crops are dropped from the denominator and reported separately as a
caveat: if they are a large share, the sample is not telling you much.

## Score it

    python scripts/stress/unmatched_sheet.py --score \
        reports/stress/person/unmatched/unmatched_answers.csv
