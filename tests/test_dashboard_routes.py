"""The one page manifest: routes, nav order and HTML mount hints agree.

dashboard/routes.py is the single source of truth for pages. These tests make a
contradiction between the manifest, the served files and the nav impossible.
"""

from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from dashboard import config, routes
from dashboard.app import app

STATIC = config.DASHBOARD_DIR / "static"


def test_manifest_and_static_page_files_are_a_bijection():
    manifest_files = [page["page_file"] for page in routes.PAGES]
    assert len(manifest_files) == len(set(manifest_files)), "duplicate page file"
    for page_dir in {page.get("page_dir", "static") for page in routes.PAGES}:
        declared = sorted(page["page_file"] for page in routes.PAGES
                          if page.get("page_dir", "static") == page_dir)
        root = config.DASHBOARD_DIR / page_dir
        on_disk = sorted(path.relative_to(root).as_posix()
                         for path in root.rglob("*.html"))
        assert declared == on_disk, page_dir


def test_manifest_routes_titles_pages_are_unique():
    for key in ("route", "title", "page"):
        values = [page[key] for page in routes.PAGES]
        assert len(values) == len(set(values)), f"duplicate {key}"


def test_every_manifest_route_is_registered_exactly_once():
    declared = [route.path for route in app.routes
                if isinstance(route, APIRoute) and "GET" in route.methods
                and route.path in routes.PAGE_FILES]
    assert sorted(declared) == sorted(routes.PAGE_FILES)
    assert len(declared) == len(set(declared))


def test_every_html_mount_hint_is_its_manifest_entry():
    for page in routes.PAGES:
        html = routes.page_path(page).read_text(encoding="utf-8")
        assert f'data-page="{page["page"]}"' in html, page["page_file"]


def test_nav_payload_is_the_manifest_in_order():
    nav = TestClient(app).get("/api/nav").json()
    assert nav["groups"] == routes.groups()
    assert nav["pages"] == [{"route": p["route"], "title": p["title"],
                             "group": p["group"], "nav": p.get("nav", True)}
                            for p in routes.PAGES]
    # The rail lists only the pages that opt in; the head title resolves every
    # route, detail pages included.
    assert [p["route"] for p in nav["pages"] if p["nav"]] == [
        p["route"] for p in routes.NAV_PAGES]
    # A group is one contiguous block: its pages never interleave with another.
    seen = []
    for page in nav["pages"]:
        if not seen or seen[-1] != page["group"]:
            seen.append(page["group"])
    assert seen == nav["groups"]


def test_nav_titles_carry_no_sequence_numbers():
    for page in routes.NAV_PAGES:
        assert not page["title"][:3].strip().rstrip(".").isdigit(), page["title"]
