"""Auto-update voor LLM Hub - nieuwste versie - Windows .exe.

Controleert de nieuwste GitHub-release. Tags hebben het formaat
vX.Y.Z-b<nummer>; versievergelijking telt ook het buildnummer mee.
"""

import json
from pathlib import Path
from urllib.request import Request, urlopen

import version

API_URL = f"https://api.github.com/repos/{version.REPO}/releases/latest"
CHUNK = 1024 * 1024


def _parse(tag: str):
    """'v1.3.0-b12' -> (1, 3, 0, 12); zonder suffix is build 0."""
    base, _, build = tag.lstrip("vV ").partition("-")
    nums = tuple(int(part) for part in base.split("."))
    b = int(build[1:]) if build.startswith("b") else 0
    return nums + (b,)


def latest_release():
    """Geef (tag_naam, assets) van de nieuwste release."""
    req = Request(API_URL, headers={"User-Agent": "llm-hub/1.0"})
    with urlopen(req) as resp:
        data = json.load(resp)
    return data.get("tag_name", ""), data.get("assets", [])


def check_and_download() -> str:
    """Controleer op een nieuwere versie en download die eventueel."""
    try:
        tag, assets = latest_release()
    except Exception as exc:
        return f"Kon niet controleren op updates: {exc}"
    try:
        newer = _parse(tag) > _parse(version.APP_VERSION)
    except (ValueError, AttributeError):
        newer = False
    if not newer:
        return f"Je hebt de nieuwste versie ({version.APP_VERSION})."
    for asset in assets:
        if str(asset.get("name", "")).lower().endswith(".exe"):
            return download_asset(asset["browser_download_url"], tag)
    return f"Nieuwere versie {tag} beschikbaar, maar geen .exe in de release gevonden."


def download_asset(url: str, tag: str = "") -> str:
    """Download de nieuwe .exe naast de huidige als LLMHub.new.exe."""
    dest = Path.cwd() / "LLMHub.new.exe"
    req = Request(url, headers={"User-Agent": "llm-hub/1.0"})
    with urlopen(req) as resp, open(dest, "wb") as out:
        while True:
            chunk = resp.read(CHUNK)
            if not chunk:
                break
            out.write(chunk)
    return (f"Nieuwe versie {tag} gedownload als LLMHub.new.exe - "
            "vervang LLMHub.exe en start opnieuw.")
