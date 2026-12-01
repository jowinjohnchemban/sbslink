"""Anti-aliased chart rendering for the GUI (Pillow, drawn at 2x and downsampled).

Tk's canvas has no anti-aliasing on Windows, so charts are rendered to images
here and shown on a canvas; the GUI overlays the hover crosshair/tooltip with
canvas items using the returned Layout. Visual language follows Apache
ECharts examples: smooth lines, gradient area fills, dual y-axes, dashed
split lines, mark lines for thresholds, min/max mark points, a legend and an
axis-trigger tooltip.
"""

from __future__ import annotations

import bisect
import math
import sys
from dataclasses import dataclass, field
from functools import lru_cache

from PIL import Image, ImageChops, ImageDraw, ImageFont

from . import theme as T

SCALE = 2  # supersampling factor
UI_SCALE = 1.0  # display scaling (1.0 at 96 DPI); text sizes follow it


def set_ui_scale(scale: float) -> None:
    global UI_SCALE
    UI_SCALE = max(0.75, min(3.0, scale))
    _font.cache_clear()


@dataclass
class Series:
    name: str
    points: list[tuple[float, float]]
    color: str
    axis: int = 0            # 0 = left, 1 = right
    area: bool = False
    unit: str = ""
    digits: int = 2


@dataclass
class MarkLine:
    value: float
    label: str
    color: str
    axis: int = 0


@dataclass
class Layout:
    """Where things landed, in output pixels, for hover hit-testing."""
    x0: float = 0
    y0: float = 0
    x1: float = 0
    y1: float = 0
    t0: float = 0
    t1: float = 1
    ranges: list[tuple[float, float]] = field(default_factory=list)
    series: list[Series] = field(default_factory=list)

    def x_of(self, t: float) -> float:
        return self.x0 + (t - self.t0) / (self.t1 - self.t0) * (self.x1 - self.x0)

    def y_of(self, v: float, axis: int = 0) -> float:
        lo, hi = self.ranges[axis]
        return self.y1 - (v - lo) / (hi - lo) * (self.y1 - self.y0)

    def t_of(self, x: float) -> float:
        return self.t0 + (x - self.x0) / (self.x1 - self.x0) * (self.t1 - self.t0)


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------
def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


@lru_cache(maxsize=32)
def _font(size: int, bold: bool = False):
    if sys.platform == "win32":
        names = ["segoeuib.ttf", "arialbd.ttf"] if bold else ["segoeui.ttf", "arial.ttf"]
    else:
        names = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if bold
                 else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    for name in names:
        try:
            return ImageFont.truetype(name, round(size * SCALE * UI_SCALE))
        except OSError:
            continue
    return ImageFont.load_default(round(size * SCALE * UI_SCALE))


def nice_ticks(lo: float, hi: float, n: int = 5) -> tuple[float, float, list[float]]:
    """Round axis bounds and evenly spaced 1-2-2.5-5 ticks (like ECharts' value axis)."""
    if hi <= lo:
        lo, hi = lo - 1, hi + 1
    raw = (hi - lo) / n
    mag = 10 ** math.floor(math.log10(raw))
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if (hi - lo) / step <= n:
            break
    lo_n = math.floor(lo / step) * step
    hi_n = math.ceil(hi / step) * step
    ticks = []
    v = lo_n
    while v <= hi_n + step * 1e-6:
        ticks.append(round(v, 10))
        v += step
    return lo_n, hi_n, ticks


def time_ticks(t0: float, t1: float, n: int = 6) -> list[float]:
    span = max(t1 - t0, 1e-6)
    for step in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200):
        if span / step <= n:
            break
    first = math.ceil(t0 / step) * step
    return [first + i * step for i in range(int((t1 - first) // step) + 1)]


def fmt_time(t: float) -> str:
    t = int(round(t))
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def fmt_value(v: float, digits: int = 2) -> str:
    return f"{v:.{digits}f}"


def _tick_label(v: float, step: float) -> str:
    """Just enough decimals to tell neighbouring ticks apart (2.5-steps need one more)."""
    dec = max(0, -math.floor(math.log10(step)))
    if abs(round(step * 10 ** dec) - step * 10 ** dec) > 1e-9:
        dec += 1
    return f"{v:.{min(dec, 4)}f}"


def _smooth(pts: list[tuple[float, float]], y_min: float, y_max: float) -> list[tuple[float, float]]:
    """Catmull-Rom smoothing (ECharts smooth: true), clamped to the plot."""
    if len(pts) < 3:
        return pts
    out = []
    for i in range(len(pts) - 1):
        p0 = pts[i - 1] if i else pts[i]
        p1, p2 = pts[i], pts[i + 1]
        p3 = pts[i + 2] if i + 2 < len(pts) else p2
        for k in range(4):
            t = k / 4
            t2, t3 = t * t, t * t * t
            x = 0.5 * (2 * p1[0] + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2
                       + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * (2 * p1[1] + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2
                       + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, min(max(y, y_min), y_max)))
    out.append(pts[-1])
    return out


def _dashed_hline(d: ImageDraw.ImageDraw, x0: float, x1: float, y: float, color, width: int, dash=(6, 6)) -> None:
    x = x0
    on, off = dash[0] * SCALE, dash[1] * SCALE
    while x < x1:
        d.line([(x, y), (min(x + on, x1), y)], fill=color, width=width)
        x += on + off


def _area(img: Image.Image, poly: list[tuple[float, float]], color: str, top: float, bottom: float,
          alpha: int = 90) -> None:
    """Vertical gradient fill under a line (ECharts areaStyle with a LinearGradient)."""
    w, h = img.size
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).polygon(poly, fill=255)
    grad = Image.new("L", (1, h), 0)
    span = max(1, bottom - top)
    for y in range(int(top), int(bottom) + 1):
        if 0 <= y < h:
            grad.putpixel((0, y), int(alpha * (1 - (y - top) / span) ** 1.4))
    grad = grad.resize((w, h))
    layer = Image.new("RGBA", (w, h), _rgb(color) + (0,))
    layer.putalpha(ImageChops.multiply(mask, grad))
    img.alpha_composite(layer)


def _badge(d: ImageDraw.ImageDraw, x: float, y: float, text: str, color: str, anchor_right: bool = False) -> None:
    f = _font(T.CAPTION, True)
    tw = d.textlength(text, font=f)
    pad = 5 * SCALE
    x0 = x - tw - 2 * pad if anchor_right else x
    box = [x0, y - 9 * SCALE, x0 + tw + 2 * pad, y + 9 * SCALE]
    d.rounded_rectangle(box, radius=4 * SCALE, fill=color)
    d.text((x0 + pad, y), text, font=f, fill=T.ON_ACCENT, anchor="lm")


# ---------------------------------------------------------------------------
# line / area chart
# ---------------------------------------------------------------------------
def line_chart(width: int, height: int, series: list[Series], *, title: str = "",
               units: tuple[str, str] = ("", ""), marks: list[MarkLine] | None = None,
               fixed: dict[int, tuple[float, float]] | None = None, window: float | None = None,
               empty: str = "Waiting for data") -> tuple[Image.Image, Layout]:
    S = SCALE
    W, H = max(width, 50) * S, max(height, 50) * S
    img = Image.new("RGBA", (W, H), _rgb(T.CARD) + (255,))
    d = ImageDraw.Draw(img)
    marks = marks or []
    fixed = fixed or {}

    # title + legend (ECharts: title left, legend right)
    d.text((20 * S, 22 * S), title, font=_font(T.TITLE, True), fill=T.TEXT, anchor="lm")
    lx = W - 20 * S
    for s in reversed(series):
        tw = d.textlength(s.name, font=_font(T.CAPTION))
        d.text((lx, 22 * S), s.name, font=_font(T.CAPTION), fill=T.MUTED, anchor="rm")
        lx -= tw + 8 * S
        d.rounded_rectangle([lx - 14 * S, 19 * S, lx, 25 * S], radius=3 * S, fill=s.color)
        lx -= 30 * S

    pts_all = [s for s in series if len(s.points) >= 2]
    has_right = any(s.axis == 1 for s in series)
    x0, x1 = 64 * S, W - (64 if has_right else 24) * S
    y0, y1 = 60 * S, H - 34 * S
    layout = Layout(x0 / S, y0 / S, x1 / S, y1 / S, series=series)
    if not pts_all:
        d.text((W / 2, H / 2), empty, font=_font(T.BODY), fill=T.FAINT, anchor="mm")
        return img.resize((width, height), Image.LANCZOS), layout

    t_last = max(s.points[-1][0] for s in pts_all)
    t_first = min(s.points[0][0] for s in pts_all)
    t0 = max(t_first, t_last - window) if window else t_first
    t1 = t_last if t_last > t0 else t0 + 1
    visible = {id(s): [p for p in s.points if p[0] >= t0] for s in series}

    ranges, ticks = [], []
    for axis in (0, 1):
        vals = [v for s in series if s.axis == axis for _, v in visible[id(s)]]
        if vals:  # pull a mark line into view only when the data comes near it
            lo_d, hi_d = min(vals), max(vals)
            near = (hi_d - lo_d) * 1.5 + 3
            vals += [m.value for m in marks if m.axis == axis and lo_d - near <= m.value <= hi_d + near]
        if axis in fixed:
            lo, hi = fixed[axis]
            _, _, tk = nice_ticks(lo, hi)
            tk = [t for t in tk if lo <= t <= hi]
        elif vals:
            lo, hi = min(vals), max(vals)
            pad = (hi - lo) * 0.12 or max(abs(hi) * 0.01, 0.01)
            lo, hi, tk = nice_ticks(lo - pad, hi + pad)
        else:
            lo, hi, tk = 0, 1, [0, 1]
        ranges.append((lo, hi))
        ticks.append(tk)
    layout = Layout(x0 / S, y0 / S, x1 / S, y1 / S, t0, t1, ranges, series)

    def X(t):
        return x0 + (t - t0) / (t1 - t0) * (x1 - x0)

    def Y(v, axis=0):
        lo, hi = ranges[axis]
        return y1 - (v - lo) / (hi - lo) * (y1 - y0)

    # split lines + axis labels
    grid = _rgb(T.BORDER)
    tk0 = ticks[0]
    step0 = tk0[1] - tk0[0] if len(tk0) > 1 else 1
    for v in tk0:
        y = Y(v)
        if v == tk0[0]:
            d.line([(x0, y), (x1, y)], fill=grid, width=S)
        else:
            _dashed_hline(d, x0, x1, y, grid, S, (4, 4))
        d.text((x0 - 10 * S, y), _tick_label(v, step0), font=_font(T.CAPTION), fill=T.FAINT, anchor="rm")
    if has_right:
        tk1 = ticks[1]
        step1 = tk1[1] - tk1[0] if len(tk1) > 1 else 1
        for v in tk1:
            d.text((x1 + 10 * S, Y(v, 1)), _tick_label(v, step1), font=_font(T.CAPTION), fill=T.FAINT, anchor="lm")
    if units[0]:
        d.text((x0 - 10 * S, y0 - 14 * S), units[0], font=_font(T.CAPTION, True), fill=T.MUTED, anchor="rm")
    if has_right and units[1]:
        d.text((x1 + 10 * S, y0 - 14 * S), units[1], font=_font(T.CAPTION, True), fill=T.MUTED, anchor="lm")
    for t in time_ticks(t0, t1):
        x = X(t)
        d.line([(x, y1), (x, y1 + 4 * S)], fill=grid, width=S)
        anchor = "rm" if x > x1 - 16 * S else "lm" if x < x0 + 16 * S else "mm"  # keep edge labels inside
        d.text((x, y1 + 14 * S), fmt_time(t), font=_font(T.CAPTION), fill=T.FAINT, anchor=anchor)

    # mark lines (thresholds)
    for m in marks:
        lo, hi = ranges[m.axis]
        if lo <= m.value <= hi:
            y = Y(m.value, m.axis)
            _dashed_hline(d, x0, x1, y, _rgb(m.color), S + 1, (6, 5))
            d.text((x0 + 8 * S, y - 9 * S), m.label, font=_font(T.CAPTION, True), fill=m.color, anchor="lm")

    # areas first, then lines on top
    plot_pts = {}
    for s in series:
        pts = [(X(t), Y(v, s.axis)) for t, v in visible[id(s)]]
        if len(pts) >= 2 and len(pts) < (x1 - x0) / (6 * S):
            pts = _smooth(pts, y0, y1)
        plot_pts[id(s)] = pts
        if s.area and len(pts) >= 2:
            _area(img, pts + [(pts[-1][0], y1), (pts[0][0], y1)], s.color, y0, y1)
    d = ImageDraw.Draw(img)
    for s in series:
        pts = plot_pts[id(s)]
        if len(pts) >= 2:
            d.line(pts, fill=s.color, width=2 * S + 1, joint="curve")

    # mark points: min/max for single-series charts, last value badge for all
    primary = [s for s in series if len(visible[id(s)]) >= 2]
    if len(primary) == 1:
        s = primary[0]
        vis = visible[id(s)]
        hi_p = max(vis, key=lambda p: p[1])
        lo_p = min(vis, key=lambda p: p[1])
        if hi_p[1] != lo_p[1]:
            for (t, v), above in ((hi_p, True), (lo_p, False)):
                x, y = X(t), Y(v, s.axis)
                d.ellipse([x - 3 * S, y - 3 * S, x + 3 * S, y + 3 * S], fill=s.color)
                label = ("max " if above else "min ") + fmt_value(v, s.digits)
                d.text((min(max(x, x0 + 30 * S), x1 - 30 * S), y + (-12 if above else 12) * S), label,
                       font=_font(T.OVERLINE, True), fill=T.MUTED, anchor="mm")
    badges = []
    for s in primary:
        t, v = visible[id(s)][-1]
        x, y = X(t), Y(v, s.axis)
        d.ellipse([x - 5 * S, y - 5 * S, x + 5 * S, y + 5 * S], fill=s.color, outline=T.CARD, width=2 * S)
        if s.axis == 0 and not has_right:
            badges.append([y, x, fmt_value(v, s.digits), s.color])
    # last-value badges, nudged apart so close series stay readable
    badges.sort()
    gap = 20 * S
    for i in range(1, len(badges)):
        badges[i][0] = max(badges[i][0], badges[i - 1][0] + gap)
    overflow = (badges[-1][0] - (y1 - 8 * S)) if badges else 0
    for b in badges:
        _badge(d, b[1] - 10 * S, b[0] - max(0, overflow), b[2], b[3], anchor_right=True)

    return img.resize((width, height), Image.LANCZOS), layout


# ---------------------------------------------------------------------------
# bar chart (cell balance)
# ---------------------------------------------------------------------------
def cell_bars(width: int, height: int, cells_mv: list[int], *, title: str = "Cell balance") -> Image.Image:
    """Bars per cell on a zoomed axis with min/max mark lines and the imbalance (delta) badge."""
    S = SCALE
    W, H = max(width, 50) * S, max(height, 50) * S
    img = Image.new("RGBA", (W, H), _rgb(T.CARD) + (255,))
    d = ImageDraw.Draw(img)
    d.text((20 * S, 22 * S), title, font=_font(T.TITLE, True), fill=T.TEXT, anchor="lm")
    if not cells_mv:
        d.text((W / 2, H / 2), "No per-cell voltages", font=_font(T.BODY), fill=T.FAINT, anchor="mm")
        return img.resize((width, height), Image.LANCZOS)

    lo_c, hi_c = min(cells_mv), max(cells_mv)
    delta = hi_c - lo_c
    tone = T.RED if delta >= 100 else T.AMBER if delta >= 30 else T.EMERALD
    _badge(d, W - 20 * S, 22 * S, f"Δ {delta} mV", tone, anchor_right=True)

    x0, x1, y0, y1 = 56 * S, W - 20 * S, 60 * S, H - 40 * S
    lo, hi, ticks = nice_ticks(lo_c - max(20, delta * 0.6), hi_c + max(10, delta * 0.3), 4)
    step = ticks[1] - ticks[0] if len(ticks) > 1 else 1

    def Y(v):
        return y1 - (v - lo) / (hi - lo) * (y1 - y0)

    grid = _rgb(T.BORDER)
    for v in ticks:
        _dashed_hline(d, x0, x1, Y(v), grid, S, (4, 4))
        d.text((x0 - 8 * S, Y(v)), _tick_label(v / 1000, step / 1000), font=_font(T.CAPTION), fill=T.FAINT, anchor="rm")
    n = len(cells_mv)
    slot = (x1 - x0) / n
    bw = min(slot * 0.5, 56 * S)
    colors = T.SERIES
    for i, mv in enumerate(cells_mv):
        cx = x0 + slot * (i + 0.5)
        color = tone if (mv == lo_c and delta >= 30) else colors[i % len(colors)]
        top = Y(mv)
        d.rounded_rectangle([cx - bw / 2, top, cx + bw / 2, y1], radius=5 * S, fill=color)
        d.rectangle([cx - bw / 2, y1 - 5 * S, cx + bw / 2, y1], fill=color)
        d.text((cx, top - 10 * S), f"{mv / 1000:.3f}", font=_font(T.CAPTION, True), fill=T.TEXT, anchor="mm")
        d.text((cx, y1 + 14 * S), f"Cell {i + 1}", font=_font(T.CAPTION), fill=T.FAINT, anchor="mm")
    d.line([(x0, y1), (x1, y1)], fill=grid, width=S)
    return img.resize((width, height), Image.LANCZOS)


# ---------------------------------------------------------------------------
# sparkline (dashboard cards)
# ---------------------------------------------------------------------------
def sparkline(width: int, height: int, values: list[float], color: str, background: str = T.CARD) -> Image.Image:
    S = SCALE
    W, H = max(width, 10) * S, max(height, 6) * S
    img = Image.new("RGBA", (W, H), _rgb(background) + (255,))
    if len(values) < 2:
        return img.resize((width, height), Image.LANCZOS)
    lo, hi = min(values), max(values)
    if hi == lo:
        lo, hi = lo - 1, hi + 1
    pad = 3 * S
    pts = [(pad + i / (len(values) - 1) * (W - 2 * pad), H - pad - (v - lo) / (hi - lo) * (H - 2 * pad))
           for i, v in enumerate(values)]
    _area(img, pts + [(pts[-1][0], H), (pts[0][0], H)], color, 0, H, alpha=70)
    d = ImageDraw.Draw(img)
    d.line(pts, fill=color, width=2 * S, joint="curve")
    x, y = pts[-1]
    d.ellipse([x - 3 * S, y - 3 * S, x + 3 * S, y + 3 * S], fill=color)
    return img.resize((width, height), Image.LANCZOS)


def nearest(points: list[tuple[float, float]], t: float) -> tuple[float, float] | None:
    if not points:
        return None
    ts = [p[0] for p in points]
    i = bisect.bisect_left(ts, t)
    candidates = [points[j] for j in (i - 1, i) if 0 <= j < len(points)]
    return min(candidates, key=lambda p: abs(p[0] - t))
