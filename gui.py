#!/usr/bin/env python3
"""LLM Hub startscherm (UI 2.0) - nieuwste versie - Windows .exe met auto-update.

Vernieuwde interface:
- Paarse zijbalk met merkkleur, presets en modellenlijst
- Kaarten met harige zachte randen en accentstreep bovenin
- Acties als duidelijke knoppenblokken in kolommen
- Status-pills onderin (modellen, GitHub, versie)
- Connectors-check bij start: staat je GitHub-token er, dan zie je
  direct wie er verbonden is
- STUDIE (v1.8.0): notities, flashcards, AI-hulp en mindmap per vak

Thread-veiligheid: alle achtergrondtaken lopen via GuiQueue
(githread.py); geen enkele thread raakt tkinter direct aan.
De exe bevat de universele engine (AVX, zonder AVX2) en werkt daarmee
op elke CPU sinds 2011 - een aparte Compat-versie is niet meer nodig.
"""

import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk

import apikey
import connectors
import db
import downloader
import localmodels
import preset
import updater
import version
from chat_window import ChatWindow
from githread import GuiQueue

PURPLE = "#6d4aff"
PURPLE_DARK = "#5a3de6"
PURPLE_SOFT = "#8b73ff"
BG = "#f4f2fa"
CARD = "#ffffff"
EDGE = "#e4e0f2"
TEXT = "#23202b"
MUTED = "#6f6a80"
GREEN = "#2e9e63"

PRESET_INFO = {
    "klein": ("Klein & snel", "Qwen2.5-0.5B - draait op bijna elke pc"),
    "gebalanceerd": ("Gebalanceerd", "Llama-3.2-1B - beste mix snelheid/kwaliteit"),
    "kwaliteit": ("Kwaliteit", "TinyLlama-1.1B met 8k-context - betere antwoorden"),
}


class LLMHubApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LLM Hub")
        self.geometry("940x620")
        self.minsize(820, 540)
        self.configure(bg=BG)
        self._busy = False
        self.gui_q = GuiQueue()
        self._poll_queue()
        self._build()
        self.after(600, self._startup)

    # ---------------- opbouw ----------------

    def _build(self):
        # Zijbalk (links, paars)
        side = tk.Frame(self, bg=PURPLE, width=240)
        side.pack(side=tk.LEFT, fill=tk.Y)
        side.pack_propagate(False)

        top = tk.Frame(side, bg=PURPLE)
        top.pack(fill=tk.X, padx=18, pady=(20, 10))
        tk.Label(top, text="LLM Hub", font=("Segoe UI", 22, "bold"),
                 fg="white", bg=PURPLE).pack(anchor="w")
        tk.Label(top, text="Lokale LLM's met geheugen\nen GitHub-connectors",
                 font=("Segoe UI", 9), fg="#d9ccff", bg=PURPLE,
                 justify="left").pack(anchor="w", pady=(2, 0))

        tk.Label(side, text="PRESETS", font=("Segoe UI", 9, "bold"),
                 fg="#bfaaff", bg=PURPLE).pack(anchor="w", padx=18, pady=(16, 6))
        for name, (titel, omschrijving) in PRESET_INFO.items():
            self._sidebar_preset(side, name, titel, omschrijving)

        # Onderin de zijbalk: het versienummer
        tk.Label(side, text=f"v{version.APP_VERSION}", font=("Segoe UI", 9, "bold"),
                 fg="#d9ccff", bg=PURPLE).pack(side=tk.BOTTOM, anchor="w",
                                               padx=18, pady=12)

        # Hoofdgebied (rechts)
        main = tk.Frame(self, bg=BG)
        main.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        tk.Label(main, text="Geïnstalleerde modellen", font=("Segoe UI", 14, "bold"),
                 bg=BG, fg=TEXT).pack(anchor="w", padx=20, pady=(18, 8))

        listcard = tk.Frame(main, bg=CARD, highlightthickness=1,
                            highlightbackground=EDGE)
        listcard.pack(fill=tk.BOTH, expand=True, padx=20, pady=(0, 12))
        self.model_list = tk.Listbox(listcard, bd=0, highlightthickness=0,
                                     font=("Segoe UI", 10), activestyle="none",
                                     bg=CARD, fg=TEXT, selectbackground="#efe9ff",
                                     selectforeground=TEXT)
        self.model_list.pack(fill=tk.BOTH, expand=True, padx=12, pady=(10, 6))
        self.model_list.bind("<Double-Button-1>", lambda e: self.open_chat())

        acties = tk.Frame(listcard, bg=CARD)
        acties.pack(fill=tk.X, padx=12, pady=(0, 12))
        self._btn(acties, "▶  Chatten met selectie", self.open_chat, primary=True)
        self._btn(acties, "📚  Studiefunctie openen (leren + mindmap)", self.open_study)
        self._btn(acties, "＋  Eigen model (.gguf) toevoegen", self.add_own_model)
        self._btn(acties, "↻  Modellenmap opnieuw scannen", self.rescan)

        # Twee kolommen onderin: Wissel & Beheer
        onder = tk.Frame(main, bg=BG)
        onder.pack(fill=tk.X, padx=20, pady=(0, 12))
        onder.columnconfigure(0, weight=1)
        onder.columnconfigure(1, weight=1)

        wissel = tk.Frame(onder, bg=CARD, highlightthickness=1,
                          highlightbackground=EDGE)
        wissel.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self._accent(wissel)
        tk.Label(wissel, text="Verbindingen", font=("Segoe UI", 11, "bold"),
                 bg=CARD, fg=TEXT).pack(anchor="w", padx=14, pady=(14, 6))
        self.github_label = tk.Label(wissel, text="GitHub: controleren...",
                                     font=("Segoe UI", 9), bg=CARD, fg=MUTED)
        self.github_label.pack(anchor="w", padx=14)
        self._btn(wissel, "🔑  GitHub verbinden", self.connect_github)
        self._btn(wissel, "ℹ  GitHub-status", self.github_status)
        self._btn(wissel, "🗝  API-sleutel aanmaken", self.make_key)

        beheer = tk.Frame(onder, bg=CARD, highlightthickness=1,
                          highlightbackground=EDGE)
        beheer.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self._accent(beheer)
        tk.Label(beheer, text="Beheer & updates", font=("Segoe UI", 11, "bold"),
                 bg=CARD, fg=TEXT).pack(anchor="w", padx=14, pady=(14, 6))
        self._btn(beheer, "📁  Modellenmap openen", self.open_models_dir)
        self._btn(beheer, "⬇  Update controleren",
                  lambda: self._run_bg(updater.check_and_download, "Update-check"))
        self._btn(beheer, "🗑  App verwijderen", self.uninstall)

        # Statusbalk
        bar = tk.Frame(self, bg="#eceaf4")
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        self.status = tk.Label(bar, text="Klaar.", font=("Segoe UI", 9),
                               bg="#eceaf4", fg=MUTED, anchor="w")
        self.status.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=14, pady=6)
        self.pill_modellen = tk.Label(bar, text="— modellen", font=("Segoe UI", 8, "bold"),
                                      bg="#ddd8ee", fg=MUTED, padx=10, pady=3)
        self.pill_modellen.pack(side=tk.RIGHT, padx=(4, 10))
        self.pill_github = tk.Label(bar, text="GitHub: —", font=("Segoe UI", 8, "bold"),
                                    bg="#ddd8ee", fg=MUTED, padx=10, pady=3)
        self.pill_github.pack(side=tk.RIGHT, padx=(4, 4))

        self.refresh_models()

    def _accent(self, card):
        """Paarse accentstreep bovenin een kaart."""
        tk.Frame(card, bg=PURPLE, height=3).pack(fill=tk.X)

    def _sidebar_preset(self, side, name, titel, omschrijving):
        btn = tk.Button(side, text=f"{titel}\n{omschrijving}", anchor="w",
                        justify="left", bd=0, cursor="hand2",
                        font=("Segoe UI", 9, "bold"), fg="white", bg=PURPLE_DARK,
                        activebackground=PURPLE_SOFT, activeforeground="white",
                        padx=12, pady=8,
                        command=lambda: self.install_preset(name))
        btn.pack(fill=tk.X, padx=14, pady=3)

    def _btn(self, parent, text, command, primary=False):
        if primary:
            b = tk.Button(parent, text=text, command=command, bd=0, cursor="hand2",
                          font=("Segoe UI", 10, "bold"), fg="white", bg=PURPLE,
                          activebackground=PURPLE_DARK, activeforeground="white",
                          anchor="w", padx=12, pady=7)
        else:
            b = tk.Button(parent, text=text, command=command, bd=0, cursor="hand2",
                          font=("Segoe UI", 9), fg=TEXT, bg="#f0edfa",
                          activebackground="#e2dcf5", activeforeground=TEXT,
                          anchor="w", padx=12, pady=6)
        b.pack(fill=tk.X, pady=3)
        return b

    # ---------------- status & wachtrij ----------------

    def _poll_queue(self):
        self.gui_q.poll()
        self.after(200, self._poll_queue)

    def _set_status(self, text: str):
        self.status.config(text=text)

    def _run_bg(self, func, label: str, on_done=None):
        if self._busy:
            self._set_status("Even geduld - er loopt al een taak...")
            return
        self._busy = True
        self._set_status(label + "...")

        def run():
            try:
                result = func()
            except Exception as exc:
                result = f"FOUT: {exc}"
            self.gui_q.put(self._finish, label, result, on_done)

        threading.Thread(target=run, daemon=True).start()

    def _finish(self, label: str, result, on_done=None):
        self._busy = False
        self._set_status(f"{label}: {result}")
        if on_done:
            on_done()

    # ---------------- acties ----------------

    def _startup(self):
        """Bij start: modellen scannen, GitHub-status checken, update-check."""
        def scan_job():
            nieuw = localmodels.scan_models_dir()
            if nieuw:
                return "Nieuwe modellen gevonden: " + ", ".join(nieuw)
            return "Modellenmap gecontroleerd."
        def gh_chain():
            def gh_job():
                return connectors.github_status()
            self._run_bg(gh_job, "GitHub-status", on_done=self._gh_pill)
            self._run_bg(updater.check_and_download, "Auto-update bij start")
        self._run_bg(scan_job, "Modellenmap scannen",
                     on_done=lambda: (self.refresh_models(), gh_chain()))

    def _gh_pill(self):
        """Zet de GitHub-status in de statusbalk nadat hij gecontroleerd is."""
        tekst = self.status.cget("text")
        if "verbonden als" in tekst:
            login = tekst.split("verbonden als", 1)[1].split(".")[0].strip()
            self.pill_github.config(text=f"GitHub: {login}", bg="#d3ecd9", fg=GREEN)
        elif "niet verbonden" in tekst:
            self.pill_github.config(text="GitHub: niet verbonden")

    def refresh_models(self):
        self.model_list.delete(0, tk.END)
        conn = db.connect()
        for m in db.list_models(conn):
            mb = m["size_bytes"] / (1024 * 1024)
            self.model_list.insert(tk.END, f"✅  {m['name']}   {mb:.0f} MB")
        conn.close()
        aantal = self.model_list.size()
        if not aantal:
            self.model_list.insert(tk.END, "(nog geen modellen - kies links een preset)")
        self.pill_modellen.config(
            text=f"{aantal} model{'len' if aantal != 1 else ''}",
            bg="#d3ecd9" if aantal else "#ddd8ee", fg=GREEN if aantal else MUTED)

    def _selected_model(self):
        sel = self.model_list.curselection()
        if not sel:
            return None
        naam = self.model_list.get(sel[0])
        return naam.rsplit("   ", 1)[0].replace("✅  ", "").strip()

    def _eerste_of_geselecteerd_model(self):
        """Geselecteerd model, of anders het eerste geïnstalleerde."""
        name = self._selected_model()
        if name:
            return name
        items = self.model_list.get(0, tk.END)
        if items and not items[0].startswith("(nog geen"):
            return items[0].rsplit("   ", 1)[0].replace("✅  ", "").strip()
        return None

    def open_chat(self):
        name = self._selected_model()
        if not name:
            self._set_status("Selecteer eerst een model in de lijst.")
            return
        conn = db.connect()
        bestaat = db.get_model_path(conn, name)
        conn.close()
        if not bestaat:
            self._set_status("Dat is geen geïnstalleerd model.")
            return
        ChatWindow(self, name)

    def open_study(self):
        """Open het studie-venster (notities, flashcards, AI-hulp, mindmap)."""
        name = self._eerste_of_geselecteerd_model()
        if not name:
            self._set_status("Installeer eerst een model (kies links een preset).")
            return
        conn = db.connect()
        bestaat = db.get_model_path(conn, name)
        conn.close()
        if not bestaat:
            self._set_status("Dat is geen geïnstalleerd model.")
            return
        import study
        study.open_studie(self, name)

    def open_models_dir(self):
        try:
            pad = localmodels.open_models_dir()
            self._set_status(f"Modellenmap geopend: {pad}")
        except Exception as exc:
            self._set_status(f"Kon de map niet openen: {exc}")

    def install_preset(self, name: str):
        def job():
            cfg = preset.get_preset(name)
            path = downloader.download_model(cfg["model_url"])
            conn = db.connect()
            preset.apply_preset(conn, name, str(path), path.stat().st_size, path.name)
            conn.close()
            return f"'{name}' geïnstalleerd als {path.name}"
        self._run_bg(job, f"Preset '{name}' installeren", on_done=self.refresh_models)

    def add_own_model(self):
        pad = filedialog.askopenfilename(
            title="Kies een GGUF-model",
            filetypes=[("GGUF modellen", "*.gguf"), ("Alle bestanden", "*.*")])
        if not pad:
            return

        def job():
            naam = localmodels.import_gguf(pad)
            return f"Eigen model toegevoegd: {naam}"
        self._run_bg(job, "Eigen model toevoegen", on_done=self.refresh_models)

    def rescan(self):
        def job():
            nieuw = localmodels.scan_models_dir()
            if nieuw:
                return "Geregistreerd: " + ", ".join(nieuw)
            return "Geen nieuwe .gguf-bestanden gevonden."
        self._run_bg(job, "Modellenmap scannen", on_done=self.refresh_models)

    def uninstall(self):
        exe_dir = (sys.executable if getattr(sys, "frozen", False)
                   else os.path.abspath(__file__))
        uninstaller = os.path.join(os.path.dirname(exe_dir), "uninstall.exe")
        if not os.path.isfile(uninstaller):
            messagebox.showinfo(
                "App verwijderen",
                "Geen uninstaller gevonden - je draait waarschijnlijk de losse "
                "exe. Installeer via LLMHub-Setup.exe voor een uninstaller.")
            return
        if not messagebox.askyesno(
                "App verwijderen",
                "Het verwijderprogramma van LLM Hub wordt gestart.\n"
                "Doorgaan?"):
            return
        self.destroy()
        subprocess.Popen([uninstaller])

    def make_key(self):
        conn = db.connect()
        raw = apikey.create_key(conn, "startschermsleutel")
        conn.close()
        self.clipboard_clear()
        self.clipboard_append(raw)
        self._set_status("API-sleutel gekopieerd naar je klembord - opslaan!")

    def connect_github(self):
        token = simpledialog.askstring(
            "GitHub verbinden",
            "Plak je GitHub Personal Access Token.\n\n"
            "Maak er een op github.com/settings/tokens\n"
            "(fine-grained, met toegang tot de repo's die je wilt delen).\n\n"
            "Het token wordt alleen op deze pc opgeslagen.",
            show="\u2022")
        if not token:
            return

        def job():
            return connectors.set_github_token(token)
        self._run_bg(job, "GitHub verbinden", on_done=self._gh_pill)

    def github_status(self):
        def job():
            return connectors.github_status()
        self._run_bg(job, "GitHub-status", on_done=self._gh_pill)


if __name__ == "__main__":
    app = LLMHubApp()
    app.mainloop()
