# LLM Hub - nieuwste versie - Windows .exe met auto-update

Een lokale Windows-app die GGUF-LLM's downloadt, installeert en draait — met
een modern startscherm (paarse header, preset-knoppen, statusbalk),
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
- **Modeloverzicht**: geinstalleerde modellen met grootte in MB
- **Activiteitenlog**: alles wat de app doet, met timestampregels
- **Statusbalk** onderaan met de huidige taak
- Bij start checkt de app automatisch op een nieuwere versie

## CLI-gebruik

```bash
python main.py preset list          # klein | gebalanceerd | kwaliteit
python main.py preset apply klein   # downloadt + registreert het model
python main.py chat <model-bestandsnaam>
python main.py update               # auto-update check
python main.py key create/list/revoke
```

## Database

Eén SQLite-bestand: `~/.llm_hub/memory.db` (tabellen: models, kv, notes,
vectors, api_keys, presets). Het model mag via de `sql`-tool elke query
draaien; bewust "alles mag", maar alles blijft lokaal.

## Waarschuwing

Volledige toegang betekent dat het model data kan verwijderen of
overschrijven. Maak regelmatig een kopie van `memory.db`.
