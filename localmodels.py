"""Eigen GGUF-modellen importeren en de map scannen.

Nieuwste versie - Windows .exe met auto-update.

Je kunt je eigen .gguf-modellen op twee manieren gebruiken:
1. Knop 'Eigen model (.gguf) toevoegen' in het startscherm (kopiert het
   bestand automatisch naar de modellenmap)
2. Zet het bestand zelf in ~/.llm_hub/models en druk op 'Modellenmap
   opnieuw scannen' - de app registreert hem dan vanzelf in de database.
Via open_models_dir() opent de knop 'Modellenmap openen' de map in
Explorer zodat je er zelf bestanden in kunt slepen.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import db

MODELS_DIR = Path.home() / ".llm_hub" / "models"

def open_models_dir() -> str:
    """Open de modellenmap in de bestandsbeheerder (Windows/macOS/Linux)."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    pad = str(MODELS_DIR)
    try:
        if sys.platform.startswith("win"):
            os.startfile(pad)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", pad])
        else:
            subprocess.Popen(["xdg-open", pad])
    except OSError:
        pass  # geen bestandsbeheerder beschikbaar; het pad wordt teruggegeven
    return pad


def scan_models_dir() -> list:
    """Registreer .gguf-bestanden in de modellenmap die nog niet bekend zijn."""
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    conn = db.connect()
    gekend = {m["name"] for m in db.list_models(conn)}
    nieuw = []
    for f in sorted(MODELS_DIR.glob("*.gguf")):
        naam = f.stem
        if naam not in gekend:
            db.register_model(conn, naam, str(f), f.stat().st_size)
            nieuw.append(naam)
    conn.close()
    return nieuw


def import_gguf(pad: str) -> str:
    """Kopieer een gekozen .gguf-bestand naar de modellenmap en registreer hem."""
    src = Path(pad)
    if src.suffix.lower() != ".gguf":
        raise ValueError("Kies een bestand met de extensie .gguf")
    if not src.is_file():
        raise ValueError("Het bestand bestaat niet (meer)")
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    dst = MODELS_DIR / src.name
    if src.resolve() != dst.resolve():
        shutil.copy2(src, dst)
    conn = db.connect()
    db.register_model(conn, dst.stem, str(dst), dst.stat().st_size)
    conn.close()
    return dst.stem
