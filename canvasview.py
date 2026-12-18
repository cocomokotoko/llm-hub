"""Zoomen, verschuiven en exporteren voor de canvas-weergaven (mindmap en
database-mindmap). Geen eigen vensters; alleen wiskunde en bestanden.

- View       : schaal + verschuiving tussen 'wereld' en scherm
- bind_wheel : muiswiel (Windows/macOS/Linux) -> zoomen of scrollen
- SvgDoc     : kleine SVG-schrijver (opent in elke browser, geen extra pakketten)
"""

import sys
from xml.sax.saxutils import escape, quoteattr

IS_MAC = sys.platform == "darwin"

ZOOM_MIN = 0.25
ZOOM_MAX = 3.0
ZOOM_STEP = 1.15


class View:
    """Transformatie wereld -> scherm: scherm = wereld * scale + offset."""

    def __init__(self):
        self.scale = 1.0
        self.ox = 0.0
        self.oy = 0.0

    def to_screen(self, x, y):
        return x * self.scale + self.ox, y * self.scale + self.oy

    def to_world(self, sx, sy):
        return (sx - self.ox) / self.scale, (sy - self.oy) / self.scale

    def zoom_at(self, factor, sx, sy):
        """Zoom rond schermpunt (sx, sy); geeft True als er iets veranderde."""
        nieuw = max(ZOOM_MIN, min(ZOOM_MAX, self.scale * factor))
        if abs(nieuw - self.scale) < 1e-9:
            return False
        wx, wy = self.to_world(sx, sy)
        self.scale = nieuw
        self.ox = sx - wx * nieuw
        self.oy = sy - wy * nieuw
        return True

    def pan(self, dx, dy):
        self.ox += dx
        self.oy += dy

    def reset(self):
        self.scale, self.ox, self.oy = 1.0, 0.0, 0.0

    def fit(self, bbox, width, height, margin=30, max_scale=1.5):
        """Pas de weergave aan zodat bbox=(x1, y1, x2, y2) precies past."""
        x1, y1, x2, y2 = bbox
        bw = max(1.0, x2 - x1)
        bh = max(1.0, y2 - y1)
        aw = max(1.0, width - 2 * margin)
        ah = max(1.0, height - 2 * margin)
        s = max(ZOOM_MIN, min(ZOOM_MAX, max_scale, aw / bw, ah / bh))
        self.scale = s
        self.ox = (width - bw * s) / 2 - x1 * s
        self.oy = (height - bh * s) / 2 - y1 * s

    def center_on(self, wx, wy, width, height):
        self.ox = width / 2 - wx * self.scale
        self.oy = height / 2 - wy * self.scale

    @property
    def percent(self):
        return int(round(self.scale * 100))


def _is_zoom_modifier(state):
    # Ctrl (0x4) overal; Command (0x8) alleen op macOS - op Windows is 0x8 NumLock.
    return bool(state & 0x4) or (IS_MAC and bool(state & 0x8))


def bind_wheel(widget, on_zoom, on_scroll):
    """Muiswiel: Ctrl/Cmd+wiel zoomt, wiel scrolt, Shift+wiel scrolt zijwaarts.

    on_zoom(factor, x, y) en on_scroll(dx, dy) krijgen schermcoordinaten.
    """
    def handle(direction, event):
        if _is_zoom_modifier(event.state):
            on_zoom(ZOOM_STEP if direction > 0 else 1 / ZOOM_STEP,
                    event.x, event.y)
        elif event.state & 0x1:
            on_scroll(60 * direction, 0)
        else:
            on_scroll(0, 60 * direction)

    def wheel(event):
        if event.delta:
            handle(1 if event.delta > 0 else -1, event)
        return "break"

    widget.bind("<MouseWheel>", wheel)                       # Windows, macOS
    widget.bind("<Button-4>", lambda e: (handle(1, e), "break")[1])   # Linux
    widget.bind("<Button-5>", lambda e: (handle(-1, e), "break")[1])


class SvgDoc:
    """Minimale SVG-schrijver in wereldcoordinaten."""

    def __init__(self, bbox, background="#ffffff", margin=24):
        x1, y1, x2, y2 = bbox
        self.x0 = x1 - margin
        self.y0 = y1 - margin
        self.w = (x2 - x1) + 2 * margin
        self.h = (y2 - y1) + 2 * margin
        self.parts = []
        self.background = background

    def rect(self, x, y, w, h, fill="none", stroke="none", stroke_width=1, rx=0):
        self.parts.append(
            f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" '
            f'rx="{rx:.1f}" '
            f'fill={quoteattr(fill)} stroke={quoteattr(stroke)} '
            f'stroke-width="{stroke_width}"/>')

    def polyline(self, points, stroke="#000000", width=1, dash=None):
        pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
        extra = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<polyline points="{pts}" fill="none" stroke={quoteattr(stroke)} '
            f'stroke-width="{width}"{extra}/>')

    def text(self, x, y, tekst, size=12, fill="#000000", anchor="middle",
             bold=False):
        gewicht = ' font-weight="bold"' if bold else ""
        self.parts.append(
            f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" '
            f'text-anchor="{anchor}" dominant-baseline="central" '
            f'fill={quoteattr(fill)}{gewicht}>{escape(str(tekst))}</text>')

    def tostring(self):
        kop = (f'<?xml version="1.0" encoding="UTF-8"?>\n'
               f'<svg xmlns="http://www.w3.org/2000/svg" '
               f'width="{self.w:.0f}" height="{self.h:.0f}" '
               f'viewBox="{self.x0:.1f} {self.y0:.1f} {self.w:.1f} {self.h:.1f}" '
               f'font-family="Segoe UI, Helvetica, Arial, sans-serif">\n')
        achter = (f'<rect x="{self.x0:.1f}" y="{self.y0:.1f}" '
                  f'width="{self.w:.1f}" height="{self.h:.1f}" '
                  f'fill={quoteattr(self.background)}/>\n')
        return kop + achter + "\n".join(self.parts) + "\n</svg>\n"

    def save(self, path):
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(self.tostring())


def elbow(x1, y1, x2, y2):
    """Rechthoekige verbinding (omlaag, opzij, omlaag) tussen twee punten."""
    mid = (y1 + y2) / 2
    return [(x1, y1), (x1, mid), (x2, mid), (x2, y2)]


def clip_to_rect(cx, cy, w, h, tx, ty):
    """Punt op de rand van rechthoek (midden cx,cy; maat w,h) richting (tx,ty)."""
    dx, dy = tx - cx, ty - cy
    if dx == 0 and dy == 0:
        return cx, cy
    sx = (w / 2) / abs(dx) if dx else float("inf")
    sy = (h / 2) / abs(dy) if dy else float("inf")
    t = min(sx, sy)
    return cx + dx * t, cy + dy * t


def rounded_points(x1, y1, x2, y2, r):
    """Hoekpunten voor een afgeronde rechthoek (gebruik met smooth=True)."""
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    return [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
            x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]


def round_rect(canvas, x1, y1, x2, y2, r, **kw):
    """Afgeronde rechthoek op een tk.Canvas."""
    return canvas.create_polygon(rounded_points(x1, y1, x2, y2, r),
                                 smooth=True, **kw)
