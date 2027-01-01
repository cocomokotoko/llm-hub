"""Studie-module - Windows, macOS en Linux, met auto-update.

Leer je schoolstof met LLM Hub:
- Notities per vak (opgeslagen in dezelfde lokale SQLite-database),
  met zoeken, bewerken en exporteren
- Flashcards: maken, zoeken, bewerken en overhoren met het toetsenbord
- AI-hulp: vraag uitleg aan het geladen model (alleen hiervoor is een
  model nodig; de rest werkt zonder)
- Mindmap: open MindmapWindow (mindmap.py) per vak
- Database-mindmap: live weergave van de tabellen (dbgraph.py)

De tabellen (study_notes, study_cards, study_nodes) worden hier
gemaakt; de rest van de database (models, kv, notes, vectors) blijft
ongewijzigd.
"""

import csv
import os
import random
import re
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import db
import errorlog
import theme
from githread import GuiQueue


def ensure_study_tables(conn):
    conn.executescript("""
    CREATE TABLE IF NOT EXISTS study_notes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        text TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS study_cards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        question TEXT NOT NULL,
        answer TEXT NOT NULL,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    );
    CREATE TABLE IF NOT EXISTS study_nodes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        name TEXT NOT NULL,
        parent_id INTEGER
    );
    """)
    conn.commit()


# ---------------- notities ----------------

def list_subjects(conn):
    ensure_study_tables(conn)  # op een verse database bestaan de tabellen nog niet
    vakken = set()
    for tabel in ("study_notes", "study_cards", "study_nodes"):
        for row in conn.execute(f"SELECT DISTINCT subject FROM {tabel}"):
            vakken.add(row[0])
    return sorted(vakken)


def add_note(subject: str, text: str) -> int:
    conn = db.connect()
    ensure_study_tables(conn)
    cur = conn.execute("INSERT INTO study_notes (subject, text) VALUES (?, ?)",
                       (subject, text))
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def update_note(note_id: int, text: str):
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("UPDATE study_notes SET text = ? WHERE id = ?", (text, note_id))
    conn.commit()
    conn.close()


def list_notes(subject: str):
    conn = db.connect()
    ensure_study_tables(conn)
    rows = conn.execute(
        "SELECT id, created_at, text FROM study_notes WHERE subject = ? "
        "ORDER BY id DESC", (subject,)).fetchall()
    conn.close()
    return [(r["id"], r["created_at"], r["text"]) for r in rows]


def delete_note(note_id: int):
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("DELETE FROM study_notes WHERE id = ?", (note_id,))
    conn.commit()
    conn.close()


def notes_as_text(subject: str) -> str:
    """Alle notities van een vak als leesbare tekst (oudste eerst)."""
    delen = [f"Notities - {subject}", "=" * (11 + len(subject))]
    for _id, moment, text in reversed(list_notes(subject)):
        delen.append(f"\n[{(moment or '')[:10]}]\n{text}\n\n----")
    return "\n".join(delen) + "\n"


# ---------------- flashcards ----------------

def add_card(subject: str, question: str, answer: str) -> int:
    conn = db.connect()
    ensure_study_tables(conn)
    cur = conn.execute("INSERT INTO study_cards (subject, question, answer) "
                       "VALUES (?, ?, ?)", (subject, question, answer))
    conn.commit()
    new_id = cur.lastrowid
    conn.close()
    return new_id


def update_card(card_id: int, question: str, answer: str):
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("UPDATE study_cards SET question = ?, answer = ? WHERE id = ?",
                 (question, answer, card_id))
    conn.commit()
    conn.close()


def list_cards(subject: str):
    conn = db.connect()
    ensure_study_tables(conn)
    rows = conn.execute(
        "SELECT id, question, answer FROM study_cards WHERE subject = ? "
        "ORDER BY id DESC", (subject,)).fetchall()
    conn.close()
    return [(r["id"], r["question"], r["answer"]) for r in rows]


def random_card(subject: str, exclude_id=None):
    """Willekeurige kaart; met meerdere kaarten nooit direct dezelfde."""
    kaarten = list_cards(subject)
    if exclude_id is not None and len(kaarten) > 1:
        kaarten = [k for k in kaarten if k[0] != exclude_id]
    return random.choice(kaarten) if kaarten else None


def delete_card(card_id: int):
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("DELETE FROM study_cards WHERE id = ?", (card_id,))
    conn.commit()
    conn.close()


def export_cards_csv(subject: str, path: str):
    """Flashcards als CSV (puntkomma, UTF-8 met BOM: opent goed in Excel)."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        schrijver = csv.writer(f, delimiter=";")
        schrijver.writerow(["Vraag", "Antwoord"])
        for _id, vraag, antwoord in reversed(list_cards(subject)):
            schrijver.writerow([vraag, antwoord])


# ---------------- mindmap-opslag ----------------

def get_nodes(subject: str):
    """Geeft lijst van dicts: id, name, parent_id (= id van de ouder-rij).

    In de database is parent_id de POSITIE (0-gebaseerd) van de ouder binnen
    het vak, in de volgorde van opslaan; id's lopen door (AUTOINCREMENT) en
    zeggen daar niets over. Hier wordt dat omgezet naar echte rij-id's, zodat
    ook al bewaarde mindmaps weer de juiste structuur krijgen.
    """
    conn = db.connect()
    ensure_study_tables(conn)
    rows = conn.execute(
        "SELECT id, name, parent_id FROM study_nodes WHERE subject = ? "
        "ORDER BY id", (subject,)).fetchall()
    conn.close()
    ids = [r[0] for r in rows]
    return [{"id": r[0], "name": r[1],
             "parent_id": ids[r[2]] if r[2] is not None and 0 <= r[2] < len(ids)
             else None} for r in rows]


def save_nodes(subject: str, nodes):
    """nodes: lijst dicts met name en parent_id (of None voor topniveau).

    parent_id is de positie van de ouder in deze lijst (ouders komen eerst).
    """
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("DELETE FROM study_nodes WHERE subject = ?", (subject,))
    for n in nodes:
        conn.execute("INSERT INTO study_nodes (subject, name, parent_id) "
                     "VALUES (?, ?, ?)", (subject, n["name"], n["parent_id"]))
    conn.commit()
    conn.close()


def parse_outline(text: str):
    """Zet een inspringende (bullet-)lijst om naar een boom: [[naam, kinderen]]

    Werkt met 2+ spaties, tabs en bullets (-, *, •) - kleine modellen
    leveren vaak rommelige markdown, daarom tolerant parsen.
    """
    wortel = []
    stapel = [(-1, wortel)]  # (diepte, lijst)
    for regel in text.splitlines():
        if not regel.strip():
            continue
        inspring = len(regel) - len(regel.lstrip(" \t"))
        diepte = inspring // 2 + (1 if inspring % 2 else 0)
        naam = regel.strip()
        naam = re.sub(r"^[-*••]+\s*", "", naam)
        naam = re.sub(r"^\d+[.)]\s*", "", naam)
        naam = naam.strip("`# ")
        if not naam:
            continue
        while stapel and stapel[-1][0] >= diepte:
            stapel.pop()
        if not stapel:
            stapel = [(-1, wortel)]
        kind = [naam, []]
        stapel[-1][1].append(kind)
        stapel.append((diepte, kind[1]))
    return wortel


def outline_to_nodes(boom):
    """Boom -> platte lijst met parent-indices, zoals save_nodes verwacht."""
    nodes = []

    def loop(kinderen, parent_index):
        for naam, sub in kinderen:
            idx = len(nodes)
            nodes.append({"name": naam,
                          "parent_id": None if parent_index is None else parent_index})
            loop(sub, idx)
    loop(boom, None)
    return nodes


OUTLINE_PROMPT = ("Maak een compact mindmap-overzicht over: {topic}.\n"
                  "Geef ALLEEN een inspringende lijst (2 spaties per niveau), "
                  "maximaal 3 niveaus en maximaal 15 regels. Geen nummering, "
                  "geen inleiding, geen uitleg. In het Nederlands.")

STUDY_PROMPT = ("Je bent een vriendelijke studie-assistent voor school. "
                "Leg leerstof kort en duidelijk uit in het Nederlands, met "
                "kleine voorbeelden. Antwoord altijd direct in platte tekst, "
                "zonder tools en zonder JSON.")

NO_MODEL_MSG = ("Er is nog geen model geïnstalleerd. Installeer eerst een "
                "preset op het startscherm; notities, flashcards en mindmaps "
                "werken ook zonder model.")


def load_llm_sync(model_name):
    """Laad het model in een achtergrondthread (zware llama_cpp-import)."""
    if not model_name:
        raise RuntimeError(NO_MODEL_MSG)
    from chat_window import prepare_dll_paths
    prepare_dll_paths()
    conn = db.connect()
    pad = db.get_model_path(conn, model_name)
    conn.close()
    if pad is None or not os.path.isfile(pad):
        raise RuntimeError("modelbestand niet gevonden - installeer het model opnieuw")
    from llama_cpp import Llama
    return Llama(model_path=pad, n_ctx=4096,
                 n_threads=max(1, os.cpu_count() - 1), verbose=False)


def ask_ai_sync(llm, vraag: str) -> str:
    out = llm.create_chat_completion(
        messages=[{"role": "system", "content": STUDY_PROMPT},
                  {"role": "user", "content": vraag}],
        max_tokens=512)
    return (out["choices"][0]["message"]["content"] or "").strip()


def gen_outline_sync(llm, topic: str) -> str:
    out = llm.create_chat_completion(
        messages=[{"role": "user", "content": OUTLINE_PROMPT.format(topic=topic)}],
        max_tokens=400)
    return (out["choices"][0]["message"]["content"] or "").strip()


# ---------------- GUI ----------------

SHORTCUTS = [
    (theme.accel_label("1") + " / 2 / 3", "Tabblad Notities / Flashcards / AI-hulp"),
    (theme.accel_label("N"), "Nieuwe notitie of flashcard"),
    (theme.accel_label("Return"), "Opslaan"),
    ("Delete", "Geselecteerde notitie of kaart verwijderen"),
    (theme.accel_label("F"), "Zoeken in de lijst"),
    ("Esc", "Zoekveld leegmaken"),
    ("Spatie", "Overhoren: antwoord tonen"),
    ("Pijl rechts", "Overhoren: wist ik"),
    ("Pijl links", "Overhoren: nog niet"),
    (theme.accel_label("M"), "Mindmap openen"),
    (theme.accel_label("Shift-M"), "Database-mindmap openen"),
    (theme.accel_label("Shift-D"), "Donkere modus aan/uit"),
    (theme.accel_label("W"), "Venster sluiten"),
]


def _safe_name(tekst: str) -> str:
    return re.sub(r"[^\w.-]+", "_", tekst).strip("_") or "vak"


class StudyWindow(tk.Toplevel):
    def __init__(self, master, model_name):
        super().__init__(master)
        self.title("Studie" + (f" - {model_name}" if model_name else ""))
        self.geometry(f"{theme.px(940)}x{theme.px(680)}")
        self.minsize(theme.px(740), theme.px(540))
        theme.window(self)
        self.model_name = model_name
        self._llm = None
        self._llm_lock = threading.Lock()
        self._busy = False
        self.gui_q = GuiQueue()
        self._notes = []
        self._cards = []
        self._subject_shown = None
        self._note_loaded = (None, "")   # (id of None voor nieuw, tekst)
        self._card_loaded = None         # id of None
        self._note_desc = True           # nieuwste bovenaan
        self._suppress = False
        self._quiz_huidige = None
        self._quiz_goed = 0
        self._quiz_fout = 0
        self._poll_queue()
        self._build_menu()
        self._build()
        self._bind_keys()

    def _poll_queue(self):
        if not self.winfo_exists():
            return
        self.gui_q.poll()
        theme.after(self, 200, self._poll_queue)

    def _vak(self):
        return (self.vak_combo.get() or "Algemeen").strip() or "Algemeen"

    # ---------------- menu en toetsen ----------------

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
        theme.menu_item(m, "Notities exporteren (.txt)...", self.export_notes)
        theme.menu_item(m, "Flashcards exporteren (.csv)...", self.export_cards)
        m.add_separator()
        theme.menu_item(m, "Sluiten", self.destroy, "W")

        m = menu("Bewerken")
        theme.menu_item(m, "Nieuw", self.new_current, "N")
        theme.menu_item(m, "Opslaan", self.save_current, "Return")
        theme.menu_item(m, "Verwijderen", self.delete_current, shown="Delete")
        m.add_separator()
        theme.menu_item(m, "Zoeken", self.focus_search, "F")

        m = menu("Tabblad")
        theme.menu_item(m, "Notities", lambda: self.nb.select(0), "1")
        theme.menu_item(m, "Flashcards", lambda: self.nb.select(1), "2")
        theme.menu_item(m, "AI-hulp", lambda: self.nb.select(2), "3")

        m = menu("Mindmap")
        theme.menu_item(m, "Mindmap van dit vak openen", self.open_mindmap, "M")
        theme.menu_item(m, "Database-mindmap openen", self.open_dbgraph, "Shift-M")

        theme.view_menu(bar)

        m = menu("Help")
        theme.menu_item(m, "Sneltoetsen",
                        lambda: theme.show_shortcuts(self, SHORTCUTS), shown="F1")

    def _bind_keys(self):
        theme.bind_accel(self, "w", self.destroy)
        theme.bind_accel(self, "1", lambda: self.nb.select(0))
        theme.bind_accel(self, "2", lambda: self.nb.select(1))
        theme.bind_accel(self, "3", lambda: self.nb.select(2))
        theme.bind_accel(self, "n", self.new_current)
        theme.bind_accel(self, "Return", self.save_current)
        theme.bind_accel(self, "f", self.focus_search)
        theme.bind_accel(self, "m", self.open_mindmap)
        theme.bind_accel(self, "Shift-M", self.open_dbgraph)
        theme.bind_key(self, "<F1>",
                       lambda: theme.show_shortcuts(self, SHORTCUTS))
        theme.bind_view_keys(self)

    def _tab(self):
        return self.nb.index(self.nb.select())

    def new_current(self):
        if self._tab() == 0:
            self.new_note()
        elif self._tab() == 1:
            self.new_card()

    def save_current(self):
        if self._tab() == 0:
            self.save_note()
        elif self._tab() == 1:
            self.save_card()
        else:
            self.ai_send()

    def delete_current(self):
        if self._tab() == 0:
            self.del_note()
        elif self._tab() == 1:
            self.del_card()

    def focus_search(self):
        entry = (self.note_search, self.card_search)[min(self._tab(), 1)]
        if self._tab() <= 1:
            entry.focus_set()
            entry.selection_range(0, tk.END)

    # ---------------- opbouw ----------------

    def _build(self):
        top = ttk.Frame(self, padding=(theme.px(12), theme.px(10), theme.px(12), 0))
        top.pack(fill=tk.X)
        ttk.Label(top, text="Vak:").pack(side=tk.LEFT)
        conn = db.connect()
        vakken = list_subjects(conn)
        conn.close()
        self.vak_combo = ttk.Combobox(top, values=vakken or ["Algemeen"], width=26)
        self.vak_combo.current(0)
        self.vak_combo.pack(side=tk.LEFT, padx=(6, 4))
        self.vak_combo.bind("<<ComboboxSelected>>", lambda e: self._on_subject())
        self.vak_combo.bind("<Return>", lambda e: self._on_subject())
        theme.icon_button(top, "Database-mindmap", "db", self.open_dbgraph,
                          style="TButton", bg="surface2", fg="text").pack(
            side=tk.RIGHT, padx=(6, 0))
        theme.icon_button(top, "Mindmap openen", "tree", self.open_mindmap,
                          style="TButton", bg="surface2", fg="text").pack(side=tk.RIGHT)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill=tk.BOTH, expand=True, padx=theme.px(12),
                     pady=(theme.px(10), theme.px(12)))
        pad = theme.px(10)
        self.tab_notities = ttk.Frame(self.nb, padding=pad)
        self.tab_kaarten = ttk.Frame(self.nb, padding=pad)
        self.tab_ai = ttk.Frame(self.nb, padding=pad)
        self.nb.add(self.tab_notities, text="Notities")
        self.nb.add(self.tab_kaarten, text="Flashcards")
        self.nb.add(self.tab_ai, text="AI-hulp")
        self._build_notities()
        self._build_kaarten()
        self._build_ai()
        self.refresh_all()

    def _list_with_filter(self, parent, var, columns, widths):
        """Zoekveld + lijst met schuifbalk. Geeft (entry, count_label, tree)."""
        rij = ttk.Frame(parent)
        rij.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(rij, text="Zoeken:").pack(side=tk.LEFT)
        entry = ttk.Entry(rij, textvariable=var)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(6, 0))
        count = ttk.Label(rij, style="Muted.TLabel")
        count.pack(side=tk.RIGHT, padx=(8, 0))
        box = ttk.Frame(parent)
        box.pack(fill=tk.BOTH, expand=True)
        tree = ttk.Treeview(box, columns=[c[0] for c in columns],
                            show="headings", selectmode="browse")
        for (cid, titel), breedte in zip(columns, widths):
            tree.heading(cid, text=titel, anchor="w")
            tree.column(cid, width=theme.px(breedte), anchor="w",
                        stretch=(cid == columns[-1][0]))
        sb = ttk.Scrollbar(box, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        entry.bind("<Escape>", lambda e: (var.set(""), tree.focus_set(), "break")[2])
        return entry, count, tree

    # ---- notities ----
    def _build_notities(self):
        pw = ttk.PanedWindow(self.tab_notities, orient=tk.VERTICAL)
        pw.pack(fill=tk.BOTH, expand=True)
        boven = ttk.Frame(pw)
        onder = ttk.Frame(pw, padding=(0, theme.px(8), 0, 0))
        pw.add(boven, weight=3)
        pw.add(onder, weight=2)

        self.note_filter = tk.StringVar()
        self.note_search, self.note_count, self.note_tree = self._list_with_filter(
            boven, self.note_filter, [("datum", "Datum"), ("tekst", "Notitie")],
            [100, 500])
        self.note_tree.heading("datum", command=self._toggle_note_order)
        self.note_tree.bind("<<TreeviewSelect>>", self._on_note_select)
        self.note_tree.bind("<Delete>", lambda e: self.del_note())
        self.note_filter.trace_add("write", lambda *a: self._fill_notes())

        kop = ttk.Frame(onder)
        kop.pack(fill=tk.X, pady=(0, 6))
        self.note_title = ttk.Label(kop, text="Nieuwe notitie", style="Bold.TLabel")
        self.note_title.pack(side=tk.LEFT)
        ttk.Button(kop, text="Verwijderen", style="Danger.TButton",
                   command=self.del_note).pack(side=tk.RIGHT)
        ttk.Button(kop, text="Opslaan", style="Accent.TButton",
                   command=self.save_note).pack(side=tk.RIGHT, padx=6)
        ttk.Button(kop, text="Nieuw", command=self.new_note).pack(side=tk.RIGHT)
        frame, self.note_box = theme.scrolled_text(onder, height=6)
        frame.pack(fill=tk.BOTH, expand=True)

    def _toggle_note_order(self):
        self._note_desc = not self._note_desc
        self._fill_notes()

    def _fill_notes(self):
        zoek = self.note_filter.get().strip().lower()
        lijst = [n for n in self._notes if zoek in n[2].lower()]
        if not self._note_desc:
            lijst = list(reversed(lijst))
        tree = self.note_tree
        self._suppress = True
        tree.delete(*tree.get_children())
        for nid, moment, text in lijst:
            eerste = " ".join(text.split())[:140]
            tree.insert("", tk.END, iid=f"n{nid}",
                        values=((moment or "")[:10], eerste))
        if self._note_loaded[0] is not None and tree.exists(f"n{self._note_loaded[0]}"):
            tree.selection_set(f"n{self._note_loaded[0]}")
        self._suppress = False
        pijl = " ▼" if self._note_desc else " ▲"
        tree.heading("datum", text="Datum" + pijl)
        totaal = len(self._notes)
        self.note_count.config(text=(f"{len(lijst)} van {totaal}" if zoek
                                     else f"{totaal} notitie{'s' if totaal != 1 else ''}"))

    def _note_dirty(self):
        huidig = self.note_box.get("1.0", "end-1c").strip()
        return huidig != self._note_loaded[1].strip()

    def _confirm_note_switch(self, subject=None):
        """True als doorgaan mag (geen wijzigingen, of opgeslagen/weggegooid).

        subject: vak waarin een nieuwe notitie dan bewaard wordt (standaard
        het vak dat nu in de keuzelijst staat).
        """
        if not self._note_dirty():
            return True
        antwoord = messagebox.askyesnocancel(
            "Notitie", "Er zijn niet-opgeslagen wijzigingen. Opslaan?", parent=self)
        if antwoord is None:
            return False
        if antwoord:
            self.save_note(subject)
        return True

    def _on_note_select(self, event=None):
        if self._suppress:
            return
        sel = self.note_tree.selection()
        if not sel:
            return
        nid = int(sel[0][1:])
        if self._note_loaded[0] == nid:
            return
        if not self._confirm_note_switch():
            self._suppress = True
            if self._note_loaded[0] is not None and self.note_tree.exists(
                    f"n{self._note_loaded[0]}"):
                self.note_tree.selection_set(f"n{self._note_loaded[0]}")
            else:
                self.note_tree.selection_remove(sel)
            self._suppress = False
            return
        for i, moment, text in self._notes:
            if i == nid:
                self._load_note(nid, moment, text)
                break

    def _load_note(self, nid, moment, text):
        self.note_box.delete("1.0", tk.END)
        self.note_box.insert("1.0", text)
        self.note_box.edit_reset()
        self._note_loaded = (nid, text)
        self.note_title.config(text=f"Notitie van {(moment or '')[:10]}")

    def new_note(self):
        if not self._confirm_note_switch():
            return
        self.note_box.delete("1.0", tk.END)
        self._note_loaded = (None, "")
        self.note_title.config(text="Nieuwe notitie")
        self._suppress = True
        self.note_tree.selection_remove(self.note_tree.selection())
        self._suppress = False
        self.nb.select(0)
        self.note_box.focus_set()

    def save_note(self, subject=None):
        text = self.note_box.get("1.0", "end-1c").strip()
        if not text:
            return
        nid = self._note_loaded[0]
        if nid is None:
            add_note(subject or self._vak(), text)
            self.note_box.delete("1.0", tk.END)
            self._note_loaded = (None, "")
        else:
            update_note(nid, text)
            self._note_loaded = (nid, text)
        self.refresh_all()

    def del_note(self):
        sel = self.note_tree.selection()
        if not sel:
            return
        if not messagebox.askyesno("Notitie verwijderen",
                                   "Deze notitie verwijderen?", parent=self):
            return
        delete_note(int(sel[0][1:]))
        self.note_box.delete("1.0", tk.END)
        self._note_loaded = (None, "")
        self.note_title.config(text="Nieuwe notitie")
        self.refresh_all()

    # ---- flashcards ----
    def _build_kaarten(self):
        pw = ttk.PanedWindow(self.tab_kaarten, orient=tk.HORIZONTAL)
        pw.pack(fill=tk.BOTH, expand=True)
        links = ttk.Frame(pw)
        rechts = ttk.Frame(pw, padding=(theme.px(10), 0, 0, 0))
        pw.add(links, weight=1)
        pw.add(rechts, weight=1)

        self.card_filter = tk.StringVar()
        self.card_search, self.card_count, self.card_tree = self._list_with_filter(
            links, self.card_filter, [("vraag", "Vraag"), ("antwoord", "Antwoord")],
            [200, 160])
        self.card_tree.bind("<<TreeviewSelect>>", self._on_card_select)
        self.card_tree.bind("<Delete>", lambda e: self.del_card())
        self.card_filter.trace_add("write", lambda *a: self._fill_cards())

        kaart = ttk.LabelFrame(rechts, text="Flashcard", padding=theme.px(8))
        kaart.pack(fill=tk.X)
        kaart.columnconfigure(1, weight=1)
        ttk.Label(kaart, text="Vraag:").grid(row=0, column=0, sticky="w", pady=3)
        self.q_entry = ttk.Entry(kaart)
        self.q_entry.grid(row=0, column=1, sticky="ew", padx=(8, 0), pady=3)
        ttk.Label(kaart, text="Antwoord:").grid(row=1, column=0, sticky="w", pady=3)
        self.a_entry = ttk.Entry(kaart)
        self.a_entry.grid(row=1, column=1, sticky="ew", padx=(8, 0), pady=3)
        self.a_entry.bind("<Return>", lambda e: self.save_card())
        self.q_entry.bind("<Return>", lambda e: self.a_entry.focus_set())
        knoppen = ttk.Frame(kaart)
        knoppen.grid(row=2, column=0, columnspan=2, sticky="e", pady=(6, 0))
        ttk.Button(knoppen, text="Nieuw", command=self.new_card).pack(side=tk.LEFT)
        ttk.Button(knoppen, text="Opslaan", style="Accent.TButton",
                   command=self.save_card).pack(side=tk.LEFT, padx=6)
        ttk.Button(knoppen, text="Verwijderen", style="Danger.TButton",
                   command=self.del_card).pack(side=tk.LEFT)

        quiz = ttk.LabelFrame(rechts, text="Overhoren", padding=theme.px(8))
        quiz.pack(fill=tk.BOTH, expand=True, pady=(theme.px(10), 0))
        self.quiz_frame = tk.Frame(quiz, highlightthickness=1, takefocus=True)
        self.quiz_frame.pack(fill=tk.BOTH, expand=True)
        theme.watch(self.quiz_frame, lambda: self.quiz_frame.configure(
            bg=theme.color("surface"), highlightbackground=theme.color("border"),
            highlightcolor=theme.color("accent")))
        self.quiz_vraag = ttk.Label(self.quiz_frame, style="Quiz.TLabel",
                                    text="Klik op 'Start / volgende'.",
                                    wraplength=theme.px(330), justify="left",
                                    font="llm.bold")
        self.quiz_vraag.pack(anchor="w", padx=10, pady=(10, 4), fill=tk.X)
        self.quiz_antwoord = ttk.Label(self.quiz_frame, style="QuizAnswer.TLabel",
                                       text="", wraplength=theme.px(330),
                                       justify="left")
        self.quiz_antwoord.pack(anchor="w", padx=10, pady=(0, 10), fill=tk.X)
        for seq, fn in (("<space>", self.quiz_reveal),
                        ("<Right>", lambda: self.quiz_score(True)),
                        ("<Left>", lambda: self.quiz_score(False))):
            theme.bind_key(self.quiz_frame, seq, fn)
        self.quiz_frame.bind("<Button-1>", lambda e: self.quiz_frame.focus_set())

        rij = ttk.Frame(quiz)
        rij.pack(fill=tk.X, pady=(8, 0))
        ttk.Button(rij, text="Start / volgende", style="Accent.TButton",
                   command=self.quiz_next).pack(side=tk.LEFT)
        ttk.Button(rij, text="Toon antwoord",
                   command=self.quiz_reveal).pack(side=tk.LEFT, padx=6)
        ttk.Button(rij, text="Wist ik",
                   command=lambda: self.quiz_score(True)).pack(side=tk.LEFT)
        ttk.Button(rij, text="Nog niet",
                   command=lambda: self.quiz_score(False)).pack(side=tk.LEFT, padx=6)
        self.quiz_score_lbl = ttk.Label(quiz, text="Score: goed 0 - fout 0",
                                        style="Muted.TLabel")
        self.quiz_score_lbl.pack(anchor="w", pady=(8, 0))
        ttk.Label(quiz, text="Toetsen: spatie = antwoord, pijl rechts = wist ik, "
                             "pijl links = nog niet", style="Muted.TLabel",
                  wraplength=theme.px(360), justify="left").pack(anchor="w")

    def _fill_cards(self):
        zoek = self.card_filter.get().strip().lower()
        lijst = [c for c in self._cards
                 if zoek in c[1].lower() or zoek in c[2].lower()]
        tree = self.card_tree
        self._suppress = True
        tree.delete(*tree.get_children())
        for cid, vraag, antwoord in lijst:
            tree.insert("", tk.END, iid=f"c{cid}",
                        values=(" ".join(vraag.split())[:100],
                                " ".join(antwoord.split())[:100]))
        if self._card_loaded is not None and tree.exists(f"c{self._card_loaded}"):
            tree.selection_set(f"c{self._card_loaded}")
        self._suppress = False
        totaal = len(self._cards)
        self.card_count.config(text=(f"{len(lijst)} van {totaal}" if zoek
                                     else f"{totaal} kaart{'en' if totaal != 1 else ''}"))

    def _on_card_select(self, event=None):
        if self._suppress:
            return
        sel = self.card_tree.selection()
        if not sel:
            return
        cid = int(sel[0][1:])
        for i, vraag, antwoord in self._cards:
            if i == cid:
                self._card_loaded = cid
                self.q_entry.delete(0, tk.END)
                self.q_entry.insert(0, vraag)
                self.a_entry.delete(0, tk.END)
                self.a_entry.insert(0, antwoord)
                break

    def new_card(self):
        self._card_loaded = None
        self.q_entry.delete(0, tk.END)
        self.a_entry.delete(0, tk.END)
        self._suppress = True
        self.card_tree.selection_remove(self.card_tree.selection())
        self._suppress = False
        self.nb.select(1)
        self.q_entry.focus_set()

    def save_card(self):
        q = self.q_entry.get().strip()
        a = self.a_entry.get().strip()
        if not q or not a:
            messagebox.showinfo("Flashcard", "Vul zowel vraag als antwoord in.",
                                parent=self)
            return
        if self._card_loaded is None:
            add_card(self._vak(), q, a)
            self.q_entry.delete(0, tk.END)
            self.a_entry.delete(0, tk.END)
            self.q_entry.focus_set()
        else:
            update_card(self._card_loaded, q, a)
        self.refresh_all()

    def del_card(self):
        sel = self.card_tree.selection()
        if not sel:
            return
        if not messagebox.askyesno("Flashcard verwijderen",
                                   "Deze flashcard verwijderen?", parent=self):
            return
        delete_card(int(sel[0][1:]))
        self.new_card()
        self.refresh_all()

    def quiz_next(self):
        eerder = self._quiz_huidige[0] if self._quiz_huidige else None
        kaart = random_card(self._vak(), exclude_id=eerder)
        self.quiz_frame.focus_set()
        if not kaart:
            self.quiz_vraag.config(text="Nog geen kaarten voor dit vak - "
                                        "maak er eerst een paar.")
            self.quiz_antwoord.config(text="")
            self._quiz_huidige = None
            return
        self._quiz_huidige = kaart
        self.quiz_vraag.config(text=kaart[1])
        self.quiz_antwoord.config(text="")

    def quiz_reveal(self):
        if self._quiz_huidige:
            self.quiz_antwoord.config(text=self._quiz_huidige[2])

    def quiz_score(self, goed: bool):
        if not self._quiz_huidige:
            return
        if goed:
            self._quiz_goed += 1
        else:
            self._quiz_fout += 1
        totaal = self._quiz_goed + self._quiz_fout
        procent = round(100 * self._quiz_goed / totaal)
        self.quiz_score_lbl.config(
            text=f"Score: goed {self._quiz_goed} - fout {self._quiz_fout} "
                 f"({procent}%)")
        self.quiz_next()

    # ---- AI-hulp ----
    def _build_ai(self):
        onder = ttk.Frame(self.tab_ai)
        onder.pack(fill=tk.X, side=tk.BOTTOM, pady=(8, 0))
        self.ai_entry = ttk.Entry(onder)
        self.ai_entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        self.ai_entry.bind("<Return>", lambda e: self.ai_send())
        self.ai_btn = ttk.Button(onder, text="Vraag", style="Accent.TButton",
                                 command=self.ai_send)
        self.ai_btn.pack(side=tk.LEFT, padx=(8, 0))
        frame, self.ai_out = theme.scrolled_text(self.tab_ai)
        frame.pack(fill=tk.BOTH, expand=True)
        self.ai_out.configure(state=tk.DISABLED)

        def stijl():
            p = theme.palette()
            self.ai_out.tag_config("Jij", foreground=p["text"], font="llm.bold")
            self.ai_out.tag_config("AI", foreground=p["accent"], font="llm.bold")
        theme.watch(self.ai_out, stijl)
        if not self.model_name:
            self._ai_append("", NO_MODEL_MSG)

    def _ai_append(self, wie: str, tekst: str):
        self.ai_out.config(state=tk.NORMAL)
        if wie:
            self.ai_out.insert(tk.END, f"{wie}: ", (wie,))
        self.ai_out.insert(tk.END, tekst + "\n\n")
        self.ai_out.config(state=tk.DISABLED)
        self.ai_out.see(tk.END)

    def ai_send(self):
        if self._busy:
            return
        vraag = self.ai_entry.get().strip()
        if not vraag:
            return
        if not self.model_name:
            self._ai_append("", NO_MODEL_MSG)
            return
        self.ai_entry.delete(0, tk.END)
        self._busy = True
        self.ai_btn.config(state=tk.DISABLED)
        self._ai_append("Jij", vraag)

        def runner():
            antwoord = ""
            try:
                with self._llm_lock:
                    if self._llm is None:
                        self.gui_q.put(self._ai_append, "",
                                       "(model wordt geladen... even geduld)")
                        self._llm = load_llm_sync(self.model_name)
                        self.gui_q.put(self._ai_append, "", "(model geladen)")
                    antwoord = ask_ai_sync(self._llm, vraag)
            except Exception as exc:
                errorlog.log_error("studie-ai", exc)
                antwoord = f"FOUT: {exc}"
            self.gui_q.put(self._ai_done, antwoord)

        threading.Thread(target=runner, daemon=True).start()

    def _ai_done(self, antwoord: str):
        self._ai_append("AI", antwoord)
        self._busy = False
        self.ai_btn.config(state=tk.NORMAL)

    # ---- exporteren ----
    def export_notes(self):
        vak = self._vak()
        pad = filedialog.asksaveasfilename(
            parent=self, title="Notities exporteren", defaultextension=".txt",
            initialfile=f"notities-{_safe_name(vak)}.txt",
            filetypes=[("Tekstbestand", "*.txt"), ("Alle bestanden", "*.*")])
        if pad:
            self._write(pad, lambda: open(pad, "w", encoding="utf-8",
                                          newline="\n").write(notes_as_text(vak)))

    def export_cards(self):
        vak = self._vak()
        pad = filedialog.asksaveasfilename(
            parent=self, title="Flashcards exporteren", defaultextension=".csv",
            initialfile=f"flashcards-{_safe_name(vak)}.csv",
            filetypes=[("CSV (puntkomma)", "*.csv"), ("Alle bestanden", "*.*")])
        if pad:
            self._write(pad, lambda: export_cards_csv(vak, pad))

    def _write(self, pad, actie):
        try:
            actie()
        except OSError as exc:
            messagebox.showerror("Exporteren mislukt", str(exc), parent=self)

    # ---- algemeen ----
    def open_mindmap(self):
        from mindmap import MindmapWindow
        MindmapWindow(self, self._vak(), self.model_name)

    def open_dbgraph(self):
        from dbgraph import open_dbgraph
        open_dbgraph(self)

    def _on_subject(self):
        nieuw = self._vak()
        if nieuw == self._subject_shown:
            return
        if not self._confirm_note_switch(self._subject_shown):
            self.vak_combo.set(self._subject_shown or "Algemeen")
            return
        self.note_box.delete("1.0", tk.END)
        self._note_loaded = (None, "")
        self._card_loaded = None
        self.q_entry.delete(0, tk.END)
        self.a_entry.delete(0, tk.END)
        self._quiz_huidige = None
        self.quiz_vraag.config(text="Klik op 'Start / volgende'.")
        self.quiz_antwoord.config(text="")
        self.refresh_all()

    def refresh_all(self):
        vak = self._vak()
        self._subject_shown = vak
        self._notes = list_notes(vak)
        self._cards = list_cards(vak)
        self._fill_notes()
        self._fill_cards()
        conn = db.connect()
        vakken = list_subjects(conn)
        conn.close()
        if vak not in vakken:
            vakken = sorted(vakken + [vak])
        self.vak_combo.configure(values=vakken)


def open_studie(master, model_name=None):
    """Ingangspunt vanuit gui.py (model_name mag None zijn)."""
    StudyWindow(master, model_name)
