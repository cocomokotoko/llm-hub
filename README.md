# LLM Hub - nieuwste versie - Windows .exe met auto-update

Een lokale Windows-app die GGUF-LLM's downloadt, installeert en draait — met
startscherm (GUI), auto-update en een gecombineerde geheugendatabase
(SQLite + vectoren) waarin het model **volledige lees- en schrijfrechten** heeft.

## Windows .exe bouwen

```bat
build_windows.bat
```

Resultaat: `LLMHub.exe` — het startscherm met auto-update.

## Startscherms- en CLI-gebruik

```bash
python gui.py                 # startscherm (ook: dubbelklik LLMHub.exe)
python main.py pull https://huggingface.co/<org>/<repo>/resolve/main/<model>.gguf
python main.py list
python main.py chat <model-bestandsnaam>
python main.py update         # auto-update: nieuwste versie downloaden
```

## Auto-update

Bij elke start (en via de knop "Check updates") vergelijkt de app zijn
versie met de nieuwste GitHub-release. Is er een nieuwere `LLMHub.exe` in
de release-assets, dan wordt die gedownload als `LLMHub.new.exe`; vervang
de oude exe en start opnieuw.

## API-sleutels

```bash
python main.py key create mijnsleutel   # sleutel is eenmalig zichtbaar
python main.py key list                 # alleen prefix + status
python main.py key revoke llmh_Ab1      # intrekken via prefix
```

## Database

Eén SQLite-bestand: `~/.llm_hub/memory.db` (tabelen: models, kv, notes,
vectors, api_keys). Het model mag via de `sql`-tool elke query draaien;
bewust "alles mag", maar alles blijft lokaal.

## Waarschuwing

Volledige toegang betekent dat het model data kan verwijderen of
overschrijven. Maak regelmatig een kopie van `memory.db`.
