"""GGUF model downloader - nieuwste versie - Windows .exe met auto-update.

Downloads a .gguf file (e.g. from Hugging Face) into ~/.llm_hub/models.
"""

import hashlib
from pathlib import Path
from urllib.request import Request, urlopen

MODELS_DIR = Path.home() / ".llm_hub" / "models"

CHUNK = 1024 * 1024  # 1 MiB


def download_model(url: str) -> Path:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    filename = url.split("/")[-1]
    if not filename.endswith(".gguf"):
        raise ValueError("URL must point to a .gguf file")
    dest = MODELS_DIR / filename

    req = Request(url, headers={"User-Agent": "llm-hub/1.0"})
    with urlopen(req) as resp, open(dest, "wb") as out:
        total = int(resp.headers.get("Content-Length", 0))
        done = 0
        while True:
            chunk = resp.read(CHUNK)
            if not chunk:
                break
            out.write(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 // total
                print(f"\r{pct}% ({done}/{total} bytes)", end="", flush=True)
    print()
    return dest


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()
