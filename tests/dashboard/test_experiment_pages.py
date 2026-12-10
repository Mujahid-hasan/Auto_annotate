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


def test_experiment_pages_are_not_operator_console_navigation():
    """They are experiment views, deliberately outside the console nav."""
    # routes.py is the operator console's manifest and not part of this task's
    # commit: a checkout without it skips this assertion instead of failing.
    routes = pytest.importorskip("dashboard.routes")
    assert not any(page["route"].startswith("/experiment")
                   for page in routes.PAGES)
