"""Database-mindmap - Windows, macOS en Linux, met auto-update.

Tekent een live-mindmap van de echte SQLite-database (~/.llm_hub/memory.db):
- elke tabel is een kader met de kolommen eronder
- rij-aantallen en kolomtypes worden getoond
- verwijzingen tussen tabellen (foreign keys, vectors.ref_id -> notes)
  worden als stippellijn met pijl getekend
- tabellen slepen, zoomen, schuiven, zoeken in tabel- en kolomnamen
- klik op een tabel om de eerste rijen te bekijken
- exporteren als SVG; 'Verversen' (F5) leest opnieuw uit

Alleen-lezen: deze module doet uitsluitend SELECT/PRAGMA-query's.
"""

import math
import sqlite3
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import canvasview
import db
import theme

TBL_W = 200
HEAD_H = 40
COL_H = 24
GAP_X = 70
GAP_Y = 60
ROW_LIMIT = 200


def _q(naam: str) -> str:
    """Tabel-/kolomnaam veilig tussen aanhalingstekens."""
    return '"' + naam.replace('"', '""') + '"'


def collect_schema():
    """Lees de echte database uit. Geeft lijst van dicts:
    {name, count, cols: [{name, type}], links: [(tabel, kolom, doeltabel)]}
    """
    conn = db.connect()
    try:
        tabellen = [r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        info = []
        for t in tabellen:
            kolommen = [{"name": r[1], "type": r[2] or ""}
                        for r in conn.execute(f"PRAGMA table_info({_q(t)})")]
            try:
                aantal = conn.execute(f"SELECT COUNT(*) FROM {_q(t)}").fetchone()[0]
            except sqlite3.Error:
                aantal = -1
            links = []
            for fk in conn.execute(f"PRAGMA foreign_key_list({_q(t)})"):
                links.append((t, fk[3], fk[2]))  # tabel, kolom, doeltabel
            info.append({"name": t, "count": aantal,
                         "cols": kolommen, "links": links})
        # impliciete verwijzing die de code gebruikt: vectors.ref_id -> notes.id
        namen = set(i["name"] for i in info)
        if "vectors" in namen and "notes" in namen:
            has_link = any(l[0] == "vectors" for i in info for l in i["links"])
            if not has_link:
                for i in info:
                    if i["name"] == "vectors":
                        i["links"].append(("vectors", "ref_id", "notes"))
        return info
    finally:
        conn.close()


def load_rows(tabel: str, limit: int = ROW_LIMIT):
    """(kolomnamen, rijen, totaal) van een bestaande tabel; alleen lezen."""
    conn = db.connect()
    try:
        bekend = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table'")}
        if tabel not in bekend:
            raise ValueError(f"onbekende tabel: {tabel}")
        cur = conn.execute(f"SELECT * FROM {_q(tabel)} LIMIT ?", (limit,))
        kolommen = [d[0] for d in cur.description]
        rijen = [tuple(r) for r in cur.fetchall()]
        totaal = conn.execute(f"SELECT COUNT(*) FROM {_q(tabel)}").fetchone()[0]
        return kolommen, rijen, totaal
    finally:
        conn.close()


def table_height(t):
    return HEAD_H + 8 + COL_H * max(1, len(t["cols"]))


def layout_tables(schema, kolommen=None):
    """Zet de tabellen in een raster; geeft {naam: (x_midden, y_boven)}."""
    n = len(schema)
    if n == 0:
        return {}
    kolommen = kolommen or max(1, math.ceil(math.sqrt(n * 1.5)))
    pos = {}
    y = 0.0
    for start in range(0, n, kolommen):
        rij = schema[start:start + kolommen]
        for i, t in enumerate(rij):
            pos[t["name"]] = (i * (TBL_W + GAP_X) + TBL_W / 2, y)
        y += max(table_height(t) for t in rij) + GAP_Y
    return pos


def schema_bbox(schema, pos):
    if not schema:
        return None
    x1 = min(pos[t["name"]][0] - TBL_W / 2 for t in schema)
    y1 = min(pos[t["name"]][1] for t in schema)
    x2 = max(pos[t["name"]][0] + TBL_W / 2 for t in schema)
    y2 = max(pos[t["name"]][1] + table_height(t) for t in schema)
    return (x1, y1, x2, y2)


def link_points(schema, pos, van, doel):
    """Begin- en eindpunt van een verwijzing, op de randen van de kaders."""
    th = {t["name"]: table_height(t) for t in schema}
    cx1, cy1 = pos[van][0], pos[van][1] + th[van] / 2
    cx2, cy2 = pos[doel][0], pos[doel][1] + th[doel] / 2
    a = canvasview.clip_to_rect(cx1, cy1, TBL_W, th[van], cx2, cy2)
    b = canvasview.clip_to_rect(cx2, cy2, TBL_W, th[doel], cx1, cy1)
    return a, b


def build_svg(schema, pos, pal=None):
    """Het schema als SVG-tekst (lichte kleuren)."""
    bbox = schema_bbox(schema, pos)
    if bbox is None:
        return None
    pal = pal or theme.LIGHT
    doc = canvasview.SvgDoc(bbox, background="#ffffff")
    for t in schema:
        for (van, kolom, doel) in t["links"]:
            if doel in pos and doel != van:
                a, b = link_points(schema, pos, van, doel)
                doc.polyline([a, b], stroke=pal["accent"], width=1.5, dash="5,4")
    for t in schema:
        x, y = pos[t["name"]]
        x0 = x - TBL_W / 2
        doc.rect(x0, y, TBL_W, table_height(t), fill=pal["surface"], stroke=pal["line"])
        doc.rect(x0, y, TBL_W, HEAD_H, fill=pal["accent"], stroke=pal["accent"])
        doc.text(x, y + 13, t["name"], size=13, fill=pal["accent_fg"], bold=True)
        n = t["count"]
        doc.text(x, y + 29, "? rijen" if n < 0 else f"{n} rij{'en' if n != 1 else ''}",
                 size=10, fill=pal["accent_fg"])
        yy = y + HEAD_H + 8
        for kol in t["cols"]:
            doc.text(x0 + 10, yy + COL_H / 2, kol["name"], size=11,
                     fill=pal["text"], anchor="start")
            doc.text(x0 + TBL_W - 10, yy + COL_H / 2, kol["type"][:12], size=10,
                     fill=pal["muted"], anchor="end")
            yy += COL_H
    return doc.tostring()


class DbGraphWindow(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Database-mindmap")
        self.geometry(f"{theme.px(1100)}x{theme.px(740)}")
        self.minsize(theme.px(760), theme.px(520))
        theme.window(self)
        self.schema = []
        self._pos = {}      # tabelnaam -> (x_midden, y_boven) in wereldcoordinaten
        self.view = canvasview.View()
        self.selected = None
        self._drag = None
        self._pan = None
        self.search_var = tk.StringVar()
        self._build_menu()
        self._build()
        self._bind_keys()
        self._refresh()
        theme.after(self, 80, self.fit_view)

    # ---------------- opbouw ----------------

    def _build_menu(self):
        bar = tk.Menu(self)
        self.config(menu=bar)
        theme.watch(bar, lambda: theme.style_menu(bar))

        def menu(label):
            m = tk.Menu(bar, tearoff=False)
            theme.watch(m, lambda: theme.style_menu(m))
            bar.add_cascade(label=label, menu=m)
            return m

        m = menu("Bestand")
        theme.menu_item(m, "Exporteren als afbeelding (SVG)...", self.export_svg)
        m.add_separator()
        theme.menu_item(m, "Sluiten", self.destroy, "W")

        m = menu("Beeld")
        theme.menu_item(m, "Verversen", self._refresh, shown="F5")
        theme.menu_item(m, "Indeling herstellen", self.reset_layout)
        m.add_separator()
        theme.menu_item(m, "Inzoomen", lambda: self.zoom(canvasview.ZOOM_STEP), "plus")
        theme.menu_item(m, "Uitzoomen", lambda: self.zoom(1 / canvasview.ZOOM_STEP), "minus")
        theme.menu_item(m, "Ware grootte (100%)", self.zoom_reset, "0")
        theme.menu_item(m, "Passend maken", self.fit_view, "9")
        m.add_separator()
        theme.add_dark_toggle(m)
        m.add_separator()
        theme.menu_item(m, "Zoeken", self.focus_search, "F")

    def _build(self):
        bar = ttk.Frame(self, style="Bar.TFrame", padding=(theme.px(12), theme.px(9)))
        bar.pack(fill=tk.X)
        ttk.Label(bar, text="Live inhoud van memory.db", style="Bar.TLabel").pack(
            side=tk.LEFT, padx=(2, 12))
        for tekst, icon, cmd in (("Verversen", "refresh", self._refresh),
                                 ("Passend", None, self.fit_view),
                                 ("Exporteren (SVG)...", "save", self.export_svg)):
            (theme.icon_button(bar, tekst, icon, cmd) if icon else
             ttk.Button(bar, text=tekst, style="Bar.TButton", command=cmd)).pack(
                side=tk.LEFT, padx=(0, 4))
        self.search_entry = ttk.Entry(bar, textvariable=self.search_var, width=22)
        self.search_entry.pack(side=tk.RIGHT)
        ttk.Label(bar, text="Zoeken:", style="Bar.TLabel").pack(side=tk.RIGHT,
                                                                padx=(0, 6))
        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X)

        sb = ttk.Frame(self, style="Bar.TFrame", padding=(theme.px(10), theme.px(3)))
        sb.pack(fill=tk.X, side=tk.BOTTOM)
        self.status = ttk.Label(sb, text="Klaar.", style="Bar.TLabel", anchor="w")
        self.status.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.zoom_label = ttk.Label(sb, text="100%", style="Bar.TLabel", width=6,
                                    anchor="e")
        self.zoom_label.pack(side=tk.RIGHT)
        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X, side=tk.BOTTOM)

        pw = ttk.PanedWindow(self, orient=tk.VERTICAL)
        pw.pack(fill=tk.BOTH, expand=True, padx=theme.px(10), pady=theme.px(10))
        boven = ttk.Frame(pw)
        onder = ttk.Frame(pw, padding=(0, theme.px(8), 0, 0))
        pw.add(boven, weight=3)
        pw.add(onder, weight=2)

        self.canvas = tk.Canvas(boven, takefocus=True)
        theme.watch(self.canvas, lambda: (theme.style_canvas(self.canvas),
                                          self._draw()))
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Configure>", lambda e: self._draw())
        canvasview.bind_wheel(self.canvas, self.zoom, self._scroll)

        self.rows_title = ttk.Label(onder, text="Klik op een tabel om de eerste "
                                    "rijen te bekijken.", style="Bold.TLabel")
        self.rows_title.pack(anchor="w", pady=(0, 6))
        box = ttk.Frame(onder)
        box.pack(fill=tk.BOTH, expand=True)
        box.rowconfigure(0, weight=1)
        box.columnconfigure(0, weight=1)
        self.rows_tree = ttk.Treeview(box, show="headings", selectmode="browse")
        ys = ttk.Scrollbar(box, orient=tk.VERTICAL, command=self.rows_tree.yview)
        xs = ttk.Scrollbar(box, orient=tk.HORIZONTAL, command=self.rows_tree.xview)
        self.rows_tree.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.rows_tree.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")

        self.search_var.trace_add("write", lambda *a: self._draw())
        self.search_entry.bind("<Escape>", self._clear_search)

    def _bind_keys(self):
        theme.bind_key(self, "<F5>", self._refresh)
        theme.bind_accel(self, "f", self.focus_search)
        theme.bind_accel(self, "w", self.destroy)
        theme.bind_accel(self, "9", self.fit_view)
        theme.bind_accel(self, "0", self.zoom_reset)
        for seq in ("plus", "equal", "KP_Add"):
            theme.bind_accel(self, seq, lambda: self.zoom(canvasview.ZOOM_STEP))
        for seq in ("minus", "KP_Subtract"):
            theme.bind_accel(self, seq, lambda: self.zoom(1 / canvasview.ZOOM_STEP))
        theme.bind_accel(self, "Shift-D", theme.toggle_dark)

    # ---------------- gegevens ----------------

    def _refresh(self):
        try:
            self.schema = collect_schema()
        except sqlite3.Error as exc:
            messagebox.showerror("Database", f"Kon de database niet lezen:\n{exc}",
                                 parent=self)
            return
        namen = {t["name"] for t in self.schema}
        if self.selected not in namen:
            self.selected = None
        nieuw = layout_tables(self.schema)
        # sleep-posities van bestaande tabellen blijven behouden
        self._pos = {n: self._pos.get(n, nieuw[n]) for n in namen}
        totaal_rijen = sum(max(0, i["count"]) for i in self.schema)
        self.status.config(
            text=f"{len(self.schema)} tabellen, {totaal_rijen} rijen in totaal "
                 f"(alleen-lezen weergave)")
        self._draw()
        if self.selected:
            self._show_rows(self.selected)

    def reset_layout(self):
        self._pos = layout_tables(self.schema)
        self.fit_view()

    def _show_rows(self, tabel):
        try:
            kolommen, rijen, totaal = load_rows(tabel)
        except (sqlite3.Error, ValueError) as exc:
            self.rows_title.config(text=f"{tabel}: kon niet lezen ({exc})")
            return
        tree = self.rows_tree
        tree.delete(*tree.get_children())
        tree.configure(columns=kolommen)
        for k in kolommen:
            tree.heading(k, text=k, anchor="w")
            tree.column(k, width=theme.px(140), minwidth=theme.px(60), anchor="w")
        for r in rijen:
            tree.insert("", tk.END, values=[
                "" if v is None else " ".join(str(v).split())[:80] for v in r])
        extra = f" (eerste {len(rijen)} van {totaal})" if totaal > len(rijen) else ""
        self.rows_title.config(text=f"{tabel}: {totaal} rij{'en' if totaal != 1 else ''}{extra}")

    # ---------------- tekenen ----------------

    def _matches(self, t):
        """(tabel_matcht, set van kolomnamen die matchen) voor het zoekwoord."""
        zoek = self.search_var.get().strip().lower()
        if not zoek:
            return True, set()
        kolommen = {k["name"] for k in t["cols"] if zoek in k["name"].lower()}
        return (zoek in t["name"].lower() or bool(kolommen)), kolommen

    def _draw(self):
        c = self.canvas
        c.delete("all")
        p = theme.palette()
        v = self.view
        s = v.scale
        zoek = bool(self.search_var.get().strip())
        for t in self.schema:
            for (van, kolom, doel) in t["links"]:
                if doel in self._pos and doel != van and van in self._pos:
                    a, b = link_points(self.schema, self._pos, van, doel)
                    (x1, y1), (x2, y2) = v.to_screen(*a), v.to_screen(*b)
                    c.create_line(x1, y1, x2, y2, fill=p["accent"], width=max(1, round(2 * s)),
                                  dash=(6, 4), arrow=tk.LAST,
                                  arrowshape=(10 * s, 12 * s, 4 * s))
                    c.create_text((x1 + x2) / 2, (y1 + y2) / 2 - 8 * s, text=kolom,
                                  fill=p["muted"], font=theme.scaled_font(s * 0.9))
        for t in self.schema:
            x, y = self._pos[t["name"]]
            sx, sy = v.to_screen(x - TBL_W / 2, y)
            w, hh = TBL_W * s, HEAD_H * s
            geldig, treffers = self._matches(t)
            dim = zoek and not geldig
            gekozen = t["name"] == self.selected
            rand = p["text"] if gekozen else p["line"]
            kopkleur = p["surface2"] if dim else p["accent"]
            canvasview.round_rect(c, sx, sy, sx + w, sy + table_height(t) * s,
                                  8 * s, fill=p["surface"], outline=rand,
                                  width=3 if gekozen else 1)
            canvasview.round_rect(c, sx, sy, sx + w, sy + hh, 8 * s,
                                  fill=kopkleur, outline=kopkleur)
            c.create_rectangle(sx + 1, sy + hh / 2, sx + w - 1, sy + hh,
                               fill=kopkleur, outline=kopkleur)
            kop = p["muted"] if dim else p["accent_fg"]
            c.create_text(sx + w / 2, sy + 13 * s, text=t["name"], fill=kop,
                          font=theme.scaled_font(s * 1.1, bold=True))
            n = t["count"]
            c.create_text(sx + w / 2, sy + 29 * s,
                          text="? rijen" if n < 0 else f"{n} rij{'en' if n != 1 else ''}",
                          fill=kop, font=theme.scaled_font(s * 0.9))
            yy = sy + (HEAD_H + 8) * s
            for kol in t["cols"]:
                if kol["name"] in treffers:
                    c.create_rectangle(sx + 3 * s, yy, sx + w - 3 * s, yy + COL_H * s,
                                       fill=p["match"], outline="")
                c.create_text(sx + 10 * s, yy + COL_H * s / 2, text=kol["name"],
                              anchor="w", fill=p["muted"] if dim else p["text"],
                              font=theme.scaled_font(s))
                c.create_text(sx + w - 10 * s, yy + COL_H * s / 2,
                              text=kol["type"][:12].lower(), anchor="e",
                              fill=p["muted"], font=theme.scaled_font(s * 0.9))
                yy += COL_H * s
        self.zoom_label.config(text=f"{v.percent}%")

    # ---------------- weergave ----------------

    def _size(self):
        return max(100, self.canvas.winfo_width()), max(100, self.canvas.winfo_height())

    def fit_view(self, _poging=0):
        if self.canvas.winfo_width() < 50 and _poging < 10:
            # venster nog niet getekend: even wachten op de echte maat
            theme.after(self, 60, lambda: self.fit_view(_poging + 1))
            return
        bbox = schema_bbox(self.schema, self._pos)
        if bbox:
            self.view.fit(bbox, *self._size())
            self._draw()

    def zoom(self, factor, sx=None, sy=None):
        w, h = self._size()
        if self.view.zoom_at(factor, w / 2 if sx is None else sx,
                             h / 2 if sy is None else sy):
            self._draw()

    def zoom_reset(self):
        w, h = self._size()
        self.view.zoom_at(1.0 / self.view.scale, w / 2, h / 2)
        self._draw()

    def _scroll(self, dx, dy):
        self.view.pan(dx, dy)
        self._draw()

    def focus_search(self):
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, tk.END)

    def _clear_search(self, event=None):
        self.search_var.set("")
        self.canvas.focus_set()
        return "break"

    # ---------------- interactie ----------------

    def _table_at(self, wx, wy):
        for t in reversed(self.schema):
            x, y = self._pos[t["name"]]
            if abs(wx - x) <= TBL_W / 2 and y <= wy <= y + table_height(t):
                return t["name"]
        return None

    def _on_press(self, event):
        self.canvas.focus_set()
        wx, wy = self.view.to_world(event.x, event.y)
        naam = self._table_at(wx, wy)
        self._drag = self._pan = None
        if naam:
            self.selected = naam
            x, y = self._pos[naam]
            self._drag = (naam, wx - x, wy - y)
            self._show_rows(naam)
        else:
            self._pan = (event.x, event.y)
        self._draw()

    def _on_motion(self, event):
        if self._drag:
            naam, dx, dy = self._drag
            wx, wy = self.view.to_world(event.x, event.y)
            self._pos[naam] = (wx - dx, wy - dy)
            self._draw()
        elif self._pan:
            self.view.pan(event.x - self._pan[0], event.y - self._pan[1])
            self._pan = (event.x, event.y)
            self._draw()

    def _on_release(self, event):
        self._drag = self._pan = None

    # ---------------- exporteren ----------------

    def export_svg(self):
        svg = build_svg(self.schema, self._pos)
        if svg is None:
            return
        pad = filedialog.asksaveasfilename(
            parent=self, title="Database-mindmap exporteren",
            defaultextension=".svg", initialfile="database-mindmap.svg",
            filetypes=[("SVG-afbeelding", "*.svg"), ("Alle bestanden", "*.*")])
        if not pad:
            return
        try:
            with open(pad, "w", encoding="utf-8", newline="\n") as f:
                f.write(svg)
            self.status.config(text=f"Opgeslagen: {pad}")
        except OSError as exc:
            messagebox.showerror("Opslaan mislukt", str(exc), parent=self)


def open_dbgraph(master):
    """Ingangspunt vanuit study.py of gui.py."""
    DbGraphWindow(master)
