"""GGUF model downloader - nieuwste versie - Windows .exe met auto-update.

Downloads a .gguf file (e.g. from Hugging Face) into ~/.llm_hub/models.

Een download gaat eerst naar '<naam>.gguf.part' en wordt pas na succes
hernoemd, zodat een afgebroken download nooit een half bestand achterlaat
dat later voor een geldig model wordt aangezien.
"""

import hashlib
import os
from pathlib import Path
from urllib.parse import unquote, urlparse
from urllib.request import Request, urlopen

MODELS_DIR = Path.home() / ".llm_hub" / "models"

CHUNK = 1024 * 1024  # 1 MiB
TIMEOUT = 60  # seconden zonder data voordat de verbinding als dood geldt


def filename_from_url(url: str) -> str:
    """Bestandsnaam uit de URL-pad (zonder ?download=true e.d.)."""
    path = unquote(urlparse(url).path)
    name = os.path.basename(path)
    if not name.lower().endswith(".gguf"):
        raise ValueError("URL must point to a .gguf file")
    return name


def download_model(url: str, progress=None) -> Path:
    """Download een .gguf naar MODELS_DIR en geef het pad terug.

    progress: optionele callable(done_bytes, total_bytes); total is 0 als
    de server geen Content-Length stuurt.
    """
    filename = filename_from_url(url)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    dest = MODELS_DIR / filename
    part = dest.with_name(dest.name + ".part")

    req = Request(url, headers={"User-Agent": "llm-hub/1.0"})
    try:
        with urlopen(req, timeout=TIMEOUT) as resp, open(part, "wb") as out:
            total = int(resp.headers.get("Content-Length", 0) or 0)
            done = 0
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
                done += len(chunk)
                if progress is not None:
                    progress(done, total)
                elif total:
                    pct = done * 100 // total
                    print(f"\r{pct}% ({done}/{total} bytes)", end="", flush=True)
        if progress is None:
            print()
        if total and done != total:
            raise IOError(f"Download onvolledig: {done} van {total} bytes")
        os.replace(part, dest)
    except BaseException:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    return dest


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()
