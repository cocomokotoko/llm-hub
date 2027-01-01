#!/usr/bin/env python3
"""LLM Hub startscherm - Windows, macOS en Linux, met auto-update.

Een gewoon desktopvenster: menubalk, werkbalk, sorteerbare modellenlijst
met zoekveld, een zijpaneel met presets/verbindingen/onderhoud en een
statusbalk. Licht en donker (Beeld > Donkere modus), lettergrootte
instelbaar en sneltoetsen voor alles wat je vaak doet (F1 toont ze).

Thread-veiligheid: alle achtergrondtaken lopen via GuiQueue
(githread.py); geen enkele thread raakt tkinter direct aan.
De exe bevat de universele engine (AVX, zonder AVX2) en werkt daarmee
op elke CPU sinds 2011.
"""

import os
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import apikey
import connectors
import db
import downloader
import localmodels
import preset
import theme
import updater
import version
from chat_window import ChatWindow
from githread import GuiQueue

PRESET_INFO = {
    "klein": ("Klein en snel", "Qwen2.5-0.5B - draait op bijna elke pc"),
    "gebalanceerd": ("Gebalanceerd", "Llama-3.2-1B - beste mix snelheid/kwaliteit"),
    "kwaliteit": ("Kwaliteit", "TinyLlama-1.1B met 8k-context - betere antwoorden"),
}

EMPTY_IID = "__leeg__"

SHORTCUTS = [
    ("Enter / dubbelklik", "Chatten met het geselecteerde model"),
    (theme.accel_label("T"), "Studiefunctie openen"),
    (theme.accel_label("O"), "Eigen model (.gguf) toevoegen"),
    ("F5", "Modellenmap opnieuw scannen"),
    (theme.accel_label("F"), "Zoeken in de modellenlijst"),
    ("Esc", "Zoekveld leegmaken"),
    (theme.accel_label("Shift-D"), "Donkere modus aan/uit"),
    (theme.accel_label("plus"), "Lettergrootte groter"),
    (theme.accel_label("minus"), "Lettergrootte kleiner"),
    (theme.accel_label("0"), "Lettergrootte standaard"),
    ("F1", "Dit overzicht"),
    (theme.accel_label("Q"), "Afsluiten"),
]


def _enable_dpi_awareness():
    """Windows: scherp tekenen op schermen met schaling (125%, 150%, ...)."""
    if not sys.platform.startswith("win"):
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _format_size(size_bytes):
    mb = (size_bytes or 0) / (1024 * 1024)
    if mb >= 1024:
        return f"{mb / 1024:.1f} GB".replace(".", ",")
    return f"{mb:.0f} MB"


class LLMHubApp(tk.Tk):
    def __init__(self):
        super().__init__()
        theme.setup(self)
        self.title("LLM Hub")
        self.geometry(f"{theme.px(1120)}x{theme.px(780)}")
        self.minsize(theme.px(900), theme.px(620))
        self._busy = False
        self._models = []            # [(naam, bytes)] ongefilterd
        self._iid_name = {}          # treeview-iid -> modelnaam
        self._sort = ("naam", False)  # (kolom, omgekeerd)
        self.filter_var = tk.StringVar()
        self.gui_q = GuiQueue()
        self._poll_queue()
        self._build_menu()
        self._build()
        self._bind_keys()
        self.after(600, self._startup)

    # ---------------- opbouw ----------------

    def _build_menu(self):
        bar = tk.Menu(self)
        self.config(menu=bar)

        def menu(label):
            m = tk.Menu(bar, tearoff=False)
            theme.watch(m, lambda: theme.style_menu(m))
            bar.add_cascade(label=label, menu=m)
            return m

        theme.watch(bar, lambda: theme.style_menu(bar))

        m = menu("Bestand")
        theme.menu_item(m, "Eigen model (.gguf) toevoegen...", self.add_own_model, "O")
        theme.menu_item(m, "Modellenmap openen", self.open_models_dir)
        theme.menu_item(m, "Modellenmap opnieuw scannen", self.rescan,
                        shown="F5")
        m.add_separator()
        theme.menu_item(m, "Afsluiten", self.destroy, "Q")

        m = menu("Model")
        theme.menu_item(m, "Chatten met selectie", self.open_chat,
                        shown="Enter")
        theme.menu_item(m, "Studiefunctie openen", self.open_study, "T")
        theme.menu_item(m, "Virtuele machines...", self.open_vms)
        m.add_separator()
        sub = tk.Menu(m, tearoff=False)
        theme.watch(sub, lambda: theme.style_menu(sub))
        for name, (titel, _omschrijving) in PRESET_INFO.items():
            sub.add_command(label=titel,
                            command=lambda n=name: self.install_preset(n))
        m.add_cascade(label="Preset installeren", menu=sub)

        m = menu("Verbindingen")
        theme.menu_item(m, "GitHub verbinden...", self.connect_github)
        theme.menu_item(m, "GitHub-status", self.github_status)
        theme.menu_item(m, "Alle verbindingen...", self.open_connections)
        theme.menu_item(m, "API-sleutel aanmaken", self.make_key)

        m = menu("Beeld")
        theme.add_dark_toggle(m)
        m.add_separator()
        theme.menu_item(m, "Lettergrootte groter", lambda: theme.change_font(1), "plus")
        theme.menu_item(m, "Lettergrootte kleiner", lambda: theme.change_font(-1), "minus")
        theme.menu_item(m, "Lettergrootte standaard", lambda: theme.change_font(0), "0")
        m.add_separator()
        theme.menu_item(m, "Zoeken in modellen", self.focus_filter, "F")

        m = menu("Help")
        theme.menu_item(m, "Sneltoetsen", self.show_shortcuts, shown="F1")
        theme.menu_item(m, "Op updates controleren",
                        lambda: self._run_bg(updater.check_and_download, "Update-check"))
        theme.menu_item(m, "App verwijderen...", self.uninstall)
        m.add_separator()
        theme.menu_item(m, "Over LLM Hub", lambda: theme.show_about(self, version.APP_VERSION))

    def _build(self):
        # Werkbalk
        bar = ttk.Frame(self, style="Bar.TFrame", padding=(theme.px(12), theme.px(9)))
        bar.pack(fill=tk.X)
        for tekst, icon, cmd in (("Chatten", "chat", self.open_chat),
                                 ("Studie", "study", self.open_study)):
            theme.icon_button(bar, tekst, icon, cmd).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Separator(bar, orient=tk.VERTICAL).pack(side=tk.LEFT, fill=tk.Y,
                                                    padx=10, pady=2)
        for tekst, icon, cmd in (("Model toevoegen...", "plus", self.add_own_model),
                                 ("Opnieuw scannen", "refresh", self.rescan)):
            theme.icon_button(bar, tekst, icon, cmd).pack(side=tk.LEFT, padx=(0, 4))
        self.filter_entry = ttk.Entry(bar, textvariable=self.filter_var, width=24)
        self.filter_entry.pack(side=tk.RIGHT)
        ttk.Label(bar, text="Zoeken:", style="Bar.TLabel").pack(
            side=tk.RIGHT, padx=(0, 6))
        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X)

        # Statusbalk (eerst packen zodat hij onderaan blijft)
        sb = ttk.Frame(self, style="Bar.TFrame", padding=(theme.px(14), theme.px(6)))
        sb.pack(fill=tk.X, side=tk.BOTTOM)
        self.status = ttk.Label(sb, text="Klaar.", style="Bar.TLabel", anchor="w")
        self.status.pack(side=tk.LEFT, fill=tk.X, expand=True)
        ttk.Label(sb, text=f"v{version.APP_VERSION}", style="Bar.TLabel").pack(
            side=tk.RIGHT)
        ttk.Separator(sb, orient=tk.VERTICAL).pack(side=tk.RIGHT, fill=tk.Y, padx=8)
        self.pill_modellen = ttk.Label(sb, text="- modellen", style="Bar.TLabel")
        self.pill_modellen.pack(side=tk.RIGHT)
        ttk.Separator(sb, orient=tk.VERTICAL).pack(side=tk.RIGHT, fill=tk.Y, padx=8)
        self.pill_github = ttk.Label(sb, text="GitHub: -", style="Bar.TLabel")
        self.pill_github.pack(side=tk.RIGHT)
        ttk.Separator(self, orient=tk.HORIZONTAL).pack(fill=tk.X, side=tk.BOTTOM)

        # Hoofdgebied: lijst links, zijpaneel rechts
        body = ttk.Frame(self, padding=theme.px(18))
        body.pack(fill=tk.BOTH, expand=True)
        body.columnconfigure(0, weight=1)
        body.rowconfigure(0, weight=1)

        links = ttk.Frame(body)
        links.grid(row=0, column=0, sticky="nsew", padx=(0, theme.px(18)))
        links.columnconfigure(0, weight=1)
        links.rowconfigure(1, weight=1)
        ttk.Label(links, text="Geïnstalleerde modellen", style="Bold.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 6))
        self.model_tree = ttk.Treeview(links, columns=("naam", "grootte"),
                                       show="headings", selectmode="browse")
        self.model_tree.heading("naam", text="Model",
                                command=lambda: self._sort_by("naam"))
        self.model_tree.heading("grootte", text="Grootte",
                                command=lambda: self._sort_by("grootte"))
        self.model_tree.column("naam", width=theme.px(380), anchor="w")
        self.model_tree.column("grootte", width=theme.px(90), anchor="e",
                               stretch=False)
        self.model_tree.heading("naam", anchor="w")
        self.model_tree.heading("grootte", anchor="e")
        scroll = ttk.Scrollbar(links, orient=tk.VERTICAL,
                               command=self.model_tree.yview)
        self.model_tree.configure(yscrollcommand=scroll.set)
        self.model_tree.grid(row=1, column=0, sticky="nsew")
        scroll.grid(row=1, column=1, sticky="ns")
        theme.watch(self.model_tree, lambda: self.model_tree.tag_configure(
            "leeg", foreground=theme.color("muted")))
        self.model_tree.bind("<Double-Button-1>", lambda e: self.open_chat())
        self.model_tree.bind("<Return>", lambda e: self.open_chat())
        self._build_context_menu()

        rechts = ttk.Frame(body, width=theme.px(290))
        rechts.grid(row=0, column=1, sticky="ns")
        rechts.grid_propagate(False)
        self._build_side(rechts)

        self.filter_var.trace_add("write", lambda *a: self._fill_models())
        self.refresh_models()

    def _build_side(self, parent):
        presets = ttk.LabelFrame(parent, text="Presets", padding=theme.px(10))
        presets.pack(fill=tk.X)
        for i, (name, (titel, omschrijving)) in enumerate(PRESET_INFO.items()):
            rij = ttk.Frame(presets)
            rij.pack(fill=tk.X, pady=(0 if i == 0 else 6, 0))
            kop = ttk.Frame(rij)
            kop.pack(fill=tk.X)
            ttk.Label(kop, text=titel, style="Bold.TLabel").pack(side=tk.LEFT)
            ttk.Button(kop, text="Installeren",
                       command=lambda n=name: self.install_preset(n)).pack(
                side=tk.RIGHT)
            ttk.Label(rij, text=omschrijving, style="Muted.TLabel",
                      wraplength=theme.px(300), justify="left").pack(anchor="w")

        verb = ttk.LabelFrame(parent, text="Verbindingen", padding=theme.px(10))
        verb.pack(fill=tk.X, pady=(theme.px(10), 0))
        self.github_label = ttk.Label(verb, text="GitHub: controleren...",
                                      style="Muted.TLabel")
        self.github_label.pack(anchor="w", pady=(0, 6))
        rij = ttk.Frame(verb)
        rij.pack(fill=tk.X)
        ttk.Button(rij, text="Verbinden...", command=self.connect_github).pack(
            side=tk.LEFT)
        ttk.Button(rij, text="Status", command=self.github_status).pack(
            side=tk.LEFT, padx=6)
        ttk.Button(verb, text="Alle verbindingen...",
                   command=self.open_connections).pack(anchor="w", pady=(6, 0))
        ttk.Button(verb, text="API-sleutel aanmaken", command=self.make_key).pack(
            anchor="w", pady=(6, 0))

        onderhoud = ttk.LabelFrame(parent, text="Onderhoud", padding=theme.px(10))
        onderhoud.pack(fill=tk.X, pady=(theme.px(10), 0))
        ttk.Button(onderhoud, text="Virtuele machines...",
                   command=self.open_vms).pack(anchor="w", pady=(0, 6))
        ttk.Button(onderhoud, text="Modellenmap openen",
                   command=self.open_models_dir).pack(anchor="w")
        ttk.Button(onderhoud, text="Op updates controleren",
                   command=lambda: self._run_bg(updater.check_and_download,
                                                "Update-check")).pack(
            anchor="w", pady=(6, 0))
        ttk.Button(onderhoud, text="App verwijderen...", style="Danger.TButton",
                   command=self.uninstall).pack(anchor="w", pady=(6, 0))

    def _build_context_menu(self):
        self.ctx = tk.Menu(self, tearoff=False)
        theme.watch(self.ctx, lambda: theme.style_menu(self.ctx))
        self.ctx.add_command(label="Chatten", command=self.open_chat)
        self.ctx.add_command(label="Studiefunctie", command=self.open_study)
        self.ctx.add_separator()
        self.ctx.add_command(label="Naam kopiëren", command=self.copy_model_name)

        def popup(event):
            rij = self.model_tree.identify_row(event.y)
            if rij and rij != EMPTY_IID:
                self.model_tree.selection_set(rij)
                self.ctx.tk_popup(event.x_root, event.y_root)
        for seq in theme.context_menu_events():
            self.model_tree.bind(seq, popup)

    def _bind_keys(self):
        theme.bind_accel(self, "o", self.add_own_model)
        theme.bind_accel(self, "t", self.open_study)
        theme.bind_accel(self, "f", self.focus_filter)
        theme.bind_accel(self, "q", self.destroy)
        theme.bind_view_keys(self)
        theme.bind_key(self, "<F5>", self.rescan)
        theme.bind_key(self, "<F1>", self.show_shortcuts)
        self.filter_entry.bind("<Escape>", self._clear_filter)

    # ---------------- weergave ----------------

    def show_shortcuts(self):
        theme.show_shortcuts(self, SHORTCUTS)

    def focus_filter(self):
        self.filter_entry.focus_set()
        self.filter_entry.selection_range(0, tk.END)

    def _clear_filter(self, event=None):
        self.filter_var.set("")
        self.model_tree.focus_set()
        return "break"

    def copy_model_name(self):
        naam = self._selected_model()
        if naam:
            self.clipboard_clear()
            self.clipboard_append(naam)
            self._set_status(f"Gekopieerd: {naam}")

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
            self.pill_github.config(text=f"GitHub: {login}", style="BarOk.TLabel")
            self.github_label.config(text=f"GitHub: verbonden als {login}",
                                     style="Ok.TLabel")
        elif "niet verbonden" in tekst:
            self.pill_github.config(text="GitHub: niet verbonden",
                                    style="Bar.TLabel")
            self.github_label.config(text="GitHub: niet verbonden",
                                     style="Muted.TLabel")

    # ---- modellenlijst ----

    def refresh_models(self):
        conn = db.connect()
        self._models = [(m["name"], m["size_bytes"] or 0)
                        for m in db.list_models(conn)]
        conn.close()
        self._fill_models()

    def _sort_by(self, kolom):
        huidig, omgekeerd = self._sort
        self._sort = (kolom, not omgekeerd if huidig == kolom else False)
        self._fill_models()

    def _fill_models(self):
        kolom, omgekeerd = self._sort
        zoek = self.filter_var.get().strip().lower()
        lijst = [m for m in self._models if zoek in m[0].lower()]
        if kolom == "grootte":
            lijst.sort(key=lambda m: m[1], reverse=omgekeerd)
        else:
            lijst.sort(key=lambda m: m[0].lower(), reverse=omgekeerd)

        vorige = self._selected_model()
        tree = self.model_tree
        tree.delete(*tree.get_children())
        self._iid_name = {}
        for i, (naam, grootte) in enumerate(lijst):
            iid = f"m{i}"
            self._iid_name[iid] = naam
            tree.insert("", tk.END, iid=iid,
                        values=(naam, _format_size(grootte)))
            if naam == vorige:
                tree.selection_set(iid)
        if not lijst:
            tekst = ("(geen modellen gevonden voor dit zoekwoord)" if zoek and self._models
                     else "(nog geen modellen - installeer rechts een preset)")
            tree.insert("", tk.END, iid=EMPTY_IID, values=(tekst, ""),
                        tags=("leeg",))
        pijl = " ▼" if omgekeerd else " ▲"
        tree.heading("naam", text="Model" + (pijl if kolom == "naam" else ""))
        tree.heading("grootte", text="Grootte" + (pijl if kolom == "grootte" else ""))

        totaal = len(self._models)
        if zoek and totaal:
            tekst = f"{len(lijst)} van {totaal} modellen"
        else:
            tekst = f"{totaal} model{'len' if totaal != 1 else ''}"
        self.pill_modellen.config(text=tekst,
                                  style="BarOk.TLabel" if totaal else "Bar.TLabel")

    def _selected_model(self):
        sel = self.model_tree.selection()
        if not sel:
            return None
        return self._iid_name.get(sel[0])

    def _eerste_of_geselecteerd_model(self):
        """Geselecteerd model, of anders het eerste geïnstalleerde."""
        name = self._selected_model()
        if name:
            return name
        eerste = self.model_tree.get_children()
        if eerste and eerste[0] in self._iid_name:
            return self._iid_name[eerste[0]]
        return self._models[0][0] if self._models else None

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
        """Open het studie-venster (notities, flashcards, mindmap, AI-hulp).

        Notities, flashcards en mindmaps werken zonder model; alleen de
        AI-onderdelen hebben er een nodig.
        """
        name = self._eerste_of_geselecteerd_model()
        if name:
            conn = db.connect()
            bestaat = db.get_model_path(conn, name)
            conn.close()
            if not bestaat:
                name = None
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
        if not sys.platform.startswith("win"):
            messagebox.showinfo(
                "App verwijderen",
                "Op dit systeem is er geen installer. Verwijder gewoon het "
                "programmabestand. Je gegevens en modellen staan in de map "
                f"{os.path.join(os.path.expanduser('~'), '.llm_hub')}; die "
                "kun je daarna ook weggooien.")
            return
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
        token = theme.ask_string(
            self, "GitHub verbinden",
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

    def open_vms(self):
        import vm_window
        vm_window.open_vms(self)

    def open_connections(self):
        import connections_window
        connections_window.open_connections(self)

    def github_status(self):
        def job():
            return connectors.github_status()
        self._run_bg(job, "GitHub-status", on_done=self._gh_pill)


if __name__ == "__main__":
    _enable_dpi_awareness()
    app = LLMHubApp()
    app.mainloop()
