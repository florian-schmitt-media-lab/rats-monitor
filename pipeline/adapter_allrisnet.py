#!/usr/bin/env python3
"""Adapter für ALLRIS net (Wicket).

ALLRIS-net-Portale rendern die vo040-Trefferliste mit unterschiedlichen Spalten
(„Körperschaft"/„Vertretung", „Vorlage freigegeben", teils ohne „Art");
gelesen wird deshalb jede Spalte über den Tabellenkopf, nie über ihre Position.
Ein Portal ohne vo040 liefert Vorlagen nur über die Tagesordnungen
(`_vorlagen_aus_tagesordnungen`).

Dieselbe Software wie der Alt-Pfad in `scrape_vorlagen.py`, aber eine
ANDERE Familie als das ALLRIS **classic** in `adapter_allris.py`: dort CC-e-gov
mit `vo020_r`/`to010_r`-Masken, hier ALLRIS net 4.1.7 auf Apache Wicket.

Der Schlüssel zum ganzen Portal in einem Satz: **die Übersichten sind
Wicket-AJAX, die Detailseiten sind server-gerendert.** Wer `vo040`, `si010` oder
`gr010` schlicht abruft, bekommt 20 KB Gerüst und null Zeilen — die Tabelle
liegt in einer zweiten Antwort, deren URL in einem `Wicket.Timer.set(...)` im
HTML steht und pro Session-Render einen anderen Zähler trägt („0-1.0-",
„2-1.0-", …). Sie wird deshalb bei JEDEM Aufruf frisch aus dem HTML gelesen
(`ajax_url`); mitzuführender Zustand entsteht dabei nicht. `vo020`, `to010`,
`gr020` und `kp020` sind dagegen ganz normale HTML-Seiten.

Was dieser Adapter aus dem Bestand wiederverwendet statt es nachzubauen:
- `scrape_vorlagen.extract_documents` / `parse_beratungsfolge` — die
  Vorlagendetailseite `vo020` ist byte-für-byte dasselbe Format wie im
  Alt-Pfad; beide Parser treffen es nachweislich.
- `scrape_vorlagen.make_session` / `sanitize` — geteilte Session-Infra samt
  Gate-Behandlung (ALLRIS net hat meist kein Gate, die Konvention bleibt trotzdem).
- `adapter_oparl.parse_kiosk_person` — die Personenseite `kp020` IST die
  ALLRIS-net-Kiosk-Seite, für die dieser Parser schon existiert (Foto,
  Kontakt, Partei-Regeln).

Zwei Abweichungen vom Alt-Pfad, die eigenen Code brauchen:

1. **Das Freigabedatum steht nirgends auf der Seite — es ist die
   FENSTERGRENZE.** Die Trefferliste hat vier Spalten (`vonr`, `betreff`,
   `filterSelectAT`, Art); andere Portale derselben Software rendern fünf, mit
   dem Freigabedatum dazwischen. Auf `vo020` steht es ebenfalls nicht, dort nur
   der Status „(Vorlage freigegeben)" ohne Datum. Sortiert und gefiltert wird
   aber genau danach: die Überschrift lautet „Ergebnisse sortiert nach: Vorlage
   freigegeben", und `BEGINN`/`ENDE` wirken serverseitig auf dieses Datum.
   Damit ist die Bisektion nicht nur der Weg um die Blätterung herum, sondern
   die MESSUNG selbst: wer bis auf einen einzelnen Tag herunterteilt, kennt das
   Datum jeder gefundenen Zeile exakt (`list_vorlagen`, dort auch die
   gemessenen Kosten und der Beleg, dass `ENDE` inklusiv ist).

   Geraten wird nichts. Eine Näherung über das erste Sitzungsdatum der
   Beratungsfolge läge bei frischen Vorlagen in der ZUKUNFT und machte die
   Sortierung „was ist neu" falsch statt ungenau; die VOLFDNR taugt ebenfalls
   nicht als Ordnung (gemessen im Juli-Fenster: 2476 wurde nach 2599
   freigegeben). Und ein leeres Feld ist teuer: `frontend/lib/heute.ts`
   überspringt jede Vorlage ohne Freigabedatum, die Explorer-Standardsortierung
   `date_desc` sortiert sie hinter den gesamten Bestand, und jede
   Zeitraum-Pille filtert sie weg — die Kommune wäre im Kernprodukt praktisch
   unsichtbar.

2. **Der Kommune-Split läuft über den GREMIUMSNAMEN, nicht über die
   Dienststelle.** Die Dienststelle ist durchgehend ein Fachbereich des Amtes
   („Fachbereich IV - Zentrale Dienste"); die Mitgliedsgemeinde steckt im
   Gremium („Gemeindevertretung der Gemeinde Probewiese", „Stadtvertretung der Stadt
   Beispielacker"). Genau diese Form parst `doktypen.kommune_from_dienststelle`
   bereits. Das Gremium kennt aber erst das DETAIL (Beratungsfolge auf
   `vo020`), nicht die Trefferliste -> `list_vorlagen` setzt die Kommune auf das
   Amt, `fetch` zieht sie nach (`html_vorlagen_incremental` merged
   `res["kommune"]`). Verbände (Feuerlösch-, Schul-, Breitband-Zweckverband)
   und das Amt selbst tragen keine Gemeinde im Namen und bleiben beim Amt —
   das ist richtig so, sie GEHÖREN dem Amt. Gemessen am 2026-08-24 über das
   Fenster Juli 2026 bekamen 15 von 16 Vorlagen ihre Mitgliedsgemeinde; die
   16. war wirklich eine des Schulverbands. Über die 75 Gremien bleibt genau
   EINES ohne Zuordnung, weil die Quelle sie in seinem Namen nicht nennt:
   „Ausschuss für Wirtschaft, Kultur, Fremdenverkehr und Landwirtschaft"
   Auflösbar wäre es — der Menü-Schnitt `gr010?menu=<Körperschaft>`
   führt ihn unter seiner Gemeinde —, aber das kostet viele zusätzliche
   Übersichtsabrufe und stünde `fetch` je Vorlage ohnehin nicht zur Verfügung.

Zwei Eigenheiten, die man beim Betreiben kennen muss:
- **Nicht jede Vorlage hat ein PDF.** ALLRIS net führt Vorlagen, deren Inhalt
  ausschließlich im RIS-HTML steht; die Dokumentenspalte trägt dann nur den
  deaktivierten Platzhalter. Gemessen: 3 von 16 im Juli 2026. `fetch` meldet
  dafür `error="keine Dokumente"` (dieselbe Antwort wie in allen fünf
  bestehenden Adaptern) — der Lauf zählt das als Fehler und versucht es in der
  nächsten Stunde erneut. Das ist Log-Rauschen, kein Alarm.
- **Sitzungsdokumente sind Niederschrift und Bekanntmachung.** Die
  „Bekanntmachung" ist die amtliche Ankündigung DIESER Sitzung samt
  Tagesordnung, also funktional die Ladung; sie wird als `einladung` erfasst
  (`doktypen.classify_sitzungsdoktyp`). `doktypen.classify_doktyp` bleibt bei
  „sonstige", weil eine „Öffentliche Bekanntmachung" anderswo die Auslegung
  eines Bebauungsplans ist.
  Die Tagesordnung kommt zusätzlich strukturiert über `parse_tops` in den
  Sitzungsindex.

**Late Publication: die Niederschrift kommt lange nach der Sitzung.** Der
si010-Kalender ist nach SITZUNGSTERMIN sortiert, nicht nach Freigabe — anders
als Sessions `do0040`, wo ein spät veröffentlichtes Protokoll am Release-Tag
wieder ins Fenster rutscht. Hier rutscht nichts nach: was beim Zusehen keine
Niederschrift hatte, bekommt sie später, ohne dass der Kalender das anzeigt.
Der generische Protokoll-Pass reicht 60 Tage herein (`PROTO_LOOKBACK_DAYS`),
und die reichen für diese Quelle nicht. Gemessen am 2026-08-24 über alle 216
Sitzungen der letzten 400 Tage, Anteil MIT Niederschrift nach Alter:

    0-30 T   3/9   33 %      91-120 T  13/15  87 %
   31-60 T   9/12  75 %     121-180 T  33/35  94 %
   61-90 T  18/19  95 %     181-270 T  44/45  98 %

Die Veröffentlichung läuft also bis rund Tag 90 hoch und steht danach auf
~94-98 % still; der Rest sind Sitzungen ohne je veröffentlichte Niederschrift.
Bei 60 Tagen fehlt jede vierte — endgültig. Das passt zur Taktung: kleine
Gemeinden tagen quartalsweise, und die Niederschrift wird mit ihrer Genehmigung
in der Folgesitzung veröffentlicht. `PROTO_HORIZON_DAYS = 120` deckt diese
Rampe samt einem Monat Reserve; 180 Tage wären doppelt so teuer (ein
to010-Abruf je Sitzung: 21 Sitzungen bei 60 Tagen, 55 bei 120, 90 bei 180) und
brächte nach der Messung nichts mehr.

Derzeit steht keine Kommune in `CITIES`. Der Adapter bleibt für Portale, deren
robots.txt den Abruf erlaubt (docs/robots-befund.md); die Parser-Tests nutzen
`tests/portal_cfgs.py`. Konservative Raten: Pausen
>= 0,5 s, 2 Worker, kein Massendownload.

Nur lokale Libs: requests + BeautifulSoup.

CLI:
  ./.venv/bin/python adapter_allrisnet.py <slug> --since 2026-07-01
"""
import os
import re
import time
import random
import threading
import argparse
from urllib.parse import urljoin
from datetime import date, timedelta

from bs4 import BeautifulSoup

import s3util
import zeitbudget
import portal_block
import store
import doktypen
from scrape_vorlagen import (make_session, sanitize, extract_documents,
                             parse_beratungsfolge)
from adapter_session import normalize_art

QUELLE = "allrisnet"

CITIES = {
}

# Kleine Quellen -> Parallelität hart deckeln.
WORKERS = 2
REQUEST_PAUSE = 0.6
PDF_PAUSE = 0.8
PDF_DIR = os.environ.get("PDF_DIR", "_local_out/pdf")

# `to010` nennt zu seinen PDFs kein Freigabedatum (anders als RIS mit einem
# "exportiert:"-Label). Ohne diesen Schalter bliebe `recent_fresh` im
# Protokoll-Alarm strukturell immer leer -> die Alarm-Recency fällt auf das
# Sitzungsdatum zurück (s. `_alert_recency_date` in scrape_incremental).
SITZUNGSDOK_HAT_FREIGABEDATUM = False

# Eine Listenseite der vo040-Trefferliste. Steuert die Datums-Bisektion.
PAGE_SIZE = 25
# Obergrenze beim Durchblättern (bei 100 je Seite: 5.000 Treffer an EINEM Tag).
MAX_SEITEN = 50

# Eigener Protokoll-Horizont (Muster SD.PROTO_HORIZON_DAYS). Der si010-Kalender
# ist nach SITZUNGSTERMIN sortiert, nicht nach Freigabe: eine spaet
# veroeffentlichte Niederschrift kommt darin nie wieder nach vorne, und der Pass
# schaut per Design nicht zurueck. Die 60 Tage des generischen Passes
# (PROTO_LOOKBACK_DAYS) waeren deshalb ein endgueltiger Verlust — Messung und
# Begruendung fuer die 120 im Modul-Docstring unter „Late Publication".
PROTO_HORIZON_DAYS = int(os.environ.get("ALLRISNET_PROTO_HORIZON_DAYS", "120"))

# Doktypen, die der Protokoll-Pass als Sitzungsdokument erfasst.
RELEVANT_SITZUNGSDOKTYPEN = {"protokoll", "protokollauszug", "beschlussuebersicht",
                             "tagesordnung", "einladung"}


# ---------------------------------------------------------------------------
# Reine Helfer
# ---------------------------------------------------------------------------
def ymd(d: date) -> str:
    """Datum in der Schreibweise der vo040-/si010-Parameter (BEGINN/ENDE)."""
    return d.strftime("%Y%m%d")


_DATUM_RE = re.compile(r"(\d{2})\.(\d{2})\.(\d{4})")


def iso_datum(s: str):
    """Erstes deutsches Datum eines Textes als ISO — oder None.

    Nimmt bewusst auch Texte mit Wochentag davor („Di., 03.09.2026") und liefert
    bei fehlendem Datum None statt des Rohtexts: ein unparsbarer Rest im
    Datumsfeld sähe im Index aus wie ein Datum.
    """
    m = _DATUM_RE.search(s or "")
    return f"{m.group(3)}-{m.group(2)}-{m.group(1)}" if m else None


def _text(el) -> str:
    return el.get_text(" ", strip=True) if el is not None else ""


def _oeffentlich_aus_text(text: str):
    t = (text or "").lower()
    if "nichtöffentlich" in t or "nicht öffentlich" in t:
        return 0
    if "öffentlich" in t:
        return 1
    return None


def ajax_url(html_text: str, seite: str):
    """Die per Wicket-Timer nachgeladene Tabellen-URL einer Übersichtsseite.

    `seite` ist der Maskenname (`vo040`/`si010`/`gr010`) und wird MIT geprüft:
    eine Seite kann mehrere Timer tragen, und der falsche lüde die falsche
    Tabelle. Gibt die URL relativ zu `base` zurück (ohne „./") oder None, wenn
    die Seite keinen Timer trägt (dann gibt es auch keine Treffer).
    """
    m = re.search(
        r'Wicket\.Timer\.set\([^,]+,\s*function\(\)\{Wicket\.Ajax\.ajax\('
        r'\{"u":"(\./' + re.escape(seite) + r'\?[^"]*)"\}\)',
        html_text or "")
    return m.group(1).lstrip("./") if m else None


def biggest_cdata(xml: str) -> str:
    """Die Tabellen-CDATA einer Wicket-AJAX-Antwort.

    Eine Antwort trägt mehrere CDATA-Sektionen: den `<component>`-Block mit der
    Tabelle, dazu `<header-contribution>` und `<evaluate>` mit Skript- und
    Style-Beiträgen. Gesucht ist die LÄNGSTE, DIE EINE TABELLE ENTHÄLT — nicht
    einfach die längste.

    Die Reihenfolge ist knapp: gemessen an echten Antworten vom 2026-08-24 misst
    die Tabelle bei drei Treffern 4.999 Zeichen gegen 3.510 für den nächstgrößten
    Skript-Beitrag, bei NULL Treffern nur noch 3.508 gegen 3.153 — rund 10 %
    Abstand (der Tabellenkopf mit seinen vier Sortier-Links macht fast die ganze
    Länge aus, die Zeilen kommen obendrauf). Wächst der Skript-Beitrag des
    Portals einmal um eine Kleinigkeit, kippte eine reine Längenwahl still ins
    Skript: der Pass läse 0 Zeilen, ohne zu werfen, und der Leerlauf-Wächter
    meldete das für eine neue Kommune erst nach 150 Tagen.

    Alle drei Übersichten (`vo040`, `si010`, `gr010`) liefern eine Tabelle. Gibt
    es gar keine, bleibt es beim alten Verhalten (längste Sektion) — darüber
    soll der jeweilige Parser entscheiden, nicht dieser Helfer.
    """
    cds = re.findall(r"<!\[CDATA\[(.*?)\]\]>", xml or "", re.S)
    if not cds:
        return ""
    mit_tabelle = [c for c in cds if "<table" in c]
    return max(mit_tabelle or cds, key=len)


def vorlagenart(cfg, art_raw, betreff) -> str:
    """Die Vorlagenart wie überall, dazu die Karte der Registry.

    Wo ein Portal nur eine Sammelart kennt, die nachweislich immer dasselbe ist
    (`vorlagenart_karte`, etwa „Vorlage" = Beschlussvorlage), gilt
    die Karte an der Quelle, damit Beschluss-Status und Protokoll-Prompt
    greifen. Die Anzeige in `frontend/lib/vorlagenart.ts` sieht dann schon die
    richtige Art. Der Änderungsantrag im Titel gewinnt weiterhin.
    """
    art = doktypen.vorlagenart_nach_karte(cfg, normalize_art(art_raw))
    return doktypen.refine_vorlagenart(art, betreff)


def kommune_aus_gremien(gremien, fallback: str, namen=(), amtseigen=()) -> str:
    """Die Mitgliedsgemeinde aus den Gremiumsnamen einer Beratungsfolge.

    Genommen wird der ERSTE Name, der überhaupt eine Kommune nennt. Das ist
    nicht willkürlich: eine Vorlage der Gemeinde X läuft typischerweise über
    ein Amtsgremium (Vorberatung, nennt keine Gemeinde) und die
    Gemeindevertretung X — der Amtsschritt wird also übersprungen, statt die
    Vorlage dem Amt zuzuschlagen. Nennt KEIN Gremium eine Gemeinde, gehört die
    Vorlage wirklich dem Amt oder einem seiner Verbände (Feuerlösch-, Schul-,
    Breitband-Zweckverband) -> `fallback`.

    Beraten zwei VERSCHIEDENE Gemeinden dieselbe Vorlage (selten, z.B. eine
    interkommunale Vereinbarung), gibt es keinen Treffer -> `fallback`. Das ist
    die Projektregel „bei Mehrdeutigkeit kein Treffer", woertlich in
    `doktypen.py`: „eine falsche Kommune ist schlimmer als keine". Eine Vorlage
    traegt im Index nur EINE Kommune; sie dem Amt zuzuschlagen ist die wahre
    Aussage, die erste der beiden zu nehmen eine geratene. Beide Gemeinden
    stehen weiterhin in der Beratungsfolge.

    Mehrdeutig ist dabei die MENGE, nicht die Zahl der Zeilen: eine Vorlage
    laeuft regelmaessig durch mehrere Gremien DERSELBEN Gemeinde (Bauausschuss,
    dann Gemeindevertretung) — das ist der Normalfall, kein Konflikt.

    `namen` ist die Registry-Karte `kommune_namen` der Portale, deren Gremien
    den Ort BLANK ans Ende schreiben („Gemeindevertretung Beispielrode"); ohne sie
    zählt nur die ausgeschriebene Form („… der Gemeinde X"). Alle Speisewege
    (Vorlage, Kalender, Sitzungsdokumente, Stammdaten) reichen dieselbe Karte
    herein, damit eine Kommune an Vorlage und Sitzung gleich heißt; ebenso
    `amtseigen` (s. `doktypen.kommune_aus_suffix`).
    """
    treffer = []
    for name in gremien or []:
        k = (doktypen.kommune_from_dienststelle(name, fallback=None)
             or doktypen.kommune_aus_suffix(name, namen, None, amtseigen))
        if k and k not in treffer:
            treffer.append(k)
    return treffer[0] if len(treffer) == 1 else fallback


def _spalten(tabelle):
    """Spaltenbeschriftung -> Index, aus dem `<thead>` einer ALLRIS-net-Tabelle.

    Feste Zell-Indizes gehen hier schief: `gr020` rendert VOR dem Namen eine
    Auswahl-Spalte (Serien-E-Mail an die Mitglieder), `kp020` nicht. Dieselbe
    Mitgliedertabelle hat damit auf den beiden Seiten unterschiedliche Indizes.
    """
    kopf = tabelle.find("tr", class_="headers") or tabelle.find("tr")
    if kopf is None:
        return {}
    return {_text(th).lower(): i for i, th in enumerate(kopf.find_all("th"))}


def _mitgliedertabelle(soup):
    """Die ERSTE Tabelle mit den Spalten „Name" und „Art der Mitarbeit".

    Warum die erste: `kp020` trägt darunter eine zweite, gleich aufgebaute
    Tabelle „Vertretungen" (`pvTable`) — dort steht, wen die Person VERTRITT,
    nicht wo sie Mitglied ist. Warum nicht per CSS-Klasse: `mgTable` sitzt auf
    `gr020` am äußeren Wrapper und auf `kp020` an der inneren Tabelle.
    """
    for tab in soup.find_all("table"):
        sp = _spalten(tab)
        if "name" in sp and "art der mitarbeit" in sp:
            return tab, sp
    return None, {}


def _zelle(tds, spalten, name):
    i = spalten.get(name)
    return _text(tds[i]) if i is not None and i < len(tds) else ""


def kommune_default(cfg) -> str:
    """Wohin der Kommune-Split zurückfällt: `kommune_default`, sonst `stadt`.

    Bei einer Verwaltungsgemeinschaft ist `stadt` der Portalname und selbst
    keine Kommune; was sich keiner Mitgliedsgemeinde zuordnen lässt, gehört
    der federführenden Körperschaft (Stadt oder Amt des Portals).
    Vorlage, Sitzung und Stammdaten nehmen dieselbe Regel.
    """
    return cfg.get("kommune_default") or cfg["stadt"]


def _namen(cfg) -> tuple:
    """Die Suffix-Karte des Portals (leer, wo die Gremien den Ort ausschreiben)."""
    return tuple(cfg.get("kommune_namen") or ())


def _amtseigen(cfg) -> tuple:
    """Verbände, deren Name auf einer Gemeinde endet und die doch dem Portal gehören."""
    return tuple(cfg.get("amtseigen") or ())


def _kommune_aus_koerperschaft(koerperschaft, cfg) -> str:
    """Die Kommune aus der Spalte „Körperschaft"/„Vertretung" der Trefferliste.

    Der Wert muss GANZ die Kommune sein („Gemeinde Probelohe"); ein blanker
    Ortsname wird nur über die Registry-Karte `kommune_namen` aufgelöst.
    „Amt X", Schul-, Abwasser- und Zweckverbände gehören dem Amt und fallen auf
    die Portal-Stadt.
    """
    k = doktypen.kommune_from_dienststelle(koerperschaft, None, nur_mandant=True)
    if k is None:
        k = doktypen.kommune_aus_suffix(koerperschaft, _namen(cfg), None, _amtseigen(cfg))
    return k or kommune_default(cfg)


# ---------------------------------------------------------------------------
# vo040: Trefferliste (Wicket-AJAX)
# ---------------------------------------------------------------------------
def parse_vorlagen_tabelle(tabellen_html: str, cfg: dict):
    """Die vo040-Tabelle -> (gesamtzahl, [record, ...]).

    `gesamtzahl` kommt aus „Zeige 1 bis 25 von 455" und steuert die
    Datums-Bisektion in `list_vorlagen` — die Trefferliste blättert bei mehr als
    PAGE_SIZE Zeilen, und die Blätter-Links sind ihrerseits Wicket-Komponenten.

    Die Grundform hat vier Spalten: `vonr` (Vorlagennummer), `betreff` (mit
    vo020-Link), `filterSelectAT` (Dienststelle) und die klassenlose Art.
    Andere Portale fügen je nach Portal „Körperschaft"/„Vertretung" (->
    Kommune), „Vorlage freigegeben" (-> Freigabedatum) und „Verfasser" hinzu,
    manches lässt die Art weg. Die klassenlosen Spalten werden
    deshalb ausschließlich über den Tabellenkopf gelesen. Reine Funktion.
    """
    soup = BeautifulSoup(tabellen_html or "", "html.parser")
    total = 0
    for info in soup.find_all(class_="info"):
        m = re.search(r"von\s+([\d.]+)", _text(info))
        if m:
            total = int(m.group(1).replace(".", ""))
            break

    rows, gesehen = [], set()
    # Die Art-Spalte trägt als einzige KEINE CSS-Klasse. Sie über den
    # Tabellenkopf zu adressieren statt über `tds[-1]` hält auch dann, wenn das
    # Portal seine Spaltenauswahl ändert: Portale derselben Software rendern
    # mal fünf, mal vier Spalten. Mehrere Tabellen sind mehrere
    # Listenseiten (`_uebersicht(..., alle_seiten=True)`).
    zeilen = []
    for tabelle in soup.find_all("table"):
        tbody = tabelle.find("tbody")
        if tbody is not None:
            spalten = _spalten(tabelle)
            zeilen += [(tr, spalten) for tr in tbody.find_all("tr")]
    for tr, spalten in zeilen:
        betreff_td = tr.find("td", class_="betreff")
        a = betreff_td.find("a", href=True) if betreff_td is not None else None
        if a is None or "VOLFDNR=" not in a["href"]:
            continue
        volfdnr = int(re.search(r"VOLFDNR=(\d+)", a["href"]).group(1))
        if volfdnr in gesehen:
            continue
        gesehen.add(volfdnr)
        tds = tr.find_all("td")
        # NUR über den Kopf, ohne Rückfall auf die letzte Zelle: manches Portal
        # rendert gar keine Art-Spalte, und die letzte Zelle ist
        # dort die Dienststelle (Live-Bug bis 2026-09-23). Die Art kommt dann
        # aus vo020 (`fetch`); bis dahin steht „Sonstige".
        art_raw = _zelle(tds, spalten, "art")
        betreff = _text(a)
        koerperschaft = (_zelle(tds, spalten, "körperschaft")
                         or _zelle(tds, spalten, "vertretung")) or None
        rows.append({
            "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": QUELLE,
            "source_id": str(volfdnr), "volfdnr": volfdnr,
            "vorlagennummer": _text(tr.find("td", class_="vonr")) or None,
            "betreff": betreff,
            "dienststelle": _text(tr.find("td", class_="filterSelectAT")) or None,
            # Wo die Liste eine Körperschaft führt, IST sie die Kommune; sonst
            # steht die Mitgliedsgemeinde erst im Gremium, das das Detail nennt.
            "kommune": _kommune_aus_koerperschaft(koerperschaft, cfg),
            # Transient (Unterstrich, nie im Index): sagt `fetch`, dass die
            # Kommune schon aus der Quelle feststeht.
            "_koerperschaft": koerperschaft,
            "vorlagenart": vorlagenart(cfg, art_raw, betreff),
            "_art_raw": art_raw or None,
            # Nur wo das Portal die Spalte rendert;
            # sonst misst die Tages-Bisektion das Datum (`list_vorlagen`).
            "freigabedatum": iso_datum(_zelle(tds, spalten, "vorlage freigegeben")),
            "detail_url": cfg["base"] + f"vo020?VOLFDNR={volfdnr}",
        })
    return total, rows


# ---------------------------------------------------------------------------
# vo020: Vorlagendetail
# ---------------------------------------------------------------------------
def _ohne_platzhalter(soup):
    """Entfernt die deaktivierten Dokument-Links aus dem Baum.

    ALLRIS net stellt jeder Dokumentenspalte ein `<a class="… disable">` mit dem
    generischen Text „Dokument" und leerem Dateinamen im Tooltip voran. Das ist
    kein herunterladbares PDF, sondern ein Platzhalter — er trägt sogar eine
    Doc-Nummer aus einem ganz anderen Bereich (doc71354967 neben doc164999).
    Bliebe er stehen, würde er im Rückfallzweig von `extract_documents` (Vorlage
    ohne „Vorlage"-Label) als Haupt-PDF gewählt.
    """
    for a in soup.find_all("a", class_="disable"):
        a.decompose()
    return soup


def parse_vorlage_detail(html_text: str, base: str, cfg: dict) -> dict:
    """vo020 -> Grunddaten, Dokumente, Beratungsfolge, Kommune. Reine Funktion.

    Die Vorlagennummer steht NICHT in einem eigenen Feld (anders als im
    Alt-Pfad, wo `#vonr` existiert), sondern nur in der Überschrift
    „<Vorlageart> - <Nummer>". Betreff/Art/Dienststelle kommen aus den
    beschrifteten Feldern `#vobetreff` / `#voart` / `#vofamt`.
    """
    soup = _ohne_platzhalter(BeautifulSoup(html_text or "", "html.parser"))
    titel = _text(soup.find("h1"))
    nummer = titel.rsplit(" - ", 1)[1].strip() if " - " in titel else None

    betreff = _text(soup.find(id="vobetreff")) or None
    art_raw = _text(soup.find(id="voart")) or None
    beratungen = parse_beratungsfolge(str(soup))

    dokumente = []
    for idx, d in enumerate(extract_documents(str(soup))):
        dokumente.append({
            "reihenfolge": idx, "rolle": d["rolle"], "label": d["label"],
            "quelle_doc_id": d["quelle_doc_id"],
            "pdf_url": urljoin(base, d["href"]),
        })

    return {
        "vorlagennummer": nummer,
        "betreff": betreff,
        "vorlagenart": vorlagenart(cfg, art_raw, betreff),
        "_art_raw": art_raw,
        "dienststelle": _text(soup.find(id="vofamt")) or None,
        "oeffentlich": _oeffentlich_aus_text(_text(soup.find(id="vostatus"))),
        "kommune": kommune_aus_gremien([b.get("gremium") for b in beratungen],
                                       kommune_default(cfg), _namen(cfg), _amtseigen(cfg)),
        "dokumente": dokumente,
        "beratungen": beratungen,
    }


# ---------------------------------------------------------------------------
# si010: Sitzungskalender (Wicket-AJAX, eine Antwort fürs ganze Fenster)
# ---------------------------------------------------------------------------
_KALENDER_PREFIX = re.compile(r"^Sitzung\s+(?:des|der)\s+", re.I)


def parse_kalender(tabellen_html: str, base: str, cfg: dict) -> list:
    """Die si010-Kalendertabelle -> [Sitzung, ...] ohne Dokumente. Reine Funktion.

    Das Datum kommt aus dem Tooltip des Sitzungslinks („ am Di., 02.09.2025 um
    19:07 Uhr."), NICHT aus der Tageszelle: die nennt nur die Ziffer („02"), und
    an den Monatsrändern stünde sonst der falsche Monat daneben. Uhrzeit und
    Raum stehen als eigene Zellen daneben — beides gibt es NUR hier im Listing,
    weshalb der Kalender-Lauf sie mitnimmt.

    Der `gremium`-Wert ist die KALENDERBESCHRIFTUNG und steht im Genitiv
    („Sitzung des Hauptausschusses …"), während die Gremienliste den Nominativ
    führt („Hauptausschuss …"). Wer den sauberen Namen braucht, nimmt die
    Detailseite (`parse_sitzung_detail`); hier wird nichts zurückgebeugt.
    """
    soup = BeautifulSoup(tabellen_html or "", "html.parser")
    out = []
    for a in soup.find_all("a", href=re.compile(r"to010\?SILFDNR=\d+", re.I)):
        tr = a.find_parent("tr")
        if tr is None:
            continue
        silfdnr = re.search(r"SILFDNR=(\d+)", a["href"]).group(1)
        tip = a.get("data-simpletooltip-text") or ""
        datum = iso_datum(tip)
        if not datum:
            continue                     # ohne Termin ist die Zeile wertlos
        uhr = _text(tr.find("td", class_="time")) or None
        m = re.search(r"(\d{1,2}:\d{2})", tip)
        gremium = _KALENDER_PREFIX.sub("", _text(a)).strip()
        out.append({
            "source_id": silfdnr,
            "gremium": gremium or None,
            "sitzungsdatum": datum,
            "uhrzeit": uhr or (m.group(1) if m else None),
            "ort": _text(tr.find("td", class_="raum")) or None,
            "oeffentlich": None,
            "kommune": kommune_aus_gremien([gremium], kommune_default(cfg), _namen(cfg),
                                           _amtseigen(cfg)),
            "detail_url": urljoin(base, f"to010?SILFDNR={silfdnr}"),
            "dokumente": [],
        })
    return out


# ---------------------------------------------------------------------------
# to010: Sitzungsdetail
# ---------------------------------------------------------------------------
# Die Ladung heißt hier „Bekanntmachung": `doktypen.classify_sitzungsdoktyp`.


def parse_sitzung_detail(html_text: str, base: str) -> dict:
    """to010 -> Kopfdaten + relevante Sitzungsdokumente. Reine Funktion.

    Gremium und Termin stehen beschriftet in den Grunddaten (`#sigremium` mit
    gr020-Link, `#sidatum`, `#sizeit`, `#siraum`) — das ist die einzige Stelle
    im Portal, die den Gremiumsnamen im NOMINATIV führt.

    Dokumente: JEDER `doc<N>.pdf`-Link der ganzen Seite (nicht nur der
    Kopfspalte — die Tagesordnung hängt ihre Beschlusstexte an die TOP-Zeilen),
    dedupliziert über die Doc-Nummer und klassifiziert über
    `doktypen.classify_sitzungsdoktyp`. Draußen
    bleiben (a) der deaktivierte Platzhalter „Dokument", (b) „Sammeldokument
    individuell" und „Anwesenheit", die gar keine PDF-Links sind, und (c) alles,
    was nicht in RELEVANT_SITZUNGSDOKTYPEN fällt.

    Die „Bekanntmachung" gehört ausdrücklich NICHT zu (c): sie ist die
    amtliche Ankündigung genau dieser Sitzung samt Tagesordnung, also die
    Ladung, und wird als `einladung` erfasst (Begründung an
    `doktypen.classify_sitzungsdoktyp`).
    """
    soup = _ohne_platzhalter(BeautifulSoup(html_text or "", "html.parser"))
    kopf = _text(soup.find("h1"))

    gremium_el = soup.find(id="sigremium")
    gremium = _text(gremium_el) or None
    gid = None
    if gremium_el is not None:
        ga = gremium_el.find("a", href=re.compile(r"gr020\?GRLFDNR=\d+", re.I))
        if ga is not None:
            gid = re.search(r"GRLFDNR=(\d+)", ga["href"]).group(1)
    if not gremium and " - " in kopf:
        gremium = kopf.rsplit(" - ", 1)[0].strip() or None

    datum = iso_datum(_text(soup.find(id="sidatum"))) or iso_datum(kopf)
    raum = _text(soup.find(id="siraum")) or _text(soup.find(id="siort")) or None

    docs, gesehen = [], set()
    for a in soup.find_all("a", href=re.compile(r"doc\d+\.pdf", re.I)):
        doc_id = re.search(r"(doc\d+)\.pdf", a["href"], re.I).group(1)
        if doc_id in gesehen:
            continue
        gesehen.add(doc_id)
        label = _text(a)
        doktyp = doktypen.classify_sitzungsdoktyp(label)
        if doktyp not in RELEVANT_SITZUNGSDOKTYPEN:
            continue
        docs.append({
            "doktyp": doktyp,
            "status": doktypen.protokoll_status(label),
            "label": label,
            "quelle_doc_id": doc_id,
            "pdf_url": urljoin(base, a["href"]),
            "freigabedatum": None,          # to010 nennt keines (s. Modul-Docstring)
            "oeffentlich": _oeffentlich_aus_text(label),
        })

    return {
        "gremium": gremium,
        "gremium_source_id": gid,
        "sitzungsdatum": datum,
        "uhrzeit": _text(soup.find(id="sizeit")) or None,
        "ort": raum,
        "dokumente": docs,
    }


def parse_tops(html_text: str) -> list:
    """to010-Tagesordnung -> TOPs im B1-Schema. Reine Funktion.

    Übersprungen wird die Abschnittszeile („Öffentlicher Teil (19:30 - 21:17
    Uhr)"): sie trägt keine TOP-Nummer und ist kein Tagesordnungspunkt.

    `oeffentlich` folgt dem Nummernpräfix, das ALLRIS net jedem TOP voranstellt
    („Ö 5" / „N 1"). Fehlt es, bleibt das Feld None — geraten wird nicht.

    `vorlage_source_id` kommt NUR aus einem echten vo020-Link. Eine
    Vorlagennummer ohne Link (nicht veröffentlichte Vorlage, z.B.
    „2026/WT-GV/016") liefert `vorlagennummer` und lässt die Id leer; die
    Auflösung über die Nummer macht ohnehin `top_verknuepfung`.
    """
    soup = BeautifulSoup(html_text or "", "html.parser")
    tabelle = (soup.find("table", id="toTreeTable")
               or soup.find("table", class_=re.compile(r"(^|\s)toTable(\s|$)")))
    if tabelle is None:
        return []
    out = []
    for tr in tabelle.find_all("tr"):
        nummer = _text(tr.find("td", class_="tonr"))
        if not nummer:
            continue                       # Abschnitts-/Kopfzeile
        betreff_td = tr.find("td", class_="tobetreff")
        vo = tr.find("a", href=re.compile(r"vo020\?VOLFDNR=\d+", re.I))
        praefix = nummer.split()[0].upper() if nummer.split() else ""
        out.append({
            "nummer": nummer,
            "betreff": _text(betreff_td) or None,
            "oeffentlich": True if praefix == "Ö" else (False if praefix == "N" else None),
            "reihenfolge": len(out),
            "vorlage_source_id": (re.search(r"VOLFDNR=(\d+)", vo["href"]).group(1)
                                  if vo is not None else None),
            "vorlagennummer": _text(tr.find("td", class_="tovonr")) or None,
            "vorlage_id": None,            # füllt der Kalender-Job
            "beschlussart": _text(tr.find("td", class_="tobanr")) or None,
            "bemerkung": None,
        })
    return out


# ---------------------------------------------------------------------------
# gr010 / gr020 / kp020: Stammdaten
# ---------------------------------------------------------------------------
def parse_gremien_tabelle(tabellen_html: str, base: str) -> list:
    """Die gr010-Tabelle -> [{source_id, name, detail_url}]. Reine Funktion.

    Die Liste kommt ungeblättert (75 Gremien in einer Antwort, gemessen). Die
    Menü-Einträge daneben (`gr010?menu=…`) schneiden dieselbe Liste je
    Körperschaft — für den Bestand braucht es sie nicht.
    """
    soup = BeautifulSoup(tabellen_html or "", "html.parser")
    out = {}
    for a in soup.find_all("a", href=re.compile(r"gr020\?GRLFDNR=\d+", re.I)):
        gid = re.search(r"GRLFDNR=(\d+)", a["href"]).group(1)
        name = _text(a)
        if not name or gid in out:
            continue
        out[gid] = {"source_id": gid, "name": name,
                    "detail_url": urljoin(base, f"gr020?GRLFDNR={gid}")}
    return list(out.values())


def parse_gremium_mitglieder(html_text: str, base: str) -> list:
    """gr020 -> [{person_id, name, rolle, fraktion, von, bis, detail_url}].

    Reine Funktion. Zwischenüberschriften („stimmberechtigt", `td.gruppe`)
    tragen keinen Personenlink und fallen dadurch von selbst heraus.

    Ausgeschiedene Mitglieder stehen in DERSELBEN Tabelle, erkennbar an der
    gefüllten Spalte „bis". Sie werden mitgenommen und gekennzeichnet, nicht
    weggeworfen: wer sie hier verliert, kann sie später nicht als ehemalig
    ausweisen — die Snapshot-Mechanik (`close_stale_mitgliedschaften`) hilft
    dabei nicht, weil sie nur schließt, was ein Lauf NICHT mehr sieht, und
    diese Zeilen sieht jeder Lauf wieder.
    """
    soup = BeautifulSoup(html_text or "", "html.parser")
    tabelle, spalten = _mitgliedertabelle(soup)
    if tabelle is None:
        return []
    out = {}
    for tr in tabelle.find_all("tr"):
        a = tr.find("a")
        if a is None:
            continue
        m = re.search(r"kp020\?KPLFDNR=(\d+)", a.get("href") or "", re.I)
        # Manches Portal verlinkt Vorsitz und Stellvertretung nicht (`<a>` ohne
        # href, live 2026-10-01); ohne Link fehlte ausgerechnet der Vorsitz der
        # Gemeindevertretung. Die Id kommt dann aus dem Namen, wie bei
        # SessionNet (`adapter_session.parse_gremium_mitglieder`).
        if m:
            pid = m.group(1)
        elif a.get("href"):
            continue        # ein Link woandershin ist keine Personenzeile
        else:
            pid = sanitize(_ohne_kennbuchstabe(_text(a)))
            if not _text(a) or pid == sanitize(""):
                continue
        tds = tr.find_all("td")
        rolle = _zelle(tds, spalten, "art der mitarbeit") or "Mitglied"
        eintrag = {
            "person_id": pid,
            "name": _ohne_kennbuchstabe(_text(a)),
            "rolle": rolle,
            "fraktion": _zelle(tds, spalten, "herkunft") or None,
            "von": iso_datum(_zelle(tds, spalten, "seit")),
            "bis": iso_datum(_zelle(tds, spalten, "bis")),
            "detail_url": urljoin(base, f"kp020?KPLFDNR={pid}") if m else None,
        }
        # Wer nach einer Unterbrechung in DIESELBE Rolle zurückgekehrt ist, steht
        # zweimal in der Tabelle. In der DB ist `(person_id, gremium_id, rolle)`
        # eindeutig, es kann also nur eine der beiden geben — und die LAUFENDE
        # gewinnt, egal in welcher Reihenfolge das HTML sie bringt. Wer hier die
        # erste Zeile nähme, wiese ein amtierendes Mitglied als ausgeschieden
        # aus (dieselbe Regel wie beim SessionNet-Fix vom 2026-08-24).
        vorhanden = out.get((pid, rolle))
        if vorhanden is None or (vorhanden["bis"] and not eintrag["bis"]):
            out[(pid, rolle)] = eintrag
    return list(out.values())


_ANREDEN = {"herr", "herrn", "frau", "frauen"}

# Manches Portal schreibt an gleiche Nachnamen den Anfangsbuchstaben des
# Vornamens („Max Muster, M.", „Erika Muster, E."), auch in die Überschrift der
# Personenseite. `person_merge._swap_comma` las das als „Nachname, Vorname"
# und machte „M. Max Muster" daraus.
_KENNBUCHSTABE = re.compile(r"^(?P<vorname>\S+)(?P<rest>.*?),\s*(?P<k>\w)\.$")


def _ohne_kennbuchstabe(name):
    m = _KENNBUCHSTABE.match((name or "").strip())
    if m and m.group("vorname")[:1].lower() == m.group("k").lower():
        return (m.group("vorname") + m.group("rest")).strip()
    return name


# Ohne Spalte „Herkunft" steht die Fraktion nur
# als eigenes Gremium an der Person: „CDU Fraktion | Fraktionsmitglied". Die
# Rolle zählt nur am Anfang, „2. Vertretung der SPD-Fraktion" im Bauausschuss
# ist keine Fraktionsmitgliedschaft.
_FRAKTIONSROLLE = re.compile(r"^(\d+\.\s*)?(stellv\.?\s*|stv\.?\s*)?fraktions", re.I)


def _fraktion_aus_gremien(gremien, stichtag):
    """Die Fraktion aus den LAUFENDEN Mitgliedschaften: erst die Herkunft,
    sonst der Name des einen Fraktionsgremiums (zwei verschiedene: keine)."""
    laufend = [g for g in gremien if store.laufend_am(g.get("bis"), stichtag, von=g.get("von"))]
    # Häufigster Wert gewinnt (Gleichstand: der erste), damit ein Ausreißer in
    # einem Beirat nicht die Fraktion der Person umschreibt. `max` über die
    # LISTE, ein set hätte keine Reihenfolge.
    kandidaten = [g["fraktion"] for g in laufend if g.get("fraktion")]
    if kandidaten:
        return max(kandidaten, key=kandidaten.count)
    namen = {g["gremium"] for g in laufend
             if "fraktion" in (g.get("gremium") or "").lower()
             or _FRAKTIONSROLLE.match(g.get("rolle") or "")}
    return namen.pop() if len(namen) == 1 else None


def parse_person_detail(html_text: str, page_url: str) -> dict:
    """kp020 -> {name, foto_url, email, telefon, mobil, anschrift, fraktion,
    funktion, partei, gremien}. Reine Funktion (kein Netz).

    Foto und Kontakt kommen aus `adapter_oparl.parse_kiosk_person` — kp020 IST
    die ALLRIS-net-Kiosk-Seite, für die dieser Parser samt seiner Partei-Regeln
    schon existiert. Die Wicket-Bild-URL (`kp020?<pageId>--adressPanel-picture`)
    gilt nur in der Session, die die Seite gerendert hat: Seite und Bild müssen
    über DIESELBE requests-Session laufen (wie bei regisafe).

    `funktion` bleibt None: anders als bei regisafe hängt ALLRIS net die
    Funktion an die MITGLIEDSCHAFT („Art der Mitarbeit"), nicht an den
    Personenkopf. Sie kommt damit über `gremien[].rolle` bzw. über gr020 zu
    `aemter` und muss hier nicht zusätzlich geraten werden.
    """
    from adapter_oparl import parse_kiosk_person

    soup = BeautifulSoup(html_text or "", "html.parser")
    kiosk = parse_kiosk_person(html_text or "", page_url)
    name = _ohne_kennbuchstabe(_text(soup.find("h1"))) or None

    anschrift = None
    ad = soup.find(id="adinfos")
    if ad is not None:
        zeilen = []
        for div in ad.find_all("div", class_=re.compile(r"(^|\s)text4(\s|$)")):
            t = _text(div)
            if not t or t.lower() in _ANREDEN or t == name:
                continue
            zeilen.append(t)
        anschrift = ", ".join(zeilen) or None

    gremien = []
    tabelle, spalten = _mitgliedertabelle(soup)
    for tr in (tabelle.find_all("tr") if tabelle is not None else []):
        a = tr.find("a", href=re.compile(r"gr020\?GRLFDNR=\d+", re.I))
        if a is None:
            continue
        tds = tr.find_all("td")
        gremien.append({
            "gremium": _text(a),
            "gremium_source_id": re.search(r"GRLFDNR=(\d+)", a["href"]).group(1),
            "rolle": _zelle(tds, spalten, "art der mitarbeit") or None,
            "fraktion": _zelle(tds, spalten, "herkunft") or None,
            "von": iso_datum(_zelle(tds, spalten, "seit")),
            "bis": iso_datum(_zelle(tds, spalten, "bis")),
        })

    # Eine beendete Mitgliedschaft nennt womöglich eine längst verlassene Fraktion.
    fraktion = _fraktion_aus_gremien(gremien, date.today().isoformat())

    return {"name": name, "foto_url": kiosk.get("foto_url"),
            "email": kiosk.get("email"), "telefon": kiosk.get("telefon"),
            "mobil": kiosk.get("mobil"), "anschrift": anschrift,
            "fraktion": fraktion, "funktion": None,
            "partei": kiosk.get("partei"), "gremien": gremien}


# ---------------------------------------------------------------------------
# Netz-Shells (dünn, nicht unit-getestet — die reinen Parser oben sind es)
# ---------------------------------------------------------------------------
def _ajax_links(xml: str, seite: str) -> dict:
    """Die Wicket-AJAX-Bindungen einer Antwort: Element-Id -> relative URL."""
    return {c: u for u, c in re.findall(
        r'Wicket\.Ajax\.ajax\(\{"u":"\./(' + re.escape(seite) + r'\?[^"]*)","c":"([^"]+)"',
        xml or "")}


def _groesste_seite(xml: str, seite: str):
    """URL des Links „Ergebnisse pro Seite" mit der größten Zahl (live: 100)."""
    links = _ajax_links(xml, seite)
    groessen = {i: int(n) for i, n in re.findall(
        r'<a id="([^"]+)"[^>]*>\s*<span>(\d+)</span>', xml or "")}
    kandidaten = [(groessen[c], u) for c, u in links.items()
                  if "itemPerPageLink" in u and c in groessen]
    return max(kandidaten)[1] if kandidaten else None


def _weiter(xml: str, seite: str):
    """URL des Navigator-Links „nächste Seite" — None auf der letzten Seite."""
    return next((u for u in _ajax_links(xml, seite).values()
                 if "navigator-next" in u), None)


# Takt je Portal: `min_abstand` (Sekunden) in der Registry ist der kleinste
# Abstand zwischen zwei Abrufen DIESES Portals, über alle Worker hinweg. Ohne
# den Schlüssel wartet nichts zusätzlich (die Pausen unten bleiben).
_TAKT = {}
_TAKT_SPERRE = threading.Lock()


def _takt(cfg) -> None:
    abstand = cfg.get("min_abstand")
    if not abstand:
        return
    with _TAKT_SPERRE:
        eintrag = _TAKT.setdefault(cfg["slug"], [threading.Lock(), None])
    with eintrag[0]:
        if eintrag[1] is not None:
            warten = eintrag[1] + abstand - time.monotonic()
            if warten > 0:
                time.sleep(warten)
        eintrag[1] = time.monotonic()


def _get(session, cfg, url, **kw):
    """`session.get` im Takt des Portals. Die Frist der Kommune zuerst: nach
    ihrem Ablauf soll kein Takt mehr schlafen, bevor die Abweisung kommt."""
    zeitbudget.pruefen(url)
    _takt(cfg)
    return session.get(url, **kw)


# Die Wicket-Fehlerseite, mit der ein Portal eine IP nach vielen Abrufen
# sperrt: HTTP 200, `message_text` „Zu viele
# Zugriffe aus Ihrem Netzwerk, Zugriff temporär gesperrt." Als Liste gelesen
# hieße sie „0 Treffer", als Detail „keine Dokumente", beides still. Erkannt
# wird sie seit 2026-10-06 am Abruf jeder Session (`portal_block`); die
# Prüfung hier bleibt für Seitentexte, die nicht frisch vom Abruf kommen.
PortalGesperrt = portal_block.PortalGesperrt


def _pruefe_sperre(cfg, html_text: str) -> None:
    grund = portal_block.befund_text(html_text)
    if grund:
        raise PortalGesperrt(f"[{cfg['stadt']}] Portal sperrt: {grund}")


def _uebersicht(session, cfg, seite: str, query: str = "",
                alle_seiten: bool = False) -> str:
    """Zwei Requests: Gerüstseite holen, Timer-URL lesen, Tabelle nachladen.

    Gibt das Tabellen-HTML (größte CDATA) zurück — leer, wenn die Seite keinen
    Timer trägt (bei vo040 heißt das: keine Treffer im Fenster).

    `alle_seiten=True` blättert die Trefferliste vollständig durch und gibt die
    Tabellen aller Seiten hintereinander zurück: erst „Ergebnisse pro Seite"
    auf den größten Wert (100), dann dem Navigator „weiter" folgen, bis er
    fehlt. Beides sind Wicket-AJAX-Links, die nur im Rendering-Kontext dieser
    Session gelten (live geprüft: Seitengröße 25 -> 100, danach ein Rest).
    Die Seitengröße gilt nur für diesen einen Render, nicht für die Session.
    Eine Seite, die sich wiederholt, beendet das Blättern.
    """
    base = cfg["base"]
    pfad = seite + (("?" + query) if query else "")
    r0 = _get(session, cfg, base + pfad, timeout=60)
    r0.raise_for_status()
    # Leitet die Maske auf eine ANDERE um (vo040 -> si010, das
    # Listing ist abgeschaltet), fände sich kein Timer, und der Pass meldete
    # still „0 Treffer". Wicket leitet regulär auf die versionierte URL
    # derselben Maske um (`vo040?1-…`, ohne Cookie `vo040;jsessionid=…`) —
    # das bleibt erlaubt.
    if r0.history and not re.search(rf"/{re.escape(seite)}(?:\?|;|$)", r0.url or ""):
        raise RuntimeError(f"[{cfg['stadt']}] {seite} leitet um auf {r0.url}")
    r0.encoding = "utf-8"
    _pruefe_sperre(cfg, r0.text)
    url = ajax_url(r0.text, seite)
    if not url:
        return ""
    time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
    kopf = {"Wicket-Ajax": "true", "Wicket-Ajax-BaseURL": pfad,
            "X-Requested-With": "XMLHttpRequest", "Accept": "text/xml, */*; q=0.01"}

    def ajax(rel):
        r = _get(session, cfg, base + rel, timeout=60, headers=kopf)
        r.raise_for_status()
        r.encoding = "utf-8"
        _pruefe_sperre(cfg, r.text)
        return r.text

    xml = ajax(url)
    if not alle_seiten:
        return biggest_cdata(xml)
    groesser = _groesste_seite(xml, seite)
    if groesser:
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        xml = ajax(groesser)
    seiten = [biggest_cdata(xml)]
    while (weiter := _weiter(xml, seite)) is not None:
        # Die Seiten tragen je Render einen neuen Wicket-Zähler und sind als
        # Text nie gleich; ohne Kappe liefe ein Portal, das „weiter" auf der
        # letzten Seite aktiv rendert, bis zum Job-Timeout.
        if len(seiten) >= MAX_SEITEN:
            raise RuntimeError(f"[{cfg['stadt']}] {seite}: über {MAX_SEITEN} Seiten "
                               f"geblättert, „weiter“ endet nicht")
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        xml = ajax(weiter)
        tabelle = biggest_cdata(xml)
        if tabelle in seiten:
            break
        seiten.append(tabelle)
    return "\n".join(seiten)


def _seite(session, cfg, pfad: str) -> str:
    r = _get(session, cfg, cfg["base"] + pfad, timeout=60)
    r.raise_for_status()
    r.encoding = "utf-8"
    _pruefe_sperre(cfg, r.text)
    return r.text


# Wie weit der Tagesordnungsweg in die Zukunft schaut: eine Vorlage erscheint
# mit der Tagesordnung, und die steht in der Regel zwei bis sechs Wochen vor der
# Sitzung.
TAGESORDNUNG_VORLAUF_TAGE = 60


def _vorlagen_aus_tagesordnungen(session, cfg, start_date: date) -> dict:
    """Vorlagen über die Tagesordnungen — für Portale ohne vo040.

    Manches Portal hat die Vorlagenrecherche abgeschaltet (vo040 antwortet mit 302
    auf si010). Die Vorlagen sind trotzdem öffentlich: jede hängt als vo020-Link
    an einem TOP. Also: Sitzungen im Fenster [start_date .. heute+60] aus dem
    Kalender, je Sitzung to010, je TOP mit Vorlage ein Record in der Form von
    `parse_vorlagen_tabelle`. Art, Betreff und Beratungsfolge zieht `fetch`
    aus vo020 nach.

    Das Freigabedatum steht nirgends; es wird der Termin der FRÜHESTEN Sitzung
    im Fenster, auf der die Vorlage steht — dieselbe Projektnäherung wie bei
    ALLRIS classic und regisafe. Null Sitzungen im Fenster meldet sich (WARN),
    ein abgeschalteter Kalender wirft über `_uebersicht`.
    """
    sitzungen = list_sitzungen(session, cfg, start_date,
                               date.today() + timedelta(days=TAGESORDNUNG_VORLAUF_TAGE))
    if not sitzungen:
        print(f"[{cfg['stadt']}] WARN si010: keine Sitzung ab {ymd(start_date)} — "
              f"der Tagesordnungsweg findet damit keine Vorlage", flush=True)
    gefunden = {}
    for s in sitzungen:
        try:
            html_text = _seite(session, cfg, f"to010?SILFDNR={s['source_id']}")
        except (PortalGesperrt, zeitbudget.ZeitbudgetErreicht):
            raise
        except Exception as ex:
            print(f"[{cfg['stadt']}] WARN Tagesordnung {s['source_id']}: {ex!r}",
                  flush=True)
            continue
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        for top in parse_tops(html_text):
            volfdnr = top["vorlage_source_id"]
            if not volfdnr:
                continue
            schluessel = store.make_id(cfg["slug"], volfdnr)
            vorhanden = gefunden.get(schluessel)
            if vorhanden is not None and vorhanden["freigabedatum"] <= s["sitzungsdatum"]:
                continue
            betreff = top["betreff"]
            gefunden[schluessel] = {
                "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": QUELLE,
                "source_id": volfdnr, "volfdnr": int(volfdnr),
                "vorlagennummer": top["vorlagennummer"],
                "betreff": betreff,
                "dienststelle": None,
                "kommune": s.get("kommune") or kommune_default(cfg),
                "_koerperschaft": None,
                "vorlagenart": vorlagenart(cfg, None, betreff),
                "_art_raw": None,
                "freigabedatum": s["sitzungsdatum"],
                "detail_url": cfg["base"] + f"vo020?VOLFDNR={volfdnr}",
            }
    return gefunden


def list_vorlagen(session, cfg, start_date: date, genau: bool = True) -> dict:
    """vo040 im Fenster [start_date .. heute+30d] -> dict id -> record.

    Zwei Aufgaben in einem Verfahren. Erstens die BLÄTTERUNG: die Trefferliste
    bricht bei mehr als PAGE_SIZE Zeilen um, und die Blätter-Links sind selbst
    Wicket-Komponenten-URLs. Statt sie nachzubauen wird das Datumsfenster
    halbiert. Zweitens das FREIGABEDATUM: `BEGINN`/`ENDE` filtern serverseitig
    exakt danach, die Fenstergrenzen SIND also die Information — wer bis auf
    einen einzelnen Tag herunterteilt, kennt das Datum jeder Zeile, ohne es zu
    raten (`genau=True`, s. Modul-Docstring).

    `ENDE` ist INKLUSIV. Das ist die Voraussetzung dafür, dass die Teilung
    `[b, mitte]` / `[mitte+1, e]` nichts verliert — bei exklusivem `ENDE` fielen
    genau die Vorlagen des Tages `mitte` heraus. Live belegt am 2026-08-24: das
    Fenster 2026-07-01..08-01 meldet 16 Vorlagen, die Tagesbisektion darüber
    findet dieselben 16 auf 10 Ein-Tages-Fenstern wieder (Summe = 16), und ein
    Fenster `[d, d]` liefert die Vorlagen des Tages d statt gar nichts.

    Bezahlbar ist das durch eine einzige Regel: **ein leeres Fenster wird
    abgeschnitten, nicht weiter geteilt** (`total == 0` -> sofort zurück). Die
    Kosten wachsen damit mit der Zahl der TAGE MIT VORLAGEN, nicht mit der
    Fensterlänge. Gemessen am 2026-08-24 gegen das Portal:

      Fenster                     aktive Tage   Abrufe   HTTP   Dauer
      [heute-30 .. heute+30]           12          47      94     67 s
      [heute-90 .. heute]              37         139     278    198 s

    Also rund 3,8 Abrufe je aktivem Tag, praktisch unabhängig von der
    Fensterbreite (47/12 = 3,9 gegen 139/37 = 3,8). Für einen 365-Tage-Backfill
    hochgerechnet: ~150 aktive Tage -> ~590 Abrufe, ~1.180 Requests, ~14 min.
    Einmalig und vertretbar.

    `genau=False` ist der Sparmodus: er hört auf zu teilen, sobald eine Antwort
    auf eine Listenseite passt (1 Abruf statt 47 im Stundenfenster), liefert
    denselben Bestand — aber **kein Freigabedatum**. Die Voreinstellung ist
    trotzdem `True`, und zwar nicht aus Bequemlichkeit: der stündliche Lauf ist
    der EINZIGE regelmäßige Aufrufer. Stünde er auf `False`, bliebe das Datum in
    der Produktion für immer leer, und genau daran hängt die Sichtbarkeit der
    Kommune — `frontend/lib/heute.ts` überspringt jede Vorlage ohne
    Freigabedatum (ein Portal ohne Freigabedatum käme nie im Heute-Feed vor), die
    Standard-Sortierung `date_desc` sortierte sie hinter den ganzen Bestand, und
    jede Zeitraum-Pille filterte sie weg. 67 s und 94 Requests je Stundenlauf
    sind der Preis dafür; sie liegen in derselben Größenordnung wie der
    Protokoll-Pass derselben Kommune (ein to010-Abruf je Sitzung im Fenster) und
    weit innerhalb des 900-s-Job-Budgets. `--grob` bleibt als Notausgang, falls
    Portal-Last oder Laufzeit doch zum Problem werden.
    """
    if cfg.get("vorlagen_ueber") == "tagesordnung":
        return _vorlagen_aus_tagesordnungen(session, cfg, start_date)
    # Ein Freigabedatum liegt nicht in der Zukunft; die 30 Tage Zugabe fangen
    # nur Uhr-/Zeitzonenversatz ab. Weiter zu greifen kostete Bisektionsstufen
    # auf garantiert leeren Bereichen. `max` haelt das Fenster wohlgeformt,
    # falls ein Aufrufer ein `start_date` jenseits davon uebergibt.
    ende = max(date.today() + timedelta(days=30), start_date)
    gefunden = {}
    wurzel = {"total": None}

    def rekursiv(b: date, e: date):
        html_text = _uebersicht(session, cfg, "vo040",
                                f"BEGINN={ymd(b)}&ENDE={ymd(e)}")
        total, rows = parse_vorlagen_tabelle(html_text, cfg)
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        # Die Gesamtzahl steuert die Bisektion und die Schlussprobe. Liest sie
        # sich einmal nicht (andere Formulierung, fehlendes Info-Element),
        # duerfen die bereits geparsten Zeilen trotzdem nicht verlorengehen.
        # Eine VOLLE Seite ohne Zahl aber sähe vollständig aus und endete die
        # Rekursion: jeder Stundenlauf sähe höchstens eine Seite, still.
        if total == 0 and len(rows) >= PAGE_SIZE:
            raise RuntimeError(
                f"[{cfg['stadt']}] vo040 {ymd(b)}..{ymd(e)}: Trefferzahl nicht "
                f"lesbar bei voller Seite ({len(rows)} Zeilen)")
        total = max(total, len(rows))
        if wurzel["total"] is None:
            wurzel["total"] = total
        if total == 0:
            return
        einzeltag = b >= e
        # Rendert das Portal die Spalte „Vorlage freigegeben", muss die Bisektion das Datum nicht erst
        # messen: dann genügt es, bis jede Antwort vollständig ist.
        datiert = bool(rows) and all(r["freigabedatum"] for r in rows)
        # Abgebrochen wird an der ZEILENZAHL, nicht an `total <= PAGE_SIZE`:
        # eine Antwort ist erst dann vollstaendig, wenn sie so viele Zeilen
        # traegt, wie sie meldet. Bei kleinerer Seitengroesse gingen sonst
        # Zeilen still verloren.
        if einzeltag and len(rows) < total:
            # Ein Tag mit mehr Freigaben als eine Listenseite: weiter teilen
            # geht nicht mehr, also durchblättern. Greift die Blätterung nicht
            # (Portal umgebaut), WIRFT das: sonst träfe jeder Stundenlauf
            # denselben Tag und verlöre still dieselben Vorlagen.
            html_text = _uebersicht(session, cfg, "vo040",
                                    f"BEGINN={ymd(b)}&ENDE={ymd(e)}", alle_seiten=True)
            _, rows = parse_vorlagen_tabelle(html_text, cfg)
            if len(rows) < total:
                raise RuntimeError(
                    f"[{cfg['stadt']}] vo040 Einzeltag {ymd(b)}: {total} Treffer, "
                    f"auch über alle Seiten nur {len(rows)} erfasst")
        if einzeltag or (len(rows) >= total and (datiert or not genau)):
            for r in rows:
                if einzeltag:
                    # Nur auffüllen: ein Datum aus der Spalte ist die Quelle.
                    r["freigabedatum"] = r["freigabedatum"] or b.isoformat()
                schluessel = store.make_id(cfg["slug"], r["source_id"])
                # Eine Vorlage kann MEHRERE Freigabe-Ereignisse tragen und
                # taucht dann in mehreren Ein-Tages-Fenstern auf (live belegt am
                # 2026-08-24: VOLFDNR 2576 liegt sowohl auf dem 09.07. als auch
                # auf dem 20.08.; das Portal zaehlt sie ueber beide Tage hinweg
                # trotzdem nur einmal). Im Index steht EIN Feld -> es gewinnt das
                # juengste Datum: „zuletzt neu herausgegeben" ist die Frage, die
                # der Heute-Feed und die Standardsortierung stellen. Ausdruecklich
                # hier entschieden und nicht der Reihenfolge der Rekursion
                # ueberlassen, damit ein Umbau der Traversierung die Bedeutung
                # des Feldes nicht still aendert.
                vorhanden = gefunden.get(schluessel)
                if vorhanden is None or ((r.get("freigabedatum") or "")
                                         >= (vorhanden.get("freigabedatum") or "")):
                    gefunden[schluessel] = r
            return
        mitte = b + timedelta(days=(e - b).days // 2)
        rekursiv(b, mitte)
        rekursiv(mitte + timedelta(days=1), e)

    rekursiv(start_date, ende)
    # Billige Schlussprobe: die Wurzel hat gesagt, wie viele Vorlagen im Fenster
    # liegen. Kommen weniger an, soll das auffallen, statt als kleinerer
    # Bestand durchzurutschen. Sie bleibt ein WARN und wirft NICHT: den einen
    # systematischen Verlustweg (ein Tag über eine Listenseite) schließt das
    # Blättern am Einzeltag, und das wirft selbst, wenn es nicht greift. Was
    # hier übrig bleibt, ist Zählrauschen des Portals (Produktion, 30 Tage bis
    # 2026-09-23: zweimal, beide einmalig, einmal 40 gemeldet/38 erfasst,
    # einmal 21/25). Ein Wurf kostete die Kommune den ganzen Vorlagen-Pass.
    erwartet = wurzel["total"] or 0
    if len(gefunden) != erwartet:
        print(f"[{cfg['stadt']}] WARN vo040 meldet {erwartet} Vorlagen im Fenster "
              f"{ymd(start_date)}..{ymd(ende)}, erfasst wurden {len(gefunden)}",
              flush=True)
    return gefunden


def fetch(session, s3, cfg, rec, save_local=False):
    """Lädt Vorlage + Anlagen einer vo020-Vorlage nach GCS (Ordner-pro-Vorlage).

    Idempotent über das Haupt-PDF. Die Detailseite MUSS hier geladen werden (die
    Trefferliste kennt weder Dokumente noch Beratungsfolge) — und sie muss über
    DIESELBE Session laufen wie die Anlagen-Downloads: deren URLs sind
    Wicket-Komponenten-Links (`vo020?…-attachmentsList-<n>-attachment-link`)
    und gelten nur im Rendering-Kontext der Seite.
    """
    import hashlib
    stem = rec["source_id"]
    main_key = s3util.doc_key(cfg["slug"], stem, 0, "vorlage")
    res = {"ok": False, "skipped": False, "error": None,
           "vorlagennummer": rec.get("vorlagennummer"),
           "pdf_dateiname": None, "pdf_url": None, "pdf_doc_id": None,
           "dokument_label": None,
           "s3_key": main_key, "s3_url": s3util.s3_uri(main_key),
           "dokumente": [], "beratungen": []}
    try:
        html_text = _seite(session, cfg, f"vo020?VOLFDNR={stem}")
        detail = parse_vorlage_detail(html_text, cfg["base"], cfg)
        res.update({
            "vorlagennummer": detail["vorlagennummer"] or rec.get("vorlagennummer"),
            "betreff": detail["betreff"] or rec.get("betreff"),
            "vorlagenart": detail["vorlagenart"] or rec.get("vorlagenart"),
            "_art_raw": detail["_art_raw"] or rec.get("_art_raw"),
            "dienststelle": detail["dienststelle"] or rec.get("dienststelle"),
            # Nennt die Trefferliste die Körperschaft, steht die Kommune schon
            # ausdrücklich fest; sonst entscheidet die Beratungsfolge.
            "kommune": (rec["kommune"] if rec.get("_koerperschaft")
                        else detail["kommune"]),
            "beratungen": detail["beratungen"],
        })
        docs = detail["dokumente"]
        if not docs:
            res["error"] = "keine Dokumente"
            return res

        existing_main = s3util.object_exists(s3, main_key)
        stored = []
        for idx, d in enumerate(docs):
            rolle = d["rolle"]
            key = s3util.doc_key(cfg["slug"], stem, idx, rolle, d.get("label"))
            entry = {"reihenfolge": idx, "rolle": rolle, "label": d.get("label"),
                     "quelle_doc_id": d.get("quelle_doc_id"), "pdf_url": d["pdf_url"],
                     "s3_key": key, "s3_url": s3util.s3_uri(key),
                     "bytes": None, "sha256": None}
            existing = s3util.object_exists(s3, key)
            if existing and existing > 0:
                entry["bytes"] = existing
            else:
                time.sleep(PDF_PAUSE + random.uniform(0, 0.2))
                try:
                    rp = _get(session, cfg, d["pdf_url"], timeout=120)
                    rp.raise_for_status()
                except Exception as ex:
                    # Ein kaputtes Haupt-PDF kippt die Vorlage, eine kaputte
                    # Anlage nur sich selbst.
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
                    "vorlagennummer": res.get("vorlagennummer") or "",
                    "slug": cfg["slug"], "source_id": stem, "rolle": rolle})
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
    except PortalGesperrt:
        raise   # sperrt das Portal, ist der ganze Pass gescheitert, nicht die Vorlage
    except Exception as ex:
        res["error"] = repr(ex)
        return res


def list_sitzungen(session, cfg, von: date, bis: date = None) -> list:
    """Sitzungen im Fenster [von .. bis] aus dem si010-Kalender. Netz-Shell.

    Eine AJAX-Antwort trägt das ganze Fenster (gemessen: 204 Sitzungen über 13
    Monate, keine Blätterung) -> zwei Requests, unabhängig von der Fensterbreite.
    Uhrzeit und Ort stehen NUR hier; die Detailseite nennt sie zwar auch, kostet
    aber einen Request je Sitzung.
    """
    bis = bis or (date.today() + timedelta(days=400))
    html_text = _uebersicht(session, cfg, "si010", f"BEGINN={ymd(von)}&ENDE={ymd(bis)}")
    return parse_kalender(html_text, cfg["base"], cfg)


# Tagesordnungen, die `list_sitzungen_kuenftig` beim Holen der Sitzungsdetails
# schon gelesen hat. Der Kalender-Lauf ist kurzlebig und einprozessig; der Cache
# spart je künftiger Sitzung genau einen to010-Abruf.
_TOP_CACHE = {}


def list_sitzungen_kuenftig(session, cfg, von: date, bis: date) -> list:
    """Künftige Sitzungen im Fenster — mit dem Gremiumsnamen der Detailseite.

    Der Kalender beschriftet die Sitzung im Genitiv („Sitzung des
    Hauptausschusses des Amtes Probeland"), die Gremienliste im Nominativ
    („Hauptausschuss des Amtes Probeland"). Für „Anstehende Sitzungen" zählt
    der saubere Name, also wird je Sitzung `to010` gelesen. Die dabei ohnehin
    geparste Tagesordnung wird gemerkt, damit `list_tops` die Seite nicht ein
    zweites Mal holt.
    """
    _TOP_CACHE.clear()
    out = []
    for s in list_sitzungen(session, cfg, von, bis):
        try:
            html_text = _seite(session, cfg, f"to010?SILFDNR={s['source_id']}")
        except (PortalGesperrt, zeitbudget.ZeitbudgetErreicht):
            raise
        except Exception as ex:
            print(f"[{cfg['stadt']}] WARN Sitzungsdetail {s['source_id']}: {ex!r}",
                  flush=True)
            out.append(s)
            continue
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        detail = parse_sitzung_detail(html_text, cfg["base"])
        _TOP_CACHE[(cfg["slug"], s["source_id"])] = parse_tops(html_text)
        s = dict(s)
        if detail.get("gremium"):
            s["gremium"] = detail["gremium"]
            s["kommune"] = kommune_aus_gremien([detail["gremium"]], kommune_default(cfg),
                                               _namen(cfg), _amtseigen(cfg))
        # Ein leerer Detailwert darf den Kalenderwert nie überschreiben.
        for feld in ("uhrzeit", "ort"):
            if detail.get(feld):
                s[feld] = detail[feld]
        out.append(s)
    return out


def list_tops(session, cfg, sitzung: dict) -> list:
    """Tagesordnung EINER Sitzung. Netz-Shell um parse_tops.

    Wirft bei einem Lesefehler bewusst durch: eine leere Liste heißt für den
    Kalender-Lauf „nachgesehen, nichts gefunden" und würde eine vorhandene
    Tagesordnung im Index leeren.
    """
    treffer = _TOP_CACHE.pop((cfg["slug"], sitzung["source_id"]), None)
    if treffer is not None:
        return treffer
    return parse_tops(_seite(session, cfg, f"to010?SILFDNR={sitzung['source_id']}"))


def list_sitzungsdokumente(session, cfg, start_date: date):
    """Sitzungen im Fenster -> die mit Protokoll-/Beschluss-Dokumenten.

    Signatur passt zu `scrape_incremental.session_protokolle_incremental(...,
    adapter=<dies>)`. Je Sitzung ein Detail-Request; Sitzungen ohne relevantes
    Dokument fallen raus. Ein Fehler an EINER Sitzung überspringt sie, statt die
    Kommune zu kippen.

    Das übergebene Fenster wird auf `PROTO_HORIZON_DAYS` GEWEITET, nie verengt
    (`min`): der generische Aufrufer reicht 60 Tage herein, und die reichen für
    diese Quelle nachweislich nicht (s. „Late Publication" im Modul-Docstring).
    Ein Backfill-Lauf mit ausdrücklich breiterem Fenster bleibt unangetastet.
    Wiederholte Sichtungen kosten nichts: `fetch_sitzungsdokument` ist über den
    GCS-Key idempotent — dieselbe Rechnung wie bei einem langen Protokoll-Horizont.
    """
    start_date = min(start_date, date.today() - timedelta(days=PROTO_HORIZON_DAYS))
    out = []
    for s in list_sitzungen(session, cfg, start_date, date.today()):
        try:
            html_text = _seite(session, cfg, f"to010?SILFDNR={s['source_id']}")
        except (PortalGesperrt, zeitbudget.ZeitbudgetErreicht):
            raise
        except Exception as ex:
            print(f"[{cfg['stadt']}] WARN Sitzungsdetail {s['source_id']}: {ex!r}",
                  flush=True)
            continue
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        detail = parse_sitzung_detail(html_text, cfg["base"])
        docs = detail["dokumente"]
        if not docs:
            continue
        gremium = detail.get("gremium") or s.get("gremium")
        out.append({
            "source_id": s["source_id"],
            "gremium": gremium,
            "sitzungsdatum": detail.get("sitzungsdatum") or s.get("sitzungsdatum"),
            "uhrzeit": s.get("uhrzeit") or detail.get("uhrzeit"),
            "ort": s.get("ort") or detail.get("ort"),
            "oeffentlich": 1 if any(d.get("oeffentlich") == 1 for d in docs) else None,
            "kommune": kommune_aus_gremien([gremium], kommune_default(cfg), _namen(cfg),
                                           _amtseigen(cfg)),
            "detail_url": s.get("detail_url"),
            "dokumente": docs,
        })
    return out


def _hole_pdf(session, cfg, sitzung, doc):
    """Das PDF holen — bei abgeräumter Ressource EINMAL nach frischem Render der Sitzungsseite.

    Wicket haelt seine Ressourcen-URLs (`wicket/resource/…/docNNNN.pdf`) in
    einer Karte JE SESSION und raeumt sie wieder ab. Der Link ist also nicht
    dauerhaft gueltig, sondern nur eine Weile nach dem Rendern der Seite, die
    ihn nennt. Weil `list_sitzungsdokumente` erst ALLE Sitzungen durchgeht und
    die PDFs danach geholt werden, sind die zuerst gelesenen Seiten laengst aus
    der Karte gefallen: gemessen am 2026-08-25 scheiterten so **75 von 384**
    Dokumenten mit 404, waehrend derselbe Link unmittelbar nach dem Aufruf von
    `to010` ein 200 mit 114 KB PDF liefert.

    Der zweite Anlauf rendert deshalb die Sitzungsseite in DERSELBEN Session neu
    und wiederholt den Abruf. Das ist genau derselbe Grund, aus dem der
    Stammdaten-Lauf Foto und Detailseite ueber eine gemeinsame thread-lokale
    Session holt — dort war es das Bild, hier das Dokument.
    """
    url = urljoin(cfg["base"], doc["pdf_url"])
    rp = _get(session, cfg, url, timeout=120)
    # Abgeräumt heißt 404 ODER (live 2026-09-23) Umleitung auf
    # `/public/noauth` mit 200 und HTML „Keine Information verfügbar": ein gutes
    # Drittel der Dokumente, alle nach frischem Render ladbar. Ein 500/403 dagegen
    # bekommt keinen zweiten Anlauf.
    abgeraeumt = rp.status_code == 404 or (
        rp.status_code == 200 and not rp.content.startswith(b"%PDF"))
    if not abgeraeumt:
        return rp
    detail = sitzung.get("detail_url") or urljoin(
        cfg["base"], f"to010?SILFDNR={sitzung['source_id']}")
    _get(session, cfg, detail, timeout=60)
    time.sleep(PDF_PAUSE + random.uniform(0, 0.2))
    return _get(session, cfg, url, timeout=120)


def fetch_sitzungsdokument(session, s3, cfg, sitzung, doc, save_local=False):
    """Lädt EIN Sitzungsdokument nach GCS (idempotent über den Objekt-Key).

    Spiegelt adapter_regisafe.fetch_sitzungsdokument. Der Doktyp steckt im Key —
    eine spätere Umklassifizierung bräuchte deshalb einen Umzug, keinen
    Neu-Download.
    """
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
        rp = _hole_pdf(session, cfg, sitzung, doc)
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
                  f"_{doc['doktyp']}_{doc['quelle_doc_id']}.pdf")
            with open(os.path.join(PDF_DIR, fn), "wb") as f:
                f.write(rp.content)
        return out
    except Exception as ex:
        out["error"] = repr(ex)
        return out


def list_gremien(session, cfg) -> list:
    """gr010 (Wicket-AJAX) -> [{source_id, name, detail_url}]. Netz-Shell."""
    return parse_gremien_tabelle(_uebersicht(session, cfg, "gr010"), cfg["base"])


def list_mitglieder(session, cfg, grlfdnr: str) -> list:
    """gr020 EINES Gremiums -> Mitglieder. Netz-Shell um parse_gremium_mitglieder."""
    return parse_gremium_mitglieder(_seite(session, cfg, f"gr020?GRLFDNR={grlfdnr}"),
                                    cfg["base"])


def lade_person_detail(session, cfg, url) -> dict:
    """kp020 EINER Person -> parse_person_detail. Im Takt des Portals und mit
    Sperr-Prüfung: eine Sperrseite wäre sonst still ein leeres Detail."""
    r = _get(session, cfg, url, timeout=60)
    r.raise_for_status()
    r.encoding = "utf-8"
    _pruefe_sperre(cfg, r.text)
    return parse_person_detail(r.text, r.url)


def list_personen(session, cfg) -> list:
    """Alle Mandatsträger -> [{person_id, name, detail_url}]. Netz-Shell.

    Das Portal hat zwar eine Personen-Recherche (`kp040`), die aber ein
    Suchformular verlangt. Der vollständige Personenkreis ist die Vereinigung
    der Gremien-Besetzungen — und dieser Weg liefert nebenbei die
    Mitgliedschaften, die ein reiner Personen-Index nicht hätte.
    """
    out = {}
    for g in list_gremien(session, cfg):
        time.sleep(REQUEST_PAUSE + random.uniform(0, 0.2))
        try:
            mitglieder = list_mitglieder(session, cfg, g["source_id"])
        except Exception as ex:
            print(f"[{cfg['stadt']}] WARN Gremium {g['name']}: {ex!r}", flush=True)
            continue
        for m in mitglieder:
            out.setdefault(m["person_id"], {"person_id": m["person_id"],
                                            "name": m["name"],
                                            "detail_url": m["detail_url"]})
    return list(out.values())


# ---------------------------------------------------------------------------
# CLI (Probelauf ohne GCS)
# ---------------------------------------------------------------------------
def main(argv=None):
    ap = argparse.ArgumentParser(description="ALLRIS net (Wicket) — Probelauf")
    ap.add_argument("slug", choices=sorted(CITIES))
    ap.add_argument("--since", default=None, help="YYYY-MM-DD (Default: heute-30)")
    ap.add_argument("--was", default="vorlagen",
                    choices=["vorlagen", "sitzungen", "gremien"])
    ap.add_argument("--grob", action="store_true",
                    help="Sparmodus: keine Tages-Bisektion, dafür kein Freigabedatum")
    a = ap.parse_args(argv)
    cfg = CITIES[a.slug]
    seit = (date.fromisoformat(a.since) if a.since
            else date.today() - timedelta(days=30))
    session = make_session()
    if a.was == "vorlagen":
        recs = list_vorlagen(session, cfg, seit, genau=not a.grob)
        print(f"{len(recs)} Vorlagen ab {seit}")
        for r in sorted(recs.values(), key=lambda r: r["freigabedatum"] or ""):
            print(f"  {r['freigabedatum'] or '          '} {r['vorlagennummer']:<18} "
                  f"{r['vorlagenart']:<20} {(r['betreff'] or '')[:55]}")
    elif a.was == "sitzungen":
        docs = list_sitzungsdokumente(session, cfg, seit)
        print(f"{len(docs)} Sitzungen mit Dokumenten ab {seit}")
        for s in docs[:20]:
            typen = ",".join(d["doktyp"] for d in s["dokumente"])
            print(f"  {s['sitzungsdatum']} {s['kommune']:<28} {s['gremium'][:45]:<45} {typen}")
    else:
        gremien = list_gremien(session, cfg)
        print(f"{len(gremien)} Gremien")
        for g in gremien[:20]:
            print(f"  {g['source_id']:<5} {g['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
