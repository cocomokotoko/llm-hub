#!/usr/bin/env python3
"""LLM Hub startscherm - nieuwste versie - Windows .exe met auto-update.

Moderne grafische frontend met THREAD-VEILIGE GUI-updates: alle
achtergrondtaken (presets, updates, modellen) communiceren via de
GuiQueue (githread.py) i.p.v. direct self.after() - dat kon de GUI
vast laten lopen. Gecompileerd naar LLMHub.exe met GitHub Actions,
installeerbaar via LLMHub-Setup.exe (Program Files + snelkoppeling
+ uninstall.exe). Knoppen om de modellenmap te openen en de app te
verwijderen zitten in het startscherm zelf.

Nieuw: 'GitHub verbinden' - koppel je GitHub-account zodat de AI
tijdens het chatten repos, bestanden, issues en commits kan zien
(connectors.py). Het token blijft lokaal op deze pc.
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
BG = "#f7f6fb"
TEXT_MUTED = "#6b6b7b"

PRESET_INFO = {
    "klein": ("Klein & snel", "Qwen2.5-0.5B - draait op bijna elke pc"),
    "gebalanceerd": ("Gebalanceerd", "Llama-3.2-1B - beste mix snelheid/kwaliteit"),
    "kwaliteit": ("Kwaliteit", "TinyLlama-1.1B met 8k-context - betere antwoorden"),
}


class LLMHubApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("LLM Hub - nieuwste versie - Windows")
        self.geometry("860x560")
        self.minsize(720, 480)
        self.configure(bg=BG)
        self._busy = False
        self.gui_q = GuiQueue()
        self._poll_queue()
        self._build_header()
        self._build_body()
        self._build_statusbar()
        # Bij start: eerst de modellenmap scannen, daarna de update-check.
        self.after(600, self._startup_scan)

    def _startup_scan(self):
        def job():
            nieuw = localmodels.scan_models_dir()
            if nieuw:
                return "Nieuwe modellen gevonden in de map: " + ", ".join(nieuw)
            return "Geen nieuwe modellen in de map."
        def chain():
            self._run_bg(updater.check_and_download, "Auto-update bij start")
        self._run_bg(job, "Modellenmap scannen", on_done=chain)

    def _poll_queue(self):
        """Elke 200 ms: wachtrij leegwerken (ENKEL in de hoofdthread)."""
        self.gui_q.poll()
        self.after(200, self._poll_queue)

    # ---------- opbouw ----------

    def _build_header(self):
        header = tk.Frame(self, bg=PURPLE)
        header.pack(fill=tk.X)
        inner = tk.Frame(header, bg=PURPLE)
        inner.pack(fill=tk.X, padx=20, pady=14)
        left = tk.Frame(inner, bg=PURPLE)
        left.pack(side=tk.LEFT)
        tk.Label(left, text="LLM Hub", font=("Segoe UI", 20, "bold"),
                 fg="white", bg=PURPLE).pack(anchor="w")
        tk.Label(left, text="Lokale LLM's installeren, presets en volledige "
                 "geheugendatabase", font=("Segoe UI", 10),
                 fg="#e6dcff", bg=PURPLE).pack(anchor="w")
        right = tk.Frame(inner, bg=PURPLE)
        right.pack(side=tk.RIGHT)
        tk.Label(right, text=f"v{version.APP_VERSION}", font=("Segoe UI", 10, "bold"),
                 fg="white", bg=PURPLE).pack(anchor="e")

    def _build_body(self):
        body = tk.Frame(self, bg=BG)
        body.pack(fill=tk.BOTH, expand=True, padx=16, pady=12)

        # Linkerkolom: presets en acties
        left = tk.Frame(body, bg=BG)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 12))

        card = tk.Frame(left, bg="white", bd=0, highlightthickness=1,
                        highlightbackground="#e2e0ef")
        card.pack(fill=tk.X, pady=(0, 10))
        tk.Label(card, text="Preset installeren", font=("Segoe UI", 12, "bold"),
                 bg="white", fg="#222").pack(anchor="w", padx=14, pady=(12, 2))
        tk.Label(card, text="Kant-en-klare modelpakketten:", font=("Segoe UI", 9),
                 bg="white", fg=TEXT_MUTED).pack(anchor="w", padx=14, pady=(0, 8))
        for name, (titel, omschrijving) in PRESET_INFO.items():
            self._preset_button(card, name, titel, omschrijving)

        card2 = tk.Frame(left, bg="white", highlightthickness=1,
                         highlightbackground="#e2e0ef")
        card2.pack(fill=tk.X, pady=(0, 10))
        tk.Label(card2, text="Sleutels, connectors & updates", font=("Segoe UI", 12, "bold"),
                 bg="white", fg="#222").pack(anchor="w", padx=14, pady=(12, 6))
        ttk.Button(card2, text="API-sleutel aanmaken",
                   command=self.make_key).pack(fill=tk.X, padx=14, pady=4)
        ttk.Button(card2, text="GitHub verbinden",
                   command=self.connect_github).pack(fill=tk.X, padx=14, pady=4)
        ttk.Button(card2, text="GitHub-status",
                   command=self.github_status).pack(fill=tk.X, padx=14, pady=4)
        ttk.Button(card2, text="Update controleren",
                   command=lambda: self._run_bg(updater.check_and_download,
                                                "Update-check")).pack(
            fill=tk.X, padx=14, pady=(4, 12))

        card3 = tk.Frame(left, bg="white", highlightthickness=1,
                         highlightbackground="#e2e0ef")
        card3.pack(fill=tk.BOTH, expand=True)
        tk.Label(card3, text="Geïnstalleerde modellen", font=("Segoe UI", 12, "bold"),
                 bg="white", fg="#222").pack(anchor="w", padx=14, pady=(12, 6))
        self.model_list = tk.Listbox(card3, bd=0, highlightthickness=0,
                                     font=("Segoe UI", 9), activestyle="none")
        self.model_list.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 6))
        self.model_list.bind("<Double-Button-1>",
                             lambda e: self.open_chat())
        ttk.Button(card3, text="Chatten met selectie",
                   command=self.open_chat).pack(fill=tk.X, padx=14, pady=(0, 4))
        ttk.Button(card3, text="Eigen model (.gguf) toevoegen",
                   command=self.add_own_model).pack(fill=tk.X, padx=14, pady=(0, 4))
        ttk.Button(card3, text="Modellenmap openen",
                   command=self.open_models_dir).pack(fill=tk.X, padx=14, pady=(0, 4))
        ttk.Button(card3, text="Modellenmap opnieuw scannen",
                   command=self.rescan).pack(fill=tk.X, padx=14, pady=(0, 12))

        # Rechterkolom: log
        right = tk.Frame(body, bg=BG)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        logcard = tk.Frame(right, bg="white", highlightthickness=1,
                           highlightbackground="#e2e0ef")
        logcard.pack(fill=tk.BOTH, expand=True)
        tk.Label(logcard, text="Activiteit", font=("Segoe UI", 12, "bold"),
                 bg="white", fg="#222").pack(anchor="w", padx=14, pady=(12, 6))
        self.log = scrolledtext.ScrolledText(logcard, bd=0, highlightthickness=0,
                                             font=("Consolas", 9), bg="#fafafd")
        self.log.pack(fill=tk.BOTH, expand=True, padx=14, pady=(0, 12))

        # Onderste kaart: map openen + verwijderen
        footcard = tk.Frame(right, bg="white", highlightthickness=1,
                            highlightbackground="#e2e0ef")
        footcard.pack(fill=tk.X, pady=(0, 0))
        tk.Label(footcard, text="Beheer", font=("Segoe UI", 12, "bold"),
                 bg="white", fg="#222").pack(anchor="w", padx=14, pady=(12, 6))
        ttk.Button(footcard, text="Modellenmap openen",
                   command=self.open_models_dir).pack(fill=tk.X, padx=14, pady=(0, 4))
        ttk.Button(footcard, text="App verwijderen",
                   command=self.uninstall).pack(fill=tk.X, padx=14, pady=(0, 12))

    def _preset_button(self, parent, name: str, titel: str, omschrijving: str):
        row = tk.Frame(parent, bg=parent["bg"])
        row.pack(fill=tk.X, padx=14, pady=4)
        btn = tk.Button(row, text=titel, anchor="w", bd=0, cursor="hand2",
                        font=("Segoe UI", 10, "bold"), fg="white", bg=PURPLE,
                        activebackground=PURPLE_DARK, activeforeground="white",
                        padx=12, pady=6,
                        command=lambda: self.install_preset(name))
        btn.pack(fill=tk.X)
        tk.Label(row, text=omschrijving, font=("Segoe UI", 8),
                 bg=parent["bg"], fg=TEXT_MUTED).pack(anchor="w", padx=2)

    def _build_statusbar(self):
        bar = tk.Frame(self, bg="#ebe8f7")
        bar.pack(fill=tk.X, side=tk.BOTTOM)
        self.status = tk.Label(bar, text="Klaar.", font=("Segoe UI", 9),
                               bg="#ebe8f7", fg=TEXT_MUTED, anchor="w")
        self.status.pack(fill=tk.X, padx=14, pady=5)

    # ---------- acties ----------

    def _log(self, text: str):
        self.log.insert(tk.END, text + "\n")
        self.log.see(tk.END)

    def _set_status(self, text: str):
        self.status.config(text=text)

    def _run_bg(self, func, label: str, on_done=None):
        """Draait func in een achtergrondthread via de veilige wachtrij."""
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
        self._log(f"[{label}] {result}")
        self._set_status(f"{label} afgerond.")
        if on_done:
            on_done()

    def refresh_models(self):
        self.model_list.delete(0, tk.END)
        conn = db.connect()
        for m in db.list_models(conn):
            mb = m["size_bytes"] / (1024 * 1024)
            self.model_list.insert(tk.END, f"{m['name']}  ({mb:.0f} MB)")
        conn.close()
        if not self.model_list.size():
            self.model_list.insert(tk.END, "Nog geen modellen - kies links een preset.")

    def _selected_model(self):
        sel = self.model_list.curselection()
        if not sel:
            return None
        naam = self.model_list.get(sel[0])
        return naam.rsplit("  (", 1)[0].strip()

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

    def open_models_dir(self):
        """Open de modellenmap in Explorer zodat je er bestanden in kunt zetten."""
        try:
            pad = localmodels.open_models_dir()
            self._log(f"[Map] Geopend: {pad}")
            self._set_status("Modellenmap geopend in Explorer.")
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
        """Eigen .gguf-bestand kiezen; wordt gekopieerd naar de modellenmap."""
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
            return "Geen nieuwe .gguf-bestanden gevonden in de modellenmap."
        self._run_bg(job, "Modellenmap scannen", on_done=self.refresh_models)

    def uninstall(self):
        """Start de uninstaller van de geïnstalleerde app (indien aanwezig)."""
        exe_dir = (sys.executable if getattr(sys, "frozen", False)
                   else os.path.abspath(__file__))
        uninstaller = os.path.join(os.path.dirname(exe_dir), "uninstall.exe")
        if not os.path.isfile(uninstaller):
            messagebox.showinfo(
                "App verwijderen",
                "Geen uninstaller gevonden - je draait waarschijnlijk de losse "
                "exe. Installeer via LLMHub-Setup.exe voor een uninstaller, of "
                "verwijder de exe gewoon handmatig.")
            return
        if not messagebox.askyesno(
                "App verwijderen",
                "Het verwijderprogramma van LLM Hub wordt gestart.\nWindows "
                "vraagt om beheerdersrechten. Doorgaan?"):
            return
        self.destroy()
        subprocess.Popen([uninstaller])

    def make_key(self):
        conn = db.connect()
        raw = apikey.create_key(conn, "startschermsleutel")
        conn.close()
        self._log("[Sleutel] Nieuwe API-sleutel aangemaakt (gekopieerd naar klembord)")
        self.clipboard_clear()
        self.clipboard_append(raw)
        self._set_status("API-sleutel gekopieerd naar je klembord - opslaan!")

    def connect_github(self):
        """GitHub-token vragen en lokaal opslaan; de AI kan het daarna gebruiken."""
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
        self._run_bg(job, "GitHub verbinden")

    def github_status(self):
        def job():
            return connectors.github_status()
        self._run_bg(job, "GitHub-status")


if __name__ == "__main__":
    app = LLMHubApp()
    app.refresh_models()
    app.mainloop()
