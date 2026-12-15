"""Veilige communicatie tussen achtergrondthreads en tkinter - nieuwste
versie - Windows .exe met auto-update.

tkinter is NIET thread-safe: roep nooit self.after() vanuit een worker-
thread aan. Deze module biedt een Queue die de GUI-thread pollt met
after(); worker-threads zetten berichten in de wachtrij.
"""

import queue


class GuiQueue:
    """Thread-veilige berichtenwachtrij voor GUI-updates."""

    def __init__(self):
        self.q = queue.Queue()

    def put(self, fn, *args):
        """Zet een callable (fn, args) klaar voor de GUI-thread."""
        self.q.put((fn, args))

    def poll(self):
        """Voer ALLE wachtende GUI-callables uit (in de hoofdthread)."""
        while True:
            try:
                fn, args = self.q.get_nowait()
            except queue.Empty:
                return
            try:
                fn(*args)
            except Exception as exc:
                # Een GUI-fout mag de poll-loop niet breken, maar mag ook
                # niet spoorloos verdwijnen: naar het foutenlogboek.
                try:
                    import errorlog
                    errorlog.log_error("GuiQueue.poll", exc)
                except Exception:
                    pass
