#!/usr/bin/env python3
"""Adapter für regisafe-RIS (comundus, Liferay).

Portale auf `*.ris-portal.de` (Liferay). Kein Login, kein OParl. Ein Amtsportal
führt oft viele eigenständige Gemeinden unter EINEM Portal; die
Mitgliedsgemeinde steckt im Gremiumnamen, in jedem Portal anders geschrieben,
`kommune_fuer_gremium` löst das cfg-getrieben auf (`kommune_stil`).

Derzeit steht keine Kommune in `CITIES`. Der Adapter bleibt für Portale, deren
robots.txt den Abruf erlaubt (docs/robots-befund.md); die Parser-Tests nutzen `tests/portal_cfgs.py`.

Mechanik (alles ohne JS lesbar):
- Sitzungsliste als JSON je Jahr (`_RisSitzung_resource=loadSessions`, ein Request
  liefert das ganze Jahr): sitzungId, start/end (ISO), Gremium-Label + voller
  Gremiumname (im `text`-HTML), sessionLink.
- Sitzungsdetail (server-gerendert): `?sitzungId=<id>` enthält
  * `ul.session-document-list` -> Sitzungsdokumente (Niederschrift/Protokoll,
    Bekanntmachung=Einladung; deren Anlagen werden verworfen),
  * `div.top-item` -> Tagesordnungspunkte, je TOP eine `ul.top-document-list`
    mit der Sitzungsvorlage (Badge "SV", Vorlagennummer im Titel) + Anlagen.
- Jedes Dokument ist ein `<button class="document-button">` mit `data-docid`
  (= schriftgutId, stabile Dokument-ID), `data-type` (Doktyp) und `data-href`
  (Direkt-PDF-URL, `resource=singleDocument`). `resource=topDocument`/
  `wholeDocument` sind Bündel-PDFs (Badge "G") und werden übersprungen.

Vorlagen: regisafe hat identifizierbare Vorlagen (Sitzungsvorlagen je TOP mit
Vorlagennummer). Da sie NUR auf den Sitzungsdetailseiten stehen, listet
`list_vorlagen` die Sitzungen im Fenster und extrahiert die Vorlagen daraus.
Ein separates Freigabedatum tragen die Vorlagen nicht -> es wird über das
Sitzungsdatum approximiert (`freigabedatum = sitzungsdatum`).

Konservative Raten (Pausen >= 0.5 s, 2 Worker); jeder Abruf läuft über
`make_session` und damit über die robots.txt-Prüfung.

Nur lokale Libs: requests + BeautifulSoup. Keine externen Scraping-Dienste.

CLI:
  ./.venv/bin/python adapter_regisafe.py <slug> --since 2025-06-01
"""
import os
import re
import json
import time
import random
import argparse
from urllib.parse import urljoin
from datetime import date, timedelta

from bs4 import BeautifulSoup

import s3util
import store
import aemter
import doktypen
import pdftext
from scrape_vorlagen import make_session, sanitize
from adapter_session import normalize_art, _text, _cls

QUELLE = "regisafe"
# regisafe-Sitzungsdokumente tragen KEIN Freigabedatum -> Alarm-Recency darf auf
# das Sitzungsdatum zurueckfallen (s. scrape_incremental._alert_recency_date).
SITZUNGSDOK_HAT_FREIGABEDATUM = False
REQUEST_PAUSE = 0.5       # bewusst hoch: kleine Quellen
PDF_PAUSE = 0.5
WORKERS = 2
ROOT = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.path.join(ROOT, "pdfs")

CITIES = {
}

# Portlet-Query für die Sitzungsliste (ein Jahr je Request).
_LOADSESSIONS_Q = (
    "sitzungen?p_p_id=RisSitzung&p_p_lifecycle=2&p_p_state=normal&p_p_mode=view"
    "&p_p_cacheability=cacheLevelPage&_RisSitzung_resource=loadSessions"
    "&_RisSitzung_month=6&_RisSitzung_day=1&_RisSitzung_viewMode=year&_RisSitzung_year={year}"
)

# Blätterung der Personenübersicht (Liferay-SearchContainer). 100 ist die
# größte Seitengröße, die die gängigen Portale in ihrer Auswahl anbieten; bei
# einem Amt mit einigen hundert Personen spart das viele Abrufe gegenüber dem Portal-Default.
PERSONEN_DELTA = 100
PERSONEN_MAX_SEITEN = 30
_PERSONEN_Q = (
    "personen?p_p_id=RisPerson&p_p_lifecycle=0&p_p_state=normal&p_p_mode=view"
    "&_RisPerson_delta={delta}&_RisPerson_cur={cur}"
)

# Doktypen, die wir als Sitzungsdokument erfassen (Anlagen/Vorlagen NICHT).
RELEVANT_SITZUNGSDOKTYPEN = {"protokoll", "protokollauszug", "beschlussuebersicht",
                             "tagesordnung", "einladung"}


# ---------------------------------------------------------------------------
# Slice 1: loadSessions-JSON -> Sitzungen
# ---------------------------------------------------------------------------
def _gremium_from_text(text_html: str, fallback: str = "") -> str:
    """Voller Gremiumname aus dem `text`-HTML einer loadSessions-Zeile.

    Der volle Name steht im `div.rp-gremium-badge` (Kürzel-Badge trägt nur 'PBA'
    o.ä.). Wir nehmen den längsten Badge-Text (= der ausgeschriebene Name)."""
    if not text_html:
        return fallback
    soup = BeautifulSoup(text_html, "html.parser")
    names = [_text(d) for d in soup.select("div.rp-gremium-badge")]
    names = [n for n in names if n]
    return max(names, key=len) if names else fallback


# ---------------------------------------------------------------------------
# Kommune-Split: welche Mitgliedsgemeinde steht hinter diesem Gremium?
# ---------------------------------------------------------------------------
# Der Suffix-Stil samt Schutz für Amtseigenes liegt in
# `doktypen.kommune_aus_suffix` (geteilt mit den beiden ALLRIS-Adaptern).
#
# "22 - Stadtvertretung Beispielstadt", aber auch "10- Finanzausschuss Musterdorf":
# das Portal setzt das Leerzeichen vor dem Bindestrich nicht durchgehend.
_NUMMER_PRAEFIX_RE = re.compile(r"^\s*(\d{1,2})\s*-")


def vorlagenart(cfg: dict, art: str) -> str:
    """Die Vorlagenart nach der Registry-Karte des Portals.

    regisafe liefert keine Art; jede Vorlage heißt „Sitzungsvorlage"
    (`parse_vorlagen`). Wo das Portal darunter nur Beschlussvorlagen führt
    (Volltext-Stichprobe 2026-10-15), macht `vorlagenart_karte`
    daraus die Beschlussvorlage, damit Beschluss-Status und Protokoll-Prompt
    greifen. Ein Änderungsantrag aus dem Titel bleibt einer.
    """
    return doktypen.vorlagenart_nach_karte(cfg, art)


def kommune_fuer_gremium(cfg: dict, gremium: str):
    """Die Mitgliedsgemeinde hinter einem Gremium — oder die Portal-Stadt.

    Eine Gemeinde mit eigenem Portal hat nichts abzuleiten (kein
    `kommune_stil` -> immer `cfg["stadt"]`). Amtsportale verwalten dagegen
    viele Gemeinden unter einem Dach, und jedes Portal schreibt den Gremiumnamen
    anders:

    - `dienststelle`: "… der Gemeinde Musterdorf",
      "… der Stadt Beispielstadt" -> `doktypen.kommune_from_dienststelle`.
    - `nummer`: Mandantennummer als Präfix
      ("45 - Stadtvertretung Beispielstadt"). Der Ortsname am Zeilenende taugt hier
      NICHT als Anker — "47 - Ausschuss für Dorfentwicklung" und "45 -
      Sonderausschuss Leitbild" tragen gar keinen, und "Leitbild" wäre eine
      erfundene Gemeinde. Die Nummer trägt sie in jeder Zeile.
    - `suffix`: der blanke Ortsname am Ende ("Gemeindevertretung
      Musterdorf"). Verglichen wird tokenweise gegen die bekannten Gemeinden,
      damit "Nord-Musterfeld" nicht auf "Süd-Musterfeld" hereinfällt, und der
      längste Treffer gewinnt.

    Greift keine Regel, bleibt es bei der Portal-Stadt: eine falsche Kommune
    ist schlimmer als eine grobe (dieselbe Lehre wie in `s3index.heal_kommune`).
    """
    stadt = cfg.get("stadt")
    stil = cfg.get("kommune_stil")
    g = re.sub(r"\s+", " ", (gremium or "")).strip()
    if not stil or not g:
        return stadt
    if stil == "dienststelle":
        return doktypen.kommune_from_dienststelle(g, stadt)
    if stil == "nummer":
        m = _NUMMER_PRAEFIX_RE.match(g)
        if not m:
            return stadt
        return (cfg.get("kommune_nummern") or {}).get(m.group(1).zfill(2), stadt)
    if stil == "suffix":
        return doktypen.kommune_aus_suffix(g, cfg.get("kommune_namen") or (), stadt,
                                           cfg.get("amtseigen", ()))
    return stadt



# ---------------------------------------------------------------------------
# Slice 3: Sitzungsdetail -> Dokumente (gemeinsame Button-Helfer)
# ---------------------------------------------------------------------------
def _button_label(btn) -> str:
    """Sprechender Dokumenttitel eines document-buttons (span.doc-title)."""
    t = btn.find("span", class_="doc-title")
    return _text(t) if t else _text(btn)


def _button_badge(btn) -> str:
    """Kürzel-Badge (z.B. 'SV' Sitzungsvorlage, 'G' Gesamtdokument)."""
    b = btn.find("span", class_="artid-badge")
    return _text(b) if b else ""


def _oeffentlich_from(text: str):
    t = (text or "").lower()
    if "nicht öffentlich" in t or "nichtöffentlich" in t or "nicht-öffentlich" in t:
        return 0
    if "öffentlich" in t:
        return 1
    return None


def _doktyp_aus_data_type(data_type: str):
    """Kanonischer Doktyp aus dem `data-type` des Buttons — oder None.

    regisafe typisiert jedes Dokument selbst; die sichtbare Beschriftung ist
    dagegen Freitext und führt in die Irre. Drei live belegte Fälle:

    - "Beratung und Beschlussfassung über einen Grundsatzbeschluss …" ist eine
      `Sitzungsunterlage` und wurde über das Wort „Beschluss" zur
      Beschlussübersicht der ganzen Sitzung.
    - Ein `SitzungsunterlageTOP` heißt bei manchem Portal „Niederschriftsauszug
      der 9. Sitzung des Ausschusses für …" — ein Auszug, aber einer FREMDEN
      Sitzung. Als Auszug DIESER Sitzung erfasst, wäre er falsch verortet.
    - Umgekehrt heißt der echte Auszug nur „Niederschriftsauszug".

    Der Auszug wird VOR der Niederschrift geprüft: beide Wörter stecken in
    demselben `data-type` ("Sitzungsniederschriftsauszug"). Gewänne die
    Niederschrift, wäre der Auszug systemweit ein Vollprotokoll (er löste die
    `pending_protocols`-Worklist auf und verdrängte in `protokollauszug` die
    stärkere Fundstelle). Ein unbekannter Typ liefert None -> der Aufrufer
    fällt auf die bisherige Label-Klassifizierung zurück.
    """
    t = (data_type or "").strip().lower()
    if not t:
        return None
    if "auszug" in t:
        return "protokollauszug"
    if "niederschrift" in t or "protokoll" in t:
        return "protokoll"
    # Bekanntmachung = öffentliche Sitzungseinladung mit Tagesordnung.
    if "bekanntmachung" in t:
        return "einladung"
    if "tagesordnung" in t:
        return "tagesordnung"
    if "beschluss" in t:
        return "beschlussuebersicht"
    if "unterlage" in t or "anlage" in t:
        return "anlage"
    if "vorlage" in t:
        return "vorlage"
    return None


def _button_doc(btn, base: str):
    """Ein document-button -> {doktyp, status, label, quelle_doc_id, pdf_url,
    freigabedatum, oeffentlich, _badge}. `resource=singleDocument`-URL bevorzugt;
    Bündel-Buttons (topDocument/wholeDocument, kein data-docid) -> None."""
    docid = btn.get("data-docid")
    href = btn.get("data-href") or ""
    if not docid or "singleDocument" not in href:
        return None                      # Gesamtdokument-/TOP-Bündel: überspringen
    label = _button_label(btn)
    badge = _button_badge(btn)
    aus_label = doktypen.classify_doktyp(label, badge)
    doktyp = _doktyp_aus_data_type(btn.get("data-type"))
    if doktyp is None:
        doktyp = aus_label
    elif doktyp == "protokoll" and aus_label not in ("protokoll", "protokollauszug"):
        # Die ANLAGEN der Niederschrift tragen denselben `data-type` wie sie
        # selbst ("01 Anlage 1 Praesentation zu TOP 5 …" ist eine
        # `Sitzungsniederschrift`). Innerhalb dieses einen Typs entscheidet
        # deshalb weiter die Beschriftung — sonst stünde jede Anlage als
        # zweites Vollprotokoll derselben Sitzung im Index.
        doktyp = "anlage"
    return {
        "doktyp": doktyp, "status": doktypen.protokoll_status(label),
        "label": label, "quelle_doc_id": str(docid),
        "pdf_url": urljoin(base, href), "freigabedatum": None,
        "oeffentlich": _oeffentlich_from(label), "_badge": _button_badge(btn),
    }


def parse_session_documents(html_text: str, base: str) -> list:
    """Sitzungsdetail-HTML -> relevante Sitzungsdokumente (Protokoll/Auszug/
    Einladung/Beschlussübersicht/Tagesordnung).

    Zwei Fundorte: die `ul.session-document-list`-Blöcke (Niederschrift,
    Bekanntmachung) und, bei Amtsportalen, die
    Protokollauszüge an den einzelnen Tagesordnungspunkten (s.
    `_auszug_dokumente`). Anlagen der Niederschrift und Gesamtdokument-Bündel
    werden verworfen (nur RELEVANT_SITZUNGSDOKTYPEN bleiben). Reine Funktion
    (kein Netz)."""
    soup = BeautifulSoup(html_text, "html.parser")
    seen, out = set(), []
    for ul in soup.find_all("ul", class_="session-document-list"):
        for btn in ul.find_all("button", class_="document-button"):
            doc = _button_doc(btn, base)
            if doc is None or doc["doktyp"] not in RELEVANT_SITZUNGSDOKTYPEN:
                continue
            if doc["quelle_doc_id"] in seen:
                continue
            seen.add(doc["quelle_doc_id"])
            out.append({k: v for k, v in doc.items() if k != "_badge"})
    for it in soup.find_all(class_="top-item"):
        for doc in _auszug_dokumente(it, base):
            if doc["quelle_doc_id"] in seen:
                continue
            seen.add(doc["quelle_doc_id"])
            out.append(doc)
    return out


def _auszug_dokumente(top_item, base: str) -> list:
    """Protokollauszüge EINES Tagesordnungspunkts, mit sprechendem Label.

    In der Quelle heißt so ein Dokument nur „Niederschriftsauszug" — ohne
    Vorlagennummer, ohne Betreff, in jeder Sitzung gleich. `protokollauszug.
    vorlage_fuer_auszug` fände seine Vorlage damit nie. Beides steht aber im
    selben `top-item`, und genau das ist die zeichengenaueste Zuordnung, die es
    gibt (Muster `adapter_oparl.auszug_docs`, das dasselbe für RIM tut).

    Doktyp, Öffentlichkeit und Protokoll-Status bleiben am ROHEN Button-Label
    hängen: der TOP-Betreff enthält Wörter wie „Nicht-Öffentlichkeit" oder
    „Entwurf", die als Aussage über das Dokument schlicht falsch wären.
    """
    vorlage, _anlagen, auszuege = _top_buttons(top_item, base)
    if not auszuege:
        return []
    nummer, titel = _top_meta(top_item)
    vnr = _parse_vorlagennummer(_button_label(vorlage[0])) if vorlage else None
    out = []
    for _btn, doc in auszuege:
        d = {k: v for k, v in doc.items() if k != "_badge"}
        d["label"] = _auszug_label(doc["label"], nummer, titel, vnr)
        out.append(d)
    return out


def _auszug_label(roh: str, nummer: str, titel: str, vnr: str) -> str:
    teile = [(roh or "Niederschriftsauszug").strip()]
    if nummer:
        teile.append(f"TOP {nummer}")
    if titel:
        teile.append(titel)
    label = " ".join(t for t in teile if t)
    return f"{label} ({vnr})" if vnr else label


def _top_buttons(top_item, base: str):
    """Die Dokument-Buttons EINES `top-item`, nach Bedeutung sortiert.

    -> (vorlage, anlagen, auszuege); `vorlage` ist ein (btn, doc)-Paar oder
    None, die beiden anderen sind Listen solcher Paare.

    Die Sitzungsvorlage erkennt man am Kürzel „SV" — und NUR daran. Manches Portal
    gibt seinen Anlagen denselben `data-type` wie der Vorlage (nur ohne
    Kürzel), ein anderes hängt an Punkte ganz ohne Vorlage bloße
    `SitzungsunterlageTOP`-Anlagen. Ohne SV-Kürzel gibt es hier also keine
    Vorlage — vorher stellte der erste beliebige Button die Kennung, und aus
    seinem Klammertext wurden Vorlagennummern wie „Empfehlungsbeschluss".
    """
    verwertbar, auszuege = [], []
    for btn in top_item.find_all("button", class_="document-button"):
        d = _button_doc(btn, base)
        if d is None:
            continue
        if d["doktyp"] == "protokollauszug":
            auszuege.append((btn, d))
        elif d["doktyp"] in ("vorlage", "anlage"):
            verwertbar.append((btn, d))
    idx = next((i for i, (b, d) in enumerate(verwertbar)
                if d["_badge"].upper() == "SV"), None)
    if idx is None:
        return None, [], auszuege
    return (verwertbar[idx],
            [p for i, p in enumerate(verwertbar) if i != idx],
            auszuege)


# ---------------------------------------------------------------------------
# Slice 4: Sitzungsdetail -> Vorlagen (Sitzungsvorlage je TOP + Anlagen)
# ---------------------------------------------------------------------------
def _parse_vorlagennummer(label: str):
    """Vorlagennummer aus 'Sitzungsvorlage (VA; GR-184/2025)' -> 'GR-184/2025'.

    In den Klammern stehen ggf. Gremien-Kürzel + die eigentliche Nummer, per ';'
    getrennt; die Nummer ist das Segment mit Jahres-Slash (…/JJJJ). Ohne Klammer-
    Inhalt (z.B. Ergänzungsvorlage) -> None.

    Eine reine Zahl ist KEINE Vorlagennummer: manches Amtsportal schreibt bei
    vielen Vorlagen nur die Mandantennummer in die Klammer ("Sitzungsvorlage
    (10)"), dieselbe Zahl bei jeder Vorlage derselben Gemeinde. Als Nummer
    ausgegeben wäre sie eine Falschaussage und träfe in der Volltextsuche und
    in `protokollauszug` wahllos fremde Vorlagen."""
    m = re.search(r"\(([^)]*)\)", label or "")
    if not m:
        return None
    inner = m.group(1).strip()
    if not inner:
        return None
    segs = [s.strip() for s in inner.split(";") if s.strip()]
    for s in segs:
        if re.search(r"/\d{4}", s):
            return s
    kand = segs[-1] if segs else None
    if kand and re.fullmatch(r"[\d.\s]+", kand):
        return None
    return kand


def _top_meta(top_item):
    """(nummer, titel) eines TOP aus dem einleitenden <p><span>Nr.</span>
    <span>Titel</span>."""
    p = top_item.find("p")
    spans = p.find_all("span") if p else []
    nummer = _text(spans[0]) if spans else ""
    titel = _text(spans[1]) if len(spans) > 1 else ""
    return nummer, titel


def parse_vorlagen(html_text: str, base: str) -> list:
    """Sitzungsdetail-HTML -> Vorlagen (je TOP eine Sitzungsvorlage + Anlagen).

    Pro `div.top-item`: die Sitzungsvorlage (Kürzel 'SV') ist die Vorlage
    (rolle 'vorlage'), die übrigen verwertbaren Buttons sind Anlagen.
    Gesamtdokument-Bündel (Badge 'G', topDocument) und Protokollauszüge fallen
    raus, ein Punkt ohne SV-Button liefert gar keine Vorlage (s.
    `_top_buttons`). source_id = schriftgutId der Vorlage. Reine Funktion."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = []
    for it in soup.find_all(class_="top-item"):
        vorlage, anlagen, _auszuege = _top_buttons(it, base)
        if vorlage is None:
            continue
        nummer, titel = _top_meta(it)
        vbtn, vdoc = vorlage
        dokumente = [{"rolle": "vorlage", "label": _button_label(vbtn),
                      "quelle_doc_id": vdoc["quelle_doc_id"], "pdf_url": vdoc["pdf_url"]}]
        for b, d in anlagen:
            dokumente.append({"rolle": "anlage", "label": _button_label(b),
                              "quelle_doc_id": d["quelle_doc_id"], "pdf_url": d["pdf_url"]})
        art_raw = "Sitzungsvorlage"
        out.append({
            "source_id": vdoc["quelle_doc_id"],
            "vorlagennummer": _parse_vorlagennummer(_button_label(vbtn)),
            "betreff": titel or _button_label(vbtn), "top_nummer": nummer,
            "vorlagenart": doktypen.refine_vorlagenart(normalize_art(art_raw), titel),
            "_art_raw": art_raw, "dokumente": dokumente,
        })
    return out


def parse_tops_tagesordnung(html_text: str) -> list:
    """Sitzungsdetail-HTML -> Tagesordnung im B1-Schema (rein, kein Netz).

    Unterschied zu `parse_vorlagen`, und der ist der ganze Punkt: dort fällt ein
    `top-item` OHNE Dokument raus (es gibt ja keine Vorlage zu erfassen), hier
    bleibt es. Ein Tagesordnungspunkt ohne Vorlage ist ein gültiger Punkt —
    „Eröffnung der Sitzung" gehört auf die Tagesordnung.

    `oeffentlich` bleibt IMMER None: die regisafe-Detailseite trägt keine
    Markierung; nichtöffentliche Punkte zeigt das Portal offenbar gar nicht erst.
    Eine Aussage wäre hier geraten."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = []
    for pos, it in enumerate(soup.find_all(class_="top-item")):
        # Wie in parse_vorlagen: nur der SV-Button ist die Sitzungsvorlage. Die
        # Bündel-Buttons ('G Gesamtdokument') hat _button_doc schon verworfen —
        # sonst stellte bei TOP 11 das Bündel die Kennung; und ein Punkt, an dem
        # nur ein Niederschriftsauszug hängt, hat keine Vorlage.
        vorlage, _anlagen, _auszuege = _top_buttons(it, "")
        sid = vnr = None
        if vorlage is not None:
            vbtn, vdoc = vorlage
            sid = vdoc["quelle_doc_id"]
            vnr = _parse_vorlagennummer(_button_label(vbtn))
        nummer, titel = _top_meta(it)
        out.append({
            "nummer": nummer or None, "betreff": titel or None,
            "oeffentlich": None, "reihenfolge": pos,
            "vorlage_source_id": sid, "vorlagennummer": vnr,
            "vorlage_id": None, "beschlussart": None, "bemerkung": None,
        })
    return out


# ---------------------------------------------------------------------------
# Slice 4b: Vorlagen-PDF (Seite 1) -> Beratungsfolge
# ---------------------------------------------------------------------------
# Das Portal hat keine Vorlagen-Detailseite; "Beratungsfolge" kommt im HTML
# nicht ein einziges Mal vor. Die Tabelle steht nur auf Seite 1 des Vorlagen-
# PDFs — dafür dort vollständig, inklusive der nichtöffentlichen Verwaltungs-
# ausschuss-Stationen, die der öffentliche Sitzungskalender gar nicht listet.
_BF_DATUM = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{4})\b")
# Die Spalte "Zur" kennt genau diese drei Werte (über alle Vorlagen eines
# Portals ausgezählt). Die Liste ist nötig, weil pdfminer benachbarte Zellen
# manchmal zu EINER Textzeile verschmilzt ("Beschlussfassung  öffentlich",
# "Ausschuss für Bildung - Jugend - Sport  Vorberatung") — dann trennt nur der
# Wortlaut die Spalten, nicht mehr die x-Position.
_BF_STATUS = ("Vorberatung", "Beschlussfassung", "Information")
# Zeitbudget der Extraktion. pdfminer hängt an pathologischen PDFs CPU-gebunden
# minutenlang (Begründung in pdftext.py); der Parse läuft deshalb als Subprozess
# mit hartem Kill. 30 s sind großzügig — gemessen braucht Seite 1 rund 43 ms.
BERATUNG_TIMEOUT = int(os.environ.get("REGISAFE_BERATUNG_TIMEOUT", "30"))

# Kindprozess: PDF von stdin, Textfragmente von Seite 1 als JSON nach stdout.
# Je Fragment [y1, x0, text] — erst die Koordinaten machen aus den Zellen wieder
# eine Tabelle, der reine Textauszug würfelt ihre Reihenfolge durcheinander.
_BF_FRAGMENT_CODE = (
    "import sys, io, json\n"
    "from pdfminer.high_level import extract_pages\n"
    "from pdfminer.layout import LTTextLineHorizontal, LAParams\n"
    "flach = []\n"
    "def walk(o):\n"
    "    if isinstance(o, LTTextLineHorizontal):\n"
    "        t = o.get_text().strip()\n"
    "        if t: flach.append([round(o.y1, 1), round(o.x0, 1), t])\n"
    "    elif hasattr(o, '__iter__'):\n"
    "        for k in o: walk(k)\n"
    "for seite in extract_pages(io.BytesIO(sys.stdin.buffer.read()), maxpages=1,\n"
    "                           laparams=LAParams(char_margin=1.0, line_margin=0.3)):\n"
    "    walk(seite)\n"
    "    break\n"
    "sys.stdout.write(json.dumps(flach))\n"
)


def parse_beratungsfolge_pdf(pdf_bytes: bytes, timeout: int = None, kuerzel=None) -> list:
    """Seite 1 einer regisafe-Vorlage -> Beratungsfolge im Zielschema.

    -> [{gremium, sitzungsdatum, status, beschluss, oeffentlich}]; leere Liste,
    wenn das PDF keinen Block "Beratungsfolge" trägt.

    Die Beratungsfolge ist Beiwerk zur Vorlage: ein unlesbares, gescanntes oder
    pathologisches PDF darf die Erfassung der Vorlage selbst nicht kippen — weder
    per Ausnahme noch per Hänger. Beides endet in der leeren Liste."""
    return _beratungsfolge_aus_zeilen(_pdf_zeilen(pdf_bytes, timeout), kuerzel)


def _pdf_zeilen(pdf_bytes: bytes, timeout: int = None) -> list:
    """Seite 1 -> Zeilen, je Zeile [(x0, text), ...] von links nach rechts."""
    roh = pdftext._run_python_subprocess(
        _BF_FRAGMENT_CODE, pdf_bytes,
        BERATUNG_TIMEOUT if timeout is None else timeout)
    try:
        flach = json.loads(roh) if roh else []
    except ValueError:
        return []
    return _gruppiere_zeilen(flach)


def _gruppiere_zeilen(flach: list) -> list:
    """Textfragmente [y1, x0, text] -> Zeilen. Rein (kein Netz, kein Subprozess).

    Gruppiert nach y-Position (Toleranz 3pt): pdfminer liefert die Tabellenzellen
    als eigene Textfragmente, ihre Zeilenzugehörigkeit steckt nur in y."""
    flach = sorted(flach, key=lambda z: (-z[0], z[1]))
    zeilen, aktuell, y_ref = [], [], None
    for y, x, t in flach:
        if y_ref is not None and abs(y_ref - y) > 3:
            zeilen.append(sorted(aktuell))
            aktuell, y_ref = [], None
        if y_ref is None:
            y_ref = y
        aktuell.append((x, t))
    if aktuell:
        zeilen.append(sorted(aktuell))
    return zeilen


def _beratungsfolge_aus_zeilen(zeilen: list, kuerzel=None) -> list:
    """Reine Funktion: Zeilen (s. _pdf_zeilen) -> Stationen.

    Drei Layouts, je Portal eines:
    - Kopf „Beratungsfolge | Zur | Sitzungsdatum".
    - „Beratungsfolge:" allein, darunter „Nr. | Sitzungskennung | Datum |
      Status | Beratungszweck | TOP"; das Gremium steht nur als Kürzel
      („VA 17.03.2026"), aufgelöst über die Registry-Karte `gremium_kuerzel`.
    - Kopf „Beratungsfolge | Status | Sitzungstermin", ohne Zweck.
    """
    kopf = None
    for i, zeile in enumerate(zeilen):
        if any(t.rstrip(":") == "Beratungsfolge" for _, t in zeile):
            kopf = (i, zeile)
            break
    if kopf is None:
        return []
    i, zeile = kopf
    if len(zeile) == 1 and i + 1 < len(zeilen):
        unter = dict((t, x) for x, t in zeilen[i + 1])
        if "Sitzungskennung" in unter:
            return _folge_mit_kennung(zeilen[i + 2:], unter, kuerzel or {})
    spalten = dict((t, x) for x, t in zeile)
    x_gremium = spalten.get("Beratungsfolge")
    x_status = spalten.get("Zur")
    x_datum = next((x for t, x in spalten.items() if t.startswith("Sitzungsdatum")), None)
    if x_gremium is not None and x_status is None and {"Status", "Sitzungstermin"} <= set(spalten):
        return _folge_aus_spalten(zeilen[i + 1:], x_gremium, spalten["Status"],
                                  spalten["Sitzungstermin"], mit_zweck=False)
    if x_gremium is None or x_status is None or x_datum is None:
        # Der Block ist da, aber die Spalten sind es nicht: geändertes Layout
        # oder eine verschmolzene Kopfzeile. Ohne den Hinweis liefe das als
        # stiller Totalausfall — alle Vorlagen ohne Beratungsfolge, ohne Spur.
        print(f"[regisafe] WARN Beratungsfolge: Tabellenkopf unbekannt "
              f"({[t for _, t in zeile]})", flush=True)
        return []

    return _folge_aus_spalten(zeilen[i + 1:], x_gremium, x_status, x_datum, mit_zweck=True)


def _folge_aus_spalten(zeilen, x_gremium, x_status, x_datum, mit_zweck):
    """Stationen Zeile für Zeile; eine umgebrochene Zeile hängt am Gremium davor."""
    out = []
    for zeile in zeilen:
        station = _station_aus_zeile(zeile, x_gremium, x_status, x_datum, mit_zweck)
        if station is not None:
            out.append(station)
            continue
        rest = _fortsetzung(zeile, x_gremium, out[-1]["gremium"] if out else None)
        if rest is None:
            break
        out[-1]["gremium"] = f"{out[-1]['gremium']} {rest}"
    return out


_BF_KENNUNG = re.compile(r"^([A-ZÄÖÜ]{1,8})\b")


def _spalte(spalten: dict, x: float):
    """Die Spalte, in die ein Fragment an Position x fällt (die letzte links davon)."""
    links = [(sx, name) for name, sx in spalten.items() if sx <= x + 5]
    return max(links)[1] if links else None


def _iso(text: str):
    m = _BF_DATUM.search(text or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def _folge_mit_kennung(zeilen: list, spalten: dict, kuerzel: dict) -> list:
    """Layout mit Sitzungskennung: je Zeile Kürzel samt Datum, Öffentlichkeit und Zweck. Ein
    unbekanntes Kürzel bleibt stehen, wie es ist: geraten wird kein Gremium."""
    out = []
    for zeile in zeilen:
        zellen = {}
        for x, t in zeile:
            zellen.setdefault(_spalte(spalten, x), []).append(t)
        kennung = " ".join(zellen.get("Sitzungskennung") or [])
        m = _BF_KENNUNG.match(kennung)
        if not m:
            break
        zweck = " ".join(zellen.get("Beratungszweck") or [])
        out.append({
            "gremium": kuerzel.get(m.group(1), m.group(1)),
            "sitzungsdatum": _iso(" ".join(zellen.get("Datum") or [])) or _iso(kennung),
            "status": next((s for s in _BF_STATUS if s in zweck), None),
            "beschluss": None,
            "oeffentlich": _oeffentlich_from(" ".join(zellen.get("Status") or [])),
        })
    return out


# Ein Gremiumname endet nie auf Komma oder Bindewort. Tut er es doch, hat der
# Zeilenumbruch ihn abgeschnitten ("Ausschuss für Klimaschutz, Planen und" +
# "Bauen", "Ausschuss für Finanzen," + "Kinderbetreuung und Tourismus"). Das
# unterscheidet die Fortsetzung vom Betreff, der direkt unter der Tabelle steht
# und in 7 von 69 Vorlagen auf DERSELBEN x-Position beginnt — die Koordinate
# allein trennt die beiden also nicht.
_BF_ABGESCHNITTEN = re.compile(r"(,|-|\b(?:und|oder|der|die|das|für))$", re.I)


def _fortsetzung(zeile, x_gremium, vorheriges_gremium):
    """Zweite Zeile eines umgebrochenen Gremiumnamens -> ihr Text, sonst None."""
    if vorheriges_gremium is None or len(zeile) != 1:
        return None
    if not _BF_ABGESCHNITTEN.search(vorheriges_gremium.strip()):
        return None
    x, text = zeile[0]
    if abs(x - x_gremium) > 1:
        return None
    return text.strip()


def _station_aus_zeile(zeile, x_gremium, x_status, x_datum, mit_zweck=True):
    """Eine Tabellenzeile -> Station, oder None wenn die Zeile nicht dazugehört.

    Anker ist NICHT das Datum, sondern der Status: die Spalte "Sitzungsdatum"
    bleibt leer, solange eine Station noch keinen Termin hat (das Schema lässt
    das ausdrücklich zu, s. `store.py`). Über das Datum verankert, hätte eine
    solche Zeile den Block beendet und alle Stationen darunter still verschluckt
    — bei einer Vorlage also ausgerechnet die Beschlussfassung des Rates.
    Ohne Zweck-Spalte (`mit_zweck=False`, Probewinkel) ankert der Öffentlichkeitsvermerk."""
    links = [t for x, t in zeile if x < x_status - 5]
    rechts = " ".join(t for x, t in zeile if x >= x_status - 5)
    if not links:
        return None
    gremium = re.sub(r"\s+", " ", " ".join(links)).strip()
    status = next((s for s in _BF_STATUS if s in rechts), None)
    oeffentlich = _oeffentlich_from(rechts)
    if mit_zweck and status is None:
        # pdfminer hat Gremium und Status zu EINER Textzeile verschmolzen.
        status = next((s for s in _BF_STATUS if gremium.endswith(s)), None)
        if status is None:
            return None
        gremium = gremium[: -len(status)].strip()
    if not mit_zweck and oeffentlich is None:
        return None
    return {"gremium": gremium,
            "sitzungsdatum": _iso(" ".join(t for x, t in zeile if x >= x_datum - 5)),
            "status": status, "beschluss": None, "oeffentlich": oeffentlich}


# ---------------------------------------------------------------------------
# Slice 5: Personenliste -> [{person_id, name, detail_url}]
# ---------------------------------------------------------------------------
_ANREDE_RE = re.compile(r"^(Herr|Frau)\b\s*", re.I)
_AMT_RE = re.compile(r"^(Bürgermeister(?:in)?|Ortsbürgermeister(?:in)?|Dr\.|Prof\.|Dipl\.[-\w]*)\s+", re.I)


def amt_aus_person_name(raw: str):
    """Das Amt aus der Personen-Überschrift („Herr Bürgermeister Erich Bollmann").

    regisafe hängt die Funktion NICHT an die Mitgliedschaft — die Gremienliste
    der Detailseite trägt nur Namen. Der Kopf trägt sie, und die Listenseite
    markiert den Bürgermeister sogar mit eigenen CSS-Klassen (`has-mayor`).
    `_clean_person_name` schnitt sie bisher heraus und warf sie weg.

    Dieselbe Regel wie für die Namenspräfixe der übrigen Familien
    (`aemter.amt_aus_name`): ein akademischer Grad ist kein Amt, ein „a. D."
    ist keins mehr."""
    return aemter.amt_aus_name(" ".join((raw or "").split()))


def _verortbares_amt(text):
    """Der Text, wenn JEDER Teil ein benanntes Amt bis zum Ratsvorsitz ist.

    „Ratsvorsitzender und Ortsbürgermeister" ja, „1. Vorsitzende" (Vorsitz
    wovon?) und „Gleichstellungsbeauftragte" nicht: `amt_zu_gremium` hängt ein
    Amt an den Rat oder Ortsrat, und ein Vorsitz ohne Gremium stünde dort falsch."""
    text = " ".join((text or "").split())
    teile = [t for t in re.split(r"\s+und\s+|\s*,\s*", text) if t]
    if not teile:
        return None
    for t in teile:
        a = aemter.amt(t)
        if not a or a["generisch"] or a["rang"] > aemter.RANG_RATSVORSITZ:
            return None
    # Kommagetrennt wie jede Mehrfachrolle (`aemter.amt`, `s3gremien`).
    return ", ".join(teile)


def _clean_person_name(raw: str) -> str:
    n = re.sub(r"\s+", " ", (raw or "")).strip()
    n = _ANREDE_RE.sub("", n).strip()
    while True:
        n2 = _AMT_RE.sub("", n).strip()
        if n2 == n:
            break
        n = n2
    return n


def parse_personen_liste(html_text: str, resp_url: str = "") -> list:
    """regisafe-Personenübersicht -> [{person_id, name, detail_url}].

    Anonymisierte Einträge ('Name im nicht öffentl. Bereich', span.rp-text-italic)
    werden übersprungen. Der Name steht in der letzten Textzeile der h3-Überschrift
    (davor Anrede/Amt). Reine Funktion (kein Netz)."""
    soup = BeautifulSoup(html_text, "html.parser")
    out, seen = [], set()
    for it in soup.find_all("div", class_="rp-result"):
        a = it.find("a", href=re.compile(r"personId=\d+", re.I))
        if a is None:
            continue
        pid = re.search(r"personId=(\d+)", a["href"]).group(1)
        h3 = it.find("h3")
        if h3 is None or h3.find("span", class_="rp-text-italic"):
            continue                       # nicht-öffentlicher Eintrag
        lines = [ln.strip() for ln in h3.get_text("\n").split("\n") if ln.strip()]
        raw_name = lines[-1] if lines else ""
        name = _clean_person_name(raw_name)
        if not name or pid in seen:
            continue
        seen.add(pid)
        # Manche Amtsportale markieren das Amt nur hier, nicht in der
        # Überschrift der Detailseite (`is-mayor-data`, s. `amt_aus_person_name`);
        # andere schreiben es als eigene Zeile zwischen Anrede und Namen.
        marke = it.find("p", class_="is-mayor-data")
        vorn = [ln for ln in lines[:-1] if not _ANREDE_RE.fullmatch(ln)]
        funktion = _verortbares_amt(marke.get_text(" ") if marke else " ".join(vorn))
        out.append({
            "person_id": pid, "name": name,
            "detail_url": urljoin(resp_url, a["href"]) if a.get("href") else None,
            "funktion": funktion,
        })
    return out


# ---------------------------------------------------------------------------
# Slice 6: Personendetail -> Anreicherung (Foto/E-Mail/Kontakt/Gremien)
# ---------------------------------------------------------------------------
# personPortletEmail("<account>","<host>", "_RisPerson_mail<Kind>") — die Adresse
# steht (ohne JS) nur in diesem Skript-Aufruf. Business bevorzugt vor Privat.
_EMAIL_CALL_RE = re.compile(
    r'personPortletEmail\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]*)"', re.I)

# Kontakt-Label (span.sr-only) -> unser Feld.
_CONTACT_FIELD = [
    ("adresse", "anschrift"), ("anschrift", "anschrift"),
    ("mobil", "mobil"), ("handy", "mobil"),
    ("telefon", "telefon"),
]


def _reconstruct_email(html_text: str):
    business = private = other = None
    for acc, host, placeholder in _EMAIL_CALL_RE.findall(html_text):
        addr = f"{acc}@{host}"
        pl = placeholder.lower()
        if "business" in pl:
            business = business or addr
        elif "private" in pl or "privat" in pl:
            private = private or addr
        else:
            other = other or addr
    return business or other or private


def _fraktion_aus_abschnitt(soup):
    """Die Fraktion aus dem Abschnitt „Gruppen und Fraktionen" — oder None.

    Der Name steht dort NICHT in einer Überschrift, sondern in einem
    `<p class="h3">` innerhalb einer `.rp-result`-Kachel. Die frühere Suche
    `fh.find_next(h3..h6)` lief deshalb aus dem Abschnitt heraus und griff die
    nächste Überschrift der Seite: mal „Partei", mal „Anschrift" — also durchgehend eine falsche Fraktion.

    Gesucht wird deshalb nur noch INNERHALB des Abschnitts (`div
    .rp-results-detail`, das die Überschrift trägt). Ist er leer, gibt es keine
    Fraktion — dann ist None die richtige Antwort.
    """
    fh = soup.find(re.compile(r"^h[2-5]$"),
                   string=re.compile(r"(Gruppen und Fraktionen|Fraktion)", re.I))
    if fh is None:
        return None
    abschnitt = (fh.find_parent("div", class_=_cls("rp-results-detail"))
                 or fh.find_parent(["section", "div"]))
    if abschnitt is None:
        return None
    for el in abschnitt.find_all(class_=_cls("rp-result")):
        # Überschriften-Tag ODER die h3-Klasse — beide Schreibweisen kommen vor.
        name = el.find(re.compile(r"^h[3-6]$")) or el.find(class_=_cls("h3"))
        text = _text(name) if name is not None else ""
        if text:
            return text
    return None


def parse_person_detail(html_text: str, base: str) -> dict:
    """regisafe-Personendetail -> {name, foto_url, email, telefon, mobil,
    anschrift, fraktion, gremien:[{gremium, rolle}]}. Reine Funktion (kein Netz).

    Foto/Kontakt kommen aus HTML (kein OParl); die Foto-URL ist tokenisiert und
    muss in DERSELBEN Session geladen werden (Liferay img_id_token). Die E-Mail
    steht nur im personPortletEmail-Skriptaufruf und wird daraus rekonstruiert."""
    soup = BeautifulSoup(html_text, "html.parser")
    out = {"name": None, "foto_url": None, "email": _reconstruct_email(html_text),
           "telefon": None, "mobil": None, "anschrift": None,
           "fraktion": None, "funktion": None, "gremien": []}

    # Name aus der sichtbaren Personen-Überschrift ("Herr Bürgermeister Erich
    # Bollmann"). NICHT aus <title>: Personen ohne veröffentlichten Vornamen
    # bekommen dort das generische "Personen Detailseite", das sonst als Name
    # in die Anreicherung liefe und den korrekten Listennamen überschriebe.
    head = soup.find("h2", class_=_cls("h1"))
    if head is not None:
        out["name"] = _clean_person_name(_text(head)) or None
        out["funktion"] = amt_aus_person_name(_text(head))

    img = soup.find("img", src=re.compile(r"user_(?:male|female)_portrait", re.I))
    if img is not None and img.get("src"):
        out["foto_url"] = urljoin(base, img["src"])

    # Kontaktliste (li mit span.sr-only-Label + Wert-span)
    for ul in soup.find_all("ul", class_="rp-detail-contact-list"):
        for li in ul.find_all("li"):
            lbl = li.find("span", class_="sr-only")
            label = _text(lbl).lower().rstrip(":").strip() if lbl else ""
            field = next((f for kw, f in _CONTACT_FIELD if label.startswith(kw)), None)
            if not field or out.get(field):
                continue
            vals = [_text(sp) for sp in li.find_all("span")
                    if "sr-only" not in (sp.get("class") or [])]
            val = next((v for v in vals if v), None)
            if val:
                out[field] = re.sub(r"\s+", " ", val).strip()

    out["fraktion"] = _fraktion_aus_abschnitt(soup)

    # Gremien: Überschrift 'Gremien' -> nachfolgende Gremium-Überschriften
    gh = soup.find(re.compile(r"^h[2-5]$"), string=re.compile(r"^\s*Gremien\s*$"))
    if gh is not None:
        cont = gh.find_parent(["section", "div"]) or soup
        seen = set()
        for hh in cont.find_all(re.compile(r"^h[3-6]$")):
            name = _text(hh)
            low = name.lower()
            if not name or low in ("gremien", "parteien", "partei") or name in seen:
                continue
            seen.add(name)
            out["gremien"].append({"gremium": name, "rolle": None})
    return out


def _years_in_window(start_date: date, end_date: date) -> list:
    """Jahre, die das Fenster [start_date .. end_date] berührt (loadSessions
    liefert je Jahr eine Liste -> ein Abruf pro Jahr)."""
    return list(range(start_date.year, end_date.year + 1))


# ---------------------------------------------------------------------------
# Netz-Shells (nicht unit-getestet; reine Parser oben sind es)
# ---------------------------------------------------------------------------
def list_sitzungen(session, cfg, start_date: date, end_date: date = None) -> list:
    """Alle Sitzungen im Fenster [start_date .. end_date] (Default end = heute+400).

    loadSessions liefert je Jahr; das Fenster kann den Jahreswechsel schneiden ->
    ein Abruf pro berührtem Jahr. Reine Metadaten (Gremium/Datum/Detail-URL),
    ohne Dokumente."""
    end_date = end_date or (date.today() + timedelta(days=400))
    lo, hi = start_date.isoformat(), end_date.isoformat()
    out = {}
    for year in _years_in_window(start_date, end_date):
        url = cfg["base"] + _LOADSESSIONS_Q.format(year=year)
        r = session.get(url, timeout=60)
        r.raise_for_status()
        r.encoding = "utf-8"
        for s in parse_sessions(r.text):
            sd = s.get("sitzungsdatum") or ""
            if (not sd) or (lo <= sd <= hi):
                out[s["source_id"]] = s
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
    return sorted(out.values(), key=lambda s: s.get("sitzungsdatum") or "")


def _fetch_detail(session, cfg, sitzung):
    """Sitzungsdetail-HTML einer Sitzung laden (mit Pause)."""
    url = sitzung.get("detail_url") or (cfg["base"] + f"sitzungen?sitzungId={sitzung['source_id']}")
    time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
    r = session.get(url, timeout=60)
    r.raise_for_status()
    r.encoding = "utf-8"
    return r.text, r.url


def list_sitzungen_kuenftig(session, cfg, von: date, bis: date) -> list:
    """Künftige Sitzungen im Fenster [von, bis]. Netz-Shell.

    regisafe braucht keinen eigenen Kalender-Endpunkt: `loadSessions` liefert das
    ganze Jahr, künftige Termine inklusive. Die Sitzungen kommen ohne Dokumente
    (die stehen erst auf dem Detail) — genau das erwartet der Kalender-Lauf."""
    out = []
    for s in list_sitzungen(session, cfg, von, bis):
        s = dict(s)
        s.setdefault("dokumente", [])
        out.append(s)
    return out


def list_tops(session, cfg, sitzung: dict) -> list:
    """Tagesordnung EINER Sitzung. Netz-Shell um parse_tops_tagesordnung."""
    html_text, _ = _fetch_detail(session, cfg, sitzung)
    return parse_tops_tagesordnung(html_text)


def list_sitzungsdokumente(session, cfg, start_date: date):
    """Sitzungen im Fenster -> Sitzungen mit Protokoll-/Einladungs-Dokumenten.

    Je Sitzung wird die Detailseite geladen und `parse_session_documents`
    ausgewertet; Sitzungen ohne relevantes Dokument fallen raus. Signatur passt
    zu scrape_incremental.session_protokolle_incremental(..., adapter=<dies>)."""
    out = []
    for s in list_sitzungen(session, cfg, start_date):
        try:
            html_text, resp_url = _fetch_detail(session, cfg, s)
        except Exception as ex:
            print(f"[{cfg['stadt']}] WARN Sitzungsdetail {s['source_id']}: {ex!r}", flush=True)
            continue
        docs = parse_session_documents(html_text, resp_url)
        if not docs:
            continue
        oeff = 1 if any(d.get("oeffentlich") == 1 for d in docs) else None
        out.append({
            "source_id": s["source_id"], "gremium": s.get("gremium"),
            "sitzungsdatum": s.get("sitzungsdatum"), "oeffentlich": oeff,
            "kommune": kommune_fuer_gremium(cfg, s.get("gremium")),
            "detail_url": s.get("detail_url"),
            "dokumente": docs,
        })
    return out


def fetch_sitzungsdokument(session, s3, cfg, sitzung, doc, save_local=False):
    """Lädt EIN Sitzungsdokument nach GCS (idempotent über den Objekt-Key).

    Gleiche Form wie adapter_session.fetch_sitzungsdokument; die regisafe-PDF-URL ist bereits
    absolut (data-href). Bereits vorhandene Objekte werden nicht neu geladen."""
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
        rp = session.get(urljoin(cfg["base"], doc["pdf_url"]), timeout=120)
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


def list_vorlagen(session, cfg, start_date: date) -> dict:
    """Sitzungen im Fenster -> Vorlagen (dict id -> record).

    Vorlagen stehen nur auf den Sitzungsdetailseiten -> wir listen die Sitzungen
    und extrahieren je Sitzung die Sitzungsvorlagen. freigabedatum wird über das
    Sitzungsdatum approximiert (regisafe trägt kein Freigabedatum). Die vollständige
    Dokumentliste (Vorlage + Anlagen) reist in rec['_dokumente'] mit -> `fetch`
    braucht die Detailseite nicht erneut."""
    out = {}
    for s in list_sitzungen(session, cfg, start_date):
        try:
            html_text, resp_url = _fetch_detail(session, cfg, s)
        except Exception as ex:
            print(f"[{cfg['stadt']}] WARN Vorlagen-Detail {s['source_id']}: {ex!r}", flush=True)
            continue
        for v in parse_vorlagen(html_text, resp_url):
            rid = store.make_id(cfg["slug"], v["source_id"])
            if rid in out:
                continue                    # dieselbe Vorlage kann in mehreren Sitzungen liegen
            out[rid] = {
                "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": QUELLE,
                "source_id": v["source_id"], "volfdnr": None,
                "vorlagennummer": v["vorlagennummer"], "betreff": v["betreff"],
                "dienststelle": s.get("gremium"),
                "kommune": kommune_fuer_gremium(cfg, s.get("gremium")),
                "vorlagenart": vorlagenart(cfg, v["vorlagenart"]), "_art_raw": v["_art_raw"],
                "freigabedatum": s.get("sitzungsdatum"),
                "detail_url": s.get("detail_url"), "_dokumente": v["dokumente"],
            }
    return out


def fetch(session, s3, cfg, rec, save_local=False):
    """Lädt Vorlage + Anlagen einer regisafe-Vorlage nach GCS (Ordner-pro-Vorlage).
    Idempotent über das Vorlage-Haupt-PDF. rec['_dokumente'] stammt aus der bereits
    geparsten Sitzungsdetailseite (kein erneuter Detail-Request nötig)."""
    import hashlib
    stem = rec["source_id"]
    main_key = s3util.doc_key(cfg["slug"], stem, 0, "vorlage")
    res = {"ok": False, "skipped": False, "error": None,
           "vorlagennummer": rec.get("vorlagennummer"),
           "pdf_dateiname": None, "pdf_url": None, "pdf_doc_id": None,
           "dokument_label": rec.get("vorlagennummer"),
           "s3_key": main_key, "s3_url": s3util.s3_uri(main_key),
           "dokumente": [], "beratungen": []}
    try:
        docs = rec.get("_dokumente") or []
        if not docs:
            res["error"] = "keine Dokumente"
            return res
        existing_main = s3util.object_exists(s3, main_key)
        stored = []
        for idx, d in enumerate(docs):
            rolle = d.get("rolle", "anlage" if idx else "vorlage")
            key = s3util.doc_key(cfg["slug"], stem, idx, rolle, d.get("label"))
            entry = {"reihenfolge": idx, "rolle": rolle, "label": d.get("label"),
                     "quelle_doc_id": d.get("quelle_doc_id"), "pdf_url": d.get("pdf_url"),
                     "s3_key": key, "s3_url": s3util.s3_uri(key), "bytes": None, "sha256": None}
            existing = s3util.object_exists(s3, key)
            if existing and existing > 0:
                entry["bytes"] = existing
            else:
                time.sleep(PDF_PAUSE + random.uniform(0, 0.2))
                try:
                    rp = session.get(urljoin(cfg["base"], d["pdf_url"]), timeout=120)
                    rp.raise_for_status()
                except Exception as ex:
                    if rolle == "vorlage":
                        res["error"] = f"Vorlage-Download fehlgeschlagen: {ex!r}"
                        return res
                    continue
                if not rp.content.startswith(b"%PDF"):
                    if rolle == "vorlage":
                        res["error"] = f"kein PDF-Inhalt (ctype={rp.headers.get('content-type')})"
                        return res
                    continue
                s3util.put_pdf_bytes(s3, key, rp.content, metadata={
                    "vorlagennummer": rec.get("vorlagennummer") or "", "slug": cfg["slug"],
                    "source_id": stem, "rolle": rolle})
                entry["bytes"] = len(rp.content)
                entry["sha256"] = hashlib.sha256(rp.content).hexdigest()
                if rolle == "vorlage":
                    # Die Beratungsfolge steht NUR auf Seite 1 dieses PDFs (das
                    # Portal-HTML kennt sie nicht) -> aus den Bytes lesen, die
                    # ohnehin gerade durchlaufen. Kein zusätzlicher Request.
                    res["beratungen"] = parse_beratungsfolge_pdf(
                        rp.content, kuerzel=cfg.get("gremium_kuerzel"))
                if save_local:
                    os.makedirs(PDF_DIR, exist_ok=True)
                    with open(os.path.join(PDF_DIR, f"{cfg['slug']}_{stem}_{idx:02d}.pdf"), "wb") as f:
                        f.write(rp.content)
            stored.append(entry)
        res["dokumente"] = stored
        main = next((e for e in stored if e["rolle"] == "vorlage"), stored[0])
        res.update({"pdf_dateiname": f"{stem}/{os.path.basename(main['s3_key'])}",
                    "pdf_url": main["pdf_url"], "pdf_doc_id": main["quelle_doc_id"],
                    "dokument_label": main["label"], "s3_key": main["s3_key"],
                    "s3_url": main["s3_url"], "skipped": bool(existing_main), "ok": True})
        return res
    except Exception as ex:
        res["error"] = repr(ex)
        return res


def list_personen(session, cfg) -> list:
    """Personenübersicht über ALLE Seiten -> [{person_id, name, detail_url}].

    Der Liferay-SearchContainer blättert (`_RisPerson_delta` = Einträge je
    Seite, `_RisPerson_cur` = Seitenzahl, 1-basiert). Ohne die Schleife kam nur
    die erste Seite an, bei großen Ämtern nur ein Fünftel der Personen
    (am 2026-08-24 live nachgezählt).

    Zwei Abbrüche und ein Deckel. Schluss ist, sobald eine Seite **keine neue**
    Person mehr bringt — ignoriert ein Portal den `cur`-Parameter, liefert es
    sonst endlos dieselbe Seite. Eine Seite mit weniger als `PERSONEN_DELTA`
    Einträgen ist die letzte und spart den Leerabruf. `PERSONEN_MAX_SEITEN` ist
    der harte Riegel dahinter: lieber eine unvollständige Liste als ein Lauf,
    der das Job-Budget aller Kommunen aufbraucht.
    """
    out, gesehen = [], set()
    for seite in range(1, PERSONEN_MAX_SEITEN + 1):
        if seite > 1:
            time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        url = cfg["base"] + _PERSONEN_Q.format(delta=PERSONEN_DELTA, cur=seite)
        r = session.get(url, timeout=60)
        r.raise_for_status()
        r.encoding = "utf-8"
        gefunden = parse_personen_liste(r.text, r.url)
        neu = [p for p in gefunden if p["person_id"] not in gesehen]
        if not neu:
            break
        for p in neu:
            gesehen.add(p["person_id"])
            out.append(p)
        if len(gefunden) < PERSONEN_DELTA:
            break
    return out


def run(cfg, start_date: date, workers=WORKERS, save_local=False):
    """Initial-Load: Sitzungen -> Vorlagen (Metadaten + PDFs) -> DB + GCS.
    (Sitzungsdokumente/Protokolle laufen über scrape_incremental.)"""
    conn = store.connect()
    store.init_db(conn)
    session = make_session()
    print(f"[{cfg['stadt']}] Sitzungen ab {start_date} ...", flush=True)
    records = list_vorlagen(session, cfg, start_date)
    print(f"[{cfg['stadt']}] Vorlagen im Fenster: {len(records)}", flush=True)
    store.upsert_meta(conn, records.values())
    s3 = s3util.get_client()
    total = len(records)
    done = up = sk = 0
    errors = []
    for rid, rec in records.items():
        res = fetch(session, s3, cfg, rec, save_local=save_local)
        done += 1
        if res["ok"]:
            store.update_pdf(conn, rid, res)
            sk += 1 if res["skipped"] else 0
            up += 0 if res["skipped"] else 1
            if done % 10 == 0:
                conn.commit()
        else:
            errors.append((rid, res["error"]))
        if done % 10 == 0 or done == total:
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


def parse_sessions(json_text: str) -> list:
    """loadSessions-JSON -> [{source_id, gremium, sitzungsdatum, uhrzeit, ort,
    detail_url}]. Reine Funktion (kein Netz).

    Anfangszeit und Ort stehen bereits im Jahres-JSON — die Sitzungsdetailseite
    (ein Request je Sitzung) wird dafuer nicht gebraucht. Sie heissen hier
    `uhrzeit`/`ort` wie in allen anderen Adaptern; gehaertet wird beides an
    einer Stelle (s3sitzungen.norm_uhrzeit/norm_ort)."""
    data = json.loads(json_text)
    out = []
    for ev in data:
        sid = str(ev.get("sitzungId") or "").strip()
        if not sid:
            continue
        start = ev.get("start") or ""
        sdatum = start[:10] if len(start) >= 10 else None
        gremium = _gremium_from_text(ev.get("text", ""), (ev.get("label") or "").strip())
        out.append({
            "source_id": sid, "gremium": gremium, "sitzungsdatum": sdatum,
            "uhrzeit": start or None, "ort": ev.get("location") or None,
            "detail_url": ev.get("sessionLink") or None,
        })
    return out
