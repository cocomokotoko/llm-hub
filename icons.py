"""Pictogrammen van LLM Hub, zelf getekend (geen emoji, geen bestanden).

Elk pictogram is een lijst eenvoudige vormen op een raster van 24x24.
`get()` rastert ze met anti-aliasing en mengt ze met de achtergrondkleur
tot een tk.PhotoImage. Werkt zonder extra pakketten op elk systeem.
"""

import math
import tkinter as tk

# vormen: ("l", x1, y1, x2, y2)  lijn | ("c", cx, cy, r)  cirkel (rand)
#         ("d", cx, cy, r)  gevulde stip | ("r", x, y, b, h, rx)  rechthoek (rand)
SHAPES = {
    "plus": [("l", 12, 5, 12, 19), ("l", 5, 12, 19, 12)],
    "refresh": [("a", 12, 12, 7, 40, 320), ("l", 17, 3.5, 17.6, 8.2),
                ("l", 17.6, 8.2, 13, 8.6)],
    "chat": [("r", 3.5, 4.5, 17, 11.5, 3), ("l", 8, 16, 7, 20.5),
             ("l", 7, 20.5, 12, 16)],
    "study": [("r", 4.5, 3.5, 15, 17, 2), ("l", 8.5, 8, 15.5, 8),
              ("l", 8.5, 12, 14, 12), ("l", 4.5, 20.5, 19.5, 20.5)],
    "search": [("c", 10.5, 10.5, 6), ("l", 15, 15, 20, 20)],
    "send": [("l", 4, 12, 20, 12), ("l", 13, 5, 20, 12), ("l", 13, 19, 20, 12)],
    "copy": [("r", 8.5, 8.5, 11, 11, 2), ("l", 15.5, 8.5, 15.5, 5.5),
             ("l", 15.5, 5.5, 5.5, 5.5), ("l", 5.5, 5.5, 5.5, 15.5),
             ("l", 5.5, 15.5, 8.5, 15.5)],
    "folder": [("r", 3.5, 7.5, 17, 11.5, 2), ("l", 3.5, 7.5, 3.5, 5.5),
               ("l", 3.5, 5.5, 9.5, 5.5), ("l", 9.5, 5.5, 11.5, 7.5)],
    "tree": [("d", 5, 12, 2.2), ("d", 19, 6, 2.2), ("d", 19, 18, 2.2),
             ("l", 7, 12, 12, 12), ("l", 12, 6, 12, 18), ("l", 12, 6, 17, 6),
             ("l", 12, 18, 17, 18)],
    "db": [("c", 12, 6.5, 0.01), ("r", 4.5, 4.5, 15, 15, 3.5),
           ("l", 4.5, 10, 19.5, 10), ("l", 4.5, 15, 19.5, 15)],
    "save": [("r", 4.5, 4.5, 15, 15, 2), ("l", 8, 4.5, 8, 9.5),
             ("l", 8, 9.5, 16, 9.5), ("l", 8, 19.5, 8, 14.5),
             ("l", 8, 14.5, 16, 14.5), ("l", 16, 14.5, 16, 19.5)],
    "trash": [("l", 5, 7, 19, 7), ("l", 9, 7, 9, 4.5), ("l", 9, 4.5, 15, 4.5),
              ("l", 15, 4.5, 15, 7), ("r", 6.5, 7, 11, 13, 1.5),
              ("l", 10, 10.5, 10, 17), ("l", 14, 10.5, 14, 17)],
    "moon": [("a", 12, 12, 7.5, 70, 330), ("a", 15, 9, 6.5, 230, 330)],
    "bolt": [("l", 13, 3.5, 6.5, 13), ("l", 6.5, 13, 12, 13),
             ("l", 12, 13, 10.5, 20.5), ("l", 10.5, 20.5, 17.5, 10.5),
             ("l", 17.5, 10.5, 12, 10.5), ("l", 12, 10.5, 13, 3.5)],
    "check": [("l", 5, 12.5, 10, 17.5), ("l", 10, 17.5, 19, 7)],
}

_cache = {}


def _hex(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _dist_seg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / n))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _segments(shape):
    """Elke vorm als lijnstukken (stippen: lijn van lengte 0, dik)."""
    kind = shape[0]
    if kind == "l":
        return [shape[1:5]], None
    if kind == "d":
        _, cx, cy, r = shape
        return [(cx, cy, cx, cy)], r
    if kind == "c":
        _, cx, cy, r = shape
        pts = [(cx + r * math.cos(i * math.pi / 12), cy + r * math.sin(i * math.pi / 12))
               for i in range(25)]
        return [(*pts[i], *pts[i + 1]) for i in range(24)], None
    if kind == "a":
        _, cx, cy, r, a0, a1 = shape
        n = 20
        pts = [(cx + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                cy + r * math.sin(math.radians(a0 + (a1 - a0) * i / n)))
               for i in range(n + 1)]
        return [(*pts[i], *pts[i + 1]) for i in range(n)], None
    if kind == "r":
        _, x, y, w, h, rx = shape
        x2, y2 = x + w, y + h
        return [(x + rx, y, x2 - rx, y), (x2, y + rx, x2, y2 - rx),
                (x2 - rx, y2, x + rx, y2), (x, y2 - rx, x, y + rx),
                (x2 - rx, y, x2, y + rx), (x2, y2 - rx, x2 - rx, y2),
                (x + rx, y2, x, y2 - rx), (x, y + rx, x + rx, y)], None
    return [], None


def get(name, fg, bg, size=18, master=None):
    """Pictogram `name` in kleur `fg` op achtergrond `bg` als PhotoImage."""
    key = (name, fg, bg, size)
    img = _cache.get(key)
    if img is not None:
        try:
            # bestaat het plaatje nog in de huidige tk-interpreter?
            if img.tk is (master or tk._default_root).tk:
                img.width()
                return img
        except (tk.TclError, AttributeError):
            pass
    shapes = SHAPES[name]
    segs = []
    for sh in shapes:
        s, fill_r = _segments(sh)
        segs.extend((seg, fill_r) for seg in s)
    f, b = _hex(fg), _hex(bg)
    scale = 24.0 / size
    half = 0.9  # halve lijndikte op het 24-raster
    ss = 3
    rows = []
    for j in range(size):
        row = []
        for i in range(size):
            hit = 0
            for sj in range(ss):
                for si in range(ss):
                    x = (i + (si + 0.5) / ss) * scale
                    y = (j + (sj + 0.5) / ss) * scale
                    for seg, rad in segs:
                        if _dist_seg(x, y, *seg) <= (rad if rad else half):
                            hit += 1
                            break
            a = hit / (ss * ss)
            col = tuple(int(round(b[k] + (f[k] - b[k]) * a)) for k in range(3))
            row.append("#%02x%02x%02x" % col)
        rows.append("{" + " ".join(row) + "}")
    img = tk.PhotoImage(master=master, width=size, height=size)
    img.put(" ".join(rows))
    _cache[key] = img
    return img
