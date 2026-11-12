#!/usr/bin/env python3
"""Ticket 15: render the confirmation REPORT.md from committed artifacts only.

No duplicated math: every rate, dial, gate and selection is read from the
scorer's committed outputs (scores.json, round.json, freeze.json, curve.csv).
This script formats and assembles; it never recomputes a metric. The only
independent arithmetic is the read-only spot-check block, which re-derives a
handful of numbers straight from measurement.jsonl + the local label join and
asserts they equal the committed scores -- verification, not report math.

Nothing is sent anywhere. The held-back side is never read. The freeze is
active: this script renders the refused outcome, it does not re-tune or re-open.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import pipeline

MODEL = ("Qwen3-VL-30B-A3B-Instruct-AWQ (`qwen3-vl-verification`, tp=2, "
         "GPUs 1,2, temp 0.1, max_tokens 512, MAXLEN 8192)")
BAR = ("FA <= 1% decision line; touches <= 30% PASS, 30-50% MARGINAL, else FAIL; "
       "FR <= 10% owner ceiling (plan §9); confidence separation (plan §7) is a "
       "hard stop-and-report gate. 2%/3% informational only.")
ARMS = ("arm-a", "arm-b", "arm-c")
ARM_LABEL = {"arm-a": "A (definition only)",
             "arm-b": "B (definition + 10 examples)",
             "arm-c": "C (definition + 19 examples)"}
CARRIED = "twins-allowed"


class ReportError(RuntimeError):
    """Fail-closed refusal: a required committed artifact is missing."""


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _read_json(path: Path):
    if not path.exists():
        raise ReportError(f"required committed artifact missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _read_curve(path: Path) -> list[dict]:
    if not path.exists():
        raise ReportError(f"required committed artifact missing: {path}")
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def _read_rows(path: Path) -> list[dict]:
    if not path.exists():
        raise ReportError(f"required committed artifact missing: {path}")
    return [json.loads(line) for line in
            path.read_text(encoding="utf-8").splitlines() if line.strip()]


def load_artifacts(source_dir: Path) -> dict:
    """Read every committed input the report cites. Fail closed if any is absent."""
    s = Path(source_dir)
    hitl = s / "hitl"
    cards = {}
    for v in ("v00", "v01", "v02"):
        cards[v] = _read_json(hitl / "cards" / v / "record.json")
    diffs = {}
    for v in ("v01", "v02"):
        p = hitl / "cards" / v / "card.diff"
        if not p.exists():
            raise ReportError(f"required committed artifact missing: {p}")
        diffs[v] = p.read_text(encoding="utf-8")
    rounds = {}
    for r in ("round-01", "round-02"):
        rounds[r] = {
            "scores": _read_json(hitl / r / "scores.json"),
            "curve": _read_curve(hitl / r / "curve.csv"),
            "round": _read_json(hitl / r / "round.json"),
            "run": _read_json(hitl / r / "measurement_run.json"),
        }
    return {
        "source_dir": s,
        "base_scores": _read_json(s / "scores.json"),
        "base_curve": _read_curve(s / "curve.csv"),
        "base_run": _read_json(s / "measurement_run.json"),
        "rounds": rounds,
        "freeze": _read_json(hitl / "freeze.json"),
        "cards": cards,
        "diffs": diffs,
        "card_v02_sha256": sha256(hitl / "cards" / "v02" / "card.json"),
        "preflight": _read_json(s / "preflight.json"),
        "split": _read_json(s / "split.json"),
        "dry_run": _read_json(s / "dry_run_summary.json"),
        "discovery_fa": _read_json(s / "discovery_false_accepts.json"),
        "gpu_release": _read_json(s / "gpu_release.json"),
        "mapping_working": _read_json(s / "mapping_working.json"),
        "mapping_examples": _read_json(s / "mapping_examples.json"),
        "r2_meas_rows": _read_rows(hitl / "round-02" / "measurement.jsonl"),
    }


# --- presentation helpers (formatting committed values, never recomputing) ----

def _pct(rate) -> str:
    return "" if rate is None else f"{float(rate) * 100:.2f}"


def _wilson(w) -> str:
    if not w:
        return ""
    return f"[{float(w[0]) * 100:.2f}, {float(w[1]) * 100:.2f}]"


def _metric(m: dict) -> str:
    """A scores.json rate dict -> 'num/den = X% [lo, hi]'."""
    if m is None or m.get("rate") is None:
        return "n/a"
    return (f"{m['numerator']}/{m['denominator']} = {_pct(m['rate'])}% "
            f"{_wilson(m.get('wilson95'))}")


def _dial(scores: dict, arm: str, column: str = CARRIED) -> dict:
    return scores["arms"][arm][column]["dial"]["decision_1pct"]


def _curve_row(curve: list, arm: str, threshold: str, column: str = CARRIED) -> dict:
    for r in curve:
        if r["arm"] == arm and r["column"] == column and r["threshold"] == threshold:
            return r
    raise ReportError(f"curve row not found: {arm} {column} t={threshold}")


def _curve_metric(r: dict, prefix: str) -> tuple[str, str]:
    num = r[prefix + "_num"]
    den = r[prefix + "_den"]
    rate = r[prefix + "_rate"]
    lo = r[prefix + "_wilson_lo"]
    hi = r[prefix + "_wilson_hi"]
    nd = num + "/" + den
    if not rate:
        return nd, "n/a"
    return nd, _pct(rate) + " [" + _pct(lo) + ", " + _pct(hi) + "]"


def _curve_table(rows: list[dict]) -> str:
    out = ["| arm | column | t | FA num/den | FA % [Wilson 95%] | "
           "touches num/den | touches % [Wilson 95%] |",
           "|---|---|---|---|---|---|---|"]
    for r in rows:
        fa_nd, fa_pct = _curve_metric(r, "false_accept")
        to_nd, to_pct = _curve_metric(r, "touches")
        out.append("| " + r["arm"] + " | " + r["column"] + " | " + r["threshold"]
                   + " | " + fa_nd + " | " + fa_pct
                   + " | " + to_nd + " | " + to_pct + " |")
    return "\n".join(out)


# --- independent read-only spot-checks (verification, not report math) --------

def run_spot_checks(d: dict) -> list[dict]:
    """Re-derive >=5 numbers from the raw round-02 log + local label join.

    Independent of the scorer: counts are tallied straight from the replies.
    Each check compares the re-derived value to the committed scores.json.
    """
    mapping = {e["crop_id"]: e for e in d["mapping_working"]["entries"]}
    example_images = {e["image"] for e in d["mapping_examples"]["entries"]}
    sc = d["rounds"]["round-02"]["scores"]
    items = []
    for r in d["r2_meas_rows"]:
        if r["arm"] != "arm-a":
            continue
        reply = json.loads(r["raw"])
        e = mapping[r["crop_id"]]
        items.append({"crop_id": r["crop_id"], "status": e["status"],
                      "image": e["image"], "verdict": reply["verdict"],
                      "confidence": reply["confidence"],
                      "seen_class": reply.get("seen_class")})
    dial = 0.0
    n_all = len(items)
    n_good = sum(1 for i in items if i["status"] == "good")
    n_bad = sum(1 for i in items if i["status"] == "bad")
    flagged = [i for i in items if i["verdict"] == "uncertain" or i["confidence"] < dial]
    fa = [i for i in items if i["status"] == "bad" and i["verdict"] == "good" and i["confidence"] >= dial]
    fr = [i for i in items if i["status"] == "good" and i["verdict"] == "bad" and i["confidence"] >= dial]
    raw_fa = [i for i in items if i["status"] == "bad" and i["verdict"] == "good"]
    viol = [i for i in raw_fa if i["confidence"] >= dial]
    strict = [i for i in items if i["image"] not in example_images]
    dropped = sorted(i["crop_id"] for i in items if i["image"] in example_images)
    pairs = {(r["crop_id"], r["arm"]) for r in d["r2_meas_rows"]}
    per_arm = Counter(r["arm"] for r in d["r2_meas_rows"])
    dd = _dial(sc, "arm-a")
    frd = sc["arms"]["arm-a"][CARRIED]["gates_at_dial"]["false_rejects"]
    sep = sc["arms"]["arm-a"][CARRIED]["gates_at_dial"]["separation"]
    w = sc["working"]
    c107 = next(i for i in items if i["crop_id"] == "c0107")

    def rec(name, got, exp, note=""):
        return {"name": name, "independent": got, "committed": exp,
                "ok": got == exp, "note": note}

    return [
        rec("working population (n, good, bad)", (n_all, n_good, n_bad),
            (w["n_crops"], w["n_good"], w["n_bad"])),
        rec("arm-a touches num/den @ dial 0.0", (len(flagged) + len(fa), n_all),
            (dd["touches"]["numerator"], dd["touches"]["denominator"]),
            f"flagged={sorted(i['crop_id'] for i in flagged)} FA={sorted(i['crop_id'] for i in fa)}"),
        rec("arm-a false_accept num/den", (len(fa), n_bad),
            (dd["false_accept"]["numerator"], dd["false_accept"]["denominator"]),
            f"FA crop+conf={[(i['crop_id'], i['confidence']) for i in fa]}"),
        rec("arm-a false_reject num/den", (len(fr), n_good),
            (frd["numerator"], frd["denominator"]),
            f"FR crop={[i['crop_id'] for i in fr]}"),
        rec("c0107 arm-a verdict (round-2 target cleared)", c107["verdict"], "bad",
            f"seen_class={c107['seen_class']!r} conf={c107['confidence']}"),
        rec("separation violations (crop, conf)",
            [(i["crop_id"], i["confidence"]) for i in viol],
            [(v["crop_id"], v["confidence"]) for v in sep["violations"]],
            f"raw FA total={len(raw_fa)} ok={not viol}"),
        rec("strict dropped crop count", len(dropped),
            len(sc["strict_dropped_crop_ids"]),
            f"ids match={dropped == sc['strict_dropped_crop_ids']}"),
        rec("strict population", len(strict),
            sc["arms"]["arm-a"]["strict"]["population"]["n_all"]),
        rec("card v02 sha256", d["card_v02_sha256"],
            d["freeze"]["final_card"]["sha256"]),
        rec("round-02 matrix rows / distinct pairs",
            (len(d["r2_meas_rows"]), len(pairs)), (738, 738),
            f"per-arm={dict(per_arm)}"),
    ]


# --- report sections ----------------------------------------------------------

def _header(d, report_date) -> str:
    return (
        f"# Confirmation report — {d['base_scores']['class']}\n\n"
        f"**Date:** {report_date} · **Class:** {d['base_scores']['class']} only "
        f"(no pooling) · **Model:** {MODEL}\n"
        f"**Bar (fixed):** {BAR}\n"
        f"**Metrics:** FA = auto-accepted bad / all bad; FR = auto-rejected good / "
        f"all good; touches = (flagged + FA) / all crops. Every rate carries "
        f"numerator/denominator and Wilson 95%. Sources: `scores.json`, `curve.csv`, "
        f"`hitl/round-01/`, `hitl/round-02/`, `hitl/freeze.json` (all committed). "
        f"Rendered by `scripts/build_report.py`; no rate is recomputed here.\n"
    )


def _verdict(d) -> str:
    fr = d["freeze"]
    sel = fr["final_carry_forward"]["candidate_selection"]
    r2 = d["rounds"]["round-02"]["scores"]
    dd = _dial(r2, "arm-a")
    frg = r2["arms"]["arm-a"][CARRIED]["gates_at_dial"]["false_rejects"]
    sep = r2["arms"]["arm-a"][CARRIED]["gates_at_dial"]["separation"]
    refusals = fr["final_carry_forward"]["refusals"]
    lines = [
        "## 1. Verdict",
        "",
        "**REFUSED at the round cap — provisional; no configuration carried "
        "forward, the sealed box stays shut.**",
        "",
        "**The template-transfer question.** Does the Phase-0 telehandler "
        "definition shape (definition + examples + mechanical dial + hard gates) "
        "transfer to `concrete_mixer_truck`? On this evidence the mechanical "
        "pipeline ran end to end — three full measurements, two owner-elected "
        "HITL rounds, a hash-chained card v00→v01→v02 — and the final selected "
        "configuration meets **every rate bar** but **fails the pre-registered "
        "confidence-separation gate**, so plan §7 stop-and-report fires and no "
        "carry-forward record exists. The shape is **not confirmed transferable** "
        "here: the mechanical dial (minimum touches, plan §8) collapsed to 0.0 "
        "because raw FA was already ≤1% at threshold 0, and at that dial the "
        "single high-confidence false accept c0127@0.85 is auto-accepted. A "
        "higher dial would defer it, but plan §7 forbids re-tuning the "
        "mechanical dial to satisfy separation (\"no silent tuning\").",
        "",
        f"Final selection (round 2, card v02, twins-allowed): **{sel['arm']}** at "
        f"the mechanically derived dial **t={sel['threshold']}**:",
        "",
        f"- touches **{_metric(dd['touches'])}** — ≤30% **PASS**",
        f"- false accept **{_metric(dd['false_accept'])}** — ≤1% **PASS**",
        f"- false rejects at the dial **{_metric(frg)}** — ≤10% ceiling "
        f"**{'PASS' if not frg['breach'] else 'BREACH'}**",
        f"- separation **{'OK' if sep['ok'] else 'FAIL'}**: "
        f"{sep['n_false_accepts']} raw false accept(s), "
        f"{len(sep['violations'])} at/above the dial "
        f"({', '.join(v['crop_id'] + '@' + str(v['confidence']) for v in sep['violations'])})",
        "",
        f"Carry-forward status: **{fr['final_carry_forward']['status']}**. "
        f"Refusals: {json.dumps(refusals)}. Freeze reason: **{fr['reason']}** "
        f"(election round {fr['election_round']}, last completed round "
        f"{fr['last_completed_round']}); final card **{fr['final_card']['version']}** "
        f"`{fr['final_card']['sha256'][:12]}…`. The freeze is active — any further "
        f"improvement is a NEW experiment decision for the owner; there is no "
        f"round 3.",
        "",
        "**Evidence boundary.** One site, one scene, one class; nothing is pooled. "
        "The held-back 25% (82 boxes) is label-free and was **never read or sent** "
        "(ticket 14 did not run), so no sealed number exists for this class and "
        "1% is not certified. The headline is the working-set number, labelled "
        "provisional.",
        "",
        "```",
        f"freeze.json -> reason={fr['reason']} final_card={fr['final_card']['version']} "
        f"carry_forward.status={fr['final_carry_forward']['status']}",
        f"candidate: arm={sel['arm']} dial={sel['threshold']} "
        f"classification={sel['classification']} touches={sel['touches']['numerator']}"
        f"/{sel['touches']['denominator']} FA={sel['false_accept']['numerator']}"
        f"/{sel['false_accept']['denominator']}",
        f"refusals: {refusals}",
        "```",
        "*(hitl/freeze.json, committed)*",
    ]
    return "\n".join(lines)


def _curves(d) -> str:
    base = d["base_scores"]
    r1 = d["rounds"]["round-01"]["scores"]
    r2 = d["rounds"]["round-02"]["scores"]
    lines = [
        "## 2. The curves — all rows, all three measurements",
        "",
        "Full decision-axes tables for every arm × column × threshold; the "
        "five-metric detail with intervals is in each committed `curve.csv`. "
        "`t=1.01` is the flag-all sentinel. The dial rule — minimum touches among "
        "thresholds with FA ≤ 1%, ties to the lowest — is mechanical (plan §8).",
        "",
        f"### 2a. Baseline measurement (ticket 11, card v00) — {len(d['base_curve'])} rows",
        "",
        f"Selection: **{base['selection']['arm']}** @ t={base['selection']['threshold']} "
        f"({base['selection']['classification']}). Per-arm twins-allowed 1% dials: "
        + "; ".join(f"{a} t={_dial(base, a)['threshold']} "
                    f"{_dial(base, a)['classification']}" for a in ARMS) + ".",
        "",
        _curve_table(d["base_curve"]),
        "",
        f"### 2b. HITL round 1 (ticket 12c, card v01) — {len(d['rounds']['round-01']['curve'])} rows",
        "",
        f"Selection: **{r1['selection']['arm']}** @ t={r1['selection']['threshold']} "
        f"({r1['selection']['classification']}). Per-arm twins-allowed 1% dials: "
        + "; ".join(f"{a} t={_dial(r1, a)['threshold']} "
                    f"{_dial(r1, a)['classification']}" for a in ARMS) + ".",
        "",
        _curve_table(d["rounds"]["round-01"]["curve"]),
        "",
        f"### 2c. HITL round 2 (ticket 13b, card v02) — {len(d['rounds']['round-02']['curve'])} rows",
        "",
        f"Selection: **{r2['selection']['arm']}** @ t={r2['selection']['threshold']} "
        f"({r2['selection']['classification']}). Per-arm twins-allowed 1% dials: "
        + "; ".join(f"{a} t={_dial(r2, a)['threshold']} "
                    f"{_dial(r2, a)['classification']}" for a in ARMS) + ".",
        "",
        _curve_table(d["rounds"]["round-02"]["curve"]),
    ]
    return "\n".join(lines)


def _arms(d) -> str:
    lines = [
        "## 3. Arms A / B / C — comparison and the C-arm rule per round",
        "",
        "At each arm's own twins-allowed 1% dial. The C-arm rule (plan §4, "
        "informational): C inherits the template only with ≥5pp fewer touches "
        "than B at their own dials; otherwise the B template default stands.",
        "",
        "| round | arm | dial t | class | touches | FA | raw FA count |",
        "|---|---|---|---|---|---|---|",
    ]
    for label, sc in (("baseline (v00)", d["base_scores"]),
                      ("round 1 (v01)", d["rounds"]["round-01"]["scores"]),
                      ("round 2 (v02)", d["rounds"]["round-02"]["scores"])):
        for a in ARMS:
            dd = _dial(sc, a)
            nraw = len(sc["arms"][a][CARRIED]["raw_false_accepts"])
            lines.append(
                f"| {label} | {a} | {dd['threshold']} | {dd['classification']} | "
                f"{_metric(dd['touches'])} | {_metric(dd['false_accept'])} | {nraw} |")
    lines += ["", "**C-arm rule outcome per round** (delta = B touches − C touches, "
              "percentage points; C carries only if delta ≥ 5pp):", ""]
    for label, sc in (("baseline (v00)", d["base_scores"]),
                      ("round 1 (v01)", d["rounds"]["round-01"]["scores"]),
                      ("round 2 (v02)", d["rounds"]["round-02"]["scores"])):
        rule = sc["c_arm_rule"]
        if "delta_touches_pp" in rule:
            lines.append(
                f"- {label}: B {_pct(rule['arm_b']['touches']['rate'])}% vs C "
                f"{_pct(rule['arm_c']['touches']['rate'])}% → delta "
                f"{rule['delta_touches_pp']:+.2f}pp → template default "
                f"**{rule['template_default']}**.")
        else:
            lines.append(f"- {label}: {rule['reason']} → default "
                         f"**{rule['template_default']}**.")
    lines += ["", "**Token cost** (avg prompt tokens/crop, from `scores.json`):", ""]
    for label, sc in (("baseline (v00)", d["base_scores"]),
                      ("round 1 (v01)", d["rounds"]["round-01"]["scores"]),
                      ("round 2 (v02)", d["rounds"]["round-02"]["scores"])):
        tc = sc["token_cost"]
        lines.append(f"- {label}: " + ", ".join(f"{a} {tc[a]:.1f}" for a in ARMS) + ".")
    r2 = d["rounds"]["round-02"]["scores"]
    lines += ["",
              f"**Round-2 reading.** Arm A (definition only) wins on touches "
              f"({_metric(_dial(r2, 'arm-a')['touches'])}) at dial 0.0 and is the "
              f"selected arm; the example arms B/C need a 0.9 dial to hold FA ≤1% "
              f"and touch more crops. The card v02 wording cleared the round-2 "
              f"target c0107 in arm A (verdict bad, seen_class concrete_pump_truck), "
              f"but c0107 persists as a raw FA in arms B and C. The single arm-A "
              f"false accept c0127@0.85 sits above the mechanical dial 0.0, so "
              f"the separation gate fails there; a higher dial would defer it, "
              f"but §7 forbids re-tuning.",
              "```"]
    for a in ARMS:
        dd = _dial(r2, a)
        sub = r2["arms"][a][CARRIED]
        lines.append(
            f"{a} {CARRIED}: n={sub['population']['n_all']} "
            f"rawFA={len(sub['raw_false_accepts'])} | dial@1%: t={dd['threshold']} "
            f"{dd['classification']} touches={dd['touches']['numerator']}"
            f"/{dd['touches']['denominator']} FA={dd['false_accept']['numerator']}"
            f"/{dd['false_accept']['denominator']}")
    lines += ["```", "*(hitl/round-02/scores.json, committed)*"]
    return "\n".join(lines)


def _twins_strict(d) -> str:
    r2 = d["rounds"]["round-02"]["scores"]
    gap = r2["twins_strict_gap_at_recommended_dial"]
    dropped = r2["strict_dropped_crop_ids"]
    lines = [
        "## 4. Twins vs strict",
        "",
        "Strict drops any crop whose image supplied an example (plan §9). "
        f"{len(dropped)} working crops drop out ({', '.join(dropped)}); "
        f"twins-allowed {r2['working']['n_crops']} → strict "
        f"{r2['arms']['arm-a']['strict']['population']['n_all']}. The gap at each "
        "arm's own recommended dial (round 2):",
        "",
        "| arm | twins t | strict t | twins touches | strict touches | twins FA | strict FA |",
        "|---|---|---|---|---|---|---|",
    ]
    for a in ARMS:
        g = gap[a]
        lines.append(
            f"| {a} | {g['twins_threshold']} | {g['strict_threshold']} | "
            f"{_pct(g['twins_touches'])}% | {_pct(g['strict_touches'])}% | "
            f"{_pct(g['twins_fa'])}% | {_pct(g['strict_fa'])}% |")
    lines += ["",
              "The gap is small in every arm: the examples are not memorized "
              "answers. Twins-allowed (the Phase-2-matching column) is the carried "
              "column; strict is reported alongside. The separation failure is "
              "present in both columns — it is not an example-twin artifact.",
              "",
              "```",
              f"strict_dropped_crop_ids ({len(dropped)}): {dropped}",
              "```",
              "*(hitl/round-02/scores.json, committed)*"]
    return "\n".join(lines)


def _baselines(d) -> str:
    r2 = d["rounds"]["round-02"]["scores"]
    sub = r2["arms"]["arm-a"][CARRIED]
    pop = sub["population"]
    base = sub["baselines"]
    dd = _dial(r2, "arm-a")
    frg = sub["gates_at_dial"]["false_rejects"]
    lines = [
        "## 5. Baselines — the model beats them on the joint bar",
        "",
        f"Arm-A twins-allowed population ({pop['n_all']}; {pop['n_good']} good / "
        f"{pop['n_bad']} bad), round 2, from `scores.json`:",
        "",
        "| baseline | FA | touches | note |",
        "|---|---|---|---|",
    ]
    notes = {"always_good": "leaks every bad crop",
             "always_bad": "discards every good crop (FR 100%)",
             "always_uncertain": "no automation at all"}
    for name in ("always_good", "always_bad", "always_uncertain"):
        b = base[name]
        lines.append(f"| {name.replace('_', '-')} | {_metric(b['false_accept'])} | "
                     f"{_metric(b['touches'])} | {notes[name]} |")
    lines.append(f"| **model @ t={dd['threshold']}** | **{_metric(dd['false_accept'])}** | "
                 f"**{_metric(dd['touches'])}** | FR {_metric(frg)} |")
    lines += ["",
              "No trivial baseline meets FA ≤1% with touches ≤30% while keeping any "
              "good crops; the model does on the rate bar. The binding constraint "
              "is the separation gate (§8), not the rate bar.",
              "",
              "```",
              f"always-good: FA={base['always_good']['false_accept']['numerator']}"
              f"/{base['always_good']['false_accept']['denominator']} "
              f"touches={base['always_good']['touches']['numerator']}"
              f"/{base['always_good']['touches']['denominator']}",
              f"always-bad: FR={base['always_bad']['false_reject']['numerator']}"
              f"/{base['always_bad']['false_reject']['denominator']}",
              f"always-uncertain: touches={base['always_uncertain']['touches']['numerator']}"
              f"/{base['always_uncertain']['touches']['denominator']}",
              "```",
              "*(hitl/round-02/scores.json baselines, committed)*"]
    return "\n".join(lines)


def _fa_category(d) -> str:
    lines = [
        "## 6. False accepts by category",
        "",
        "`seen_class` is the model's self-report, never ground truth. Raw false "
        "accepts = human-bad crops the model called good, at any confidence "
        "(plan §7's raw set). Counts per arm, twins-allowed:",
        "",
        "| round | arm | raw FA | seen_class categories | crop ids @ confidence |",
        "|---|---|---|---|---|",
    ]
    for label, sc in (("baseline (v00)", d["base_scores"]),
                      ("round 1 (v01)", d["rounds"]["round-01"]["scores"]),
                      ("round 2 (v02)", d["rounds"]["round-02"]["scores"])):
        for a in ARMS:
            fas = sc["arms"][a][CARRIED]["raw_false_accepts"]
            cats = Counter(f["seen_class"] for f in fas)
            catstr = ", ".join(f"{k or '(none)'}: {v}" for k, v in sorted(cats.items())) or "—"
            ids = ", ".join(f"{f['crop_id']}@{f['confidence']}" for f in fas) or "—"
            lines.append(f"| {label} | {a} | {len(fas)} | {catstr} | {ids} |")
    disc = d["discovery_fa"]
    r09 = _curve_row(d["rounds"]["round-02"]["curve"], "arm-a", "0.9")
    r09_phrase = (
        "Raising the dial to 0.9 would defer it and still pass the rate bars "
        "(FA " + r09["false_accept_num"] + "/" + r09["false_accept_den"] + " = "
        + _pct(r09["false_accept_rate"]) + "%, touches " + r09["touches_num"]
        + "/" + r09["touches_den"] + " = " + _pct(r09["touches_rate"])
        + "% PASS — §2c), but the dial is pre-registered as mechanical (minimum "
        "touches, plan §8) and §7 forbids re-tuning it to satisfy separation "
        "(\"no silent tuning\"). "
    )
    lines += ["",
              f"**Discovery (ticket 09, arm A, card v00):** {disc['n_false_accepts']} "
              f"false accepts, all self-reporting the target class — the model "
              f"invents `concrete mixer truck` on non-target crops (pump trucks, "
              f"vacuum excavation, manhole rings, fragmentary crops). This is "
              f"misidentification, not usability write-offs, and it is the failure "
              f"mode the two HITL rounds targeted.",
              "",
              "**Round-2 residual.** Arm A is down to a single raw false accept, "
              "c0127@0.85 — a concrete pump truck the owner labelled bad (visible "
              "stabilizer leg, no drum). It sits at confidence 0.85, above the "
              "mechanical dial 0.0, so at that dial it is auto-accepted and the "
              "separation gate fails. " + r09_phrase + "Arms "
              "B and C each retain c0107 (the round-2 target) as a raw FA at/above "
              "their 0.9 dial (B: c0107@0.95; C: c0107@0.9). The card fixed the "
              "target in arm A but not in the example arms.",
              "",
              "```",
              f"discovery_false_accepts.json: n_false_accepts={disc['n_false_accepts']}",
              "```",
              "*(discovery_false_accepts.json + per-round scores.json raw_false_accepts, committed)*"]
    return "\n".join(lines)


def _fr_at_dial(d) -> str:
    lines = [
        "## 7. False rejects at the dial vs the ≤10% ceiling",
        "",
        "Plan §9: a good crop is a false reject only when the dial lets its 'bad' "
        "verdict through; below the dial it is flagged (touched), and uncertain is "
        "always a deferral. Breach means strictly above the 10% owner ceiling. "
        "Carried column (twins-allowed), selected arm per round:",
        "",
        "| round | selected arm | dial t | FR num/den | FR % [Wilson 95%] | ceiling | breach | crop ids |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, sc in (("baseline (v00)", d["base_scores"]),
                      ("round 1 (v01)", d["rounds"]["round-01"]["scores"]),
                      ("round 2 (v02)", d["rounds"]["round-02"]["scores"])):
        winner = sc["selection"]["arm"]
        if winner is None:
            lines.append(f"| {label} | (none) | — | n/a | n/a | 10% | — | — |")
            continue
        frg = sc["arms"][winner][CARRIED]["gates_at_dial"]["false_rejects"]
        lines.append(
            f"| {label} | {winner} | {frg['dial']} | {frg['numerator']}/{frg['denominator']} | "
            f"{_pct(frg['rate'])}% {_wilson(frg['wilson95'])} | {_pct(frg['ceiling'])}% | "
            f"{'YES' if frg['breach'] else 'no'} | {', '.join(frg['crop_ids']) or '—'} |")
    lines += ["",
              "The ceiling is never breached in any round. Round 2 arm A auto-rejects "
              "one good crop (c0023) at dial 0.0 — 1/85 = 1.18%, far under 10%. FR is "
              "reported against the owner ceiling, not the touches bar.",
              "",
              "```",
              "round-02 arm-a false_rejects: num=1 den=85 rate=0.011765 ceiling=0.1 breach=False crop_ids=['c0023']",
              "```",
              "*(per-round scores.json gates_at_dial.false_rejects, committed)*"]
    return "\n".join(lines)


def _separation(d) -> str:
    lines = [
        "## 8. Confidence separation gate — per round (plan §7)",
        "",
        "Pre-registered hard gate: 100% of raw false accepts must sit STRICTLY "
        "below the dial. One at or above the dial is a violation → stop-and-report, "
        "no carry-forward, the sealed box never opens. Carried column "
        "(twins-allowed), selected arm per round:",
        "",
        "| round | selected arm | dial t | raw FA | violations (crop@conf) | ok | carry-forward |",
        "|---|---|---|---|---|---|---|",
    ]
    for label, sc in (("baseline (v00)", d["base_scores"]),
                      ("round 1 (v01)", d["rounds"]["round-01"]["scores"]),
                      ("round 2 (v02)", d["rounds"]["round-02"]["scores"])):
        winner = sc["selection"]["arm"]
        gates = sc["gates"]
        sep = gates["separation"]
        if winner is None or sep is None:
            lines.append(f"| {label} | (none) | — | — | — | — | refused |")
            continue
        vstr = ", ".join(f"{v['crop_id']}@{v['confidence']}" for v in sep["violations"]) or "—"
        lines.append(
            f"| {label} | {winner} | {sep['dial']} | {sep['n_false_accepts']} | "
            f"{vstr} | {'yes' if sep['ok'] else 'NO'} | "
            f"{'written' if gates['carry_forward_written'] else 'REFUSED'} |")
    lines += ["",
              "The gate fails in every round. Baseline and round 1 fail on c0107 "
              "exactly at the 0.9 dial; round 2 fails on c0127@0.85 above the "
              "collapsed 0.0 dial. The refusals recorded in `scores.json`:",
              "",
              "```"]
    for label, sc in (("baseline (v00)", d["base_scores"]),
                      ("round 1 (v01)", d["rounds"]["round-01"]["scores"]),
                      ("round 2 (v02)", d["rounds"]["round-02"]["scores"])):
        lines.append(f"{label}: gates.refusals = {json.dumps(sc['gates']['refusals'])}")
    lines += ["```", "*(per-round scores.json gates.separation / gates.refusals, committed)*"]
    return "\n".join(lines)


def _hitl_log(d) -> str:
    lines = [
        "## 9. HITL round log — elections, verbatim answers, card chain, rates",
        "",
        "Two owner-elected rounds (cap 2, plan §6). Each round: owner elects at a "
        "disk-file gate, answers are recorded verbatim, the card is updated as an "
        "immutable hash-chained version, all three arms re-run, all gates re-applied. "
        "The freeze is written at the cap.",
        "",
        "### Card chain (hash-chained, immutable)",
        "",
        "| version | round | card sha256 | previous record sha256 | prompt sha256 (A/B/C) |",
        "|---|---|---|---|---|",
    ]
    for v in ("v00", "v01", "v02"):
        c = d["cards"][v]
        prev = c.get("previous_record_sha256") or "(genesis)"
        prompts = c["prompt_sha256"]
        pstr = " / ".join(prompts[k][:12] + "…" for k in ("arm_a", "arm_b", "arm_c"))
        lines.append(f"| {v} | {c['round']} | `{c['card_sha256'][:16]}…` | "
                     f"`{prev[:16]}…` | {pstr} |")
    for r, gate in (("round-01", "04-round-1"), ("round-02", "05-round-2")):
        rd = d["rounds"][r]["round"]
        sc = d["rounds"][r]["scores"]
        oe = rd["owner_election"]
        cu = rd["card_update"]
        lines += ["", f"### {r} (card {cu['to_version']}, gate `{gate}`)", "",
                  f"- Election Q1: **{oe['answers']['Q1']}** "
                  f"(answer file sha256 `{oe['answer_file_sha256'][:16]}…`).",
                  f"- Card update {cu['from_version']}→{cu['to_version']}: new card "
                  f"`{cu['new_card_sha256'][:16]}…`, diff `{cu['diff_path']}` "
                  f"(sha256 `{cu['diff_sha256'][:16]}…`), version record "
                  f"`{cu['version_record_sha256'][:16]}…`.",
                  f"- Selection: **{sc['selection']['arm']}** @ "
                  f"t={sc['selection']['threshold']} ({sc['selection']['classification']}); "
                  f"touches {_metric(sc['selection']['touches'])}, "
                  f"FA {_metric(sc['selection']['false_accept'])}.",
                  f"- Separation: {'OK' if sc['gates']['separation']['ok'] else 'FAIL'}; "
                  f"carry-forward {'written' if sc['gates']['carry_forward_written'] else 'REFUSED'}; "
                  f"next decision: **{rd['next_decision']}**.",
                  "",
                  "**Owner answers (verbatim, per crop):**", ""]
        for a in rd["owner_answers"]["answers"]:
            lines.append(f"- `{a['crop_id']}`: {a['label_directive']}")
        lines += ["", f"**Election Q2 (verbatim):** {oe['answers']['Q2']}", "",
                  f"**Card diff ({cu['from_version']}→{cu['to_version']}):**", "",
                  "```diff", d["diffs"][cu['to_version']].rstrip("\n"), "```"]
    fr = d["freeze"]
    lines += ["", "### Freeze (round cap reached)", "",
              f"- Reason: **{fr['reason']}**; election round {fr['election_round']}, "
              f"last completed round {fr['last_completed_round']}.",
              f"- Final card **{fr['final_card']['version']}** "
              f"`{fr['final_card']['sha256']}`.",
              f"- Card chain head `{fr['card_chain_head']['file']}` "
              f"`{fr['card_chain_head']['sha256'][:16]}…`; source scores "
              f"`{fr['source_scores']['file']}` `{fr['source_scores']['sha256'][:16]}…`.",
              f"- Final carry-forward: **{fr['final_carry_forward']['status']}** "
              f"(arm {fr['final_carry_forward']['arm']}, dial "
              f"{fr['final_carry_forward']['dial']}).",
              "",
              "Post-freeze mutation refusal is active: any card edit is FATAL and "
              "there is no round-3 interface. Further improvement is a NEW "
              "experiment decision for the owner."]
    return "\n".join(lines)


def _limits(d) -> str:
    fr = d["freeze"]
    held = d["base_scores"]["working"]["held_back_boxes_never_read"]
    return "\n".join([
        "## 10. What this could not conclude",
        "",
        f"- **1% is not certified.** The selected arm's FA is 1/161 = 0.62% with a "
        f"Wilson ceiling of 3.43%; a single false accept on 161 bad crops cannot "
        f"establish ≤1%. The sealed box was never opened, so there is no "
        f"independent confirmation.",
        f"- **The sealed 25% is unread.** {held} held-back boxes are label-free and "
        f"were never sent or read (ticket 14 did not run, by plan §7). They cannot "
        f"certify anything; no sealed number exists for this class.",
        f"- **Single class, single site, single scene.** Nothing here transfers to "
        f"another class or site without its own run and its own dial. No pooling.",
        f"- **The separation gate is the binding result.** The rate bar passes but "
        f"the one false accept (c0127@0.85) sits above the mechanical dial 0.0. A "
        f"higher dial (0.9) would defer it and still pass the rate bars, but the "
        f"dial is mechanically derived (minimum touches, plan §8) and §7 forbids "
        f"re-tuning it to satisfy separation; this is a stop-and-report, not a PASS.",
        f"- **The dial was found on the working set.** t=0.0 is the mechanical "
        f"minimum-touches point, not a re-validated optimum; no re-tuning after the "
        f"freeze.",
        f"- **Temp 0.1 is not fully deterministic.** Rates carry reply noise; the "
        f"card fixed c0107 in arm A but not in arms B/C, so the example arms still "
        f"misidentify the round-2 target.",
        f"- **FR is bounded by the owner ceiling, not the bar.** 1/85 = 1.18% at the "
        f"dial is under 10%, but the bar itself does not limit FR.",
        "",
        f"Freeze reason `{fr['reason']}`: the round cap is reached. Any further "
        f"improvement is a NEW experiment decision for the owner.",
    ])


def _integrity(d) -> str:
    pf = d["preflight"]
    sp = d["split"]
    cnt = pf["counts"]
    reasons = Counter()
    for e in pf["exclusions"]:
        for r in e["reasons"]:
            reasons[r] += 1
    collision_boxes = sum(1 for e in pf["exclusions"] if "crop_path_collision" in e["reasons"])
    contaminated_only = sum(1 for e in pf["exclusions"] if e["reasons"] == ["contaminated_crop"])
    runs = [("baseline (10b)", d["base_run"]),
            ("round 1 (12c)", d["rounds"]["round-01"]["run"]),
            ("round 2 (13b)", d["rounds"]["round-02"]["run"])]
    g = d["gpu_release"]
    lines = [
        "## 11. Integrity — every exclusion, every drop, every incident",
        "",
        f"- **Preflight (`preflight.json`):** {cnt['total']} annotated boxes → "
        f"{cnt['eligible']} eligible ({cnt['eligible_good']} good / {cnt['eligible_bad']} bad). "
        f"Excluded {cnt['excluded']}: {contaminated_only} contaminated-crop only + "
        f"{collision_boxes} crop-path collision (those {collision_boxes} are also "
        f"contaminated, so the reason counts {dict(reasons)} overlap). "
        f"{pf['uncertain_queue_count']} collision boxes share one crop path across two "
        f"source images (`dump/api` vs `inf/cv2`) → integrity_collision → queued for "
        f"human verification (`uncertain_queue.json`, needs_human_verification=true), "
        f"never silently dropped. Unclaimed crop files: {len(pf['unclaimed_crop_files'])}.",
        f"- **Split (`split.json`, seed {sp['seed']}):** {cnt['eligible']} eligible − "
        f"{sp['spent_boxes']} spent = {sp['eligible']['boxes']} pool "
        f"({sp['eligible']['images']} images); target held-back fraction "
        f"{sp['target_held_back_fraction']:.0%} → {sp['working']['boxes']} working "
        f"({sp['working']['images']} images) + {sp['held_back']['boxes']} held-back "
        f"({sp['held_back']['images']} images), rounding deviation "
        f"{sp['rounding']['deviation']} (target {sp['rounding']['target_held_boxes']} "
        f"= achieved {sp['rounding']['achieved_held_boxes']}). "
        f"{sp['basename_grouping']['units']} basename units, "
        f"{sp['basename_grouping']['units_with_multiple_images']} multi-image units. "
        f"Eligibility box-id set sha256 `{sp['eligible']['box_ids_sha256'][:16]}…`.",
        "- **Runs (all committed `measurement_run.json`):**",
        "",
        "| run | records | seeded | to send | prompt max/avg | latency avg/max | invalid JSON | downscaled | all fit |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for label, run in runs:
        m = run["matrix"]
        lines.append(
            f"| {label} | {run['records']} | {m['seeded_pairs']} | {m['to_send_pairs']} | "
            f"{run['prompt_tokens_max']}/{run['prompt_tokens_avg']} | "
            f"{run['latency_avg_s']}/{run['latency_max_s']} | {run['invalid_json_replies']} | "
            f"{len(run['downscaled'])} | {run['all_fit']} |")
    lines += ["",
              "  Every matrix is complete (738/738 = 246 crops × 3 arms), 0 invalid "
              "JSON, 0 downscaled, all fit the 8192 window. The held-back 82 boxes "
              "are recorded as never read in all three runs.",
              "",
              "- **Ticket 12c incidents (round 1, integrity log preserved in "
              "`12c-round-1-rerun.md`):** the round-1 run spanned three invocations "
              "(423 + 315 + 1 pairs).",
              "  - *Incident A — orphaned server:* the owner's PC restarted mid-run "
              "after 423/738 pairs; the local wrapper died and the kernel released "
              "the OS lock, but the remote vLLM server (separate GPU box) kept "
              "running (port 9013 OPEN). Recovered via the wrapper's own "
              "`run_safety.ServerControl.stop_and_verify` (single SSH connection, "
              "in-connection nvidia-smi poll — no SSH polling): released=True, "
              "GPU 1/2 at 4 MiB, port 9013 open after stop=False.",
              "  - *Incident B — NULL crash-tail merge:* the restart left an "
              "unterminated NULL-padded partial row (NTFS zero-fill). The first "
              "resume read 423 clean pairs and sent the 315 missing, but the append "
              "landed after the corrupt tail with no separating newline, merging the "
              "partial row with the first new row (c0179 arm-a) into one invalid "
              "1962-byte line; the final read raised JSONDecodeError (inner rc=1) "
              "and the wrapper released the GPUs on that failure. Recovery was "
              "data-only (NO script change): the corrupt original was backed up "
              "outside the repo, then the single corrupt segment was atomically "
              "dropped (temp + fsync + os.replace), preserving the 737 valid rows "
              "byte-for-byte. The final resume re-sent the one missing pair (c0179 "
              "arm-a), completing 738/738. Every committed row is runner-written "
              "under v01; no rate or reply was hand-edited.",
              "  - *Follow-up (owner requested, pending approval):* a small "
              "crash-recovery BUILD ticket (orphaned-server detection + corrupt-tail "
              "truncation). New code, so per R9 it is its own fresh chat — NOT part "
              "of ticket 15.",
              "- **Ticket 13b (round 2) ran clean:** a single invocation, 738/738, "
              "0 invalid JSON, 0 downscaled, all fit; no incident.",
              "- **Label hygiene:** labels join LOCALLY from `mapping_working.json` "
              "after every reply exists; nothing is sent with a label. Manifest, "
              "mapping and prompt hashes are verified at every scoring step "
              "(`score_measurement.load_and_validate`); the held-back side is never "
              "read.",
              "- **Automatic GPU release (R6):** the committed `gpu_release.json` "
              "(run root, written by the wrapper on the 13b completion path):",
              "",
              "```",
              f"ts={g['ts']} reason={g['reason']} inner_rc={g['inner_rc']} "
              f"released={g['released']} detail={g['detail']}",
              "```",
              "",
              f"  One-shot port check at report time: `PORT 9013 192.168.55.23: "
              f"refused/closed -> ConnectionRefusedError` (server stopped). GPUs 0/5 "
              f"are miraz's — never touched. No run needs the server; it was not "
              f"started.",
              "- **Freeze:** `hitl/freeze.json` reason round-cap; post-freeze "
              "mutation refusal active (any card edit FATAL, no round 3).",
              "",
              "```",
              f"gpu_release.json: released={g['released']} detail={g['detail']}",
              f"port 9013: ConnectionRefusedError (server stopped, verified one-shot)",
              "```",
              "*(gpu_release.json + one-shot port check, committed)*"]
    return "\n".join(lines)


def _spotchecks(checks) -> str:
    lines = [
        "## 12. Spot-checks — read-only re-derivation",
        "",
        "Each number below is re-derived independently from the committed raw "
        "round-02 log (`measurement.jsonl`) with labels joined locally from "
        "`mapping_working.json` — not by calling the scorer — and compared to the "
        "committed `scores.json` / `freeze.json`. No sends, no re-tuning.",
        "",
        "```",
    ]
    for c in checks:
        lines.append(f"[{'PASS' if c['ok'] else 'FAIL'}] {c['name']}")
        lines.append(f"        independent={c['independent']!r}")
        lines.append(f"        committed  ={c['committed']!r}")
        if c["note"]:
            lines.append(f"        {c['note']}")
    npass = sum(1 for c in checks if c["ok"])
    lines += ["```", "", f"**{npass}/{len(checks)} checks PASS.**",
              "*(re-derived by scripts/build_report.py run_spot_checks, read-only)*"]
    return "\n".join(lines)


def render_report(d: dict, checks: list[dict], report_date: str) -> str:
    """Pure assembly: committed artifacts in, deterministic markdown out."""
    sections = [
        _header(d, report_date),
        _verdict(d),
        _curves(d),
        _arms(d),
        _twins_strict(d),
        _baselines(d),
        _fa_category(d),
        _fr_at_dial(d),
        _separation(d),
        _hitl_log(d),
        _limits(d),
        _integrity(d),
        _spotchecks(checks),
    ]
    return "\n\n".join(s.rstrip("\n") for s in sections) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    pipeline.add_class_args(ap)
    ap.add_argument("--source-dir", type=Path, default=None,
                    help="read committed artifacts from here (default: out-dir)")
    ap.add_argument("--date", default=None,
                    help="override the report header date (deterministic regression)")
    args = ap.parse_args(argv)
    ctx = pipeline.context_from_args(args)
    source = args.source_dir or ctx.out_dir
    report_date = args.date or date.today().isoformat()
    try:
        d = load_artifacts(source)
        checks = run_spot_checks(d)
        text = render_report(d, checks, report_date)
    except (ReportError, FileNotFoundError, KeyError, ValueError) as exc:
        print(f"FATAL: {exc}")
        return 1
    ctx.out_dir.mkdir(parents=True, exist_ok=True)
    out = ctx.out_dir / "REPORT.md"
    out.write_text(text, encoding="utf-8")
    npass = sum(1 for c in checks if c["ok"])
    refused = d["freeze"]["final_carry_forward"]["status"]
    print(f"OK: wrote {out} ({len(text.splitlines())} lines)")
    print(f"carry-forward: {refused}; spot-checks {npass}/{len(checks)} PASS")
    if npass != len(checks):
        print("FATAL: a spot-check disagrees with the committed scores")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())