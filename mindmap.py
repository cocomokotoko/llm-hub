"""Mindmap-module - Windows, macOS en Linux, met auto-update.

Interactieve mindmap op een tkinter Canvas:
- knopen slepen, op de achtergrond slepen = verschuiven
- zoomen met Ctrl+muiswiel of Ctrl+plus/min, passend maken met Ctrl+9
- dubbelklik of Enter/F2 = hernoemen, Tab = kind, Insert = zusje, Delete = weg
- pijltjestoetsen lopen door de boom; Ctrl+Z / Ctrl+Y = ongedaan maken/opnieuw
- zoeken in knopen (Ctrl+F), exporteren als SVG of tekstlijst, en een
  tekstlijst importeren
- 'Genereer met AI': laat het geladen lokale model een inspringende
  lijst maken en zet die om in knopen (optioneel)

Opslag gebeurt per vak in de lokale database (study_nodes).
"""

import copy
import textwrap
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import canvasview
import errorlog
import study
import theme
from githread import GuiQueue

NODE_W = 150
NODE_H = 44
LEVEL_H = 110
GAP = 24
UNDO_MAX = 60


# ---------------- zuivere functies (ook gebruikt door de tests) ----------------

def children_of(nodes, parent_id):
    """Kinderen van een knoop, van links naar rechts."""
    return sorted((k for k, v in nodes.items() if v["parent_id"] == parent_id),
                  key=lambda k: (nodes[k]["x"], k))


def nodes_to_outline(nodes):
    """Mindmap als inspringende lijst (2 spaties per niveau, '- ' bullets).

    Het resultaat is weer in te lezen met study.parse_outline.
    """
    regels = []

    def loop(pid, diepte):
        if diepte > 50:
            return
        for k in children_of(nodes, pid):
            regels.append("  " * diepte + "- " + nodes[k]["name"])
            loop(k, diepte + 1)
    loop(None, 0)
    return "\n".join(regels) + ("\n" if regels else "")


def map_bbox(nodes):
    """(x1, y1, x2, y2) in wereldcoordinaten, of None zonder knopen."""
    if not nodes:
        return None
    return (min(n["x"] for n in nodes.values()) - NODE_W / 2,
            min(n["y"] for n in nodes.values()) - NODE_H / 2,
            max(n["x"] for n in nodes.values()) + NODE_W / 2,
            max(n["y"] for n in nodes.values()) + NODE_H / 2)


def branch_index(nodes, nid):
    """Volgnummer van de tak (kind van de hoofdknoop) waartoe nid hoort.

    Geeft None voor een hoofdknoop zelf of een knoop zonder bekende ouder.
    """
    zien = set()
    while nid in nodes and nodes[nid]["parent_id"] in nodes and nid not in zien:
        zien.add(nid)
        ouder = nodes[nid]["parent_id"]
        if nodes[ouder]["parent_id"] is None:
            broers = sorted(k for k, v in nodes.items() if v["parent_id"] == ouder)
            return broers.index(nid)
        nid = ouder
    return None


def build_svg(nodes, pal=None):
    """Hele mindmap als SVG-tekst (lichte kleuren, geschikt voor afdrukken)."""
    bbox = map_bbox(nodes)
    if bbox is None:
        return None
    pal = pal or theme.LIGHT
    doc = canvasview.SvgDoc(bbox, background="#ffffff")
    cols = theme.BRANCH_LIGHT
    for nid, n in nodes.items():
        p = n["parent_id"]
        if p is not None and p in nodes:
            bi = branch_index(nodes, nid)
            kleur = pal["line"] if bi is None else cols[bi % len(cols)]
            doc.polyline(canvasview.elbow(nodes[p]["x"], nodes[p]["y"] + NODE_H / 2,
                                          n["x"], n["y"] - NODE_H / 2),
                         stroke=kleur, width=2)
    for nid, n in nodes.items():
        top = n["parent_id"] is None
        doc.rect(n["x"] - NODE_W / 2, n["y"] - NODE_H / 2, NODE_W, NODE_H,
                 fill=pal["accent"] if top else pal["node_fill"],
                 stroke=pal["accent"] if top else (
                     cols[branch_index(nodes, nid) % len(cols)]
                     if branch_index(nodes, nid) is not None else pal["line"]),
                 stroke_width=1.5, rx=8)
        regels = textwrap.wrap(n["name"], 22)[:2] or [""]
        for i, regel in enumerate(regels):
            dy = (i - (len(regels) - 1) / 2) * 15
            doc.text(n["x"], n["y"] + dy, regel, size=12,
                     fill=pal["accent_fg"] if top else pal["text"], bold=top)
    return doc.tostring()


# ---------------- venster ----------------

class MindmapWindow(tk.Toplevel):
    def __init__(self, master, subject: str, model_name):
        super().__init__(master)
        self.title(f"Mindmap - {subject}")
        self.geometry(f"{theme.px(1040)}x{theme.px(700)}")
        self.minsize(theme.px(760), theme.px(480))
        theme.window(self)
        self.subject = subject
        self.model_name = model_name
        self.nodes = {}          # id -> {"name", "parent_id", "x", "y"}
        self.next_id = 1
        self.selected = None
        self.view = canvasview.View()
        self._drag = None        # (node_id, dx, dy) in wereldcoordinaten
        self._pre_drag = None
        self._moved = False
        self._pan = None
        self._busy = False
        self._undo = []
        self._redo = []
        self._matches = []
        self.search_var = tk.StringVar()
        self.gui_q = GuiQueue()
        self._build_menu()
        self._build()
        self._bind_keys()
        self._poll_queue()
        self._load()
        theme.after(self, 80, self.fit_view)

    def _poll_queue(self):
        if not self.winfo_exists():
            return
        self.gui_q.poll()
        theme.after(self, 200, self._poll_queue)

    # ---------------- data ----------------

    def _load(self):
        self.nodes.clear()
        self.next_id = 1
        ruw = study.get_nodes(self.subject)
        id_map = {}
        for n in ruw:
            nid = self.next_id
            self.next_id += 1
            id_map[n["id"]] = nid
            self.nodes[nid] = {"name": n["name"], "parent_id": None,
                               "x": 0, "y": 0}
        for n in ruw:
            parent = n["parent_id"]
            if parent is not None and parent in id_map:
                self.nodes[id_map[n["id"]]]["parent_id"] = id_map[parent]
        if not self.nodes:
            self._add_node(self.subject, None, 400, 40)
        self._layout()

    def _add_node(self, name: str, parent_id, x=0.0, y=0.0):
        nid = self.next_id
        self.next_id += 1
        self.nodes[nid] = {"name": name, "parent_id": parent_id,
                           "x": x, "y": y}
        return nid

    # ---------------- ongedaan maken ----------------

    def _snapshot(self):
        return (copy.deepcopy(self.nodes), self.selected, self.next_id)

    def _push_undo(self, snap=None):
        self._undo.append(snap or self._snapshot())
        del self._undo[:-UNDO_MAX]
        self._redo.clear()

    def _restore(self, snap):
        self.nodes, self.selected, self.next_id = copy.deepcopy(snap[0]), snap[1], snap[2]
        self._save()
        self._update_matches()
        self._redraw()

    def undo(self):
        if not self._undo:
            self._set_status("Niets om ongedaan te maken.")
            return
        self._redo.append(self._snapshot())
        self._restore(self._undo.pop())
        self._set_status("Ongedaan gemaakt.")

    def redo(self):
        if not self._redo:
            self._set_status("Niets om opnieuw te doen.")
            return
        self._undo.append(self._snapshot())
        self._restore(self._redo.pop())
        self._set_status("Opnieuw gedaan.")

    # ---------------- layout & tekenen ----------------

    def _layout(self):
        """Automatische layout: bladeren naast elkaar, ouders gecentreerd."""
        kinderen = {}
        for nid, n in self.nodes.items():
            kinderen.setdefault(n["parent_id"], []).append(nid)

        info = {}   # nid -> (bladeenheid, xc-positie in eenheden)
        teller = [0.0]

        def meet(nid):
            kids = kinderen.get(nid, [])
            if not kids:
                info[nid] = (1.0, teller[0] + 0.5)
                teller[0] += 1.0
            else:
                totaal = 0.0
                for k in kids:
                    totaal += meet(k)[0]
                info[nid] = (totaal,
                             (info[kids[0]][1] + info[kids[-1]][1]) / 2)
            return info[nid]

        for w in sorted(kinderen.get(None, []), key=lambda k: k):
            meet(w)
        for nid, n in self.nodes.items():
            if nid in info:
                n["x"] = 60 + info[nid][1] * (NODE_W + GAP)
                diepte = 0
                p = n["parent_id"]
                while p is not None:
                    diepte += 1
                    p = self.nodes[p]["parent_id"] if p in self.nodes else None
                n["y"] = 40 + diepte * LEVEL_H
        self._redraw()

    def _redraw(self):
        c = self.canvas
        c.delete("all")
        p = theme.palette()
        v = self.view
        s = v.scale
        w, h = NODE_W * s, NODE_H * s
        cols = theme.branch_colors()
        for nid, n in self.nodes.items():
            par = n["parent_id"]
            if par is not None and par in self.nodes:
                x1, y1 = v.to_screen(self.nodes[par]["x"],
                                     self.nodes[par]["y"] + NODE_H / 2)
                x2, y2 = v.to_screen(n["x"], n["y"] - NODE_H / 2)
                punten = [c for xy in canvasview.elbow(x1, y1, x2, y2) for c in xy]
                bi = branch_index(self.nodes, nid)
                kleur = p["line"] if bi is None else cols[bi % len(cols)]
                c.create_line(*punten, fill=kleur, width=max(1, round(2 * s)),
                              smooth=True, splinesteps=16)
        for nid, n in self.nodes.items():
            sx, sy = v.to_screen(n["x"], n["y"])
            top = n["parent_id"] is None
            gekozen = nid == self.selected
            treffer = nid in self._matches
            if top:
                vulling, tekst = p["accent"], p["accent_fg"]
            else:
                vulling = p["match"] if treffer else p["node_fill"]
                tekst = p["text"]
            bi = branch_index(self.nodes, nid)
            tak = p["line"] if bi is None else cols[bi % len(cols)]
            if gekozen:
                rand, dikte = (p["text"] if top else p["accent"]), 3
            else:
                rand, dikte = (p["accent"] if top else tak), 2
            canvasview.round_rect(c, sx - w / 2, sy - h / 2, sx + w / 2,
                                  sy + h / 2, 10 * s, fill=vulling,
                                  outline=rand, width=dikte)
            naam = n["name"] if len(n["name"]) <= 60 else n["name"][:59] + "\u2026"
            c.create_text(sx, sy, text=naam, fill=tekst,
                          width=max(10, (NODE_W - 14) * s),
                          font=theme.scaled_font(s, bold=top), justify="center")
        self.zoom_label.config(text=f"{v.percent}%")
        self.count_label.config(text=f"{len(self.nodes)} knopen")

    # ---------------- weergave ----------------

    def _size(self):
        return max(100, self.canvas.winfo_width()), max(100, self.canvas.winfo_height())

    def fit_view(self, _poging=0):
        if self.canvas.winfo_width() < 50 and _poging < 10:
            # venster nog niet getekend: even wachten op de echte maat
            theme.after(self, 60, lambda: self.fit_view(_poging + 1))
            return
        bbox = map_bbox(self.nodes)
        if bbox:
            self.view.fit(bbox, *self._size())
            self._redraw()

    def zoom(self, factor, sx=None, sy=None):
        w, h = self._size()
        if self.view.zoom_at(factor, w / 2 if sx is None else sx,
                             h / 2 if sy is None else sy):
            self._redraw()

    def zoom_reset(self):
        w, h = self._size()
        self.view.zoom_at(1.0 / self.view.scale, w / 2, h / 2)
        self._redraw()

    def _scroll(self, dx, dy):
        self.view.pan(dx, dy)
        self._redraw()

    def center_on(self, nid):
        n = self.nodes.get(nid)
        if n:
            self.view.center_on(n["x"], n["y"], *self._size())
            self._redraw()

    # ---------------- interactie ----------------

    def _node_at(self, wx: float, wy: float):
        for nid in reversed(list(self.nodes)):
            n = self.nodes[nid]
            if abs(n["x"] - wx) <= NODE_W / 2 and abs(n["y"] - wy) <= NODE_H / 2:
                return nid
        return None

    def _on_press(self, event):
        self.canvas.focus_set()
        wx, wy = self.view.to_world(event.x, event.y)
        nid = self._node_at(wx, wy)
        self._drag = self._pan = self._pre_drag = None
        self._moved = False
        if nid is not None:
            self.selected = nid
            self._pre_drag = self._snapshot()
            self._drag = (nid, wx - self.nodes[nid]["x"], wy - self.nodes[nid]["y"])
        else:
            self.selected = None
            self._pan = (event.x, event.y)
        self._redraw()

    def _on_motion(self, event):
        if self._drag:
            nid, dx, dy = self._drag
            wx, wy = self.view.to_world(event.x, event.y)
            self.nodes[nid]["x"] = wx - dx
            self.nodes[nid]["y"] = wy - dy
            self._moved = True
            self._redraw()
        elif self._pan:
            self.view.pan(event.x - self._pan[0], event.y - self._pan[1])
            self._pan = (event.x, event.y)
            self._redraw()

    def _on_release(self, event):
        if self._drag and self._moved:
            self._push_undo(self._pre_drag)
            self._save()
        self._drag = self._pan = self._pre_drag = None
        self._moved = False

    def _on_double(self, event):
        wx, wy = self.view.to_world(event.x, event.y)
        nid = self._node_at(wx, wy)
        if nid is not None:
            self.selected = nid
            self.rename_selected()

    def _context(self, event):
        wx, wy = self.view.to_world(event.x, event.y)
        nid = self._node_at(wx, wy)
        if nid is None:
            return
        self.selected = nid
        self._redraw()
        self.ctx.tk_popup(event.x_root, event.y_root)

    # ---------------- opslaan ----------------

    def _save(self):
        """Sla op in databank-volgorde: ouders vóór kinderen."""
        volgorde = []
        seen = set()
        wachtrij = [nid for nid, n in self.nodes.items()
                    if n["parent_id"] is None]
        while wachtrij:
            nid = wachtrij.pop(0)
            if nid in seen:
                continue
            seen.add(nid)
            volgorde.append(nid)
            wachtrij.extend(children_of(self.nodes, nid))
        for nid in self.nodes:
            if nid not in seen:
                volgorde.append(nid)
        idx = {nid: i for i, nid in enumerate(volgorde)}
        plat = [{"name": self.nodes[nid]["name"],
                 "parent_id": None if self.nodes[nid]["parent_id"] is None
                 else idx[self.nodes[nid]["parent_id"]]} for nid in volgorde]
        study.save_nodes(self.subject, plat)

    # ---------------- bewerken ----------------

    def _ask(self, title, prompt, initial=""):
        tekst = theme.ask_string(self, title, prompt, initial=initial)
        if tekst is None or not tekst.strip():
            return None
        return tekst.strip()

    def _place_new_child(self, ouder_id):
        ouder = self.nodes[ouder_id]
        broers = children_of(self.nodes, ouder_id)
        x = (self.nodes[broers[-1]]["x"] + NODE_W + GAP) if broers else ouder["x"]
        return x, ouder["y"] + LEVEL_H

    def add_child(self):
        if self.selected is None:
            messagebox.showinfo("Mindmap", "Klik eerst op een knoop om een "
                                           "onderliggend punt aan te maken.",
                                parent=self)
            return
        naam = self._ask("Kind toevoegen", "Tekst van de nieuwe knoop:")
        if not naam:
            return
        self._push_undo()
        x, y = self._place_new_child(self.selected)
        self.selected = self._add_node(naam, self.selected, x, y)
        self._save()
        self._redraw()

    def add_sibling(self):
        if self.selected is None:
            return
        ouder = self.nodes[self.selected]["parent_id"]
        if ouder is None:
            self.add_top()
            return
        naam = self._ask("Zusje toevoegen", "Tekst van de nieuwe knoop:")
        if not naam:
            return
        self._push_undo()
        x, y = self._place_new_child(ouder)
        self.selected = self._add_node(naam, ouder, x, y)
        self._save()
        self._redraw()

    def add_top(self):
        naam = self._ask("Topniveau toevoegen", "Tekst:")
        if not naam:
            return
        self._push_undo()
        rechts = max((n["x"] for n in self.nodes.values()
                      if n["parent_id"] is None), default=-NODE_W)
        self.selected = self._add_node(naam, None, rechts + NODE_W + GAP, 40)
        self._save()
        self._redraw()

    def rename_selected(self):
        if self.selected is None:
            return
        nieuw = self._ask("Hernoemen", "Nieuwe tekst:",
                          self.nodes[self.selected]["name"])
        if nieuw and nieuw != self.nodes[self.selected]["name"]:
            self._push_undo()
            self.nodes[self.selected]["name"] = nieuw
            self._save()
            self._update_matches()
            self._redraw()

    def delete_node(self):
        if self.selected is None:
            return
        self._push_undo()
        weg = {self.selected}
        veranderd = True
        while veranderd:
            veranderd = False
            for nid, n in self.nodes.items():
                if n["parent_id"] in weg and nid not in weg:
                    weg.add(nid)
                    veranderd = True
        for nid in weg:
            self.nodes.pop(nid, None)
        self.selected = None
        if not self.nodes:
            self._add_node(self.subject, None, 400, 40)
        self._save()
        self._update_matches()
        self._redraw()

    def tidy(self):
        """Opnieuw netjes indelen (kan ongedaan gemaakt worden)."""
        self._push_undo()
        self._layout()
        self._save()
        self.fit_view()

    # ---------------- navigeren met toetsen ----------------

    def _step(self, richting):
        if not self.nodes:
            return
        if self.selected is None:
            top = children_of(self.nodes, None)
            self.selected = top[0] if top else None
        else:
            n = self.nodes[self.selected]
            if richting == "up":
                if n["parent_id"] is not None:
                    self.selected = n["parent_id"]
            elif richting == "down":
                kids = children_of(self.nodes, self.selected)
                if kids:
                    self.selected = kids[0]
            else:
                broers = children_of(self.nodes, n["parent_id"])
                i = broers.index(self.selected)
                j = i - 1 if richting == "left" else i + 1
                if 0 <= j < len(broers):
                    self.selected = broers[j]
        self._redraw()

    # ---------------- zoeken ----------------

    def focus_search(self):
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, tk.END)

    def _update_matches(self):
        zoek = self.search_var.get().strip().lower()
        if zoek:
            self._matches = [nid for nid in children_walk(self.nodes)
                             if zoek in self.nodes[nid]["name"].lower()]
        else:
            self._matches = []
        if hasattr(self, "status"):
            if zoek:
                self._set_status(f"{len(self._matches)} treffer"
                                 f"{'s' if len(self._matches) != 1 else ''} voor '{zoek}'")
        if hasattr(self, "canvas"):
            self._redraw()

    def _next_match(self, event=None):
        if not self._matches:
            return "break"
        if self.selected in self._matches:
            i = (self._matches.index(self.selected) + 1) % len(self._matches)
        else:
            i = 0
        self.selected = self._matches[i]
        self.center_on(self.selected)
        return "break"

    def _clear_search(self, event=None):
        self.search_var.set("")
        self.canvas.focus_set()
        return "break"

    # ---------------- exporteren en importeren ----------------

    def export_svg(self):
        svg = build_svg(self.nodes)
        if svg is None:
            return
        pad = filedialog.asksaveasfilename(
            parent=self, title="Mindmap exporteren", defaultextension=".svg",
            initialfile=f"mindmap-{study._safe_name(self.subject)}.svg",
            filetypes=[("SVG-afbeelding", "*.svg"), ("Alle bestanden", "*.*")])
        if pad:
            self._write(pad, svg)

    def export_text(self):
        pad = filedialog.asksaveasfilename(
            parent=self, title="Mindmap als tekstlijst opslaan",
            defaultextension=".txt",
            initialfile=f"mindmap-{study._safe_name(self.subject)}.txt",
            filetypes=[("Tekstbestand", "*.txt"), ("Alle bestanden", "*.*")])
        if pad:
            self._write(pad, nodes_to_outline(self.nodes))

    def _write(self, pad, tekst):
        try:
            with open(pad, "w", encoding="utf-8", newline="\n") as f:
                f.write(tekst)
            self._set_status(f"Opgeslagen: {pad}")
        except OSError as exc:
            messagebox.showerror("Opslaan mislukt", str(exc), parent=self)

    def import_text(self):
        pad = filedialog.askopenfilename(
            parent=self, title="Tekstlijst importeren",
            filetypes=[("Tekstbestand", "*.txt *.md"), ("Alle bestanden", "*.*")])
        if not pad:
            return
        try:
            with open(pad, encoding="utf-8-sig", errors="replace") as f:
                tekst = f.read()
        except OSError as exc:
            messagebox.showerror("Openen mislukt", str(exc), parent=self)
            return
        if not messagebox.askyesno(
                "Importeren", "De huidige mindmap wordt vervangen door de lijst "
                              "uit het bestand (je kunt dit ongedaan maken). Doorgaan?",
                parent=self):
            return
        if not self._apply_outline(tekst):
            messagebox.showinfo("Importeren", "Geen bruikbare regels gevonden.",
                                parent=self)

    def _apply_outline(self, tekst: str) -> bool:
        """Vervang de mindmap door een inspringende lijst. False als leeg."""
        boom = study.parse_outline(tekst)
        if not boom:
            return False
        self._push_undo()
        self.nodes.clear()
        self.next_id = 1
        ids = []
        for n in study.outline_to_nodes(boom):
            parent = n["parent_id"]
            ids.append(self._add_node(n["name"],
                                      None if parent is None else ids[parent],
                                      0, 0))
        self.selected = None
        self._layout()
        self._save()
        self.fit_view()
        return True

    # ---------------- AI (optioneel) ----------------

    def generate_ai(self):
        """Laat het lokale model een inspringende lijst genereren en bouw
        daar de mindmap uit op. Achtergrondthread; GUI-updates via GuiQueue."""
        if self._busy:
            return
        if not self.model_name:
            messagebox.showinfo("Mindmap genereren", study.NO_MODEL_MSG, parent=self)
            return
        topic = theme.ask_string(
            self, "Mindmap genereren",
            "Over welk onderwerp moet de mindmap gaan?\n(leeg = de vaknaam)",
            initial=self.subject)
        if topic is None:
            return
        topic = topic.strip() or self.subject
        self._busy = True
        self._set_status(f"Model denkt over '{topic}'... (kan even duren)")

        def runner():
            tekst = ""
            fout = ""
            try:
                llm = study.load_llm_sync(self.model_name)
                tekst = study.gen_outline_sync(llm, topic)
            except Exception as exc:
                errorlog.log_error("mindmap-ai", exc)
                fout = str(exc)
            self.gui_q.put(self._ai_done, topic, tekst, fout)

        threading.Thread(target=runner, daemon=True).start()

    def _ai_done(self, topic: str, tekst: str, fout: str):
        self._busy = False
        self._set_status("Klaar.")
        if fout:
            messagebox.showerror(
                "Mindmap genereren",
                f"Het model kon niet laden of antwoorden:\n{fout}", parent=self)
            return
        if not self._apply_outline(tekst):
            messagebox.showinfo(
                "Mindmap genereren",
                "Het model gaf geen bruikbare lijst. Probeer het nog eens "
                "of maak de mindmap met de knoppen zelf.", parent=self)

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
        theme.menu_item(m, "Opslaan als tekstlijst (.txt)...", self.export_text)
        theme.menu_item(m, "Tekstlijst importeren...", self.import_text)
        m.add_separator()
        theme.menu_item(m, "Sluiten", self.destroy, "W")

        m = menu("Bewerken")
        theme.menu_item(m, "Ongedaan maken", self.undo, "Z")
        theme.menu_item(m, "Opnieuw", self.redo, "Y")
        m.add_separator()
        theme.menu_item(m, "Kind toevoegen", self.add_child, shown="Tab")
        theme.menu_item(m, "Zusje toevoegen", self.add_sibling, shown="Insert")
        theme.menu_item(m, "Topniveau toevoegen", self.add_top)
        theme.menu_item(m, "Hernoemen", self.rename_selected, shown="Enter / F2")
        theme.menu_item(m, "Verwijderen", self.delete_node, shown="Delete")
        m.add_separator()
        theme.menu_item(m, "Zoeken", self.focus_search, "F")

        m = menu("Beeld")
        theme.menu_item(m, "Inzoomen", lambda: self.zoom(canvasview.ZOOM_STEP), "plus")
        theme.menu_item(m, "Uitzoomen", lambda: self.zoom(1 / canvasview.ZOOM_STEP), "minus")
        theme.menu_item(m, "Ware grootte (100%)", self.zoom_reset, "0")
        theme.menu_item(m, "Passend maken", self.fit_view, "9")
        theme.menu_item(m, "Netjes ordenen", self.tidy, "L")
        m.add_separator()
        theme.add_dark_toggle(m)

        m = menu("AI")
        theme.menu_item(m, "Genereer met AI...", self.generate_ai)

        m = menu("Help")
        theme.menu_item(m, "Sneltoetsen", self.show_shortcuts, shown="F1")

        self.ctx = tk.Menu(self, tearoff=False)
        theme.watch(self.ctx, lambda: theme.style_menu(self.ctx))
        self.ctx.add_command(label="Kind toevoegen", command=self.add_child)
        self.ctx.add_command(label="Zusje toevoegen", command=self.add_sibling)
        self.ctx.add_command(label="Hernoemen", command=self.rename_selected)
        self.ctx.add_separator()
        self.ctx.add_command(label="Verwijderen", command=self.delete_node)

    def _build(self):
        bar = ttk.Frame(self, style="Bar.TFrame", padding=(theme.px(12), theme.px(9)))
        bar.pack(fill=tk.X)
        for tekst, icon, cmd in (("Kind toevoegen", "plus", self.add_child),
                                 ("Topniveau", "tree", self.add_top),
                                 ("Hernoemen", None, self.rename_selected),
                                 ("Verwijderen", "trash", self.delete_node)):
            (theme.icon_button(bar, tekst, icon, cmd) if icon else
             ttk.Button(bar, text=tekst, style="Bar.TButton", command=cmd)).pack(
                side=tk.LEFT, padx=(0, 4))
        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y,
                                                    padx=8, pady=2)
        for tekst, cmd in (("Ordenen", self.tidy), ("Passend", self.fit_view)):
            ttk.Button(bar, text=tekst, style="Bar.TButton", command=cmd).pack(
                side=tk.LEFT, padx=(0, 2))
        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y,
                                                    padx=8, pady=2)
        theme.icon_button(bar, "Genereer met AI", "bolt",
                          self.generate_ai).pack(side=tk.LEFT)
        self.search_entry = ttk.Entry(bar, textvariable=self.search_var, width=22)
        self.search_entry.pack(side=tk.RIGHT)
        ttk.Label(bar, text="Zoeken:", style="Bar.TLabel").pack(side=tk.RIGHT,
                                                                padx=(0, 6))
        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X)

        sb = ttk.Frame(self, style="Bar.TFrame", padding=(theme.px(10), theme.px(3)))
        sb.pack(fill=tk.X, side=tk.BOTTOM)
        self.status = ttk.Label(sb, text="Slepen = verplaatsen, achtergrond slepen = "
                                         "schuiven, Ctrl+wiel = zoomen.",
                                style="Bar.TLabel", anchor="w")
        self.status.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.zoom_label = ttk.Label(sb, text="100%", style="Bar.TLabel", width=6,
                                    anchor="e")
        self.zoom_label.pack(side=tk.RIGHT)
        ttk.Separator(sb, orient=tk.VERTICAL).pack(side=tk.RIGHT, fill=tk.Y, padx=8)
        self.count_label = ttk.Label(sb, text="", style="Bar.TLabel")
        self.count_label.pack(side=tk.RIGHT)
        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X, side=tk.BOTTOM)

        self.canvas = tk.Canvas(self, takefocus=True)
        theme.watch(self.canvas, lambda: (theme.style_canvas(self.canvas),
                                          self._redraw()))
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=theme.px(10),
                         pady=theme.px(10))
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Double-Button-1>", self._on_double)
        for seq in theme.context_menu_events():
            self.canvas.bind(seq, self._context)
        canvasview.bind_wheel(self.canvas, self.zoom, self._scroll)
        self.canvas.bind("<Configure>", lambda e: self._redraw())

        self.search_var.trace_add("write", lambda *a: self._update_matches())
        self.search_entry.bind("<Return>", self._next_match)
        self.search_entry.bind("<Escape>", self._clear_search)

    def _bind_keys(self):
        c = self.canvas
        theme.bind_key(c, "<Tab>", self.add_child)
        theme.bind_key(c, "<Insert>", self.add_sibling)
        theme.bind_key(c, "<Return>", self.rename_selected)
        theme.bind_key(c, "<F2>", self.rename_selected)
        theme.bind_key(c, "<Delete>", self.delete_node)
        theme.bind_key(c, "<BackSpace>", self.delete_node)
        for sym, richting in (("Up", "up"), ("Down", "down"),
                              ("Left", "left"), ("Right", "right")):
            theme.bind_key(c, f"<{sym}>", lambda r=richting: self._step(r))
        theme.bind_accel(self, "z", self.undo)
        theme.bind_accel(self, "y", self.redo)
        theme.bind_accel(self, "Shift-Z", self.redo)
        theme.bind_accel(self, "f", self.focus_search)
        theme.bind_accel(self, "w", self.destroy)
        theme.bind_accel(self, "l", self.tidy)
        theme.bind_accel(self, "9", self.fit_view)
        theme.bind_accel(self, "0", self.zoom_reset)
        for seq in ("plus", "equal", "KP_Add"):
            theme.bind_accel(self, seq, lambda: self.zoom(canvasview.ZOOM_STEP))
        for seq in ("minus", "KP_Subtract"):
            theme.bind_accel(self, seq, lambda: self.zoom(1 / canvasview.ZOOM_STEP))
        theme.bind_accel(self, "Shift-D", theme.toggle_dark)
        theme.bind_key(self, "<F1>", self.show_shortcuts)

    def show_shortcuts(self):
        theme.show_shortcuts(self, [
            ("Tab", "Kind toevoegen aan de geselecteerde knoop"),
            ("Insert", "Knoop op hetzelfde niveau toevoegen"),
            ("Enter / F2 / dubbelklik", "Hernoemen"),
            ("Delete", "Knoop met onderliggende knopen verwijderen"),
            ("Pijltjestoetsen", "Door de boom lopen"),
            (theme.accel_label("Z"), "Ongedaan maken"),
            (theme.accel_label("Y"), "Opnieuw"),
            (theme.accel_label("F"), "Zoeken (Enter = volgende treffer)"),
            (theme.accel_label("plus") + " / " + theme.accel_label("minus"), "In- en uitzoomen"),
            ("Ctrl+muiswiel", "Zoomen op de muispositie"),
            ("Muiswiel / Shift+wiel", "Omhoog-omlaag / zijwaarts schuiven"),
            (theme.accel_label("0"), "Ware grootte (100%)"),
            (theme.accel_label("9"), "Passend maken"),
            (theme.accel_label("L"), "Netjes ordenen"),
            (theme.accel_label("Shift-D"), "Donkere modus aan/uit"),
            (theme.accel_label("W"), "Venster sluiten"),
        ])

    def _set_status(self, tekst):
        self.status.config(text=tekst)


def children_walk(nodes):
    """Knoop-id's in leesvolgorde (boom, van boven naar onder)."""
    resultaat = []

    def loop(pid, diepte):
        if diepte > 50:
            return
        for k in children_of(nodes, pid):
            resultaat.append(k)
            loop(k, diepte + 1)
    loop(None, 0)
    for k in nodes:
        if k not in resultaat:
            resultaat.append(k)
    return resultaat
