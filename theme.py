"""Gedeeld uiterlijk van LLM Hub: licht en donker, lettertypen, sneltoetsen.

Een moderne, strakke desktopstijl: systeemlettertype, platte vlakken met
dunne randen, koele grijsblauwe vlakken, ruime witruimte en een enkele
accentkleur (blauw). Geen emoji, geen verlopen.

Gebruik in elk venster:

    import theme
    theme.setup(root)          # eenmalig, op het hoofdvenster
    theme.window(toplevel)     # voor elk extra venster
    theme.watch(widget, fn)    # fn() opnieuw uitvoeren bij licht/donker

De keuze (licht/donker, lettergrootte) wordt bewaard in
~/.llm_hub/ui.json. Werkt op Windows, macOS en Linux.
"""

import json
import sys
import tkinter as tk
from pathlib import Path
from tkinter import font as tkfont
from tkinter import ttk

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")

SETTINGS_PATH = Path.home() / ".llm_hub" / "ui.json"

LIGHT = {
    "bg": "#f0f6f6",         # venster (lichte petrol-tint)
    "surface": "#ffffff",    # invoervelden, lijsten, tekenvlak
    "surface2": "#e0eded",   # knoppen, kopjes, codeblokken
    "hover": "#cde2e2",
    "border": "#b7cfcf",
    "text": "#12262a",
    "muted": "#46616a",
    "accent": "#0b6e6e",     # petrol
    "accent_hover": "#085656",
    "accent_fg": "#ffffff",
    "select_bg": "#c3e5e1",
    "select_fg": "#12262a",
    "ok": "#1f7a45",
    "danger": "#b3261e",
    "line": "#7b9a9c",
    "node_fill": "#ffffff",
    "match": "#fbe7a1",
    "bar": "#0f3d42",        # werkbalk en statusbalk (diep petrol)
    "bar_fg": "#eaf6f5",
    "bar_muted": "#a9cfcc",
    "bar_hover": "#1a555b",
    "bar_ok": "#8fe0a8",
}

DARK = {
    "bg": "#0f1a1c",
    "surface": "#152326",
    "surface2": "#1c3034",
    "hover": "#264247",
    "border": "#2f4f54",
    "text": "#e4f0ef",
    "muted": "#9db9b8",
    "accent": "#4fc1b8",
    "accent_hover": "#75d3cb",
    "accent_fg": "#06201f",
    "select_bg": "#1f4a4b",
    "select_fg": "#eef8f7",
    "ok": "#7fcf97",
    "danger": "#f09089",
    "line": "#5f8184",
    "node_fill": "#1c3034",
    "match": "#5a4d1f",
    "bar": "#0a2a2e",
    "bar_fg": "#e4f0ef",
    "bar_muted": "#9db9b8",
    "bar_hover": "#15434a",
    "bar_ok": "#8fe0a8",
}

# Tak-kleuren voor mindmaps (petrol, blauw, groen, amber, koraal, leisteen)
BRANCH_LIGHT = ["#0b6e6e", "#2563c4", "#2e8540", "#b7791f", "#c4452f", "#5a6b7d"]
BRANCH_DARK = ["#4fc1b8", "#6aa6f0", "#7fcf97", "#e3b25a", "#f08a76", "#9fb0c2"]

FONT_STEP_MIN, FONT_STEP_MAX = -2, 6

_state = {"dark": False, "step": 0, "loaded": False}
_scale = 1.0
_root = None
_listeners = []  # (widget, fn)


# ---------------- instellingen ----------------

def load_settings(path=None):
    path = Path(path) if path else SETTINGS_PATH
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        _state["dark"] = bool(data.get("dark", False))
        step = int(data.get("step", 0))
        _state["step"] = max(FONT_STEP_MIN, min(FONT_STEP_MAX, step))
    except (OSError, ValueError, TypeError):
        pass
    _state["loaded"] = True


def save_settings(path=None):
    path = Path(path) if path else SETTINGS_PATH
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"dark": _state["dark"],
                                    "step": _state["step"]}),
                        encoding="utf-8")
    except OSError:
        pass  # een instelling niet kunnen bewaren mag nooit een fout geven


def palette():
    return DARK if _state["dark"] else LIGHT


def color(name):
    return palette()[name]


def is_dark():
    return _state["dark"]


def branch_colors(dark=None):
    return BRANCH_DARK if (_state["dark"] if dark is None else dark) else BRANCH_LIGHT


def px(n):
    """Pixels, geschaald voor schermen met hoge resolutie (Windows/Linux)."""
    return int(round(n * _scale))


# ---------------- lettertypen ----------------

def _base_font():
    base = tkfont.nametofont("TkDefaultFont")
    family = base.actual("family")
    size = abs(int(base.actual("size")))
    if not IS_MAC:
        size = max(size, 10) + 1
    return family, size


_fonts = {}  # Font-objecten vasthouden: bij opruimen verdwijnt het lettertype


def _set_font(root, name, **kw):
    if name in _fonts:
        _fonts[name].configure(**kw)
    else:
        _fonts[name] = tkfont.Font(root=root, name=name, exists=False, **kw)


def _make_fonts(root):
    if not hasattr(root, "_llm_base_font"):
        root._llm_base_font = _base_font()
    family, size = root._llm_base_font
    size += _state["step"]
    mono = tkfont.nametofont("TkFixedFont").actual("family")
    _set_font(root, "llm.ui", family=family, size=size)
    _set_font(root, "llm.bold", family=family, size=size, weight="bold")
    _set_font(root, "llm.small", family=family, size=max(7, size - 1))
    _set_font(root, "llm.head", family=family, size=size + 2, weight="bold")
    _set_font(root, "llm.mono", family=mono, size=size)
    # Widgets zonder eigen font nemen dezelfde grootte over.
    for naam in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        try:
            tkfont.nametofont(naam).configure(family=family, size=size)
        except tk.TclError:
            pass


def font_family():
    return tkfont.nametofont("llm.ui").actual("family")


def scaled_font(factor=1.0, bold=False, base="llm.ui"):
    """Lettertype als tuple, geschaald (voor zoomen op een canvas)."""
    f = tkfont.nametofont(base)
    size = max(5, int(round(abs(int(f.actual("size"))) * factor)))
    return (f.actual("family"), size, "bold") if bold else (f.actual("family"), size)


# ---------------- ttk-stijl ----------------

def _apply_ttk(root):
    p = palette()
    st = ttk.Style(root)
    if "clam" in st.theme_names():
        st.theme_use("clam")  # enige thema dat overal kleuren respecteert
    lh = tkfont.nametofont("llm.ui").metrics("linespace")

    st.configure(".", background=p["bg"], foreground=p["text"],
                 fieldbackground=p["surface"], bordercolor=p["border"],
                 lightcolor=p["border"], darkcolor=p["border"],
                 troughcolor=p["surface2"], selectbackground=p["select_bg"],
                 selectforeground=p["select_fg"], insertcolor=p["text"],
                 focuscolor=p["muted"], font="llm.ui")

    st.configure("TFrame", background=p["bg"])
    st.configure("Bar.TFrame", background=p["bar"])
    st.configure("Surface.TFrame", background=p["surface"])
    st.configure("TLabel", background=p["bg"], foreground=p["text"])
    st.configure("Muted.TLabel", foreground=p["muted"])
    st.configure("Bold.TLabel", font="llm.bold")
    st.configure("Head.TLabel", font="llm.head")
    st.configure("Ok.TLabel", foreground=p["ok"])
    st.configure("Danger.TLabel", foreground=p["danger"])
    st.configure("Bar.TLabel", background=p["bar"], foreground=p["bar_muted"],
                 font="llm.small")
    st.configure("BarOk.TLabel", background=p["bar"], foreground=p["bar_ok"],
                 font="llm.small")
    st.configure("Quiz.TLabel", background=p["surface"], foreground=p["text"])
    st.configure("QuizAnswer.TLabel", background=p["surface"],
                 foreground=p["accent"])
    st.configure("TSeparator", background=p["border"])

    # knoppen
    st.configure("TButton", background=p["surface2"], foreground=p["text"],
                 bordercolor=p["border"], lightcolor=p["surface2"],
                 darkcolor=p["surface2"], padding=(px(14), px(7)),
                 relief="flat", anchor="center", width=0)  # 0 = natuurlijke breedte
    st.map("TButton",
           background=[("disabled", p["bg"]), ("pressed", p["hover"]),
                       ("active", p["hover"])],
           lightcolor=[("pressed", p["hover"]), ("active", p["hover"])],
           darkcolor=[("pressed", p["hover"]), ("active", p["hover"])],
           foreground=[("disabled", p["muted"])],
           bordercolor=[("focus", p["accent"])])
    st.configure("Accent.TButton", background=p["accent"],
                 foreground=p["accent_fg"], bordercolor=p["accent"],
                 lightcolor=p["accent"], darkcolor=p["accent"])
    st.map("Accent.TButton",
           background=[("disabled", p["surface2"]),
                       ("pressed", p["accent_hover"]),
                       ("active", p["accent_hover"])],
           lightcolor=[("active", p["accent_hover"])],
           darkcolor=[("active", p["accent_hover"])],
           bordercolor=[("disabled", p["border"])],
           foreground=[("disabled", p["muted"])])
    st.configure("Danger.TButton", foreground=p["danger"])
    st.map("Danger.TButton", foreground=[("disabled", p["muted"])])
    st.configure("Bar.TButton", background=p["bar"], foreground=p["bar_fg"],
                 bordercolor=p["bar"], lightcolor=p["bar"], darkcolor=p["bar"],
                 padding=(px(11), px(6)))
    st.map("Bar.TButton",
           background=[("disabled", p["bar"]), ("pressed", p["bar_hover"]),
                       ("active", p["bar_hover"])],
           bordercolor=[("active", p["bar_hover"])],
           lightcolor=[("active", p["bar_hover"])],
           darkcolor=[("active", p["bar_hover"])],
           foreground=[("disabled", p["bar_muted"])])
    st.configure("Head.TLabel", foreground=p["accent"])

    # invoer
    st.configure("TEntry", fieldbackground=p["surface"], foreground=p["text"],
                 bordercolor=p["border"], lightcolor=p["border"],
                 darkcolor=p["border"], insertcolor=p["text"],
                 padding=(px(8), px(6)))
    st.map("TEntry", fieldbackground=[("disabled", p["surface2"])],
           foreground=[("disabled", p["muted"])],
           bordercolor=[("focus", p["accent"])],
           lightcolor=[("focus", p["accent"])],
           darkcolor=[("focus", p["accent"])])
    st.configure("TCombobox", fieldbackground=p["surface"], background=p["surface2"],
                 foreground=p["text"], arrowcolor=p["text"],
                 bordercolor=p["border"], lightcolor=p["border"],
                 darkcolor=p["border"], padding=(px(8), px(6)))
    st.map("TCombobox", fieldbackground=[("readonly", p["surface"])],
           bordercolor=[("focus", p["accent"])],
           selectbackground=[("readonly", p["surface"])],
           selectforeground=[("readonly", p["text"])])
    root.option_add("*TCombobox*Listbox.background", p["surface"])
    root.option_add("*TCombobox*Listbox.foreground", p["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", p["select_bg"])
    root.option_add("*TCombobox*Listbox.selectForeground", p["select_fg"])
    root.option_add("*TCombobox*Listbox.font", "llm.ui")

    st.configure("TCheckbutton", background=p["bg"], foreground=p["text"],
                 indicatorcolor=p["surface"])
    st.map("TCheckbutton", indicatorcolor=[("selected", p["accent"])])

    # tabbladen
    st.configure("TNotebook", background=p["bg"], bordercolor=p["border"],
                 lightcolor=p["bg"], darkcolor=p["bg"],
                 tabmargins=(0, px(3), 0, 0))
    st.configure("TNotebook.Tab", background=p["surface2"],
                 foreground=p["muted"], bordercolor=p["border"],
                 lightcolor=p["surface2"], darkcolor=p["surface2"],
                 padding=(px(20), px(9)))
    st.map("TNotebook.Tab",
           background=[("selected", p["bg"]), ("active", p["hover"])],
           foreground=[("selected", p["text"])],
           lightcolor=[("selected", p["bg"])],
           darkcolor=[("selected", p["bg"])])

    # lijsten
    st.configure("Treeview", background=p["surface"], fieldbackground=p["surface"],
                 foreground=p["text"], bordercolor=p["border"],
                 lightcolor=p["surface"], darkcolor=p["surface"],
                 rowheight=lh + px(16))
    st.map("Treeview", background=[("selected", p["select_bg"])],
           foreground=[("selected", p["select_fg"])])
    st.configure("Treeview.Heading", background=p["surface2"],
                 foreground=p["text"], bordercolor=p["border"],
                 lightcolor=p["surface2"], darkcolor=p["surface2"],
                 relief="flat", padding=(px(8), px(7)), font="llm.bold")
    st.map("Treeview.Heading", background=[("active", p["hover"])])

    for orient in ("Vertical", "Horizontal"):
        name = f"{orient}.TScrollbar"
        st.configure(name, background=p["surface2"], troughcolor=p["bg"],
                     bordercolor=p["border"], arrowcolor=p["muted"],
                     lightcolor=p["surface2"], darkcolor=p["surface2"],
                     gripcount=0)
        st.map(name, background=[("active", p["hover"])])

    st.configure("TLabelframe", background=p["bg"], bordercolor=p["border"],
                 lightcolor=p["bg"], darkcolor=p["bg"])
    st.configure("TLabelframe.Label", background=p["bg"],
                 foreground=p["accent"], font="llm.bold")
    st.configure("TPanedwindow", background=p["bg"])
    st.configure("Sash", sashthickness=px(5), gripcount=0,
                 background=p["border"])
    st.configure("TProgressbar", background=p["accent"],
                 troughcolor=p["surface2"], bordercolor=p["border"])


# ---------------- tk-widgets (geen ttk) ----------------

def style_text(w):
    p = palette()
    w.configure(bg=p["surface"], fg=p["text"], insertbackground=p["text"],
                selectbackground=p["select_bg"], selectforeground=p["select_fg"],
                relief="flat", bd=0, highlightthickness=1,
                highlightbackground=p["border"], highlightcolor=p["accent"],
                padx=px(6), pady=px(4), font="llm.ui")


def style_listbox(w):
    p = palette()
    w.configure(bg=p["surface"], fg=p["text"], selectbackground=p["select_bg"],
                selectforeground=p["select_fg"], relief="flat", bd=0,
                highlightthickness=1, highlightbackground=p["border"],
                highlightcolor=p["accent"], activestyle="none", font="llm.ui")


def style_canvas(w):
    p = palette()
    w.configure(bg=p["surface"], highlightthickness=1,
                highlightbackground=p["border"], highlightcolor=p["accent"])


def style_menu(m):
    if IS_MAC:
        return  # macOS tekent menu's zelf; kleuren worden genegeerd
    p = palette()
    m.configure(bg=p["surface"], fg=p["text"], activebackground=p["accent"],
                activeforeground=p["accent_fg"], relief="flat", bd=1,
                disabledforeground=p["muted"], font="llm.ui")


# ---------------- thema toepassen en volgen ----------------

def watch(widget, fn):
    """Voer fn() nu uit en opnieuw bij elke themawissel, tot widget weg is."""
    entry = (widget, fn)
    _listeners.append(entry)

    def gone(event):
        if event.widget is widget and entry in _listeners:
            _listeners.remove(entry)
    widget.bind("<Destroy>", gone, add="+")
    fn()


def icon_button(parent, text, icon, command, style="Bar.TButton", bg="bar",
                fg="bar_fg", size=18, **kw):
    """Knop met zelfgetekend pictogram links van de tekst (themavolgend)."""
    import icons
    btn = ttk.Button(parent, text=text, style=style, command=command,
                     compound=tk.LEFT if text else tk.CENTER, **kw)

    def refresh():
        btn._icon = icons.get(icon, color(fg), color(bg), px(size),
                               master=btn)
        btn.configure(image=btn._icon)
    watch(btn, refresh)
    return btn


def _notify():
    for widget, fn in list(_listeners):
        try:
            if widget.winfo_exists():
                fn()
        except tk.TclError:
            pass


def _titlebar(win):
    """Windows 10/11: donkere titelbalk meenemen met het thema."""
    if not IS_WIN:
        return
    try:
        import ctypes
        win.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()
        value = ctypes.c_int(1 if _state["dark"] else 0)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (nieuw, oud)
            if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attr, ctypes.byref(value), ctypes.sizeof(value)) == 0:
                break
    except Exception:
        pass  # alleen een kleurdetail; nooit een fout waard


def after(widget, ms, fn):
    """widget.after, maar wordt geannuleerd zodra het venster sluit.

    Zonder dit meldt Tk 'invalid command name ... (after script)' voor
    acties die nog gepland stonden toen het venster werd gesloten.
    """
    ids = widget.__dict__.setdefault("_llm_after", set())
    token = []

    def run():
        ids.discard(token[0])
        fn()
    token.append(widget.after(ms, run))
    ids.add(token[0])
    return token[0]


def window(win):
    """Geef een (extra) venster de achtergrondkleur en volg het thema."""
    def paint():
        win.configure(bg=palette()["bg"])
        after(win, 30, lambda: _titlebar(win))
    watch(win, paint)

    def opruimen(event):
        if event.widget is not win:
            return
        for ident in list(win.__dict__.get("_llm_after", ())):
            try:
                win.after_cancel(ident)
            except tk.TclError:
                pass
    win.bind("<Destroy>", opruimen, add="+")


def setup(root):
    """Eenmalig aanroepen op het hoofdvenster."""
    global _root, _scale
    if not _state["loaded"]:
        load_settings()
    _root = root
    if not IS_MAC:
        try:
            _scale = max(1.0, root.winfo_fpixels("1i") / 96.0)
        except tk.TclError:
            _scale = 1.0
    _make_fonts(root)
    _apply_ttk(root)
    root.option_add("*Font", "llm.ui")
    window(root)


def _restyle():
    if _root is None:
        return
    _apply_ttk(_root)
    _notify()


def set_dark(flag):
    flag = bool(flag)
    if flag == _state["dark"]:
        return
    _state["dark"] = flag
    save_settings()
    _restyle()


def toggle_dark():
    set_dark(not _state["dark"])


def change_font(delta):
    """delta > 0 groter, < 0 kleiner, 0 terug naar standaard."""
    if _root is None:
        return
    step = 0 if delta == 0 else _state["step"] + delta
    step = max(FONT_STEP_MIN, min(FONT_STEP_MAX, step))
    if step == _state["step"]:
        return
    _state["step"] = step
    save_settings()
    _make_fonts(_root)
    _restyle()


# ---------------- sneltoetsen ----------------

MOD = "Command" if IS_MAC else "Control"


def accel_label(key):
    """Leesbare sneltoets voor in menu's: 'Ctrl+O' of Cmd+O op macOS."""
    namen = {"Return": "Enter", "plus": "+", "minus": "-", "equal": "=",
             "Shift-D": "Shift+D"}
    tekst = namen.get(key, key.upper() if len(key) == 1 else key)
    return f"{'Cmd' if IS_MAC else 'Ctrl'}+{tekst}"


def bind_accel(widget, key, fn):
    """Bind Ctrl+toets (Cmd op macOS); de handler onderbreekt verdere afhandeling."""
    def handler(event):
        fn()
        return "break"
    # Expliciet 'Key-': <Control-1> betekent in Tk Ctrl + muisknop 1.
    if key.startswith("Shift-"):
        seq = f"<{MOD}-Shift-Key-{key[6:]}>"
    else:
        seq = f"<{MOD}-Key-{key}>"
    widget.bind(seq, handler)


def bind_key(widget, sequence, fn):
    """Bind een gewone toets (bijv. '<F5>') met 'break'."""
    def handler(event):
        fn()
        return "break"
    widget.bind(sequence, handler)


def menu_item(menu, label, fn, key=None, shown=None):
    """Menu-item met sneltoetstekst (de binding zelf doet bind_accel)."""
    opts = {"label": label, "command": fn}
    if key:
        opts["accelerator"] = shown or accel_label(key)
    menu.add_command(**opts)


def context_menu_events():
    """Tk-events voor rechtsklik: op macOS is dat Button-2 en Ctrl+klik."""
    if IS_MAC:
        return ("<Button-2>", "<Control-Button-1>")
    return ("<Button-3>",)


def scrolled_text(parent, height=None, wrap="word", font="llm.ui"):
    """Tekstvak met themakleuren en een mee-kleurende schuifbalk.

    Geeft (frame, text) terug: pack/grid het frame, werk met text.
    """
    frame = ttk.Frame(parent)
    opties = {"wrap": wrap, "undo": True}
    if height:
        opties["height"] = height
    text = tk.Text(frame, **opties)
    sb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=text.yview)
    text.configure(yscrollcommand=sb.set)
    sb.pack(side=tk.RIGHT, fill=tk.Y)
    text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

    def paint():
        style_text(text)
        text.configure(font=font)
    watch(text, paint)
    return frame, text


def add_dark_toggle(menu):
    """Menu-item 'Donkere modus' dat altijd de echte stand laat zien."""
    var = tk.BooleanVar(value=_state["dark"])
    menu.add_checkbutton(label="Donkere modus", variable=var,
                         accelerator=accel_label("Shift-D"),
                         command=lambda: set_dark(var.get()))
    menu.configure(postcommand=lambda: var.set(_state["dark"]))
    return var


def bind_view_keys(widget):
    """Donker/licht en lettergrootte werken in elk venster hetzelfde."""
    bind_accel(widget, "Shift-D", toggle_dark)
    for seq in ("plus", "equal", "KP_Add"):
        bind_accel(widget, seq, lambda: change_font(1))
    for seq in ("minus", "KP_Subtract"):
        bind_accel(widget, seq, lambda: change_font(-1))
    bind_accel(widget, "0", lambda: change_font(0))


def view_menu(menubar, extra=None):
    """Standaard 'Beeld'-menu (donker, lettergrootte) voor een venster."""
    m = tk.Menu(menubar, tearoff=False)
    watch(m, lambda: style_menu(m))
    menubar.add_cascade(label="Beeld", menu=m)
    add_dark_toggle(m)
    m.add_separator()
    menu_item(m, "Lettergrootte groter", lambda: change_font(1), "plus")
    menu_item(m, "Lettergrootte kleiner", lambda: change_font(-1), "minus")
    menu_item(m, "Lettergrootte standaard", lambda: change_font(0), "0")
    if extra:
        m.add_separator()
        extra(m)
    return m


# ---------------- gedeelde dialogen ----------------

def show_shortcuts(parent, rows, title="Sneltoetsen"):
    """Eenvoudige lijst: rows = [(toets, omschrijving), ...]."""
    win = tk.Toplevel(parent)
    win.title(title)
    window(win)
    win.transient(parent)
    win.geometry(f"{px(420)}x{px(min(520, 90 + 26 * len(rows)))}")
    frame = ttk.Frame(win, padding=px(12))
    frame.pack(fill=tk.BOTH, expand=True)
    tree = ttk.Treeview(frame, columns=("toets", "actie"), show="headings",
                        selectmode="none")
    tree.heading("toets", text="Toets")
    tree.heading("actie", text="Actie")
    tree.column("toets", width=px(120), stretch=False)
    tree.column("actie", width=px(260))
    for toets, actie in rows:
        tree.insert("", tk.END, values=(toets, actie))
    tree.pack(fill=tk.BOTH, expand=True)
    ttk.Button(frame, text="Sluiten", command=win.destroy).pack(
        anchor="e", pady=(10, 0))
    win.bind("<Escape>", lambda e: win.destroy())
    return win


def ask_string(parent, title, prompt, initial="", show=None):
    """Invoerdialoog in het thema (donker/licht). None bij annuleren."""
    win = tk.Toplevel(parent)
    win.title(title)
    window(win)
    win.transient(parent)
    win.resizable(False, False)
    uitkomst = {"waarde": None}
    frame = ttk.Frame(win, padding=px(14))
    frame.pack()
    ttk.Label(frame, text=prompt, justify="left",
              wraplength=px(380)).pack(anchor="w")
    var = tk.StringVar(value=initial)
    entry = ttk.Entry(frame, textvariable=var, width=44, show=show or "")
    entry.pack(fill=tk.X, pady=(8, 12))

    def ok(event=None):
        uitkomst["waarde"] = var.get()
        win.destroy()
    knoppen = ttk.Frame(frame)
    knoppen.pack(anchor="e")
    ttk.Button(knoppen, text="Annuleren", command=win.destroy).pack(side=tk.RIGHT)
    ttk.Button(knoppen, text="OK", style="Accent.TButton",
               command=ok).pack(side=tk.RIGHT, padx=(0, 6))
    win.bind("<Return>", ok)
    win.bind("<Escape>", lambda e: win.destroy())
    try:  # midden boven het bovenliggende venster
        win.update_idletasks()
        x = parent.winfo_rootx() + (parent.winfo_width() - win.winfo_width()) // 2
        y = parent.winfo_rooty() + (parent.winfo_height() - win.winfo_height()) // 3
        win.geometry(f"+{max(0, x)}+{max(0, y)}")
    except tk.TclError:
        pass
    entry.focus_set()
    entry.selection_range(0, tk.END)
    try:
        win.wait_visibility()
        win.grab_set()
    except tk.TclError:
        pass
    parent.wait_window(win)
    return uitkomst["waarde"]


def show_about(parent, versie):
    win = tk.Toplevel(parent)
    win.title("Over LLM Hub")
    window(win)
    win.transient(parent)
    win.resizable(False, False)
    frame = ttk.Frame(win, padding=px(18))
    frame.pack()
    ttk.Label(frame, text="LLM Hub", style="Head.TLabel").pack(anchor="w")
    ttk.Label(frame, text=f"Versie {versie}", style="Muted.TLabel").pack(
        anchor="w", pady=(0, 8))
    ttk.Label(frame, text="Lokale taalmodellen met geheugen, studiehulp\n"
                          "en GitHub-connectors. Alles blijft op je eigen pc.",
              justify="left").pack(anchor="w")
    ttk.Button(frame, text="Sluiten", command=win.destroy).pack(
        anchor="e", pady=(14, 0))
    win.bind("<Escape>", lambda e: win.destroy())
    return win
