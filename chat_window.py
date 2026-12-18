#!/usr/bin/env python3
"""LLM Hub chatvenster - nieuwste versie - Windows .exe met auto-update.

Chatvenster met thread-veilige GUI-updates (githread.GuiQueue),
hartslagmelding bij lang laden, DLL-pad-fix voor de exe en duidelijke
melding bij CPU's zonder AVX (fout 0xc000001d = illegale instructie:
gebruik dan de Compat-versie van de app).
"""

import ctypes
import os
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import agent
import db
import errorlog
import githread
import preset
import theme

# NTSTATUS-code die Windows geeft bij een illegale CPU-instructie
WINERROR_ILLEGAL_INSTRUCTION = -1073741795


def cpu_capabilities() -> dict:
    """Lees AVX/AVX2-ondersteuning van de CPU (Windows)."""
    caps = {"AVX": True, "AVX2": True}
    try:
        kernel32 = ctypes.windll.kernel32
        # PF_AVX_INSTRUCTIONS_AVAILABLE = 40, PF_AVX2_INSTRUCTIONS_AVAILABLE = 41
        caps["AVX"] = bool(kernel32.IsProcessorFeaturePresent(40))
        caps["AVX2"] = bool(kernel32.IsProcessorFeaturePresent(41))
    except Exception:
        pass  # niet-Windows of onbekend: neem optimistisch aan
    return caps


def is_illegal_instruction(exc: BaseException) -> bool:
    code = getattr(exc, "winerror", None)
    if isinstance(code, int) and (code & 0xFFFFFFFF) == 0xC000001D:
        return True
    return "0xc000001d" in str(exc).lower()


def prepare_dll_paths() -> list:
    """Zet gebundelde llama_cpp-DLL's op de zoekpad (nodig in de exe)."""
    bases = []
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bases.append(meipass)
    bases.append(os.path.dirname(os.path.abspath(__file__)))
    gevonden = []
    for base in bases:
        cand = os.path.join(base, "llama_cpp", "lib")
        if os.path.isdir(cand):
            gevonden.append(cand)
    for d in gevonden:
        try:
            os.add_dll_directory(d)
        except Exception:
            pass
        os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    errorlog.log_info("dll-paths",
                      f"frozen={getattr(sys, 'frozen', False)}, "
                      f"meipass={meipass}, dll-mappen gevonden: {gevonden}")
    return gevonden


def get_context_size(conn, model_name: str) -> int:
    """Contextgrootte voor een model; werkt ook zonder presets-tabel."""
    preset.ensure_table(conn)
    try:
        row = conn.execute("SELECT ctx_size FROM presets WHERE model_url "
                           "LIKE ?", (f"%{model_name}%",)).fetchone()
        if row and row["ctx_size"]:
            return row["ctx_size"]
    except Exception as exc:
        errorlog.log_info("ctx-lookup", f"geen preset-info voor {model_name}: {exc}")
    return 4096  # veilige standaard voor eigen modellen


class ChatWindow(tk.Toplevel):
    def __init__(self, master, model_name: str):
        super().__init__(master)
        self.title(f"Chat - {model_name}")
        self.geometry(f"{theme.px(760)}x{theme.px(600)}")
        self.minsize(theme.px(480), theme.px(360))
        theme.window(self)
        self.model_name = model_name
        self._last_find = ""
        self.history = [{"role": "system", "content": agent.SYSTEM_PROMPT}]
        self.llm = None
        self.busy = False
        self.loaded = False
        self.gui_q = githread.GuiQueue()
        self._build()
        self._poll_queue()
        theme.after(self, 50, self._load_model)

    def _poll_queue(self):
        self.gui_q.poll()
        theme.after(self, 200, self._poll_queue)

    def _build(self):
        self._build_menu()

        onder = ttk.Frame(self, padding=(theme.px(16), theme.px(12)))
        onder.pack(fill=tk.X, side=tk.BOTTOM)
        self.status = ttk.Label(onder, text="", style="Muted.TLabel")
        self.status.pack(side=tk.BOTTOM, anchor="w", pady=(theme.px(6), 0))
        self.send_btn = theme.icon_button(onder, "Verstuur", "send", self.send,
                                          style="Accent.TButton", bg="accent",
                                          fg="accent_fg", state=tk.DISABLED)
        self.send_btn.pack(side=tk.RIGHT, anchor="s", padx=(theme.px(10), 0))
        self.entry = tk.Text(onder, height=3, wrap="word", relief="flat",
                             borderwidth=0, highlightthickness=1,
                             padx=theme.px(10), pady=theme.px(8),
                             font="llm.ui", state=tk.DISABLED, undo=True)
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True)
        theme.watch(self.entry, self._style_entry)
        self.entry.bind("<Return>", self._on_return)
        self.entry.bind("<KP_Enter>", self._on_return)
        self.entry.bind("<Shift-Return>", lambda e: None)  # nieuwe regel

        frame, self.chat = theme.scrolled_text(self)
        frame.pack(fill=tk.BOTH, expand=True, padx=theme.px(16),
                   pady=(theme.px(16), 0))
        self.chat.configure(state=tk.DISABLED, padx=theme.px(14),
                            pady=theme.px(10))
        theme.watch(self.chat, self._style_chat)
        self._append("Assistant", "Model wordt geladen... dit kan 10-60 seconden "
                     "duren (afhankelijk van je pc).")

    def _style_entry(self):
        p = theme.palette()
        self.entry.configure(
            background=p["surface"], foreground=p["text"],
            insertbackground=p["text"], highlightbackground=p["border"],
            highlightcolor=p["accent"], selectbackground=p["select_bg"],
            selectforeground=p["select_fg"])

    def _on_return(self, event):
        """Enter verstuurt, Shift+Enter geeft een nieuwe regel."""
        if event.state & 0x1:
            return None
        self.send()
        return "break"

    def _dots(self, n=0):
        if not self.busy:
            self.status.config(text="")
            return
        self.status.config(text="Assistant is aan het typen" + "." * (n % 4))
        theme.after(self, 400, lambda: self._dots(n + 1))

    def _build_menu(self):
        bar = tk.Menu(self)
        self.config(menu=bar)
        theme.watch(bar, lambda: theme.style_menu(bar))

        m = tk.Menu(bar, tearoff=False)
        theme.watch(m, lambda: theme.style_menu(m))
        bar.add_cascade(label="Bestand", menu=m)
        theme.menu_item(m, "Gesprek opslaan als tekst...", self.save_chat, "S")
        m.add_separator()
        theme.menu_item(m, "Sluiten", self.destroy, "W")

        m = tk.Menu(bar, tearoff=False)
        theme.watch(m, lambda: theme.style_menu(m))
        bar.add_cascade(label="Bewerken", menu=m)
        theme.menu_item(m, "Zoeken in gesprek...", self.find_in_chat, "F")
        theme.menu_item(m, "Volgende treffer", self.find_next, shown="F3")
        theme.menu_item(m, "Alles kopiëren", self.copy_chat, shown=None)

        theme.view_menu(bar)

        m = tk.Menu(bar, tearoff=False)
        theme.watch(m, lambda: theme.style_menu(m))
        bar.add_cascade(label="Help", menu=m)
        theme.menu_item(m, "Diagnose-log tonen", self.show_diag)

        theme.bind_accel(self, "s", self.save_chat)
        theme.bind_accel(self, "w", self.destroy)
        theme.bind_accel(self, "f", self.find_in_chat)
        theme.bind_key(self, "<F3>", self.find_next)
        theme.bind_view_keys(self)

    def _style_chat(self):
        p = theme.palette()
        c = self.chat
        c.configure(spacing1=0, spacing2=theme.px(3), spacing3=0)
        c.tag_config("Jij", foreground=p["muted"], font="llm.bold",
                     spacing1=theme.px(16))
        c.tag_config("Assistant", foreground=p["accent"], font="llm.bold",
                     spacing1=theme.px(16))
        c.tag_config("body", lmargin1=theme.px(2), lmargin2=theme.px(2),
                     spacing1=theme.px(3))
        c.tag_config("body_Jij", background=p["surface2"],
                     lmargin1=theme.px(12), lmargin2=theme.px(12),
                     rmargin=theme.px(12), spacing1=theme.px(6),
                     spacing3=theme.px(6))
        c.tag_config("code", font="llm.mono", background=p["surface2"],
                     lmargin1=theme.px(14), lmargin2=theme.px(14),
                     rmargin=theme.px(14))
        c.tag_config("kopieer", foreground=p["muted"], font="llm.small",
                     underline=True)
        c.tag_bind("kopieer", "<Enter>", lambda e: c.config(cursor="hand2"))
        c.tag_bind("kopieer", "<Leave>", lambda e: c.config(cursor=""))
        c.tag_config("treffer", background=p["match"], foreground=p["text"])
        c.tag_raise("treffer")
        c.tag_raise("sel")

    # ---- opslaan, kopiëren, zoeken ----

    def save_chat(self):
        pad = filedialog.asksaveasfilename(
            parent=self, title="Gesprek opslaan", defaultextension=".txt",
            initialfile=f"gesprek-{self.model_name}.txt",
            filetypes=[("Tekstbestand", "*.txt"), ("Alle bestanden", "*.*")])
        if not pad:
            return
        try:
            with open(pad, "w", encoding="utf-8", newline="\n") as f:
                f.write(self.chat.get("1.0", tk.END).rstrip() + "\n")
        except OSError as exc:
            messagebox.showerror("Opslaan mislukt", str(exc), parent=self)

    def copy_chat(self):
        self.clipboard_clear()
        self.clipboard_append(self.chat.get("1.0", tk.END).rstrip())

    def find_in_chat(self):
        tekst = theme.ask_string(self, "Zoeken in gesprek", "Zoek naar:",
                                 initial=self._last_find)
        if not tekst:
            return
        self._last_find = tekst
        self.chat.tag_remove("treffer", "1.0", tk.END)
        start = "1.0"
        aantal = 0
        while True:
            pos = self.chat.search(tekst, start, stopindex=tk.END, nocase=True)
            if not pos:
                break
            eind = f"{pos}+{len(tekst)}c"
            self.chat.tag_add("treffer", pos, eind)
            aantal += 1
            start = eind
        if aantal:
            self.chat.mark_set(tk.INSERT, "1.0")
            self.find_next()
        else:
            messagebox.showinfo("Zoeken", f"'{tekst}' niet gevonden.", parent=self)

    def find_next(self):
        if not self._last_find:
            return
        vanaf = self.chat.index(tk.INSERT)
        pos = self.chat.search(self._last_find, f"{vanaf}+1c", stopindex=tk.END,
                               nocase=True) or self.chat.search(
            self._last_find, "1.0", stopindex=tk.END, nocase=True)
        if pos:
            self.chat.mark_set(tk.INSERT, pos)
            self.chat.see(pos)

    def _heartbeat(self):
        """Waarschuwt elke 45 s zolang het laden nog niet klaar is."""
        if not self.loaded:
            self._append("Assistant", "Laden duurt langer dan verwacht... "
                         "bekijk 'Diagnose-log tonen' voor de huidige stap. "
                         "Sturen kan pas als het model geladen is.")
            theme.after(self, 45000, self._heartbeat)

    def show_diag(self):
        text = errorlog.read_tail()
        win = tk.Toplevel(self)
        win.title("Diagnose-log")
        win.geometry(f"{theme.px(760)}x{theme.px(440)}")
        theme.window(win)
        knoppen = ttk.Frame(win, padding=theme.px(8))
        knoppen.pack(fill=tk.X, side=tk.BOTTOM)
        frame, box = theme.scrolled_text(win, font="llm.mono")
        frame.pack(fill=tk.BOTH, expand=True, padx=theme.px(8), pady=(theme.px(8), 0))
        box.insert(tk.END, text)
        box.configure(state=tk.DISABLED)

        def kopieer():
            win.clipboard_clear()
            win.clipboard_append(text)
        ttk.Button(knoppen, text="Kopieer alles", command=kopieer).pack(side=tk.LEFT)
        ttk.Button(knoppen, text="Sluiten", command=win.destroy).pack(side=tk.RIGHT)
        win.bind("<Escape>", lambda e: win.destroy())

    def _append(self, who: str, text: str):
        self._msg_nr = getattr(self, "_msg_nr", 0) + 1
        ctag = f"copy{self._msg_nr}"
        c = self.chat
        c.config(state=tk.NORMAL)
        c.insert(tk.END, who, (who,))
        if who == "Assistant" and not text.startswith(("FOUT", "Model ")):
            c.insert(tk.END, "   ", (who,))
            c.insert(tk.END, "Kopieer", ("kopieer", ctag))
            c.tag_bind(ctag, "<Button-1>", lambda e, t=text: self._copy_text(t))
        c.insert(tk.END, "\n", (who,))
        body = "body_Jij" if who == "Jij" else "body"
        for i, deel in enumerate(text.split("```")):
            if i % 2 == 1:  # codeblok: eerste regel kan de taalnaam zijn
                kop, _, rest = deel.partition("\n")
                code = rest if rest and kop.strip().isalnum() else deel
                c.insert(tk.END, code.strip("\n") + "\n", ("code",))
            elif deel:
                c.insert(tk.END, deel.strip("\n") + "\n", (body,))
        c.config(state=tk.DISABLED)
        c.see(tk.END)

    def _copy_text(self, text):
        self.clipboard_clear()
        self.clipboard_append(text)
        self.status.config(text="Antwoord gekopieerd.")
        theme.after(self, 2000, lambda: None if self.busy
                    else self.status.config(text=""))

    def _enable(self, msg: str):
        self._append("Assistant", msg)
        self.entry.config(state=tk.NORMAL)
        self.send_btn.config(state=tk.NORMAL)
        self.entry.focus_set()

    def _load_model(self):
        def job():
            # Stap 0: CPU-capabiliteiten loggen (diagnostiek)
            caps = cpu_capabilities()
            errorlog.log_info("cpu-check",
                              f"AVX={caps['AVX']} AVX2={caps['AVX2']}")
            if not caps["AVX2"]:
                self.gui_q.put(
                    self._append, "Assistant",
                    "Let op: je CPU ondersteunt GEEN AVX2. De gewone "
                    "LLMHub.exe kan hierdoor crashen bij het laden "
                    "(fout 0xc000001d). Gebruik LLMHub-Setup.exe of "
                    "LLMHub-Compat.exe van de releases-pagina: die werken "
                    "op elke CPU.")

            # Stap 1: pad opzoeken
            conn = db.connect()
            model_path = db.get_model_path(conn, self.model_name)
            if model_path is None:
                return "FOUT: model niet meer in de database - installeer opnieuw."
            if not os.path.isfile(model_path):
                return (f"FOUT: modelbestand ontbreekt op schijf ({model_path}) - "
                        "installeer de preset opnieuw.")
            grootte_mb = os.path.getsize(model_path) / (1024 * 1024)
            ctx = get_context_size(conn, self.model_name)
            conn.close()
            errorlog.log_info("laadstap 1", f"model gevonden: {model_path} "
                              f"({grootte_mb:.0f} MB), context {ctx}")
            if grootte_mb < 10:
                return (f"FOUT: modelbestand is verdacht klein ({grootte_mb:.0f} MB) - "
                        "waarschijnlijk een gebroken download. Installeer de "
                        "preset opnieuw.")
            self.gui_q.put(self._append, "Assistant",
                           f"Modelbestand gevonden ({grootte_mb:.0f} MB)... "
                           "engine starten.")

            # Stap 2: DLL-paden + engine importeren
            errorlog.log_info("laadstap 2", "DLL-paden instellen en import llama_cpp...")
            prepare_dll_paths()
            try:
                import llama_cpp
                from llama_cpp import Llama
            except Exception as import_exc:
                errorlog.log_error("import llama_cpp", import_exc)
                return (f"FOUT: de LLM-engine kon niet starten ({import_exc}). "
                        "Details staan in het diagnose-log (knop rechtsonder).")
            errorlog.log_info("laadstap 2",
                              f"import gelukt; llama_cpp "
                              f"{getattr(llama_cpp, '__version__', '?')} "
                              f"uit {llama_cpp.__file__}")
            self.gui_q.put(self._append, "Assistant", "Engine gestart... "
                           "model in geheugen zetten (kan even duren).")

            # Stap 3: gewichten in geheugen
            errorlog.log_info("laadstap 3", "Llama() laden gestart")
            try:
                self.llm = Llama(model_path=model_path, n_ctx=ctx,
                                 n_threads=max(1, os.cpu_count() - 1),
                                 verbose=False)
            except Exception as load_exc:
                errorlog.log_error("Llama() laden", load_exc)
                if is_illegal_instruction(load_exc):
                    return ("FOUT: je CPU ondersteunt niet de instructies "
                            "waarmee deze engine is gebouwd (0xc000001d). "
                            "Oplossing: gebruik LLMHub-Setup.exe of "
                            "LLMHub-Compat.exe van de releases-pagina; die "
                            "engine werkt op elke CPU.")
                return (f"FOUT: het modelbestand kon niet geladen worden "
                        f"({load_exc}). Details staan in het diagnose-log.")
            errorlog.log_info("laadstap 4", "model volledig geladen - klaar")
            return f"Model geladen ({grootte_mb:.0f} MB, context {ctx}). Stel je vraag!"

        def done(msg):
            self.loaded = True
            if msg.startswith("FOUT"):
                self._append("Assistant", msg)
            else:
                self._enable(msg)

        def runner():
            try:
                msg = job()
            except Exception as exc:
                errorlog.log_error("onverwachte fout bij laden", exc)
                msg = f"FOUT bij laden: {exc} (zie diagnose-log)"
            # THREAD-VEILIG: nooit self.after() direct aanroepen vanuit
            # deze thread; via de GuiQueue komt dit in de hoofdthread.
            self.gui_q.put(done, msg)

        theme.after(self, 45000, self._heartbeat)
        threading.Thread(target=runner, daemon=True).start()

    def send(self):
        if self.busy or self.llm is None or not self.loaded:
            return
        text = self.entry.get("1.0", tk.END).strip()
        if not text:
            return
        self.entry.delete("1.0", tk.END)
        self._append("Jij", text)
        self.busy = True
        self.send_btn.config(state=tk.DISABLED)
        self.entry.config(state=tk.DISABLED)
        self._dots()
        threading.Thread(target=self._generate, args=(text,), daemon=True).start()

    def _generate(self, text: str):
        final_reply = ""
        try:
            if self.llm is None:
                final_reply = ("FOUT: het model is niet geladen - het laden is "
                               "niet afgerond. Bekijk 'Diagnose-log tonen'.")
            else:
                conn = db.connect()
                self.history.append({"role": "user", "content": text})
                for _ in range(5):
                    out = self.llm.create_chat_completion(messages=self.history,
                                                          max_tokens=512)
                    reply = out["choices"][0]["message"]["content"] or ""
                    call = agent._extract_tool_call(reply)
                    if call is None:
                        final_reply = reply
                        self.history.append({"role": "assistant", "content": reply})
                        break
                    try:
                        result = agent.TOOLS_DOC[call["tool"]](conn, call.get("args", {}))
                    except Exception as exc:
                        result = f"ERROR: {exc}"
                    self.gui_q.put(self._append, "Assistant",
                                   f"[tool:{call['tool']}] {str(result)[:200]}")
                    self.history.append({"role": "assistant", "content": reply})
                    self.history.append({"role": "user", "content": f"Tool result: {result}"})
                else:
                    final_reply = "(Kon geen antwoord binnen het toolbudget.)"
                conn.close()
        except Exception as exc:
            errorlog.log_error("generatie", exc)
            final_reply = f"FOUT: {exc} (zie diagnose-log)"
        self.gui_q.put(self._show, final_reply)

    def _show(self, reply: str):
        self._append("Assistant", reply)
        self.busy = False
        self.send_btn.config(state=tk.NORMAL)
        self.entry.config(state=tk.NORMAL)
        self.entry.focus_set()
