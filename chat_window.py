#!/usr/bin/env python3
"""LLM Hub chatvenster - nieuwste versie - Windows .exe met auto-update.

Chatvenster voor de GUI: praat met het geinstalleerde GGUF-model met
volledige tooltoegang tot de database (SQL, remember/recall, notes).
Alle generatie draait in een achtergrondthread, de UI blijft responsive.
"""

import json
import threading
import tkinter as tk
from tkinter import scrolledtext

import agent
import db
import preset


class ChatWindow(tk.Toplevel):
    def __init__(self, master, model_name: str):
        super().__init__(master)
        self.title(f"Chat - {model_name}")
        self.geometry("640x520")
        self.model_name = model_name
        self.history = [{"role": "system", "content": agent.SYSTEM_PROMPT}]
        self.llm = None
        self.busy = False
        self._build()
        self.after(50, self._load_model)

    def _build(self):
        self.chat = scrolledtext.ScrolledText(self, bd=0, highlightthickness=0,
                                              font=("Segoe UI", 10), state=tk.DISABLED,
                                              bg="#fafafd")
        self.chat.pack(fill=tk.BOTH, expand=True, padx=10, pady=(10, 6))

        bottom = tk.Frame(self, bg="white")
        bottom.pack(fill=tk.X, padx=10, pady=(0, 10))
        self.entry = tk.Entry(bottom, font=("Segoe UI", 10))
        self.entry.pack(side=tk.LEFT, fill=tk.X, expand=True, ipady=6)
        self.entry.bind("<Return>", lambda e: self.send())
        self.send_btn = tk.Button(bottom, text="Verstuur", bd=0, cursor="hand2",
                                  font=("Segoe UI", 10, "bold"), fg="white",
                                  bg="#6d4aff", activebackground="#5a3de6",
                                  activeforeground="white", padx=14,
                                  command=self.send)
        self.send_btn.pack(side=tk.LEFT, padx=(8, 0))
        self._append("Assistant", "Laden van model... een ogenblik geduld.")

    def _append(self, who: str, text: str):
        self.chat.config(state=tk.NORMAL)
        tag_prefix = "Jij" if who == "Jij" else who
        self.chat.insert(tk.END, f"{tag_prefix}: ", (who,))
        self.chat.insert(tk.END, text + "\n\n")
        self.chat.tag_config(who, foreground="#6d4aff",
                             font=("Segoe UI", 10, "bold"))
        self.chat.config(state=tk.DISABLED)
        self.chat.see(tk.END)

    def _load_model(self):
        def job():
            conn = db.connect()
            model_path = db.get_model_path(conn, self.model_name)
            ctx = preset.PRESET_TABLE and 4096
            conn.close()
            from llama_cpp import Llama
            self.llm = Llama(model_path=model_path, n_ctx=ctx, verbose=False)
            return "Model geladen! Stel je vraag."

        def done(msg):
            self._append("Assistant", msg)

        threading.Thread(target=lambda: done(_safe(job)), daemon=True).start()

        def _safe(fn):
            try:
                return fn()
            except Exception as exc:
                return f"FOUT bij laden: {exc}"

    def send(self):
        if self.busy:
            return
        text = self.entry.get().strip()
        if not text:
            return
        self.entry.delete(0, tk.END)
        self._append("Jij", text)
        self.busy = True
        self.send_btn.config(state=tk.DISABLED)
        threading.Thread(target=self._generate, args=(text,), daemon=True).start()

    def _generate(self, text: str):
        final_reply = text
        try:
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
                self.after(0, lambda c=call, r=result:
                           self._append("Assistant", f"[tool:{c['tool']}] {str(r)[:200]}"))
                self.history.append({"role": "assistant", "content": reply})
                self.history.append({"role": "user", "content": f"Tool result: {result}"})
            else:
                final_reply = "(Kon geen antwoord binnen het toolbudget.)"
            conn.close()
        except Exception as exc:
            final_reply = f"FOUT: {exc}"
        self.after(0, lambda: self._show(final_reply))

    def _show(self, reply: str):
        self._append("Assistant", reply)
        self.busy = False
        self.send_btn.config(state=tk.NORMAL)
