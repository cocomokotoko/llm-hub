"""Connectors - nieuwste versie - Windows .exe met auto-update.

Externe diensten waar de AI via tools bij kan tijdens het chatten.
Momenteel: GitHub (via een Personal Access Token).

De token wordt LOKAAL opgeslagen in ~/.llm_hub/connectors.json en
alleen gebruikt voor aanroepen naar api.github.com vanaf deze pc.
Maak een token aan op github.com/settings/tokens met minimale rechten
(klassiek: 'repo' lezen; of fine-grained met alleen de repo's die je
wilt delen).
"""

import base64
import json
import urllib.error
import urllib.request
from pathlib import Path

CONFIG_PATH = Path.home() / ".llm_hub" / "connectors.json"
API_BASE = "https://api.github.com"
USER_AGENT = "Mozilla/5.0 (LLM-Hub connector)"


def _load_config() -> dict:
    if CONFIG_PATH.is_file():
        try:
            return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            return {}
    return {}


def _save_config(cfg: dict) -> None:
    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def set_github_token(token: str) -> str:
    """Token opslaan (lokaal) en meteen testen."""
    token = token.strip()
    if not token:
        remove_github_token()
        return "GitHub-token verwijderd."
    cfg = _load_config()
    cfg["github_token"] = token
    _save_config(cfg)
    try:
        login = _request("GET", "/user", token)["login"]
        return f"GitHub verbonden als {login}."
    except Exception as exc:
        return f"Token opgeslagen, maar test mislukte: {exc}"


def remove_github_token() -> None:
    cfg = _load_config()
    cfg.pop("github_token", None)
    _save_config(cfg)


def get_github_token():
    return _load_config().get("github_token")


def github_status() -> str:
    token = get_github_token()
    if not token:
        return "GitHub: niet verbonden (stel een token in via de knop in de app)."
    try:
        login = _request("GET", "/user", token)["login"]
        return f"GitHub: verbonden als {login}."
    except Exception as exc:
        return f"GitHub: token aanwezig maar controle mislukt ({exc})."


def _request(method: str, endpoint: str, token: str, payload: dict = None):
    url = API_BASE + endpoint
    body = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("User-Agent", USER_AGENT)
    req.add_header("Authorization", f"Bearer {token}")
    req.add_header("Accept", "application/vnd.github+json")
    if body:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        text = resp.read().decode("utf-8", errors="replace")
    return json.loads(text) if text.strip() else {}


def _need_token():
    token = get_github_token()
    if not token:
        raise RuntimeError("GitHub is niet verbonden - stel eerst een token in "
                       "(knop 'GitHub verbinden' in het startscherm).")
    return token


# --- GitHub-tools voor de AI ----------------------------------------------

def gh_list_repos() -> str:
    """Jouw repositories (nieuwste activiteit eerst, max 15)."""
    token = _need_token()
    data = _request("GET", "/user/repos?per_page=15&sort=updated", token)
    regels = [f"{r['full_name']} - {(r['description'] or '')[:80]} "
              f"(stars: {r['stargazers_count']}, privé: {r['private']})"
              for r in data]
    return "\n".join(regels) or "(geen repositories gevonden)"


def gh_read_file(owner: str, repo: str, path: str) -> str:
    """Een bestand uit een repo lezen (text, max 8000 tekens)."""
    token = _need_token()
    data = _request("GET", f"/repos/{owner}/{repo}/contents/{path}", token)
    inhoud = base64.b64decode(data.get("content", "")).decode("utf-8", errors="replace")
    return inhoud[:8000]


def gh_list_issues(owner: str, repo: str) -> str:
    """Open issues van een repo (max 15)."""
    token = _need_token()
    data = _request("GET", f"/repos/{owner}/{repo}/issues?state=open&per_page=15", token)
    regels = [f"#{i['number']} {i['title']} ({i['state']})" for i in data]
    return "\n".join(regels) or "(geen open issues)"


def gh_create_issue(owner: str, repo: str, title: str, body: str = "") -> str:
    """Een nieuw issue aanmaken in een repo."""
    token = _need_token()
    data = _request("POST", f"/repos/{owner}/{repo}/issues", token,
                    {"title": title, "body": body})
    return f"Issue #{data.get('number')} aangemaakt: {data.get('html_url')}"


def gh_list_commits(owner: str, repo: str) -> str:
    """Recente commits van een repo (max 10)."""
    token = _need_token()
    data = _request("GET", f"/repos/{owner}/{repo}/commits?per_page=10", token)
    regels = [f"{c['sha'][:7]} {(c['commit']['message'].splitlines() or [''])[0]}"
              for c in data]
    return "\n".join(regels) or "(geen commits gevonden)"
