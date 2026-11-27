#!/usr/bin/env python3
"""Geteilte Abruf-Infrastruktur und Parser für alle Adapter.

- make_session(): die eine HTTP-Session aller Adapter. Sie trägt den ehrlichen
  User-Agent, prüft vor jedem Abruf die robots.txt des Hosts (robots_txt),
  hält den Takt je Host (takt, Crawl-delay), erkennt Gate-Seiten und wirft
  (gate), erkennt Portal-Sperren (portal_block) und beachtet das Zeitbudget
  einer Kommune im Stundenlauf (zeitbudget).
- sanitize(), biggest_cdata(): kleine Helfer der Adapter und von s3util.
- extract_documents()/parse_beratungsfolge(): Parser für ALLRIS-Detailseiten
  (vo020), genutzt von den ALLRIS-Adaptern und SessionNet.

Nur lokale Libraries: requests + BeautifulSoup. Keine externen Dienste.
"""

import os
import re
import sys
from urllib.parse import urlparse

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry  # http-konvention: Retry-Konfiguration der bewachten Session
from bs4 import BeautifulSoup

import gate
import zwischenzertifikate
import zeitbudget
import portal_block
import takt
import robots_txt
from store import DB_PATH  # noqa: F401 - re-export für Importeure (scrape_incremental)

# Ehrlicher User-Agent, derselbe, mit dem robots_txt die robots.txt liest.
UA = robots_txt.USER_AGENT


# Host (RIS-Domain) -> (slug, Stadt) für den Gate-Alarm. Erkennt die
# Kommune anhand der URL, an der ein nicht lösbares Gate auftaucht.
#
# Wird aus den Adapter-Registries ABGELEITET statt handgepflegt: eine
# handgepflegte Liste bliebe beim Ausbau stehen, und ein Gate-Alarm für einen
# neuen Host meldete "Unbekannte Kommune".
# Der Import ist lazy, weil die Adapter ihrerseits make_session/sanitize aus
# diesem Modul importieren (Zyklus beim Modul-Import).
_HOST_TO_CITY_CACHE = None

def _build_host_to_city():
    import adapter_session, adapter_oparl, adapter_allris, adapter_regisafe
    import adapter_gremieninfo, adapter_allrisnet
    out = {}
    for reg in (adapter_oparl.CITIES, adapter_session.CITIES,
                adapter_allris.CITIES, adapter_regisafe.CITIES,
                adapter_gremieninfo.CITIES, adapter_allrisnet.CITIES):
        for slug, cfg in reg.items():
            host = urlparse(cfg.get("base") or "").netloc.lower()
            if not host:
                continue
            if host in out:
                # Mehrere Mandanten auf EINEM Host: der zuerst
                # registrierte (die Samtgemeinde) gewinnt, Stadt wird als Sammel-
                # bezeichnung markiert. Eine URL allein verrät den Mandanten nicht
                # zuverlässig (Pfad-Präfix ist optional).
                s, stadt = out[host]
                if not stadt.endswith("u.a."):
                    out[host] = (s, f"{stadt} u.a.")
                continue
            out[host] = (slug, cfg.get("stadt") or slug)
    # Längste Hosts zuerst: ein spezifischer Host darf nie von einem kürzeren,
    # der zufällig Substring ist, verdeckt werden.
    return sorted(out.items(), key=lambda kv: len(kv[0]), reverse=True)


def _city_for_url(url: str):
    global _HOST_TO_CITY_CACHE
    if _HOST_TO_CITY_CACHE is None:
        _HOST_TO_CITY_CACHE = _build_host_to_city()
    low = (url or "").lower()
    for host, city in _HOST_TO_CITY_CACHE:
        if host in low:
            return city
    return ("unbekannt", "Unbekannte Kommune")


def _captcha_alert(url, kind):
    """Alarm-Callback des Gate-Hooks: eine Gate-Seite blockiert den Abruf,
    die Aktualisierung dieser Kommune ging schief, und es geht eine Mail raus
    (mit Grace, s. notify_captcha)."""
    try:
        import notify_captcha
        slug, stadt = _city_for_url(url)
        notify_captcha.alert_captcha(slug, stadt, url, kind)
    except Exception as ex:
        print(f"[gate] Captcha-Alarm fehlgeschlagen: {ex!r}", flush=True)


class _HoeflicherRetry(Retry):
    """Retry für 5xx mit mindestens 1 s Pause vor jedem Versuch (der Retry wartet
    vor dem ersten sonst gar nicht, am Takt vorbei). Nie wiederholt werden 429
    und jede Antwort mit `Retry-After`: der Server hat gesagt, wann wir
    wiederkommen dürfen, und das ist nicht jetzt (ohne diese Regel wiederholte
    der Retry 429/503 mit `Retry-After` auch außerhalb der forcelist)."""

    def is_retry(self, method, status_code, has_retry_after=False):
        if status_code == 429 or has_retry_after:
            return False
        return super().is_retry(method, status_code, has_retry_after)

    def get_backoff_time(self):
        return max(1.0, super().get_backoff_time())


def make_session(captcha_alarm=True):
    s = requests.Session()  # http-konvention: make_session, die bewachte Session
    s.headers.update({"User-Agent": UA})
    # certifi plus Zwischenstellen, die ein Portal nicht mitschickt.
    s.verify = zwischenzertifikate.ca_bundle()
    # 429 wird nicht wiederholt: „zu viele Anfragen" heißt aufhören, nicht noch
    # einmal fragen (portal_block sperrt den Host). 5xx bekommt zwei Versuche mehr.
    retry = _HoeflicherRetry(total=2, backoff_factor=0.6,
                  status_forcelist=[500, 502, 503, 504],
                  allowed_methods=["GET"])
    s.mount("https://", HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=20))
    # Zentrale Gate-Erkennung für ALLE Adapter: eine Gate-Seite wird nicht
    # gelöst, sondern gemeldet, und der Abruf wirft `gate.GateBlockiert`.
    # `captcha_alarm=False` für Läufe, die ein Gate selbst melden (Nachlesen der
    # Beratungsfolge): der Grace-Streak gehört dem Stundenlauf.
    gate.install_gate_handling(s, alert=_captcha_alert if captcha_alarm else None)
    # Wrapper um `session.send`; der zuletzt installierte läuft zuerst. Von
    # außen nach innen: Riegel, Zeitbudget, robots.txt, Takt, Senden. Was nichts
    # sendet, steht außen und kostet weder Takt noch einen robots.txt-Abruf.
    # Takt je Host: ab Werk 1 s, Crawl-delay erhöht (s. takt.py).
    takt.bewachen(s)
    # Kein Abruf, auch kein Redirect-Ziel, geht raus, den die robots.txt des
    # Hosts nicht erlaubt.
    robots_txt.bewachen(s)
    # Nach Ablauf der Frist einer Kommune geht kein Abruf mehr raus (Stundenlauf).
    zeitbudget.bewachen(s)
    # Sperrt ein Portal (Gate, Wicket-Sperrseite, 429, wiederholte 403), geht
    # in diesem Prozess kein Abruf mehr an den Host, und der Befund bleibt für
    # den Job gemerkt.
    portal_block.bewachen(s)
    return s


def biggest_cdata(xml: str) -> str:
    cds = re.findall(r"<!\[CDATA\[(.*?)\]\]>", xml, re.S)
    return max(cds, key=len) if cds else ""


def iso_date(s: str) -> str:
    s = s.strip()
    m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", s)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    return s


# ---------------------------------------------------------------------------
# Detailseiten + PDF-Download
# ---------------------------------------------------------------------------
def sanitize(name: str) -> str:
    name = (name or "").strip().replace("/", "_").replace("\\", "_")
    name = re.sub(r"\s+", "_", name)
    name = re.sub(r"[^A-Za-z0-9._-]", "", name)
    return name or "vorlage"


def extract_documents(detail_html):
    """Alle herunterzuladenden Dokumente einer Allris-Detailseite (vo020).

    Reihenfolge: die 'Vorlage' (Haupt-PDF, rolle 'vorlage') zuerst, danach jede
    Einzelanlage (rolle 'anlage'). Das 'Sammeldokument' (Bundle aus Vorlage +
    allen Anlagen) wird BEWUSST übersprungen — wir wollen die Einzelanlagen als
    separate PDFs, nicht das redundante Gesamt-PDF.

    Gibt eine Liste dicts: {rolle, label, href, quelle_doc_id}.
    """
    soup = BeautifulSoup(detail_html, "html.parser")
    vorlage = None
    anlagen = []
    seen = set()
    for a in soup.find_all("a", href=True):
        href = a["href"].lstrip("./")
        label = a.get_text(" ", strip=True)
        ll = label.strip().lower()
        if href in seen:
            continue
        is_doc_pdf = bool(re.search(r"doc\d+\.pdf", href, re.I))
        is_attach = "attachmentslist" in href.lower()
        if is_doc_pdf and "sammeldokument" in ll:
            continue  # Bundle bewusst überspringen
        if is_doc_pdf and ll == "vorlage" and vorlage is None:
            seen.add(href)
            doc_id = re.search(r"(doc\d+)\.pdf", href).group(1)
            vorlage = {"rolle": "vorlage", "label": "Vorlage", "href": href,
                       "quelle_doc_id": doc_id}
        elif is_attach:
            seen.add(href)
            mi = re.search(r"attachmentsList-(\d+)-", href, re.I)
            anlagen.append({"rolle": "anlage", "label": label or f"Anlage {len(anlagen)+1}",
                            "href": href, "quelle_doc_id": (mi.group(1) if mi else None)})
    # Fallback: keine als 'Vorlage' beschriftete Datei -> erstes doc-PDF (kein Sammeldokument)
    if vorlage is None:
        for a in soup.find_all("a", href=True):
            href = a["href"].lstrip("./")
            ll = a.get_text(" ", strip=True).strip().lower()
            if re.search(r"doc\d+\.pdf", href, re.I) and "sammeldokument" not in ll and href not in seen:
                doc_id = re.search(r"(doc\d+)\.pdf", href).group(1)
                vorlage = {"rolle": "vorlage", "label": a.get_text(" ", strip=True) or "Vorlage",
                           "href": href, "quelle_doc_id": doc_id}
                break
    return ([vorlage] if vorlage else []) + anlagen


# Die Terminzeile einer Station, auch mit vorangestelltem Öffentlichkeitsvermerk
# („öffentliche/nichtöffentliche Sitzung der Ratsversammlung …" in ALLRIS
# classic, „öffentliche Sitzung des Hauptausschusses" in ALLRIS net). Ohne ihn fiel jede Station in zwei halbe
# auseinander. Beide ALLRIS-Familien lesen sie hier.
_OEFFENTLICH = r"(?:(?:nicht\s*)?öffentliche(?:\s*/\s*(?:nicht\s*)?öffentliche)?\s+)?"
IST_SITZUNGSZEILE = re.compile(rf"^\s*{_OEFFENTLICH}Sitzung\s+(?:des|der)\s+", re.I)


def parse_beratungsfolge(detail_html):
    """Liest die Beratungsfolge (Gremien-Pfad) der Allris-Detailseite.

    Allris listet je Gremium eine 'Schritt'-Zeile (Status + Beschlussabsicht wie
    Vorberatung/Entscheidung) und – falls schon terminiert – eine 'Sitzung des …'-
    Zeile mit Datum + Ergebnis. Beide werden zu EINEM Beratungseintrag verschmolzen.

    Gibt Liste dicts: {gremium, sitzungsdatum, status, beschluss}.
    """
    soup = BeautifulSoup(detail_html, "html.parser")
    table = None
    for t in soup.find_all("table"):
        heads = [th.get_text(" ", strip=True).lower() for th in t.find_all("th")]
        if "gremium" in heads and ("beschluss" in heads or "datum" in heads):
            table = t
            break
    if table is None:
        return []
    out, cur = [], None
    for tr in table.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in tr.find_all(["td"])]
        if not cells:
            continue
        cells += [""] * (4 - len(cells))
        status_col, datum_col, gremium_col, beschluss_col = cells[0], cells[1], cells[2], cells[3]
        g = gremium_col.strip()
        if not g:
            continue
        if g.lower().startswith("sitzung") or IST_SITZUNGSZEILE.match(g):
            # Meeting-Zeile: Datum + Ergebnis an den laufenden Gremien-Schritt hängen
            if cur is not None:
                if iso_date(datum_col):
                    cur["sitzungsdatum"] = iso_date(datum_col)
                cur["beschluss"] = beschluss_col or cur.get("beschluss")
            else:
                out.append({"gremium": IST_SITZUNGSZEILE.sub("", g).strip(),
                            "sitzungsdatum": iso_date(datum_col) or None,
                            "status": None, "beschluss": beschluss_col or None})
        else:
            cur = {"gremium": g, "sitzungsdatum": iso_date(datum_col) or None,
                   "status": beschluss_col or status_col or None, "beschluss": None}
            out.append(cur)
    return out
