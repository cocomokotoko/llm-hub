# LLM Hub

Een lokale app die GGUF-LLM's downloadt, installeert en draait — met een
gecombineerde geheugendatabase (SQLite voor kv/notes/models + vector-tabel)
waarin het model **volledige lees- en schrijfrechten** heeft.

## Installatie

```bash
pip install -r requirements.txt
python main.py --help
```

## Gebruik

```bash
# Een GGUF-model downloaden (voorbeeld: klein model van Hugging Face)
python main.py pull https://huggingface.co/<org>/<repo>/resolve/main/<model>.gguf

# Geïnstalleerde modellen tonen
python main.py list

# Chatten; het model heeft tool-toegang tot de database
python main.py chat <model-bestandsnaam>
```

## Database

Eén SQLite-bestand: `~/.llm_hub/memory.db`

| tabel    | inhoud                              |
|----------|-------------------------------------|
| models   | registry van geïnstalleerde modellen |
| kv       | key/value-feiten                    |
| notes    | vrije tekst-notities                |
| vectors  | embeddings als JSON + cosine search |

Het model mag via de `sql`-tool elke SQL-query draaien: SELECT, INSERT,
UPDATE, DELETE en CREATE. Er is geen sandbox: dit is bewust "alles mag",
maar de database blijft één lokaal bestand.

## Waarschuwing

Volledige toegang betekent dat het model data kan verwijderen of
overschrijven. Maak regelmatig een kopie van `memory.db`.
