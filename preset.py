"""Presets voor LLM's - nieuwste versie - Windows .exe met auto-update.

Een preset is een kant-en-klaar modelpakket: welke GGUF je downloadt,
met welke contextgrootte en welk systeemprompt. Bekende presets:

- klein    : klein en snel, draait op bijna elke pc
- gebalanceerd : goede kwaliteit/snelheid-verhouding
- kwaliteit : groter model, beter antwoord, trager

Een toegepaste preset wordt opgeslagen in de presets-tabel van de
_database_, zodat je hem later weer kunt kiezen.
"""

import sqlite3

PRESET_TABLE = """
CREATE TABLE IF NOT EXISTS presets (
    name TEXT PRIMARY KEY,
    model_url TEXT NOT NULL,
    ctx_size INTEGER NOT NULL,
    system_prompt TEXT
);
"""

# Bewuste keuze: Q4_K_M-kwantiseringen, klein genoeg voor gewone pc's.
BUILTIN_PRESETS = {
    "klein": {
        "model_url": ("https://huggingface.co/bartowski/Qwen2.5-0.5B-Instruct-GGUF/"
                      "resolve/main/Qwen2.5-0.5B-Instruct-Q4_K_M.gguf"),
        "ctx_size": 4096,
        "system_prompt": "Je bent een behulpzame assistent met geheugen.",
    },
    "gebalanceerd": {
        "model_url": ("https://huggingface.co/bartowski/Llama-3.2-1B-Instruct-GGUF/"
                      "resolve/main/Llama-3.2-1B-Instruct-Q4_K_M.gguf"),
        "ctx_size": 4096,
        "system_prompt": "Je bent een behulpzame assistent met geheugen.",
    },
    "kwaliteit": {
        "model_url": ("https://huggingface.co/TheBloke/TinyLlama-1.1B-Chat-v1.0-GGUF/"
                      "resolve/main/tinyllama-1.1b-chat-v1.0.Q4_K_M.gguf"),
        "ctx_size": 8192,
        "system_prompt": "Je bent een behulpzame assistent met geheugen.",
    },
}


def ensure_table(conn: sqlite3.Connection) -> None:
    conn.executescript(PRESET_TABLE)
    conn.commit()


def list_presets() -> dict:
    """De ingebouwde presets (nieuwe presets komen hier later bij)."""
    return dict(BUILTIN_PRESETS)


def get_preset(name: str) -> dict:
    preset = BUILTIN_PRESETS.get(name)
    if preset is None:
        raise KeyError(f"Onbekende preset '{name}'. Beschikbaar: "
                       f"{', '.join(BUILTIN_PRESETS)}")
    return preset


def apply_preset(conn: sqlite3.Connection, name: str, model_path: str,
                 size_bytes: int, model_name: str) -> None:
    """Registreer het model en sla de preset-configuratie op in de DB."""
    ensure_table(conn)
    preset = get_preset(name)
    import db
    db.register_model(conn, model_name, model_path, size_bytes)
    conn.execute(
        "INSERT INTO presets (name, model_url, ctx_size, system_prompt) "
        "VALUES (?, ?, ?, ?) ON CONFLICT(name) DO UPDATE SET "
        "model_url=excluded.model_url, ctx_size=excluded.ctx_size, "
        "system_prompt=excluded.system_prompt",
        (name, preset["model_url"], preset["ctx_size"], preset["system_prompt"]),
    )
    conn.commit()
