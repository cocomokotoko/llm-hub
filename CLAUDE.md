# Werkafspraken voor LLM Hub

Vaste regels van de eigenaar (cocomokotoko). Dit zijn regels die **nooit
gebroken mogen worden**; ze gelden voor de hele hub-versie (elke versie van
LLM Hub) en gaan voor op alles wat sneller of handiger lijkt.

1. **Publiceer en commit altijd.** Elke wijziging wordt gecommit en naar GitHub (`main`) gepusht.
2. **Pas de UI nooit aan zonder toestemming.** Geen wijzigingen aan uiterlijk, indeling, kleuren, knoppen of teksten in `gui.py`, `chat_window.py`, `study.py`, `mindmap.py` en `dbgraph.py` zonder dat de eigenaar daar eerst expliciet ja op zegt. Bugfixes die het uiterlijk niet veranderen mogen wel.
3. **Maak altijd voor meerdere besturingssystemen.** Nieuwe code moet op Windows, macOS en Linux werken: gebruik `pathlib`, geen vaste `C:\`-paden, geen Windows-only aanroepen zonder alternatief voor de andere systemen.
4. **Haal nooit iets weg zonder toestemming.** Geen functies, knoppen, menu-items, tabellen of kolommen, bestanden, modules, instellingen, sneltoetsen of teksten verwijderen, vervangen of verplaatsen zonder dat de eigenaar daar eerst expliciet ja op zegt. Ook niet als onderdeel van een herschrijving, opschoning of nieuwe UI. Wil iets weg of anders, dan eerst vragen en benoemen wat er verdwijnt. (Dit is regel 2 uitgebreid: niet alleen de UI niet aanpassen, ook niets weghalen.)
5. **Maak nooit versie 2.0.** Het versienummer in `version.py` blijft op 1.x. Versie 2.0 komt pas als de eigenaar zegt dat alles perfect is; tot dan niet verhogen naar 2.0, ook niet "omdat het een grote update is". Een test (`tests/test_smoke.py`) bewaakt dit.

## Technische notities

- Smoke-tests draaien met: `python -m unittest discover -s tests`. De CI voert dit uit vóór de build.
- De versie staat in `version.py`; verhoog die bij elke release.
