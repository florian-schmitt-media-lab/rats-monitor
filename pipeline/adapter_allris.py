#!/usr/bin/env python3
"""Adapter für ALLRIS classic (CC e-gov 3.9.5) — Landkreis Osnabrück (kis.lkos.de).

Das RIS des Landkreises läuft NICHT auf OParl/SOMACOS, sondern auf dem
klassischen ALLRIS (ASP, `*_r.asp`-Seiten, IIS, Encoding ISO-8859-1). Kein Gate,
kein OParl-Endpoint (die OParl-URLs liefern 404). Erreichbar ohne Cookies; die
robots.txt fehlt (404), der Abruf ist also erlaubt (docs/robots-befund.md).

Seiten-/URL-Muster (verifiziert an kis.lkos.de):
- si018_r.asp                : Sitzungs-Übersicht (dataTable, VOLLE ISO-Daten je
                              Zeile, Detail-Link to010_r.asp?SILFDNR=<n>). Liefert
                              per Default ein rollendes ~12-Monats-Fenster in EINEM
                              Request (kein Blättern). Bevorzugt vor der Kalender-
                              Druckansicht si010_r, deren Tag-Raster KEINE vollen
                              Daten je Zeile trägt (nur Tag-des-Monats).
- to010_r.asp?SILFDNR=<n>    : Sitzungsdetail/Tagesordnung. Enthält Gremium+Datum
                              (h1/#sidatum), Status (#sistat), die Sitzungs-PDFs
                              (Einladung/Tagesordnung/Niederschrift, do027-Links)
                              und je TOP die Vorlage (vo020_r.asp?VOLFDNR=<n> +
                              Vorlagennummer + TOP-Betreff).
- vo020_r.asp?VOLFDNR=<n>    : Vorlagen-Detail. Betreff (#vobetreff), Art (#voart),
                              Federführung (#voamt), Vorlage-PDF (do027-DOLFDNR) +
                              Anlagen (___tmp-Token-Links) + Beratungsfolge-Tabelle.
- do027.asp?DOLFDNR=<id>&options=64 : PDF-Download (302 -> ___tmp/<token>/<id>.pdf).
                              Der tmp-Token ist NICHT stabil -> stabile Dokument-ID
                              ist die DOLFDNR (bzw. bei Anlagen ohne DOLFDNR der
                              sanitierte Anlagen-Dateiname/-Index).
- kp041.asp                 : Gesamtliste der Mandatsträger (Name + Herkunft/Fraktion,
                              Detail kp020_r.asp?KPLFDNR=<n>).
- kp020_r.asp?KPLFDNR=<n>   : Personendetail (Foto images/kp/kp<n>.jpg, Telefon,
                              E-Mail (HTML-entity-obfuskiert), Anschrift, Beruf,
                              Gremienmitgliedschaften mit "seit DD.MM.YYYY").

Andere ALLRIS-classic-Portale haben `_r`-Masken und das Layout wie lkos, oder
Masken OHNE `_r` und ein älteres Layout: Kopf als `td.kb1`-Beschriftungstabelle,
Dokumente als do027-POST-Formulare, Überschrift in `#risname h1`. Manche haben
kein si018 (404): die Sitzungen kommen dort aus dem vCalendar-Export der
Kalendermaske (Registry `sitzungen_quelle: "ics"`). Die Parser erkennen das
Layout an der Seite selbst, die Registry nennt nur Suffix und Kalendermaske.
Manches Portal verlangt vor dem ersten do027-Download eine ASP-Sitzung (sonst
200 mit `noauth.asp`), deshalb lädt jeder Pass vorher eine Seite derselben Session.

freigabedatum: ALLRIS führt auf vo020 KEIN Vorlagen-/Freigabedatum. Wir
approximieren es mit dem Sitzungstermin der (ersten) Sitzung, in deren
Tagesordnung die Vorlage auftaucht — konsistent zur Explorer-Sortierung.

Nur lokale Libs: requests + BeautifulSoup. Keine externen Scraping-Dienste.
"""
import os
import re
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
import doktypen
import zeitbudget
from scrape_vorlagen import IST_SITZUNGSZEILE, make_session, sanitize
from adapter_session import normalize_art, _text, _cls

QUELLE = "allris"
# Die to010_r-Sitzungsdokumente tragen KEIN Freigabedatum (ALLRIS liefert nur den
# Sitzungstermin) -> scrape_incremental darf die Alarm-Recency auf das
# Sitzungsdatum stuetzen. Session setzt das Flag nicht (Default True).
SITZUNGSDOK_HAT_FREIGABEDATUM = False
REQUEST_PAUSE = 0.25
PDF_PAUSE = 0.25
WORKERS = 4
RETRIES = 3                # transiente Netz-/5xx-Retries (ohne portalspezifische 503-Behandlung)
VORLAGE_HORIZON_DAYS = 60  # Fenster bis heute+N für kommende Sitzungen (Vorlagen)
SITZUNGSDOK_VORLAUF_TAGE = 30  # Vorlauf für Einladung/TO künftiger Sitzungen (s. _vorlauf_sitzungen)
ROOT = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.path.join(ROOT, "pdfs")

# Registry. Ohne weitere Angaben gilt, was lkos braucht:
# - `maske_suffix` (Default "_r"): Portale im älteren Layout führen to010/vo020/kp020
#   OHNE `_r`; die `_r`-Varianten antworten dort mit „Zugriff verweigert" (HTTP 200).
#   kp041 und do027 tragen nie ein Suffix.
# - `sitzungen_quelle` (Default "si018"): "ics" = die Sitzungen kommen aus dem
#   vCalendar-Export der Kalendermaske `kalender_maske`, weil si018 dort 404 liefert.
# - `kommune_namen`: die Mitgliedsgemeinden eines Amtes (Kommune-Split über den
#   Ortsnamen am Ende des Gremiumnamens, `doktypen.kommune_aus_suffix`).
CITIES = {
    "lkos": {"slug": "lkos", "stadt": "Landkreis Osnabrück",
             "base": "https://kis.lkos.de/bi/"},
}

_TL = threading.local()


def maske(cfg, name: str) -> str:
    """Absolute URL einer ALLRIS-Maske mit dem Suffix des Portals
    („to010" -> „…/to010_r.asp" bei lkos, „…/to010.asp" bei `maske_suffix: ""`)."""
    return cfg["base"] + name + cfg.get("maske_suffix", "_r") + ".asp"


def kommune_fuer_gremium(cfg, gremium: str) -> str:
    """Die Kommune einer Sitzung, Vorlage oder Mitgliedschaft nach ihrem Gremium.

    EINE Regel für alle Speisewege (Sitzungen, Vorlagen, Sitzungsdokumente,
    Stammdaten): in einem Amtsportal endet der Gremiumname auf der Gemeinde
    („Gemeindevertretung Musterdorf"); Amtseigenes und alles ohne Treffer fällt
    auf das Portal, ebenso was die Registry unter `amtseigen` nennt (ein
    Verband, dessen Name auf einer Gemeinde endet). Ohne `kommune_namen` ist
    das immer `cfg["stadt"]`."""
    return doktypen.kommune_aus_suffix(gremium, cfg.get("kommune_namen") or (), cfg["stadt"],
                                       cfg.get("amtseigen", ()))


def _iso(txt: str):
    """Erstes DD.MM.YYYY in txt -> ISO YYYY-MM-DD (None, falls keins)."""
    m = re.search(r"(\d{2})\.(\d{2})\.(\d{4})", txt or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def _zeitraum(txt: str):
    """Zeitraum-Zelle einer Mitgliedschaft -> (von, bis) als ISO-Daten.

    lkos und das ältere Layout zeigen nur Laufendes („seit DD.MM.YYYY"),
    andere Portale die ganze Historie („DD.MM.YYYY - DD.MM.YYYY"). Ein einzelnes
    Datum hinter „bis" ist ein Ende, jedes andere ein Beginn."""
    daten = re.findall(r"(\d{2})\.(\d{2})\.(\d{4})", txt or "")
    iso = [f"{j}-{m}-{t}" for t, m, j in daten]
    if len(iso) >= 2:
        return iso[0], iso[1]
    if iso and re.match(r"\s*bis\b", txt, re.I):
        return None, iso[0]
    return (iso[0] if iso else None), None


def _falte_perioden(mits: list) -> list:
    """Perioden derselben (Gremium, Rolle) zu einer Mitgliedschaft falten.

    `bis` wie bei `adapter_oparl._falte_perioden`: nur, wenn KEINE Periode mehr
    offen ist (dann die späteste). Ungefaltet entschiede die Seitenreihenfolge
    (`scrape_stammdaten` übernimmt je (Gremium, Rolle) die erste Zeile), und ein
    wiedergewähltes Ratsmitglied sähe mit dem Ende seiner ersten Periode
    ausgeschieden aus.

    **Anders als OParl bleibt `von` bei mehreren Perioden leer.** Der früheste
    Beginn behauptete eine durchgehende Mitgliedschaft über die Lücken hinweg,
    und neben dem Quell-Ende schaltete er in `gremien_besetzung` die
    Rekonstruktion alter Stichtage frei (Anna Weber stünde 2012 im Rat). Ohne
    `von` fällt das Gremium dort auf die eigene Beobachtung zurück."""
    out, nach_rolle = [], {}
    for m in mits:
        key = (m["gremium"], m["rolle"])
        treffer = nach_rolle.get(key)
        if treffer is None:
            nach_rolle[key] = dict(m)
            out.append(nach_rolle[key])
            continue
        treffer["von"] = None
        treffer["perioden"] = treffer.get("perioden", 1) + 1
        if treffer["bis"] is None or m["bis"] is None:
            treffer["bis"] = None
        else:
            treffer["bis"] = max(treffer["bis"], m["bis"])
    return out


def _mitgliedschaften_und_fraktion(out: dict, zeilen: list, stichtag) -> dict:
    """`zeilen` = [(mitgliedschaft, ist_fraktion)] in Seitenreihenfolge.

    Die Fraktion ist die erste LAUFENDE Fraktions-Mitgliedschaft, nicht der erste
    Fraktions-Link: dort steht sonst womöglich eine Fraktion von vor 15 Jahren.
    Läuft keine, bleibt sie leer (der Aufrufer fällt auf die Herkunft aus kp041
    zurück).

    Mandate der NEUEN Wahlperiode („seit 01.11.2026", nach der Wahl schon
    eingetragen) regelt `store.ohne_kuenftige_neben_bestand`: neben einer
    begonnenen Periode derselben Rolle fallen sie bis zu ihrem Beginn weg (gefaltet
    mit 2016 ergäbe „seit 01.11.2026" ein Mandat 2016–offen), allein bleiben sie
    stehen, und `store.laufend_am` hält sie bis zum Beginn aus jeder Ansicht.
    Bis zum 2026-10-02 fielen auch die allein stehenden weg, und Erstgewählte
    wurden gar nicht angelegt (`nur_kuenftig`)."""
    stichtag = stichtag or date.today().isoformat()
    behalten = store.ohne_kuenftige_neben_bestand(
        [m for m, _ in zeilen], stichtag, lambda m: (m["gremium"], m["rolle"]))
    zeilen = [(m, ist) for m, ist in zeilen if any(m is b for b in behalten)]
    out["mitgliedschaften"] = _falte_perioden([m for m, _ in zeilen])
    fraktionen = {m["gremium"] for m, ist in zeilen if ist}
    out["fraktion"] = next((m["gremium"] for m in out["mitgliedschaften"]
                            if m["gremium"] in fraktionen
                            and store.laufend_am(m["bis"], stichtag, von=m["von"])), None)
    return out


def _oeffentlich_from(text: str):
    """„öffentlich" und „öffentlich/nichtöffentlich" -> 1, „nichtöffentlich" -> 0.

    Der gemischte Status ist der Normalfall jeder Ratssitzung (es gibt einen
    öffentlichen Teil); als 0 gelesen stünde im Frontend „Nichtöffentliche
    Sitzung". Der Anfang entscheidet."""
    t = (text or "").strip().lower()
    if t.startswith("öffentlich"):
        return 1
    if t.startswith(("nichtöffentlich", "nicht öffentlich")):
        return 0
    return None


def _clean_html(html_text: str) -> str:
    """Behebt einen ALLRIS-Markup-Defekt: `<td class="toanlagen>` (fehlendes
    schließendes Anführungszeichen) korrumpiert den html.parser für TOP-Zeilen mit
    Anlagen. Ergänzt das Zeichen NUR bei einem einzelnen, unquotierten Klassennamen
    (valides `class="a b">` matcht nicht, weil dort ein `"` vor dem `>` steht)."""
    return re.sub(r'(<td class="[\w-]+)>', r'\1">', html_text or "")


def _soup(html_text: str) -> BeautifulSoup:
    return BeautifulSoup(_clean_html(html_text), "html.parser")


# ---------------------------------------------------------------------------
# Slice A: Sitzungs-Übersicht (si018_r) -> Sitzungen im Fenster
# ---------------------------------------------------------------------------
def parse_sitzungen(html_text: str, cfg, start_date: date, end_date: date):
    """si018_r-Übersicht -> Liste der Sitzungen mit Tagesordnung im [start..end]-Fenster.

    Nur Zeilen mit to010_r-Detaillink sind erfasste Sitzungen (GmbH-/Aufsichtsrats-
    Termine ohne öffentliche Tagesordnung tragen keinen Link -> übersprungen). Reine
    Funktion (kein Netz). oeffentlich ist hier None (steht erst auf to010)."""
    soup = _soup(html_text)
    lo, hi = start_date.isoformat(), end_date.isoformat()
    out = []
    for tr in soup.find_all("tr"):
        a = tr.find("a", href=re.compile(r"to010_r\.asp\?SILFDNR=\d+", re.I))
        if a is None:
            continue
        sil = re.search(r"SILFDNR=(\d+)", a["href"]).group(1)
        tds = tr.find_all("td")
        datum = _iso(_text(tds[0]) if tds else _text(tr))
        if not datum or datum < lo or datum > hi:
            continue
        out.append({
            "source_id": sil, "silfdnr": sil,
            "gremium": _text(a), "sitzungsdatum": datum,
            "oeffentlich": None, "kommune": cfg["stadt"],
            "detail_url": cfg["base"] + f"to010_r.asp?SILFDNR={sil}",
        })
    return out


# ---------------------------------------------------------------------------
# Slice B: Tagesordnung (to010_r) -> Kopf + Sitzungsdokumente + Vorlagen-Basis
# ---------------------------------------------------------------------------
def _do027_url(base: str, dolfdnr: str) -> str:
    return base + f"do027.asp?DOLFDNR={dolfdnr}&options=64"


def _kb_zelle(soup, beschriftung: str):
    """Älteres Layout: der Wert neben der Beschriftungs-
    zelle `td.kb1` („Gremium:", „Datum:", „Vorlage-Art:" ...) oder None."""
    for td in soup.find_all("td", class_=_cls("kb1")):
        if _text(td).rstrip(":").strip().lower() == beschriftung.lower():
            return td.find_next_sibling("td")
    return None


def _altes_layout(soup) -> bool:
    """Erkennt das ältere ALLRIS-Layout: kein `h1.title`,
    Kopfdaten als beschriftete Tabelle (`td.kb1`), Dokumente als Formulare."""
    return soup.select_one("h1.title") is None and soup.find("td", class_=_cls("kb1")) is not None


def _alt_titel(soup) -> str:
    """Überschrift des älteren Layouts („Vorlage - 2025/150", „Sitzungsteilnehmer
    - Bernd Albers"); der Container heißt `risname` oder `risname_raw`."""
    h1 = soup.select_one("#risname h1, #risname_raw h1")
    return _text(h1) if h1 else ""


def _formular_dokumente(soup):
    """do027-Formulare der Kopf-Box (`td.me1`) im älteren Layout -> [(label, DOLFDNR)].

    Nur die Kopf-Box: ein do027-Formular in einer TOP-Zeile (manches Portal hängt
    dort die Niederschrift der VORSITZUNG an) gehört nicht zu dieser Seite."""
    out = []
    for box in soup.find_all("td", class_=_cls("me1")):
        for form in box.find_all("form", action=re.compile(r"^do027\.asp", re.I)):
            dol = form.find("input", attrs={"name": "DOLFDNR"})
            sub = form.find("input", attrs={"type": "submit"})
            if dol is None or not (dol.get("value") or "").isdigit():
                continue
            label = ((sub.get("value") if sub is not None else "") or "").strip()
            if dol["value"] not in {d for _, d in out}:
                out.append((label, dol["value"]))
    return out


_VO_LINK_RE = re.compile(r"(vo020(?:_r)?\.asp)\?VOLFDNR=(\d+)", re.I)


def _top_betreff_zelle(tr):
    """Betreff-Zelle einer TOP-Zeile: `td.tobetreff` (lkos-Layout), im
    älteren Layout die vierte Zelle der Zeile."""
    bet = tr.find("td", class_=_cls("tobetreff"))
    if bet is not None:
        return bet
    tds = tr.find_all("td", recursive=False)
    return tds[3] if len(tds) > 3 else None


def parse_tagesordnung(html_text: str, base: str) -> dict:
    """to010_r-Seite -> {gremium, sitzungsdatum, oeffentlich, dokumente, vorlagen}.

    - Kopf: Gremium (h1.title ohne den angehängten " - DD.MM.YYYY"), Datum
      (#sidatum), Öffentlichkeit (#sistat).
    - Sitzungsdokumente: die do027-Links im Dokumente-Panel (Einladung/Tagesordnung/
      Niederschrift ...), via doktypen.classify_sitzungsdoktyp klassifiziert; quelle_doc_id =
      DOLFDNR (stabil), pdf_url = do027 mit options=64.
    - Vorlagen: je TOP-Zeile der Vorlagen-Link (vo020_r, VOLFDNR) + Vorlagennummer +
      TOP-Betreff. Reine Funktion (kein Netz)."""
    soup = _soup(html_text)
    if _altes_layout(soup):
        gr = _kb_zelle(soup, "Gremium")
        gremium = _text(gr) if gr else ""
        sitzungsdatum = _iso(_text(_kb_zelle(soup, "Datum")))
        oeff = _oeffentlich_from(_text(_kb_zelle(soup, "Status")))
        roh_docs = _formular_dokumente(soup)
    else:
        h1 = _text(soup.select_one("h1.title"))
        gremium = re.sub(r"\s*[-–—]\s*\d{2}\.\d{2}\.\d{4}\s*$", "", h1).strip()
        sidatum = soup.find(id="sidatum")
        sitzungsdatum = _iso(_text(sidatum)) if sidatum else _iso(h1)
        oeff = _oeffentlich_from(_text(soup.find(id="sistat")))
        panel = soup.find(id="dokumenteHeaderPanel")
        roh_docs = [(_text(a), re.search(r"DOLFDNR=(\d+)", a["href"]).group(1))
                    for a in (panel.find_all("a", href=re.compile(r"do027\.asp\?DOLFDNR=\d+", re.I))
                              if panel else [])]

    dokumente = []
    for label, dolfdnr in roh_docs:
        dokumente.append({
            "doktyp": doktypen.classify_sitzungsdoktyp(label),
            "status": doktypen.protokoll_status(label), "label": label,
            "quelle_doc_id": dolfdnr, "pdf_url": _do027_url(base, dolfdnr),
            "freigabedatum": None, "oeffentlich": oeff,
        })

    vorlagen, seen = [], set()
    for a in soup.find_all("a", href=_VO_LINK_RE):
        m = _VO_LINK_RE.search(a["href"])
        volfdnr = m.group(2)
        if volfdnr in seen:
            continue
        seen.add(volfdnr)
        tr = a.find_parent("tr")
        bet = _top_betreff_zelle(tr) if tr else None
        vorlagen.append({
            "volfdnr": volfdnr, "vorlagennummer": _text(a) or None,
            "betreff": _text(bet) if bet else None,
            "detail_url": base + f"{m.group(1)}?VOLFDNR={volfdnr}",
        })

    return {"gremium": gremium, "sitzungsdatum": sitzungsdatum,
            "oeffentlich": oeff, "dokumente": dokumente, "vorlagen": vorlagen}


# ---------------------------------------------------------------------------
# Slice B2: Tagesordnung je TOP + Kalender künftiger Sitzungen
# ---------------------------------------------------------------------------
_PRAEFIX_OEFF = {"Ö": True, "N": False}


def _alt_top_nummer_zelle(tr):
    """Älteres Layout: eine TOP-Zeile beginnt mit `td.text4`, darin der Link auf
    den Beschluss des TOPs (`…TOLFDNR=<n>`) mit der Nummer als Text. Zeilen ohne
    diesen Link (etwa eine Zusatzzeile mit der Niederschrift der Vorsitzung) sind
    keine TOPs."""
    tds = tr.find_all("td", recursive=False)
    if not tds or "text4" not in (tds[0].get("class") or []):
        return None
    a = tds[0].find("a", href=re.compile(r"TOLFDNR=\d+", re.I))
    return tds[0] if a is not None else None


def parse_tops_tagesordnung(html_text: str) -> list:
    """to010_r-Seite -> Tagesordnung im B1-Schema (rein, kein Netz).

    Die Nummer kommt aus dem `<a>` IN `td.tonr`, nicht aus der Zelle: die trägt
    zusätzlich einen Tooltip-Span „Auswählen", der sonst im Index landete.

    Öffentlichkeit steckt im Nummern-Präfix („Ö"/„N"). ALLRIS ist die einzige
    Familie, die nichtöffentliche TOPs überhaupt zeigt — maskiert, mit dem
    wörtlichen Betreff „(nichtöffentlich)". Der bleibt so stehen: nichts
    nachladen, nichts erfinden.

    Eine künftige Sitzung ohne freigegebene Tagesordnung liefert die
    „Keine Information verfügbar"-Seite mit HTTP 200 und ohne TOP-Zeilen ->
    leere Liste, kein Wurf."""
    soup = _soup(html_text)
    out = []
    for tr in soup.find_all("tr"):
        nr_cell = tr.find("td", class_=_cls("tonr")) or _alt_top_nummer_zelle(tr)
        if nr_cell is None:
            continue
        a_nr = nr_cell.find("a")
        # Das ältere Layout setzt „Ö&nbsp;1" — im Index soll „Ö 1" stehen wie bei lkos.
        nummer = (_text(a_nr) if a_nr is not None else _text(nr_cell)).replace("\xa0", " ")
        bet = _top_betreff_zelle(tr)
        vo = tr.find("a", href=_VO_LINK_RE)
        m = re.match(r"^([ÖN])\b", (nummer or "").strip())
        out.append({
            "nummer": nummer or None,
            "betreff": (_text(bet) if bet is not None else None) or None,
            "oeffentlich": _PRAEFIX_OEFF.get(m.group(1)) if m else None,
            "reihenfolge": len(out),
            "vorlage_source_id": re.search(r"VOLFDNR=(\d+)", vo["href"]).group(1) if vo else None,
            "vorlagennummer": (_text(vo) or None) if vo else None,
            "vorlage_id": None, "beschlussart": None, "bemerkung": None,
        })
    return out


def kalender_export_url(base: str, von: date, bis: date, maske: str = "si010_r") -> str:
    """URL des vCalendar-Exports für ein beliebiges Datumsfenster.

    `maske` ist die Kalendermaske des Portals: si010_r (lkos),
    si010_e oder si010_c bei anderen Portalen. Der Export hängt an jeder."""
    v, b = von.strftime("%d.%m.%Y"), bis.strftime("%d.%m.%Y")
    return base + f"{maske}.asp?kaldatvonbis={v}-{b}&selfAction=Inhalte%20exportieren"


def _entmojibake(s: str) -> str:
    """Repariert als latin-1 gelesene UTF-8-Bytes („MÃ¼nster" -> „Münster").

    Der Export mischt beide Kodierungen in EINER Datei: die meisten Umlaute
    kommen als UTF-8-Bytes, einzelne (ß in Raumnamen) als rohes latin-1.
    Deshalb wird je Wert repariert, nicht global dekodiert — ein globales
    UTF-8-Dekodieren scheitert an den latin-1-Bytes, ein globales latin-1
    hinterlässt das Mojibake im Gremiumsnamen und damit im Index."""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


_UID_RE = re.compile(r"^UID:ALLRIS-Sitzung-(\d+)", re.I)
_DTSTART_RE = re.compile(r"^DTSTART[^:]*:(\d{8})T(\d{6})(Z?)")
_TO_LINK_RE = re.compile(r"(to010(?:_r)?\.asp)\?SILFDNR=\d+", re.I)


def parse_kalender_ics(roh, base: str, suffix: str = "_r",
                       nur_mit_tagesordnung: bool = False) -> list:
    """vCalendar-Export -> künftige Sitzungen im Sitzungs-Schema (rein, kein Netz).

    **Warum überhaupt der Export:** die si018-Übersicht reicht nur bis zum Ende
    des laufenden Monats nach vorn, und ihre künftigen Zeilen tragen keinen
    to010-Link — also keinen SILFDNR. Der Export ist der einzige Weg zu den
    Kennungen künftiger Sitzungen: `UID:ALLRIS-Sitzung-<n>` IST der SILFDNR.

    DTSTART steht in UTC und wird nach Europe/Berlin gerechnet; ohne das kippt
    eine Abendsitzung nahe Mitternacht auf den Vortag — und die Anfangszeit
    (`uhrzeit`) waere um ein bis zwei Stunden falsch.

    `nur_mit_tagesordnung`: nur Termine, deren DESCRIPTION auf die to010-Seite
    verlinkt. Ohne Tagesordnung verweist sie auf den Monatskalender — das sind
    Fraktionssitzungen („Fraktionssitzung der FDP-Fraktion", anderswo auch
    „Sitzung der CDU"), Aufsichtsräte, Kita-Beiräte, abgesagte Termine. Genau
    die Regel der si018-Übersicht, die auch nur Zeilen mit to010-Link führt.
    Für lkos bleibt es aus: dort trägt KEIN künftiger Termin den Link."""
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    text = roh.decode("latin-1") if isinstance(roh, (bytes, bytearray)) else roh
    berlin = ZoneInfo("Europe/Berlin")
    out, cur = [], None
    for zeile in text.splitlines():
        zeile = zeile.strip("\r")
        if zeile.startswith("BEGIN:VEVENT"):
            cur = {}
            continue
        if cur is None:
            continue
        if zeile.startswith("END:VEVENT"):
            if (cur.get("source_id") and cur.get("sitzungsdatum")
                    and (cur.get("to_maske") or not nur_mit_tagesordnung)):
                to_maske = cur.get("to_maske") or f"to010{suffix}.asp"
                out.append({
                    "source_id": cur["source_id"],
                    "gremium": cur.get("gremium"),
                    "sitzungsdatum": cur["sitzungsdatum"],
                    "kommune": None,
                    "detail_url": base + f"{to_maske}?SILFDNR={cur['source_id']}",
                    "uhrzeit": cur.get("uhrzeit"),
                    "oeffentlich": None, "ort": cur.get("ort"), "dokumente": [],
                })
            cur = None
            continue
        m = _UID_RE.match(zeile)
        if m:
            cur["source_id"] = m.group(1)
            continue
        m = _DTSTART_RE.match(zeile)
        if m:
            ymd, hms, utc = m.group(1), m.group(2), m.group(3)
            dt = datetime.strptime(ymd + hms, "%Y%m%d%H%M%S")
            # Nur „…Z" ist UTC; eine TZID-Form (oder ohne Zone) ist schon Ortszeit.
            lokal = (dt.replace(tzinfo=timezone.utc).astimezone(berlin) if utc
                     else dt.replace(tzinfo=berlin))
            cur["sitzungsdatum"] = lokal.date().isoformat()
            # Dieselbe Umrechnung traegt die Anfangszeit: 20260813T140000Z ist
            # 16:00 MESZ. Roh weitergereicht stuende im Index die UTC-Zeit.
            cur["uhrzeit"] = lokal.strftime("%H:%M")
            continue
        if zeile.startswith("SUMMARY:"):
            cur["gremium"] = _entmojibake(zeile[8:].strip()) or None
        elif zeile.startswith("LOCATION:"):
            cur["ort"] = _entmojibake(zeile[9:].strip()) or None
        elif zeile.startswith("DESCRIPTION:"):
            m = _TO_LINK_RE.search(zeile)
            if m:
                cur["to_maske"] = m.group(1)
    return out


def list_sitzungen_kuenftig(session, cfg, von: date, bis: date) -> list:
    """Künftige Sitzungen im Fenster [von, bis] über den vCalendar-Export.

    Portale mit `sitzungen_quelle: "ics"` führen im Export auch Termine ohne
    Tagesordnung (Fraktionen, Aufsichtsräte) — die fallen hier wie im
    Sitzungs-Pass heraus. lkos behält alle: dort trägt kein künftiger Termin
    den to010-Link."""
    return _ics_termine(session, cfg, von, bis,
                        nur_mit_tagesordnung=cfg.get("sitzungen_quelle") == "ics")


def kopf_und_tops(session, cfg, sitzung: dict):
    """Kopf UND Tagesordnung EINER Sitzung aus EINEM to010-Abruf.

    Der Kopf trägt den echten Gremiumsnamen („Ausschuss für Bildung, Kultur und
    Sport"); der vCalendar-Export nennt an derselben Sitzung nur den Betreff
    („Sitzung des Ausschusses für …"). Wer beides braucht, soll dafür nicht
    zweimal dieselbe Seite laden."""
    url = sitzung.get("detail_url")
    if not url:
        return {}, []
    r = session.get(url, timeout=60)
    r.raise_for_status()
    return parse_tagesordnung(r.text, cfg["base"]), parse_tops_tagesordnung(r.text)


def list_tops(session, cfg, sitzung: dict) -> list:
    """Tagesordnung EINER Sitzung. Netz-Shell um parse_tops_tagesordnung."""
    return kopf_und_tops(session, cfg, sitzung)[1]


# ---------------------------------------------------------------------------
# Slice C: Vorlagen-Detail (vo020_r) -> Metadaten + Dokumente + Beratungsfolge
# ---------------------------------------------------------------------------
def _field(soup, el_id):
    el = soup.find(id=el_id)
    return _text(el) if el else None


def _fix_inline_links(s):
    """Leerzeichen entfernen, die erst durch Inline-Links im Fließtext entstehen.

    ALLRIS verlinkt Datumsangaben INNERHALB des Betreffs auf den Sitzungskalender
    ('(Stand: <a>30.11.2025</a>)'); get_text trennt jedes Kind mit einem Leerzeichen
    ab und macht daraus '(Stand: 30.11.2025 )'. Wir schließen die Lücke vor
    schließender Interpunktion und nach öffnender Klammer wieder."""
    if not s:
        return s
    s = re.sub(r"\s+([,;:.!?)\]])", r"\1", s)
    return re.sub(r"([(\[])\s+", r"\1", s)



def _strip_sitzung_prefix(g: str) -> str:
    """'Sitzung des/der <Gremium>' -> '<Gremium>' (Beratungsfolge nennt manche
    Stationen als 'Sitzung des ...', andere direkt als Gremiumsnamen)."""
    return IST_SITZUNGSZEILE.sub("", g or "").strip()


def _bearbeitungsstand(td) -> str:
    """Text der Status-Farbspalte. ALLRIS malt dort nur ein farbiges `div` und
    legt den Klartext ('Erledigt', 'In Beratung') ins `aria-label` — `get_text`
    liefert für diese Zelle also immer den leeren String."""
    div = td.find(attrs={"aria-label": True}) if td else None
    return (div.get("aria-label") or "").strip() if div else ""


def _parse_beratungsfolge(soup):
    """Beratungsfolge-Tabelle (Status | Datum | Gremium | Beschluss | NA) ->
    Liste {gremium, sitzungsdatum, status, beschluss, oeffentlich}.

    ALLRIS rendert JEDE Station als ZWEI Zeilen und verteilt die Angaben darauf:

      | Erledigt |            | Kreisausschuss           | Beratung             |
      |          | 22.06.2026 | Sitzung des Kreisausschusses |                  |

    Die erste Zeile nennt Gremium (Nominativ) und Beratungsabsicht, die zweite
    den Termin und das Ergebnis. Beide werden zu EINEM Eintrag verschmolzen —
    sonst stünde die Beratungsfolge doppelt im Explorer, das Sitzungsdatum
    losgelöst vom Gremium und der Name im Genitiv ('Kreisausschusses').
    Gleiche Regel wie im ALLRIS-net-Fallback (`scrape_vorlagen.parse_beratungsfolge`).

    Die Beratungsabsicht landet in `status` (wie `role` bei OParl und der Status
    bei Session), das Ergebnis in `beschluss` — nur so heißt in beiden Feldern
    kommunenübergreifend dasselbe dasselbe.
    Positionsbasiert (5 Spalten); Zeilen ohne Gremium werden übersprungen."""
    cap = soup.find("caption", string=re.compile("Beratungsfolge", re.I))
    table = cap.find_parent("table") if cap else None
    if table is None:
        return []
    body = table.find("tbody") or table
    out, laufend = [], None
    for tr in body.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 4:
            continue
        roh = _text(tds[2])
        if not roh:
            continue
        datum, ergebnis = _iso(_text(tds[1])), _text(tds[3]) or None
        if IST_SITZUNGSZEILE.match(roh):
            if laufend is not None:
                # Termin-/Ergebniszeile an die laufende Station hängen. Nie einen
                # gefüllten Wert mit einem leeren überschreiben: manche Stationen
                # tragen das Ergebnis schon in der Gremiumszeile.
                laufend["sitzungsdatum"] = datum or laufend["sitzungsdatum"]
                laufend["beschluss"] = ergebnis or laufend["beschluss"]
                continue
            # Termin ohne vorangehende Gremiumszeile (abgeschnittene Tabelle):
            # lieber der Genitiv-Name als gar keine Station.
            roh = _strip_sitzung_prefix(roh)
            ergebnis = None
        laufend = {
            "gremium": roh, "sitzungsdatum": datum,
            # Beratungsabsicht; ohne sie der Bearbeitungsstand aus der Farbspalte.
            "status": ergebnis or _bearbeitungsstand(tds[0]) or None,
            "beschluss": None, "oeffentlich": None,
        }
        out.append(laufend)
    return out


def _parse_beratungsfolge_alt(soup):
    """Beratungsfolge des älteren Layouts -> dieselben
    Einträge wie `_parse_beratungsfolge`.

    Auch hier zwei Zeilen je Station, nur ohne Tabellen-Caption und mit anderen
    Zellen: die Gremiumszeile trägt Gremium und Beratungsabsicht in `td.text1`,
    den Bearbeitungsstand im `title` der Farbzelle; die Terminzeile Datum
    (`td.text2`), den Link „Sitzung der …" und das Ergebnis (`td.text3`)."""
    kopf = next((td for td in soup.find_all("td", class_=_cls("kb1"))
                 if _text(td).startswith("Beratungsfolge")), None)
    zeile = kopf.find_parent("tr") if kopf else None
    inhalt = zeile.find_next_sibling("tr") if zeile else None
    table = inhalt.find("table") if inhalt else None
    if table is None:
        return []
    out, laufend = [], None
    for tr in table.find_all("tr"):
        tds = tr.find_all("td", recursive=False)
        text1 = [td for td in tds if "text1" in (td.get("class") or [])]
        text2 = next((td for td in tds if "text2" in (td.get("class") or [])), None)
        if text1 and _text(text1[0]):
            laufend = {
                "gremium": _text(text1[0]), "sitzungsdatum": None,
                "status": (_text(text1[1]) if len(text1) > 1 else "")
                or (tds[0].get("title") or "").strip() or None,
                "beschluss": None, "oeffentlich": None,
            }
            out.append(laufend)
            continue
        if text2 is None:
            continue
        datum = _iso(_text(text2))
        erg = next((td for td in tds if "text3" in (td.get("class") or [])), None)
        ergebnis = (_text(erg).replace("\xa0", " ").strip() or None) if erg else None
        if laufend is not None:
            laufend["sitzungsdatum"] = datum or laufend["sitzungsdatum"]
            laufend["beschluss"] = ergebnis or laufend["beschluss"]
            continue
        a = tr.find("a", href=re.compile(r"to010", re.I))
        name = _strip_sitzung_prefix(_text(a)) if a else ""
        if name:
            laufend = {"gremium": name, "sitzungsdatum": datum, "status": None,
                       "beschluss": ergebnis, "oeffentlich": None}
            out.append(laufend)
    return out


_GROESSE_RE = re.compile(r"\s*\(\d[\d.,]*\s*[KMG]B\)\s*$", re.I)


def _parse_vorlage_detail_alt(soup, base: str) -> dict:
    """vo020 im älteren Layout. Gleiche Rückgabe wie
    parse_vorlage_detail; Felder aus den beschrifteten Zeilen (`td.kb1`)."""
    titel = _alt_titel(soup)
    vnr = titel.split(" - ", 1)[1].strip() if " - " in titel else (titel or None)
    bet = _kb_zelle(soup, "Betreff")
    if bet is not None:
        for sc in bet.find_all("script"):
            sc.decompose()
    # Manches Kreisportal beschriftet dieselbe Zeile als „Drucksache-Art".
    art_raw = _text(_kb_zelle(soup, "Vorlage-Art") or _kb_zelle(soup, "Drucksache-Art"))

    docs = []
    for label, dolfdnr in _formular_dokumente(soup):
        if "Sammeldokument" in label:
            continue
        docs.append({"rolle": "vorlage", "label": label or (vnr or "Vorlage"),
                     "quelle_doc_id": dolfdnr, "url": _do027_url(base, dolfdnr)})
    gesehen = set()
    for a in soup.find_all("a", href=re.compile(r"___tmp/.+\.pdf($|\?)", re.I)):
        url = urljoin(base, a["href"])
        if url in gesehen:        # Kasten rechts UND Tabelle unten
            continue
        gesehen.add(url)
        docs.append({"rolle": "anlage", "label": _GROESSE_RE.sub("", _text(a)) or "Anlage",
                     "quelle_doc_id": None, "url": url})

    return {
        "vorlagennummer": vnr, "betreff": _fix_inline_links(_text(bet) or None),
        "vorlagenart": normalize_art(art_raw), "_art_raw": art_raw,
        "dienststelle": _text(_kb_zelle(soup, "Federführend")) or None,
        "status": _text(_kb_zelle(soup, "Status")) or None,
        "dokumente": docs, "beratungen": _parse_beratungsfolge_alt(soup),
    }


def parse_vorlage_detail(html_text: str, base: str) -> dict:
    """vo020_r-Detailseite -> Metadaten + Dokumente (Vorlage + Anlagen) + Beratungen.

    Dokumente: die 'Vorlage' (do027-DOLFDNR, stabil) rolle 'vorlage' zuerst; das
    'Vorlage-Sammeldokument' (Bundle aus Vorlage+Anlagen) wird bewusst NICHT erfasst
    (wir laden die Einzelanlagen). Anlagen liegen als ___tmp-Token-Links vor (KEINE
    stabile DOLFDNR) -> quelle_doc_id None, absolute URL. Reine Funktion (kein Netz)."""
    soup = _soup(html_text)
    if _altes_layout(soup):
        return _parse_vorlage_detail_alt(soup, base)
    h1 = _text(soup.select_one("h1.title"))
    art_raw = _field(soup, "voart") or (h1.split(" - ", 1)[1] if " - " in h1 else "")
    vnr = _field(soup, "vonr")
    if not vnr:
        vnr = h1.split(" - ", 1)[0].strip() if " - " in h1 else (h1 or None)

    docs = []
    dpanel = soup.find(id="dokumenteHeaderPanel")
    for a in (dpanel.find_all("a", href=re.compile(r"do027\.asp\?DOLFDNR=\d+", re.I)) if dpanel else []):
        label = _text(a)
        if "Sammeldokument" in label:      # Bundle bewusst überspringen
            continue
        dolfdnr = re.search(r"DOLFDNR=(\d+)", a["href"]).group(1)
        docs.append({"rolle": "vorlage", "label": label or (vnr or "Vorlage"),
                     "quelle_doc_id": dolfdnr, "url": _do027_url(base, dolfdnr)})
    apanel = soup.find(id="anlagenHeaderPanel")
    for a in (apanel.find_all("a", href=True) if apanel else []):
        if not re.search(r"\.pdf($|\?)", a["href"], re.I):
            continue
        docs.append({"rolle": "anlage", "label": _text(a) or "Anlage",
                     "quelle_doc_id": None, "url": urljoin(base, a["href"])})

    return {
        "vorlagennummer": vnr, "betreff": _fix_inline_links(_field(soup, "vobetreff")),
        "vorlagenart": normalize_art(art_raw), "_art_raw": art_raw,
        "dienststelle": _field(soup, "voamt"), "status": _field(soup, "vostatus"),
        "dokumente": docs, "beratungen": _parse_beratungsfolge(soup),
    }


# ---------------------------------------------------------------------------
# Slice D: Personen (kp041-Liste + kp020_r-Detail)
# ---------------------------------------------------------------------------
_KP_LINK_RE = re.compile(r"(kp020(?:_r)?\.asp)\?KPLFDNR=(\d+)", re.I)


def parse_personen_liste(html_text: str, base: str):
    """kp041-Gesamtliste -> [{kplfdnr, name, herkunft, detail_url, source_id}].

    Jede Person: Link kp020_r.asp?KPLFDNR=<n> (Name 'Nachname, Vorname') plus in der
    Folgezelle die Herkunft/Fraktion. Reine Funktion (kein Netz)."""
    soup = _soup(html_text)
    out, seen = [], set()
    for a in soup.find_all("a", href=_KP_LINK_RE):
        m = _KP_LINK_RE.search(a["href"])
        kplfdnr = m.group(2)
        if kplfdnr in seen:
            continue
        seen.add(kplfdnr)
        td = a.find_parent("td")
        herkunft = None
        if td is not None:
            nxt = td.find_next_sibling("td")
            herkunft = _text(nxt) or None if nxt else None
        out.append({
            "kplfdnr": kplfdnr, "source_id": kplfdnr, "name": _text(a),
            "herkunft": herkunft,
            "detail_url": base + f"{m.group(1)}?KPLFDNR={kplfdnr}",
        })
    return out


def _person_gender(anrede: str):
    a = (anrede or "").strip().lower()
    if a.startswith("frau"):
        return "female"
    if a.startswith("herr"):
        return "male"
    return None


def _parse_person_detail_alt(soup, base: str, out: dict, stichtag=None) -> dict:
    """kp020 im älteren Layout: Name aus der Überschrift
    „Sitzungsteilnehmer - <Name>", Adressblock als `td.text4`-Zeilen neben dem
    Foto, Kontakt hinter `td.lb1`-Symbolen, Mitgliedschaften in `table.tl1`
    (Abschnittszeilen `tr.zw1`, „seit DD.MM.YYYY" in der letzten Textzelle)."""
    titel = _alt_titel(soup)
    out["name"] = re.sub(r"^\s*Sitzungsteilnehmer\s*-\s*", "", titel).strip() or None
    img = soup.find("img", src=re.compile(r"images/kp/kp\d+\.(?:jpe?g|png)", re.I))
    if img is not None and img.get("src"):
        out["foto_url"] = urljoin(base, img["src"])
    h3 = soup.find("h3", string=re.compile("Anschrift"))
    block = h3.find_next("table") if h3 else None
    if block is not None:
        zeilen = [td for td in block.find_all("td", class_=_cls("text4"))
                  if td.find("a") is None and td.find_previous_sibling("td", class_=_cls("lb1")) is None]
        texte = [_text(td) for td in zeilen]
        if texte:
            out["gender"] = _person_gender(texte[0])
        adr = [t for t in texte[1:] if t and t != out["name"]
               and t not in ("Frau", "Frauen", "Herr", "Herrn")]
        out["anschrift"] = ", ".join(adr) or None
        for lb in block.find_all("td", class_=_cls("lb1")):
            alt = (lb.find("img").get("alt", "") if lb.find("img") else "").lower()
            wert = lb.find_next_sibling("td")
            val = _text(wert) if wert else None
            if not val:
                continue
            if "mobil" in alt or "handy" in alt:
                out["mobil"] = out["mobil"] or val
            elif "telefon" in alt:
                out["telefon"] = out["telefon"] or val
            elif "mail" in alt:
                out["email"] = out["email"] or re.sub(r"(?i)^mailto:", "", val).strip()
    zeilen = []
    for table in soup.find_all("table", class_=_cls("tl1")):
        abschnitt = ""
        for tr in table.find_all("tr"):
            if "zw1" in (tr.get("class") or []):
                abschnitt = _text(tr.find("th")) if tr.find("th") else ""
                continue
            zelle = tr.find("td", class_=_cls("text1"))
            # Auch OHNE Link auf eine Gremienseite: manches Portal führt „CDU Fraktion
            # Musterdorf" im Abschnitt „Fraktion" als blanken Text.
            gremium = _text(zelle) if zelle else ""
            if not gremium:
                continue
            a = zelle.find("a")
            texte = [_text(td).replace("\xa0", " ").strip()
                     for td in tr.find_all("td", class_=_cls("text4"))]
            rolle = texte[0] if texte else None
            von, bis = next((_zeitraum(t) for t in texte[1:] if _iso(t)), (None, None))
            ist_fraktion = (bool(a and re.search(r"fr020", a.get("href", ""), re.I))
                            or abschnitt.lower().startswith("fraktion"))
            zeilen.append(({"gremium": gremium, "rolle": rolle or None,
                            "von": von, "bis": bis}, ist_fraktion))
    return _mitgliedschaften_und_fraktion(out, zeilen, stichtag)


def parse_person_detail(html_text: str, base: str, stichtag=None) -> dict:
    """kp020_r-Personendetail -> Anreicherung (reine Funktion, kein Netz).

    Liefert {name, foto_url, email, telefon, mobil, anschrift, fraktion, beruf,
    gender, mitgliedschaften}. Foto/Kontakt kommen aus dem HTML; die E-Mail ist per
    HTML-Entities verschleiert (get_text/unescape entschlüsselt sie). Die
    Zeitraum-Spalte der Mitgliedschaften wird zu von/bis (`_zeitraum`); `stichtag`
    (Default heute) entscheidet, welche Fraktion noch läuft."""
    soup = _soup(html_text)
    out = {"name": None, "foto_url": None, "email": None, "telefon": None,
           "mobil": None, "anschrift": None, "fraktion": None, "beruf": None,
           "gender": None, "mitgliedschaften": []}
    # Nur eine echte Personenseite des älteren Layouts; eine Fehler-/Markerseite
    # („Keine Information verfügbar") trägt denselben Rahmen, aber keinen Namen.
    if (soup.select_one("h1.title") is None
            and re.match(r"Sitzungsteilnehmer\s*-\s", _alt_titel(soup))):
        return _parse_person_detail_alt(soup, base, out, stichtag)
    out["name"] = _text(soup.select_one("h1.title")) or None

    img = soup.find("img", src=re.compile(r"images/kp/kp\d+\.(?:jpe?g|png)", re.I))
    if img is not None and img.get("src"):
        out["foto_url"] = urljoin(base, img["src"])

    ad = soup.find(id="adinfos")
    if ad is not None:
        divs = [d for d in ad.find_all("div", class_=_cls("text4"))]
        texts = [_text(d) for d in divs]
        if texts:
            out["gender"] = _person_gender(texts[0])
        adr = []
        for t in texts:
            # "Herrn"/"Frauen": lkos rendert die Anrede in Briefform (Akkusativ)
            if not t or t in ("Frau", "Frauen", "Herr", "Herrn") or t == out["name"]:
                continue
            if t.lower().startswith("beruf:"):
                out["beruf"] = t.split(":", 1)[1].strip() or None
                continue
            adr.append(t)
        out["anschrift"] = ", ".join(adr) or None
        # Telefon/Mobil/E-Mail aus den beschrifteten <dl>-Blöcken
        for dl in ad.find_all("dl"):
            dt = dl.find("dt")
            alt = (dt.find("img").get("alt", "") if dt and dt.find("img") else "").lower()
            dd = dl.find("dd")
            val = _text(dd) if dd else None
            if not val:
                continue
            if "mobil" in alt or "handy" in alt:
                out["mobil"] = out["mobil"] or val
            elif "telefon" in alt:
                out["telefon"] = out["telefon"] or val
            elif "mail" in alt:
                out["email"] = out["email"] or re.sub(r"(?i)^mailto:", "", val).strip()

    zeilen = []
    for tr in soup.select("table.mgTable tbody tr"):
        if tr.find("td", class_=_cls("gruppe")):
            continue
        a = tr.find("a")
        if a is None:
            continue
        tds = tr.find_all("td")
        rolle = _text(tds[1]) if len(tds) > 1 else None
        von, bis = _zeitraum(_text(tds[2])) if len(tds) > 2 else (None, None)
        zeilen.append(({"gremium": _text(a), "rolle": rolle or None, "von": von, "bis": bis},
                       bool(re.search(r"fr020_r", a.get("href", ""), re.I))))
    return _mitgliedschaften_und_fraktion(out, zeilen, stichtag)


# ---------------------------------------------------------------------------
# Netz-Shells (dünn, nicht unit-getestet — die reinen Parser oben sind es)
# ---------------------------------------------------------------------------
# Sitzungsdoktypen, die der Protokoll-Pass erfasst (Vorlagen laufen über list_vorlagen).
RELEVANT_SITZUNGSDOKTYPEN = {"protokoll", "protokollauszug", "beschlussuebersicht",
                             "tagesordnung", "einladung"}


def _get(session, url, timeout=60):
    """GET mit kleinem Retry für transiente Netz-/5xx-Fehler. ALLRIS liefert
    ISO-8859-1 ohne charset im Header -> Encoding explizit setzen.

    „Zugriff verweigert (Programm …)" kommt mit HTTP 200 (Maske am Portal nicht
    freigeschaltet, etwa `_r` im älteren Layout) und ist ein Fehler ohne Retry: der
    nächste Versuch bekäme dieselbe Antwort."""
    last = None
    for attempt in range(RETRIES):
        if attempt:
            time.sleep(REQUEST_PAUSE + attempt * 0.5 + random.uniform(0, 0.2))
        try:
            r = session.get(url, timeout=timeout)
            if r.status_code >= 500:
                last = f"HTTP {r.status_code}"
                continue
            r.raise_for_status()
            if r.content[:40].startswith(b"Zugriff verweigert"):
                return None, r.content[:120].decode("latin-1").replace("<br>", "").strip()
            r.encoding = "iso-8859-1"
            return r, None
        except zeitbudget.ZeitbudgetErreicht:
            raise   # Frist der Kommune um: kein Netzfehler, nicht wiederholen
        except Exception as ex:
            last = repr(ex)
    return None, last


def _ics_termine(session, cfg, von: date, bis: date, nur_mit_tagesordnung: bool) -> list:
    """vCalendar-Export des Portals im Fenster [von, bis], Kommune je Gremium.

    Wirft, wenn statt eines Kalenders etwas anderes kommt (Fehlerseite, „Zugriff
    verweigert", umgebaute Maske): ein leerer Kalender ist sonst nicht von einem
    kaputten zu unterscheiden."""
    maske_k = cfg.get("kalender_maske", "si010_r")
    r, err = _get(session, kalender_export_url(cfg["base"], von, bis, maske_k))
    if r is None:
        raise RuntimeError(f"[{cfg['stadt']}] {maske_k}-Export nicht erreichbar: {err}")
    if b"BEGIN:VCALENDAR" not in r.content[:200]:
        raise RuntimeError(f"[{cfg['stadt']}] {maske_k}-Export ist kein vCalendar: "
                           f"{r.content[:80]!r}")
    termine = parse_kalender_ics(r.content, cfg["base"], cfg.get("maske_suffix", "_r"),
                                 nur_mit_tagesordnung=nur_mit_tagesordnung)
    von_iso, bis_iso = von.isoformat(), bis.isoformat()
    out = []
    for s in termine:
        if von_iso <= s["sitzungsdatum"] <= bis_iso:
            s["kommune"] = kommune_fuer_gremium(cfg, s["gremium"])
            out.append(s)
    return out


def list_sitzungen(session, cfg, start_date: date, end_date: date):
    """Sitzungen mit Tagesordnung im [start..end]-Fenster.

    lkos: si018_r-Übersicht (ein Request, rollendes ~12-Monats-Fenster).
    `sitzungen_quelle: "ics"`: der vCalendar-Export, nur Termine mit to010-Link."""
    if cfg.get("sitzungen_quelle") == "ics":
        termine = _ics_termine(session, cfg, start_date, end_date, nur_mit_tagesordnung=True)
        for s in termine:
            s["silfdnr"] = s["source_id"]
        return termine
    r, err = _get(session, cfg["base"] + "si018_r.asp")
    if r is None:
        raise RuntimeError(f"[{cfg['stadt']}] si018_r nicht erreichbar: {err}")
    return parse_sitzungen(r.text, cfg, start_date, end_date)


def _tagesordnung(session, cfg, sil):
    r, err = _get(session, maske(cfg, "to010") + f"?SILFDNR={sil}")
    if r is None:
        return None, err
    return parse_tagesordnung(r.text, cfg["base"]), None


def list_vorlagen(session, cfg, start_date: date) -> dict:
    """Über die Sitzungen im Fenster [start_date .. heute+60] deren Tagesordnungen
    (to010_r) einsammeln und die Vorlagen (VOLFDNR) deduplizieren.

    Lazy: nur die to010-Zeileninfo (Vorlagennummer + Betreff) wird gelesen; das
    Vorlagen-Detail (vo020_r) samt PDFs lädt erst fetch(). freigabedatum ≈ frühester
    Sitzungstermin, an dem die Vorlage beraten wird (ALLRIS hat kein Vorlagendatum).
    Gibt dict id -> record (Shape wie adapter_session.list_vorlagen)."""
    end = date.today() + timedelta(days=VORLAGE_HORIZON_DAYS)
    sitzungen = list_sitzungen(session, cfg, start_date, end)
    # aufsteigend nach Datum -> erste Sichtung einer Vorlage = frühester Termin
    sitzungen.sort(key=lambda s: s["sitzungsdatum"] or "")
    out = {}
    for s in sitzungen:
        to, err = _tagesordnung(session, cfg, s["source_id"])
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.1))
        if to is None:
            continue
        for v in to["vorlagen"]:
            rid = store.make_id(cfg["slug"], v["volfdnr"])
            if rid in out:
                continue
            out[rid] = {
                "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": QUELLE,
                "source_id": v["volfdnr"], "volfdnr": int(v["volfdnr"]),
                "vorlagennummer": v["vorlagennummer"], "betreff": v["betreff"],
                "dienststelle": s["gremium"],
                "kommune": kommune_fuer_gremium(cfg, to["gremium"] or s["gremium"]),
                "vorlagenart": "Sonstige", "_art_raw": "",
                "freigabedatum": s["sitzungsdatum"],
                "detail_url": v["detail_url"],
            }
    return out


def fetch(session, s3, cfg, rec, save_local=False):
    """Lädt Vorlage + Einzelanlagen einer ALLRIS-Vorlage nach GCS (Ordner-pro-
    Vorlage) und liest die Beratungsfolge von vo020_r. Idempotent über das Vorlage-
    Haupt-PDF. Rückgabe-Shape wie adapter_session.fetch."""
    import hashlib
    stem = rec["source_id"]
    main_key = s3util.doc_key(cfg["slug"], stem, 0, "vorlage")
    res = {"ok": False, "skipped": False, "error": None,
           "vorlagennummer": rec.get("vorlagennummer"),
           "pdf_dateiname": None, "pdf_url": None, "pdf_doc_id": None,
           "dokument_label": None, "s3_key": main_key, "s3_url": s3util.s3_uri(main_key),
           "dokumente": [], "beratungen": []}
    try:
        existing_main = s3util.object_exists(s3, main_key)
        rd, err = _get(session, rec["detail_url"])
        if rd is None:
            if existing_main and existing_main > 0:
                res.update({"ok": True, "skipped": True})
                return res
            res["error"] = f"vo020_r nicht erreichbar: {err}"
            return res
        detail = parse_vorlage_detail(rd.text, cfg["base"])
        res["vorlagennummer"] = detail.get("vorlagennummer") or rec.get("vorlagennummer")
        # Vorlagenart/Federführung/Betreff kennt erst vo020_r — im to010-Listing
        # stehen Platzhalter. Der Vorlagen-Pass zieht sie von hier nach.
        for k in ("vorlagenart", "_art_raw", "dienststelle", "betreff"):
            if detail.get(k):
                res[k] = detail[k]
        res["beratungen"] = detail["beratungen"]
        if cfg.get("kommune_namen") and detail["beratungen"]:
            # Amt: die Gemeinde der Beratungsfolge schlägt die der ersten Sitzung,
            # die das Listing kannte. Mehrere Gemeinden (gemeinsame Vorlage) oder
            # nur Amtseigenes -> das Amt; geraten wird nicht.
            gemeinden = {kommune_fuer_gremium(cfg, b["gremium"]) for b in detail["beratungen"]}
            gemeinden.discard(cfg["stadt"])
            res["kommune"] = gemeinden.pop() if len(gemeinden) == 1 else cfg["stadt"]
        docs = detail["dokumente"]
        if not docs:
            res["error"] = "keine Dokumente auf vo020_r"
            return res

        stored = []
        for idx, d in enumerate(docs):
            key = s3util.doc_key(cfg["slug"], stem, idx, d["rolle"], d["label"])
            entry = {"reihenfolge": idx, "rolle": d["rolle"], "label": d["label"],
                     "quelle_doc_id": d.get("quelle_doc_id"), "pdf_url": d["url"],
                     "s3_key": key, "s3_url": s3util.s3_uri(key), "bytes": None, "sha256": None}
            existing = s3util.object_exists(s3, key)
            if existing and existing > 0:
                entry["bytes"] = existing
            else:
                time.sleep(PDF_PAUSE + random.uniform(0, 0.1))
                rp, last = _get(session, d["url"], timeout=120)
                if rp is None:
                    if d["rolle"] == "vorlage":
                        res["error"] = f"PDF-Download fehlgeschlagen: {last}"
                        return res
                    continue
                if not rp.content.startswith(b"%PDF"):
                    if d["rolle"] == "vorlage":
                        res["error"] = f"kein PDF-Inhalt (ctype={rp.headers.get('content-type')})"
                        return res
                    continue
                s3util.put_pdf_bytes(s3, key, rp.content, metadata={
                    "vorlagennummer": res["vorlagennummer"] or "", "slug": cfg["slug"],
                    "source_id": stem, "rolle": d["rolle"]})
                entry["bytes"] = len(rp.content)
                entry["sha256"] = hashlib.sha256(rp.content).hexdigest()
                if save_local:
                    os.makedirs(PDF_DIR, exist_ok=True)
                    with open(os.path.join(PDF_DIR, f"{cfg['slug']}_{stem}_{idx:02d}.pdf"), "wb") as f:
                        f.write(rp.content)
            stored.append(entry)
        res["dokumente"] = stored
        main = next((e for e in stored if e["rolle"] == "vorlage"), stored[0])
        res.update({"pdf_dateiname": f"{stem}/{os.path.basename(main['s3_key'])}",
                    "pdf_url": main["pdf_url"], "pdf_doc_id": main.get("quelle_doc_id"),
                    "dokument_label": main["label"], "s3_key": main["s3_key"],
                    "s3_url": main["s3_url"], "skipped": bool(existing_main), "ok": True})
        return res
    except Exception as ex:
        res["error"] = repr(ex)
        return res


def _vorlauf_sitzungen(session, cfg) -> list:
    """Künftige Sitzungen aus dem vCalendar-Export, für den Vorlauf über das
    Monatsende hinaus (s. `list_sitzungsdokumente`).

    **Warum 30 Tage und nicht die 90 des Exports:** jede dieser Sitzungen kostet je
    Stundenlauf eine to010-Seite, und fast alle antworten mit der Markerseite „Keine
    Information verfügbar" — die Ladung kommt typisch ein bis zwei Wochen vor dem
    Termin. Gemessen am 2026-08-14 (lkos, 0,21 s je Abruf + 0,25 s Pause):
    14 Tage = 7 Sitzungen ≈ 4 s, **30 Tage = 17 Sitzungen ≈ 9 s**, 90 Tage =
    32 Sitzungen ≈ 16 s je Lauf. 30 Tage decken die Ladungsfrist mit Reserve und
    halbieren die nutzlose Last auf `kis.lkos.de`.

    **Warum ein Ausfall hier nicht wirft:** der Vorlauf ist eine Zugabe. Fällt der
    Export aus, soll der Pass die Protokolle des Rückblick-Fensters trotzdem
    einsammeln — sonst kostete eine Zugabe den Kern. Still ist der Ausfall nicht:
    der Kalender-Job zieht denselben Export dreimal täglich und hat einen eigenen
    Deadman."""
    heute = date.today()
    try:
        return list_sitzungen_kuenftig(session, cfg, heute,
                                       heute + timedelta(days=SITZUNGSDOK_VORLAUF_TAGE))
    except Exception as ex:  # noqa: BLE001 - s. Docstring
        print(f"[{cfg['stadt']}] WARN Vorlauf über den Kalender-Export: {ex!r}", flush=True)
        return []


def list_sitzungsdokumente(session, cfg, start_date: date):
    """Sitzungen im Fenster [start_date .. heute+VORLAGE_HORIZON_DAYS] -> je Sitzung
    die to010_r-Dokumente (Einladung/Tagesordnung/Niederschrift/Beschlussübersicht),
    klassifiziert.

    **Warum das Fenster in die Zukunft reicht:** ALLRIS veröffentlicht Einladung und
    Tagesordnung Wochen VOR der Sitzung — genau dann sind sie journalistisch nützlich.
    Ein Fenster bis `date.today()` fing sie erst nach dem Termin ein (Abnahme-Befund 4
    vom 2026-08-14, lkos SILFDNR 1727: beide PDFs lagen im RIS, der Ratsmonitor zeigte
    „noch keine Dokumente"). Die Session-Familie hat das Problem nie gehabt, weil
    do0040 nach Freigabedatum sortiert.

    Der Horizont ist bewusst DERSELBE wie beim Vorlagen-Pass: `list_vorlagen` lädt die
    to010-Seiten dieses Fensters im selben Lauf ohnehin schon.

    Über `si018_r` allein ist das billig, aber kurzsichtig: die Übersicht führt eine
    künftige Sitzung erst mit to010-Link, wenn ihre Tagesordnung freigegeben ist
    (gut — genau die haben Dokumente), sie reicht nach vorn aber nur bis zum
    **Monatsende**. Nachgezählt am 2026-08-14: 140 Zeilen, jüngstes Datum 27.08.2026,
    keine einzige September-Zeile. Eine Sitzung am 05.09. mit Ladung vom 18.08. käme
    darüber erst am 01.09. herein. Deshalb kommt der vCalendar-Export dazu
    (`_vorlauf_sitzungen`) — die einzige Quelle für SILFDNRs jenseits des Monatsendes.

    Shape wie adapter_session: Sitzung mit verschachtelten `dokumente`,
    damit scrape_incremental.session_protokolle_incremental(adapter=<dieses Modul>)
    unverändert nutzbar ist."""
    ende = date.today() + timedelta(days=VORLAGE_HORIZON_DAYS)
    sitzungen = list_sitzungen(session, cfg, start_date, ende)
    gesehen = {str(s["source_id"]) for s in sitzungen}
    # Bei den ICS-Portalen IST die Quelle oben schon der Export bis heute+60;
    # der Vorlauf (heute+30) brächte nur dieselben Zeilen zum zweiten Mal.
    vorlauf = [] if cfg.get("sitzungen_quelle") == "ics" else _vorlauf_sitzungen(session, cfg)
    for s in vorlauf:
        # Innerhalb des laufenden Monats liefern beide Quellen dieselbe Sitzung.
        if str(s["source_id"]) not in gesehen:
            gesehen.add(str(s["source_id"]))
            sitzungen.append(s)
    out = []
    for s in sitzungen:
        to, err = _tagesordnung(session, cfg, s["source_id"])
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.1))
        if to is None:
            continue
        docs = [d for d in to["dokumente"] if d["doktyp"] in RELEVANT_SITZUNGSDOKTYPEN]
        if not docs:
            continue
        out.append({
            "source_id": s["source_id"], "silfdnr": s["source_id"],
            "gremium": to["gremium"] or s["gremium"],
            "sitzungsdatum": to["sitzungsdatum"] or s["sitzungsdatum"],
            "oeffentlich": to["oeffentlich"],
            "kommune": kommune_fuer_gremium(cfg, to["gremium"] or s["gremium"]),
            "detail_url": s["detail_url"], "dokumente": docs,
        })
    return out


def fetch_sitzungsdokument(session, s3, cfg, sitzung, doc, save_local=False):
    """Lädt EIN Sitzungsdokument (Protokoll/Einladung/TO ...) nach GCS (idempotent
    über den Objekt-Key). Der do027-Link folgt einem 302 auf die tmp-PDF-URL."""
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
        time.sleep(PDF_PAUSE + random.uniform(0, 0.2))
        rp, last = _get(session, urljoin(cfg["base"], doc["pdf_url"]), timeout=120)
        if rp is None:
            out["error"] = f"Download fehlgeschlagen: {last}"
            return out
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


def list_personen(session, cfg):
    """kp041-Gesamtliste -> [{kplfdnr, name, herkunft, detail_url, source_id}]."""
    r, err = _get(session, cfg["base"] + "kp041.asp")
    if r is None:
        raise RuntimeError(f"[{cfg['stadt']}] kp041 nicht erreichbar: {err}")
    return parse_personen_liste(r.text, cfg["base"])


def person_detail(session, cfg, kplfdnr):
    """kp020_r-Personendetail (Netz-Shell um parse_person_detail)."""
    r, err = _get(session, maske(cfg, "kp020") + f"?KPLFDNR={kplfdnr}")
    if r is None:
        return None, err
    return parse_person_detail(r.text, cfg["base"]), None


# ---------------------------------------------------------------------------
# CLI: Initial-Load (Liste -> Detail -> PDF -> DB + GCS)
# ---------------------------------------------------------------------------
def _worker(cfg, rec, save_local):
    sess = getattr(_TL, "s", None)
    if sess is None:
        sess = _TL.s = make_session()
    cli = getattr(_TL, "c", None)
    if cli is None:
        cli = _TL.c = s3util.get_client()
    return store.make_id(cfg["slug"], rec["source_id"]), fetch(sess, cli, cfg, rec, save_local=save_local)


def run(cfg, start_date: date, workers=WORKERS, save_local=False):
    conn = store.connect()
    store.init_db(conn)
    session = make_session()
    print(f"[{cfg['stadt']}] Sitzungen/Vorlagen ab {start_date} ...", flush=True)
    records = list_vorlagen(session, cfg, start_date)
    print(f"[{cfg['stadt']}] Vorlagen im Fenster: {len(records)}", flush=True)
    store.upsert_meta(conn, records.values())

    items = list(records.values())
    total = len(items)
    done = up = sk = 0
    errors = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(_worker, cfg, rec, save_local) for rec in items]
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
    print(f"[{cfg['stadt']}] fertig: {n} in DB, {len(errors)} Fehler", flush=True)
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
