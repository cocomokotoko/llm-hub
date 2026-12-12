"""Studie-module - nieuwste versie - Windows .exe met auto-update.

Leer je schoolstof met LLM Hub:
- Notities per vak (opgeslagen in dezelfde lokale SQLite-database)
- Flashcards: maken en overhoren (wist-ik / nog-niet score)
- AI-hulp: vraag uitleg aan het geladen model
- Mindmap: open MindmapWindow (mindmap.py) per vak
- Database-mindmap: live weergave van de tabellen (dbgraph.py)

De tabellen (study_notes, study_cards, study_nodes) worden hier
gemaakt; de rest van de database (models, kv, notes, vectors) blijft
ongewijzigd.
"""

import os
import random
import re
import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

import db
import errorlog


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
    vakken = set()
    for tabel in ("study_notes", "study_cards", "study_nodes"):
        for row in conn.execute(f"SELECT DISTINCT subject FROM {tabel}"):
            vakken.add(row[0])
    return sorted(vakken)


def add_note(subject: str, text: str):
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("INSERT INTO study_notes (subject, text) VALUES (?, ?)",
                 (subject, text))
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


# ---------------- flashcards ----------------

def add_card(subject: str, question: str, answer: str):
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("INSERT INTO study_cards (subject, question, answer) "
                 "VALUES (?, ?, ?)", (subject, question, answer))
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


def random_card(subject: str):
    kaarten = list_cards(subject)
    return random.choice(kaarten) if kaarten else None


def delete_card(card_id: int):
    conn = db.connect()
    ensure_study_tables(conn)
    conn.execute("DELETE FROM study_cards WHERE id = ?", (card_id,))
    conn.commit()
    conn.close()


# ---------------- mindmap-opslag ----------------

def get_nodes(subject: str):
    """Geeft lijst van dicts: id, name, parent_id."""
    conn = db.connect()
    ensure_study_tables(conn)
    rows = conn.execute(
        "SELECT id, name, parent_id FROM study_nodes WHERE subject = ? "
        "ORDER BY id", (subject,)).fetchall()
    conn.close()
    return [{"id": r[0], "name": r[1], "parent_id": r[2]} for r in rows]


def save_nodes(subject: str, nodes):
    """nodes: lijst dicts met name en parent_id (of None voor topniveau)."""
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
        naam = re.sub(r"^[-*•\u2022]+\s*", "", naam)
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


def load_llm_sync(model_name: str):
    """Laad het model in een achtergrondthread (zware llama_cpp-import)."""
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

class StudyWindow(tk.Toplevel):
    def __init__(self, master, model_name: str):
        super().__init__(master)
        self.title(f"Studie - {model_name}")
        self.geometry("760x600")
        self.configure(bg="#f4f2fa")
        self.model_name = model_name
        self._llm = None
        self._llm_lock = threading.Lock()
        self._busy = False
        self.gui_q = __import__("githread").GuiQueue()
        self._poll_queue()
        self._build()

    def _poll_queue(self):
        self.gui_q.poll()
        self.after(200, self._poll_queue)

    def _vak(self):
        return (self.vak_combo.get() or "Algemeen").strip() or "Algemeen"

    def _build(self):
        top = tk.Frame(self, bg="#f4f2fa")
        top.pack(fill=tk.X, padx=12, pady=(10, 4))
        tk.Label(top, text="Vak:", font=("Segoe UI", 10, "bold"),
                 bg="#f4f2fa").pack(side=tk.LEFT)
        conn = db.connect()
        vakken = list_subjects(conn)
        conn.close()
        self.vak_combo = ttk.Combobox(top, values=vakken or ["Algemeen"],
                                      width=24)
        self.vak_combo.current(0)
        self.vak_combo.pack(side=tk.LEFT, padx=(6, 4))
        self.vak_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_all())
        tk.Button(top, text="Database-mindmap", bd=0, cursor="hand2",
                  font=("Segoe UI", 9), bg="#f0edfa",
                  activebackground="#e2dcf5", fg="#23202b",
                  padx=10, pady=4,
                  command=self.open_dbgraph).pack(side=tk.RIGHT, padx=(6, 0))
        tk.Button(top, text="Mindmap openen", bd=0, cursor="hand2",
                  font=("Segoe UI", 9, "bold"), fg="white", bg="#6d4aff",
                  activebackground="#5a3de6", activeforeground="white",
                  padx=10, pady=4,
                  command=self.open_mindmap).pack(side=tk.RIGHT)

        nb = ttk.Notebook(self)
        nb.pack(fill=tk.BOTH, expand=True, padx=12, pady=(0, 10))
        self.tab_notities = tk.Frame(nb, bg="white")
        self.tab_kaarten = tk.Frame(nb, bg="white")
        self.tab_ai = tk.Frame(nb, bg="white")
        nb.add(self.tab_notities, text="Notities")
        nb.add(self.tab_kaarten, text="Flashcards")
        nb.add(self.tab_ai, text="AI-hulp")
        self._build_notities()
        self._build_kaarten()
        self._build_ai()
        self.refresh_all()

    # ---- notities ----
    def _build_notities(self):
        self.note_box = scrolledtext.ScrolledText(self.tab_notities,
                                                  font=("Segoe UI", 10),
                                                  height=8)
        self.note_box.pack(fill=tk.X, padx=12, pady=(12, 6))
        rij = tk.Frame(self.tab_notities, bg="white")
        rij.pack(fill=tk.X, padx=12)
        tk.Button(rij, text="Notitie opslaan", bd=0, cursor="hand2",
                  font=("Segoe UI", 9, "bold"), fg="white", bg="#6d4aff",
                  activebackground="#5a3de6", activeforeground="white",
                  padx=10, pady=5,
                  command=self.save_note).pack(side=tk.LEFT)
        self.note_list = tk.Listbox(self.tab_notities, font=("Segoe UI", 9),
                                    activestyle="none", bd=0,
                                    highlightthickness=0)
        self.note_list.pack(fill=tk.BOTH, expand=True, padx=12, pady=(8, 12))
        tk.Button(self.tab_notities, text="Geselecteerde notitie verwijderen",
                  bd=0, cursor="hand2", font=("Segoe UI", 9),
                  fg="#a33", bg="#fbeeee", padx=10, pady=4,
                  command=self.del_note).pack(anchor="e", padx=12, pady=(0, 10))

    def save_note(self):
        text = self.note_box.get("1.0", tk.END).strip()
        if not text:
            return
        add_note(self._vak(), text)
        self.note_box.delete("1.0", tk.END)
        self.refresh_all()

    def del_note(self):
        sel = self.note_list.curselection()
        if not sel:
            return
        delete_note(self._note_ids[sel[0]])
        self.refresh_all()

    # ---- flashcards ----
    def _build_kaarten(self):
        maak = tk.LabelFrame(self.tab_kaarten, text="Nieuwe flashcard",
                             font=("Segoe UI", 9, "bold"), bg="white")
        maak.pack(fill=tk.X, padx=12, pady=(10, 6))
        tk.Label(maak, text="Vraag:", bg="white").grid(row=0, column=0,
                                                       sticky="w", padx=6, pady=3)
        self.q_entry = tk.Entry(maak, width=52)
        self.q_entry.grid(row=0, column=1, padx=6, pady=3)
        tk.Label(maak, text="Antwoord:", bg="white").grid(row=1, column=0,
                                                          sticky="w", padx=6)
        self.a_entry = tk.Entry(maak, width=52)
        self.a_entry.grid(row=1, column=1, padx=6, pady=3)
        tk.Button(maak, text="Toevoegen", bd=0, cursor="hand2",
                  font=("Segoe UI", 9, "bold"), fg="white", bg="#6d4aff",
                  activebackground="#5a3de6", activeforeground="white",
                  padx=10, command=self.add_card_click).grid(row=0, column=2,
                                                             rowspan=2, padx=8)

        overhoor = tk.LabelFrame(self.tab_kaarten, text="Overhoren",
                                 font=("Segoe UI", 9, "bold"), bg="white")
        overhoor.pack(fill=tk.X, padx=12, pady=6)
        self.quiz_vraag = tk.Label(overhoor, text="Klik op 'Start / volgende'.",
                                   font=("Segoe UI", 10, "bold"), bg="white",
                                   wraplength=650, justify="left")
        self.quiz_vraag.pack(anchor="w", padx=10, pady=(8, 2))
        self.quiz_antwoord = tk.Label(overhoor, text="", font=("Segoe UI", 10),
                                      bg="#f4f2fa", fg="#333", wraplength=650,
                                      justify="left")
        self.quiz_antwoord.pack(anchor="w", padx=10, pady=(2, 6), fill=tk.X)
        rij = tk.Frame(overhoor, bg="white")
        rij.pack(anchor="w", padx=10, pady=(0, 10))
        tk.Button(rij, text="Start / volgende", bd=0, cursor="hand2",
                  font=("Segoe UI", 9, "bold"), fg="white", bg="#6d4aff",
                  activebackground="#5a3de6", activeforeground="white",
                  padx=10, command=self.quiz_next).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(rij, text="Toon antwoord", bd=0, cursor="hand2",
                  font=("Segoe UI", 9), bg="#f0edfa", padx=10,
                  command=self.quiz_reveal).pack(side=tk.LEFT, padx=(0, 6))
        tk.Button(rij, text="Wist ik", bd=0, cursor="hand2",
                  font=("Segoe UI", 9), bg="#e7f5ec", fg="#2e9e63",
                  padx=10, command=lambda: self.quiz_score(True)).pack(side=tk.LEFT)
        tk.Button(rij, text="Nog niet", bd=0, cursor="hand2",
                  font=("Segoe UI", 9), bg="#fdeaea", fg="#c0392b",
                  padx=10, command=lambda: self.quiz_score(False)).pack(side=tk.LEFT, padx=(6, 0))
        self.quiz_score_lbl = tk.Label(overhoor, text="Score: goed 0 - fout 0",
                                       font=("Segoe UI", 9), bg="white",
                                       fg="#6f6a80")
        self.quiz_score_lbl.pack(anchor="w", padx=10, pady=(0, 10))
        self._quiz_huidige = None
        self._quiz_goed = 0
        self._quiz_fout = 0

        self.card_list = tk.Listbox(self.tab_kaarten, font=("Segoe UI", 9),
                                    activestyle="none", bd=0,
                                    highlightthickness=0, height=6)
        self.card_list.pack(fill=tk.X, padx=12, pady=(2, 4))
        tk.Button(self.tab_kaarten, text="Geselecteerde kaart verwijderen",
                  bd=0, cursor="hand2", font=("Segoe UI", 9),
                  fg="#a33", bg="#fbeeee", padx=10, pady=4,
                  command=self.del_card).pack(anchor="e", padx=12, pady=(0, 10))

    def add_card_click(self):
        q = self.q_entry.get().strip()
        a = self.a_entry.get().strip()
        if not q or not a:
            messagebox.showinfo("Flashcard", "Vul zowel vraag als antwoord in.")
            return
        add_card(self._vak(), q, a)
        self.q_entry.delete(0, tk.END)
        self.a_entry.delete(0, tk.END)
        self.refresh_all()

    def del_card(self):
        sel = self.card_list.curselection()
        if not sel:
            return
        delete_card(self._card_ids[sel[0]])
        self.refresh_all()

    def quiz_next(self):
        kaart = random_card(self._vak())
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
        self.quiz_score_lbl.config(
            text=f"Score: goed {self._quiz_goed} - fout {self._quiz_fout}")
        self.quiz_next()

    # ---- AI-hulp ----
    def _build_ai(self):
        self.ai_out = scrolledtext.ScrolledText(self.tab_ai,
                                                font=("Segoe UI", 10),
                                                state=tk.DISABLED,
                                                bg="#fafafd")
        self.ai_out.pack(fill=tk.BOTH, expand=True, padx=12, pady=(10, 6))
        rij = tk.Frame(self.tab_ai, bg="white")
        rij.pack(fill=tk.X, padx=12, pady=(0, 12))
        self.ai_entry = tk.Entry(rij, font=("Segoe UI", 10))
        self.ai_entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=5)
        self.ai_entry.bind("<Return>", lambda e: self.ai_send())
        self.ai_btn = tk.Button(rij, text="Vraag AI", bd=0, cursor="hand2",
                                font=("Segoe UI", 10, "bold"), fg="white",
                                bg="#6d4aff", activebackground="#5a3de6",
                                activeforeground="white", padx=14,
                                command=self.ai_send)
        self.ai_btn.pack(side=tk.LEFT, padx=(8, 0))

    def _ai_append(self, tekst: str):
        self.ai_out.config(state=tk.NORMAL)
        self.ai_out.insert(tk.END, tekst + "\n")
        self.ai_out.config(state=tk.DISABLED)
        self.ai_out.see(tk.END)

    def ai_send(self):
        if self._busy:
            return
        vraag = self.ai_entry.get().strip()
        if not vraag:
            return
        self.ai_entry.delete(0, tk.END)
        self._busy = True
        self.ai_btn.config(state=tk.DISABLED)
        self._ai_append(f"Jij: {vraag}")

        def runner():
            antwoord = ""
            try:
                with self._llm_lock:
                    if self._llm is None:
                        self.gui_q.put(self._ai_append,
                                       "(model wordt geladen... even geduld)")
                        self._llm = load_llm_sync(self.model_name)
                        self.gui_q.put(self._ai_append, "(model geladen)")
                    antwoord = ask_ai_sync(self._llm, vraag)
            except Exception as exc:
                errorlog.log_error("studie-ai", exc)
                antwoord = f"FOUT: {exc}"
            self.gui_q.put(self._ai_done, antwoord)

        threading.Thread(target=runner, daemon=True).start()

    def _ai_done(self, antwoord: str):
        self._ai_append(f"AI: {antwoord}\n")
        self._busy = False
        self.ai_btn.config(state=tk.NORMAL)

    # ---- algemeen ----
    def open_mindmap(self):
        from mindmap import MindmapWindow
        MindmapWindow(self, self._vak(), self.model_name)

    def open_dbgraph(self):
        from dbgraph import open_dbgraph
        open_dbgraph(self)

    def refresh_all(self):
        self._note_ids = []
        self.note_list.delete(0, tk.END)
        for note_id, moment, text in list_notes(self._vak()):
            self._note_ids.append(note_id)
            self.note_list.insert(tk.END, f"{moment[:10]}  {text[:80]}")
        self._card_ids = []
        self.card_list.delete(0, tk.END)
        for card_id, q, a in list_cards(self._vak()):
            self._card_ids.append(card_id)
            self.card_list.insert(tk.END, f"V: {q[:60]}   A: {a[:60]}")


def open_studie(master, model_name: str):
    """Ingangspunt vanuit gui.py."""
    StudyWindow(master, model_name)
