# Werkafspraken voor LLM Hub

Vaste regels van de eigenaar (cocomokotoko). Altijd volgen.

1. **Publiceer en commit altijd.** Elke wijziging wordt gecommit en naar GitHub (`main`) gepusht.
2. **Pas de UI nooit aan zonder toestemming.** Geen wijzigingen aan uiterlijk, indeling, kleuren, knoppen of teksten in `gui.py`, `chat_window.py`, `study.py`, `mindmap.py` en `dbgraph.py` zonder dat de eigenaar daar eerst expliciet ja op zegt. Bugfixes die het uiterlijk niet veranderen mogen wel.
3. **Maak altijd voor meerdere besturingssystemen.** Nieuwe code moet op Windows, macOS en Linux werken: gebruik `pathlib`, geen vaste `C:\`-paden, geen Windows-only aanroepen zonder alternatief voor de andere systemen.

## Technische notities

- Smoke-tests draaien met: `python -m unittest discover -s tests`. De CI voert dit uit vóór de build.
- De versie staat in `version.py`; verhoog die bij elke release.
