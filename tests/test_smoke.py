"""Snelle controle zonder GUI of model: python -m unittest discover -s tests

Vangt precies de fouten die een release kapot maken: syntaxfouten in een
module (bv. een niet afgesloten docstring) en kapotte imports.
"""

import importlib
import os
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


class UpdaterTests(unittest.TestCase):
    def _asset(self, platform_name, machine):
        import updater
        from unittest import mock
        with mock.patch.object(updater, "IS_WINDOWS", platform_name == "win32"), \
             mock.patch.object(updater, "IS_MAC", platform_name == "darwin"), \
             mock.patch.object(updater.sys, "platform", platform_name), \
             mock.patch.object(updater.platform, "machine", return_value=machine):
            return updater.asset_name()

    def test_asset_names_per_os(self):
        self.assertEqual(self._asset("win32", "AMD64"), "LLMHub.exe")
        self.assertEqual(self._asset("darwin", "arm64"), "LLMHub-macos-arm64")
        self.assertIsNone(self._asset("darwin", "x86_64"))
        self.assertEqual(self._asset("linux", "x86_64"), "LLMHub-linux-x64")
        self.assertIsNone(self._asset("linux", "aarch64"))

    def test_version_compare_includes_build(self):
        import updater
        self.assertGreater(updater._parse("v1.8.2-b12"), updater._parse("v1.8.2-b3"))
        self.assertGreater(updater._parse("v1.8.3-b1"), updater._parse("v1.8.2-b99"))

    def test_webpage_fallback_regex_matches_build_suffix(self):
        import re
        import updater
        src = Path(updater.__file__).read_text(encoding="utf-8")
        m = re.search(r're\.search\((r"[^"]+")', src)
        pattern = eval(m.group(1))
        found = re.search(pattern, "https://github.com/x/y/releases/tag/v1.8.2-b17")
        self.assertIsNotNone(found)
        self.assertEqual(found.group(1), "v1.8.2-b17")

    @unittest.skipIf(sys.platform.startswith("win"), "POSIX-installatie")
    def test_posix_install_replaces_binary_and_keeps_backup(self):
        import updater
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            cur = tmp / "LLMHub-linux-x64"
            cur.write_bytes(b"oud")
            cur.chmod(0o755)
            new = tmp / "LLMHub-linux-x64.new"
            new.write_bytes(b"nieuw")
            msg = updater._install_update_posix(new, cur)
            self.assertIn("klaargezet", msg)
            self.assertEqual(cur.read_bytes(), b"nieuw")
            self.assertTrue(os.access(cur, os.X_OK))
            self.assertEqual((tmp / "LLMHub-linux-x64.old").read_bytes(), b"oud")
            self.assertFalse(new.exists())


class PublisherTests(unittest.TestCase):
    def test_version_info_names_the_owner(self):
        sys.path.insert(0, str(ROOT))
        import make_version_info
        tekst = make_version_info.tekst("1.14.1")
        self.assertIn("StringStruct('CompanyName', 'cocomokotoko')", tekst)
        self.assertIn("filevers=(1, 14, 1, 0)", tekst)

    def test_installer_has_publisher_metadata(self):
        nsi = (ROOT / "installer.nsi").read_text(encoding="utf-8")
        self.assertIn('VIAddVersionKey "CompanyName" "cocomokotoko"', nsi)


class WorkflowTests(unittest.TestCase):
    def test_workflow_is_valid_yaml_with_all_systems(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML niet geinstalleerd")
        wf = yaml.safe_load((ROOT / ".github" / "workflows" / "build.yml")
                            .read_text(encoding="utf-8"))
        names = {i["name"] for i in wf["jobs"]["build"]["strategy"]["matrix"]["include"]}
        # macOS staat bewust in een eigen workflow: de release wacht er niet op
        self.assertEqual(names, {"windows", "linux"})
        self.assertEqual(wf["jobs"]["build"]["needs"], "check")
        mac = yaml.safe_load((ROOT / ".github" / "workflows" / "build-macos.yml")
                             .read_text(encoding="utf-8"))
        self.assertEqual(mac["jobs"]["build-macos"]["runs-on"], "macos-latest")
        self.assertEqual(mac[True]["workflow_run"]["workflows"], [wf["name"]])


if __name__ == "__main__":
    unittest.main()
