"""Dashboard walkthrough: screenshots + DOM measurements for every route.

Evidence tool for the UX redesign slices (docs/dashboard-ux-review.md). It is
read-only: it navigates, measures and screenshots; it never clicks an action
button. The app must already be running on 8123.

Usage:
    python tests/dashboard_ux_walkthrough.py --label before
    python tests/dashboard_ux_walkthrough.py --label after

Writes .scratch/dashboard-ux/<label>/measurements.json and one screenshot per
route and viewport width under .scratch/dashboard-ux/<label>/shots/.
"""

import argparse
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8123"
ROUTES = [
    "/", "/progress", "/crop-verification", "/annotation", "/inference",
    "/classifier/results", "/classifier/analysis", "/export", "/compute",
    "/logs", "/controls",
]
VIEWPORTS = {"desktop": (1905, 945), "narrow": (760, 900)}

# Strings that mean an internal value leaked into the UI (brief §5.1). `null`
# is matched as a standalone word so "nullish" prose is not a false positive.
BANNED = ["not_measured", "NaN", "undefined"]

MEASURE_JS = """
() => {
  const doc = document.documentElement;
  const text = (document.body.innerText || "");
  const strip = document.getElementById("gpu-strip");
  const widget = document.getElementById("compute-widget");
  const navItems = [...document.querySelectorAll(".rail .nav-row")];
  const box = (el) => el ? el.getBoundingClientRect() : null;
  const rect = (el) => {
    const b = box(el);
    return b ? {x: b.x, y: b.y, width: b.width, height: b.height} : null;
  };
  // Standalone `null` word in visible text (never in a code sample context).
  const nullWords = (text.match(/(?:^|[^\\w-])null(?:$|[^\\w-])/gi) || []).length;
  return {
    title: document.title,
    page: document.body.dataset.page || null,
    scrollWidth: doc.scrollWidth,
    clientWidth: doc.clientWidth,
    overflow: doc.scrollWidth > doc.clientWidth + 1,
    bodyHeight: document.body.scrollHeight,
    banned: {
      not_measured: text.includes("not_measured"),
      NaN: text.includes("NaN"),
      undefined: text.includes("undefined"),
      nullWord: nullWords,
    },
    strip: strip ? {rect: rect(strip), text: strip.innerText} : null,
    computeWidget: widget ? {rect: rect(widget)} : null,
    nav: {
      count: navItems.length,
      labels: navItems.map((a) => a.innerText.trim()),
      numbered: navItems.filter((a) => /^\\d{2}\\s/.test(a.innerText.trim())).length,
      active: navItems.filter((a) => a.getAttribute("aria-current") === "page")
        .map((a) => a.innerText.trim()),
    },
  };
}
"""

# WCAG relative-luminance contrast for representative text elements: body copy,
# nav links, the GPU strip, and the page title. Returns ratio per selector.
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
    const bg = bgOf(el);
    out[sel] = {ratio: fg ? ratio(fg, bg) : null, color: cs.color,
                fontSize: cs.fontSize, text: (el.innerText || "").slice(0, 60)};
  }
  return out;
}
"""

CONTRAST_SELECTORS = ["h1", ".nav-row", ".nav-group", "#gpu-strip", "body"]

CONSOLE_IGNORE = ("favicon.ico",)


def slug(route):
    return "root" if route == "/" else route.strip("/").replace("/", "-")


def walk(label, theme):
    out_dir = Path(__file__).resolve().parent.parent / ".scratch" / "dashboard-ux" / label
    shots = out_dir / "shots"
    shots.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        try:
            for vp_name, (width, height) in VIEWPORTS.items():
                context = browser.new_context(viewport={"width": width, "height": height})
                context.add_init_script(
                    f"localStorage.setItem('ls-theme', '{theme}');")
                for route in ROUTES:
                    page = context.new_page()
                    page.set_default_timeout(30000)
                    page.set_default_navigation_timeout(60000)
                    console = []
                    page.on("console", lambda msg: console.append(
                        {"type": msg.type, "text": msg.text[:500]}))
                    page.on("pageerror", lambda err: console.append(
                        {"type": "pageerror", "text": str(err)[:500]}))
                    page.route("**/favicon.ico", lambda r: r.fulfill(status=204))
                    url = BASE + route
                    page.goto(url, wait_until="domcontentloaded")
                    # The shell renders synchronously; page modules fill their
                    # panel asynchronously. Settle briefly, then measure.
                    page.wait_for_function(
                        "() => { const p = document.querySelector('#page-panels .pending');"
                        " return !p || !/Loading/i.test(p.innerText); }",
                        timeout=30000,
                    )
                    # The nav and the strip fill from async fetches; measure the
                    # settled page, never the skeleton.
                    page.wait_for_selector(".rail .nav-row", timeout=30000)
                    page.wait_for_timeout(1200)
                    measured = page.evaluate(MEASURE_JS)
                    measured["contrast"] = page.evaluate(
                        CONTRAST_JS, CONTRAST_SELECTORS)
                    shot = shots / f"{slug(route)}-{vp_name}.png"
                    page.screenshot(path=str(shot), full_page=True)
                    errors = [c for c in console if c["type"] in ("error", "pageerror")
                              and not any(s in c["text"] for s in CONSOLE_IGNORE)]
                    results.append({
                        "route": route, "viewport": vp_name, "width": width,
                        "height": height, "screenshot": str(shot),
                        "consoleErrors": errors, **measured,
                    })
                    print(f"[{label}/{theme}/{vp_name}] {route} "
                          f"overflow={measured['overflow']} "
                          f"w={measured['scrollWidth']}/{measured['clientWidth']} "
                          f"strip={'yes' if measured['strip'] else 'no'} "
                          f"widget={'yes' if measured['computeWidget'] else 'no'} "
                          f"nav={measured['nav']['count']} "
                          f"errors={len(errors)}")
                    page.close()
                context.close()
        finally:
            browser.close()
    path = out_dir / f"measurements-{theme}.json"
    path.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print("wrote", path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--label", required=True, help="before|after|…")
    parser.add_argument("--theme", default="light", choices=("light", "dark"))
    args = parser.parse_args()
    walk(args.label, args.theme)


if __name__ == "__main__":
    main()
