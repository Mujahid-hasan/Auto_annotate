# tests/test_dashboard_contrast.py
import re

from dashboard import config

CSS = config.DASHBOARD_DIR / "static" / "css" / "tokens.css"


def _block(text, selector):
    return text.split(selector, 1)[1].split("}", 1)[0]


def _tokens(text, selector=":root"):
    return dict(re.findall(r"(--[a-z-]+):\s*(#[0-9a-fA-F]{6})\s*;",
                           _block(text, selector)))


def _lum(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _ratio(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def test_both_modes_pin_the_approved_values():
    text = CSS.read_text(encoding="utf-8")
    light = _tokens(text, ":root")
    dark = _tokens(text, '[data-theme="dark"]')
    assert light["--edge"] == "#5b6775"
    assert light["--accent"] == "#0e7490"
    assert dark["--edge"] == "#7a8797"
    assert dark["--accent"] == "#2dd4bf"
    assert "#0369a1" not in text and "#4338ca" not in text


def test_every_ui_boundary_clears_three_to_one():
    text = CSS.read_text(encoding="utf-8")
    for selector in (":root", '[data-theme="dark"]'):
        tokens = _tokens(text, selector)
        for surface in ("--page", "--surface", "--raised", "--high"):
            assert _ratio(tokens["--edge"], tokens[surface]) >= 3.0, (selector, surface)


def test_text_and_dim_stay_legible():
    text = CSS.read_text(encoding="utf-8")
    for selector in (":root", '[data-theme="dark"]'):
        tokens = _tokens(text, selector)
        assert _ratio(tokens["--text"], tokens["--surface"]) >= 4.5
        assert _ratio(tokens["--dim"], tokens["--surface"]) >= 4.5


def test_annotation_css_uses_only_tokens_and_distinct_class_markers():
    text = (config.DASHBOARD_DIR / "static" / "css" / "annotation.css").read_text(encoding="utf-8")
    assert re.search(r"#[0-9a-fA-F]{3,8}\b", text) is None
    for token in ("--page", "--surface", "--raised", "--edge", "--text", "--dim", "--accent"):
        assert "var(" + token + ")" in text, token
    assert "var(--amber)" not in text
    assert "var(--rose)" not in text
    for cls in ("telehandler", "mixer", "person"):
        selector = '.box[data-c="' + cls + '"]'
        assert selector in text
        assert "--c: var(--edge)" in _block(text, selector)
    assert "var(--accent)" in _block(text, ".box.sel")
