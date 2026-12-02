# LLM Hub - nieuwste versie - Windows .exe met auto-update

Een lokale Windows-app die GGUF-LLM's downloadt, installeert en draait — met
startscherm (GUI), auto-update, presets en een gecombineerde geheugendatabase
(SQLite + vectoren) waarin het model **volledige lees- en schrijfrechten** heeft.

## Windows .exe

Elke push bouwt GitHub Actions automatisch `LLMHub.exe` en publiceert die
als release. Download hem via het Releases-tabblad rechts op de repo-pagina.

## Presets (snelste manier om te starten)

```bash
python main.py preset list          # klein | gebalanceerd | kwaliteit
python main.py preset apply klein   # downloadt + registreert het model
python main.py chat <model-bestandsnaam>
```

Een toegepaste preset wordt in de database opgeslagen (tabel `presets`).

## Startscherms- en CLI-gebruik

```bash
python gui.py                 # startscherm (ook: dubbelklik LLMHub.exe)
python main.py update         # auto-update: nieuwste versie downloaden
```

## Auto-update

Bij elke start (en via de knop "Check updates") vergelijkt de app zijn
versie met de nieuwste GitHub-release. Is er een nieuwere `LLMHub.exe` in
de release-assets, dan wordt die gedownload als `LLMHub.new.exe`.

## API-sleutels

```bash
python main.py key create mijnsleutel   # sleutel is eenmalig zichtbaar
python main.py key list                 # alleen prefix + status
python main.py key revoke llmh_Ab1      # intrekken via prefix
```

## Database

Eén SQLite-bestand: `~/.llm_hub/memory.db` (tabellen: models, kv, notes,
vectors, api_keys, presets). Het model mag via de `sql`-tool elke query
draaien; bewust "alles mag", maar alles blijft lokaal.

## Waarschuwing

Volledige toegang betekent dat het model data kan verwijderen of
overschrijven. Maak regelmatig een kopie van `memory.db`.
