"""Extra connectoren: Zoho Desk, Google (Drive + Gmail) en Proton Mail.

Net als GitHub (connectors.py) draaien ze alleen lokaal: de gegevens staan
in ~/.llm_hub/connectors.json en worden alleen naar de dienst zelf gestuurd.
Alleen standaardbibliotheek, dus hetzelfde op Windows, macOS en Linux.

- Zoho Desk: REST-API met OAuth (refresh-token). Tickets lezen/zoeken en een
  PRIVE-opmerking plaatsen (nooit een openbaar antwoord naar een klant).
- Google: OAuth (refresh-token) met alleen-lezen rechten voor Drive en Gmail.
- Proton Mail: Proton heeft geen open API; de koppeling loopt via de
  officiele Proton Mail Bridge op deze pc (IMAP op 127.0.0.1), alleen lezen.
"""

import base64
import email
import email.header
import email.policy
import http.server
import imaplib
import json
import re
import secrets
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request

import connectors

USER_AGENT = "Mozilla/5.0 (LLM-Hub connector)"
MAX_TEKST = 8000
ZOHO_DCS = ("com", "eu", "in", "com.au", "jp", "ca", "sa")
LOOPBACK = ("127.0.0.1", "localhost", "::1")

# veld: (sleutel, label, geheim, standaardwaarde)
SERVICES = {
    "zoho": {
        "titel": "Zoho Desk",
        "help": ("Koppel met een klik: de app opent Zoho in je browser en jij "
                 "geeft daar toestemming. Eenmalig heb je een client-ID en "
                 "client-secret nodig uit de Zoho API Console."),
        "velden": [
            ("dc", "Datacenter (com, eu, in, com.au, jp, ca, sa)", False, "com"),
            ("org_id", "Organisatie-ID", False, ""),
            ("client_id", "Client-ID", False, ""),
            ("client_secret", "Client-secret", True, ""),
            ("refresh_token", "Refresh-token", True, ""),
        ],
    },
    "google": {
        "titel": "Google (Drive en Gmail)",
        "help": ("Maak in Google Cloud Console een OAuth-client (type Desktop) "
                 "met de scopes drive.readonly en gmail.readonly, en haal er "
                 "een refresh-token voor op (bijvoorbeeld via de OAuth "
                 "Playground). Alleen lezen; er wordt niets verstuurd of "
                 "verwijderd."),
        "velden": [
            ("client_id", "Client-ID", False, ""),
            ("client_secret", "Client-secret", True, ""),
            ("refresh_token", "Refresh-token", True, ""),
        ],
    },
    "proton": {
        "titel": "Proton Mail (via Bridge)",
        "help": ("Installeer Proton Mail Bridge (betaald Proton-abonnement) en "
                 "log daar in. Gebruik hier het e-mailadres en het "
                 "Bridge-wachtwoord uit Bridge (niet je Proton-wachtwoord). "
                 "Alleen lezen."),
        "velden": [
            ("host", "Bridge-adres", False, "127.0.0.1"),
            ("port", "Bridge IMAP-poort", False, "1143"),
            ("user", "E-mailadres", False, ""),
            ("password", "Bridge-wachtwoord", True, ""),
        ],
    },
}


# ---------------------------------------------------------------- opslag

def get_service(naam: str) -> dict:
    return dict(connectors._load_config().get(naam) or {})


def is_connected(naam: str) -> bool:
    cfg = get_service(naam)
    return all(cfg.get(k) for k, _l, _g, d in SERVICES[naam]["velden"] if not d)


def set_service(naam: str, waarden: dict) -> None:
    """Sla de ingevulde velden lokaal op (lege velden krijgen de standaard)."""
    cfg = connectors._load_config()
    nieuw = {}
    for sleutel, _label, _geheim, standaard in SERVICES[naam]["velden"]:
        w = (waarden.get(sleutel) or "").strip() or standaard
        nieuw[sleutel] = w
    cfg[naam] = nieuw
    connectors._save_config(cfg)
    _TOKENS.pop(naam, None)
    _beperk_rechten()


def remove_service(naam: str) -> None:
    cfg = connectors._load_config()
    cfg.pop(naam, None)
    connectors._save_config(cfg)
    _TOKENS.pop(naam, None)


def _beperk_rechten() -> None:
    """Bestand met geheimen alleen voor de gebruiker leesbaar (waar dat kan)."""
    try:
        connectors.CONFIG_PATH.chmod(0o600)
    except Exception:
        pass  # Windows kent dit niet echt; geen probleem


def _need(naam: str) -> dict:
    cfg = get_service(naam)
    if not is_connected(naam):
        raise RuntimeError(f"{SERVICES[naam]['titel']} is niet verbonden - "
                           "stel het in via Verbindingen > Alle verbindingen.")
    return cfg


# ---------------------------------------------------------------- http

def _http(method, url, headers=None, form=None, payload=None):
    body = None
    h = {"User-Agent": USER_AGENT}
    h.update(headers or {})
    if form is not None:
        body = urllib.parse.urlencode(form).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
    elif payload is not None:
        body = json.dumps(payload).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        raise RuntimeError(f"HTTP {exc.code}: {detail}") from None


def _json(*a, **kw):
    tekst = _http(*a, **kw)
    return json.loads(tekst) if tekst.strip() else {}


_TOKENS = {}  # naam -> (access_token, verloopt_op)


def _access_token(naam: str, token_url: str, cfg: dict) -> str:
    tok = _TOKENS.get(naam)
    if tok and tok[1] > time.time() + 60:
        return tok[0]
    data = _json("POST", token_url, form={
        "grant_type": "refresh_token", "client_id": cfg["client_id"],
        "client_secret": cfg["client_secret"],
        "refresh_token": cfg["refresh_token"]})
    if "access_token" not in data:
        raise RuntimeError(f"Geen toegangstoken gekregen: "
                           f"{data.get('error', 'onbekende fout')}")
    _TOKENS[naam] = (data["access_token"], time.time() + int(data.get("expires_in", 3600)))
    return data["access_token"]


def _kort(tekst: str) -> str:
    tekst = tekst or ""
    return tekst[:MAX_TEKST] + ("\n...(ingekort)" if len(tekst) > MAX_TEKST else "")


def _veilig(fn):
    """Fouten worden een leesbare tekst voor de AI in plaats van een crash."""
    def wrapped(*a, **kw):
        try:
            return fn(*a, **kw)
        except Exception as exc:
            return f"FOUT: {exc}"
    wrapped.__name__ = fn.__name__
    wrapped.__doc__ = fn.__doc__
    return wrapped


# ---------------------------------------------------------------- Zoho Desk

def _zoho(pad: str, method="GET", payload=None):
    cfg = _need("zoho")
    dc = cfg.get("dc", "com")
    if dc not in ZOHO_DCS:
        raise RuntimeError(f"Onbekend datacenter '{dc}' (kies uit {', '.join(ZOHO_DCS)}).")
    token = _access_token("zoho", f"https://accounts.zoho.{dc}/oauth/v2/token", cfg)
    return _json(method, f"https://desk.zoho.{dc}/api/v1{pad}",
                 headers={"Authorization": f"Zoho-oauthtoken {token}",
                          "orgId": cfg["org_id"]}, payload=payload)


def _ticket_id(ticket_id) -> str:
    t = str(ticket_id).strip()
    if not t.isdigit():
        raise ValueError("ticket_id moet het lange numerieke ID zijn "
                         "(uit zd_list_tickets), niet het ticketnummer met #.")
    return t


def _ticket_regel(t: dict) -> str:
    return (f"id {t.get('id')} | #{t.get('ticketNumber')} | {t.get('status')} | "
            f"{(t.get('subject') or '')[:80]}")


@_veilig
def zd_list_tickets() -> str:
    """Nieuwste Zoho Desk-tickets (max 15)."""
    data = _zoho("/tickets?limit=15&sortBy=-createdTime")
    return "\n".join(_ticket_regel(t) for t in data.get("data", [])) or "(geen tickets)"


@_veilig
def zd_search_tickets(text: str) -> str:
    """Zoek tickets op tekst (max 15)."""
    data = _zoho("/tickets/search?limit=15&searchStr=" + urllib.parse.quote(str(text)))
    return "\n".join(_ticket_regel(t) for t in data.get("data", [])) or "(niets gevonden)"


@_veilig
def zd_get_ticket(ticket_id: str) -> str:
    """Een ticket met de laatste conversatie."""
    tid = _ticket_id(ticket_id)
    t = _zoho(f"/tickets/{tid}")
    regels = [_ticket_regel(t), f"Van: {(t.get('email') or '')}",
              f"Omschrijving: {re.sub(r'<[^>]+>', ' ', t.get('description') or '')[:1500]}"]
    try:
        draden = _zoho(f"/tickets/{tid}/threads?limit=5").get("data", [])
        for d in draden:
            regels.append(f"- {d.get('direction')} {d.get('createdTime')}: "
                          f"{(d.get('summary') or '')[:300]}")
    except Exception as exc:
        regels.append(f"(conversatie niet opgehaald: {exc})")
    return _kort("\n".join(regels))


@_veilig
def zd_add_comment(ticket_id: str, text: str) -> str:
    """Plaats een PRIVE-opmerking op een ticket (niet zichtbaar voor de klant)."""
    tid = _ticket_id(ticket_id)
    if not str(text).strip():
        return "FOUT: lege opmerking."
    _zoho(f"/tickets/{tid}/comments", "POST",
          {"content": str(text), "isPublic": False})
    return f"Prive-opmerking geplaatst op ticket {tid}."


ZOHO_SCOPES = "Desk.tickets.ALL,Desk.basic.READ,Desk.search.READ"
ZOHO_REDIRECT_PORT = 8765  # vast, zodat de redirect-URI in Zoho te registreren is


def zoho_redirect_uri(port: int = ZOHO_REDIRECT_PORT) -> str:
    return f"http://127.0.0.1:{port}/callback"


def zoho_console_url(dc: str = "com") -> str:
    if dc not in ZOHO_DCS:
        dc = "com"
    return f"https://api-console.zoho.{dc}/"


def zoho_auth_url(dc, client_id, redirect_uri, state) -> str:
    if dc not in ZOHO_DCS:
        raise RuntimeError(f"Onbekend datacenter '{dc}'.")
    q = urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id,
        "scope": ZOHO_SCOPES, "redirect_uri": redirect_uri,
        "access_type": "offline", "prompt": "consent", "state": state})
    return f"https://accounts.zoho.{dc}/oauth/v2/auth?{q}"


def _wait_for_code(port: int, state: str, timeout: float, on_ready):
    """Luister even op 127.0.0.1 tot de browser terugkomt met ?code=..."""
    uitkomst = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if urllib.parse.urlparse(self.path).path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            if q.get("state", [""])[0] != state:
                uitkomst["fout"] = "Onjuiste terugkeer (state komt niet overeen)."
            elif "error" in q:
                uitkomst["fout"] = f"Toestemming geweigerd ({q['error'][0]})."
            elif "code" in q:
                uitkomst["code"] = q["code"][0]
            else:
                uitkomst["fout"] = "Geen code ontvangen."
            tekst = ("Klaar - je kunt dit tabblad sluiten en teruggaan naar LLM Hub."
                     if "code" in uitkomst else "Koppelen mislukt: "
                     + uitkomst.get("fout", ""))
            body = f"<!doctype html><meta charset=utf-8><title>LLM Hub</title><p>{tekst}</p>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body.encode("utf-8"))

        def log_message(self, *a):
            pass

    try:
        server = http.server.HTTPServer(("127.0.0.1", port), Handler)
    except OSError as exc:
        raise RuntimeError(f"Poort {port} is bezet ({exc}). Sluit het programma "
                           "dat hem gebruikt en probeer opnieuw.") from None
    with server:
        server.timeout = 0.5
        echte_poort = server.server_address[1]
        on_ready(echte_poort)
        eind = time.time() + timeout
        while not uitkomst and time.time() < eind:
            server.handle_request()
    if "fout" in uitkomst:
        raise RuntimeError(uitkomst["fout"])
    if "code" not in uitkomst:
        raise RuntimeError("Geen reactie van de browser (tijd verstreken).")
    return uitkomst["code"], echte_poort


def zoho_connect(waarden: dict, open_url=None, port: int = ZOHO_REDIRECT_PORT,
                 timeout: float = 240) -> str:
    """Koppel Zoho Desk via de browser (OAuth). Sla het resultaat lokaal op.

    Nodig: datacenter, client-ID en client-secret van een 'Server-based
    Application' in de Zoho API Console met redirect-URI
    http://127.0.0.1:8765/callback. Refresh-token en organisatie-ID worden
    automatisch opgehaald.
    """
    if open_url is None:
        import webbrowser
        open_url = webbrowser.open
    dc = (waarden.get("dc") or "com").strip()
    cid = (waarden.get("client_id") or "").strip()
    secret = (waarden.get("client_secret") or "").strip()
    if dc not in ZOHO_DCS:
        raise RuntimeError(f"Onbekend datacenter '{dc}'.")
    if not cid or not secret:
        raise RuntimeError("Vul eerst client-ID en client-secret in "
                           "(uit de Zoho API Console).")
    state = secrets.token_urlsafe(16)

    def klaar(echte_poort):
        open_url(zoho_auth_url(dc, cid, zoho_redirect_uri(echte_poort), state))

    code, echte_poort = _wait_for_code(port, state, timeout, klaar)
    data = _json("POST", f"https://accounts.zoho.{dc}/oauth/v2/token", form={
        "grant_type": "authorization_code", "code": code, "client_id": cid,
        "client_secret": secret, "redirect_uri": zoho_redirect_uri(echte_poort)})
    if "refresh_token" not in data:
        raise RuntimeError("Zoho gaf geen refresh-token terug: "
                           f"{data.get('error', 'onbekende fout')}.")
    orgs = _json("GET", f"https://desk.zoho.{dc}/api/v1/organizations",
                 headers={"Authorization": f"Zoho-oauthtoken {data['access_token']}"})
    lijst = orgs.get("data") or []
    if not lijst:
        raise RuntimeError("Gekoppeld, maar geen Zoho Desk-organisatie gevonden.")
    set_service("zoho", {"dc": dc, "org_id": str(lijst[0]["id"]),
                         "client_id": cid, "client_secret": secret,
                         "refresh_token": data["refresh_token"]})
    return (f"Zoho Desk gekoppeld aan organisatie "
            f"{lijst[0].get('companyName') or lijst[0]['id']}.")


# ---------------------------------------------------------------- Google

def _google(url: str, raw=False):
    cfg = _need("google")
    token = _access_token("google", "https://oauth2.googleapis.com/token", cfg)
    hdr = {"Authorization": f"Bearer {token}"}
    return _http("GET", url, headers=hdr) if raw else _json("GET", url, headers=hdr)


def _q(tekst: str) -> str:
    return str(tekst).replace("\\", "\\\\").replace("'", "\\'")


def _drive_lijst(q: str = "") -> str:
    params = {"pageSize": "15", "orderBy": "modifiedTime desc",
              "fields": "files(id,name,mimeType,modifiedTime)"}
    if q:
        params["q"] = q
    data = _google("https://www.googleapis.com/drive/v3/files?"
                   + urllib.parse.urlencode(params))
    regels = [f"{f['id']} | {f['name']} | {f['mimeType'].split('.')[-1]} | "
              f"{f.get('modifiedTime', '')[:10]}" for f in data.get("files", [])]
    return "\n".join(regels) or "(geen bestanden)"


@_veilig
def drive_list_files() -> str:
    """Laatst gewijzigde Drive-bestanden (max 15)."""
    return _drive_lijst("trashed = false")


@_veilig
def drive_search(text: str) -> str:
    """Zoek in Drive op naam of inhoud (max 15)."""
    return _drive_lijst(f"fullText contains '{_q(text)}' and trashed = false")


@_veilig
def drive_read_file(file_id: str) -> str:
    """Tekst van een Drive-bestand (Docs, Sheets als CSV, tekstbestanden)."""
    fid = urllib.parse.quote(str(file_id).strip(), safe="")
    meta = _google(f"https://www.googleapis.com/drive/v3/files/{fid}?fields=name,mimeType")
    mime = meta.get("mimeType", "")
    basis = f"https://www.googleapis.com/drive/v3/files/{fid}"
    if mime == "application/vnd.google-apps.document":
        tekst = _google(basis + "/export?mimeType=text/plain", raw=True)
    elif mime == "application/vnd.google-apps.spreadsheet":
        tekst = _google(basis + "/export?mimeType=text/csv", raw=True)
    elif mime.startswith("text/") or mime in ("application/json",):
        tekst = _google(basis + "?alt=media", raw=True)
    else:
        return f"Dit bestandstype ({mime}) kan ik niet als tekst lezen."
    return _kort(tekst)


def _koppen(msg: dict) -> str:
    h = {x["name"].lower(): x["value"] for x in msg.get("payload", {}).get("headers", [])}
    return (f"{msg['id']} | {h.get('date', '')[:25]} | {h.get('from', '')[:40]} | "
            f"{h.get('subject', '')[:70]}")


def _gmail_lijst(q: str) -> str:
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=10"
    if q:
        url += "&q=" + urllib.parse.quote(q)
    ids = [m["id"] for m in _google(url).get("messages", [])]
    regels = []
    for i in ids:
        m = _google(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{i}"
                    "?format=metadata&metadataHeaders=From&metadataHeaders=Subject"
                    "&metadataHeaders=Date")
        regels.append(_koppen(m))
    return "\n".join(regels) or "(geen berichten)"


@_veilig
def gmail_list_mail() -> str:
    """Laatste Gmail-berichten in de inbox (max 10)."""
    return _gmail_lijst("in:inbox")


@_veilig
def gmail_search_mail(text: str) -> str:
    """Zoek in Gmail (zelfde syntaxis als de Gmail-zoekbalk, max 10)."""
    return _gmail_lijst(str(text))


def _gmail_tekst(deel: dict) -> str:
    if deel.get("mimeType") == "text/plain" and deel.get("body", {}).get("data"):
        return base64.urlsafe_b64decode(deel["body"]["data"] + "==").decode(
            "utf-8", errors="replace")
    for sub in deel.get("parts", []) or []:
        t = _gmail_tekst(sub)
        if t:
            return t
    return ""


@_veilig
def gmail_read_mail(message_id: str) -> str:
    """Lees een Gmail-bericht (tekstdeel, max 8000 tekens)."""
    mid = urllib.parse.quote(str(message_id).strip(), safe="")
    m = _google(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}?format=full")
    return _kort(_koppen(m) + "\n\n" + _gmail_tekst(m.get("payload", {})))


# ---------------------------------------------------------------- Proton

def _proton_open():
    cfg = _need("proton")
    host = cfg.get("host") or "127.0.0.1"
    port = int(cfg.get("port") or 1143)
    ctx = ssl.create_default_context()
    if host in LOOPBACK:
        # Bridge gebruikt een zelfgemaakt certificaat op deze pc zelf
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    imap = imaplib.IMAP4(host, port, timeout=30)
    imap.starttls(ssl_context=ctx)
    imap.login(cfg["user"], cfg["password"])
    imap.select("INBOX", readonly=True)
    return imap


def _hdr(waarde) -> str:
    try:
        return str(email.header.make_header(email.header.decode_header(str(waarde or ""))))
    except Exception:
        return str(waarde or "")


def _proton_regels(imap, uids) -> str:
    regels = []
    for uid in uids:
        typ, data = imap.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
        if typ != "OK" or not data or not isinstance(data[0], tuple):
            continue
        m = email.message_from_bytes(data[0][1], policy=email.policy.default)
        regels.append(f"{uid.decode()} | {_hdr(m['date'])[:25]} | "
                      f"{_hdr(m['from'])[:40]} | {_hdr(m['subject'])[:70]}")
    return "\n".join(regels) or "(geen berichten)"


@_veilig
def proton_list_mail() -> str:
    """Laatste Proton Mail-berichten in de inbox (max 10)."""
    imap = _proton_open()
    try:
        typ, data = imap.uid("SEARCH", None, "ALL")
        uids = data[0].split()[-10:][::-1]
        return _proton_regels(imap, uids)
    finally:
        imap.logout()


@_veilig
def proton_search_mail(text: str) -> str:
    """Zoek Proton Mail-berichten op tekst (max 10)."""
    imap = _proton_open()
    try:
        typ, data = imap.uid("SEARCH", "CHARSET", "UTF-8", "TEXT",
                             str(text).encode("utf-8"))
        uids = data[0].split()[-10:][::-1]
        return _proton_regels(imap, uids)
    finally:
        imap.logout()


@_veilig
def proton_read_mail(uid: str) -> str:
    """Lees een Proton Mail-bericht (tekstdeel, max 8000 tekens)."""
    u = str(uid).strip()
    if not u.isdigit():
        return "FOUT: uid moet een getal zijn (uit proton_list_mail)."
    imap = _proton_open()
    try:
        typ, data = imap.uid("FETCH", u.encode(), "(BODY.PEEK[])")
        if typ != "OK" or not data or not isinstance(data[0], tuple):
            return "FOUT: bericht niet gevonden."
        m = email.message_from_bytes(data[0][1], policy=email.policy.default)
        deel = m.get_body(preferencelist=("plain", "html"))
        tekst = deel.get_content() if deel else ""
        if deel is not None and deel.get_content_type() == "text/html":
            tekst = re.sub(r"<[^>]+>", " ", tekst)
        kop = f"{_hdr(m['date'])} | {_hdr(m['from'])} | {_hdr(m['subject'])}"
        return _kort(kop + "\n\n" + tekst)
    finally:
        imap.logout()


# ---------------------------------------------------------------- status

def test(naam: str) -> str:
    """Controleer de verbinding met een lichte, alleen-lezen aanroep."""
    if not is_connected(naam):
        return f"{SERVICES[naam]['titel']}: niet verbonden."
    try:
        if naam == "zoho":
            _zoho("/tickets?limit=1")
        elif naam == "google":
            _google("https://www.googleapis.com/drive/v3/about?fields=user")
        else:
            _proton_open().logout()
    except Exception as exc:
        return f"{SERVICES[naam]['titel']}: opgeslagen, maar test mislukte ({exc})."
    return f"{SERVICES[naam]['titel']}: verbonden."


def status(naam: str) -> str:
    return (f"{SERVICES[naam]['titel']}: ingesteld"
            if is_connected(naam) else f"{SERVICES[naam]['titel']}: niet verbonden")


TOOLS = {f.__name__: f for f in (
    zd_list_tickets, zd_search_tickets, zd_get_ticket, zd_add_comment,
    drive_list_files, drive_search, drive_read_file,
    gmail_list_mail, gmail_search_mail, gmail_read_mail,
    proton_list_mail, proton_search_mail, proton_read_mail)}
