"""Agent loop - nieuwste versie - Windows .exe met auto-update.

Runs a local GGUF model and gives it FULL ACCESS to the DB via tools
(arbitrary SQL, remember/recall, notes). The database stays local in
~/.llm_hub. De toollogica wordt gedeeld door de CLI (agent.chat_loop)
en het chatvenster (chat_window.py).

CONNECTORS: als GitHub is verbonden (connectors.py) krijgt de AI
extra tools om repos te bekijken, bestanden te lezen en issues te
maken. V1.6.1-fix: de systeemprompt dwingt het model om JOUW account
te gebruiken (het vulde vroeger placeholders in als 'your-username')
en gh_list_repos heeft geen argumenten meer, dus placeholders zijn
niet eens mogelijk.
"""

import json

import connectors
import db
import services
import vm

SYSTEM_PROMPT = """You are a helpful assistant with a local memory database.
You have FULL read/write access. Tools:
- sql(query): run any SQL statement (SELECT/INSERT/UPDATE/DELETE/CREATE...)
- remember(key, value): store a key/value fact
- recall(key): read a stored fact
- add_note(text): append a free-text note
- search_notes(text): find notes containing text
GitHub connector tools (work only if the user connected GitHub):
- gh_list_repos(): list YOUR user's repositories. Takes NO arguments -
  never invent an owner or repo for this one.
- gh_read_file(owner, repo, path): read a file from a GitHub repo.
  IMPORTANT: owner/repo must come from real context - the user's own
  GitHub account name or a repo from gh_list_repos. NEVER use
  placeholder values like "your-username" or "your-repo-name". If you
  do not know which repo the user means, CALL gh_list_repos FIRST and
  pick from the real results.
- gh_list_issues(owner, repo): list open issues of a repo
- gh_create_issue(owner, repo, title, body): create a new issue
- gh_list_commits(owner, repo): list recent commits of a repo
Other connector tools (work only if the user connected that service; all
except zd_add_comment are read-only; never invent IDs - take them from a
list or search result):
- zd_list_tickets(), zd_search_tickets(text), zd_get_ticket(ticket_id):
  Zoho Desk tickets; zd_add_comment(ticket_id, text): PRIVATE note only
- drive_list_files(), drive_search(text), drive_read_file(file_id): Google Drive
- gmail_list_mail(), gmail_search_mail(text), gmail_read_mail(message_id): Gmail
- proton_list_mail(), proton_search_mail(text), proton_read_mail(uid): Proton Mail
Virtual machines (QEMU, needs QEMU installed; opens a QEMU window):
- vm_list(), vm_status(name), vm_create(name, ram_mb, cpus, disk_gb, iso_path, windows11),
  vm_start(name), vm_stop(name) (graceful shutdown). There is no delete tool.
Call tools by replying with a single JSON line:
{"tool": "sql", "args": {"query": "..."}}
If a connector tool says GitHub is not connected, tell the user to use
the 'GitHub verbinden' button in the main screen.
If you do not need a tool, answer the user directly with plain text.
"""

# Argumentregels per tool: waarden die op placeholders lijken worden
# geweigerd vóórdat de tool draait (het model vulde vroeger namens jou
# 'your-username' in).
_PLACEHOLDER_VALUES = {"your-username", "your-repo-name", "username", "owner",
                       "repo", "your_repo", "example", "user", "REPO_OWNER",
                       "REPO_NAME", "path/to/file"}
_PLACEHOLDER_KEYS = {"owner", "repo", "path"}
_ARG_RULES = {
    "gh_read_file": ("owner", "repo", "path"),
    "gh_list_issues": ("owner", "repo"),
    "gh_create_issue": ("owner", "repo"),
    "gh_list_commits": ("owner", "repo"),
}


def _validate_gh_args(tool: str, args: dict):
    """Geef een foutmelding-string bij placeholders of ontbrekende arg's."""
    if tool == "gh_list_repos" and args:
        return "gh_list_repos takes NO arguments. Call it as: " \
               '{"tool": "gh_list_repos", "args": {}}'
    verplicht = _ARG_RULES.get(tool)
    if verplicht is None:
        return None
    for naam in verplicht:
        waarde = str(args.get(naam, "")).strip()
        if not waarde:
            return (f"Missing argument '{naam}'. If you don't know the repo "
                    "name, first call gh_list_repos and use a REAL repo from "
                    "its results.")
        if waarde.lower() in _PLACEHOLDER_VALUES:
            return (f"Argument '{naam}' contains a placeholder ('{waarde}'). "
                    "NEVER invent values: first call gh_list_repos and use a "
                    "real repository from the results. The user's repos are "
                    "listed there.")
    return None


def _gh(tool_fn):
    """Wikkel een connector-functie in de (conn, args)-toolvorm met check."""
    def wrapped(conn, a):
        try:
            return tool_fn(**a)
        except TypeError as exc:
            return f"ERROR: verkeerde argumenten voor deze tool ({exc})."
    return wrapped


def _gh_checked(tool_fn, tool_name: str):
    """Extra laag: valideer argumenten vóór de GitHub-tool draait."""
    def wrapped(conn, a):
        fout = _validate_gh_args(tool_name, a or {})
        if fout:
            return fout
        try:
            return tool_fn(**(a or {}))
        except TypeError as exc:
            return f"ERROR: verkeerde argumenten voor deze tool ({exc})."
    return wrapped


TOOLS_DOC = {
    "sql": lambda conn, a: _run_sql(conn, a["query"]),
    "remember": lambda conn, a: _remember(conn, a["key"], a["value"]),
    "recall": lambda conn, a: _recall(conn, a["key"]),
    "add_note": lambda conn, a: _add_note(conn, a["text"]),
    "search_notes": lambda conn, a: _search_notes(conn, a["text"]),
    "gh_list_repos": _gh_checked(connectors.gh_list_repos, "gh_list_repos"),
    "gh_read_file": _gh_checked(connectors.gh_read_file, "gh_read_file"),
    "gh_list_issues": _gh_checked(connectors.gh_list_issues, "gh_list_issues"),
    "gh_create_issue": _gh_checked(connectors.gh_create_issue, "gh_create_issue"),
    "gh_list_commits": _gh_checked(connectors.gh_list_commits, "gh_list_commits"),
}


def _service_tool(fn):
    def wrapped(conn, a):
        try:
            return fn(**(a or {}))
        except TypeError as exc:
            return f"ERROR: verkeerde argumenten voor deze tool ({exc})."
    return wrapped


TOOLS_DOC.update({naam: _service_tool(fn)
                  for naam, fn in {**services.TOOLS, **vm.TOOLS}.items()})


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
    try:
        print(connectors.github_status())
    except Exception:
        pass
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
