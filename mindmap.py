"""Mindmap-module - nieuwste versie - Windows .exe met auto-update.

Interactieve mindmap op een tkinter Canvas:
- knopen slepen met de muis
- dubbelklik = hernoemen, klik = selecteren
- knoppen: kind toevoegen, topniveau toevoegen, verwijderen, opruimen
- 'Genereer met AI': laat het geladen lokale model een inspringende
  lijst maken en zet die om in knopen (ook handmatig te gebruiken)

Opslag gebeurt per vak in de lokale database (study_nodes).
"""

import threading
import tkinter as tk
from tkinter import messagebox, simpledialog

import errorlog
import study

PURPLE = "#6d4aff"
PURPLE_DARK = "#5a3de6"
EDGE = "#e4e0f2"
NODE_W = 150
NODE_H = 44
LEVEL_H = 110


class MindmapWindow(tk.Toplevel):
    def __init__(self, master, subject: str, model_name: str):
        super().__init__(master)
        self.title(f"Mindmap - {subject}")
        self.geometry("900x620")
        self.configure(bg="#f4f2fa")
        self.subject = subject
        self.model_name = model_name
        self.nodes = {}          # id -> {"name", "parent_id", "x", "y"}
        self.next_id = 1
        self.selected = None
        self._drag = None        # (node_id, dx, dy)
        self._busy = False
        self._build()
        self._load()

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
                n["x"] = 60 + info[nid][1] * (NODE_W + 24)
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
        for nid, n in self.nodes.items():
            p = n["parent_id"]
            if p is not None and p in self.nodes:
                c.create_line(self.nodes[p]["x"], self.nodes[p]["y"] + NODE_H / 2,
                              n["x"], n["y"] - NODE_H / 2,
                              fill="#b8a8f0", width=2)
        for nid, n in self.nodes.items():
            is_sel = (nid == self.selected)
            is_top = n["parent_id"] is None
            kleur = PURPLE_DARK if is_top else "#efe9ff"
            tekstkleur = "white" if is_top else "#23202b"
            c.create_rectangle(n["x"] - NODE_W / 2, n["y"] - NODE_H / 2,
                               n["x"] + NODE_W / 2, n["y"] + NODE_H / 2,
                               fill=kleur, outline=PURPLE if is_sel else EDGE,
                               width=2 if is_sel else 1,
                               tags=(f"node{nid}",))
            c.create_text(n["x"], n["y"], text=n["name"][:28],
                          font=("Segoe UI", 9, "bold") if is_top
                          else ("Segoe UI", 9),
                          fill=tekstkleur, width=NODE_W - 14,
                          tags=(f"node{nid}",))

    # ---------------- interactie ----------------

    def _node_at(self, x: float, y: float):
        for nid, n in self.nodes.items():
            if abs(n["x"] - x) <= NODE_W / 2 and abs(n["y"] - y) <= NODE_H / 2:
                return nid
        return None

    def _on_press(self, event):
        nid = self._node_at(event.x, event.y)
        if nid is not None:
            self.selected = nid
            self._drag = (nid, event.x - self.nodes[nid]["x"],
                          event.y - self.nodes[nid]["y"])
        else:
            self.selected = None
        self._redraw()

    def _on_motion(self, event):
        if not self._drag:
            return
        nid, dx, dy = self._drag
        self.nodes[nid]["x"] = max(NODE_W / 2, event.x - dx)
        self.nodes[nid]["y"] = max(NODE_H / 2, event.y - dy)
        self._redraw()

    def _on_release(self, event):
        if self._drag:
            self._drag = None
            self._save()

    def _on_double(self, event):
        nid = self._node_at(event.x, event.y)
        if nid is None:
            return
        nieuw = simpledialog.askstring("Hernoemen", "Nieuwe tekst:",
                                       initialvalue=self.nodes[nid]["name"],
                                       parent=self)
        if nieuw and nieuw.strip():
            self.nodes[nid]["name"] = nieuw.strip()
            self._save()
            self._redraw()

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
            kinderen = sorted(
                (k for k, v in self.nodes.items() if v["parent_id"] == nid),
                key=lambda k: self.nodes[k]["x"])
            wachtrij.extend(kinderen)
        for nid in self.nodes:
            if nid not in seen:
                volgorde.append(nid)
        idx = {nid: i for i, nid in enumerate(volgorde)}
        plat = [{"name": self.nodes[nid]["name"],
                 "parent_id": None if self.nodes[nid]["parent_id"] is None
                 else idx[self.nodes[nid]["parent_id"]]} for nid in volgorde]
        study.save_nodes(self.subject, plat)

    # ---------------- knoppen ----------------

    def add_child(self):
        if self.selected is None:
            messagebox.showinfo("Mindmap", "Klik eerst op een knoop om een "
                                           "onderliggend punt aan te maken.")
            return
        naam = simpledialog.askstring("Kind toevoegen",
                                      "Tekst van de nieuwe knoop:",
                                      parent=self)
        if not naam or not naam.strip():
            return
        ouder = self.nodes[self.selected]
        nid = self._add_node(naam.strip(), self.selected,
                             ouder["x"], ouder["y"] + LEVEL_H)
        self.selected = nid
        self._save()
        self._redraw()

    def add_top(self):
        naam = simpledialog.askstring("Topniveau toevoegen", "Tekst:",
                                      parent=self)
        if not naam or not naam.strip():
            return
        nid = self._add_node(naam.strip(), None, 80, 40)
        self.selected = nid
        self._layout()
        self._save()

    def delete_node(self):
        if self.selected is None:
            return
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
        self._layout()
        self._save()

    def generate_ai(self):
        """Laat het lokale model een inspringende lijst genereren en bouw
        daar de mindmap uit op. Achtergrondthread; GUI-updates via GuiQueue."""
        if self._busy:
            return
        topic = simpledialog.askstring(
            "Mindmap genereren",
            "Over welk onderwerp moet de mindmap gaan?\n"
            "(leeg = de vaknaam)",
            initialvalue=self.subject, parent=self)
        if topic is None:
            return
        topic = topic.strip() or self.subject
        self._busy = True
        self.status.config(text=f"Model denkt over '{topic}'... (kan even duren)")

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
        self.status.config(text="Klaar.")
        if fout:
            messagebox.showerror(
                "Mindmap genereren",
                f"Het model kon niet laden of antwoorden:\n{fout}")
            return
        boom = study.parse_outline(tekst)
        if not boom:
            messagebox.showinfo(
                "Mindmap genereren",
                "Het model gaf geen bruikbare lijst. Probeer het nog eens "
                "of maak de mindmap met de knoppen zelf.")
            return
        self.nodes.clear()
        self.next_id = 1
        plat = study.outline_to_nodes(boom)
        for n in plat:
            parent = n["parent_id"]
            self._add_node(n["name"],
                           None if parent is None else parent,
                           0, 0)
        self._layout()
        self._save()

    # ---------------- opbouw ----------------

    def _build(self):
        top = tk.Frame(self, bg="#f4f2fa")
        top.pack(fill=tk.X, padx=12, pady=(10, 4))
        for tekst, cmd, primair in (
            ("+ Kind", self.add_child, False),
            ("+ Topniveau", self.add_top, False),
            ("Verwijder", self.delete_node, False),
            ("Ruim op (layout)", self._layout, False),
            ("Genereer met AI", self.generate_ai, True),
        ):
            tk.Button(top, text=tekst, command=cmd, bd=0, cursor="hand2",
                      font=("Segoe UI", 9, "bold") if primair
                      else ("Segoe UI", 9),
                      fg="white" if primair else "#23202b",
                      bg=PURPLE if primair else "#f0edfa",
                      activebackground=PURPLE_DARK if primair else "#e2dcf5",
                      activeforeground="white" if primair else "#23202b",
                      padx=10, pady=4).pack(side=tk.LEFT, padx=(0, 6))
        hint = tk.Label(top, text="Slepen = verplaatsen - dubbelklik = hernoemen",
                        font=("Segoe UI", 8), bg="#f4f2fa", fg="#6f6a80")
        hint.pack(side=tk.RIGHT)

        self.canvas = tk.Canvas(self, bg="white", highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 4))
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_motion)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Double-Button-1>", self._on_double)

        self.status = tk.Label(self, text="Klaar.", font=("Segoe UI", 9),
                               bg="#eceaf4", fg="#6f6a80", anchor="w")
        self.status.pack(fill=tk.X, side=tk.BOTTOM)

        self.gui_q = __import__("githread").GuiQueue()
        self._poll_queue()

    def _poll_queue(self):
        self.gui_q.poll()
        self.after(200, self._poll_queue)
