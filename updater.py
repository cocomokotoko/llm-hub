"""Auto-update voor LLM Hub - nieuwste versie - Windows, macOS en Linux.

Per besturingssysteem wordt de bijpassende release-asset gekozen:
  Windows  LLMHub.exe (+ LLMHub-Setup.exe als plan B)
  macOS    LLMHub-macos-arm64
  Linux    LLMHub-linux-x64

Anti-bot bestendige update-check, met installatie die óók in Program
Files werkt:
- vraagt met een browser-achtige User-Agent (GitHub blokkeert soms
  anonieme API-calls zonder die)
- herkent rate-limits (HTTP 403/429) en wacht eerst kort
- valt terug op de releases-webpagina als de API geblokkeerd wordt

Installatie van de nieuwe exe (v1.6.1-fix):
1. Download naar LLMHub.new.exe (in de app-map, of ~/.llm_hub bij
   gebrek aan schrijfrechten).
2. Probeert de oude exe te vervangen; lukt dat door rechten niet,
   dan wordt de INSTALLER gestart (LLMHub-Setup.exe van dezelfde
   release) die als beheerder de oude bestanden vervangt en de
   snelkoppelingen bijwerkt - de app sluit zichzelf dan netjes af.
3. Maakt eerst van de oude exe een backup (LLMHub.old.exe).

Tags hebben het formaat vX.Y.Z-b<nummer>; versievergelijking telt ook
het buildnummer mee.
"""

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import version

REPO = version.REPO
CHUNK = 1024 * 1024
# Browser-achtige headers: GitHub's anti-bot accepteert dit vrijwel altijd.
BROWSER_HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                   "AppleWebKit/537.36 (KHTML, like Gecko) "
                   "Chrome/124.0 Safari/537.36"),
    "Accept": "application/vnd.github+json",
}
WEB_HEADERS = {
    "User-Agent": BROWSER_HEADERS["User-Agent"],
    "Accept": "text/html,application/xhtml+xml",
}

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"


def asset_name():
    """Naam van de release-asset voor dit systeem, of None zonder build."""
    machine = platform.machine().lower()
    if IS_WINDOWS:
        return "LLMHub.exe"
    if IS_MAC:
        return "LLMHub-macos-arm64" if machine in ("arm64", "aarch64") else None
    if sys.platform.startswith("linux"):
        return "LLMHub-linux-x64" if machine in ("x86_64", "amd64") else None
    return None


def _new_name() -> str:
    """Tijdelijke naam voor de gedownloade update."""
    if IS_WINDOWS:
        return "LLMHub.new.exe"
    return (asset_name() or "LLMHub") + ".new"


def _parse(tag: str):
    """'v1.3.3-b12' -> (1, 3, 3, 12); zonder suffix is build 0."""
    base, _, build = tag.lstrip("vV ").partition("-")
    nums = tuple(int(part) for part in base.split("."))
    b = int(build[1:]) if build.startswith("b") else 0
    return nums + (b,)


def _open(url: str, headers: dict, timeout: int = 30):
    return urlopen(Request(url, headers=headers), timeout=timeout)


def _fetch_json_with_retry(url: str, tries: int = 2):
    """JSON ophalen; bij 403/429 (rate-limit/anti-bot) kort wachten en opnieuw."""
    last_exc = None
    for attempt in range(tries):
        try:
            with _open(url, BROWSER_HEADERS) as resp:
                return json.load(resp)
        except HTTPError as exc:
            last_exc = exc
            if exc.code in (403, 429) and attempt < tries - 1:
                time.sleep(2 * (attempt + 1))  # backoff: 2s, dan 4s
                continue
            raise
    raise last_exc


def _latest_via_webpage() -> str:
    """Fallback: pak de tag uit de redirect van de releases/latest-pagina."""
    with _open(f"https://github.com/{REPO}/releases/latest", WEB_HEADERS) as resp:
        final_url = resp.geturl()
    m = re.search(r"/releases/tag/(v?[0-9.]+(?:-b\d+)?)$", final_url)
    return m.group(1) if m else ""


def latest_release():
    """Geef (tag_naam, assets) van de nieuwste release, met fallbacks."""
    errors = []
    for url in (f"https://api.github.com/repos/{REPO}/releases/latest",
                f"https://api.github.com/repos/{REPO}/releases?per_page=1"):
        try:
            data = _fetch_json_with_retry(url)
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


def _app_dir() -> Path:
    """Map waarin de exe zich bevindt (of de cwd in dev-modus)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path.cwd()


def _download_to(url: str, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    headers = {"User-Agent": BROWSER_HEADERS["User-Agent"]}
    part = dest.with_name(dest.name + ".part")
    try:
        with _open(url, headers, timeout=120) as resp, open(part, "wb") as out:
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
        os.replace(part, dest)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise


def _setup_url_for_tag(tag: str) -> str:
    return f"https://github.com/{REPO}/releases/download/{tag}/LLMHub-Setup.exe"


def _last_tag() -> str:
    """Tag van de nieuwste release (voor de installer-download)."""
    tag, _ = latest_release()
    return tag


def _run_setup_installer(setup_path: Path) -> None:
    """Start de installer als admin; deze vervangt oude bestanden netjes."""
    subprocess.Popen(
        ["powershell", "-NoProfile", "-Command",
         f"Start-Process -FilePath '{setup_path}' -Verb RunAs"],
        close_fds=True,
        creationflags=0x08000000 if IS_WINDOWS else 0)  # geen consolevenster


def _install_update(dest_new: Path) -> str:
    """Vervang de draaiende app door de nieuw gedownloade."""
    if not getattr(sys, "frozen", False):
        return (f"Nieuwe versie gedownload als {dest_new}. Start de app "
                "opnieuw (dev-modus: hernoem handmatig).")
    cur = Path(sys.executable)
    if not IS_WINDOWS:
        return _install_update_posix(dest_new, cur)
    return _install_update_windows(dest_new, cur)


def _install_update_posix(dest_new: Path, cur: Path) -> str:
    """macOS/Linux: een draaiend binary mag via rename vervangen worden."""
    if dest_new == cur:
        return "Nieuwe versie is al op zijn plek. Start LLM Hub opnieuw."
    tmp = cur.with_name(cur.name + ".tmp")
    old = cur.with_name(cur.name + ".old")
    try:
        # Eerst naast het doel kopieren (zelfde bestandssysteem), dan met
        # een atomaire rename op zijn plek zetten: schrijven in een
        # draaiend binary zou "Text file busy" geven, een rename niet.
        shutil.copy2(dest_new, tmp)
        os.chmod(tmp, 0o755)
        if old.exists():
            old.unlink()
        shutil.copy2(cur, old)  # backup van de huidige versie
        os.replace(tmp, cur)
        try:
            dest_new.unlink()
        except OSError:
            pass
    except PermissionError:
        try:
            tmp.unlink()
        except OSError:
            pass
        return (f"Nieuwe versie staat klaar op {dest_new}, maar {cur.parent} "
                f"is niet beschrijfbaar. Verplaats hem handmatig: "
                f"sudo mv '{dest_new}' '{cur}' && sudo chmod +x '{cur}'")
    except Exception as exc:
        return (f"Update gedownload ({dest_new}), maar automatisch vervangen "
                f"lukte niet ({exc}). Vervang '{cur}' handmatig door dat "
                "bestand.")
    return ("Nieuwe versie is klaargezet! Start LLM Hub opnieuw - hij draait "
            "dan in de nieuwste versie.")


def _install_update_windows(dest_new: Path, cur: Path) -> str:
    """Windows: de draaiende exe hernoemen, dan de nieuwe op zijn plek."""
    if cur.name.lower() != "llmhub.exe" or not dest_new.exists():
        return (f"Nieuwe versie gedownload als {dest_new} - verplaats hem "
                "handmatig naar de map van LLMHub.exe.")
    if dest_new == cur.with_name("LLMHub.exe"):
        return "Nieuwe versie is al op zijn plek. Start LLMHub opnieuw."
    old = cur.with_name("LLMHub.old.exe")
    try:
        # Een draaiende exe kan niet overschreven worden, maar wel
        # hernoemd worden; daarna is de naam vrij voor de nieuwe.
        if old.exists():
            old.unlink()
        os.rename(cur, old)
        os.replace(dest_new, cur)
    except PermissionError:
        # Program Files: een gewone gebruiker mag daar niet schrijven.
        # Plan B: de INSTALLER (LLMHub-Setup.exe) als beheerder starten;
        # die vervangt de oude bestanden en werkt snelkoppelingen bij.
        try:
            setup = dest_new.with_name("LLMHub-Setup.new.exe")
            _download_to(_setup_url_for_tag(_last_tag()), setup)
            _run_setup_installer(setup)
            return ("Nieuwe versie klaar. Omdat de app in een beveiligde map "
                    "staat, wordt nu de INSTALLER gestart (beheerdersvenster "
                    "kan verschijnen - klik 'Ja'). Sluit deze app daarna "
                    "zodat de installer de oude bestanden kan vervangen.")
        except Exception as exc:
            return (f"Nieuwe versie staat klaar op {dest_new}, maar de oude exe "
                    "kon niet vervangen (rechten). Start de app een keer als "
                    "beheerder (rechtermuis > Als administrator uitvoeren) en "
                    f"controleer dan opnieuw op updates. Detail: {exc}")
    except Exception as exc:
        return (f"Update klaar ({dest_new}), maar automatisch vervangen lukte "
                f"niet ({exc}). Sluit de app, verwijder LLMHub.exe en hernoem "
                "LLMHub.new.exe naar LLMHub.exe.")
    return ("Nieuwe versie is klaargezet! Start LLMHub opnieuw - hij draait "
            "dan in de nieuwste versie.")


def check_and_download() -> str:
    """Controleer op een nieuwere versie en download die eventueel."""
    try:
        tag, assets = latest_release()
    except HTTPError as exc:
        if exc.code in (403, 429):
            return ("Update-check geblokkeerd door GitHub (anti-bot/rate-limit). "
                    "Probeer het over een paar minuten opnieuw, of download "
                    f"handmatig: https://github.com/{REPO}/releases")
        return ("Kon niet controleren op updates (internet/firewall?) - "
                f"detail: {exc}")
    except Exception as exc:
        return "Kon niet controleren op updates (internet/firewall?) - " f"detail: {exc}"
    try:
        newer = _parse(tag) > _parse(version.APP_VERSION)
    except (ValueError, AttributeError):
        newer = False
    if not newer:
        return f"Je hebt de nieuwste versie ({version.APP_VERSION})."
    doel = asset_name()
    if doel is None:
        return (f"Voor dit systeem ({sys.platform}, {platform.machine()}) is "
                "nog geen kant-en-klare build. Draai vanuit de broncode "
                "(python gui.py) en haal updates via git pull / "
                f"https://github.com/{REPO}")
    url = None
    for asset in assets:
        naam = str(asset.get("name", "")).lower()
        # Voorkeur: de losse app van dit systeem (niet de installer zelf).
        if naam == doel.lower():
            url = asset["browser_download_url"]
            break
        if (IS_WINDOWS and naam.endswith(".exe") and "setup" not in naam
                and url is None):
            url = asset["browser_download_url"]
    if url is None and assets and not IS_WINDOWS:
        # De release staat er al, maar het bestand voor dit systeem wordt
        # apart (en later) gebouwd, bijvoorbeeld macOS.
        return (f"Versie {tag} is uit, maar het bestand voor dit systeem "
                f"({doel}) wordt nog gebouwd. Probeer het over een poosje "
                "opnieuw.")
    if url is None:
        url = f"https://github.com/{REPO}/releases/download/{tag}/{doel}"
    return download_asset(url, tag)


def download_asset(url: str, tag: str = "") -> str:
    """Download de nieuwe .exe en zet hem klaar/automatisch op zijn plek."""
    # In Program Files mag een gewone gebruiker niet schrijven; val terug
    # op de eigen map zodat de update tenminste binnenkomt.
    kandidaten = [_app_dir() / _new_name(),
                  Path.home() / ".llm_hub" / _new_name()]
    last_exc = None
    for dest in kandidaten:
        try:
            _download_to(url, dest)
            return _install_update(dest)
        except Exception as exc:
            last_exc = exc
    return (f"Nieuwere versie {tag} bestaat, maar downloaden lukte niet "
            f"({last_exc}). Download handmatig: {url}")
