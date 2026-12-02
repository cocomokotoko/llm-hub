"""Agent loop: run a local GGUF model and give it FULL ACCESS to the DB.

Every reply, the model may call tools that read and write the SQLite
memory database (kv, notes, vectors, and arbitrary SELECT on any table).
No permission gating: as requested, the model has full access to its
own local database. It stays local: the database is one SQLite file in
~/.llm_hub.
"""

import json

import db

SYSTEM_PROMPT = """You are a helpful assistant with a local memory database.
You have FULL read/write access. Tools:
- sql(query): run any SQL statement (SELECT/INSERT/UPDATE/DELETE/CREATE...)
- remember(key, value): store a key/value fact
- recall(key): read a stored fact
- add_note(text): append a free-text note
- search_notes(text): find notes containing text
Call tools by replying with a single JSON line:
{"tool": "sql", "args": {"query": "..."}}
If you do not need a tool, answer the user directly with plain text.
"""

TOOLS_DOC = {
    "sql": lambda conn, a: _run_sql(conn, a["query"]),
    "remember": lambda conn, a: _remember(conn, a["key"], a["value"]),
    "recall": lambda conn, a: _recall(conn, a["key"]),
    "add_note": lambda conn, a: _add_note(conn, a["text"]),
    "search_notes": lambda conn, a: _search_notes(conn, a["text"]),
}


def _run_sql(conn, query: str) -> str:
    cur = conn.execute(query)
    if cur.description:  # SELECT-like
        rows = cur.fetchmany(50)
        return json.dumps([dict(r) for r in rows], default=str)
    conn.commit()
    return f"OK, {cur.rowcount} row(s) affected."


def _remember(conn, key: str, value: str) -> str:
    conn.execute(
        "INSERT INTO kv (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value),
    )
    conn.commit()
    return "Stored."


def _recall(conn, key: str):
    row = conn.execute("SELECT value FROM kv WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else "(not found)"


def _add_note(conn, text: str) -> str:
    conn.execute("INSERT INTO notes (text) VALUES (?)", (text,))
    conn.commit()
    return "Note added."


def _search_notes(conn, text: str) -> str:
    rows = conn.execute(
        "SELECT id, created_at, text FROM notes WHERE text LIKE ? LIMIT 20",
        (f"%{text}%",),
    ).fetchall()
    return json.dumps([dict(r) for r in rows], default=str)


def _extract_tool_call(text: str):
    """Parse a JSON tool call from model output, tolerating code fences."""
    cleaned = text.strip().strip("`")
    if cleaned.startswith("json"):
        cleaned = cleaned[4:].strip()
    try:
        obj = json.loads(cleaned)
    except json.JSONDecodeError:
        return None
    if isinstance(obj, dict) and "tool" in obj and obj["tool"] in TOOLS_DOC:
        return obj
    return None


def chat_loop(model_path: str) -> None:
    from llama_cpp import Llama  # heavy import only when needed

    conn = db.connect()
    llm = Llama(model_path=model_path, n_ctx=4096, verbose=False)

    print("LLM Hub chat (full DB access enabled). Type 'exit' to quit.")
    history = [{"role": "system", "content": SYSTEM_PROMPT}]
    while True:
        user = input("you> ").strip()
        if user.lower() in {"exit", "quit"}:
            break
        history.append({"role": "user", "content": user})

        for _ in range(5):  # allow a few tool-call rounds per turn
            out = llm.create_chat_completion(messages=history, max_tokens=512)
            reply = out["choices"][0]["message"]["content"] or ""
            call = _extract_tool_call(reply)
            if call is None:
                print(f"assistant> {reply}")
                history.append({"role": "assistant", "content": reply})
                break
            try:
                result = TOOLS_DOC[call["tool"]](conn, call.get("args", {}))
            except Exception as exc:  # report errors back to the model
                result = f"ERROR: {exc}"
            print(f"[tool:{call['tool']}] -> {result[:300]}")
            history.append({"role": "assistant", "content": reply})
            history.append({"role": "user", "content": f"Tool result: {result}"})
    conn.close()
