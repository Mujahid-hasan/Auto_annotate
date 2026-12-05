"""Generate the Chapter 4 figures as PNGs plus editable draw.io sources.

Both outputs are produced from the same node/edge definitions below, so the
exported image and the .drawio source stay in sync. Re-run this script after
changing any label or layout, then replace the PNG in the report.

Figures:
  figure-4.1-monitoring-workflow  - InSite Cam monitoring and information workflow
  figure-4.2-ai-analysis-workflow - AI-supported image analysis workflow evaluated
"""

from pathlib import Path
from xml.sax.saxutils import escape

from PIL import Image, ImageDraw, ImageFont

HERE = Path(__file__).resolve().parent

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\segoeui.ttf",
]
BOLD_CANDIDATES = [
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\segoeuii.ttf",
]


def load_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont:
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


FONT = load_font(FONT_CANDIDATES, 24)
FONT_BOLD = load_font(BOLD_CANDIDATES, 25)

INK = "#1A1A1A"
LINE = "#4A4A4A"
BOX_FILL = "#F2F2F2"
TERM_FILL = "#3C3C3C"
ACCENT = "#DCE6F1"
WHITE = "#FFFFFF"


def draw_wrapped(draw: ImageDraw.ImageDraw, text: str, box, font, fill: str) -> None:
    """Draw text centred in a box, wrapping on explicit newlines then width."""
    x, y, w, h = box
    lines: list[str] = []
    for raw in text.split("\n"):
        words = raw.split()
        if not words:
            lines.append("")
            continue
        current = words[0]
        for word in words[1:]:
            trial = current + " " + word
            if draw.textbbox((0, 0), trial, font=font)[2] <= w - 32:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)

    line_h = draw.textbbox((0, 0), "Ag", font=font)[3] + 8
    total = line_h * len(lines)
    cy = y + (h - total) / 2
    for line in lines:
        tw = draw.textbbox((0, 0), line, font=font)[2]
        draw.text((x + (w - tw) / 2, cy), line, font=font, fill=fill)
        cy += line_h


def edge_waypoints(a, b):
    """Orthogonal route between two node boxes (x, y, w, h)."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    acx, acy = ax + aw / 2, ay + ah / 2
    bcx, bcy = bx + bw / 2, by + bh / 2
    if abs(bcx - acx) >= abs(bcy - acy):
        if bcx > acx:
            start, end = (ax + aw, acy), (bx, bcy)
        else:
            start, end = (ax, acy), (bx + bw, bcy)
        mx = (start[0] + end[0]) / 2
        return [start, (mx, start[1]), (mx, end[1]), end]
    if bcy > acy:
        start, end = (acx, ay + ah), (bcx, by)
    else:
        start, end = (acx, ay), (bcx, by + bh)
    my = (start[1] + end[1]) / 2
    return [start, (start[0], my), (end[0], my), end]


def draw_arrow(draw: ImageDraw.ImageDraw, points, fill: str) -> None:
    draw.line(points, fill=fill, width=3, joint="curve")
    (x0, y0), (x1, y1) = points[-2], points[-1]
    dx, dy = x1 - x0, y1 - y0
    length = max((dx * dx + dy * dy) ** 0.5, 1)
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    size = 12
    tip = (x1, y1)
    left = (x1 - ux * size + px * size * 0.55, y1 - uy * size + py * size * 0.55)
    right = (x1 - ux * size - px * size * 0.55, y1 - uy * size - py * size * 0.55)
    draw.polygon([tip, left, right], fill=fill)


def render_png(path: Path, nodes: dict, edges: list, width: int, height: int) -> None:
    img = Image.new("RGB", (width, height), WHITE)
    draw = ImageDraw.Draw(img)
    for src, dst in edges:
        draw_arrow(draw, edge_waypoints(nodes[src]["box"], nodes[dst]["box"]), LINE)
    for key, node in nodes.items():
        x, y, w, h = node["box"]
        terminal = node.get("terminal", False)
        fill = TERM_FILL if terminal else (ACCENT if node.get("accent") else BOX_FILL)
        outline = LINE if not terminal else TERM_FILL
        draw.rounded_rectangle(
            (x, y, x + w, y + h), radius=8, fill=fill, outline=outline, width=3
        )
        draw_wrapped(
            draw,
            node["label"],
            (x, y, w, h),
            FONT_BOLD if terminal else FONT,
            WHITE if terminal else INK,
        )
    img.save(path, "PNG")


def render_drawio(path: Path, nodes: dict, edges: list, width: int, height: int) -> None:
    """Write an editable draw.io source using the same nodes and edges."""
    scale = 0.55
    cells = ['<mxCell id="0" />', '<mxCell id="1" parent="0" />']
    for key, node in nodes.items():
        x, y, w, h = node["box"]
        terminal = node.get("terminal", False)
        style = (
            "rounded=1;arcSize=12;whiteSpace=wrap;html=1;fillColor=#3C3C3C;"
            "fontColor=#FFFFFF;strokeColor=#3C3C3C;strokeWidth=2;"
            if terminal
            else "rounded=1;arcSize=12;whiteSpace=wrap;html=1;fillColor=#DCE6F1;"
            "fontColor=#1A1A1A;strokeColor=#4A4A4A;strokeWidth=2;"
            if node.get("accent")
            else "rounded=1;arcSize=12;whiteSpace=wrap;html=1;fillColor=#F2F2F2;"
            "fontColor=#1A1A1A;strokeColor=#4A4A4A;strokeWidth=2;"
        )
        cells.append(
            f'<mxCell id="{key}" value="{escape(node["label"])}" style="{style}" '
            f'vertex="1" parent="1">'
            f'<mxGeometry x="{x * scale:.0f}" y="{y * scale:.0f}" '
            f'width="{w * scale:.0f}" height="{h * scale:.0f}" as="geometry" />'
            f"</mxCell>"
        )
    for i, (src, dst) in enumerate(edges):
        cells.append(
            f'<mxCell id="e{i}" style="edgeStyle=orthogonalEdgeStyle;'
            f'rounded=0;html=1;endArrow=block;endFill=1;strokeColor=#4A4A4A;'
            f'strokeWidth=2;" edge="1" parent="1" source="{src}" target="{dst}">'
            f'<mxGeometry relative="1" as="geometry" /></mxCell>'
        )
    body = "\n    ".join(cells)
    xml = (
        '<mxfile host="app.diagrams.net">\n'
        '  <diagram name="Page-1" id="chapter4-figure">\n'
        '    <mxGraphModel dx="1400" dy="900" grid="0" page="1" pageScale="1" '
        f'pageWidth="{int(width * scale)}" pageHeight="{int(height * scale)}" '
        'math="0" shadow="0">\n'
        "      <root>\n    "
        + body
        + "\n      </root>\n"
        "    </mxGraphModel>\n"
        "  </diagram>\n"
        "</mxfile>\n"
    )
    path.write_text(xml, encoding="utf-8")


def build(name: str, nodes: dict, edges: list, width: int, height: int) -> None:
    render_png(HERE / f"{name}.png", nodes, edges, width, height)
    render_drawio(HERE / f"{name}.drawio", nodes, edges, width, height)
    print(f"wrote {name}.png and {name}.drawio")


# ---------------------------------------------------------------------------
# Figure 4.1 - monitoring and information workflow
# ---------------------------------------------------------------------------
fig1_nodes = {
    "capture": {
        "label": "Scheduled capture\nFixed site cameras",
        "box": (55, 150, 340, 130),
        "terminal": True,
    },
    "cloud": {
        "label": "Transmission and storage\nCloud-based platform",
        "box": (455, 150, 340, 130),
    },
    "review": {
        "label": "Review and classification\nAutomated tools and human review",
        "box": (855, 150, 340, 130),
        "accent": True,
    },
    "access": {
        "label": "Stakeholder access\nProject records and progress views",
        "box": (1255, 150, 340, 130),
        "terminal": True,
    },
}
fig1_edges = [("capture", "cloud"), ("cloud", "review"), ("review", "access")]
build("figure-4.1-monitoring-workflow", fig1_nodes, fig1_edges, 1660, 430)

# ---------------------------------------------------------------------------
# Figure 4.2 - AI-supported analysis workflow
# ---------------------------------------------------------------------------
fig2_nodes = {
    "image": {"label": "Site imagery", "box": (40, 430, 210, 90), "terminal": True},
    "detector": {
        "label": "Primary detector\nEvery image",
        "box": (330, 200, 300, 100),
    },
    "vlm": {
        "label": "Vision-language model\nSampled subset, overnight",
        "box": (330, 650, 330, 100),
    },
    "boxes": {"label": "Candidate boxes", "box": (730, 200, 250, 90)},
    "proposals": {
        "label": "Proposals for objects\nnot previously located",
        "box": (750, 650, 290, 100),
    },
    "validation": {
        "label": "Human validation of\nuncertain outputs",
        "box": (1075, 425, 310, 110),
        "accent": True,
    },
    "accepted": {
        "label": "Accepted results\nRetrieval and classification",
        "box": (1450, 215, 280, 110),
        "terminal": True,
    },
    "uncertain": {
        "label": "Uncertain outputs\nHuman review queue",
        "box": (1450, 625, 280, 110),
        "terminal": True,
    },
}
fig2_edges = [
    ("image", "detector"),
    ("image", "vlm"),
    ("detector", "boxes"),
    ("vlm", "proposals"),
    ("boxes", "validation"),
    ("proposals", "validation"),
    ("validation", "accepted"),
    ("validation", "uncertain"),
]
build("figure-4.2-ai-analysis-workflow", fig2_nodes, fig2_edges, 1790, 900)
