"""Erkennt am Abruf, dass ein Portal uns sperrt, für alle Adapter.

Ein Portal kann mit einer Wicket-Fehlerseite sperren: HTTP 200,
`message_text` „Zu viele Zugriffe aus Ihrem Netzwerk, Zugriff temporär
gesperrt." Als Liste gelesen hieße sie „0 Treffer", als Detail „keine
Dokumente", beides still. Geprüft wurde das nur an drei Stellen in ALLRIS net,
und die Pool-Pässe fingen die Ausnahme je Fetch als Einzelfehler.

Wie es wirkt: `bewachen(session)` hängt an `session.send` (in
`scrape_vorlagen.make_session`, neben dem Zeitbudget) eine Prüfung der fertigen
Antwort, nach Gate-Hook und Redirects. Signale einer Sperre, alle mit Beleg:

- die Wicket-Sperrseite, nur bei HTML/XML bis 64 KiB (eine Sperrseite ist
  klein; in einem großen Dokument wäre der Satz Inhalt);
- HTTP 429 (make_session wiederholt weder 429 noch eine Antwort mit
  `Retry-After`; eine erschöpfte RetryError an 429 zählt ebenso);
- eine Gate-Seite (`gate.GateBlockiert` ist eine `PortalGesperrt`);
- `MAX_ABWEISUNGEN` Antworten 401/403 in Folge, bevor der Host je geliefert hat
  (danach `MAX_ABWEISUNGEN_NACH_ERFOLG`).

Riegel: Ein gesperrter Host bekommt in diesem Prozess keinen Abruf mehr, auch
nach `vergessen()` und von einer frischen Session; die Prüfung sitzt vor dem
Senden und vor Takt und robots.txt (äußerster Wrapper in `make_session`). So
fragt kein Worker, keine Retry-Schleife eines Adapters und keine zweite Kommune
auf demselben Host weiter an. Liefert ein Server `MAX_5XX` Mal in Folge auch
nach dem Retry nur 5xx, ist er bis zum nächsten `vergessen()` ausgesetzt
(`HostAusgesetzt`, keine Sperre, keine Pause); ein einzelnes kaputtes Dokument
reicht dafür nicht.

Abweisungen (401/403) zählen nur an der äußersten Antwort eines Abrufs (nicht je
Redirect-Hop) und nicht auf Dokument- und Bild-URLs. Hat der Host seit `vergessen()` schon geliefert, sind nicht
freigegebene Anlagen Alltag; dann braucht es `MAX_ABWEISUNGEN_NACH_ERFOLG` in
Folge.

Nicht dazu gehören „Zugriff verweigert" (ALLRIS classic, Konfiguration),
einzelne 403 und 200 mit null Zeilen.

Gegen das Schlucken merkt sich der Wächter den Befund je Host, bevor er wirft.
Die Jobs rufen `vergessen()` vor einer Kommune und `pruefen(stadt)` danach;
`pruefen` wirft dann dieselbe `PortalGesperrt`, die `portal_sperre.ist_sperre`
erkennt, sonst `HostAusgesetzt`. Endet ein Pass mit einem anderen Fehler, holt
`als_sperre(ex)` eine dabei geschluckte Sperre ein. Der Merker ist ein Modul-Global, kein thread-lokaler Wert: die
Fetch-Worker eines Passes laufen in eigenen Threads, geprüft wird nach dem Join.
"""
import re
import threading
from urllib.parse import urlsplit

import requests
from urllib3.exceptions import ResponseError  # http-konvention: nur der Ausnahme-Typ, kein Abruf

MAX_BYTES = 64 * 1024

# Verankert auf das Wicket-Element, nicht auf den bloßen Satz.
_SPERRE_RE = re.compile(r'class="message_text">\s*(Zu viele Zugriffe[^<]*)<')

# So viele 401/403 in Folge heißen „der Host weist uns ab": bevor er je
# geliefert hat, und danach (nicht freigegebene Anlagen sind Alltag).
MAX_ABWEISUNGEN = 3
MAX_ABWEISUNGEN_NACH_ERFOLG = 10
# So viele erschöpfte 5xx-Retries in Folge setzen den Host aus.
MAX_5XX = 3

_LOCK = threading.Lock()
_GESPERRT = {}     # host -> grund, für den ganzen Prozess (Riegel)
_GESEHEN = {}      # host -> grund, seit dem letzten `vergessen()` (für `pruefen`)
_AUSGESETZT = {}   # host -> grund (Server antwortet nicht), seit `vergessen()`
_ABWEISUNGEN = {}  # host -> 401/403 in Folge
_FOLGE_5XX = {}    # host -> erschöpfte 5xx-Retries in Folge
_ERFOLG = set()    # Hosts mit einer 2xx-Antwort seit `vergessen()`
_TIEFE = threading.local()   # Redirect-Hops laufen verschachtelt durch `send`


class PortalGesperrt(RuntimeError):
    """Das Portal sperrt uns. Kein Einzelfehler einer Sitzung oder Vorlage:
    die Schleifen je Sitzung reichen ihn durch, statt still zu kürzen.

    `host` ist der Host, der gesperrt hat (bei einer Weiterleitung das Ziel,
    nicht der Ausgangshost); `gemerkt` heißt, der Riegel kennt ihn schon."""

    def __init__(self, *args, host=None, gemerkt=False):
        super().__init__(*args)
        self.host = host
        self.gemerkt = gemerkt


class HostAusgesetzt(RuntimeError):
    """Der Server antwortete auch nach dem Retry nur mit 5xx. Keine Sperre
    (keine Pause), aber bis zum nächsten `vergessen()` geht kein Abruf mehr an
    ihn: ein überlasteter Rathaus-Server bekommt nicht noch jede Restanfrage."""


def befund_text(text: str):
    """Grund der Sperre aus einem Seitentext, sonst None."""
    m = _SPERRE_RE.search(text or "")
    return m.group(1).strip() if m else None


def befund(resp):
    """Grund der Sperre aus einer Antwort, sonst None: HTTP 429 oder die
    Sperrseite. Dekodiert nur kleine HTML-/XML-Antworten; PDFs und große Seiten
    bleiben unberührt."""
    if resp.status_code == 429:
        return "HTTP 429"
    typ = (resp.headers.get("content-type") or "").lower()
    if "html" not in typ and "xml" not in typ:
        return None
    if len(resp.content or b"") > MAX_BYTES:
        return None
    return befund_text(resp.text)


def befund_retry(ex):
    """Grund der Sperre aus einer RetryError, wenn der Retry an 429 erschöpft
    ist, sonst None. 5xx bleibt ein gewöhnlicher Netzfehler."""
    grund = getattr(ex.args[0], "reason", None) if ex.args else None
    if isinstance(grund, ResponseError) and "429" in str(grund):
        return f"HTTP 429 nach erschöpftem Retry ({grund})"
    return None


def merken(host: str, grund: str) -> None:
    with _LOCK:
        _GESPERRT[host] = grund
        _GESEHEN[host] = grund


def gesperrt(host: str):
    """Grund, wenn der Host in diesem Prozess gesperrt ist, sonst None."""
    with _LOCK:
        return _GESPERRT.get(host)


def vergessen() -> None:
    """Vor jeder Kommune: Merker für `pruefen` und Zähler leeren. Der Riegel
    gesperrter Hosts bleibt."""
    with _LOCK:
        _GESEHEN.clear()
        _AUSGESETZT.clear()
        _ABWEISUNGEN.clear()
        _FOLGE_5XX.clear()
        _ERFOLG.clear()


def zuruecksetzen() -> None:
    """Alles leeren, auch den Riegel (Tests)."""
    vergessen()
    with _LOCK:
        _GESPERRT.clear()


def _gemerkte_sperre(stadt: str = ""):
    with _LOCK:
        gesehen = next(iter(_GESEHEN.items()), None)
    if gesehen:
        host, grund = gesehen
        return PortalGesperrt(f"[{stadt or host}] Portal sperrt ({host}): {grund}")
    return None


def pruefen(stadt: str = "") -> None:
    """Wirft `PortalGesperrt`, wenn seit `vergessen()` eine Sperre gesehen wurde,
    sonst `HostAusgesetzt`, wenn ein Server nur 5xx lieferte; auch wenn der
    Adapter die Ausnahme selbst geschluckt hat."""
    sperre = _gemerkte_sperre(stadt)
    if sperre:
        raise sperre
    with _LOCK:
        ausgesetzt = next(iter(_AUSGESETZT.items()), None)
    if ausgesetzt:
        host, grund = ausgesetzt
        raise HostAusgesetzt(f"[{stadt or host}] Server antwortet nicht ({host}): {grund}")


def als_sperre(ex, stadt: str = ""):
    """`ex`, wenn es schon eine Sperre ist oder keine gemerkt wurde; sonst die
    seit `vergessen()` gemerkte Sperre. Für den `except`-Zweig der Jobs: ein
    Adapter, der die Sperre schluckt und dann an etwas anderem scheitert, soll
    die Kommune trotzdem pausieren."""
    if isinstance(ex, PortalGesperrt):
        return ex
    return _gemerkte_sperre(stadt) or ex


# Dokumente und Bilder: ein 403 dort ist eine nicht freigegebene Anlage oder ein
# Hotlink-Schutz, keine Abweisung des Bots.
_DOKUMENT = re.compile(
    r"\.(pdf|jpe?g|png|gif|webp|tiff?|docx?|xlsx?|zip)$"   # Datei-Endung
    r"|/getfile\.|/do027|/attachment|/download"            # SessionNet, ALLRIS, ALLRIS net
    r"|document_type_id=",                                  # more! rubin
    re.I)


def _zaehlen(host: str, status: int, url: str = ""):
    """Wertet eine äußerste Antwort: Grund einer Sperre durch 401/403 in Folge,
    sonst None. 2xx merkt den Erfolg; jede Antwort unter 500 setzt die 5xx-Folge
    zurück, jede außer 401/403 die Abweisungsfolge."""
    with _LOCK:
        if status < 500:
            _FOLGE_5XX.pop(host, None)
        if 200 <= status < 300:
            _ERFOLG.add(host)
        if status not in (401, 403):
            _ABWEISUNGEN.pop(host, None)
            return None
        teile = urlsplit(url)
        if _DOKUMENT.search((teile.path or "") + ("?" + teile.query if teile.query else "")):
            return None
        n = _ABWEISUNGEN[host] = _ABWEISUNGEN.get(host, 0) + 1
        grenze = MAX_ABWEISUNGEN_NACH_ERFOLG if host in _ERFOLG else MAX_ABWEISUNGEN
    return f"{n}× HTTP {status} in Folge" if n >= grenze else None


def _fehlschlag_5xx(host: str, grund: str) -> None:
    with _LOCK:
        n = _FOLGE_5XX[host] = _FOLGE_5XX.get(host, 0) + 1
        if n >= MAX_5XX:
            _AUSGESETZT[host] = f"{n}× 5xx in Folge, auch nach Retry ({grund})"


def bewachen(session):
    """Hängt Riegel und Sperrprüfung an jeden Abruf dieser Session."""
    senden = session.send

    def send(request, **kw):
        host = urlsplit(getattr(request, "url", "") or "").hostname or "?"
        with _LOCK:
            schon = _GESPERRT.get(host)
            if schon:
                _GESEHEN.setdefault(host, schon)
            aus = _AUSGESETZT.get(host)
        # Riegel: kein weiterer Abruf an einen Host, der sperrt oder nicht antwortet.
        if schon:
            raise PortalGesperrt(f"[{host}] Portal sperrt, kein weiterer Abruf: {schon}",
                                 host=host, gemerkt=True)
        if aus:
            raise HostAusgesetzt(f"[{host}] Server antwortet nicht, kein weiterer Abruf: {aus}")
        tiefe = getattr(_TIEFE, "n", 0)
        _TIEFE.n = tiefe + 1
        try:
            resp = senden(request, **kw)
        except PortalGesperrt as ex:
            # Gate-Seite (`gate.GateBlockiert` aus dem Response-Hook) oder eine
            # Sperre an einem Redirect-Ziel: gemerkt wird der Host, der gesperrt
            # hat, nicht der Ausgangshost.
            if not ex.gemerkt:
                merken(ex.host or host, str(ex))
                ex.gemerkt = True
            raise
        except requests.exceptions.RetryError as ex:
            grund = befund_retry(ex)
            if grund:
                merken(host, grund)
                raise PortalGesperrt(f"[{host}] Portal sperrt: {grund}",
                                     host=host, gemerkt=True) from ex
            if tiefe == 0:
                _fehlschlag_5xx(host, str(ex)[:120])
            raise
        finally:
            _TIEFE.n = tiefe
        grund = befund(resp)
        if not grund and tiefe == 0:
            grund = _zaehlen(host, resp.status_code, getattr(request, "url", "") or "")
            if resp.status_code >= 500:
                _fehlschlag_5xx(host, f"HTTP {resp.status_code}")
        if grund:
            merken(host, grund)
            raise PortalGesperrt(f"[{host}] Portal sperrt: {grund}", host=host, gemerkt=True)
        return resp

    session.send = send
    return session
