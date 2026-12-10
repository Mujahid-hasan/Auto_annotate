"""The one manifest of dashboard pages.

Every page is exactly one entry here: its route, the title the shell shows, the
navigation group it belongs to, the ``data-page`` mount hint in its HTML, and
the static file that serves it.

``dashboard.app`` registers the routes from this manifest, the shell renders
the navigation from the ``/api/nav`` payload it backs, and the HTML files only
carry ``data-page`` as a mount hint. Adding, renaming or moving a page is one
edit here plus its page file - the navigation, the routes and the tests all
follow.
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


def groups():
    """Navigation group names in manifest order (first appearance wins)."""
    ordered = []
    for page in PAGES:
        if page["group"] not in ordered:
            ordered.append(page["group"])
    return ordered


def nav_payload():
    """The shell's navigation: groups in manifest order, pages in manifest order."""
    return {
        "groups": groups(),
        "pages": [{"route": p["route"], "title": p["title"], "group": p["group"]}
                  for p in PAGES],
    }
