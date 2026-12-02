#!/usr/bin/env python3
"""LLM Hub startscherm - nieuwste versie - Windows .exe met auto-update.

Grafische frontend (Tkinter), gecompileerd naar LLMHub.exe met
build_windows.bat. Bij het opstarten en via de knop wordt gecontroleerd
op een nieuwere versie (auto-update, updater.py).
"""

import threading
import tkinter as tk
from tkinter import messagebox, scrolledtext

import apikey
import db
import updater
import version


class StartScreen(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"LLM Hub v{version.APP_VERSION} - Windows")
        self.geometry("620x440")
        self._build()
        self.after(1500, lambda: self._async_check(first_run=True))

    def _build(self):
        bar = tk.Frame(self)
        bar.pack(fill=tk.X, padx=8, pady=6)
        tk.Label(bar, text=f"LLM Hub v{version.APP_VERSION}").pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="Modellen", command=self.show_models).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="API-sleutel", command=self.make_key).pack(side=tk.LEFT, padx=4)
        tk.Button(bar, text="Check updates", command=self.check_updates).pack(side=tk.LEFT, padx=4)
        self.log = scrolledtext.ScrolledText(self, height=20)
        self.log.pack(fill=tk.BOTH, expand=True, padx=8, pady=6)

    def _append(self, text: str):
        self.log.insert(tk.END, text + "\n")
        self.log.see(tk.END)

    def show_models(self):
        conn = db.connect()
        rows = db.list_models(conn)
        conn.close()
        if not rows:
            self._append("Nog geen modellen geinstalleerd (pull via de CLI).")
        for m in rows:
            self._append(f"- {m['name']}  ({m['size_bytes']} bytes)")

    def make_key(self):
        conn = db.connect()
        raw = apikey.create_key(conn, "startschermsleutel")
        conn.close()
        messagebox.showinfo(
            "API-sleutel aangemaakt",
            "Kopieer nu - deze wordt maar een keer getoond:\n\n" + raw,
        )

    def check_updates(self):
        self._async_check()

    def _async_check(self, first_run: bool = False):
        def run():
            msg = updater.check_and_download()
            prefix = "" if first_run else ""
            self.after(0, lambda: self._append(prefix + msg))
        threading.Thread(target=run, daemon=True).start()


if __name__ == "__main__":
    StartScreen().mainloop()
