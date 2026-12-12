"""Database-mindmap - nieuwste versie - Windows .exe met auto-update.

Tekent een live-mindmap van de echte SQLite-database (~/.llm_hub/memory.db):
- elke tabel is een knoop, kolommen hangen eronder
- rij-aantallen en kolomtypes worden getoond
- veldjes tussen tabellen (foreign keys, vectors.ref_id -> notes/kv)
  worden als lijn getekend
- 'Verversen' leest opnieuw uit; niets wordt hier geschreven

Alleen-lezen: deze module doet uitsluitend SELECT/PRAGMA-query's.
"""

import sqlite3
import tkinter as tk

import db

PURPLE = "#6d4aff"
PURPLE_DARK = "#5a3de6"
EDGE = "#e4e0f2"
TBL_W = 170
COL_H = 24
GAP_Y = 46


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
                        for r in conn.execute(f"PRAGMA table_info({t})")]
            try:
                aantal = conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
            except sqlite3.Error:
                aantal = -1
            links = []
            for fk in conn.execute(f"PRAGMA foreign_key_list({t})"):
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


class DbGraphWindow(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Database-mindmap")
        self.geometry("980x640")
        self.configure(bg="#f4f2fa")
        self.schema = []
        self._pos = {}   # tabelnaam -> (x, y)
        self._build()
        self._refresh()

    def _build(self):
        top = tk.Frame(self, bg="#f4f2fa")
        top.pack(fill=tk.X, padx=12, pady=(10, 4))
        tk.Label(top, text="Live inhoud van memory.db", font=("Segoe UI", 10, "bold"),
                 bg="#f4f2fa").pack(side=tk.LEFT)
        tk.Button(top, text="Verversen", bd=0, cursor="hand2",
                  font=("Segoe UI", 9, "bold"), fg="white", bg=PURPLE,
                  activebackground=PURPLE_DARK, activeforeground="white",
                  padx=12, pady=4, command=self._refresh).pack(side=tk.RIGHT)
        self.canvas = tk.Canvas(self, bg="white", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 4))
        self.status = tk.Label(self, text="Klaar.", font=("Segoe UI", 9),
                               bg="#eceaf4", fg="#6f6a80", anchor="w")
        self.status.pack(fill=tk.X, side=tk.BOTTOM)

    def _refresh(self):
        self.schema = collect_schema()
        self._layout()
        self._draw()
        totaal_rijen = sum(max(0, i["count"]) for i in self.schema)
        self.status.config(
            text=f"{len(self.schema)} tabellen, {totaal_rijen} rijen in totaal "
                 f"(alleen-lezen weergave)")

    def _layout(self):
        x = 70
        self._pos = {}
        for i, t in enumerate(self.schema):
            # gecentreerde kolomlijst onder de tabelknoop
            hoogte = len(t["cols"]) * COL_H
            self._pos[t["name"]] = (x, 60)
            t["_x"] = x
            x += TBL_W + 40

    def _draw(self):
        c = self.canvas
        c.delete("all")
        # hoofdknoop
        wortel_x = 60
        wortel_y = 20
        c.create_text(wortel_x, wortel_y, text="🗂  memory.db",
                      font=("Segoe UI", 11, "bold"), fill="white",
                      fill=PURPLE_DARK, anchor="w")

        # verbindingslijnen van tabel naar tabel (links)
        posities = self._pos
        for t in self.schema:
            x, y = posities[t["name"]]
            for (van, kolom, doel) in t["links"]:
                if doel in posities and doel != t["name"]:
                    dx, dy = posities[doel]
                    c.create_line(x + TBL_W / 2, y,
                                  dx - TBL_W / 2, dy,
                                  fill="#e0b060", width=2, dash=(4, 3))

        for t in self.schema:
            x, y = posities[t["name"]]
            y_tbl = y
            n_r = t["count"]
            count_txt = f"? rijen" if n_r < 0 else f"{n_r} rij{'en' if n_r != 1 else ''}"
            c.create_rectangle(x, y_tbl, x + TBL_W, y_tbl + 34,
                               fill=PURPLE_DARK, outline=EDGE)
            c.create_text(x + TBL_W / 2, y_tbl + 12, text=t["name"],
                          font=("Segoe UI", 9, "bold"), fill="white")
            c.create_text(x + TBL_W / 2, y_tbl + 26, text=count_txt,
                          font=("Segoe UI", 8), fill="#d9ccff")
            # kolommen
            yy = y_tbl + 34 + GAP_Y / 2
            for kol in t["cols"]:
                c.create_rectangle(x + 10, yy, x + TBL_W - 10, yy + COL_H - 6,
                                   fill="#efe9ff", outline=EDGE)
                label = kol["name"]
                if kol["type"]:
                    label += f" ({kol['type'][:10]})"
                c.create_text(x + 14, yy + (COL_H - 6) / 2, text=label[:24],
                              font=("Segoe UI", 8), fill="#23202b", anchor="w")
                yy += COL_H
        # legenda
        lx, ly = 20, self.canvas.winfo_height() - 24
        c.create_line(lx, ly, lx + 30, ly, fill="#e0b060", width=2, dash=(4, 3))
        c.create_text(lx + 36, ly, text="= verwijzing tussen tabellen",
                      font=("Segoe UI", 8), fill="#6f6a80", anchor="w")


def open_dbgraph(master):
    """Ingangspunt vanuit study.py of gui.py."""
    DbGraphWindow(master)
