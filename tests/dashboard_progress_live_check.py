"""Live progress (/progress) browser evidence: screenshots + DOM measurements.

Read-only against the dashboard running on this session's port:

    python tests/dashboard_progress_live_check.py --label after \
        --expect-live-progress --base http://127.0.0.1:8124

It never clicks a dashboard action that writes server data (selecting a run is a
read-only GET). Controlled states are fulfilled in the browser only by routing
/api/progress/runs to a payload the real dashboard module built from fixtures;
the server and its files are untouched.

Writes reports/figures/dashboard-live-progress/<label>/:
  * <label>-progress-<viewport>.png      screenshots at 1905x945 and 760x900
  * <label>-state-<name>-desktop.png     controlled-state screenshots
  * <label>-measurements.json           overflow, page height, banned strings,
                                       element counts and contrast ratios

--expect-live-progress turns the measurements into assertions: the Now-running
block with a real status and bar (determinate when done/total is recorded,
indeterminate - never 0% - when it is not), model/task/elapsed/ETA text, every
concurrent run listed with its own state, unmistakable staleness, GPU count /
VRAM / RAM / throughput facts from the run's own hardware.jsonl, explicit
"not recorded" reasons, and a malformed progress file degrading to an Unknown
entry instead of a page error. Both viewports: no horizontal overflow, zero
banned strings, key-text contrast >= 4.5:1.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8124"
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}
REPO = Path(__file__).resolve().parent.parent
OUT = REPO / "reports" / "figures" / "dashboard-live-progress"

_CANDIDATES = (
    # The task's installed build first: the chrlauncher path in the global
    # environment is stale on this machine.
    r"D:\software\Installed\Util\ungoogled-chromium_155.0.8059.79-1.1_windows_x64\chrome.exe",
    os.environ.get("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH"),
    os.environ.get("CHROME_EXECUTABLE_PATH"),
    os.environ.get("CHROME_PATH"),
)
CHROME = next((p for p in _CANDIDATES if p and Path(p).is_file()), None)

BANNED = ("not_measured", "NaN", "undefined")
# Real ids in this checkout's configured roots: the active attempt and the last
# run whose artifacts were fetched.
ACTIVE_RUN = "excavator-20261212-gate-v1-muja-g2-r10"
RECORDED_RUN = "excavator-20261212-gate-v1-muja-g2-r8"


def new_page(browser, width, height, theme="light"):
    context = browser.new_context(viewport={"width": width, "height": height})
    context.add_init_script(f"localStorage.setItem('ls-theme', '{theme}');")
    page = context.new_page()
    page.set_default_timeout(30000)
    page.set_default_navigation_timeout(60000)
    page.route("**/favicon.ico", lambda route: route.fulfill(status=204))
    return context, page


def settle(page):
    page.wait_for_selector(".rail .nav-row", timeout=30000)
    page.wait_for_selector("#gpu-strip .gpu-strip-host, #gpu-strip .gpu-strip-empty",
                           timeout=30000)
    page.wait_for_selector("#progress-now .now-card", timeout=30000)
    page.wait_for_selector("#progress-runs .run-choice", state="attached", timeout=30000)
    page.wait_for_timeout(600)


MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = document.body.innerText || "";
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  const count = (s) => document.querySelectorAll(s).length;
  const bar = (el) => {
    if (!el) return null;
    return {
      indeterminate: el.getAttribute("data-indeterminate"),
      now: el.getAttribute("aria-valuenow"),
      label: el.getAttribute("aria-label") || "",
      fill: ((el.querySelector(".live-bar-fill") || {}).style || {}).width || "",
    };
  };
  const nowCards = [...document.querySelectorAll("#progress-now .now-card")];
  return {
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    bodyHeight: document.body.scrollHeight,
    banned: {
      null: nullWords,
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
    },
    now: {
      headline: (document.querySelector("#progress-now .now-state") || {}).innerText || "",
      question: (document.querySelector("#progress-now .now-question") || {}).innerText || "",
      cards: nowCards.length,
      active: nowCards.filter((c) => c.getAttribute("data-active") === "true").length,
      cardTexts: nowCards.map((c) => c.innerText.slice(0, 900)),
      statuses: nowCards.map((c) =>
        ((c.querySelector(".run-status") || {}).innerText || "").trim()),
      tasks: nowCards.map((c) =>
        ((c.querySelector(".now-title") || {}).innerText || "").trim()),
      metas: nowCards.map((c) =>
        [...c.querySelectorAll(".now-meta span")].map((s) => s.innerText.trim())),
      bars: nowCards.map((c) => bar(c.querySelector(".live-bar"))),
    },
    runs: {
      choices: count("#progress-runs .run-choice"),
      pressed: [...document.querySelectorAll("#progress-runs .run-choice[aria-pressed='true']")]
        .map((b) => b.getAttribute("data-run")),
      withBar: count("#progress-runs .run-choice .run-choice-bar"),
      summary: (document.querySelector("#progress-runs summary") || {}).innerText || "",
      statuses: [...document.querySelectorAll("#progress-runs .run-status")]
        .map((s) => (s.textContent || "").trim()),
    },
    facts: {
      title: (document.querySelector("#progress-facts .facts-title") || {}).innerText || "",
      caption: (document.querySelector("#progress-facts .chart-caption") || {}).innerText || "",
      keys: [...document.querySelectorAll("#progress-facts .progress-fact .k")]
        .map((k) => k.innerText.trim()),
      values: [...document.querySelectorAll("#progress-facts .progress-fact .v")]
        .map((v) => v.innerText.trim()),
      missing: count("#progress-facts .progress-missing"),
      bar: bar(document.querySelector("#progress-facts .live-bar")),
      meta: [...document.querySelectorAll("#progress-facts .now-meta span")]
        .map((s) => s.innerText.trim()),
      detail: (document.querySelector("#progress-facts .now-detail") || {}).innerText || "",
    },
    banner: {
      state: (document.querySelector("#progress-freshness .progress-banner") || {})
        .getAttribute ? (document.querySelector("#progress-freshness .progress-banner") || {})
        .getAttribute("data-state") : null,
      text: (document.querySelector("#progress-freshness .progress-banner") || {})
        .innerText || "",
    },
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

CONTRAST_SELECTORS = ["h1", ".nav-row", ".now-title", ".now-meta span",
                      ".live-bar-text", ".progress-fact .v", ".run-choice-meta"]


def measure(page):
    data = page.evaluate(MEASURE_JS)
    data["contrast"] = page.evaluate(CONTRAST_JS, CONTRAST_SELECTORS)
    return data


def click_run(page, needle):
    selector = f"#progress-runs .run-choice[data-run*='{needle}']"
    page.wait_for_selector(selector, state="attached")
    # The selector is a disclosure: a user opens it before choosing a run.
    page.evaluate("() => { const d = document.querySelector('.progress-runs-details');"
                  " if (d) d.open = true; }")
    page.click(selector)
    page.wait_for_function(
        """(sel) => {
            const b = document.querySelector(sel);
            return b && b.getAttribute("aria-pressed") === "true";
        }""", arg=selector)
    page.wait_for_timeout(300)


def assert_common(data, where):
    problems = []
    if data["overflow"]:
        problems.append(f"horizontal overflow {data['scrollWidth']} > {data['clientWidth']}")
    for key, value in data["banned"].items():
        if value:
            problems.append(f"banned string {key}={value!r}")
    for sel, value in data["contrast"].items():
        if value and value["ratio"] is not None and value["ratio"] < 4.5:
            problems.append(f"contrast {sel} = {value['ratio']} < 4.5")
    assert not problems, f"{where}: " + "; ".join(problems)


def assert_hero(data, where):
    now = data["now"]
    assert now["cards"] >= 1, f"{where}: no Now-running card"
    assert now["active"] >= 1, f"{where}: no active run card"
    assert "running now" in now["headline"].lower(), now["headline"]
    assert any("classifier comparison" in task.lower() for task in now["tasks"]), now["tasks"]
    assert "running" in [s.lower() for s in now["statuses"]], now["statuses"]
    # A bar is always present; it is determinate only with a real done/total.
    assert all(bar is not None for bar in now["bars"]), now["bars"]
    determinate = [bar for bar in now["bars"] if bar["indeterminate"] == "false"]
    indeterminate = [bar for bar in now["bars"] if bar["indeterminate"] == "true"]
    assert determinate or indeterminate, now["bars"]
    for bar in determinate:
        assert bar["now"] is not None and bar["fill"].endswith("%"), bar
    for bar in indeterminate:
        assert bar["now"] is None, bar  # never a fake 0%
    first = now["metas"][0]
    assert len(first) >= 4 and all(first), first
    print(f"[{where}] hero OK: {now['headline']!r}, statuses {now['statuses']}, "
          f"bars {[(b['indeterminate'], b['now']) for b in now['bars']]}")


def assert_runs(data, where):
    runs = data["runs"]
    assert runs["choices"] >= 3, runs
    assert len(runs["pressed"]) == 1, runs
    assert "run is active now" in runs["summary"], runs["summary"]
    assert runs["withBar"] >= 1, runs
    assert "running" in [s.lower() for s in runs["statuses"]], runs["statuses"]
    print(f"[{where}] runs OK: {runs['choices']} listed, "
          f"{runs['withBar']} with bars, summary {runs['summary']!r}")


REQUESTED_KEYS = ["Elapsed runtime", "Estimated finish", "Throughput", "Epoch",
                  "GPUs in use", "VRAM used", "RAM used"]


def assert_recorded_facts(page, data, where):
    """The last fetched run: a full determinate bar and real hardware facts."""
    assert data["facts"]["title"].startswith("Run facts"), data["facts"]["title"]
    assert "Classifier comparison" in data["facts"]["title"], data["facts"]["title"]
    assert data["facts"]["bar"]["indeterminate"] == "false", data["facts"]["bar"]
    assert data["facts"]["bar"]["now"] == "100", data["facts"]["bar"]
    assert ([key.lower() for key in data["facts"]["keys"]]
            == [key.lower() for key in REQUESTED_KEYS]), data["facts"]["keys"]
    values = " | ".join(data["facts"]["values"])
    for needle in ("cards in use", "GiB used", "GB of", "img/s", "8 of 8"):
        assert needle in values, (needle, values)
    # Six real values; the ETA is the one honest reason (the run is finished).
    assert data["facts"]["missing"] == 1, data["facts"]["values"]
    assert "No ETA" in values, values
    assert "complete" in data["facts"]["caption"].lower(), data["facts"]["caption"]
    print(f"[{where}] recorded run OK: 100% bar, GPU/VRAM/RAM/throughput facts real")


def assert_active_facts(page, data, where):
    """The active run: indeterminate bar, elapsed, and named missing facts."""
    assert data["facts"]["bar"]["indeterminate"] == "true", data["facts"]["bar"]
    assert data["facts"]["bar"]["now"] is None, data["facts"]["bar"]
    values = " | ".join(data["facts"]["values"])
    assert "No progress file is published yet." in values, values
    assert "Elapsed" in " ".join(data["facts"]["meta"]), data["facts"]["meta"]
    assert "ETA not computable" in " ".join(data["facts"]["meta"]), data["facts"]["meta"]
    assert data["facts"]["missing"] >= 3, data["facts"]["values"]
    print(f"[{where}] active run OK: indeterminate bar, elapsed, named missing facts")


def assert_annotation_facts(data, where):
    assert data["facts"]["title"].startswith("Run facts · Annotation"), data["facts"]["title"]
    assert data["facts"]["bar"]["now"] == "45", data["facts"]["bar"]
    assert data["banner"]["state"] == "stale", data["banner"]
    assert "STALE" in data["banner"]["text"], data["banner"]["text"]
    print(f"[{where}] annotation OK: 45% bar, stale banner unmistakable")


def capture_real(browser, label, expect, results, theme="light"):
    for vp, (width, height) in VIEWPORTS.items():
        context, page = new_page(browser, width, height, theme)
        try:
            page.goto(BASE + "/progress", wait_until="domcontentloaded")
            settle(page)
            data = measure(page)
            shot = OUT / label / f"{label}-progress-{vp}.png"
            shot.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shot), full_page=True)
            data.update({"state": "real", "viewport": vp, "width": width,
                         "height": height, "screenshot": str(shot)})
            results.append(data)
            print("[%s/%s] real overflow=%s w=%s/%s h=%s banned=%s"
                  % (label, vp, data["overflow"], data["scrollWidth"],
                     data["clientWidth"], data["bodyHeight"], data["banned"]))
            if not expect:
                continue
            where = f"{label}/{vp}/real"
            assert_common(data, where)
            assert_hero(data, where)
            assert_runs(data, where)
            click_run(page, RECORDED_RUN)
            assert_recorded_facts(page, measure(page), f"{where}/recorded")
            click_run(page, ACTIVE_RUN)
            assert_active_facts(page, measure(page), f"{where}/active")
            click_run(page, "annotation")
            assert_annotation_facts(measure(page), f"{where}/annotation")
        finally:
            context.close()


def controlled_view(requested=None):
    """A real server-built view over fixture attempts: fresh, in flight, broken.

    dashboard/progress.py builds the payload exactly as it does from real files;
    only this browser request is routed, so the real server is untouched. The
    requested run id is honoured like the real endpoint's ?run= so selecting an
    entry in the controlled page behaves exactly as it does live.
    """
    sys.path.insert(0, str(REPO))  # tests/ must not shadow the package
    from dashboard import progress as progress_mod
    from dashboard import state

    now = datetime.now(timezone.utc)
    now_iso = now.isoformat()
    started = (now - timedelta(hours=3)).isoformat()
    fresh = {
        "class": "excavator", "run_id": "r-fresh", "mtime": now.timestamp(),
        "sampler": {"remote_pid": 1, "transport_pid": 2}, "release": None,
        "hardware": [],
        "progress": {
            "class": "excavator", "run_id": "r-fresh", "status": "running",
            "started_at": started, "updated_at": now_iso,
            "current_epoch": 4, "epochs_total": 8,
            "seeds_completed": 1, "seeds_total": 3,
            "current_model": "siglip2_b16", "current_seed": 7, "stage": "train",
            "current_metrics": {"throughput_img_s": 294.0},
        },
    }
    in_flight = {
        "class": "excavator", "run_id": "r-inflight", "mtime": now.timestamp(),
        "sampler": {"remote_pid": 3, "transport_pid": 4}, "release": None,
        "hardware": [], "progress": None,
    }
    malformed = {
        "class": "excavator", "run_id": "r-half", "mtime": now.timestamp(),
        "sampler": None, "release": None, "hardware": [],
        "progress": {"status": "failed", "malformed": True,
                     "errors": ["malformed or still being written"]},
    }
    annotation = state.progress_from_file()
    return progress_mod.build_runs_view(
        annotation, classifier_runs=[fresh, in_flight, malformed],
        now_ts=now_iso, requested=requested)


def _requested_run(url):
    from urllib.parse import parse_qs, urlparse
    values = parse_qs(urlparse(url).query).get("run")
    return values[0] if values else None


def check_controlled(browser, label, results):
    context, page = new_page(browser, 1905, 945)
    try:
        page.route("**/api/progress/runs*", lambda route, *a: route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps(controlled_view(_requested_run(route.request.url)))))
        page.route("**/api/stream", lambda route, *a: route.abort())
        page.goto(BASE + "/progress", wait_until="domcontentloaded")
        settle(page)
        data = measure(page)
        shot = OUT / label / f"{label}-state-concurrent-desktop.png"
        shot.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot), full_page=True)
        data.update({"state": "controlled-concurrent", "viewport": "desktop",
                     "screenshot": str(shot)})
        results.append(data)
        where = f"{label}/controlled"
        assert_common(data, where)
        now = data["now"]
        assert now["active"] == 2, now["active"]
        assert now["headline"].lower() == "2 runs are running now", now["headline"]
        determinate = [b for b in now["bars"] if b["indeterminate"] == "false"]
        indeterminate = [b for b in now["bars"] if b["indeterminate"] == "true"]
        assert determinate and determinate[0]["now"] == "50", now["bars"]
        assert indeterminate, now["bars"]
        assert "12 of 24 epoch steps" in " ".join(now["cardTexts"]), now["cardTexts"]
        assert "Progress not published yet" in " ".join(now["cardTexts"]), now["cardTexts"]
        click_run(page, "r-half")
        broken = measure(page)
        assert broken["facts"]["caption"].find("Unknown") >= 0, broken["facts"]["caption"]
        assert "malformed or still being written" in broken["facts"]["detail"], broken["facts"]
        print(f"[{where}] controlled OK: 2 active runs, 50% determinate + indeterminate, "
              f"malformed file -> Unknown with its reason")
    finally:
        context.close()


def main():
    global BASE
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|...")
    parser.add_argument("--expect-live-progress", action="store_true",
                        help="assert the live-progress acceptance gates")
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    BASE = args.base.rstrip("/")
    if not CHROME:
        raise RuntimeError("No existing Chromium executable in " + repr(_CANDIDATES))
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path=CHROME)
        try:
            results = []
            capture_real(browser, args.label, args.expect_live_progress, results,
                         args.theme)
            if args.expect_live_progress:
                check_controlled(browser, args.label, results)
            path = OUT / args.label / f"{args.label}-measurements.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(results, indent=1), encoding="utf-8")
            print("wrote", path)
        finally:
            browser.close()


if __name__ == "__main__":
    sys.exit(main())
