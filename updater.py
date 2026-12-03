"""Auto-update voor LLM Hub - nieuwste versie - Windows .exe.

Controleert de nieuwste GitHub-release via meerdere routes (fallbacks):
1. api.github.com /releases/latest
2. api.github.com /releases (lijst, eerste item)
3. de gewone releases/latest-webpagina (HTML-scrape)

Tags hebben het formaat vX.Y.Z-b<nummer>; versievergelijking telt ook
het buildnummer mee.
"""

import json
import re
from pathlib import Path
from urllib.request import Request, urlopen

import version

REPO = version.REPO
CHUNK = 1024 * 1024
HEADERS = {"User-Agent": "llm-hub-updater", "Accept": "application/vnd.github+json"}


def _parse(tag: str):
    """'v1.3.2-b12' -> (1, 3, 2, 12); zonder suffix is build 0."""
    base, _, build = tag.lstrip("vV ").partition("-")
    nums = tuple(int(part) for part in base.split("."))
    b = int(build[1:]) if build.startswith("b") else 0
    return nums + (b,)


def _fetch_json(url: str):
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=30) as resp:
        return json.load(resp)


def _latest_via_webpage() -> str:
    """Fallback: pak de tag uit de HTML van de releases-pagina."""
    req = Request(f"https://github.com/{REPO}/releases/latest", headers=HEADERS)
    with urlopen(req, timeout=30) as resp:
        final_url = resp.geturl()
    m = re.search(r"/releases/tag/(v?[0-9.]+(?:-b\d+)?)$", final_url)
    return m.group(1) if m else ""


def latest_release():
    """Geef (tag_naam, assets) van de nieuwste release, met fallbacks."""
    errors = []
    for url in (f"https://api.github.com/repos/{REPO}/releases/latest",
                f"https://api.github.com/repos/{REPO}/releases?per_page=1"):
        try:
            data = _fetch_json(url)
            data = data[0] if isinstance(data, list) and data else data
            if data.get("tag_name"):
                return data["tag_name"], data.get("assets", [])
            errors.append(f"leeg antwoord van {url}")
        except Exception as exc:
            errors.append(f"{url}: {exc}")
    try:
        tag = _latest_via_webpage()
        if tag:
            return tag, []   # assets onbekend via deze route
        errors.append("geen tag gevonden op de webpagina")
    except Exception as exc:
        errors.append(f"webpagina: {exc}")
    raise RuntimeError("; ".join(errors[-3:]))


def check_and_download() -> str:
    """Controleer op een nieuwere versie en download die eventueel."""
    try:
        tag, assets = latest_release()
    except Exception as exc:
        return ("Kon niet controleren op updates (internet/firewall?) - "
                f"detail: {exc}")
    try:
        newer = _parse(tag) > _parse(version.APP_VERSION)
    except (ValueError, AttributeError):
        newer = False
    if not newer:
        return f"Je hebt de nieuwste versie ({version.APP_VERSION})."
    for asset in assets:
        if str(asset.get("name", "")).lower().endswith(".exe"):
            return download_asset(asset["browser_download_url"], tag)
    # Assets onbekend (webroute): directe download-link samenstellen.
    return download_asset(f"https://github.com/{REPO}/releases/download/{tag}/LLMHub.exe", tag)


def download_asset(url: str, tag: str = "") -> str:
    """Download de nieuwe .exe naast de huidige als LLMHub.new.exe."""
    dest = Path.cwd() / "LLMHub.new.exe"
    req = Request(url, headers={"User-Agent": "llm-hub-updater"})
    try:
        with urlopen(req, timeout=60) as resp, open(dest, "wb") as out:
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
    except Exception as exc:
        return (f"Nieuwere versie {tag} bestaat, maar downloaden lukte niet "
                f"({exc}). Download handmatig: {url}")
    return (f"Nieuwe versie {tag} gedownload als LLMHub.new.exe - "
            "vervang LLMHub.exe en start opnieuw.")
