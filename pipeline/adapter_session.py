#!/usr/bin/env python3
"""Generischer Adapter für SOMACOS-Session-RIS (26 Kommunen, eine Registry).

Alle nutzen dieselbe Session-Software mit identischen /bi/-Endpunkten:
- do0040.<ext>?smcadat=<JDN>    : Liste ALLER freigegebenen Dokumente ab Datum
                                  (smcadat = Julian Day Number des "Freigabe seit"-Datums)
- vo0050.<ext>?__kvonr=<ID>     : Vorlagen-Detailseite (kanonische Vorlagennummer + Original-PDF)
- getfile.<ext>?id=<ID>&type=do : PDF-Download

`<ext>` ist meist `asp` und `php` für Portale, die die Software als PHP-Build
fahren (s. EXT_DEFAULT). Manche Portale sind zusätzlich
Multi-Mandanten-Installationen, die ihre Gemeinde-Sitzungen und -Gremien nur mit
`__cpanr=<N>` zeigen (s. parse_mandanten).

Stateless: reine GETs, kein Cookie/Session/Pagination. EIN do0040-Request liefert das
komplette Zeitfenster. Pro Vorlage wird die Detailseite vo0050 geladen (für die
Vorlagennummer + zuverlässige Auswahl des Original-PDFs), das Original-PDF
heruntergeladen und nach S3 (<slug>/vorlagen/<kvonr>.pdf) geladen. Idempotent über
HeadObject auf den Key (kvonr ist ohne Detail-Request bekannt).

Nur lokale Libs: requests + BeautifulSoup. Keine externen Scraping-Dienste.

CLI:
  ./.venv/bin/python adapter_session.py melle --since 2026-03-16
  ./.venv/bin/python adapter_session.py bersenbrueck --since 2026-03-16 --workers 8
"""
import os
import re
import sys
import html
import time
import random
import argparse
import threading
from urllib.parse import urljoin
from datetime import date, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed

from bs4 import BeautifulSoup

import s3util
import store
import aemter
import doktypen
from scrape_vorlagen import make_session, sanitize

QUELLE = "session"
REQUEST_PAUSE = 0.20
PDF_PAUSE = 0.15
WORKERS = 8

# Die Masken-Extension. SessionNet gibt es als ASP- und als PHP-Build: ein PHP-Portal
# liefert `do0040.php`, `vo0050.php`, `getfile.php` …, und `.asp` antwortet
# dort 404. Strukturell ist es dieselbe Software: nach reiner
# In-Memory-Ersetzung `.php`->`.asp` lieferten die unveränderten Parser alle
# Vorlagen und Sitzungen; roh waren es 0.
#
# Die Extension steckt an ZWEI Stellen im Code: beim BAUEN der URLs (`maske`,
# cfg-getrieben) und beim MATCHEN der Links. Gematcht wird bewusst beides
# zugleich (`_EXT`), statt die Extension durch jede reine Parse-Funktion zu
# fädeln: der Anker ist ohnehin der Maskenname (`vo0050`, `getfile`, `si0057`,
# `pe0051`), und ein Portal serviert immer genau einen Build — ein ASP-Portal
# hat keine PHP-Maske, auf die die zweite Alternative fälschlich passen könnte.
EXT_DEFAULT = "asp"
_EXT = r"\.(?:asp|php)"

# Lesezeit einer Maske. Der Default reicht für die meisten Portale; `do0040`
# liefert bei großen Amtsportalen über 2 MB in EINER Antwort (gemessen gut
# 30 s), und ein einzelner
# Read-Timeout sieht im Log aus wie der Ausfall der ganzen Kommune.
TIMEOUT_DEFAULT = 60
PDF_TIMEOUT = 120

# Deckel der Mandanten-Iteration. Das grösste Dropdown im Bestand hat 24
# Einträge; alles darüber ist eher ein Parser- oder Quellenfehler als ein Amt
# mit 200 Gemeinden, und jeder Eintrag kostet einen Request je Monat bzw. Lauf.
MANDANTEN_MAX = 40
ROOT = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.path.join(ROOT, "pdfs")

# Registry der Session-Kommunen (Adapter-Modell: Core identisch, nur Basis-URL je Stadt)
CITIES = {
    "melle": {"slug": "melle", "stadt": "Melle",
              "base": "https://session.melle.info/bi/"},
    "bersenbrueck": {"slug": "bersenbrueck", "stadt": "Bersenbrück",
                     "base": "https://ris.bersenbrueck.de/bi/"},
    "georgsmarienhuette": {"slug": "georgsmarienhuette", "stadt": "Georgsmarienhütte",
                           "base": "https://gmh.ris.itebo.de/bi/"},
    # itebo-Hosting, gleiche SessionNet-Software (5.5.5 bi, Layout 6). Kein Gate/WAF.
    # Hilter pflegt die Fraktions-Angabe NIRGENDS (s. fraktionen_im_ris unten).
    "hilter": {"slug": "hilter", "stadt": "Hilter a.T.W.",
               "base": "https://hilter.ris.itebo.de/bi/", "fraktionen_im_ris": False},
    "badlaer": {"slug": "badlaer", "stadt": "Bad Laer",
                "base": "https://badlaer.ris.itebo.de/bi/"},
    "badrothenfelde": {"slug": "badrothenfelde", "stadt": "Bad Rothenfelde",
                       "base": "https://rothenfelde.ris.itebo.de/bi/"},
    "glandorf": {"slug": "glandorf", "stadt": "Glandorf",
                 "base": "https://glandorfris.itebo.de/bi/"},
    "bohmte": {"slug": "bohmte", "stadt": "Bohmte",
               "base": "https://bohmteris.itebo.de/bi/"},
    "badessen": {"slug": "badessen", "stadt": "Bad Essen",
                 "base": "https://badessenris.itebo.de/bi/"},
    # Samtgemeinden: EIN Portal-Slug; die Mitgliedskommune kommt aus dem Mandanten-
    # Feld (dopagel) via doktypen.kommune_from_dienststelle (wie Bersenbrück).
    "neuenkirchen": {"slug": "neuenkirchen", "stadt": "Samtgemeinde Neuenkirchen",
                     "base": "https://neuenkirchenris.itebo.de/bi/"},
    "fuerstenau": {"slug": "fuerstenau", "stadt": "Samtgemeinde Fürstenau",
                   "base": "https://fuerstenauris.itebo.de/bi/"},
    # Zweite Welle (verschiedene Hoster, gleiche SessionNet-Software).
    "bramsche": {"slug": "bramsche", "stadt": "Bramsche",
                 "base": "https://ris.stadt-bramsche.de/bi/"},
    "belm": {"slug": "belm", "stadt": "Belm",
             "base": "https://belmris.itebo.de/bi/"},
    # ---------------------------------------------------------------------
    # Landkreis Friesland und Stadt Wilhelmshaven (Niedersachsen), vierte Welle.
    # ---------------------------------------------------------------------
    # SessionNet 5.5.7 (Wilhelmshaven 5.5.5 KP2), live geprüft 2026-09-23: kein
    # Mandanten-Dropdown, kein Gate, alle Parser liefern unverändert. Die
    # Mandantenspalte ist überall leer, die Kommune ist also `stadt`. Der
    # Landkreis ist KEIN Sammelportal seiner Gemeinden: Wangerland und Sande
    # führen eigene RIS.
    "wangerland": {"slug": "wangerland", "stadt": "Gemeinde Wangerland",
                   "base": "https://ratsinfo.wangerland.org/bi/"},
    "sande": {"slug": "sande", "stadt": "Gemeinde Sande",
              "base": "https://ratsinfo.sande.de/bi/"},
    # `do0040` über 365 Tage: 3,9 MB am Stück, 40,5 s lokal gemessen, zu
    # knapp für den 60-s-Default aus der Cloud.
    "wilhelmshaven": {"slug": "wilhelmshaven", "stadt": "Stadt Wilhelmshaven",
                      "base": "https://ratsinformation.wilhelmshaven.de/bi/",
                      "timeout": 180,
                      # do0040 führt erst ab hier alles; davor ergänzen Recherche
                      # und Kalender (s. `_freigabeliste_ab`).
                      "do0040_vollstaendig_ab": "2026-05-01"},
    # PHP-Build, und der Mandant steht BLANK in do0040
    # („Lohbarbek", live 2026-10-01): ohne Karte fielen alle 318 Vorlagen aufs
    # Amt. Alle 20 amtsangehörigen Kommunen sind Gemeinden.
    "itzehoeland": {"slug": "itzehoeland", "stadt": "Amt Itzehoe-Land",
                    "base": "https://sessionnet.amt-itzehoe-land.de/bi/",
                    "ext": "php", "timeout": 180, "mandanten_iterieren": True,
                    "mandanten": {
                     "Bekdorf": "Gemeinde Bekdorf",
                     "Bekmünde": "Gemeinde Bekmünde",
                     "Drage": "Gemeinde Drage",
                     "Heiligenstedten": "Gemeinde Heiligenstedten",
                     "Heiligenstedtenerkamp": "Gemeinde Heiligenstedtenerkamp",
                     "Hodorf": "Gemeinde Hodorf",
                     "Hohenaspe": "Gemeinde Hohenaspe",
                     "Huje": "Gemeinde Huje",
                     "Kaaks": "Gemeinde Kaaks",
                     "Kleve": "Gemeinde Kleve",
                     "Krummendiek": "Gemeinde Krummendiek",
                     "Lohbarbek": "Gemeinde Lohbarbek",
                     "Mehlbek": "Gemeinde Mehlbek",
                     "Moorhusen": "Gemeinde Moorhusen",
                     "Oldendorf": "Gemeinde Oldendorf",
                     "Ottenbüttel": "Gemeinde Ottenbüttel",
                     "Peissen": "Gemeinde Peissen",
                     "Schlotfeld": "Gemeinde Schlotfeld",
                     "Silzen": "Gemeinde Silzen",
                     "Winseldorf": "Gemeinde Winseldorf",
                    }},
    # Landkreis Aurich (Welle 7, 2026-10-15). Alle ohne Mandanten-Dropdown,
    # jede Vorlage gehört der Portal-Kommune. Norden ohne `/bi/`; der Kreis
    # als PHP-Build unter `/buergerinfo/`.
    "norden": {"slug": "norden", "stadt": "Stadt Norden",
               "base": "https://buergerinfo.norden.de/",
               "vorlagenart_karte": {"Sitzungsvorlage": "Beschlussvorlage"}},
    "norderney": {"slug": "norderney", "stadt": "Stadt Norderney",
                  "base": "https://norderney.ris.itebo.de/bi/",
                  "vorlagenart_karte": {"Sitzungsvorlage": "Beschlussvorlage"}},
    "aurich": {"slug": "aurich", "stadt": "Stadt Aurich",
               "base": "https://sessionnet.aurich.de/bi/"},
    "lkaurich": {"slug": "lkaurich", "stadt": "Landkreis Aurich",
                 "base": "https://session.landkreis-aurich.de/buergerinfo/",
                 "ext": "php"},
}

def weist_fraktionen_aus(slug: str) -> bool:
    """Führt das RIS dieser Kommune überhaupt Fraktionen? (Default: ja.)

    Trennt „unbekannt" von „hat keine": bei Hilter a.T.W. steht in KEINEM Gremium
    eine Fraktion — weder in der Spalte „Mitgliedschaft" noch in den Gruppen-
    Überschriften (0 von 66 Zeilen, live geprüft 2026-08-13). Alle 27 Mandats-
    träger ohne Fraktion sind dort die Wahrheit der Quelle, kein Erfassungsfehler.
    Ohne diese Kennzeichnung sieht eine Redakteurin nur eine leere Spalte und muss
    raten, ob der Scraper etwas verpasst hat.
    """
    return bool(CITIES.get(slug, {}).get("fraktionen_im_ris", True))


_TL = threading.local()


def maske(cfg, name: str) -> str:
    """Absolute URL einer SessionNet-Maske: Base + Maskenname + Extension.

    `maske(cfg, "vo0050")` -> `…/vo0050.asp` bzw. `…/vo0050.php`."""
    return f"{cfg['base']}{name}.{cfg.get('ext') or EXT_DEFAULT}"


def _timeout(cfg) -> int:
    """Lesezeit dieser Kommune (s. TIMEOUT_DEFAULT)."""
    return int(cfg.get("timeout") or TIMEOUT_DEFAULT)


def jdn(d: date) -> int:
    """Julian Day Number (für den smcadat-Parameter von do0040)."""
    a = (14 - d.month) // 12
    y = d.year + 4800 - a
    m = d.month + 12 * a - 3
    return d.day + (153 * m + 2) // 5 + 365 * y + y // 4 - y // 100 + y // 400 - 32045


# Verbose Session-Vorlagenarten auf die kanonischen Klassen des Explorers abbilden.
_ART_RULES = [
    ("beschlussvorlage", "Beschlussvorlage"),
    ("mitteilungsvorlage", "Mitteilungsvorlage"),
    ("informationsvorlage", "Mitteilungsvorlage"),
    # Kurzform „Infovorlage" (Kreisportale).
    ("infovorlage", "Mitteilungsvorlage"),
    # ALLRIS-Portale: kurz „Mitteilung".
    ("mitteilung", "Mitteilungsvorlage"),
    # Entscheidungsvorlagen unter Hausnamen: Papenburg „Beratungsvorlage",
    # andere „Ausschussvorlage" oder „Sitzungsvorlage Stadtwerke".
    # Sie laufen wie die bestehende Art „Sitzungsvorlage" (eigener Prompt).
    ("sitzungsvorlage", "Sitzungsvorlage"),
    ("beratungsvorlage", "Sitzungsvorlage"),
    ("ausschussvorlage", "Sitzungsvorlage"),
    # Berichte Dritter laufen wie die Hausart „Bericht".
    ("externer bericht", "Bericht"),
    # „Berichtswesen" als eigene Art (rund ein Fünftel der Vorlagen eines Amts).
    ("berichtswesen", "Bericht"),
    # Kreisportale (ALLRIS): „Bericht des Landrats" zur Kreistagssitzung,
    # wenige im Jahr, ohne Beschlussvorschlag.
    ("bericht des landrats", "Bericht"),
    ("anfrage", "Anfrage"),
    ("antrag", "Antrag"),
    # Plural mit Umlaut („Anträge", Wangerland und Wilhelmshaven) enthält
    # „antrag" nicht und fiele sonst aus jeder Prompt-Registry.
    ("anträge", "Antrag"),
    # Vorlagen eines Kinder- und Jugendbeirats, gemischt (Abstimmung,
    # Sachstand, Wahl) laufen als allgemeine „Vorlage".
    ("vorlage_kjb", "Vorlage"),
    # „VO nur Anlage (ö)" trägt Berichtskataloge (Haushalts- und
    # Finanzdaten), kein Beschlussvorschlag.
    ("vo nur anlage", "Bericht"),
    # (2026-10-01): „Eigenbetrieb" sind Beschluss-
    # vorlagen eines Abwasser-Eigenbetriebs (Wirtschaftsplan, Gebührensätze),
    # „Personalvorlage" ebenso; „Vorlage zur
    # Kenntnis" ist die Mitteilung neben der allgemeinen „Vorlage".
    ("eigenbetrieb", "Beschlussvorlage"),
    ("personalvorlage", "Beschlussvorlage"),
    ("vorlage zur kenntnis", "Mitteilungsvorlage"),
    # Landkreis Aurich und Norden (2026-10-15): die Eilentscheidung des
    # Hauptverwaltungsbeamten geht dem Gremium zur Kenntnis zu.
    ("eilentscheidung", "Mitteilungsvorlage"),
]


def normalize_art(raw: str) -> str:
    r = (raw or "").lower()
    for kw, canon in _ART_RULES:
        if kw in r:
            return canon
    return (raw or "").strip() or "Sonstige"


def _text(el) -> str:
    return html.unescape(el.get_text(" ", strip=True)) if el else ""


def _cls(name):
    return re.compile(rf"(^|\s){re.escape(name)}(\s|$)")


# ---------------------------------------------------------------------------
# Phase 1: Listing (do0040)
# ---------------------------------------------------------------------------
def _vorlage_record(cfg, kvonr, betreff, mandant, art_raw, freigabe) -> dict:
    """Der Metadaten-Record einer Vorlage — für do0040 und die Recherche."""
    return {
        "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": QUELLE,
        "source_id": kvonr, "volfdnr": None, "vorlagennummer": None,
        "betreff": betreff, "dienststelle": mandant,
        # Samtgemeinde-Aufsplittung: bei Bersenbrück trägt der Mandant die
        # Mitgliedskommune ("Stadt Bersenbrück"/"Gemeinde Alfhausen"/...);
        # bei Melle/GMH ergibt sich schlicht die Stadt selbst. Bei manchem
        # Amtsportal steht der Mandant BLANK ("Musterdorf") und
        # wird über die Karte in der Registry aufgelöst.
        "kommune": doktypen.kommune_from_mandant(mandant, cfg.get("mandanten"),
                                                 cfg["stadt"]),
        # `vorlagenart_karte`: wo die Hausart die Beschlussvorlage ist
        # (Norden, Norderney: „Sitzungsvorlage"), s. `doktypen.vorlagenart_nach_karte`.
        "vorlagenart": doktypen.vorlagenart_nach_karte(cfg, normalize_art(art_raw)),
        "_art_raw": art_raw,
        "freigabedatum": freigabe,
        "detail_url": maske(cfg, "vo0050") + f"?__kvonr={kvonr}",
    }


def _vorlagen_aus_freigabeliste(session, cfg, start_date: date) -> dict:
    """Eine do0040-Abfrage ab start_date. Gibt dict id -> record (Metadaten).

    Nur Zeilen mit vo0050-Link sind echte Vorlagen; Sitzungs-/TOP-Zeilen werden
    übersprungen. Das Freigabedatum wird als MAX der Dokumentdaten der Zeile
    approximiert (die qualifizierende Freigabe liegt im Fenster, also >= start)."""
    url = maske(cfg, "do0040") + f"?smcadat={jdn(start_date)}"
    r = session.get(url, timeout=_timeout(cfg))
    r.raise_for_status()
    r.encoding = "utf-8"
    soup = BeautifulSoup(r.text, "html.parser")
    out = {}
    for tr in soup.find_all("tr"):
        vorgang_cell = tr.find("td", class_=_cls("dovorgang"))
        a_vo = None
        if vorgang_cell:
            a_vo = vorgang_cell.find("a", href=re.compile(rf"vo0050{_EXT}\?__kvonr=", re.I))
        if a_vo is None:
            a_vo = tr.find("a", href=re.compile(rf"vo0050{_EXT}\?__kvonr=", re.I))
        if a_vo is None:
            continue
        m = re.search(r"__kvonr=(\d+)", a_vo["href"])
        if not m:
            continue
        kvonr = m.group(1)

        betreff = html.unescape(a_vo.get_text(" ", strip=True) or a_vo.get("title") or "")
        betreff = re.sub(r"^\s*Vorlage anzeigen:?\s*", "", betreff).strip()

        art_raw = _text(tr.find("td", class_=_cls("doart")))
        mandant = _text(tr.find("td", class_=_cls("dopagel"))) or cfg["stadt"]

        # Dokumentenzelle = erste Zelle mit getfile-Links; Freigabedatum = MAX der
        # echten Dokumentdaten. Das echte Datum jeder Anlage steht in ihrer
        # Detail-Liste (ul.smc-detail-list -> erstes li), NICHT im Titel-Text:
        # ein Datum im Anlagentitel (z.B. "örV ... bis 31.12.2028", das Enddatum
        # einer Vereinbarung) darf nicht als Freigabedatum durchschlagen. Fallback
        # auf einen Textscan (ohne Zukunftsdaten) nur für Layouts ohne Detail-Liste.
        doc_cell = None
        for td in tr.find_all("td"):
            if td.find("a", href=re.compile(rf"getfile{_EXT}", re.I)):
                doc_cell = td
                break
        freigabe = ""
        if doc_cell:
            dates = []
            for block in doc_cell.select("div.smc-dg-ds-1"):
                li = block.select("ul.smc-detail-list li")
                iso = _iso(_text(li[0])) if li else None
                if iso:
                    dates.append(iso)
            if not dates:
                today = date.today().isoformat()
                ds = re.findall(r"\b(\d{2})\.(\d{2})\.(\d{4})\b", doc_cell.get_text(" ", strip=True))
                dates = [i for i in (f"{y}-{mo}-{d}" for d, mo, y in ds) if i <= today]
            freigabe = max(dates) if dates else ""

        out[store.make_id(cfg["slug"], kvonr)] = _vorlage_record(
            cfg, kvonr, betreff, mandant, art_raw, freigabe)
    return out


# ---------------------------------------------------------------------------
# Phase 1b: Sitzungsdokumente (Protokolle / Beschlussübersichten / Tagesordnungen)
# ---------------------------------------------------------------------------
# Doktypen, die wir aus den do0040-'Sitzung'-Zeilen erfassen (Anlagen/Vorlagen
# werden hier NICHT als Sitzungsdokument geführt; die Bekanntmachung „BM" ist
# seit 2026-09-24 die Einladung, s. `doktypen.classify_sitzungsdoktyp`).
RELEVANT_SITZUNGSDOKTYPEN = {"protokoll", "protokollauszug", "beschlussuebersicht",
                             "tagesordnung", "einladung"}


# ---------------------------------------------------------------------------
# Lücke der Freigabe-Liste (Wilhelmshaven): Recherche und Kalender
# ---------------------------------------------------------------------------
# `do0040` ist nicht bei jedem Portal über das ganze Fenster vollständig.
# Wilhelmshaven, live gemessen am 2026-09-23: ab 2024-01-01 und ab 2026-01-01
# kommt byte-identisch dieselbe Antwort, die älteste Vorlage darin ist vom Mai
# 2026. Die Vorlagen-Recherche `vo0040` findet für dieselben zwölf Monate 224
# statt 100 Vorlagen, und von den Sitzungen vor Mai stehen 9 statt ~15 je Monat
# im Bestand. An der Quelle ist alles da, nur die Freigabe-Liste führt es nicht.
#
# Die Grenze steht als `do0040_vollstaendig_ab` in der Registry. Nur der Teil
# eines Fensters, der DAVOR liegt, wird über Recherche und Kalender ergänzt —
# der Stundenlauf (30/60 Tage zurück) schickt damit keinen einzigen Request
# mehr als vorher; bezahlt wird nur beim Backfill.


# Wie weit Recherche und Kalender ÜBER die Grenze hinaus lesen. Die Recherche
# schneidet nach Beratung, do0040 nach Freigabe: eine im April freigegebene,
# erst im Mai beratene Vorlage läge ohne Überlappung in keinem der beiden
# Sätze. Doppeltes fängt der Abgleich gegen do0040 ab.
UEBERLAPPUNG = timedelta(days=60)


def _luecke(cfg, start_date: date):
    """(von, bis) des Fensterteils, den do0040 nicht vollständig führt — oder None.

    Nur für Portale ohne Mandanten-Iteration: die Recherche kennt keine
    Mandantenspalte, jede Vorlage fiele dort aufs Amt statt auf ihre Gemeinde."""
    ab = cfg.get("do0040_vollstaendig_ab")
    if not ab or start_date >= date.fromisoformat(ab):
        return None
    if cfg.get("mandanten_iterieren"):
        raise ValueError(f"{cfg['slug']}: do0040_vollstaendig_ab verträgt sich nicht "
                         f"mit mandanten_iterieren (Recherche ohne Mandantenspalte)")
    return start_date, date.fromisoformat(ab) + UEBERLAPPUNG


def _je_eintrag(cfg, eintraege, holen, was):
    """`holen` für jeden Eintrag; ein Einzelfehler kostet nur den Eintrag.

    Wie `fetch` und `fetch_sitzungsdokument`: ein 502 an Detailseite 120 soll
    nicht die übrigen 119 verwerfen. Scheitern ALLE, wirft der Pass — sonst
    sähe ein umgebautes Portal aus wie „nichts ergänzt"."""
    fehler = 0
    for e in eintraege:
        try:
            holen(e)
        except Exception as ex:  # noqa: BLE001
            fehler += 1
            print(f"[{cfg['stadt']}] {was} {e}: {ex!r}", flush=True)
    if eintraege and fehler == len(eintraege):
        raise RuntimeError(f"[{cfg['stadt']}] {was}: alle {fehler} Abrufe gescheitert")
    return fehler


def parse_vorlagen_recherche(html_text: str) -> dict:
    """vo0040-Suchergebnis -> {kvonr: betreff} (rein, kein Netz).

    Die Trefferliste trägt nur Betreff und Dokumente — Art, Nummer und Datum
    stehen erst auf der Detailseite (s. `parse_vorlage_kopf`)."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = {}
    for td in soup.find_all("td", class_=_cls("volink")):
        a = td.find("a", href=re.compile(rf"vo0050{_EXT}\?__kvonr=\d+", re.I))
        if a:
            kvonr = re.search(r"__kvonr=(\d+)", a["href"]).group(1)
            out.setdefault(kvonr, _text(a))
    return out


def parse_vorlage_kopf(html_text: str) -> dict:
    """vo0050-Kopf -> {betreff, vorlagennummer, art} (rein, kein Netz)."""
    soup = BeautifulSoup(html_text, "html.parser")
    zelle = lambda name: _text(soup.find(class_=_cls(name))) or None
    return {"betreff": zelle("vobetr"), "vorlagennummer": zelle("voname"),
            "art": zelle("vovaname")}


def parse_sitzung_kopfdokumente(html_text: str, base: str, ext: str = EXT_DEFAULT) -> list:
    """si0057 -> die Dokumente der SITZUNG (Einladung, Protokoll, ...).

    Rein, kein Netz. Die Blöcke in der TOP-Tabelle sind Vorlagen und ihre
    Anlagen; sie gehören zur Vorlage und kämen sonst doppelt in den Bestand."""
    soup = BeautifulSoup(html_text, "html.parser")
    for block in soup.select("div.smc-dg-ds-1"):
        if block.find_parent("table"):
            block.decompose()
    return [d for d in _sitzung_docs(soup, base, ext)
            if d["doktyp"] in RELEVANT_SITZUNGSDOKTYPEN]


def _hole(session, cfg, url):
    time.sleep(PDF_PAUSE)
    r = session.get(url, timeout=_timeout(cfg))
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text


def _vorlagen_aus_recherche(session, cfg, von: date, bis: date, bekannt) -> dict:
    """Vorlagen mit Beratung in [von, bis], die do0040 nicht führt.

    Das Freigabedatum ist die früheste DATIERTE Beratung — die Seite führt
    keins, und dieselbe Näherung nutzen ALLRIS classic und regisafe. Liegt sie
    vor dem Fenster, bleibt die Vorlage draußen: dieselbe Regel wie bei do0040,
    wo eine vor dem Fenster freigegebene Vorlage auch nicht auftaucht, selbst
    wenn sie im Fenster noch einmal beraten wird. Ohne datierte Beratung bleibt
    sie ebenfalls draußen: die Suche lief über einen Beratungszeitraum, ein
    leeres vo0053 ist also ein Abruffehler — und undatiert rutschte sie durch
    Fensterfilter und Summary-Stichtag, die beide Undatiertes behalten."""
    r = session.post(maske(cfg, "vo0040"), timeout=_timeout(cfg), data={
        "__swords": "", "__sao": "1", "go": "Suchen", "__sgo": "Suchen",
        "__axxdat_full": von.isoformat(), "__exxdat_full": bis.isoformat()})
    r.raise_for_status()
    r.encoding = "utf-8"
    treffer = {k: b for k, b in parse_vorlagen_recherche(r.text).items()
               if store.make_id(cfg["slug"], k) not in bekannt}
    out, ohne_datum = {}, []

    def holen(kvonr):
        # Nicht `parse_beratungen`: das schluckt jeden Fehler und liefert [] —
        # ein 502 sähe hier aus wie „keine Beratung" statt wie ein Abruffehler.
        html_b = _hole(session, cfg, maske(cfg, "vo0053") + f"?__kvonr={kvonr}")
        daten = sorted(b["sitzungsdatum"] for b in parse_beratungen_html(html_b)
                       if b.get("sitzungsdatum"))
        if not daten:
            ohne_datum.append(kvonr)
            return
        if daten[0] < von.isoformat():
            return
        kopf = parse_vorlage_kopf(_hole(session, cfg, maske(cfg, "vo0050") + f"?__kvonr={kvonr}"))
        out[store.make_id(cfg["slug"], kvonr)] = _vorlage_record(
            cfg, kvonr, kopf["betreff"] or treffer[kvonr], cfg["stadt"],
            kopf["art"] or "", daten[0])

    _je_eintrag(cfg, list(treffer), holen, "Recherche-Vorlage")
    if ohne_datum:
        print(f"[{cfg['stadt']}] Recherche: {len(ohne_datum)} Vorlagen ohne datierte "
              f"Beratung übersprungen: {', '.join(ohne_datum[:10])}", flush=True)
    return out


def list_vorlagen(session, cfg, start_date: date) -> dict:
    """Die Vorlagen ab start_date: do0040, bei bekannter Lücke plus Recherche.

    Gibt dict id -> record (Metadaten). Ohne `do0040_vollstaendig_ab` in der
    Registry (25 von 26 Portalen) genau die eine do0040-Abfrage."""
    luecke = _luecke(cfg, start_date)
    out = _vorlagen_aus_freigabeliste(session, cfg, start_date)
    if luecke:
        extra = _vorlagen_aus_recherche(session, cfg, *luecke, out)
        print(f"[{cfg['stadt']}] Recherche bis {luecke[1]}: {len(extra)} Vorlagen "
              f"ergänzt, die do0040 nicht führt", flush=True)
        out.update(extra)
    return out


def _oeffentlich_from(text: str):
    t = (text or "").lower()
    if "nicht öffentlich" in t or "nichtöffentlich" in t:
        return 0
    if "öffentlich" in t:
        return 1
    return None


def _sitzung_docs(tr, base: str, ext: str = EXT_DEFAULT):
    """Alle Sitzungsdokument-Blöcke einer do0040-Zeile, klassifiziert.

    Ein Block (div.smc-dg-ds-1) hat einen Marker (i.smc-doc-dakurz, z.B. PR/BÜ/PRO,
    stadtspezifisch) und einen getfile-Link (Download-Button + Text-Link, gleiche id;
    das Label steht im Text-Link)."""
    docs = []
    for block in tr.select("div.smc-dg-ds-1"):
        mk = block.find("i", class_=_cls("smc-doc-dakurz"))
        marker = _text(mk)
        best = {}
        for a in block.find_all("a", href=re.compile(rf"getfile{_EXT}\?id=\d+", re.I)):
            did = re.search(r"id=(\d+)", a["href"]).group(1)
            lab = _text(a)
            if did not in best or len(lab) > len(best[did]):
                best[did] = lab
        if not best:
            continue
        did, label = next(iter(best.items()))
        doktyp = doktypen.classify_sitzungsdoktyp(label, marker)
        li = block.select("ul.smc-detail-list li")
        freigabe = _iso(_text(li[0])) if li else None
        docs.append({
            "doktyp": doktyp, "status": doktypen.protokoll_status(label),
            "label": label, "quelle_doc_id": did,
            "pdf_url": base + f"getfile.{ext}?id={did}&type=do",
            "freigabedatum": freigabe, "oeffentlich": _oeffentlich_from(label),
        })
    return docs


def parse_sitzungsdokumente(html_text: str, base: str, ext: str = EXT_DEFAULT,
                            mandanten: dict = None, fallback: str = None):
    """Zieht aus einem do0040-HTML die Sitzungen samt Protokoll-/BÜ-/TO-Dokumenten.

    Nur 'Sitzung'-Zeilen (td.doart == 'Sitzung') mit mindestens einem relevanten
    Dokument. Mitglieds-Gemeinde-Zeilen ohne si0057-Detaillink bekommen eine
    synthetische, stabile Sitzung-ID aus Datum + Gremium. Reine Funktion (kein Netz)."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = []
    for tr in soup.find_all("tr"):
        art_cell = tr.find("td", class_=_cls("doart"))
        if not art_cell or art_cell.get_text(strip=True) != "Sitzung":
            continue
        dv = tr.find("td", class_=_cls("dovorgang"))
        if not dv:
            continue
        full = _text(dv)
        datum = _iso(full)
        gremium = _dedup_gremium(re.sub(r"^\s*\d{2}\.\d{2}\.\d{4}\s*", "", full).strip())
        a_si = dv.find("a", href=re.compile(rf"si0057{_EXT}\?__ksinr=", re.I))
        ksinr = re.search(r"__ksinr=(\d+)", a_si["href"]).group(1) if a_si else None

        docs = [d for d in _sitzung_docs(tr, base, ext)
                if d["doktyp"] in RELEVANT_SITZUNGSDOKTYPEN]
        if not docs:
            continue

        source_id = ksinr or f"{datum or 'o.D.'}_{sanitize(gremium)[:60]}"
        mandant = _text(tr.find("td", class_=_cls("dopagel")))
        # Dieselbe Karte UND derselbe Rückfall wie bei den Vorlagen
        # (`_vorlage_record`) — sonst hieße dieselbe Kommune an der Sitzung
        # „Musterdorf" und an der Vorlage „Gemeinde Musterdorf", und ein
        # Mandant, der gar keine Kommune ist („Schulverband Probeland"),
        # stünde hier als Kommune-Facette, während er an der Vorlage aufs Amt
        # fällt. Bis 2026-10-01 blieb ohne Karte der Rohwert stehen; das traf
        # die Verbände dreier Ämter.
        kommune = doktypen.kommune_from_mandant(mandant, mandanten, fallback)
        out.append({
            "source_id": source_id, "ksinr": ksinr, "gremium": gremium,
            "sitzungsdatum": datum,
            "kommune": kommune or None,
            "detail_url": (base + f"si0057.{ext}?__ksinr={ksinr}") if ksinr else None,
            "oeffentlich": None, "dokumente": docs,
        })
    return out


def list_sitzungsdokumente(session, cfg, start_date: date):
    """do0040 ab start_date -> Sitzungen mit Protokoll-/BÜ-/TO-Dokumenten.

    Liegt das Fenster vor `do0040_vollstaendig_ab`, kommen die dort fehlenden
    Sitzungen aus dem Monatskalender plus ihrer Detailseite (s. oben)."""
    ext = cfg.get("ext") or EXT_DEFAULT
    url = maske(cfg, "do0040") + f"?smcadat={jdn(start_date)}"
    r = session.get(url, timeout=_timeout(cfg))
    r.raise_for_status()
    r.encoding = "utf-8"
    out = parse_sitzungsdokumente(r.text, cfg["base"], ext, cfg.get("mandanten"),
                                  cfg["stadt"])
    luecke = _luecke(cfg, start_date)
    if luecke:
        bekannt = {s["source_id"] for s in out}
        vorher = len(out)
        offen = [s for s in list_sitzungen_kuenftig(session, cfg, *luecke)
                 if s["source_id"] not in bekannt and s.get("detail_url")]

        def holen(sitzung):
            docs = parse_sitzung_kopfdokumente(
                _hole(session, cfg, sitzung["detail_url"]), cfg["base"], ext)
            if docs:
                out.append({**sitzung, "dokumente": docs})

        _je_eintrag(cfg, offen, holen, "Kalender-Sitzung")
        print(f"[{cfg['stadt']}] Kalender bis {luecke[1]}: {len(out) - vorher} von "
              f"{len(offen)} Sitzungen ergänzt, die do0040 nicht führt", flush=True)
    return out


# ---------------------------------------------------------------------------
# Phase 1c (Paket B2): Tagesordnung + Kalender künftiger Sitzungen
# ---------------------------------------------------------------------------
_BADGE_OEFF = {"Ö": True, "N": False}


def _badge_oeffentlich(nummer: str):
    """Öffentlichkeit aus dem Nummern-Badge: 'Ö 3.1' -> True, 'N 1' -> False.

    Ohne Präfix (blanke '2') gibt das Badge nichts her — dann gilt der zuletzt
    gesehene Abschnitt."""
    m = re.match(r"^([ÖN])\b", (nummer or "").strip())
    return _BADGE_OEFF.get(m.group(1)) if m else None


def parse_tagesordnung_session(html_text: str, base: str,
                               ext: str = EXT_DEFAULT) -> list:
    """si0057-HTML -> Tagesordnung im B1-Schema (rein, kein Netz).

    Die Nummer kommt aus dem Badge und behält ihr Präfix ('Ö 6'). Das ist
    Absicht und der Unterschied zu `parse_beratungen_html`, das die TOP-Nummer
    per Regex wegwirft: hier IST die Nummer die Anzeige.

    Öffentlichkeit: erst das Badge, sonst der zuletzt gesehene Abschnitt
    ('Öffentlicher Teil:' / 'Nichtöffentlicher Teil:'). Melle zeigt keinen
    nichtöffentlichen Teil, andere Portale der Familie schon.

    Eine Sitzung ohne freigegebene Tagesordnung liefert eine Fehlerseite ohne
    TOP-Zeilen — das ergibt hier eine leere Liste, keinen Wurf. Der Normalfall
    bei künftigen Terminen."""
    soup = BeautifulSoup(html_text, "html.parser")
    out, abschnitt = [], None
    for tr in soup.find_all("tr"):
        trenn = tr.find("td", class_=_cls("totrenn"))
        if trenn is not None:
            abschnitt = _oeffentlich_from(_text(trenn))
            abschnitt = None if abschnitt is None else bool(abschnitt)
            continue
        num_cell = tr.find("td", class_=_cls("tofnum"))
        if num_cell is None:
            continue
        nummer = _text(num_cell) or None
        # ZWEI Zellennamen fuer denselben Inhalt: die SOMACOS-Mandanten auf
        # eigener Domain nennen die Betreff-Zelle `tolink`, die auf itebo
        # gehosteten `tobetr`. Ohne den zweiten Namen stehen dort ALLE Betreffs
        # auf None — die Tagesordnung sieht vollstaendig aus (Nummern,
        # Reihenfolge, Vorlagen stimmen) und ist trotzdem unlesbar.
        betreff_cell = (tr.find("td", class_=_cls("tolink"))
                        or tr.find("td", class_=_cls("tobetr")))
        beschlussart = _ergebnis_am_top(betreff_cell)
        betreff = _text(betreff_cell) if betreff_cell is not None else None
        vo_cell = tr.find("td", class_=_cls("tovo"))
        a = (vo_cell.find("a", href=re.compile(rf"vo0050{_EXT}\?__kvonr=", re.I))
             if vo_cell else None)
        sid = re.search(r"__kvonr=(\d+)", a["href"]).group(1) if a else None
        oeff = _badge_oeffentlich(nummer)
        if oeff is None:
            oeff = abschnitt
        out.append({
            "nummer": nummer, "betreff": betreff or None,
            "oeffentlich": oeff, "reihenfolge": len(out),
            "vorlage_source_id": sid,
            "vorlagennummer": _text(a) or None if a else None,
            "vorlage_id": None, "beschlussart": beschlussart, "bemerkung": None,
        })
    return out


_BESCHLUSS_PREFIX = re.compile(r"^\s*Beschluss\s*:\s*", re.I)


def _ergebnis_am_top(zelle):
    """Ergebnis eines nachbereiteten TOPs („einstimmig empfohlen"), oder None.

    SessionNet setzt es NACH der Sitzung als eigenen Absatz unter den Titel
    (`smc_field_smcdv0_box2_beschluss`, teils gefolgt von der Abstimmung) — in
    DIESELBE Zelle wie den Betreff. Der Kasten wird deshalb aus der Zelle
    herausgelöst, sonst läse sich der Betreff „Erweiterung Grundschule Buer
    Beschluss: einstimmig empfohlen Abstimmung: Ja: 13 …".

    Der Wortlaut bleibt roh: er ist Freitext der Kommune („mit Änderung
    mehrheitlich beschlossen", „verschoben"), und was davon eine Status-Pille
    trägt, entscheidet allein `beschluss_prompt.LABEL_ZU_ERGEBNIS`.
    Verändert `zelle` in-place."""
    if zelle is None:
        return None
    feld = zelle.find("p", class_=_cls("smc_field_smcdv0_box2_beschluss"))
    for kasten in zelle.find_all("div", class_=_cls("smc-table-cell-box-normal")):
        kasten.extract()
    if feld is None:
        return None
    return _BESCHLUSS_PREFIX.sub("", _text(feld)).strip() or None


_YVCS_RE = re.compile(rf"yvcs{_EXT}\?key=(\d+)&dstart=(\d{{8}})", re.I)

# Eine Zeitangabe in der Kalenderzeile ("18:00 Uhr"); alles andere in derselben
# Liste ist die Ortsangabe.
_ZEIT_ZEILE = re.compile(r"^\d{1,2}:\d{2}\b")

_SI0057_RE = re.compile(rf"si0057{_EXT}\?__ksinr=(\d+)", re.I)


# Der Kalender hängt dem Gremiumsnamen gelegentlich den Öffentlichkeits-Marker
# an („Stiftungsrat (nicht öffentlich)"). Die
# Gremienliste `gr0040` kennt ihn nicht — und weil die Mitglieder-Seitenspalte
# der Sitzungsseite ihr Gremium über den NAMEN in `gremien.json` sucht, fällt
# sie bei so einer Sitzung still weg, ohne dass irgendetwas rot wird. Der
# Marker gehört zur Sitzung, nicht zum Gremium; er wird deshalb hier
# abgeschnitten, damit auf beiden Seiten derselbe Name steht.
#
# Bewusst NUR dieser eine Zusatz: was sonst in Klammern hinter einem
# Gremiumsnamen steht, ist Teil des Namens (Wahlperiode, Ortsteil).
_OEFF_ZUSATZ = re.compile(r"\s*\((?:nicht\s+)?öffentlich\)\s*$", re.I)


def _gremium_name(roh: str) -> str:
    """Der Gremiumsname einer Kalenderzeile, so wie ihn `gr0040` schreibt."""
    return _OEFF_ZUSATZ.sub("", (roh or "").strip()).strip()


def _aus_exportlink(zeile):
    """(ksinr, ISO-Datum, Gremium) aus dem yvcs-Exportlink der Zeile."""
    for a in zeile.find_all("a", href=True):
        href = html.unescape(a["href"])
        m = _YVCS_RE.search(href)
        if not m:
            continue
        ymd = m.group(2)
        # `text=` ist der LETZTE Parameter und trägt den Gremiumnamen roh
        # (unkodiert, inkl. Komma) — deshalb am Rest der Zeichenkette
        # abschneiden statt zu parsen.
        i = href.find("&text=")
        return (m.group(1), f"{ymd[:4]}-{ymd[4:6]}-{ymd[6:]}",
                _gremium_name(href[i + 6:]) if i >= 0 else "")
    return None


def _aus_detaillink(zeile):
    """Dasselbe aus dem si0057-Detail-Link (vergangene Sitzungen).

    Das Datum steht im `title`/`aria-label` des Links („… 20.08.2026"), nicht
    im href — die Tageszelle daneben nennt nur die Tagesziffer, und die trüge
    am Monatsrand den falschen Monat."""
    a = zeile.find("a", href=_SI0057_RE)
    if a is None:
        return None
    beschriftung = a.get("title") or a.get("aria-label") or ""
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", beschriftung)
    if not m:
        return None
    return (_SI0057_RE.search(html.unescape(a["href"])).group(1),
            f"{m.group(3)}-{m.group(2)}-{m.group(1)}", _gremium_name(_text(a)))


def _zeit_und_ort(zeile) -> tuple:
    """(uhrzeit, ort) aus der `ul.smc-detail-list` EINER Kalenderzeile.

    SessionNet haengt Anfangszeit und Sitzungsort als je ein `li` unter den
    Gremiumsnamen — mal beides, mal nur eins, mal keins. Unterschieden wird an
    der Form, nicht an der Position: die Zeit sieht wie eine Zeit aus, der Rest
    ist der Ort.

    **Warum hier und nicht auf der Detailseite:** si0057 traegt beides zwar in
    eigenen Zellen (`yytime`/`siort`), leitet fuer eine Sitzung ohne
    freigegebene Tagesordnung aber auf `error.asp` um — also gerade bei den
    kuenftigen Terminen, um die es im Kalender geht."""
    td = zeile.find("td", class_=_cls("silink")) if zeile is not None else None
    uhrzeit = ort = None
    for li in (td.select("ul.smc-detail-list li") if td else []):
        # SessionNet setzt "18:00&nbsp;Uhr" — das geschuetzte Leerzeichen wuerde
        # sonst bis in die Anzeige durchreisen.
        t = re.sub(r"\s+", " ", _text(li)).strip()
        if not t:
            continue
        if _ZEIT_ZEILE.match(t):
            uhrzeit = uhrzeit or t
        else:
            ort = ort or t
    return uhrzeit, ort


def parse_kalender_session(html_text: str, base: str, jahr: int, monat: int,
                           ext: str = EXT_DEFAULT) -> list:
    """si0040-Monatskalender -> künftige Sitzungen (rein, kein Netz).

    **Die Sitzungs-Id steht im Export-Link, nicht im Detail-Link.** Termine ohne
    freigegebene Tagesordnung tragen KEINEN `si0057`-Link — nur den
    `yvcs.asp?key=<ksinr>&dstart=…&text=<Gremium>`-Kalenderexport derselben
    Zeile. Genau die künftigen Sitzungen, um die es hier geht, wären über den
    Detail-Link also unsichtbar. Zeilen ohne Export-Link sind bloße
    Terminvorschauen ohne Sitzungssatz und fallen raus.

    **Sobald der Termin vorbei ist, dreht sich das um:** der Export-Link
    verschwindet und dieselbe Zeile trägt nur noch den `si0057`-Detail-Link
    (Melle, August 2026: eine Zeile mit Export, sechs mit Detail). Für den
    Kalender-Job ist das folgenlos — er filtert ohnehin auf künftige Termine —,
    für den Rückblick der Einmal-Reparatur (`repair_sitzungstermine.py`) ist es
    der einzige Weg. Deshalb zählen BEIDE Linkarten. Zeilen ohne beide sind
    bloße Terminvorschauen ohne Sitzungssatz und fallen raus.

    `jahr`/`monat` filtern auf den abgerufenen Monat: der Kalender zeigt am Rand
    Tage der Nachbarmonate mit, und die kämen sonst bei jedem Abruf doppelt."""
    soup = BeautifulSoup(html_text, "html.parser")
    out, seen = [], set()
    for tr in soup.find_all("tr"):
        gelesen = _aus_exportlink(tr) or _aus_detaillink(tr)
        if gelesen is None:
            continue
        ksinr, datum, gremium = gelesen
        if ksinr in seen or datum[:4] != f"{jahr:04d}" or datum[5:7] != f"{monat:02d}":
            continue
        seen.add(ksinr)
        uhrzeit, ort = _zeit_und_ort(tr)
        out.append({
            "source_id": ksinr, "ksinr": ksinr, "gremium": gremium or None,
            "sitzungsdatum": datum,
            "uhrzeit": uhrzeit, "ort": ort,
            "kommune": None,
            "detail_url": base + f"si0057.{ext}?__ksinr={ksinr}",
            "oeffentlich": None, "dokumente": [],
        })
    out.sort(key=lambda s: (s["sitzungsdatum"], s["source_id"]))
    return out


# Der Mandanten-Umschalter der Kopfleiste. KEIN <select> und kein Formular,
# sondern schlichte GET-Links `info.<ext>?__cpanr=<N>` in einem Bootstrap-
# Dropdown (`a.smcfiltermenumandant`) — reine Parameter-Schaltung, kein Cookie,
# kein Zustand (live verifiziert 2026-08-24).
_MANDANT_LINK = re.compile(r"smcfiltermenumandant")
_CPANR_RE = re.compile(r"__cpanr=(\d+)")


def parse_mandanten(html_text: str) -> list:
    """`[(cpanr, Name)]` aus dem Mandanten-Dropdown einer `info`-Maske.

    Die Multi-Mandanten-Portale zeigen in `si0040`, `gr0040` und `kp0041` ohne
    `__cpanr` NUR den Amt-Mandanten. Belegt: eine Gemeindevertretung tagt am 03.09.2026,
    steht in der Beratungsfolge, fehlt im Default-Septemberkalender und
    erscheint erst mit `si0040.asp?__cpanr=21`. Ohne Iteration fehlten damit
    sämtliche künftigen Gemeindesitzungen und sämtliche Gemeinde-Gremien und
    -Personen — und weil die Sitzungsseite ihre Mitglieder-Seitenspalte über
    einen Namensabgleich `sitzungen.json` <-> `gremien.json` einblendet, fiele
    die Spalte dort still weg, ohne dass irgendetwas rot wird.

    Der Eintrag „Alle Mandanten" trägt kein `__cpanr` und ist keiner.
    Reine Funktion, kein Netz."""
    soup = BeautifulSoup(html_text, "html.parser")
    out, gesehen = [], set()
    for a in soup.find_all("a", class_=_MANDANT_LINK):
        m = _CPANR_RE.search(html.unescape(a.get("href") or ""))
        if not m or m.group(1) in gesehen:
            continue
        gesehen.add(m.group(1))
        out.append((m.group(1), _text(a)))
        if len(out) >= MANDANTEN_MAX:
            break
    return out


def list_mandanten(session, cfg) -> list:
    """Die Mandanten dieser Kommune — leer, wo nicht iteriert wird.

    Netz-Shell um `parse_mandanten`. Bewusst an der cfg-Fahne und nicht am
    Vorhandensein eines Dropdowns: eine Stadt auf einem geteilten Host
    listet dort einen FREMDEN Mandanten (ein Nachbaramt); wer das Dropdown blind
    abarbeitete, zöge dessen Gremien unter dem Slug der Stadt ein.

    Ein Fehler beim Abruf ist kein Grund, den ganzen Pass zu kippen: dann läuft
    die Kommune wie bisher nur auf ihrem Amt-Mandanten."""
    if not cfg.get("mandanten_iterieren"):
        return []
    try:
        r = session.get(maske(cfg, "info"), timeout=_timeout(cfg))
        r.raise_for_status()
        r.encoding = "utf-8"
        return parse_mandanten(r.text)
    except Exception as ex:  # noqa: BLE001
        print(f"[{cfg.get('stadt')}] Mandantenliste nicht lesbar: {ex!r}", flush=True)
        return []


def _monate(von: date, bis: date) -> list:
    """Die (Jahr, Monat)-Paare, die das Fenster [von, bis] berührt."""
    out, y, m = [], von.year, von.month
    while (y, m) <= (bis.year, bis.month):
        out.append((y, m))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def list_sitzungen_kuenftig(session, cfg, von: date, bis: date) -> list:
    """Künftige Sitzungen im Fenster [von, bis] über die Monatskalender.

    Netz-Shell (nicht unit-getestet); Monatsfenster und Parser sind rein."""
    ext = cfg.get("ext") or EXT_DEFAULT
    # Der Kalender zeigt ohne `__cpanr` nur den Amt-Mandanten: über ein
    # 90-Tage-Fenster kaum eine künftige Sitzung ohne Iteration, ein Vielfaches
    # mit ihr. Ohne sie fehlten

    # sämtliche Sitzungen der Gemeindevertretungen — und die Sitzungsseite
    # fände ihr Gremium nicht, weil `gr0040` ohne `__cpanr` ebenfalls nur die
    # Amt-Gremien listet. Beide Seiten iterieren deshalb.
    mandanten = list_mandanten(session, cfg)
    gefunden = {}
    for jahr, monat in _monate(von, bis):
        basis = (maske(cfg, "si0040")
                 + f"?__cjahr={jahr}&__cmonat={monat}&__canz=1&__cselect=0")
        abrufe = [(basis, None)] + [(f"{basis}&__cpanr={mid}", name)
                                    for mid, name in mandanten]
        for i, (url, mandant) in enumerate(abrufe):
            # Die Pause steht VOR dem Abruf, nicht dahinter: hinter dem
            # `continue` des Fehlerpfads würde sie ausgerechnet dann
            # übersprungen, wenn das Portal unter Last 429/503 wirft und
            # Entlastung braucht.
            if i:
                time.sleep(random.uniform(0.4, 1.0))
            try:
                r = session.get(url, timeout=_timeout(cfg))
                r.raise_for_status()
                r.encoding = "utf-8"
            except Exception as ex:  # noqa: BLE001
                # Der Amt-Kalender ist der Pflichtteil und wirft weiter; ein
                # einzelner Mandant darf den ganzen Monat nicht mitreissen.
                if i == 0:
                    raise
                print(f"[{cfg.get('stadt')}] Mandanten-Kalender {url} "
                      f"uebersprungen: {ex!r}", flush=True)
                continue
            # Aus welchem Mandanten-Kalender die Zeile kam, IST ihre Kommune —
            # die einzige Stelle, an der der Kalender das erfährt. Ohne sie
            # stünde die Sitzung mit `kommune: None` im Index und fiele im
            # Explorer unter das Amt, während dieselbe Sitzung über den
            # Dokumenten-Pass (Spalte „Mandant") ihre Gemeinde trägt. Aufgelöst
            # wird über dieselbe Karte wie dort, damit beide Wege denselben
            # Namen schreiben.
            kommune = (doktypen.kommune_from_mandant(mandant, cfg.get("mandanten"))
                       if mandant else None)
            for sitzung in parse_kalender_session(r.text, cfg["base"], jahr,
                                                  monat, ext):
                sitzung["kommune"] = kommune
                vorhanden = gefunden.setdefault(sitzung["source_id"], sitzung)
                if kommune and not vorhanden.get("kommune"):
                    vorhanden["kommune"] = kommune
    von_iso, bis_iso = von.isoformat(), bis.isoformat()
    out = [s for s in gefunden.values() if von_iso <= s["sitzungsdatum"] <= bis_iso]
    out.sort(key=lambda s: (s["sitzungsdatum"], s["source_id"]))
    return out


def list_tops(session, cfg, sitzung: dict) -> list:
    """Tagesordnung EINER Sitzung. Netz-Shell um parse_tagesordnung_session.

    Eine Sitzung ohne Detail-URL (synthetische Id einer Mitglieds-Gemeinde-Zeile)
    hat keine abrufbare Tagesordnung -> leere Liste."""
    url = sitzung.get("detail_url")
    if not url:
        return []
    r = session.get(url, timeout=_timeout(cfg))
    r.raise_for_status()
    r.encoding = "utf-8"
    return parse_tagesordnung_session(r.text, cfg["base"],
                                      cfg.get("ext") or EXT_DEFAULT)


def fetch_sitzungsdokument(session, s3, cfg, sitzung, doc, save_local=False):
    """Lädt EIN Sitzungsdokument nach GCS (idempotent über den Objekt-Key).

    Rückgabe-dict: {ok, skipped, error, s3_key, s3_url, bytes, sha256, ...doc}.
    Bereits vorhandene Objekte werden nicht erneut geladen (skipped=True); dann
    fehlt der sha256 (kein Re-Download) — die Änderungserkennung greift nur beim
    tatsächlichen (Neu-)Download."""
    import hashlib
    key = s3util.sitzungsdok_key(cfg["slug"], sitzung["source_id"],
                                 doc["doktyp"], doc["quelle_doc_id"])
    out = {**doc, "s3_key": key, "s3_url": s3util.s3_uri(key),
           "ok": False, "skipped": False, "error": None, "bytes": None, "sha256": None}
    try:
        existing = s3util.object_exists(s3, key)
        if existing and existing > 0:
            out.update({"ok": True, "skipped": True, "bytes": existing})
            return out
        time.sleep(PDF_PAUSE + random.uniform(0, 0.1))
        rp = session.get(doc["pdf_url"], timeout=max(PDF_TIMEOUT, _timeout(cfg)))
        rp.raise_for_status()
        if not rp.content.startswith(b"%PDF"):
            out["error"] = f"kein PDF (ctype={rp.headers.get('content-type')})"
            return out
        s3util.put_pdf_bytes(s3, key, rp.content, metadata={
            "slug": cfg["slug"], "doktyp": doc["doktyp"],
            "sitzung": str(sitzung["source_id"]), "gremium": sitzung.get("gremium") or ""})
        out.update({"ok": True, "bytes": len(rp.content),
                    "sha256": hashlib.sha256(rp.content).hexdigest()})
        if save_local:
            os.makedirs(PDF_DIR, exist_ok=True)
            fn = f"{cfg['slug']}_sitzung_{sanitize(str(sitzung['source_id']))}_{doc['doktyp']}_{doc['quelle_doc_id']}.pdf"
            with open(os.path.join(PDF_DIR, fn), "wb") as f:
                f.write(rp.content)
        return out
    except Exception as ex:
        out["error"] = repr(ex)
        return out


# ---------------------------------------------------------------------------
# Phase 2: Detailseite (vo0050) -> Vorlagennummer + Original-PDF -> S3
# ---------------------------------------------------------------------------
def pick_voname(soup):
    el = soup.find(class_=_cls("voname"))
    t = _text(el)
    return t or None


def _iso(txt: str) -> str:
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", txt or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def _collect_docs(soup):
    """Alle getfile-Dokumente der Detailseite, dedupliziert per id (jedes Dokument
    erscheint als Symbol- UND Text-Link). Behält die Dokumentreihenfolge."""
    by_id = {}
    order = 0
    for a in soup.find_all("a", href=re.compile(rf"getfile{_EXT}\?id=\d+", re.I)):
        did = re.search(r"id=(\d+)", a["href"]).group(1)
        label = _text(a)
        box = a.find_parent(["li", "div", "td", "tr"])
        marker = ""
        if box:
            sym = box.find(class_=re.compile(r"smc-doc-dakurz|smc-doc-symbol|smc_field_danr", re.I))
            marker = _text(sym).upper()
        if did not in by_id:
            by_id[did] = {"id": did, "label": label, "marker": marker, "order": order}
            order += 1
        else:
            if not by_id[did]["label"] and label:
                by_id[did]["label"] = label
            if not by_id[did]["marker"] and marker:
                by_id[did]["marker"] = marker
    return sorted(by_id.values(), key=lambda c: c["order"])


def _pick_vorlage_id(cands, art_raw, voname):
    """Welches der Dokumente ist die eigentliche Vorlage (nicht Anlage)?
    (1) VO-Symbol, (2) Label = Vorlagenart-Wort / enthält Vorlagennummer,
    (3) erstes Nicht-'Anlage', (4) erstes."""
    for c in cands:
        if c["marker"] == "VO":
            return c["id"]
    artword = (art_raw or "").strip().split(" ")[0].lower() if art_raw else ""
    for c in cands:
        ll = c["label"].lower()
        if (artword and ll.startswith(artword)) or (voname and voname.lower() in ll):
            return c["id"]
    for c in cands:
        if not c["label"].lower().startswith("anlage"):
            return c["id"]
    return cands[0]["id"]


def pick_original(soup, art_raw, voname):
    """Rückwärtskompatibel: (doc_id, label) des Original-Vorlagen-PDFs."""
    cands = _collect_docs(soup)
    if not cands:
        return None, None
    vid = _pick_vorlage_id(cands, art_raw, voname)
    c = next(x for x in cands if x["id"] == vid)
    return c["id"], c["label"]


def extract_documents(soup, art_raw, voname):
    """Vorlage + Einzelanlagen in Reihenfolge (Vorlage zuerst, rolle 'vorlage')."""
    cands = _collect_docs(soup)
    if not cands:
        return []
    vid = _pick_vorlage_id(cands, art_raw, voname)
    v = next(c for c in cands if c["id"] == vid)
    docs = [{"rolle": "vorlage", "label": v["label"] or (voname or "Vorlage"),
             "quelle_doc_id": v["id"]}]
    for c in cands:
        if c["id"] == vid:
            continue
        docs.append({"rolle": "anlage", "label": c["label"] or "Anlage",
                     "quelle_doc_id": c["id"]})
    return docs


def _dedup_gremium(head: str) -> str:
    """'Verwaltungsausschuss Verwaltungsausschuss' -> 'Verwaltungsausschuss'."""
    head = re.sub(r"\s+", " ", head).strip()
    n = len(head)
    if n % 2 == 1 and head[: n // 2].strip() == head[n // 2 + 1:].strip():
        return head[: n // 2].strip()
    return head


def _strip_dok_badge(s):
    """Entfernt das angehaengte Dokumentzaehler-Badge ('1 Dok.') am Zeilenende."""
    return re.sub(r"\s+\d+\s+Dok\.?\s*$", "", s).strip()


def parse_beratungen_html(html):
    """Beratungsfolge aus dem HTML von vo0053.asp.

    Jede Beratung steht in einer 'smc-card-*'-Box als Text:
      'DD.MM.YYYY <Gremium> [TOP x.y] (öffentlich|nicht öffentlich) - <Status> [N Dok.]'

    Der Status ist mehrwortig: die Session-Instanzen schreiben ihn mal als
    'Vorberatung', mal als 'zur Vorberatung' / 'zur Beschlussfassung'. Er wird
    bis zum Zeilenende gelesen (ohne das angehaengte 'N Dok.'-Badge) — ein
    Ein-Wort-Muster lieferte fuer die zweite Variante nur das Fuellwort 'zur'.
    """
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for el in soup.find_all(class_=re.compile(r"smc-card-(read|empty)", re.I)):
        t = _text(el)
        # Eine noch nicht terminierte Station steht ohne Datum da
        # (`smc-card-empty`, „Rat der Stadt Melle öffentlich - Entscheidung").
        m = re.match(r"(?:(\d{2}\.\d{2}\.\d{4})\s+)?(.+)", t)
        if not m or not m.group(2).strip():
            continue
        rest = _strip_dok_badge(m.group(2))
        mo = re.search(r"(nicht öffentlich|öffentlich)\s*-\s*(\S.*)$", rest)
        oeff = status = None
        head = rest
        if mo:
            oeff = 0 if mo.group(1).startswith("nicht") else 1
            status = mo.group(2).strip() or None
            head = rest[: mo.start()].strip()
        head = re.sub(r"\bTOP\s+[\d.]+\b", "", head).strip()
        head = _strip_dok_badge(head)
        if not head:
            continue
        out.append({"gremium": _dedup_gremium(head),
                    "sitzungsdatum": _iso(m.group(1)) if m.group(1) else None,
                    "status": status, "beschluss": None, "oeffentlich": oeff})
    return out


def parse_beratungen(session, cfg, kvonr):
    """Beratungsfolge einer Session-Vorlage von vo0053.asp (eigene Seite)."""
    try:
        time.sleep(PDF_PAUSE)
        r = session.get(maske(cfg, "vo0053") + f"?__kvonr={kvonr}",
                        timeout=_timeout(cfg))
        r.raise_for_status()
        r.encoding = "utf-8"
    except Exception:
        return []
    return parse_beratungen_html(r.text)


def fetch(session, s3, cfg, kvonr, detail_url, art_raw, fetch_meta=True, save_local=False):
    """Lädt Vorlage + alle Einzelanlagen einer Session-Vorlage nach S3 (Ordner-pro-
    Vorlage) und liest die Beratungsfolge. Idempotent über das Vorlage-Haupt-PDF.

    Rückgabe (rückwärtskompatibel): PDF-/S3-Felder zeigen auf die VORLAGE; zusätzlich
    res['dokumente'] (alle PDFs mit S3-Keys) und res['beratungen']."""
    import hashlib
    main_key = s3util.doc_key(cfg["slug"], kvonr, 0, "vorlage")
    res = {"ok": False, "skipped": False, "error": None, "vorlagennummer": None,
           "pdf_dateiname": None, "pdf_url": None, "pdf_doc_id": None,
           "dokument_label": None, "s3_key": main_key, "s3_url": s3util.s3_uri(main_key),
           "dokumente": [], "beratungen": []}
    try:
        existing_main = s3util.object_exists(s3, main_key)
        if existing_main and existing_main > 0 and not fetch_meta:
            res.update({"ok": True, "skipped": True})
            return res

        time.sleep(PDF_PAUSE + random.uniform(0, 0.1))
        rd = session.get(detail_url, timeout=_timeout(cfg))
        rd.raise_for_status()
        rd.encoding = "utf-8"
        dsoup = BeautifulSoup(rd.text, "html.parser")
        voname = pick_voname(dsoup)
        res["vorlagennummer"] = voname
        docs = extract_documents(dsoup, art_raw, voname)
        res["beratungen"] = parse_beratungen(session, cfg, kvonr)
        if not docs:
            res["error"] = "kein Original-PDF auf Detailseite"
            return res

        stored = []
        for idx, d in enumerate(docs):
            key = s3util.doc_key(cfg["slug"], kvonr, idx, d["rolle"], d["label"])
            pdf_url = maske(cfg, "getfile") + f"?id={d['quelle_doc_id']}&type=do"
            entry = {"reihenfolge": idx, "rolle": d["rolle"], "label": d["label"],
                     "quelle_doc_id": d["quelle_doc_id"], "pdf_url": pdf_url,
                     "s3_key": key, "s3_url": s3util.s3_uri(key), "bytes": None, "sha256": None}
            existing = s3util.object_exists(s3, key)
            if existing and existing > 0:
                entry["bytes"] = existing
            else:
                time.sleep(PDF_PAUSE)
                try:
                    rp = session.get(pdf_url, timeout=max(PDF_TIMEOUT, _timeout(cfg)))
                    rp.raise_for_status()
                except Exception as ex:
                    if d["rolle"] == "vorlage":
                        res["error"] = f"Vorlage-Download fehlgeschlagen: {ex!r}"
                        return res
                    continue
                if not rp.content.startswith(b"%PDF"):
                    if d["rolle"] == "vorlage":
                        res["error"] = f"kein PDF-Inhalt (ctype={rp.headers.get('content-type')})"
                        return res
                    continue
                s3util.put_pdf_bytes(s3, key, rp.content, metadata={
                    "vorlagennummer": voname or "", "slug": cfg["slug"], "kvonr": kvonr,
                    "rolle": d["rolle"]})
                entry["bytes"] = len(rp.content)
                entry["sha256"] = hashlib.sha256(rp.content).hexdigest()
                if save_local:
                    os.makedirs(PDF_DIR, exist_ok=True)
                    with open(os.path.join(PDF_DIR, f"{cfg['slug']}_{kvonr}_{idx:02d}.pdf"), "wb") as f:
                        f.write(rp.content)
            stored.append(entry)
        res["dokumente"] = stored
        main = next((e for e in stored if e["rolle"] == "vorlage"), stored[0])
        res.update({"pdf_dateiname": f"{kvonr}/{os.path.basename(main['s3_key'])}",
                    "pdf_url": main["pdf_url"], "pdf_doc_id": main["quelle_doc_id"],
                    "dokument_label": main["label"], "s3_key": main["s3_key"],
                    "s3_url": main["s3_url"],
                    "skipped": bool(existing_main), "ok": True})
        return res
    except Exception as ex:
        res["error"] = repr(ex)
        return res


# ---------------------------------------------------------------------------
# Personen-Detailseite (pe0051) -> Anreicherung (Foto/Kontakt) — Phase 2
# ---------------------------------------------------------------------------
# Deutsche Feld-Labels der pe0051-Kontakttabelle -> unser Schema.
_PERSON_FIELD_LABELS = {
    "e-mail": "email", "email": "email",
    "telefon": "telefon", "telefon privat": "telefon", "telefon dienstlich": "telefon",
    "mobil": "mobil", "mobil privat": "mobil", "handy": "mobil",
    "ort": "anschrift", "anschrift": "anschrift", "adresse": "anschrift", "straße": "anschrift",
}


def _obfuscation_css(soup):
    """SessionNet verschleiert Kontaktwerte per CSS (::before/::after + rtl-Umkehr).
    Liefert {span-klasse -> {'before':.., 'after':..}} aus den <style>-Bloecken."""
    css = {}
    for st in soup.find_all("style"):
        for cls, pos, val in re.findall(
                r'\.(smce-dp-[\w-]+)::(before|after)\s*\{\s*content:\s*"([^"]*)"', st.get_text()):
            css.setdefault(cls, {})[pos] = val
    return css


def _reveal_value(cell, css):
    """Klartext einer Wertzelle. Verschleierte Spans (class smce-d-r) werden
    entschluesselt: before+Text+after, danach umgekehrt (die Seite stellt den
    Wert per direction:rtl dar, im DOM steht er also rueckwaerts)."""
    span = cell.find("span", class_=re.compile(r"\bsmce-d-r\b"))
    if span is not None:
        keys = [c for c in span.get("class", []) if c.startswith("smce-dp-")]
        rule = css.get(keys[0], {}) if keys else {}
        # Nur umkehren, wenn tatsaechlich eine ::before/::after-Verschleierung
        # existiert. Ein smce-d-r-Span OHNE CSS-Regel ist unverschleiert -> sein
        # Text darf NICHT umgekehrt werden (sonst wird ein Klartext-Wert zerstoert).
        if rule.get("before") or rule.get("after"):
            combined = rule.get("before", "") + span.get_text() + rule.get("after", "")
            return combined[::-1].strip()
    return _text(cell)


def parse_person_detail(html_text: str, base: str) -> dict:
    """SOMACOS-Personen-Detailseite (pe0051) -> Anreicherung (reine Funktion, kein Netz).

    Liefert {name, foto_url, email, telefon, mobil, anschrift}. Foto/Kontakt kommen
    aus HTML (nicht aus OParl); E-Mail/Telefon sind per CSS-rtl-Trick verschleiert
    und werden hier entschluesselt. Gilt fuer Melle/GMHütte/Bersenbrück und
    alle Portale derselben SOMACOS-Plattform."""
    soup = BeautifulSoup(html_text, "html.parser")
    css = _obfuscation_css(soup)
    out = {"name": None, "foto_url": None, "email": None, "telefon": None,
           "mobil": None, "anschrift": None}
    img = soup.find("img", src=re.compile(r"im/pe\d+\.(?:jpe?g|png)", re.I))
    if img is not None and img.get("src"):
        out["foto_url"] = urljoin(base, img["src"])
    title = _text(soup.find("title"))
    if "|" in title:
        out["name"] = title.split("|", 1)[1].strip() or None
    for row in soup.select("div.smc-table-row"):
        cells = row.find_all(class_=_cls("smc-table-cell"))
        head = next((c for c in cells if "smc-cell-head" in c.get("class", [])), None)
        value = next((c for c in cells if "smc-cell-head" not in c.get("class", [])), None)
        if head is None or value is None:
            continue
        field = _PERSON_FIELD_LABELS.get(_text(head).lower().strip().rstrip(":"))
        if not field:
            continue
        val = _reveal_value(value, css)
        if val and not out.get(field):
            out[field] = val
    return out


# ---------------------------------------------------------------------------
# Gremien-Mitgliederliste (kp0040) -> Personen + Fraktion
# ---------------------------------------------------------------------------
# Die Fraktion steht regulär in der Spalte "Mitgliedschaft". Bohmte lässt diese
# Spalte in ALLEN Gremien leer (live geprüft 2026-08-13, 39 von 39 Mandats-
# trägern ohne Fraktion im Personen-Index) und trägt sie stattdessen in der
# Gruppen-Überschrift über dem jeweiligen Mitglieder-Block. Die Überschriften
# sind sonst reine Rollen ("Ratsvorsitzender", "Ausschussmitglieder") — nur eine
# Zeile, die wirklich eine Fraktion/Gruppe benennt, darf eine liefern; alles
# andere setzt bewusst auf None zurück, sonst erbt der Bürgermeister die
# Fraktion des Blocks über ihm.
_ZAEHLER_SUFFIX = re.compile(r"\s*\(\d+\)\s*$")
_MITGLIED_PRAEFIX = re.compile(r"^mitglied(?:er)?\s+(?:der\s+|des\s+)?", re.I)
# "Fraktion B 90/Die Grünen" / "Gruppe Grüne/UWG"  bzw.  "CDU-Fraktion" / "SPD Fraktion"
_FRAKTION_VORN = re.compile(r"^(?:fraktion|gruppe)\s+(.+)$", re.I)
_FRAKTION_HINTEN = re.compile(r"^(.+?)[-\s](?:fraktion|gruppe)$", re.I)


def fraktion_aus_gruppenzeile(text: str):
    """Fraktion/Gruppe aus einer Gruppen-Überschriftszeile der kp0040-Tabelle.

    None, wenn die Zeile keine Fraktion benennt (Rollen-Überschriften wie
    "Ratsmitglieder", "beratende Mitglieder", "Einzelratsmitglied").
    Beispiele: "Mitglieder der CDU-Fraktion" -> "CDU",
    "Mitglieder der Gruppe Grüne/UWG" -> "Grüne/UWG".
    """
    t = _ZAEHLER_SUFFIX.sub("", " ".join((text or "").split())).strip()
    t = _MITGLIED_PRAEFIX.sub("", t).strip()
    for muster in (_FRAKTION_VORN, _FRAKTION_HINTEN):
        m = muster.match(t)
        if m:
            return m.group(1).strip() or None
    return None


# Eine Amts-Überschrift gilt für den Block unter ihr, und ein Spitzenamt-Block
# ist klein: über alle 15 Portale gemessen (2026-08-24) umfasst er ein bis zwei
# Zeilen (manches Portal führt zwei stellvertretende Bürgermeister). Ein
# längerer Block ist keine Amtsangabe, sondern ein anders gemeintes Layout —
# dann lieber gar kein Amt als ein ganzer Rat voller Bürgermeister.
AMT_UEBERSCHRIFT_MAX = 3

# Der Kern der Spalte „Funktion": ein Vorsitz bzw. eine Sprecherrolle, alles
# dahinter weg. Die Quelle schreibt dort ganze Sätze, mal mit Bindewort
# („Fraktionsvorsitzende der Bündnis 90/DIE GRÜNEN ab 01.10.2023"), mal ohne
# („Fraktionsvorsitzender UWG Melle e.V."). Als Chip neben einem Namen ist das
# unbrauchbar, und die Fraktion steht ohnehin als eigener Chip daneben.
# Greift NUR bei Vorsitz/Sprecher — ein „1. Stellv. Bürgermeister" trägt keinen
# Fraktionsnamen hinter sich her und bleibt unangetastet.
# Gekürzt wird NUR, was einen Fraktions-/Gruppennamen hinter sich herträgt.
# „Vorsitzender des Seniorenbeirats" bleibt ganz — ohne den Zusatz sähe er im
# Rats-Popover aus wie der Ratsvorsitz (Security-Review 2026-08-24).
_FUNKTION_KERN = re.compile(
    r"^((?:(?:\d\.\s*)?(?:stellv\.?|stv\.?|stellvertretende[rns]?)\s+)?"
    r"(?:fraktions|gruppen)(?:vorsitzende[rns]?|vorsitz|sprecher(?:in)?))\b", re.I)

# Deckel je Rollen-Teil. Eine kaputte oder manipulierte Quelle darf die
# Artefakte nicht aufblähen: `gremien.json` und `personen-index.json` gehen
# komplett an jeden Client. Die längste echte Angabe im Bestand hat 46 Zeichen.
ROLLE_TEIL_MAX = 120


def kurz_funktion(text: str) -> str:
    """Die Funktionsangabe ohne ihren Freitext-Schwanz."""
    t = " ".join((text or "").split()).strip()
    m = _FUNKTION_KERN.match(t)
    return m.group(1).strip() if m else t


def amt_aus_gruppenzeile(text: str):
    """Das Amt aus einer Block-Überschrift der kp0040-Tabelle.

    Schwester von `fraktion_aus_gruppenzeile` und bewusst disjunkt zu ihr: eine
    Zeile benennt entweder eine Fraktion („Mitglied CDU-Fraktion") oder ein Amt
    („Bürgermeisterin"), nie beides. Erkannt wird nur ein SPITZENAMT — die
    Vorsitz-Überschriften („Vorsitzender", „Ratsvorsitzender") stehen ohnehin in
    der Spalte „Art der Mitarbeit" der Zeile darunter, und ein Block „Mitglieder"
    ist gar kein Amt."""
    t = " ".join((text or "").split()).strip()
    if not t or fraktion_aus_gruppenzeile(t):
        return None
    a = aemter.amt(t)
    return t if a and a["rang"] <= aemter.RANG_SPITZE_STV else None


def _beendet(tr):
    """Ist diese Zeile eine BEENDETE Mitgliedschaft — und wann endete sie?

    Die kp0040-Seite trägt zwei Tabellen: „Mandatsträger:" und darunter
    „Mitgliedschaft beendet:". Der Parser las beide als amtierend — über alle 15
    Portale erhoben sind das 121 verlinkte Zeilen (Melle 42, Fürstenau 24,
    Bramsche 18, GMH 11 …), die als laufende
    Mitgliedschaft in Gremien-Popover und Mandatsträgerliste standen. Schließen
    konnte sie auch die Snapshot-Mechanik nicht: `close_stale_mitgliedschaften`
    schließt nur, was ein Lauf NICHT mehr sieht — diese Zeilen sieht er jedes Mal.

    Erkannt wird die Zeile an ihrer eigenen Spalte „Ende" (`mgedat`), nicht an der
    Tabelle: die Angabe steht in der Zeile selbst und gilt auch dann, wenn ein
    Portal die Tabellen anders schneidet. Ein beendeter Eintrag OHNE lesbares
    Datum bleibt beendet (`bis=None`) — der Aufrufer setzt dann das Laufdatum,
    wie es `close_stale_mitgliedschaften` täte.

    **Der `__chist=1`-Link zählt seit dem 2026-09-17 NICHT mehr als zweiter
    Beleg.** Er stand hier, weil über die damals 289 beendeten Zeilen beide
    Marker übereinstimmten (erhoben 2026-08-24). Das galt nur, solange ein
    Enddatum ausschließlich Vergangenes meinte. Seit der Kommunalwahl vom
    13.09.2026 tragen die Portale bei AMTIERENDEN Mandatsträgern das künftige
    Periodenende 31.10.2026 ein, der Link erscheint also bei ihnen ebenfalls —
    er sagt „diese Zeile hat ein Enddatum", nicht „sie ist beendet". Gemessen am
    2026-09-17 im Samtgemeinderat Bersenbrück: 18 von 39 Zeilen hingen allein an
    ihm, während der einzige echte Austritt keinen solchen Link trug."""
    zelle = tr.find("td", class_="mgedat") or tr.find("td", attrs={"data-label": "Ende"})
    roh = _text(zelle) if zelle is not None else ""
    m = re.fullmatch(r"(\d{2})\.(\d{2})\.(\d{4})", roh.strip())
    if m:
        return True, f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    # Kein Rückfall auf `__chist=1` mehr (Warum: s. Docstring). Was dort nicht
    # steht, ist der Preis eines Fehlurteils an dieser Stelle: der Aufrufer setzt
    # bei beendet-ohne-Datum das Laufdatum als `bis`, und `s3gremien.build_for_slug`
    # filtert über `bis IS NULL`. Aus einer falsch gelesenen Zelle wird so ein
    # Gremium, das im Index leer dasteht und `aufgeloest: true` trägt.
    return zelle is not None, None


def _fraktion_spalte(text: str):
    """Die Spalte „Mitgliedschaft" — aber nur, wenn dort wirklich eine Fraktion steht.

    Sieben Portale schreiben in diese Spalte stattdessen die FUNKTION: Belm führt
    seine zehn Bürgermeister-Zeilen so, dazu Glandorf,
    Bad Rothenfelde und Melle — 24 Zeilen insgesamt. Daraus wurde ein Chip
    „(Bürgermeister)" neben dem Namen, also dieselbe falsche Tatsachenbehauptung,
    die `normalisiere_partei` an der Parteispalte verhindert. Für die
    Block-Überschrift gilt die Regel seit jeher (`fraktion_aus_gruppenzeile` gibt
    für Rollen-Überschriften None zurück); geprüft wurde nur nie die Spalte."""
    t = (text or "").strip()
    # Manche Portale schreiben die Fraktion samt Rolle hinein: „SPD-Fraktionsvorsitzender“.
    m = _FRAKTION_MIT_ROLLE.match(t)
    if m:
        return m.group(1)
    return None if not t or aemter.amt(t) else t


_FRAKTION_MIT_ROLLE = re.compile(
    r"^(.+?)-(?:Fraktions|Gruppen)(?:vorsitzende[rn]?|sprecher(?:in)?)$", re.I)

# Eine Funktion hinter dem Namen („Max Muster, Ortsbrandmeister“,
# „Erika Beispiel, DRK“). Ausgenommen: Namenszusätze, Initialen („Erika Muster, E.“),
# Namensvorsätze und „Nachname, Vorname“ (vor dem Komma nur ein Wort).
_KEINE_FUNKTION = re.compile(r"^(jun|sen|jr|MdL|MdB|MdEP)\.?$|^\w\.$|"
                             r"^(von|van|de|zu|von der|van der|von und zu)$", re.I)


def _funktion_hinter_namen(name):
    """(Name, Funktion) — die Funktion nur, wenn wirklich eine dahinter steht."""
    teile = (name or "").split(",")
    if len(teile) != 2:
        return name, None
    vorn, hinten = teile[0].strip(), teile[1].strip()
    if len(vorn.split()) < 2 or len(hinten.split()) != 1 or _KEINE_FUNKTION.match(hinten):
        return name, None
    return vorn, hinten


def fraktion_je_person(zeilen_je_gremium) -> dict:
    """{source_id: Fraktion} über ALLE Gremien einer Kommune.

    Bohmte nennt die Fraktion nur am Rat, die Ausschüsse gar keine; wer eine
    Person zuerst sah, bestimmte bisher ihre Fraktion, und das war meist ein
    Ausschuss. Es gewinnt die häufigste Angabe, bei Gleichstand die
    alphabetisch erste, unabhängig von der Reihenfolge der Gremien."""
    from collections import Counter
    # Laufende Zeilen zuerst; beendete nur, wo keine laufende eine Fraktion
    # nennt. Sonst gewänne nach einem Wechsel die alte Fraktion, die öfter in
    # „Mitgliedschaft beendet“ steht.
    laufend, beendet = {}, {}
    for zeilen in zeilen_je_gremium:
        for z in zeilen:
            if z.get("fraktion"):
                ziel = beendet if z.get("beendet") else laufend
                ziel.setdefault(z["source_id"], Counter())[z["fraktion"]] += 1
    return {sid: sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
            for sid, c in {**beendet, **laufend}.items()}


def _funktion_spalte(tr):
    """Die Spalte „Funktion" (`mgfunk`) — per KLASSE, nie per Index.

    Die Tabelle „Mitgliedschaft beendet" trägt zusätzliche von/bis-Zellen; dort
    läge die Funktion an einem anderen Index, und ein Index-Zugriff holte
    stattdessen ein Datum."""
    td = tr.find("td", class_="mgfunk")
    text = _text(td) if td else ""
    return kurz_funktion(text)


def parse_gremium_mitglieder(html_text: str, base: str, clean_name=None,
                             ext: str = EXT_DEFAULT, gremium_art: str = None) -> list:
    """kp0040-Seite -> [{source_id, kpenr, name, fraktion, rolle, detail_url,
    beendet, bis}] (rein, kein Netz).

    Spalten: Name | Mitgliedschaft(=Fraktion) | Art der Mitarbeit | Funktion.
    Zwischen-Überschriften (Zeile mit genau einer Zelle) tragen den aktuellen Block.

    **Der Personenlink ist optional.** Über alle 15 Portale erhoben (2026-08-24)
    tragen 281 von 2.384 Mitgliederzeilen KEIN `pe0051.asp?__kpenr=<N>`; erkannt
    wird eine Mitgliederzeile deshalb an ihrer Namenszelle (`data-label="Name"`,
    je nach Portal mit der Klasse `pename` ODER `pelink`), nicht am Link. Wer
    keine `kpenr` hat, bekommt als `source_id` den sanitierten Namen — dasselbe
    Schema wie bei regisafe, mit demselben Preis: die Id ist stabil,
    solange die Quelle den Namen nicht umschreibt. `kpenr`/`detail_url` bleiben
    dann leer; es gibt keine Detailseite, also auch kein Foto und keine Anschrift.

    **`beendet`/`bis` trennen die zweite Tabelle ab** („Mitgliedschaft beendet:",
    s. `_beendet`) — ohne sie stünden 121 verlinkte und 168 linklose ausgeschiedene
    Mitglieder als amtierend in Popover und Mandatsträgerliste.

    **Achtung, die Zell-Indizes lügen.** SessionNet rendert Mobil-Duplikate mit
    (`smc-table-cell-block-991`), sodass eine Zeile 4 bis 6 `<td>` hat: `tds[3]`
    ist die Spalte „Art der Mitarbeit", NICHT „Funktion" — die liegt auf
    `mgfunk` und wird per Klasse geholt (`_funktion_spalte`).

    **Die Rolle sammelt alle vier Träger** (Spalte „Art der Mitarbeit", Spalte
    „Funktion", Block-Überschrift, Namenspräfix) kommagetrennt ein, weil jedes
    Portal ein anderes davon pflegt; `aemter.amt` splittet an „," und nimmt das
    ranghöchste. Überschrift und Namenspräfix kommen nur dazu, wenn die Spalten
    nicht ohnehin schon ein Spitzenamt nennen — sonst stünde in Bohmte
    „Bürgermeister, Bürgermeister".

    **Vorrang: die Spalte gewinnt.** Sie ist die explizite Angabe am einzelnen
    Menschen, die Überschrift gilt für einen ganzen Block und ist nur der
    Rückfall für Portale, die die Spalte leer lassen (Bohmte). Melle zeigt,
    warum das nicht umgekehrt sein darf: dort steht über einem Block "Mitglied
    UWG e. V. Fraktion", während die Spalte "UWG-Melle" sagt.

    `clean_name` putzt Anreden/Titel aus dem Anzeigenamen (der Aufrufer kennt
    diese Regel, `scrape_stammdaten.clean_person_name`); ohne bleibt der Name roh.
    """
    soup = BeautifulSoup(html_text, "html.parser")
    clean_name = clean_name or (lambda n: n)
    out, seen, block_fraktion = [], set(), None
    block_amt, block_offen = None, []

    def _block_schliessen():
        """Das Amt der Überschrift nachtragen — oder den Block verwerfen.

        Erst am Blockende steht fest, wie lang er ist. Wer stattdessen beim
        Zählen kappt, gibt den ersten drei Zeilen eines großen Blocks das Amt
        trotzdem — bis zu drei reale Personen wären fälschlich Bürgermeister."""
        if block_amt and 0 < len(block_offen) <= AMT_UEBERSCHRIFT_MAX:
            for eintrag in block_offen:
                if block_amt not in eintrag["_teile"]:
                    eintrag["_teile"].append(block_amt)
        block_offen.clear()

    for tr in soup.find_all("tr"):
        namenszelle = tr.find("td", attrs={"data-label": "Name"})
        if namenszelle is None or not _text(namenszelle):
            zellen = tr.find_all(["th", "td"])
            if len(zellen) == 1 and _text(zellen[0]):
                _block_schliessen()
                block_fraktion = fraktion_aus_gruppenzeile(_text(zellen[0]))
                block_amt = amt_aus_gruppenzeile(_text(zellen[0]))
            continue
        a = namenszelle.find("a", href=re.compile(rf"pe0051{_EXT}\?__kpenr=", re.I))
        m = re.search(r"__kpenr=(\d+)", a["href"]) if a else None
        kpenr = m.group(1) if m else None
        tds = tr.find_all("td")
        if len(tds) < 2:
            continue
        # Wilhelmshaven markiert Mitgliedschaften aufgelöster Fraktionen und
        # Parteien mit „Historisch" als Art der Mitarbeit, unter „Mandatsträger:"
        # und ohne Ende-Spalte (22 Zeilen in 4 Gremien, 2026-09-28). Ein Datum
        # gibt es nicht; die Zeile entfällt, statt ein Ende zu erfinden.
        if len(tds) > 3 and _text(tds[3]).strip().lower() == "historisch":
            continue
        roh_name, funktion_im_namen = _funktion_hinter_namen(_text(namenszelle))
        teile = []
        # Ein Amt in der Spalte „Mitgliedschaft" ist keine Fraktion
        # (`_fraktion_spalte`), wohl aber die Rolle: Belm „Bürgermeister",
        # ein Kreisportal „Landrat".
        mitgliedschaft = _text(tds[1]).strip()
        # Nur Spitzenämter: ein „SPD-Fraktionsvorsitzender“ dort ist
        # die Fraktion, und der Vorsitz steht ohnehin am Fraktionsgremium.
        amt_spalte = (mitgliedschaft if mitgliedschaft
                      and (x := aemter.amt(mitgliedschaft))
                      and x["rang"] <= aemter.RANG_SPITZE_STV else "")
        for wert in (_text(tds[3]) if len(tds) > 3 else "", _funktion_spalte(tr), amt_spalte):
            wert = wert[:ROLLE_TEIL_MAX].strip()
            if wert and wert not in teile:
                teile.append(wert)
        if funktion_im_namen and funktion_im_namen not in teile:
            teile.append(funktion_im_namen)
        name = clean_name(roh_name)
        source_id = kpenr or sanitize(name)
        # `sanitize` behaelt nur [A-Za-z0-9._-] und liefert fuer einen Rest ohne
        # solche Zeichen den Platzhalter „vorlage" — zwei solche Zeilen truegen
        # dieselbe Id und verschmoelzen zu EINER Person. Dann lieber keine Zeile.
        if not kpenr and source_id == sanitize(""):
            continue
        beendet, bis = _beendet(tr)
        eintrag = {
            "kpenr": kpenr,
            "source_id": source_id,
            "name": name,
            "beendet": beendet,
            "bis": bis,
            "fraktion": _fraktion_spalte(_text(tds[1])) or block_fraktion or None,
            "detail_url": base + f"pe0051.{ext}?__kpenr={kpenr}" if kpenr else None,
            "_teile": teile,
        }
        # Überschrift und Namenspräfix sind der Rückfall für die Portale, die
        # das Amt nicht in eine Spalte schreiben. Die Überschrift trägt der
        # Block nach (s. _block_schliessen), der Name steht sofort fest.
        if not any((x := aemter.amt(t)) and x["rang"] <= aemter.RANG_SPITZE_STV
                   for t in teile):
            block_offen.append(eintrag)
            aus_name = aemter.amt_aus_name(
                roh_name, bis_rang=aemter.RANG_RATSVORSITZ if gremium_art == "Rat" else None)
            if aus_name and aus_name not in teile:
                teile.append(aus_name)
        out.append(eintrag)
    _block_schliessen()

    # Die LAUFENDE Zeile hat Vorrang vor der beendeten derselben Rolle: acht
    # Menschen sind nach einer Unterbrechung zurückgekehrt und stehen in beiden
    # Tabellen (Bramsche 2, GMH 1). In der DB ist
    # (Person, Gremium, Rolle) eindeutig, es kann also nur eine von beiden geben —
    # und wer heute im Rat sitzt, darf nicht als ausgeschieden erscheinen. Der
    # Vorrang hängt bewusst NICHT an der Reihenfolge im HTML.
    fertig, seen = [], set()
    for eintrag in sorted(out, key=lambda e: e["beendet"]):
        rolle = ", ".join(eintrag.pop("_teile")) or "Mitglied"
        key = (eintrag["source_id"], rolle)
        if key in seen:
            continue
        seen.add(key)
        fertig.append({**eintrag, "rolle": rolle})
    return fertig


def _worker(cfg, row, artmap, fetch_meta, save_local):
    sess = getattr(_TL, "s", None)
    if sess is None:
        sess = _TL.s = make_session()
    cli = getattr(_TL, "c", None)
    if cli is None:
        cli = _TL.c = s3util.get_client()
    res = fetch(sess, cli, cfg, row["source_id"], row["detail_url"],
               artmap.get(row["id"], ""), fetch_meta=fetch_meta, save_local=save_local)
    return row["id"], res


def run(cfg, start_date: date, workers=WORKERS, save_local=False):
    """Initial-Load einer Stadt: Liste + Detail + PDF -> DB + S3."""
    conn = store.connect()
    store.init_db(conn)
    session = make_session()
    print(f"[{cfg['stadt']}] do0040 ab {start_date} (smcadat={jdn(start_date)}) ...", flush=True)
    records = list_vorlagen(session, cfg, start_date)
    print(f"[{cfg['stadt']}] Vorlagen im Fenster: {len(records)}", flush=True)
    store.upsert_meta(conn, records.values())
    artmap = {rid: rec.get("_art_raw", "") for rid, rec in records.items()}

    pending = store.pending_pdf_rows(conn, cfg["slug"])
    total = len(pending)
    print(f"[{cfg['stadt']}] Phase 2: {total} ohne S3-PDF", flush=True)
    done = up = sk = 0
    errors = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker, cfg, r, artmap, True, save_local) for r in pending]
        for fut in as_completed(futs):
            rid, res = fut.result()
            done += 1
            if res["ok"]:
                if res.get("vorlagennummer"):
                    conn.execute("UPDATE vorlagen SET vorlagennummer=? WHERE id=?",
                                 (res["vorlagennummer"], rid))
                store.update_pdf(conn, rid, res)
                sk += 1 if res["skipped"] else 0
                up += 0 if res["skipped"] else 1
                if done % 20 == 0:
                    conn.commit()
            else:
                errors.append((rid, res["error"]))
            if done % 25 == 0 or done == total:
                print(f"  {done}/{total} neu={up} skip={sk} fehler={len(errors)}", flush=True)
    conn.commit()

    n = conn.execute("SELECT COUNT(*) FROM vorlagen WHERE slug=?", (cfg["slug"],)).fetchone()[0]
    nos3 = conn.execute("SELECT COUNT(*) FROM vorlagen WHERE slug=? AND s3_key IS NULL",
                        (cfg["slug"],)).fetchone()[0]
    print(f"[{cfg['stadt']}] fertig: {n} in DB, {nos3} ohne S3-PDF, {len(errors)} Fehler", flush=True)
    for rid, err in errors[:20]:
        print(f"   FEHLER {rid}: {err}", flush=True)
    conn.close()
    return errors


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("slug", choices=list(CITIES))
    ap.add_argument("--since", default=None, help="Von-Datum YYYY-MM-DD (Default: heute-92)")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--local", action="store_true")
    a = ap.parse_args()
    start = date.fromisoformat(a.since) if a.since else (date.today() - timedelta(days=92))
    run(CITIES[a.slug], start, a.workers, a.local)
