"""Foutenlogboek voor LLM Hub - nieuwste versie - Windows .exe met auto-update.

Schrijft alle fouten weg naar ~/.llm_hub/errors.log zodat je ze later
c kunt kopieren voor hulp (bijv. in het chatgesprek). De exe heeft geen
console, dus dit bestand is de enige plek waar fouten bewaard blijven.
"""

import datetime
from pathlib import Path

LOG_PATH = Path.home() / ".llm_hub" / "errors.log"


def log_error(bron: str, exc: Exception) -> None:
    """Plaats een foutregel met tijdstempel en traceback-tekst."""
    import traceback
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"\n[{stamp}] {bron}\n{details}\n")
    except Exception:
        pass  # loggen mag nooit de app laten crashen


def read_tail(max_lines: int = 80) -> str:
    """Laatste regels van het logboek (voor de Diagnose-knop)."""
    try:
        lines = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:]) or "(logboek is leeg)"
    except FileNotFoundError:
        return "(nog geen fouten gelogd)"
    except Exception as exc:
        return f"(kon logboek niet lezen: {exc})"
