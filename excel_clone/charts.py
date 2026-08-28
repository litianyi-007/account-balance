"""Charts: chart model + dependency-free SVG renderer.

chart_from_sheet() extracts series from a cell range (first row = category
labels, or first column = categories, mirroring common Excel chart input),
then render_svg() produces a standalone SVG document.

Supported kinds: bar (vertical), column groups, line, pie.
"""

from __future__ import annotations

import math
import xml.sax.saxutils as sax
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .model import Sheet
from .values import CellValue, is_empty, to_number, to_string

PALETTE = ["#4f81bd", "#c0504d", "#9bbb59", "#8064a2", "#f79646",
           "#4bacc6", "#f2c314", "#1f7a5c", "#b73e6c", "#7f7f7f"]


class Chart:
    def __init__(self, kind: str, title: str = "", categories: Optional[List[str]] = None,
                 series: Optional[List[Dict[str, Any]]] = None) -> None:
        self.kind = kind
        self.title = title
        self.categories = categories or []
        self.series = series or []  # each: {"name": str, "values": [float|None]}

    @property
    def series_count(self) -> int:
        return len(self.series)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "kind": self.kind,
            "title": self.title,
            "categories": self.categories,
            "series": self.series,
        }


def chart_from_sheet(sheet: Sheet, kind: str, top: int, left: int,
                     bottom: int, right: int, title: str = "",
                     categories_in_first_column: bool = False) -> Chart:
    """Build a chart from a rectangular range on a sheet.

    With categories_in_first_column=False the first row is treated as series
    names and the first column as category labels (Excel "rows" orientation).
    """
    if kind not in ("bar", "line", "pie"):
        raise ValueError(f"unsupported chart kind {kind!r} (bar|line|pie)")
    grid: List[List[CellValue]] = [
        [sheet.get_value(c, r) for c in range(left, right + 1)]
        for r in range(top, bottom + 1)
    ]
    if not grid:
        raise ValueError("empty chart range")
    n_rows = len(grid)
    n_cols = len(grid[0]) if grid else 0

    if categories_in_first_column:
        categories = [to_string(grid[r][0]) for r in range(1, n_rows)]
        series: List[Dict[str, Any]] = []
        for c in range(1, n_cols):
            name = to_string(grid[0][c]) if n_rows > 0 else f"Series {c}"
            series.append({
                "name": name,
                "values": [_to_number(grid[r][c]) for r in range(1, n_rows)],
            })
    else:
        categories = [to_string(grid[0][c]) for c in range(1, n_cols)]
        series = []
        for r in range(1, n_rows):
            name = to_string(grid[r][0]) if n_cols > 0 else f"Series {r}"
            series.append({
                "name": name,
                "values": [_to_number(grid[r][c]) for c in range(1, n_cols)],
            })
    if not series:
        raise ValueError("chart range must contain at least one series row/column")
    return Chart(kind, title=title, categories=categories, series=series)


def _to_number(v: CellValue) -> Optional[float]:
    n = to_number(v)
    return n if n is not None else None


# ---------------------------------------------------------------------------
# SVG rendering
# ---------------------------------------------------------------------------

W, H = 640, 400
MARGIN = {"top": 46, "right": 24, "bottom": 56, "left": 64}


def _esc(text: Any) -> str:
    return sax.escape(to_string(text))


def render_svg(chart: Chart) -> str:
    if chart.kind == "pie":
        return _render_pie(chart)
    if chart.kind == "line":
        return _render_line(chart)
    return _render_bar(chart)


def _frame() -> Tuple[float, float, float, float]:
    return (MARGIN["left"], MARGIN["top"],
            W - MARGIN["right"], H - MARGIN["bottom"])


def _numeric_series(chart: Chart) -> List[List[float]]:
    out = []
    for s in chart.series:
        out.append([v if v is not None else 0.0 for v in s["values"]])
    return out


def _max_value(chart: Chart) -> float:
    vals = [v for s in _numeric_series(chart) for v in s]
    return max(vals) if vals else 1.0


def _render_bar(chart: Chart) -> str:
    x0, y0, x1, y1 = _frame()
    series = _numeric_series(chart)
    cats = chart.categories or [str(i + 1) for i in range(len(series[0]) if series else 0)]
    n_cats = max(len(cats), 1)
    n_series = len(series)
    maxv = max(_max_value(chart), 1.0)
    slot = (x1 - x0) / n_cats
    bar_w = slot / (n_series + 1.2)
    parts: List[str] = [_svg_head(chart.title, W, H)]
    # gridlines + labels
    for tick in range(5):
        ratio = tick / 4
        gy = y1 - ratio * (y1 - y0)
        parts.append(f'<line x1="{x0:.1f}" y1="{gy:.1f}" x2="{x1:.1f}" y2="{gy:.1f}" stroke="#d8d8d8" stroke-width="1"/>')
        parts.append(f'<text x="{x0 - 6:.1f}" y="{gy + 4:.1f}" text-anchor="end" font-size="10" fill="#666">{maxv * ratio:g}</text>')
    for i, cat in enumerate(cats):
        cx = x0 + slot * i + slot / 2
        parts.append(f'<text x="{cx:.1f}" y="{y1 + 16:.1f}" text-anchor="middle" font-size="10" fill="#333">{_esc(cat)}</text>')
        for s, vals in enumerate(series):
            v = vals[i] if i < len(vals) else 0.0
            h = max((v / maxv) * (y1 - y0), 0.0)
            bx = x0 + slot * i + slot / 2 - bar_w * n_series / 2 + bar_w * s
            color = PALETTE[s % len(PALETTE)]
            parts.append(f'<rect x="{bx:.1f}" y="{y1 - h:.1f}" width="{bar_w:.1f}" height="{h:.1f}" fill="{color}">'
                         f'<title>{_esc(v):g}</title></rect>')
    # legend
    parts.append(_legend(chart.series))
    parts.append("</svg>")
    return "\n".join(parts)


def _render_line(chart: Chart) -> str:
    x0, y0, x1, y1 = _frame()
    series = _numeric_series(chart)
    cats = chart.categories or [str(i + 1) for i in range(len(series[0]) if series else 0)]
    n_cats = max(len(cats), 1)
    maxv = max(_max_value(chart), 1.0)
    parts: List[str] = [_svg_head(chart.title, W, H)]
    for tick in range(5):
        ratio = tick / 4
        gy = y1 - ratio * (y1 - y0)
        parts.append(f'<line x1="{x0:.1f}" y1="{gy:.1f}" x2="{x1:.1f}" y2="{gy:.1f}" stroke="#d8d8d8" stroke-width="1"/>')
        parts.append(f'<text x="{x0 - 6:.1f}" y="{gy + 4:.1f}" text-anchor="end" font-size="10" fill="#666">{maxv * ratio:g}</text>')
    for i, cat in enumerate(cats):
        cx = x0 + (x1 - x0) * i / max(n_cats - 1, 1)
        parts.append(f'<text x="{cx:.1f}" y="{y1 + 16:.1f}" text-anchor="middle" font-size="10" fill="#333">{_esc(cat)}</text>')
    for s, vals in enumerate(series):
        color = PALETTE[s % len(PALETTE)]
        pts = []
        for i, v in enumerate(vals):
            px = x0 + (x1 - x0) * i / max(n_cats - 1, 1)
            py = y1 - (v / maxv) * (y1 - y0)
            pts.append(f"{px:.1f},{py:.1f}")
            parts.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3" fill="{color}"><title>{v:g}</title></circle>')
        parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{color}" stroke-width="2"/>')
    parts.append(_legend(chart.series))
    parts.append("</svg>")
    return "\n".join(parts)


def _render_pie(chart: Chart) -> str:
    # single-series pie: use the first series
    s = chart.series[0]
    vals = [v if v is not None else 0.0 for v in s["values"]]
    labels = chart.categories or [str(i + 1) for i in range(len(vals))]
    total = sum(vals)
    if total <= 0:
        raise ValueError("pie chart requires positive values")
    cx, cy = W / 2, H / 2
    radius = min(W, H) / 2 - 70
    parts: List[str] = [_svg_head(chart.title, W, H)]
    start = -math.pi / 2
    for i, v in enumerate(vals):
        sweep = 2 * math.pi * v / total
        end = start + sweep
        x1 = cx + radius * math.cos(start)
        y1 = cy + radius * math.sin(start)
        x2 = cx + radius * math.cos(end)
        y2 = cy + radius * math.sin(end)
        large = 1 if sweep > math.pi else 0
        color = PALETTE[i % len(PALETTE)]
        parts.append(
            f'<path d="M {cx:.1f} {cy:.1f} L {x1:.1f} {y1:.1f} A {radius:.1f} {radius:.1f} 0 {large} 1 {x2:.1f} {y2:.1f} Z" '
            f'fill="{color}" stroke="white" stroke-width="1.5"><title>{_esc(labels[i])}: {v:g}</title></path>'
        )
        start = end
    # legend with labels & percentages
    lx, ly = 20, H - 30
    for i, (label, v) in enumerate(zip(labels, vals)):
        pct = 100.0 * v / total
        parts.append(f'<rect x="{lx}" y="{ly}" width="10" height="10" fill="{PALETTE[i % len(PALETTE)]}"/>')
        parts.append(f'<text x="{lx + 14}" y="{ly + 9}" font-size="10" fill="#333">{_esc(label)} ({pct:.1f}%)</text>')
        ly += 16
    parts.append("</svg>")
    return "\n".join(parts)


def _svg_head(title: str, width: int, height: int) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}">'
            f'<rect width="{width}" height="{height}" fill="white"/>'
            f'<text x="{MARGIN["left"]}" y="24" font-size="14" font-weight="bold" fill="#222">{_esc(title)}</text>')


def _legend(series: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    lx = MARGIN["left"]
    ly = H - 18
    for i, s in enumerate(series):
        color = PALETTE[i % len(PALETTE)]
        parts.append(f'<rect x="{lx}" y="{ly - 9}" width="10" height="10" fill="{color}"/>')
        parts.append(f'<text x="{lx + 14}" y="{ly}" font-size="10" fill="#333">{_esc(s["name"])}</text>')
        lx += 14 + len(to_string(s["name"])) * 6.5 + 10
    return "\n".join(parts)
