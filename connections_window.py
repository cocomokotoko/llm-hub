"""Venster "Alle verbindingen": GitHub, Zoho Desk, Google en Proton Mail."""

import threading
import tkinter as tk
from tkinter import ttk, messagebox

import connectors
import services
import theme

# GitHub gebruikt het bestaande token-mechanisme uit connectors.py
GITHUB = {
    "titel": "GitHub",
    "help": ("Maak op github.com/settings/tokens een fine-grained token met "
             "toegang tot de repo's die je wilt delen."),
    "velden": [("token", "Personal Access Token", True, "")],
}
ORDE = ["github", "zoho", "google", "proton"]


def _info(naam):
    return GITHUB if naam == "github" else services.SERVICES[naam]


def _verbonden(naam):
    if naam == "github":
        return bool(connectors.get_github_token())
    return services.is_connected(naam)


class ConnectionsWindow(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Alle verbindingen")
        theme.window(self)
        self.geometry(f"{theme.px(760)}x{theme.px(520)}")
        self.minsize(theme.px(640), theme.px(420))
        self.vars = {}
        self.naam = None
        self._build()
        self.tree.selection_set(ORDE[0])
        self.bind("<Escape>", lambda e: self.destroy())

    def _build(self):
        body = ttk.Frame(self, padding=theme.px(16))
        body.pack(fill=tk.BOTH, expand=True)
        body.columnconfigure(1, weight=1)
        body.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(body, show="tree", selectmode="browse",
                                 height=6)
        self.tree.grid(row=0, column=0, sticky="ns", padx=(0, theme.px(16)))
        self.tree.column("#0", width=theme.px(290), stretch=False)
        self.tree.bind("<<TreeviewSelect>>", self._select)
        theme.watch(self.tree, self._paint)
        self.form = ttk.Frame(body)
        self.form.grid(row=0, column=1, sticky="nsew")
        self.form.columnconfigure(0, weight=1)
        self.melding = ttk.Label(self, text="", style="Muted.TLabel",
                                 padding=(theme.px(16), 0, theme.px(16),
                                          theme.px(12)), wraplength=theme.px(700),
                                 justify="left")
        self.melding.pack(fill=tk.X, side=tk.BOTTOM)

    def _paint(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for n in ORDE:
            stand = "verbonden" if _verbonden(n) else "niet verbonden"
            self.tree.insert("", tk.END, iid=n,
                             text=f"{_info(n)['titel']}  ({stand})")
        if sel:
            self.tree.selection_set(sel)

    def _select(self, _e=None):
        sel = self.tree.selection()
        if not sel or sel[0] == self.naam:
            return
        self.naam = sel[0]
        for w in self.form.winfo_children():
            w.destroy()
        info = _info(self.naam)
        ttk.Label(self.form, text=info["titel"], style="Head.TLabel").grid(
            row=0, column=0, sticky="w")
        ttk.Label(self.form, text=info["help"], style="Muted.TLabel",
                  wraplength=theme.px(440), justify="left").grid(
            row=1, column=0, sticky="w", pady=(theme.px(4), theme.px(12)))
        huidig = {} if self.naam == "github" else services.get_service(self.naam)
        self.vars = {}
        r = 2
        for sleutel, label, geheim, standaard in info["velden"]:
            ttk.Label(self.form, text=label).grid(row=r, column=0, sticky="w")
            var = tk.StringVar(value=huidig.get(sleutel, standaard))
            self.vars[sleutel] = var
            ttk.Entry(self.form, textvariable=var, show="\u2022" if geheim else "",
                      width=48).grid(row=r + 1, column=0, sticky="ew",
                                     pady=(2, theme.px(8)))
            r += 2
        if self.naam == "zoho":
            zb = ttk.Frame(self.form)
            zb.grid(row=r, column=0, sticky="w", pady=(0, theme.px(10)))
            ttk.Button(zb, text="Koppelen via browser", style="Accent.TButton",
                       command=self.zoho_browser).pack(side=tk.LEFT)
            ttk.Button(zb, text="Zoho API Console openen",
                       command=self.zoho_console).pack(side=tk.LEFT, padx=6)
            ttk.Label(self.form, text=(
                "Maak in de API Console een 'Server-based Application' met "
                f"redirect-URI {services.zoho_redirect_uri()}, vul hierboven "
                "alleen datacenter, client-ID en client-secret in en klik op "
                "Koppelen via browser. Refresh-token en organisatie-ID worden "
                "dan vanzelf ingevuld."), style="Muted.TLabel",
                wraplength=theme.px(440), justify="left").grid(
                row=r + 1, column=0, sticky="w", pady=(0, theme.px(10)))
            r += 2
        knoppen = ttk.Frame(self.form)
        knoppen.grid(row=r, column=0, sticky="w", pady=(theme.px(6), 0))
        ttk.Button(knoppen, text="Opslaan en testen", style="Accent.TButton" if self.naam != "zoho" else "TButton",
                   command=self.opslaan).pack(side=tk.LEFT)
        ttk.Button(knoppen, text="Testen", command=self.testen).pack(
            side=tk.LEFT, padx=6)
        ttk.Button(knoppen, text="Verwijderen", style="Danger.TButton",
                   command=self.verwijderen).pack(side=tk.LEFT)
        self.melding.config(text="Gegevens worden alleen op deze pc bewaard.")

    def _waarden(self):
        return {k: v.get() for k, v in self.vars.items()}

    def _bg(self, job, bericht="Bezig..."):
        naam = self.naam
        self.melding.config(text=bericht)

        def run():
            try:
                tekst = job()
            except Exception as exc:
                tekst = f"FOUT: {exc}"
            gui_q = getattr(self.master, "gui_q", None)
            if gui_q is not None:
                gui_q.put(self._klaar, naam, tekst)
        threading.Thread(target=run, daemon=True).start()

    def _klaar(self, naam, tekst):
        try:
            self.melding.config(text=tekst)
            self._paint()
        except tk.TclError:
            pass  # venster is intussen gesloten

    def opslaan(self):
        naam, w = self.naam, self._waarden()
        if naam == "github":
            self._bg(lambda: connectors.set_github_token(w["token"]))
            return
        services.set_service(naam, w)
        self._bg(lambda: services.test(naam))

    def zoho_console(self):
        import webbrowser
        webbrowser.open(services.zoho_console_url(self.vars["dc"].get().strip()))

    def zoho_browser(self):
        w = self._waarden()

        def job():
            tekst = services.zoho_connect(w)
            self.master.gui_q.put(self._velden_vullen)
            return tekst
        self._bg(job, "Browser geopend - geef daar toestemming (je hebt 4 minuten)...")

    def _velden_vullen(self):
        try:
            if self.naam == "zoho":
                for k, v in services.get_service("zoho").items():
                    if k in self.vars:
                        self.vars[k].set(v)
        except tk.TclError:
            pass

    def testen(self):
        naam = self.naam
        if naam == "github":
            self._bg(connectors.github_status)
        else:
            self._bg(lambda: services.test(naam))

    def verwijderen(self):
        naam = self.naam
        if not messagebox.askyesno("Verwijderen",
                                   f"Verbinding met {_info(naam)['titel']} "
                                   "van deze pc verwijderen?", parent=self):
            return
        if naam == "github":
            connectors.remove_github_token()
        else:
            services.remove_service(naam)
        for v in self.vars.values():
            v.set("")
        self.melding.config(text="Verwijderd.")
        self._paint()


def open_connections(master):
    return ConnectionsWindow(master)
