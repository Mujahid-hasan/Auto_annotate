"""Experiment dashboard pages: routes and static page contract (Task 6.4).

The pages are served by dashboard.app from a server-side mapping only, mount
the same shell/operator scripts as every other page, and each loads exactly one
page module. No test here needs an experiment: the routes are static files and
the browser check owns the rendered assertions.
"""

import pytest
from fastapi.testclient import TestClient

from dashboard import app as app_module
from dashboard import config
from dashboard.app import app

client = TestClient(app)

PAGES = {
    "/experiment": ("experiment.html", "experiment", "js/pages/experiment.js"),
    "/experiment/run": ("experiment_run.html", "experiment-run",
                        "js/pages/experiment_run.js"),
    "/experiment/compare": ("experiment_compare.html", "experiment-compare",
                            "js/pages/experiment_compare.js"),
}


def test_each_experiment_route_serves_its_page():
    for route, (filename, page, module) in PAGES.items():
        response = client.get(route)
        assert response.status_code == 200, route
        assert response.headers["content-type"].startswith("text/html")
        body = response.text
        assert f'data-page="{page}"' in body, route
        assert 'id="shell"' in body and 'id="page-panels"' in body, route
        assert "js/shell.js" in body and "js/operator.js" in body, route
        assert "js/experiment.js" in body, route
        assert module in body, route
        # Editorial Grid pages: tokens + shell + the page's own stylesheet.
        assert "/static/css/tokens.css" in body, route
        assert "/static/css/shell.css" in body, route
        assert "/static/css/experiment.css" in body, route
        assert "static/styles.css" not in body and "static/app.js" not in body


def test_compare_page_loads_its_own_stylesheet():
    body = client.get("/experiment/compare").text
    assert "/static/css/experiment.css" in body
    assert "/static/css/experiment-compare.css" in body
    assert body.index("/static/css/experiment.css") < body.index(
        "/static/css/experiment-compare.css")


def test_run_page_accepts_a_run_query():
    response = client.get(
        "/experiment/run?run=20261209T140322Z__A3__pilot__ab12cd")
    assert response.status_code == 200
    assert 'data-page="experiment-run"' in response.text


def test_experiment_page_allowlist_is_server_side_only():
    with pytest.raises(ValueError):
        app_module._experiment_page("../../../etc/passwd")
    served = app_module._experiment_page("experiment.html")
    assert served.path == config.DASHBOARD_DIR / "experiment_pages" / "experiment.html"


def test_experiment_pages_are_in_the_navigation():
    """The experiment views are reachable from the rail, without internal names."""
    routes = pytest.importorskip("dashboard.routes")
    nav = {page["route"]: page for page in routes.NAV_PAGES}
    assert nav["/experiment"]["title"] == "Experiments"
    assert nav["/experiment/compare"]["title"] == "Compare arms"
    assert nav["/experiment"]["group"] == nav["/experiment/compare"]["group"]
    # The run detail needs a run id: routed, but reached by clicking a run.
    assert "/experiment/run" in routes.PAGE_FILES
    assert "/experiment/run" not in nav
    for page in nav.values():
        assert "P1" not in page["title"] and "P2" not in page["title"]
        assert "P3" not in page["title"]


def test_run_detail_page_renders_without_a_run_id():
    """No run id is an honest empty state, not an error page."""
    response = client.get("/experiment/run")
    assert response.status_code == 200
    assert 'data-page="experiment-run"' in response.text
