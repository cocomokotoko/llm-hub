"""Foutenlogboek voor LLM Hub - nieuwste versie - Windows .exe met auto-update.

Schrijft fouten EN laadstappen weg naar ~/.llm_hub/errors.log zodat je
ze later kunt kopieren voor hulp (bijv. in het chatgesprek). De exe
heeft geen console, dus dit bestand is de enige plek met diagnoses.
"""

import datetime
from pathlib import Path

LOG_PATH = Path.home() / ".llm_hub" / "errors.log"


def _write(stamp: str, bron: str, text: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(f"\n[{stamp}] {bron}\n{text}\n")
    except Exception:
        pass  # loggen mag nooit de app laten crashen


def log_info(bron: str, text: str) -> None:
    """Plaats een diagnostische stap (geen fout) in het logboek."""
    stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _write(stamp, bron, text)


def log_error(bron: str, exc: Exception) -> None:
    """Plaats een foutregel met tijdstempel en traceback-tekst."""
    import traceback
    try:
        stamp = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        details = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        _write(stamp, bron, details)
    except Exception:
        pass


def read_tail(max_lines: int = 80) -> str:
    """Laatste regels van het logboek (voor de Diagnose-knop)."""
    try:
        lines = LOG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:]) or "(logboek is leeg)"
    except FileNotFoundError:
        return "(nog geen fouten gelogd)"
    except Exception as exc:
        return f"(kon logboek niet lezen: {exc})"
