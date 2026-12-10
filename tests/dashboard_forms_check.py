"""Workflow forms (/annotation, /crop-verification, /inference) browser evidence.

Read-only against a dashboard already running on 8123:

    python -m uvicorn dashboard.app:app --host 127.0.0.1 --port 8123
    python tests/dashboard_forms_check.py --label before
    python tests/dashboard_forms_check.py --label after --expect-slice6

It never clicks a dashboard action that writes server data. Every preview and
execute POST is fulfilled in the browser only, and controlled states are built
by the real dashboard/forms.py from the same payload shapes the server sends.

Writes reports/figures/dashboard-forms/<label>/:
  * <label>-<page>-<viewport>.png    screenshots at 1905x945 and 760x900
  * <label>-measurements.json       overflow, page height, banned strings,
                                    visible controls, decision/advanced counts
                                    and contrast ratios

--expect-slice6 turns the measurements into assertions (the acceptance gate):
3 visible decisions, Advanced collapsed by default and openable, defaults /
units / help present, the what-will-run summary, preview -> confirm (mocked),
teaching empty states, error/retry, no banned strings, no horizontal overflow
and key-text contrast >= 4.5:1.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-forms"

PAGES = ("annotation", "crop-verification", "inference")
ROUTES = {"annotation": "/annotation", "crop-verification": "/crop-verification",
          "inference": "/inference"}

_CANDIDATES = (
    os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
    r"D:\software\Installed\Util\chrlauncher\64\bin\chrome.exe",
    # The configured chrlauncher path is stale on this machine; the same check
    # in dashboard_browser_check.py already falls back to this installed build.
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)

BANNED = ("not_measured", "NaN", "undefined")


def new_page(browser, width, height, theme="light"):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(f"localStorage.setItem('ls-theme', '{theme}');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


def settle(page, workflow, before=False):
    """Wait for the shell nav, the strip and the workflow panel to render."""
    page.wait_for_selector(".rail .nav-row", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           timeout=30000)
    if before:
        # The pre-slice-6 markup: flat fields rendered by each page module.
        host = {"annotation": "#run-settings input",
                "crop-verification": "#cv-fields input",
                "inference": "#crop-fields input"}[workflow]
    else:
        host = {"annotation": "#run-form [data-field]",
                "crop-verification": "#cv-form-host [data-field]",
                "inference": "#crop-form-host [data-field]"}[workflow]
    page.wait_for_selector(host, timeout=30000)
    page.wait_for_timeout(400)


MEASURE_JS = """
(workflow) => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const visible = (el) => {
    if (!el || el.hidden) return false;
    const style = getComputedStyle(el);
    if (style.display === "none" || style.visibility === "hidden") return false;
    // A closed <details> hides everything but its summary; the rect alone
    // does not report that in this Chromium build.
    const closed = el.parentElement
      ? el.parentElement.closest("details:not([open])") : null;
    if (closed) {
      const summary = el.closest("summary");
      if (!(summary && summary.parentElement === closed)) return false;
    }
    const rect = el.getBoundingClientRect();
    return rect.width > 0 && rect.height > 0;
  };
  const q = (sel) => [...document.querySelectorAll(sel)].filter(visible);
  const qt = (sel) => q(sel).map((n) => (n.innerText || "").trim()).filter(Boolean);
  const panelSel = {annotation: "#run-panel", "crop-verification": "#crop-verification-panel",
                    inference: "#inference-panel"}[workflow];
  const panel = document.querySelector(panelSel) || document.body;
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const controls = [...panel.querySelectorAll("input, select, textarea")]
    .filter((el) => visible(el) && el.type !== "hidden");
  const advanced = [...panel.querySelectorAll("details.form-advanced")];
  return {
    title: document.title,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    bodyHeight: document.body.scrollHeight,
    banned: {
      null: nullWords,
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
      NO_RUN: text.includes("NO RUN"),
    },
    panelText: (panel.innerText || "").slice(0, 4000),
    controls: controls.length,
    labels: [...panel.querySelectorAll("label")].filter(visible)
      .map((n) => (n.innerText || "").split("\\n")[0].trim()).filter(Boolean),
    decisions: [...panel.querySelectorAll("[data-decision]")].filter(visible).length,
    decisionHelps: [...panel.querySelectorAll(".decision-help")].filter(visible).length,
    advanced: advanced.filter(visible).length,
    advancedOpen: advanced.filter((d) => d.open && visible(d)).length,
    defaults: [...panel.querySelectorAll(".field-default[data-default='true']")]
      .filter(visible).length,
    units: [...panel.querySelectorAll(".field-unit")].filter(visible).length,
    numericFields: [...panel.querySelectorAll(
      "[data-kind='int'], [data-kind='float']")].filter(visible).length,
    fieldHelps: [...panel.querySelectorAll(".field-help")].filter(visible).length,
    previewSummary: panel.querySelectorAll(".preview-summary").length,
    summaryHeadline: (panel.querySelector(".summary-headline") || {}).innerText || "",
    summaryFacts: panel.querySelectorAll(".summary-fact").length,
    confirmDisabled: (() => {
      const button = panel.querySelector("[data-confirm]");
      return button ? button.disabled : null;
    })(),
    resultViews: panel.querySelectorAll(".result-view").length,
    resultHeadline: (panel.querySelector(".result-headline") || {}).innerText || "",
    historyRows: panel.querySelectorAll(".history-row").length,
    teaching: qt(".teaching-empty"),
    historyDisclosure: panel.querySelectorAll("details.form-history").length,
    auditOnSurface: /\\bexecute\\b.*\\bok\\b/.test(panel.innerText || ""),
    imagePreview: panel.querySelectorAll("img.form-image-preview").length,
  };
}
"""

CONTRAST_JS = """
(selectors) => {
  const parse = (c) => {
    const m = c.match(/rgba?\\(([^)]+)\\)/);
    if (!m) return null;
    const parts = m[1].split(",").map((v) => parseFloat(v));
    return {r: parts[0], g: parts[1], b: parts[2], a: parts.length > 3 ? parts[3] : 1};
  };
  const bgOf = (el) => {
    while (el) {
      const c = parse(getComputedStyle(el).backgroundColor);
      if (c && c.a > 0.99) return c;
      el = el.parentElement;
    }
    return {r: 255, g: 255, b: 255, a: 1};
  };
  const lum = ({r, g, b}) => {
    const f = (v) => {
      v /= 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const ratio = (fg, bg) => {
    const a = lum(fg), b = lum(bg);
    return Math.round(((Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)) * 100) / 100;
  };
  const out = {};
  for (const sel of selectors) {
    const el = document.querySelector(sel);
    if (!el) { out[sel] = null; continue; }
    const cs = getComputedStyle(el);
    const fg = parse(cs.color);
    out[sel] = {ratio: fg ? ratio(fg, bgOf(el)) : null, color: cs.color,
                fontSize: cs.fontSize, text: (el.innerText || "").slice(0, 60)};
  }
  return out;
}
"""

CONTRAST_SELECTORS = [
    "h1", ".nav-row", "#gpu-strip", "body",
    "[data-decision] legend", "[data-decision] .decision-help",
    ".form-advanced > summary", ".teaching-empty", ".form-actions button",
]


def measure(page, workflow):
    data = page.evaluate(MEASURE_JS, workflow)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


def _write_measurements(label, results):
    path = OUT / label / f"{label}-measurements.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print("wrote", path)


# --- before: the problem state ---------------------------------------------

def capture_before(browser, label, theme="light"):
    """Measure the three pages as they are: field dumps and placeholder results."""
    results = []
    for workflow in PAGES:
        for vp, (width, height) in VIEWPORTS.items():
            context, page = new_page(browser, width, height, theme)
            try:
                response = page.goto(BASE + ROUTES[workflow], wait_until="domcontentloaded")
                settle(page, workflow, before=True)
                data = measure(page, workflow)
                data.update({"state": "before", "page": workflow, "viewport": vp,
                             "width": width, "height": height,
                             "httpStatus": response.status if response else None})
                shot = OUT / label / f"{label}-{workflow}-{vp}.png"
                shot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shot), full_page=True)
                data["screenshot"] = str(shot)
                results.append(data)
                print("[%s/%s/%s] status=%s overflow=%s w=%s/%s h=%s controls=%s "
                      "advanced=%s banned=%s" % (
                          label, workflow, vp, data["httpStatus"], data["overflow"],
                          data["scrollWidth"], data["clientWidth"], data["bodyHeight"],
                          data["controls"], data["advanced"], data["banned"]))
            finally:
                context.close()
    _write_measurements(label, results)


# --- after: the slice-6 pages -----------------------------------------------

def _runs_view(workflow, now):
    """A real /api/forms payload with one run, built by the real modules."""
    from dashboard import config as cfg
    from dashboard import forms, runs, settings

    if workflow == "inference":
        event = {"ts": (now - timedelta(minutes=30)).isoformat(), "action": "infer",
                 "target": "crop", "status": "ok", "rows": 3,
                 "model": "qwen3-vl-verification", "prompt_sha256": "a" * 64}
    elif workflow == "annotation":
        event = {"ts": (now - timedelta(minutes=30)).isoformat(),
                 "action": "workflow_execute", "target": "propose",
                 "workflow": "annotation", "result": "ok", "returncode": 0,
                 "argv": ["python", "scripts/annotation/propose.py",
                          "--dataset", "ds", "--frames", "20", "--out",
                          "reports/annotation/x.jsonl"]}
    else:
        event = {"ts": (now - timedelta(minutes=30)).isoformat(),
                 "action": "workflow_execute", "target": "verify_crops",
                 "workflow": "crop-verification", "result": "ok", "returncode": 0,
                 "argv": ["python", "scripts/verify_crops.py", "--limit", "5",
                          "--output", "reports/verification/v.json"],
                 "summary": {"status": "measured", "agreement_rate": 0.8,
                             "prompt_sha256": "b" * 64,
                             "source": "reports/verification/v.json",
                             "rows": [{"crop_key": "c0", "verdict": "good",
                                       "baseline_status": "good"}]}}
    built = runs.build_runs([event], now_ts=now.isoformat(), job_running=False)
    row = runs.run_row(built[0], now)
    entries = [{"row": row,
                "events": [item["raw"] for item in built[0]["events"]]}]
    artifacts = runs.collect_artifacts(built[0], file_size=lambda path: 1024)
    return forms.page_view(workflow, settings.get_settings(workflow),
                           settings.defaults(workflow), entries=entries,
                           artifacts=artifacts, class_choices=cfg.CLASSES)


def _preview_payload(workflow):
    """A preview payload shaped exactly like the endpoint's, built purely."""
    from dashboard import forms

    if workflow == "annotation":
        action = "propose"
        argv = [sys.executable, "scripts/annotation/propose.py", "--dataset", "ds",
                "--frames", "20", "--workers", "10", "--size", "1024",
                "--overlap", "0.2", "--upscale", "2", "--resample", "NEAREST",
                "--max-tokens", "8192", "--discriminators", "sharpened",
                "--box-rule", "whole", "--expand", "0.0", "--out",
                "reports/annotation/raw_propose_dashboard.jsonl"]
        checks = {"classes": ["telehandler", "concrete_mixer_truck"],
                  "allowed_gpus": ["1", "2"], "maxlen_frame": 65536}
    elif workflow == "crop-verification":
        action = "verify_crops"
        argv = [sys.executable, "scripts/verify_crops.py",
                "--annotations", "reports/annotation/telehandler/annotations.json",
                "--crops-dir", "reports/annotation/telehandler/staged",
                "--vllm-url", "http://192.168.55.23:9013/v1",
                "--model", "qwen3-vl-verification", "--classes", "telehandler",
                "--output", "reports/annotation/verification/verifications.json"]
        checks = {"classes": ["telehandler", "concrete_mixer_truck"],
                  "vllm_urls": ["http://192.168.55.23:9013/v1"],
                  "prompt_modes": ["strict", "lenient", "file"]}
    else:
        raise ValueError("inference has its own preview shape")
    payload = {"action": action, "workflow": workflow,
               "ts": "2026-12-10T10:00:00+00:00", "argv": argv, "options": {},
               "checks": checks, "answer_file": None, "preview_sha256": "a" * 64}
    payload["summary"] = forms.preview_summary(workflow, payload)
    return payload


def _execute_payload(workflow):
    from dashboard import forms

    if workflow == "annotation":
        record = {"action": "workflow_execute", "target": "propose",
                  "workflow": "annotation", "result": "ok", "returncode": 0,
                  "argv": _preview_payload("annotation")["argv"],
                  "stdout": "frames=20\nprompt_sha256=" + "b" * 64 +
                            "  discriminators_sha256=" + "c" * 64 + "\n",
                  "stderr": ""}
        return {**record, "view": forms.result_view("annotation", record)}
    if workflow == "crop-verification":
        record = {"action": "workflow_execute", "target": "verify_crops",
                  "workflow": "crop-verification", "result": "ok", "returncode": 0,
                  "argv": _preview_payload("crop-verification")["argv"],
                  "stdout": "prompt_sha256: " + "b" * 64,
                  "stderr": "",
                  "summary": {"status": "measured", "agreement_rate": 0.8,
                              "prompt_sha256": "b" * 64,
                              "source": "reports/annotation/verification/verifications.json",
                              "rows": [
                                  {"crop_key": "c0", "verdict": "good",
                                   "predicted_class": "telehandler",
                                   "confidence": 0.91, "baseline_status": "good"},
                                  {"crop_key": "c1", "verdict": "bad",
                                   "predicted_class": "telehandler",
                                   "confidence": None, "baseline_status": "good"}]}}
        return {**record, "view": forms.result_view("crop-verification", record)}
    from dashboard import forms as forms_mod
    response = {"status": "ok", "warning": None,
                "rows": [{"validity": "good", "predicted_class": "telehandler",
                          "confidence": 0.9, "reason": "valid machine",
                          "status": "measured", "model": "qwen3-vl-verification",
                          "prompt_sha256": "d" * 64}]}
    return {**response, "view": forms_mod.inference_result_view("crop", response)}


def _fulfill(route, payload, posts=None, status=200):
    if posts is not None:
        posts.append({"url": route.request.url,
                      "body": json.loads(route.request.post_data or "{}")})
    route.fulfill(status=status, content_type="application/json",
                  body=json.dumps(payload))


VISIBLE_COUNT_JS = """
(sel) => [...document.querySelectorAll(sel)].filter((el) => {
  if (!el || el.hidden) return false;
  const style = getComputedStyle(el);
  if (style.display === "none" || style.visibility === "hidden") return false;
  const rect = el.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}).length
"""


def _visible_count(locator):
    return sum(1 for index in range(locator.count())
               if locator.nth(index).is_visible())


def _open_advanced(page):
    summary = page.locator("details.form-advanced:visible > summary").first
    advanced = page.locator(".form-advanced input, .form-advanced select, "
                            ".form-advanced textarea")
    before = _visible_count(advanced)
    summary.click()
    page.wait_for_timeout(150)
    opened = _visible_count(page.locator("details.form-advanced[open]"))
    after = _visible_count(advanced)
    numerics = _visible_count(page.locator(
        ".form-advanced [data-kind='int'], .form-advanced [data-kind='float']"))
    units = _visible_count(page.locator(".form-advanced .field-unit"))
    summary.click()
    return before, opened, after, numerics, units


def assert_after_page(workflow, data):
    problems = []
    if data["overflow"]:
        problems.append("horizontal overflow %s > %s"
                        % (data["scrollWidth"], data["clientWidth"]))
    for key, value in data["banned"].items():
        if value:
            problems.append("banned string %s=%r" % (key, value))
    for sel, value in data["contrast"].items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append("contrast %s = %s < 4.5" % (sel, value["ratio"]))
    if not (1 <= data["decisions"] <= 3):
        problems.append("expected 1-3 visible decisions, got %s" % data["decisions"])
    if data["decisionHelps"] != data["decisions"]:
        problems.append("a decision has no help line: %s/%s"
                        % (data["decisionHelps"], data["decisions"]))
    if data["advanced"] < 1:
        problems.append("no Advanced disclosure")
    if data["advancedOpen"]:
        problems.append("Advanced is open by default")
    if data["defaults"] < 1:
        problems.append("no default is shown")
    if data["numericFields"] and data["units"] < data["numericFields"]:
        problems.append("a numeric field has no unit: %s/%s"
                        % (data["units"], data["numericFields"]))
    if data["fieldHelps"] < 1:
        problems.append("no field help")
    if not data["teaching"]:
        problems.append("the result panel has no teaching empty state")
    if data["consoleErrors"]:
        problems.append("console errors: %r" % data["consoleErrors"][:3])
    if workflow == "annotation" and "AUDIT TAIL" in data["panelText"].upper():
        problems.append("the raw audit tail is still on the surface")
    assert not problems, "%s/%s: %s" % (workflow, data["viewport"], "; ".join(problems))


def _watch_errors(page):
    errors = []
    page.on("console", lambda msg: errors.append(msg.text)
            if msg.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    return errors


def _assert_no_errors(errors, where):
    assert not errors, "%s: console errors %r" % (where, errors[:3])


def check_preview_confirm(browser, workflow, label, shot_dir):
    """Preview -> confirm through the real DOM, every POST mocked."""
    context, page = new_page(browser, 1905, 945)
    errors = _watch_errors(page)
    try:
        page.goto(BASE + ROUTES[workflow], wait_until="domcontentloaded")
        settle(page, workflow)
        target = "crop" if workflow == "inference" else None
        scope = ("#panel-crop" if target else
                 {"annotation": "#run-panel",
                  "crop-verification": "#crop-verification-panel"}[workflow])
        posts = []
        if workflow == "inference":
            options = {"image": "Datasets/telehandler/frame_1.jpg",
                       "classes": ["telehandler"], "prompt_mode": "strict",
                       "model": "qwen3-vl-verification", "max_tokens": 512,
                       "vllm_url": "http://server/v1"}
            from dashboard import forms
            summary = forms.inference_summary(
                "crop", options, "PROMPT TEXT", "e" * 64, None,
                mounts=[{"url": "/Datasets", "root": "Datasets"}],
                image_exists=True)
            # The preview URL is the existing static mount: serve a real image
            # there so the page loads one and logs no error.
            from io import BytesIO
            from PIL import Image
            buffer = BytesIO()
            Image.new("RGB", (1, 1), "white").save(buffer, "JPEG")
            page.route("**/Datasets/**", lambda route: route.fulfill(
                status=200, content_type="image/jpeg", body=buffer.getvalue()))
            page.route("**/api/infer/crop/preview",
                       lambda route: _fulfill(route, summary, posts))
            page.route("**/api/infer/crop",
                       lambda route: _fulfill(route, _execute_payload("inference"),
                                              posts))
        else:
            page.route(f"**/api/workflows/{workflow}/preview",
                       lambda route: _fulfill(route, _preview_payload(workflow),
                                              posts))
            page.route(f"**/api/workflows/{workflow}/execute",
                       lambda route: _fulfill(route, _execute_payload(workflow),
                                              posts))

        confirm = page.locator(scope).locator("[data-confirm]").first
        assert confirm.is_disabled(), "confirm must stay disabled before a preview"
        page.locator(scope).locator("[data-preview]").first.click()
        page.wait_for_selector(scope + " .preview-summary", timeout=15000)
        headline = page.inner_text(scope + " .summary-headline")
        assert headline, "the what-will-run headline is empty"
        facts = page.locator(scope + " .summary-facts .summary-fact").count()
        assert facts >= 2, facts
        assert not confirm.is_disabled(), "confirm did not unlock after the preview"
        if workflow == "inference":
            image = page.locator(scope + " img.form-image-preview")
            assert image.count() == 1
            assert image.get_attribute("src") == "/Datasets/telehandler/frame_1.jpg"
            assert page.locator(scope + " .summary-prompt").count() == 1
        else:
            assert page.locator(scope + " .summary-details").count() == 1

        confirm.click()
        page.wait_for_selector(scope + " .result-view", timeout=15000)
        result_headline = page.inner_text(scope + " .result-headline")
        assert result_headline, "the fresh result has no headline"
        assert len(posts) == 2, posts

        if workflow == "inference":
            assert posts[0]["url"].endswith("/api/infer/crop/preview")
            assert posts[0]["body"]["options"]["classes"] == ["telehandler"]
            assert posts[1]["url"].endswith("/api/infer/crop")
            assert posts[1]["body"]["confirm"] is True
        else:
            assert posts[0]["body"]["action"] == (
                "propose" if workflow == "annotation" else "verify_crops")
            assert posts[1]["body"]["preview"]["preview_sha256"] == "a" * 64
            assert posts[1]["body"]["confirm"] is True
        page.screenshot(path=str(shot_dir / f"{label}-state-{workflow}-run-desktop.png"),
                        full_page=True)
        _assert_no_errors(errors, f"{label}/{workflow}/preview-confirm")
        print("[%s] %s preview->confirm OK: %r, %d facts"
              % (label, workflow, headline[:60], facts))
    finally:
        context.close()


def check_error_retry(browser, workflow, label):
    context, page = new_page(browser, 1905, 945)
    errors = _watch_errors(page)
    try:
        page.route(f"**/api/forms/{workflow}", lambda route: route.abort())
        page.goto(BASE + ROUTES[workflow], wait_until="domcontentloaded")
        page.wait_for_selector(".form-error [data-retry]", timeout=15000)
        page.unroute(f"**/api/forms/{workflow}")
        # The aborted request was induced; only the recovered page must be clean.
        errors.clear()
        page.click("[data-retry]")
        page.wait_for_selector("[data-field]", timeout=15000)
        assert page.locator(".form-error").count() == 0
        _assert_no_errors(errors, f"{label}/{workflow}/error-retry")
        print("[%s] %s error/retry OK: failure teaches, Retry recovers from the "
              "real server" % (label, workflow))
    finally:
        context.close()


def check_history(browser, workflow, label, now, shot_dir):
    """The history disclosure / clickable rows over a real forms payload."""
    context, page = new_page(browser, 1905, 945)
    errors = _watch_errors(page)
    try:
        payload = _runs_view(workflow, now)
        page.route(f"**/api/forms/{workflow}",
                   lambda route: _fulfill(route, payload))
        page.goto(BASE + ROUTES[workflow], wait_until="domcontentloaded")
        settle(page, workflow)
        if workflow == "annotation":
            details = page.locator("details.form-history")
            assert details.count() == 1
            assert details.first.get_attribute("open") is None
            page.click("details.form-history > summary")
            page.wait_for_selector(".history-row")
            assert "AN-" in page.inner_text(".history-row")
            page.screenshot(path=str(shot_dir / f"{label}-state-history-{workflow}-desktop.png"),
                            full_page=True)
        elif workflow == "inference":
            page.click("details.form-history > summary")
            page.wait_for_selector(".history-row")
            toggle = page.locator("[data-history-toggle]").first
            assert toggle.get_attribute("aria-expanded") == "false"
            toggle.click()
            assert toggle.get_attribute("aria-expanded") == "true"
            detail = page.locator(".history-detail").first
            assert detail.is_visible()
            assert "model" in detail.inner_text().lower()
            page.screenshot(path=str(shot_dir / f"{label}-state-history-{workflow}-desktop.png"),
                            full_page=True)
        else:
            # Crop verification's history disclosure exists once a run exists.
            page.wait_for_selector("details.form-history:not([hidden])")
            page.click("details.form-history > summary")
            page.wait_for_selector(".history-row")
        _assert_no_errors(errors, f"{label}/{workflow}/history")
        print("[%s] %s history OK" % (label, workflow))
    finally:
        context.close()


def capture_after(browser, label, expect, theme):
    results = []
    now = datetime.now(timezone.utc).replace(microsecond=0)
    for workflow in PAGES:
        for vp, (width, height) in VIEWPORTS.items():
            context, page = new_page(browser, width, height, theme)
            errors = []
            page.on("console", lambda msg: errors.append(msg.text)
                    if msg.type == "error" else None)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            try:
                response = page.goto(BASE + ROUTES[workflow],
                                     wait_until="domcontentloaded")
                settle(page, workflow)
                data = measure(page, workflow)
                data["consoleErrors"] = errors
                before, opened, after, numerics, units = _open_advanced(page)
                data["advancedControlsBefore"] = before
                data["advancedOpenCount"] = opened
                data["advancedControlsAfter"] = after
                data["advancedNumericFields"] = numerics
                data["advancedUnits"] = units
                data.update({"state": "after", "page": workflow, "viewport": vp,
                             "width": width, "height": height,
                             "httpStatus": response.status if response else None})
                shot = OUT / label / f"{label}-{workflow}-{vp}.png"
                shot.parent.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=str(shot), full_page=True)
                data["screenshot"] = str(shot)
                results.append(data)
                print("[%s/%s/%s] status=%s overflow=%s w=%s/%s h=%s decisions=%s "
                      "advanced=%s(before-open) defaults=%s units=%s/%s teaching=%s "
                      "banned=%s" % (
                          label, workflow, vp, data["httpStatus"], data["overflow"],
                          data["scrollWidth"], data["clientWidth"], data["bodyHeight"],
                          data["decisions"], data["advancedOpen"],
                          data["defaults"], data["units"], data["numericFields"],
                          len(data["teaching"]), data["banned"]))
                if expect:
                    assert_after_page(workflow, data)
                    assert before == 0, "Advanced controls were visible while closed"
                    assert opened == 1, "Advanced did not open"
                    assert after > 0, "Advanced holds no controls"
                    assert numerics > 0, "Advanced holds no numeric field"
                    assert units == numerics, (
                        "an Advanced numeric field has no unit: %s/%s"
                        % (units, numerics))
            finally:
                context.close()
    if expect:
        shot_dir = OUT / label
        shot_dir.mkdir(parents=True, exist_ok=True)
        for workflow in PAGES:
            check_preview_confirm(browser, workflow, label, shot_dir)
            check_error_retry(browser, workflow, label)
            check_history(browser, workflow, label, now, shot_dir)
    _write_measurements(label, results)


def run_after(browser, label, expect, theme):
    capture_after(browser, label, expect, theme)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-slice6", action="store_true",
                        help="assert the slice-6 acceptance gates")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    if str(REPO) not in sys.path:
        sys.path.insert(0, str(REPO))
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            if args.label == "before" and not args.expect_slice6:
                capture_before(browser, args.label, args.theme)
            else:
                run_after(browser, args.label, args.expect_slice6, args.theme)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
