"""Venster "Virtuele machines" (QEMU): maken, starten, afsluiten."""

import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import theme
import vm


class VmWindow(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title("Virtuele machines")
        theme.window(self)
        self.geometry(f"{theme.px(980)}x{theme.px(520)}")
        self.minsize(theme.px(760), theme.px(380))
        self._build()
        self._vernieuw()
        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<F5>", lambda e: self._vernieuw())

    def _build(self):
        bar = ttk.Frame(self, style="Bar.TFrame",
                        padding=(theme.px(12), theme.px(9), theme.px(12), 0))
        bar.pack(fill=tk.X)
        theme.icon_button(bar, "Nieuwe VM...", "plus", self.nieuw).pack(
            side=tk.LEFT, padx=(0, 4))
        for tekst, cmd in (("Starten", self.starten), ("Afsluiten", self.afsluiten),
                           ("Geforceerd stoppen", self.forceer)):
            ttk.Button(bar, text=tekst, style="Bar.TButton", command=cmd).pack(
                side=tk.LEFT, padx=(0, 4))
        theme.icon_button(bar, "Verwijderen...", "trash", self.verwijder).pack(
            side=tk.LEFT, padx=(0, 4))
        theme.icon_button(bar, "Verversen", "refresh", self._vernieuw).pack(
            side=tk.RIGHT)
        bar2 = ttk.Frame(self, style="Bar.TFrame",
                         padding=(theme.px(12), theme.px(4), theme.px(12), theme.px(9)))
        bar2.pack(fill=tk.X)
        for tekst, cmd in (("ISO kiezen...", self.iso),
                           ("Windows 11-modus", self.win11),
                           ("Setup nu laten doorgaan", self.bypass_nu),
                           ("Volledig scherm", self.volledig),
                           ("LLM Hub automatisch installeren", self.auto_install)):
            ttk.Button(bar2, text=tekst, style="Bar.TButton", command=cmd).pack(
                side=tk.LEFT, padx=(0, 4))
        bar2.configure(padding=(theme.px(12), theme.px(4), theme.px(12), 0))
        bar3 = ttk.Frame(self, style="Bar.TFrame",
                         padding=(theme.px(12), theme.px(4), theme.px(12), theme.px(9)))
        bar3.pack(fill=tk.X)
        for tekst, cmd in (("Autosave", self.autosave),
                           ("Muis vastleggen", self.muis),
                           ("Starten vanaf autosave", self.start_autosave)):
            ttk.Button(bar3, text=tekst, style="Bar.TButton", command=cmd).pack(
                side=tk.LEFT, padx=(0, 4))
        self.melding = ttk.Label(self, text="", style="Muted.TLabel",
                                 padding=(theme.px(16), theme.px(8)),
                                 wraplength=theme.px(900), justify="left")
        self.melding.pack(fill=tk.X, side=tk.BOTTOM)
        body = ttk.Frame(self, padding=theme.px(16))
        body.pack(fill=tk.BOTH, expand=True)
        kol = ("naam", "status", "ram", "cpu", "schijf")
        self.tree = ttk.Treeview(body, columns=kol, show="headings",
                                 selectmode="browse")
        for k, t, w, a in (("naam", "Naam", 220, "w"), ("status", "Status", 210, "w"),
                           ("ram", "RAM", 90, "e"), ("cpu", "CPU's", 70, "e"),
                           ("schijf", "Schijf", 90, "e")):
            self.tree.heading(k, text=t, anchor=a)
            self.tree.column(k, width=theme.px(w), anchor=a)
        self.tree.pack(fill=tk.BOTH, expand=True)
        self.tree.bind("<Double-1>", lambda e: self.starten())
        self._tik()

    def _tik(self):
        """Status elke paar seconden bijwerken (stopt vanzelf bij sluiten)."""
        self._vernieuw(stil=True)
        theme.after(self, 4000, self._tik)

    def _vernieuw(self, stil=False):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for n in vm.list_vms():
            try:
                c = vm.load(n)
            except Exception:
                continue
            self.tree.insert("", tk.END, iid=n, values=(
                n, ("draait" if vm.is_running(n) else "gestopt")
                + (" (Win 11)" if c.get("windows11") else "")
                + (" +LLM Hub" if c.get("install_llmhub") else "")
                + (" +vol" if c.get("fullscreen") else "")
                + (" +auto" if c.get("autosave", True) else ""),
                f"{c['ram_mb']} MB", c["cpus"], f"{c['disk_gb']} GB"))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        if not stil:
            self.melding.config(
                text="" if vm.qemu_available() else vm.INSTALL_HINT)

    def _gekozen(self):
        sel = self.tree.selection()
        if not sel:
            self.melding.config(text="Kies eerst een virtuele machine.")
            return None
        return sel[0]

    def _bg(self, job):
        self.melding.config(text="Bezig...")

        def run():
            try:
                tekst = job()
            except Exception as exc:
                tekst = f"FOUT: {exc}"
            q = getattr(self.master, "gui_q", None)
            if q is not None:
                q.put(self._klaar, tekst)
        threading.Thread(target=run, daemon=True).start()

    def _klaar(self, tekst):
        try:
            self.melding.config(text=tekst)
            self._vernieuw(stil=True)
        except tk.TclError:
            pass

    def starten(self):
        n = self._gekozen()
        if n:
            self._bg(lambda: vm.start(n))

    def afsluiten(self):
        n = self._gekozen()
        if n:
            self._bg(lambda: vm.stop(n))

    def forceer(self):
        n = self._gekozen()
        if n and messagebox.askyesno(
                "Geforceerd stoppen",
                f"'{n}' meteen stoppen? Niet-opgeslagen werk in de VM gaat "
                "verloren.", parent=self):
            self._bg(lambda: vm.stop(n, force=True))

    def iso(self):
        n = self._gekozen()
        if not n:
            return
        pad = filedialog.askopenfilename(
            parent=self, title="Installatie-ISO kiezen",
            filetypes=[("ISO-bestanden", "*.iso"), ("Alle bestanden", "*.*")])
        if pad:
            try:
                vm.set_iso(n, pad)
                self.melding.config(text="ISO gekoppeld; geldt bij de volgende start.")
            except vm.VmError as exc:
                self.melding.config(text=f"FOUT: {exc}")

    def verwijder(self):
        n = self._gekozen()
        if not n:
            return
        if vm.is_running(n):
            self.melding.config(text=f"'{n}' draait nog. Sluit hem eerst af of stop hem.")
            return
        if not messagebox.askyesno(
                "VM verwijderen",
                f"'{n}' definitief verwijderen?\n\nDe virtuele schijf met alles "
                "wat erop staat en alle instellingen van deze VM gaan verloren. "
                "Dit kan niet ongedaan worden gemaakt.", icon="warning",
                default="no", parent=self):
            return
        try:
            self.melding.config(text=vm.delete(n))
        except vm.VmError as exc:
            self.melding.config(text=f"FOUT: {exc}")
        self._vernieuw(stil=True)

    def _wissel(self, sleutel, setter, aan_tekst, uit_tekst, standaard=False):
        n = self._gekozen()
        if not n:
            return
        nu = not vm.load(n).get(sleutel, standaard)
        try:
            setter(n, nu)
        except vm.VmError as exc:
            self.melding.config(text=f"FOUT: {exc}")
            return
        self.melding.config(text=aan_tekst if nu else uit_tekst)
        self._vernieuw(stil=True)

    def autosave(self):
        self._wissel("autosave", vm.set_autosave,
                     f"Autosave AAN: zolang de VM draait wordt elke {vm.AUTOSAVE_MINUTES} "
                     "minuten de toestand bewaard (de VM staat dan heel even stil). "
                     "Geldt vanaf de volgende start.",
                     "Autosave uit.", standaard=True)

    def muis(self):
        self._wissel("mouse_capture", vm.set_mouse_capture,
                     "Muis vastleggen AAN: de muis blijft in het VM-venster tot je "
                     "Ctrl+Alt+G drukt. Geldt vanaf de volgende start.",
                     "Muis vastleggen uit: de muis loopt vrij tussen pc en VM "
                     "(aanwijzer zonder vastleggen). Geldt vanaf de volgende start.",
                     standaard=True)

    def start_autosave(self):
        n = self._gekozen()
        if n:
            self._bg(lambda: vm.start(n, restore=True))

    def volledig(self):
        self._wissel("fullscreen", vm.set_fullscreen,
                     "Volledig scherm AAN bij de volgende start. In een draaiende "
                     "VM wissel je met Ctrl+Alt+F.", "Volledig scherm uit.")

    def auto_install(self):
        self._wissel("install_llmhub", vm.set_install_llmhub,
                     "LLM Hub wordt automatisch geinstalleerd bij de eerste keer "
                     "inloggen in Windows (Windows 11-modus staat nu ook aan). "
                     "Geldt voor een installatie die nog moet beginnen.",
                     "Automatisch installeren van LLM Hub uit.")

    def bypass_nu(self):
        n = self._gekozen()
        if n:
            self._bg(lambda: vm.bypass_windows11_now(n),
                     "Bezig met typen in de VM - raak het VM-venster niet aan...")

    def win11(self):
        n = self._gekozen()
        if not n:
            return
        nu = not vm.load(n).get("windows11")
        try:
            vm.set_windows11(n, nu)
        except vm.VmError as exc:
            self.melding.config(text=f"FOUT: {exc}")
            return
        self.melding.config(text=(
            "Windows 11-modus AAN: Setup slaat de TPM-, Secure Boot-, RAM-, "
            "schijf- en CPU-controle over. Start de VM opnieuw op. Geef hem "
            "minstens 4096 MB, 2 processors en 64 GB schijf." if nu else
            "Windows 11-modus uit."))
        self._vernieuw(stil=True)

    def nieuw(self):
        win = tk.Toplevel(self)
        win.title("Nieuwe virtuele machine")
        theme.window(win)
        win.transient(self)
        win.resizable(False, False)
        f = ttk.Frame(win, padding=theme.px(18))
        f.pack()
        velden = {}
        for r, (sl, lab, std) in enumerate((
                ("naam", "Naam", ""), ("ram_mb", "Geheugen (MB)", "2048"),
                ("cpus", "Processors", "2"), ("disk_gb", "Schijf (GB)", "20"),
                ("iso", "Installatie-ISO (optioneel)", ""))):
            ttk.Label(f, text=lab).grid(row=r * 2, column=0, sticky="w",
                                        columnspan=2)
            v = tk.StringVar(value=std)
            velden[sl] = v
            ttk.Entry(f, textvariable=v, width=40).grid(
                row=r * 2 + 1, column=0, sticky="ew", pady=(2, theme.px(8)))
        ttk.Button(f, text="Bladeren...", command=lambda: velden["iso"].set(
            filedialog.askopenfilename(parent=win, filetypes=[
                ("ISO-bestanden", "*.iso"), ("Alle bestanden", "*.*")])
            or velden["iso"].get())).grid(row=9, column=1, padx=(6, 0))
        w11 = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Windows 11 (slaat TPM/Secure Boot-controle over)",
                        variable=w11, command=lambda: (
                            velden["ram_mb"].set("4096"), velden["disk_gb"].set("64"))
                        if w11.get() else None).grid(
            row=10, column=0, columnspan=2, sticky="w", pady=(0, theme.px(6)))
        vol = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="Volledig scherm", variable=vol).grid(
            row=13, column=0, columnspan=2, sticky="w")
        inst = tk.BooleanVar(value=False)
        ttk.Checkbutton(f, text="LLM Hub automatisch installeren in Windows",
                        variable=inst, command=lambda: (w11.set(True), (
                            velden["ram_mb"].set("4096"), velden["disk_gb"].set("64")))
                        if inst.get() else None).grid(
            row=14, column=0, columnspan=2, sticky="w")
        fout = ttk.Label(f, text="", style="Danger.TLabel", wraplength=theme.px(360))
        fout.grid(row=15, column=0, columnspan=2, sticky="w")

        def maak():
            try:
                vm.create(velden["naam"].get(), velden["ram_mb"].get(),
                          velden["cpus"].get(), velden["disk_gb"].get(),
                          velden["iso"].get().strip(), w11.get())
                if vol.get():
                    vm.set_fullscreen(velden["naam"].get().strip(), True)
                if inst.get():
                    vm.set_install_llmhub(velden["naam"].get().strip(), True)
            except vm.VmError as exc:
                fout.config(text=str(exc))
                return
            win.destroy()
            self._vernieuw()
            self.melding.config(text="VM gemaakt. Kies hem en klik op Starten.")
        kn = ttk.Frame(f)
        kn.grid(row=16, column=0, columnspan=2, sticky="e", pady=(theme.px(10), 0))
        ttk.Button(kn, text="Annuleren", command=win.destroy).pack(side=tk.RIGHT)
        ttk.Button(kn, text="Maken", style="Accent.TButton", command=maak).pack(
            side=tk.RIGHT, padx=(0, 6))
        win.bind("<Escape>", lambda e: win.destroy())


def open_vms(master):
    return VmWindow(master)
