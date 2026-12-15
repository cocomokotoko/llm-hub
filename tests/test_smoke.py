"""Snelle controle zonder GUI of model: python -m unittest discover -s tests

Vangt precies de fouten die een release kapot maken: syntaxfouten in een
module (bv. een niet afgesloten docstring) en kapotte imports.
"""

import importlib
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Modules die geen tkinter/llama_cpp nodig hebben bij het importeren.
HEADLESS = ["updater", "version", "db", "preset", "downloader", "apikey",
            "errorlog", "githread", "connectors", "localmodels"]


class SmokeTests(unittest.TestCase):
    def test_all_modules_compile(self):
        for path in sorted(ROOT.glob("*.py")):
            with self.subTest(module=path.name):
                source = path.read_text(encoding="utf-8")
                compile(source, str(path), "exec")

    def test_headless_imports(self):
        for name in HEADLESS:
            with self.subTest(module=name):
                importlib.import_module(name)

    def test_db_roundtrip(self):
        import db
        with tempfile.TemporaryDirectory() as tmp:
            old = db.DB_PATH
            db.DB_PATH = Path(tmp) / "memory.db"
            try:
                conn = db.connect()
                db.register_model(conn, "m.gguf", "/x/m.gguf", 123)
                self.assertEqual(db.get_model_path(conn, "m.gguf"), "/x/m.gguf")
                conn.close()
            finally:
                db.DB_PATH = old

    def test_downloader_filename(self):
        import downloader
        self.assertEqual(
            downloader.filename_from_url(
                "https://huggingface.co/x/y/resolve/main/model-Q4.gguf?download=true"),
            "model-Q4.gguf")
        with self.assertRaises(ValueError):
            downloader.filename_from_url("https://example.com/readme.txt")


if __name__ == "__main__":
    unittest.main()
