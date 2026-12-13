"""The one manifest of dashboard pages.

Every page is exactly one entry here: its route, the title the shell shows, the
navigation group it belongs to, the ``data-page`` mount hint in its HTML, and
the static file that serves it.

``dashboard.app`` registers the routes from this manifest, the shell renders
the navigation from the ``/api/nav`` payload it backs, and the HTML files only
carry ``data-page`` as a mount hint. Adding, renaming or moving a page is one
edit here plus its page file - the navigation, the routes and the tests all
follow.

Optional keys:

* ``page_dir`` - the directory under ``dashboard/`` that holds the page file
  (default ``static``: the operator console). The experiment views live in
  ``experiment_pages`` and share the same shell.
* ``nav`` - ``False`` keeps the route registered but out of the navigation
  (a detail page that only makes sense with a selection, like one run).
"""

PAGES = (
    {"route": "/crop-verification", "title": "Crop Verification",
     "group": "Workflows", "page": "crop-verification",
     "page_file": "crop-verification.html"},
    {"route": "/annotation", "title": "Full-image Annotation",
     "group": "Workflows", "page": "annotation",
     "page_file": "annotation.html"},
    {"route": "/inference", "title": "Single-image Inference",
     "group": "Workflows", "page": "inference",
     "page_file": "inference.html"},
    {"route": "/experiment", "title": "Experiments",
     "group": "Experiment", "page": "experiment",
     "page_file": "experiment.html", "page_dir": "experiment_pages"},
    {"route": "/experiment/compare", "title": "Compare arms",
     "group": "Experiment", "page": "experiment-compare",
     "page_file": "experiment_compare.html", "page_dir": "experiment_pages"},
    # One image through the whole stage pipeline, and the viewer for its trace.
    {"route": "/experiment/single", "title": "Single image",
     "group": "Experiment", "page": "single",
     "page_file": "single.html", "page_dir": "experiment_pages"},
    # One run's detail page needs a run id, so it is routed but not in the nav:
    # the runs table links into it.
    {"route": "/experiment/run", "title": "Run detail",
     "group": "Experiment", "page": "experiment-run",
     "page_file": "experiment_run.html", "page_dir": "experiment_pages",
     "nav": False},
    {"route": "/classifier/results", "title": "Classifier Results",
     "group": "Results", "page": "results",
     "page_file": "classifier/results.html"},
    {"route": "/classifier/analysis", "title": "Classifier Analysis",
     "group": "Results", "page": "analysis",
     "page_file": "classifier/analysis.html"},
    {"route": "/export", "title": "Export",
     "group": "Results", "page": "export",
     "page_file": "export.html"},
    {"route": "/", "title": "Overview",
     "group": "Monitor", "page": "overview",
     "page_file": "index.html"},
    {"route": "/runs", "title": "Runs",
     "group": "Monitor", "page": "runs",
     "page_file": "runs.html"},
    {"route": "/progress", "title": "Progress",
     "group": "Monitor", "page": "progress",
     "page_file": "progress.html"},
    {"route": "/compute", "title": "Compute",
     "group": "Compute", "page": "compute",
     "page_file": "compute.html"},
    {"route": "/logs", "title": "Logs",
     "group": "System", "page": "logs",
     "page_file": "logs.html"},
    {"route": "/controls", "title": "Controls",
     "group": "System", "page": "controls",
     "page_file": "controls.html"},
)

# route -> static file, kept for app.py's serving loop and the existing imports.
PAGE_FILES = {page["route"]: page["page_file"] for page in PAGES}
PAGE_BY_ROUTE = {page["route"]: page for page in PAGES}
PAGE_BY_FILE = {page["page_file"]: page for page in PAGES}

# Pages the shell's navigation lists (a detail page can opt out with nav=False).
NAV_PAGES = tuple(page for page in PAGES if page.get("nav", True))


def page_path(page: dict):
    """The HTML file of one manifest entry, under its declared directory."""
    from dashboard import config

    return (config.DASHBOARD_DIR / page.get("page_dir", "static")
            / page["page_file"])


def groups():
    """Navigation group names in manifest order (first appearance wins)."""
    ordered = []
    for page in NAV_PAGES:
        if page["group"] not in ordered:
            ordered.append(page["group"])
    return ordered


def nav_payload():
    """Every manifest page with its ``nav`` flag, groups in manifest order.

    The rail filters on the flag; the head title does not, so a detail page
    (``nav=False``) still reads its manifest title instead of its page key.
    """
    return {
        "groups": groups(),
        "pages": [{"route": p["route"], "title": p["title"],
                   "group": p["group"], "nav": p.get("nav", True)}
                  for p in PAGES],
    }
