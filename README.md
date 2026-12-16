# LLM Hub - nieuwste versie - Windows .exe met auto-update

Een lokale Windows-app die GGUF-LLM's downloadt, installeert en draait — met
een modern startscherm (paarse header, preset-knoppen, chatvenster, statusbalk),
auto-update en een gecombineerde geheugendatabase (SQLite + vectoren)
waarin het model **volledige lees- en schrijfrechten** heeft.

## Windows .exe

Elke push bouwt GitHub Actions automatisch `LLMHub.exe` en publiceert die
als release onder het Releases-tabblad. Dubbelklikken en klaar.

## Startscherms-UI

- **Header** met titel, omschrijving en huidige versie
- **Preset-kaart**: klein / gebalanceerd / kwaliteit, elk met uitleg; met
  een klik downloadt en installeert de app het model (achtergrondthread)
- **Sleutel-kaart**: API-sleutel aanmaken (wordt direct naar het klembord
  gekopieerd) en update controleren
- **Modeloverzicht**: geinstalleerde modellen met grootte in MB;
  dubbelklik of selecteer + "Chatten met selectie" voor het chatvenster
- **Chatvenster**: praat met het model; het heeft tooltoegang tot de
  database (SQL, feiten onthouden, notities) tijdens het gesprek
- **Activiteitenlog**: alles wat de app doet
- **Statusbalk** onderaan met de huidige taak
- Bij start checkt de app automatisch op een nieuwere versie (met
  API-fallbacks en webpagina-route; zie updater.py)

## CLI-gebruik

```bash
python main.py preset list          # klein | gebalanceerd | kwaliteit
python main.py preset apply klein   # downloadt + registreert het model
python main.py chat <model-bestandsnaam>
python main.py update               # auto-update check
python main.py key create/list/revoke
```

## Uiterlijk en bediening

Licht of donker (menu **Beeld > Donkere modus**, onthouden voor de volgende keer),
lettergrootte instelbaar, en menubalk, werkbalk en sneltoetsen in elk venster
(**F1** toont de lijst). De belangrijkste:

| Toets | Actie |
|---|---|
| Ctrl+O / F5 | model toevoegen / map opnieuw scannen |
| Ctrl+F | zoeken (modellen, notities, flashcards, mindmap, tabellen) |
| Ctrl+Shift+D | donkere modus |
| Ctrl++ / Ctrl+- / Ctrl+0 | lettergrootte (in een mindmap: zoomen) |
| Tab / Insert / Enter / Delete | mindmap: kind, zusje, hernoemen, verwijderen |
| Ctrl+Z / Ctrl+Y | mindmap: ongedaan maken / opnieuw |
| Ctrl+muiswiel | mindmap en database-mindmap: zoomen |

Op macOS vervangt Cmd de Ctrl-toets. Mindmaps zijn te exporteren als SVG of
tekstlijst (en een tekstlijst is weer te importeren), notities als `.txt`,
flashcards als `.csv`. Notities, flashcards en mindmaps werken zonder
geladen model; alleen de AI-onderdelen hebben er een nodig.

## Database

Eén SQLite-bestand: `~/.llm_hub/memory.db` (tabellen: models, kv, notes,
vectors, api_keys, presets). Het model mag via de `sql`-tool elke query
draaien; bewust "alles mag", maar alles blijft lokaal.

## Waarschuwing

Volledige toegang betekent dat het model data kan verwijderen of
overschrijven. Maak regelmatig een kopie van `memory.db`.

## Systemen

| Systeem | Download (Releases) | Starten |
|---|---|---|
| Windows | `LLMHub-Setup.exe` of `LLMHub.exe` | dubbelklikken |
| macOS (Apple Silicon) | `LLMHub-macos-arm64` | `chmod +x LLMHub-macos-arm64 && ./LLMHub-macos-arm64` |
| Linux (x86_64) | `LLMHub-linux-x64` | `chmod +x LLMHub-linux-x64 && ./LLMHub-linux-x64` |

Andere systemen (bijv. Intel-Mac, ARM-Linux): draai vanuit de broncode met
`pip install -r requirements.txt` en `python gui.py`.

## Snelle builds

GitHub Actions bouwt alle systemen parallel. De llama.cpp-engine (het
langzame deel) wordt na de eerste keer uit de cache gehaald, een
mislukte build op één systeem blokkeert de rest niet, en een nieuwere
push annuleert een nog lopende build. Een snelle smoke-test
(`python -m unittest discover -s tests`) stopt kapotte code vóór de build.
