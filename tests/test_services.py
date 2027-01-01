"""Tests voor de extra connectoren (zonder netwerk; alles gemockt)."""

import base64
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import connectors  # noqa: E402
import services  # noqa: E402

class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = mock.patch.object(connectors, "CONFIG_PATH", Path(tmp.name) / "c.json")
        p.start()
        self.addCleanup(p.stop)
        services._TOKENS.clear()


class StorageTests(Base):
    def test_roundtrip_defaults_and_remove(self):
        self.assertFalse(services.is_connected("zoho"))
        services.set_service("zoho", {"org_id": "1", "client_id": "a",
                                      "client_secret": "b", "refresh_token": "c"})
        self.assertTrue(services.is_connected("zoho"))
        self.assertEqual(services.get_service("zoho")["dc"], "com")
        services.remove_service("zoho")
        self.assertFalse(services.is_connected("zoho"))

    def test_github_token_is_untouched(self):
        connectors.set_github_token("")  # leeg = verwijderen, geen netwerk
        services.set_service("proton", {"user": "u@x", "password": "p"})
        self.assertIn("proton", json.loads(connectors.CONFIG_PATH.read_text()))


class ZohoTests(Base):
    def setUp(self):
        super().setUp()
        services.set_service("zoho", {"dc": "eu", "org_id": "9", "client_id": "a",
                                      "client_secret": "b", "refresh_token": "c"})

    def fake(self, antwoorden):
        calls = []

        def _http(method, url, headers=None, form=None, payload=None):
            calls.append((method, url, headers, payload))
            for deel, antw in antwoorden.items():
                if deel in url:
                    return json.dumps(antw)
            raise AssertionError(url)
        return calls, mock.patch.object(services, "_http", _http)

    def test_list_uses_token_org_and_dc(self):
        calls, p = self.fake({"oauth/v2/token": {"access_token": "T", "expires_in": 3600},
                              "/tickets": {"data": [{"id": "5", "ticketNumber": "12",
                                                     "status": "Open", "subject": "Hoi"}]}})
        with p:
            uit = services.zd_list_tickets()
            services.zd_list_tickets()  # token uit cache
        self.assertIn("id 5 | #12 | Open | Hoi", uit)
        self.assertTrue(calls[0][1].startswith("https://accounts.zoho.eu/"))
        self.assertEqual(calls[1][2]["orgId"], "9")
        self.assertEqual(calls[1][2]["Authorization"], "Zoho-oauthtoken T")
        self.assertEqual(sum("oauth/v2/token" in c[1] for c in calls), 1)

    def test_comment_is_private_and_id_validated(self):
        calls, p = self.fake({"oauth/v2/token": {"access_token": "T"}, "/comments": {}})
        with p:
            services.zd_add_comment("77", "notitie")
            self.assertTrue(services.zd_add_comment("#12", "x").startswith("FOUT"))
        self.assertIs(calls[-1][3]["isPublic"], False)

    def test_bad_datacenter_rejected(self):
        services.set_service("zoho", {"dc": "evil.com/x", "org_id": "9",
                                      "client_id": "a", "client_secret": "b",
                                      "refresh_token": "c"})
        self.assertIn("Onbekend datacenter", services.zd_list_tickets())

    def test_not_connected_message(self):
        services.remove_service("zoho")
        self.assertIn("niet verbonden", services.zd_list_tickets())


class ZohoBrowserTests(Base):
    def run_flow(self, callback_query, antwoorden):
        import threading
        import urllib.parse
        import urllib.request
        urls = []

        def open_url(url):
            urls.append(url)
            q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
            uri = q["redirect_uri"][0]
            extra = callback_query(q["state"][0])
            threading.Thread(target=lambda: urllib.request.urlopen(
                uri + "?" + extra, timeout=10).read(), daemon=True).start()

        def _http(method, url, headers=None, form=None, payload=None):
            for deel, antw in antwoorden.items():
                if deel in url:
                    return json.dumps(antw)
            raise AssertionError(url)
        with mock.patch.object(services, "_http", _http):
            uit = services.zoho_connect(
                {"dc": "eu", "client_id": "cid", "client_secret": "sec"},
                open_url=open_url, port=0, timeout=10)
        return uit, urls

    def test_full_flow_saves_everything(self):
        uit, urls = self.run_flow(
            lambda st: f"code=abc&state={st}",
            {"oauth/v2/token": {"access_token": "A", "refresh_token": "R"},
             "/organizations": {"data": [{"id": 77, "companyName": "Acme"}]}})
        self.assertIn("Acme", uit)
        self.assertTrue(urls[0].startswith("https://accounts.zoho.eu/oauth/v2/auth?"))
        cfg = services.get_service("zoho")
        self.assertEqual((cfg["org_id"], cfg["refresh_token"], cfg["dc"]),
                         ("77", "R", "eu"))
        self.assertTrue(services.is_connected("zoho"))

    def test_wrong_state_and_denied_are_rejected(self):
        with self.assertRaises(RuntimeError):
            self.run_flow(lambda st: "code=abc&state=fout", {})
        with self.assertRaises(RuntimeError) as ctx:
            self.run_flow(lambda st: f"error=access_denied&state={st}", {})
        self.assertIn("geweigerd", str(ctx.exception))
        self.assertFalse(services.is_connected("zoho"))

    def test_needs_client_credentials_and_valid_dc(self):
        with self.assertRaises(RuntimeError):
            services.zoho_connect({"dc": "eu"}, open_url=lambda u: None)
        with self.assertRaises(RuntimeError):
            services.zoho_connect({"dc": "x.evil", "client_id": "a",
                                   "client_secret": "b"}, open_url=lambda u: None)


class GoogleTests(Base):
    def test_query_escaping_and_gmail_body(self):
        self.assertEqual(services._q("it's \\"), "it\\'s \\\\")
        data = base64.urlsafe_b64encode("Hallo wereld".encode()).decode().rstrip("=")
        payload = {"mimeType": "multipart/alternative", "parts": [
            {"mimeType": "text/html", "body": {"data": "x"}},
            {"mimeType": "text/plain", "body": {"data": data}}]}
        self.assertEqual(services._gmail_tekst(payload), "Hallo wereld")

    def test_drive_unreadable_type(self):
        services.set_service("google", {"client_id": "a", "client_secret": "b",
                                        "refresh_token": "c"})

        def _http(method, url, headers=None, form=None, payload=None):
            if "oauth2" in url:
                return json.dumps({"access_token": "T"})
            return json.dumps({"name": "x", "mimeType": "image/png"})
        with mock.patch.object(services, "_http", _http):
            self.assertIn("niet als tekst", services.drive_read_file("abc"))


class ToolWiringTests(unittest.TestCase):
    def test_all_tools_registered_in_agent_and_prompt(self):
        import agent
        for naam in services.TOOLS:
            self.assertIn(naam, agent.TOOLS_DOC)
            self.assertIn(naam, agent.SYSTEM_PROMPT)

    def test_bad_args_do_not_crash(self):
        import agent
        uit = agent.TOOLS_DOC["zd_get_ticket"](None, {"fout": 1})
        self.assertTrue(uit.startswith(("ERROR", "FOUT")))

    def test_proton_bad_uid(self):
        self.assertTrue(services.proton_read_mail("abc").startswith("FOUT"))


if __name__ == "__main__":
    unittest.main()
