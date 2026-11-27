#!/usr/bin/env python3
"""Adapter für more! rubin (`*.gremien.info`) — die sechste RIS-Familie.

Hinter dem Vue-Frontend der beiden Sylt-Portale liegt ein **offenes JSON-API**
unter `/api.php`: kein Login, kein Cookie, kein CSRF-Token, kein Gate. Damit ist
das die einzige unserer sechs Familien, bei der überhaupt nichts geparst werden
muss — es gibt nur Felder umzubenennen. Die Software führt zwar auch OParl, hat
es je Mandant aber deaktiviert (`/oparl` antwortet „OParl is not active"); das
API ist ohnehin reicher (Beratungsfolge mit Status, Anwesenheit, Raum-Adresse).

Endpunkte, die dieser Adapter benutzt (alle live verifiziert am 2026-08-24):
- `GET  ?id=calendar&action=get&from=YYYY-MM&to=YYYY-MM&view=list`
      Kalender über beliebig viele Monate in EINEM Request. Trägt Uhrzeit,
      Raum samt Adresse und `niederschrift_status`.
- `POST ?` (multipart) `id=submissions&action=search&kriterium=vl&from=&to=&entry=`
      Vorlagen-Recherche, nach Datum absteigend, Blätterung über `entry`.
- `GET  ?id=submissions&action=get&submission_id=<id>`
      Vorlagendetail: Federführung, Anlagen, Beratungsfolge.
- `GET  ?id=meetings&action=get&meeting_id=<id>&with_agenda_item_documents=true`
      Sitzungsdetail: Dokumente, Tagesordnung, Teilnehmer.
- `GET  ?id=organizations&action=bodies` / `&action=body&body_id=<id>`
      Körperschaften (= die Kommunen hinter einem Portal) und ihre Gremien.
- `GET  ?id=committees&action=get&committee_id=<id>`
      Gremium mit den Mitgliedern, nach Fraktion gruppiert.

**Ein Portal trägt mehrere Kommunen.** `amt-sylt` führt neben dem Amt die
Gemeinden Hörnum, Kampen, List auf Sylt und Wenningstedt-Braderup; das ist
dieselbe Lage wie bei den niedersächsischen Samtgemeinden. Die Kommune kommt
deshalb aus der Körperschaft des Gremiums (`Koerperschaftsnummer` → Name der
`body`), nicht aus der Portal-Stadt.

Nur lokale Libs: requests. Kein BeautifulSoup — es gibt kein HTML.
"""
import os
import re
import sys
import time
import random
import argparse
import threading
from datetime import date, timedelta

import aemter
import person_merge
import s3util
import store
import doktypen
from adapter_session import normalize_art
from scrape_vorlagen import make_session, sanitize

QUELLE = "rubin"

# Die Sitzungsdokumente tragen ein echtes `documentDate`/`origin_created_at` —
# anders als bei ALLRIS und regisafe ist das ein belastbares Freigabedatum.
SITZUNGSDOK_HAT_FREIGABEDATUM = True

REQUEST_PAUSE = 0.30
PDF_PAUSE = 0.20
WORKERS = 1   # der Server verträgt nur einen Abruf zur Zeit (s. beratung_nachlesen)

ROOT = os.path.dirname(os.path.abspath(__file__))
PDF_DIR = os.path.join(ROOT, "pdfs")

CITIES = {
    "amtsylt": {"slug": "amtsylt", "stadt": "Amt Landschaft Sylt",
                "base": "https://amt-sylt.gremien.info/"},
    "gemeindesylt": {"slug": "gemeindesylt", "stadt": "Gemeinde Sylt",
                     "base": "https://westerland.gremien.info/"},
    # Emsland (2026-09-23): eine Körperschaft („Pbg."). Einladung und
    # Niederschrift stellt das Portal NICHT öffentlich bereit, auch nicht mit
    # `with_documents=true` — nur Vorlagen, Anlagen und vereinzelt Auszüge.
    "papenburg": {"slug": "papenburg", "stadt": "Stadt Papenburg",
                  "base": "https://papenburg.gremien.info/",
                  # „Sitzungsvorlage" ist der Beschluss-Zweig neben der
                  # Mitteilungsvorlage (s. `doktypen.vorlagenart_nach_karte`).
                  "vorlagenart_karte": {"Sitzungsvorlage": "Beschlussvorlage"}},
    # Kreis Pinneberg (Welle 5, 2026-09-25): eigene Domain, dieselbe
    # rubin-Oberfläche und `/api.php` wie unter gremien.info.
    "uetersen": {"slug": "uetersen", "stadt": "Stadt Uetersen",
                 "base": "https://ratsinfo.uetersen.de/"},
    # Landkreis Aurich (Welle 7, 2026-10-15). Wie Papenburg ohne öffentliche
    # Niederschrift: an den Sitzungen hängen nur Protokollauszüge.
    "dornum": {"slug": "dornum", "stadt": "Gemeinde Dornum",
               "base": "https://dornum.gremien.info/"},
}

_TL = threading.local()


def _iso_datum(stempel) -> str:
    """'2026-08-21 12:17:25' -> '2026-08-21'. Leeres/kaputtes -> None."""
    s = (stempel or "").strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else None


# ---------------------------------------------------------------------------
# Vorlagen-Recherche
# ---------------------------------------------------------------------------
def parse_vorlagen_suche(daten: dict, cfg: dict = None) -> list:
    """Trefferliste der Vorlagen-Recherche -> Records (reine Funktion).

    Die Trefferzeile trägt bereits Betreff, Vorlagennummer (`alias`),
    Vorlagenart (`type.name`) und die fertige PDF-URL — für den Index braucht
    es also keinen Detail-Request. Federführung und Beratungsfolge holt erst
    `fetch` nach.
    """
    out = []
    for r in daten.get("results") or []:
        betreff = (r.get("name") or "").strip()
        art_raw = ((r.get("type") or {}).get("name") or "").strip()
        out.append({
            "source_id": str(r.get("id") or ""),
            "vorlagennummer": (r.get("alias") or "").strip() or None,
            "betreff": betreff,
            "vorlagenart": doktypen.refine_vorlagenart(
                doktypen.vorlagenart_nach_karte(cfg, normalize_art(art_raw)), betreff),
            "_art_raw": art_raw,
            "freigabedatum": _iso_datum(r.get("origin_created_at")),
            "pdf_url": r.get("documentUrl") or None,
            "seiten": r.get("documentPageCount"),
        })
    return out


def parse_vorlage_detail(daten: dict) -> dict:
    """Vorlagendetail -> Federführung, Dokumente (Vorlage + Anlagen), Beratungsfolge.

    Reine Funktion. Drei Dinge, die man den Feldern nicht ansieht:

    - **Der Gremiumname der Beratungsfolge muss ausgeschrieben sein.** Die
      Station selbst nennt nur das Kürzel (`gremium: "WE-BA"`); der volle Name
      steht im eingebetteten `committee`. Nur der trifft die Namen, unter denen
      dasselbe Gremium in `gremien.json` und im Explorer-Filter steht.
    - **`status` ist der Beratungsstand** („verhandelt"), NICHT das Ergebnis.
      `beschluss` bleibt leer: was beschlossen wurde, steht im Protokoll, und
      genau von dort holt es `build_beschluss_status`.
    - **`topstatus_lang` ist die Öffentlichkeit**, nicht der Stand.
    """
    haupt = {
        "reihenfolge": 0, "rolle": "vorlage",
        "label": (daten.get("alias") or daten.get("documentName") or "").strip() or None,
        "quelle_doc_id": daten.get("compositeId") or str(daten.get("id") or ""),
        "pdf_url": daten.get("documentUrl") or None,
    }
    dokumente = [haupt]
    for i, a in enumerate(daten.get("attachments") or [], start=1):
        dokumente.append({
            "reihenfolge": i, "rolle": "anlage",
            "label": (a.get("beschreibung") or a.get("documentName")
                      or a.get("dateiname") or "").strip() or None,
            "quelle_doc_id": a.get("compositeId") or str(a.get("id") or ""),
            "pdf_url": a.get("documentUrl") or None,
        })

    beratungen = []
    for c in daten.get("consultations") or []:
        gremium = ((c.get("committee") or {}).get("Bezeichnung") or "").strip()
        oeff = None
        lang = (c.get("topstatus_lang") or "").strip().lower()
        if lang:
            oeff = 0 if lang.startswith("nicht") else 1
        beratungen.append({
            "gremium": gremium or (c.get("gremium") or "").strip() or None,
            "sitzungsdatum": _iso_datum(c.get("sitzungsdatum")),
            "status": (c.get("status") or "").strip() or None,
            "beschluss": None,
            "oeffentlich": oeff,
        })

    return {
        "dienststelle": ((daten.get("department") or {}).get("Bezeichnung") or "").strip() or None,
        "dokumente": dokumente,
        "beratungen": beratungen,
    }


# ---------------------------------------------------------------------------
# Körperschaften -> Gremienkarte (Name + Kommune je Gremium-Kürzel)
# ---------------------------------------------------------------------------
# Ein Portal trägt mehrere Körperschaften. Eine davon ist eine echte Kommune
# („Gemeinde Hörnum", „Amt Landschaft Sylt"), die übrigen sind Zweckverbände.
_KOMMUNE_KOERPER = re.compile(r"^(Amt|Stadt|Gemeinde|Samtgemeinde|Flecken)\b")


def kommune_aus_koerperschaft(name: str, cfg: dict):
    """Ist diese Körperschaft eine Kommune — und wenn ja, welche?

    Ein Schulverband ist keine Kommune. Stünde er als eine im Explorer-Filter,
    behauptete der Filter eine Verwaltungsebene, die es nicht gibt; die Vorlagen
    des Verbands gehören zum Portal-Träger. Gleiche Regel wie bei den
    niedersächsischen Samtgemeinden (`doktypen.kommune_from_dienststelle`).
    """
    n = (name or "").strip()
    return n if _KOMMUNE_KOERPER.match(n) else cfg["stadt"]


def gremien_karte(koerperschaften: list, details: dict, cfg: dict) -> dict:
    """{Gremium-Kürzel -> {name, kommune, koerperschaft}} aus den Körperschaften.

    Der Kalender nennt am Termin nur das Kürzel (`gremium_1: "WE-BA"`), und der
    Sitzungstitel steht im Genitiv („Sitzung des Bauausschusses der Gemeinde …")
    — er trifft damit kein Gremium in `gremien.json`. Der ausgeschriebene Name
    steht ausschließlich an der Körperschaft, und von dort kommt zugleich die
    Kommune.
    """
    karte = {}
    for k in koerperschaften or []:
        bid = str(k.get("id") or "")
        detail = (details or {}).get(bid) or {}
        kname = (detail.get("name") or k.get("name") or "").strip()
        kommune = kommune_aus_koerperschaft(kname, cfg)
        for c in detail.get("committees") or []:
            kuerzel = str(c.get("id") or "").strip()
            if not kuerzel:
                continue
            karte[kuerzel] = {"name": (c.get("name") or "").strip() or kuerzel,
                              "kommune": kommune, "koerperschaft": kname}
    return karte


# ---------------------------------------------------------------------------
# Kalender
# ---------------------------------------------------------------------------
def _ort_aus_raum(raum: dict):
    """Raum-Objekt -> eine Ortsangabe. Leere Felder fallen weg."""
    if not raum:
        return None
    adr = raum.get("address") or {}
    teile = [raum.get("name") or raum.get("Bezeichnung"),
             adr.get("street") or raum.get("Strasse"),
             " ".join(x for x in [adr.get("zip_code") or raum.get("PLZ"),
                                  adr.get("location") or raum.get("Ort")] if x)]
    teile = [str(t).strip() for t in teile if t and str(t).strip()]
    return ", ".join(teile) or None


# Sobald eine Niederschrift vorliegt, stellt die Quelle der Sitzungsnummer ein
# `ni_` voran („2026-WE-BA-218" -> „ni_2026-WE-BA-218") und fuellt erst dann
# `nummer_si` mit der Original-Nummer. Roh uebernommen laege dieselbe Sitzung
# danach ein ZWEITES Mal in GCS und im Index — einmal mit Einladung, einmal mit
# Protokoll. Der Anker ist deshalb die Nummer OHNE Praefix; den Detail-Abruf
# nimmt die API in beiden Schreibweisen an (live gegengeprueft 2026-08-24).
def _ohne_ni(wert) -> str:
    roh = str(wert or "").strip()
    return roh[3:] if roh.startswith("ni_") else roh


def _sitzungs_id(meeting: dict) -> str:
    return _ohne_ni(meeting.get("nummer_si") or meeting.get("nummer"))


def parse_kalender(daten: dict, gremien: dict = None) -> list:
    """Kalender-JSON -> Sitzungen (reine Funktion).

    **Fraktionssitzungen fallen raus.** Sie sind parteiinterne Termine, keine
    Gremiensitzungen — und sie tragen nie eine Niederschrift (gemessen am
    2026-08-24: Gemeinde Sylt führt 112 davon in 13 Monaten, keine einzige mit
    Protokoll). Im Sitzungsindex wären sie 112 leere Einträge.

    `hat_protokoll` kommt direkt aus der Quelle (`niederschrift_status`) — kein
    anderes unserer RIS sagt so früh, ob eine Niederschrift schon vorliegt.
    """
    gremien = gremien or {}
    out = []
    for m in daten.get("meetings") or []:
        if str(m.get("fraktionssitzung") or "0") != "0":
            continue
        sid = _sitzungs_id(m)
        if not sid:
            continue
        kuerzel = (m.get("gremium_1") or "").strip()
        treffer = gremien.get(kuerzel) or {}
        out.append({
            "source_id": sid,
            "gremium": treffer.get("name") or kuerzel or None,
            "kommune": treffer.get("kommune"),
            "sitzungsdatum": _iso_datum(m.get("datum")),
            "uhrzeit": m.get("beginn") or None,
            "ort": _ort_aus_raum(m.get("room")) or (m.get("raum") or None),
            "hat_protokoll": bool(m.get("niederschrift_status")),
            "detail_url": m.get("full_url") or None,
        })
    return out


# ---------------------------------------------------------------------------
# Sitzungsdokumente
# ---------------------------------------------------------------------------
# Doktyp aus der TYP-ID, nicht aus dem Label. Die Labels sind Freitext und
# wechseln je Mandant („Beschlusstext (…)", „Öffentliches Protokoll der …");
# die IDs sind Stammdaten der Software und über beide Portale identisch.
#
# 5 („Beschluss") und 6 („Auszug") sind BEIDE Protokollauszüge — am Inhalt
# gegengeprüft, nicht am Namen: die PDFs beginnen wörtlich mit „Auszug aus der
# Niederschrift über die 9. Sitzung …" bzw. „Auszug aus dem Protokoll über die
# 25. Sitzung …". Ein abgedruckter Beschlussvorschlag ist das nicht.
DOKTYP_JE_TYP_ID = {
    1: "einladung",            # „Bekanntmachung" — die Ladung zur Sitzung
    8: "protokoll",            # „Protokoll (öffentlich)" — die Niederschrift
    5: "protokollauszug",
    6: "protokollauszug",
}

# Diese Typen gehören zur VORLAGE, nicht zur Sitzung (sie hängen am TOP nur mit).
_VORLAGEN_TYPEN = {4, 13, 14}

# Standard-Tagesordnungspunkte („Begrüßung", „Beschlussfassung über die
# Tagesordnung") tragen Platzhalter-Nummern wie 80 oder 10000. Echte Vorlagen-
# Ids sind 16-stellig; alles Kürzere ist keine Vorlage, sondern ein Füllwert.
_VORLAGE_ID_MIN = 10


def _vorlage_id(wert):
    v = str(wert or "").strip()
    return v if v.isdigit() and len(v) >= _VORLAGE_ID_MIN else None


def _dokument(doc, doktyp, vorlage_source_id=None) -> dict:
    return {
        "doktyp": doktyp,
        "label": (doc.get("documentName") or "").strip() or None,
        # Die compositeId beginnt mit der Sitzungsnummer und traegt deshalb ab
        # dem Eintreffen der Niederschrift dasselbe `ni_` (s. `_sitzungs_id`).
        # Ungestrippt laege jedes Dokument danach ein zweites Mal in GCS.
        "quelle_doc_id": _ohne_ni(doc.get("compositeId") or doc.get("id")),
        "pdf_url": doc.get("documentUrl") or None,
        "freigabedatum": _iso_datum(doc.get("documentDate")
                                    or doc.get("origin_created_at")),
        "oeffentlich": 1,
        "vorlage_source_id": vorlage_source_id,
    }


def parse_sitzungsdokumente(sitzung: dict) -> list:
    """Sitzungsdetail -> Sitzungsdokumente (reine Funktion).

    Zwei Fundorte: die Sitzung selbst (`documents`: Bekanntmachung, Protokoll)
    und die Tagesordnungspunkte (`agenda_items[].documents`: die Auszüge). Der
    Auszug traegt seine Vorlagenzuordnung direkt am TOP — genauer als jede
    Textheuristik, und der Grund, warum diese Familie den Kopf-Scan aus
    `protokollauszug.py` gar nicht braucht.
    """
    out = []
    for doc in sitzung.get("documents") or []:
        tid = (doc.get("documentType") or {}).get("id")
        doktyp = DOKTYP_JE_TYP_ID.get(tid)
        if doktyp:
            out.append(_dokument(doc, doktyp))

    for top in sitzung.get("agenda_items") or []:
        vid = _vorlage_id(top.get("vorlagennummer"))
        for doc in top.get("documents") or []:
            tid = (doc.get("documentType") or {}).get("id")
            if tid in _VORLAGEN_TYPEN:
                continue
            doktyp = DOKTYP_JE_TYP_ID.get(tid)
            if doktyp:
                out.append(_dokument(doc, doktyp, vorlage_source_id=vid))
    return out


# ---------------------------------------------------------------------------
# Tagesordnung
# ---------------------------------------------------------------------------
def parse_tagesordnung(sitzung: dict) -> list:
    """Sitzungsdetail -> Tagesordnung im B1-Schema (reine Funktion).

    Anders als bei `parse_sitzungsdokumente` bleibt ein Punkt OHNE Vorlage
    stehen: „Begrüßung" gehört auf die Tagesordnung. Seine Platzhalter-Nummer
    (80, 10000, 22) ist aber keine Vorlagenkennung und wird verworfen — sonst
    zeigte die Verknüpfung auf eine Vorlage, die es nicht gibt.
    """
    out = []
    for pos, t in enumerate(sitzung.get("agenda_items") or []):
        out.append({
            "nummer": (t.get("number") or t.get("topnummer") or "").strip() or None,
            "betreff": (t.get("title") or "").strip() or None,
            "oeffentlich": None,
            "reihenfolge": pos,
            "vorlage_source_id": _vorlage_id(t.get("vorlagennummer")),
            "vorlagennummer": None,
            "vorlage_id": None,
            "beschlussart": None,
            "bemerkung": None,
        })
    return out


# ---------------------------------------------------------------------------
# Gremium + Mitglieder (Stammdaten)
# ---------------------------------------------------------------------------
# Die Rolle im Gremium steht in `pivot.funktion`, NICHT im Feld `funktion` an der
# Person — dort steht der akademische Grad („Dipl. Ing."). Wer das verwechselt,
# bekommt eine Gremien-Tabelle voller Doktortitel und keinen einzigen Vorsitz.
#
# Getrennt wird an „;" und an einem Schrägstrich MIT Leerzeichen ringsum
# („Gemeindevertreter / Ausschussvorsitzender"). Ein Schrägstrich OHNE
# Leerzeichen gehoert zum Wort und bleibt stehen („Gemeindevertreter/in") —
# sonst entstuende die Rolle „in".
_ROLLEN_TRENNER = re.compile(r"\s*;\s*|\s+/\s+")


# Ein Vorsitz ohne Zusatz, also der des Gremiums selbst; „stellv. Vorsitzende",
# „Fraktionsvorsitzender" oder „Vorsitzender des Seniorenbeirats" bleiben stehen.
_BLANKER_VORSITZ = re.compile(r"^(vorsitz|vorsitzende[rn]?|vorsitzende/r|"
                              r"ausschussvorsitz(?:ende[rn]?|ende/r)?)$", re.I)


def _rollen(funktion) -> list:
    roh = re.sub(r"^[-\s\t]+", "", str(funktion or "")).strip()
    return [r.strip() for r in _ROLLEN_TRENNER.split(roh) if r.strip()]


def _name(p: dict):
    """„Vorname Name" aus den getrennten Feldern, ein akademischer Grad davor.

    `fullName` ist je Mandant anders gebaut: Sylt „Bürgermeisterin  Stefanie
    Böhm", Uetersen „Woschei, Dirk, Bürgermeister " (Name, Vorname, Titel). Das
    dritte Komma-Feld machte aus dem Komma-Tausch „Dirk, Woschei". Fehlt eins
    der beiden Felder, bleibt `fullName`."""
    vorname = " ".join(str(p.get("Vorname") or "").split())
    name = " ".join(str(p.get("Name") or "").split())
    if not (vorname and name):
        return (p.get("fullName") or "").strip() or None
    grad = person_merge.grad_aus_name(str(p.get("Titel") or ""))
    return " ".join(filter(None, (grad, vorname, name)))


def _amt_aus_titel(p: dict):
    """Ein Amt im Feld `Titel` („Bürgermeister", „Bürgervorsteher"), sonst None.

    Uetersen führt seinen Bürgermeister in der Ratsversammlung als „Mitglied"
    ohne Stimmrecht; das Amt steht nur dort. Ein akademischer Grad im selben
    Feld ist kein Amt (`aemter.amt` kennt ihn nicht)."""
    titel = " ".join(str(p.get("Titel") or "").split())
    return titel if titel and aemter.amt(titel) else None


def _hat_foto(roh):
    """`hasImage` der Quelle -> True | False | None (Feld fehlt)."""
    if roh is None:
        return None
    return str(roh).strip().lower() in ("1", "true")


def parse_gremium(daten: dict) -> dict:
    """Gremium-Detail -> {name, kommune, mitglieder[]} (reine Funktion).

    Die Mitglieder stehen nach Fraktion gruppiert; die Fraktion ist damit die
    GRUPPE, nicht ein Feld an der Person. Der Vorsitz steht als `chairman_id`
    am Gremium — dort und nicht an der Person, und ohne diesen Weg bliebe er
    unsichtbar, wo die Funktionsspalte leer ist (bei more! rubin oft).

    Ein Mitglied ohne Funktionsangabe bekommt die Rolle „Mitglied": `None`
    wäre in der Gremien-Tabelle eine Lücke, obwohl die Quelle eindeutig ist.
    """
    eltern = daten.get("parent_organization") or {}
    vorsitz = str(daten.get("chairman_id") or "").strip()

    mitglieder = []
    for f in daten.get("factions") or []:
        fraktion = (f.get("name") or f.get("Bezeichnung") or "").strip() or None
        for p in f.get("members") or []:
            pid = str(p.get("Personalnummer") or p.get("id") or "").strip()
            if not pid:
                continue
            rollen = _rollen(((p.get("pivot") or {}).get("funktion")))
            if vorsitz and pid != vorsitz:
                # Nennt das Gremium seinen Vorsitz, gilt der, nicht ein zweiter
                # blanker „Vorsitzender" in der Funktionsspalte (Uetersen, BUuS:
                # chairman_id Sommer, Funktion auch bei Nowatzki, 2026-09-28).
                rollen = [r for r in rollen if not _BLANKER_VORSITZ.match(r)]
            if pid == vorsitz and not any("vorsitz" in r.lower() for r in rollen):
                rollen.append("Vorsitz")
            amt = _amt_aus_titel(p)
            if amt and not any(amt.casefold() in r.casefold() for r in rollen):
                rollen = (rollen or ["Mitglied"]) + [amt]
            mitglieder.append({
                "source_id": pid,
                "name": _name(p),
                "fraktion": fraktion,
                "rolle": ", ".join(rollen) if rollen else "Mitglied",
                "anrede": (p.get("Anrede") or "").strip() or None,
                # `Titel` ist der akademische Grad; das Feld `funktion` AN DER
                # PERSON traegt ihn ebenfalls („Dipl. Ing.") und ist NICHT die
                # Rolle im Gremium — die steht allein in `pivot.funktion`.
                "titel": (p.get("Titel") or p.get("funktion") or "").strip() or None,
                # Das Bild selbst liefert `foto_url`; hier steht nur, ob es eins
                # gibt. Drei Zustände: ein fehlendes Feld ist kein Nein, und
                # auf ein Nein löscht der Personen-Lauf die Kopie.
                "hat_foto": _hat_foto(p.get("hasImage")),
            })

    return {
        "source_id": str(daten.get("id") or ""),
        "name": (daten.get("name") or "").strip() or None,
        "kommune": (eltern.get("name") or "").strip() or None,
        "mitglieder": mitglieder,
    }


def foto_url(cfg: dict, person_id) -> str:
    """Bild-Endpunkt des Portals für eine Person mit `hat_foto` (Papenburg).

    Öffentlich, ohne Cookie; gefunden in der `Avatar`-Komponente des
    Frontend-Bundles. Für eine Person ohne Bild antwortet er mit einer
    XML-Fehlermeldung, die `cache_foto` als Nicht-Bild verwirft."""
    return f"{cfg['base']}api.php?id=258&user_id={person_id}&action=view"


# ---------------------------------------------------------------------------
# Netz-Shells (nicht unit-getestet; die reinen Parser oben sind es)
# ---------------------------------------------------------------------------
def _api(session, cfg, params: dict, timeout=90):
    """GET auf `/api.php` mit Pause. Gibt das geparste JSON zurück."""
    time.sleep(REQUEST_PAUSE + random.uniform(0, 0.15))
    r = session.get(cfg["base"] + "api.php", params=params, timeout=timeout)
    r.raise_for_status()
    return r.json()


def _suche(session, cfg, kriterium: str, von: date, bis: date, entry: int):
    """POST-Recherche (multipart). Die Datumsfelder heißen `from`/`to`.

    **Nicht `datum_von`/`datum_bis`** — das sind die Query-Parameter der
    Weboberfläche. Mit den falschen Namen filtert die API still gar nicht und
    liefert das Gesamtarchiv zurück; der Lauf sähe dann wie ein riesiges
    Nachzugs-Fenster aus, statt zu scheitern.
    """
    felder = {"id": "submissions", "action": "search", "kriterium": kriterium,
              "from": von.isoformat(), "to": bis.isoformat(), "entry": str(entry)}
    time.sleep(REQUEST_PAUSE + random.uniform(0, 0.15))
    r = session.post(cfg["base"] + "api.php",
                     files={k: (None, v) for k, v in felder.items()}, timeout=90)
    r.raise_for_status()
    return r.json()


def gremien_karte_laden(session, cfg) -> dict:
    """Gremienkarte des Portals (Kürzel -> Name + Kommune). Ein Abruf je Körperschaft.

    Fällt der Abruf aus, ist eine leere Karte kein Beinbruch: die Sitzungen
    tragen dann das Gremium-Kürzel statt des Namens und die Portal-Stadt als
    Kommune. Ein Wurf hier würde einen ganzen Pass reißen, obwohl die
    Dokumente selbst erreichbar sind.
    """
    koerper = _api(session, cfg, {"id": "organizations", "action": "bodies"})
    details = {}
    for k in koerper or []:
        bid = str(k.get("id") or "")
        if not bid:
            continue
        try:
            details[bid] = _api(session, cfg, {"id": "organizations", "action": "body",
                                               "body_id": bid})
        except Exception as ex:  # noqa: BLE001
            print(f"[{cfg['stadt']}] WARN Körperschaft {bid}: {ex!r}", flush=True)
    return gremien_karte(koerper, details, cfg)


def list_vorlagen(session, cfg, start_date: date) -> dict:
    """Vorlagen im Fenster [start_date .. heute] (dict id -> record).

    Die Recherche liefert seitenweise (15 bzw. 20 je Mandant) und ist nach
    Datum absteigend sortiert; geblättert wird über den `entry`-Offset, bis
    `result_count` erreicht ist. Die Seitengröße wird NICHT angenommen, sondern
    aus der Antwort gelesen — sie ist je Mandant eine andere Einstellung.
    """
    heute = date.today()
    # Die Gremienkarte einmal je Pass laden: `fetch` braucht sie, um die
    # Kommune zu bestimmen, und läuft in Threads — ein Nachladen dort wäre ein
    # Rennen um denselben Abruf.
    if not cfg.get("_gremien"):
        try:
            cfg["_gremien"] = gremien_karte_laden(session, cfg)
        except Exception as ex:  # noqa: BLE001
            print(f"[{cfg['stadt']}] WARN Gremienkarte: {ex!r}", flush=True)
            cfg["_gremien"] = {}
    out, entry, gesamt = {}, 0, None
    while True:
        daten = _suche(session, cfg, "vl", start_date, heute, entry)
        treffer = parse_vorlagen_suche(daten, cfg)
        if gesamt is None:
            gesamt = int(daten.get("result_count") or 0)
        if not treffer:
            break
        for v in treffer:
            if not v["source_id"]:
                continue
            rid = store.make_id(cfg["slug"], v["source_id"])
            out.setdefault(rid, {
                "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": QUELLE,
                "source_id": v["source_id"], "volfdnr": None,
                "vorlagennummer": v["vorlagennummer"], "betreff": v["betreff"],
                "dienststelle": None, "kommune": cfg["stadt"],
                "vorlagenart": v["vorlagenart"], "_art_raw": v["_art_raw"],
                "freigabedatum": v["freigabedatum"],
                "detail_url": cfg["base"] + f"submission?id={v['source_id']}",
                "_pdf_url": v["pdf_url"],
            })
        entry += len(treffer)
        if entry >= (gesamt or 0):
            break
    return out


def fetch(session, s3, cfg, rec, save_local=False):
    """Lädt Vorlage + Anlagen einer Vorlage nach GCS (Ordner-pro-Vorlage).

    Idempotent über das Haupt-PDF. Anders als bei regisafe reist die
    Dokumentliste NICHT im Listing mit — die Recherche kennt die Anlagen nicht,
    also wird hier das Detail geholt. Es liefert im selben Zug Federführung,
    Beratungsfolge und die Kommune (über die Körperschaft des Gremiums).
    """
    import hashlib
    stem = rec["source_id"]
    main_key = s3util.doc_key(cfg["slug"], stem, 0, "vorlage")
    res = {"ok": False, "skipped": False, "error": None,
           "vorlagennummer": rec.get("vorlagennummer"),
           "vorlagenart": rec.get("vorlagenart"), "betreff": rec.get("betreff"),
           "dienststelle": None, "kommune": None,
           "pdf_dateiname": None, "pdf_url": None, "pdf_doc_id": None,
           "dokument_label": rec.get("vorlagennummer"),
           "s3_key": main_key, "s3_url": s3util.s3_uri(main_key),
           "dokumente": [], "beratungen": []}
    try:
        detail = _api(session, cfg, {"id": "submissions", "action": "get",
                                     "submission_id": stem})
        geparst = parse_vorlage_detail(detail)
        res["dienststelle"] = geparst["dienststelle"]
        res["beratungen"] = geparst["beratungen"]
        karte = cfg.get("_gremien") or {}
        for b in geparst["beratungen"]:
            treffer = next((v for v in karte.values() if v["name"] == b["gremium"]), None)
            if treffer:
                res["kommune"] = treffer["kommune"]
                break

        docs = [d for d in geparst["dokumente"] if d.get("pdf_url")]
        if not docs:
            res["error"] = "keine Dokumente"
            return res
        existing_main = s3util.object_exists(s3, main_key)
        stored = []
        for d in docs:
            idx = d["reihenfolge"]
            key = s3util.doc_key(cfg["slug"], stem, idx, d["rolle"], d.get("label"))
            entry = {"reihenfolge": idx, "rolle": d["rolle"], "label": d.get("label"),
                     "quelle_doc_id": d.get("quelle_doc_id"), "pdf_url": d.get("pdf_url"),
                     "s3_key": key, "s3_url": s3util.s3_uri(key),
                     "bytes": None, "sha256": None}
            vorhanden = s3util.object_exists(s3, key)
            if vorhanden and vorhanden > 0:
                entry["bytes"] = vorhanden
            else:
                time.sleep(PDF_PAUSE + random.uniform(0, 0.2))
                try:
                    rp = session.get(d["pdf_url"], timeout=120)
                    rp.raise_for_status()
                except Exception as ex:  # noqa: BLE001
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
                    "vorlagennummer": rec.get("vorlagennummer") or "", "slug": cfg["slug"],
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
                    "pdf_url": main["pdf_url"], "pdf_doc_id": main["quelle_doc_id"],
                    "dokument_label": main["label"], "s3_key": main["s3_key"],
                    "s3_url": main["s3_url"], "skipped": bool(existing_main), "ok": True})
        return res
    except Exception as ex:  # noqa: BLE001
        res["error"] = repr(ex)
        return res


def _monate(von: date, bis: date):
    """('YYYY-MM', 'YYYY-MM') für den Kalender-Abruf."""
    return von.strftime("%Y-%m"), bis.strftime("%Y-%m")


def list_sitzungen(session, cfg, von: date, bis: date = None) -> list:
    """Sitzungen im Fenster. EIN Request, egal wie viele Monate.

    Der Kalender nimmt Monatsgrenzen; auf den Tag genau wird nachgefiltert.
    """
    bis = bis or (date.today() + timedelta(days=400))
    a, b = _monate(von, bis)
    daten = _api(session, cfg, {"id": "calendar", "action": "get",
                                "from": a, "to": b, "view": "list"}, timeout=120)
    karte = cfg.get("_gremien") or gremien_karte_laden(session, cfg)
    cfg["_gremien"] = karte
    lo, hi = von.isoformat(), bis.isoformat()
    return [s for s in parse_kalender(daten, karte)
            if not s["sitzungsdatum"] or lo <= s["sitzungsdatum"] <= hi]


def _sitzung_detail(session, cfg, source_id: str) -> dict:
    return _api(session, cfg, {"id": "meetings", "action": "get",
                               "meeting_id": source_id,
                               "with_agenda_item_documents": "true"}, timeout=120)


def list_sitzungsdokumente(session, cfg, start_date: date):
    """Sitzungen im Fenster -> Sitzungen mit Protokoll-/Einladungs-/Auszug-Dokumenten.

    Signatur passt zu `scrape_incremental.session_protokolle_incremental(..., adapter=…)`.
    """
    out = []
    for s in list_sitzungen(session, cfg, start_date, date.today()):
        try:
            detail = _sitzung_detail(session, cfg, s["source_id"])
        except Exception as ex:  # noqa: BLE001
            print(f"[{cfg['stadt']}] WARN Sitzungsdetail {s['source_id']}: {ex!r}", flush=True)
            continue
        docs = parse_sitzungsdokumente(detail)
        if not docs:
            continue
        out.append({
            "source_id": s["source_id"], "gremium": s.get("gremium"),
            "sitzungsdatum": s.get("sitzungsdatum"), "oeffentlich": 1,
            "kommune": s.get("kommune") or cfg["stadt"],
            "detail_url": s.get("detail_url"), "dokumente": docs,
        })
    return out


def fetch_sitzungsdokument(session, s3, cfg, sitzung, doc, save_local=False):
    """Lädt EIN Sitzungsdokument nach GCS (idempotent über den Objekt-Key).

    Die `documentUrl` der Quelle ist bereits absolut und tokenfrei — anders als
    bei anderen RIS muss hier nichts nachgeschlagen oder neu gebaut werden.
    """
    import hashlib
    key = s3util.sitzungsdok_key(cfg["slug"], sitzung["source_id"],
                                 doc["doktyp"], doc["quelle_doc_id"])
    out = {**doc, "s3_key": key, "s3_url": s3util.s3_uri(key),
           "ok": False, "skipped": False, "error": None, "bytes": None, "sha256": None}
    try:
        vorhanden = s3util.object_exists(s3, key)
        if vorhanden and vorhanden > 0:
            out.update({"ok": True, "skipped": True, "bytes": vorhanden})
            return out
        time.sleep(PDF_PAUSE + random.uniform(0, 0.2))
        rp = session.get(doc["pdf_url"], timeout=120)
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
            fn = (f"{cfg['slug']}_sitzung_{sanitize(str(sitzung['source_id']))}"
                  f"_{doc['doktyp']}_{sanitize(str(doc['quelle_doc_id']))}.pdf")
            with open(os.path.join(PDF_DIR, fn), "wb") as f:
                f.write(rp.content)
        return out
    except Exception as ex:  # noqa: BLE001
        out["error"] = repr(ex)
        return out


def list_sitzungen_kuenftig(session, cfg, von: date, bis: date) -> list:
    """Künftige Sitzungen im Fenster [von, bis] (Kalender-Job)."""
    out = []
    for s in list_sitzungen(session, cfg, von, bis):
        s = dict(s)
        s.setdefault("dokumente", [])
        out.append(s)
    return out


def list_tops(session, cfg, sitzung: dict) -> list:
    """Tagesordnung EINER Sitzung. Netz-Shell um `parse_tagesordnung`."""
    return parse_tagesordnung(_sitzung_detail(session, cfg, sitzung["source_id"]))


def list_gremien(session, cfg) -> list:
    """Alle Gremien des Portals samt Mitgliedern (Stammdaten-Pass).

    Ein Abruf je Gremium. more! rubin hat KEINEN öffentlichen Personen-Endpunkt
    — Personen entstehen deshalb aus den Gremien-Mitgliedern, nicht andersherum.
    Was die Quelle nicht führt: Telefon, E-Mail, Anschrift und die Historie
    beendeter Mitgliedschaften (nur der Amtsstand). Ein Foto nur, wo das
    Portal es pflegt (`hat_foto`, s. `foto_url`).
    """
    karte = cfg.get("_gremien") or gremien_karte_laden(session, cfg)
    cfg["_gremien"] = karte
    out = []
    for kuerzel in karte:
        try:
            g = parse_gremium(_api(session, cfg, {"id": "committees", "action": "get",
                                                  "committee_id": kuerzel}))
        except Exception as ex:  # noqa: BLE001
            print(f"[{cfg['stadt']}] WARN Gremium {kuerzel}: {ex!r}", flush=True)
            continue
        # Die KARTE gewinnt: `parse_gremium` liest den rohen Namen der
        # Körperschaft, die Karte hat darauf schon `kommune_aus_koerperschaft`
        # angewandt. Sonst stünde „Abwasserzweckverband Sylt" als eigene
        # Kommune im Explorer-Filter — ein Zweckverband ist keine.
        g["kommune"] = karte[kuerzel]["kommune"]
        out.append(g)
    return out
