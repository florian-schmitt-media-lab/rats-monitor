#!/usr/bin/env python3
"""OParl-Adapter (OParl 1.1, Dialekte cc-eGov/ALLRIS und RIM).

OParl ist der offizielle deutsche Standard für Ratsinformationssysteme. Wo ein
Portal ihn anbietet und seine robots.txt den Pfad erlaubt, ist er der saubere
Weg statt HTML-Scraping:

- **papers**   -> Vorlagen (Beschluss-/Mitteilungsvorlagen, Anträge, Anfragen)
                  inkl. mainFile/auxiliaryFile (PDFs) und consultation (Beratungsfolge).
- **meetings** -> Sitzungen inkl. resultsProtocol/verbatimProtocol/invitation —
                  d.h. die Protokolle kommen NATIV typisiert, ohne HTML-Klassifikation.

Identität bleibt kompatibel zu den HTML-Seiten: source_id = VOLFDNR (aus dem
`web`-Feld), Sitzung = SILFDNR, wo der Dialekt sie trägt.

Derzeit steht keine Kommune in `CITIES`. Der Adapter bleibt für Portale, deren
robots.txt den Abruf erlaubt (docs/robots-befund.md); Tests nutzen `tests/portal_cfgs.py`.

Reine Mapper (paper_to_record/meeting_to_sitzung) sind netzfrei unit-getestet;
die Netz-/Pagination-Schicht (list_*_since) holt die jüngsten Objekte von der
letzten Listenseite rückwärts (OParl-Listen sind aufsteigend nach ID/Alter).

Nur lokale Libs: requests (via make_session) + json.
"""
import os
import re
import time
from datetime import date

import doktypen
import person_merge
import store
import zeitbudget
from adapter_session import normalize_art
from scrape_vorlagen import make_session

# ---------------------------------------------------------------------------
# Kommunen-Registry: EIN OParl-Adapter für mehrere Hosts.
#
# cc-eGov/ALLRIS und RIM sprechen beide OParl 1.1, weichen aber im
# Endpoint-Schema ab:
#  - cc-eGov: Plural-Endpoints unter dem Body (papers/meetings/…) + `?size=`.
#  - RIM:     Singular-Endpoints (paper/meeting/…), KEIN size-Param (fix 25/Seite),
#             und die web-URLs tragen KEIN VOLFDNR/SILFDNR/KPLFDNR -> Identität
#             kommt über den OParl-id-Tail (Fallback greift automatisch).
# cfg-Keys: slug/stadt/quelle, base (OParl-Root), body (Body-URL, endet mit /),
# endpoints (Listen-Endpoint-Namen), meeting_detail (Basis für Einzel-Meeting),
# page_size (None -> kein size-Param), kiosk (True -> Foto/Kontakt aus dem
# ALLRIS-Publickiosk, nur wenn die robots.txt ihn erlaubt).
# ---------------------------------------------------------------------------
CITIES = {
}

QUELLE = "oparl"
REQUEST_PAUSE = 0.25
# Wie viele Listenseiten ein *_since-Abruf höchstens rückwärts blättert. Der
# Deckel ist eine NOTBREMSE gegen eine kaputte Gegenstelle, kein Fenster: im
# Regelbetrieb (30-Tage-Rückblick = 1–2 Seiten) darf er nie greifen. Bräche
# er STILL ab, verschluckte ein Archiv-Backfill über mehrere Jahre einen
# Großteil des Bestands, ohne Fehler und ohne Log.
MAX_LIST_PAGES = int(os.environ.get("OPARL_MAX_PAGES", "25"))
# Archiv-Modus: jede Listenseite lesen statt bei der ersten komplett älteren
# Seite abzubrechen. Der Frühabbruch ist im Regelbetrieb richtig (er spart
# fast alle Seitenabrufe), aber die Liste ist NICHT streng nach
# Datum sortiert, nur nach id: hinter der ersten älteren Seite kann noch ein
# Nachzügler liegen. Für einen einmaligen Archiv-Lauf ist die Mehrarbeit
# billiger als eine stille Lücke.
VOLLSCAN = os.environ.get("OPARL_VOLLSCAN") == "1"


def _pflicht(cfg):
    """Jede Funktion braucht die cfg ihrer Kommune; es gibt keinen Default."""
    if not cfg:
        raise ValueError("adapter_oparl: cfg der OParl-Kommune fehlt")
    return cfg


def _list_endpoint(cfg: dict, name: str) -> str:
    """Body-relative Listen-Endpoint-URL (Plural cc-eGov vs. Singular RIM)."""
    return cfg["body"] + cfg["endpoints"][name]


def _page_url(cfg: dict, base_url: str, page: int) -> str:
    """Seiten-URL — `size` nur anhängen, wenn die API es unterstützt (cc-eGov);
    RIM liefert bei &size= eine leere Liste."""
    size = cfg.get("page_size")
    return f"{base_url}?page={page}&size={size}" if size else f"{base_url}?page={page}"


# ---------------------------------------------------------------------------
# Reine Mapper (netzfrei, unit-getestet)
# ---------------------------------------------------------------------------
def _id_tail(url: str):
    return url.rstrip("/").rsplit("/", 1)[-1] if url else None


def _iso_day(dt: str):
    """'2026-05-05T17:03:00+02:00' bzw. '2026-06-30' -> '2026-05-05'."""
    if not dt:
        return None
    m = re.match(r"(\d{4}-\d{2}-\d{2})", dt)
    return m.group(1) if m else None


def _num_from_web(web: str, param: str):
    m = re.search(rf"{param}=(\d+)", web or "", re.I)
    return m.group(1) if m else None


def _file_doc(f: dict, doktyp: str, rolle: str = None, reihenfolge: int = None):
    """OParl-File -> Dokument-dict (label/quelle_doc_id/pdf_url/bytes)."""
    if not f or not f.get("accessUrl"):
        return None
    d = {"doktyp": doktyp, "label": f.get("name") or f.get("fileName") or "Dokument",
         "quelle_doc_id": _id_tail(f.get("id")), "pdf_url": f.get("accessUrl"),
         "bytes": f.get("size"), "status": doktypen.protokoll_status(f.get("name") or ""),
         "freigabedatum": None}
    if rolle is not None:
        d["rolle"] = rolle
    if reihenfolge is not None:
        d["reihenfolge"] = reihenfolge
    return d


def _oeffentlich(name: str):
    low = (name or "").lower()
    if "nicht öffentlich" in low or "nichtöffentlich" in low:
        return 0
    if "öffentlich" in low:
        return 1
    return None


def paper_to_record(paper: dict, orgmap: dict = None, cfg: dict = None,
                    termine: dict = None, ergebnisse: dict = None) -> dict:
    """OParl-Paper -> normalisierter Vorlagen-Record (store-kompatibel).

    `termine` ist die Karte URL -> Sitzungstermin aus `termin_map()`,
    `ergebnisse` die Karte consultation-URL -> Ergebnis-Label aus
    `ergebnis_map()`. Beide stammen aus demselben Meeting-Abruf. Ohne sie
    bleiben `sitzungsdatum` und `beschluss` leer und der Beratungsschritt trägt
    nur seine Join-Schlüssel — der Nachtlauf trägt beides dann später nach."""
    cfg = _pflicht(cfg)
    volfdnr = _num_from_web(paper.get("web", ""), "VOLFDNR") or _id_tail(paper.get("id"))
    docs = []
    main = _file_doc(paper.get("mainFile"), "vorlage", rolle="vorlage", reihenfolge=0)
    if main:
        docs.append(main)
    for i, f in enumerate(paper.get("auxiliaryFile") or [], start=1):
        d = _file_doc(f, "anlage", rolle="anlage", reihenfolge=i)
        if d:
            docs.append(d)

    beratungen = []
    for c in paper.get("consultation") or []:
        orgs = c.get("organization") or []
        gremium = None
        if orgs:
            gremium = (orgmap or {}).get(orgs[0], orgs[0])
        # Zwei Join-Schlüssel, weil die beiden Dialekte den Termin verschieden
        # erreichbar machen (s. termin_map): RIM hängt die Sitzung direkt an die
        # consultation, cc-eGov nennt die consultation nur umgekehrt in der
        # Tagesordnung. Beide Schlüssel wandern ins Sidecar (der Index verwirft
        # sie, s. s3index._beratungen_for_index) — nur so kann ein späterer Lauf
        # den Termin nachtragen, ohne die Vorlage neu zu laden.
        cid, mid = c.get("id"), c.get("meeting")
        beratungen.append({"gremium": gremium,
                           "sitzungsdatum": (termine or {}).get(mid) or (termine or {}).get(cid),
                           "status": c.get("role"),
                           "beschluss": (ergebnisse or {}).get(cid),
                           "oeffentlich": None,
                           "_consultation": cid, "_meeting": mid})

    return {
        "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": cfg["quelle"],
        "source_id": volfdnr, "volfdnr": int(volfdnr) if volfdnr and volfdnr.isdigit() else None,
        "vorlagennummer": paper.get("reference"), "betreff": paper.get("name"),
        "dienststelle": None,
        "vorlagenart": normalize_art(paper.get("paperType") or ""),
        "_art_raw": paper.get("paperType") or "",
        "freigabedatum": _iso_day(paper.get("date")),
        "detail_url": paper.get("web") or paper.get("id"),
        "kommune": cfg["stadt"],
        "dokumente": docs, "beratungen": beratungen,
    }


def termin_map(meetings: list) -> dict:
    """Roh-Meetings -> Karte `URL -> Sitzungstermin` für die Beratungsfolge.

    Die Karte trägt zwei Sorten Schlüssel, weil die beiden OParl-Dialekte den
    Termin unterschiedlich erreichbar machen (beides live gegengeprüft):

    - **Meeting-URL** — RIM hängt `meeting` direkt an die
      consultation des Papers. Direkter Treffer, Abdeckung 100 %.
    - **consultation-URL aus `agendaItem`** — cc-eGov nennt am
      Beratungsschritt WEDER Termin NOCH Sitzung; die Verbindung steht nur
      umgekehrt in der Tagesordnung. Deshalb der Rückwärts-Join.

    Das Roh-Meeting trägt `agendaItem` eingebettet (auch in der Listenantwort),
    die Karte kostet also keinen einzigen Zusatz-Request. Grenze bei cc-eGov:
    die consultation-Referenz erscheint erst NACH der Sitzung, künftige Termine
    liefert dieser Weg nicht (dafür `termine_aus_tagesordnung` in
    `beratungstermine.py`, das den Sitzungskalender auswertet).

    Rein und netzfrei."""
    out = {}
    for m in meetings or ():
        if not isinstance(m, dict) or m.get("deleted"):
            continue
        tag = _iso_day(m.get("start"))
        if not tag:
            continue                       # ein Termin ohne Datum ordnet nichts ein
        if m.get("id"):
            out[m["id"]] = tag
        for item in m.get("agendaItem") or ():
            if not isinstance(item, dict) or item.get("deleted"):
                continue
            c = item.get("consultation")
            if isinstance(c, dict):
                c = c.get("id")
            # Nennen zwei Sitzungen dieselbe consultation (vertagt, dann
            # entschieden), gilt die spätere — unabhängig von der Reihenfolge
            # der API-Antwort. Die Karte darf ein abgeleitetes Datum korrigieren
            # (`beratungstermine.korrigiere_termine`); eine Zufallswahl
            # schöbe die Station sonst jede Nacht hin und her.
            if isinstance(c, str) and c and tag > out.get(c, ""):
                out[c] = tag
    return out


def _ergebnis_label(text) -> str | None:
    """Roher `agendaItem.result` -> Label der Beratungsfolge, oder None.

    Whitespace kollabiert (RIM bricht mitten im Satz um), und der abschliessende
    Doppelpunkt faellt weg: RIM schreibt "nicht gefasst:" und laesst im RIS den
    Beschlusstext folgen. Sonst wird NICHTS uebersetzt — welches Label welches
    Ergebnis bedeutet, entscheidet `beschluss_prompt.LABEL_ZU_ERGEBNIS`, und was
    dort nicht steht, bekommt eben keine Status-Pille.
    """
    t = " ".join(str(text or "").split()).rstrip(":").strip()
    return t or None


def ergebnis_map(meetings: list, cfg: dict = None) -> dict:
    """Roh-Meetings -> Karte `consultation-URL -> Ergebnis-Label`.

    **Warum es diese Karte gibt.** Die OParl-`consultation` kennt kein
    Ergebnisfeld, nur `role` ("Vorberatung"/"Entscheidung"). Was in der Sitzung
    herauskam, steht am Tagesordnungspunkt: `agendaItem.result` traegt bei
    cc-eGov woertlich die Werte des RIS ("ungeaendert beschlossen", "vertagt",
    "zur Kenntnis genommen"). Der Beratungsschritt blieb deshalb bis zum
    17.09.2026 mit `beschluss: None` stehen, und im Explorer standen zwei
    Stationen desselben Gremiums ununterscheidbar untereinander.

    Das Roh-Meeting traegt `agendaItem` eingebettet — dieselbe Antwort, aus der
    `termin_map` den Termin zieht. Die Karte kostet also keinen einzigen
    Zusatz-Request.

    **Nur consultation-Schluessel, nie die Meeting-URL.** Der Termin gilt fuer
    die ganze Sitzung, das Ergebnis fuer genau einen Tagesordnungspunkt; die
    Meeting-URL als Schluessel uebertruege ein willkuerliches Ergebnis auf alle
    Stationen der Sitzung.

    Rein und netzfrei."""
    best = {}                              # consultation -> (Tag, Label)
    for m in meetings or ():
        if not isinstance(m, dict) or m.get("deleted"):
            continue
        tag = _iso_day(m.get("start")) or ""
        for item in m.get("agendaItem") or ():
            if not isinstance(item, dict) or item.get("deleted"):
                continue
            c = item.get("consultation")
            if isinstance(c, dict):
                c = c.get("id")
            # Dieselbe Regel wie in `termin_map`: bei zwei Sitzungen gilt die
            # spätere, damit Termin und Ergebnis zur selben Sitzung gehören.
            # Hat sie noch kein Ergebnis, gibt es keins: das "vertagt" der
            # früheren gehört nicht an ihren Termin.
            if isinstance(c, str) and c and tag >= best.get(c, ("", None))[0]:
                best[c] = (tag, _ergebnis_label(item.get("result")))
    return {c: label for c, (_, label) in best.items() if label}


def _ort_aus_location(location) -> str | None:
    """OParl-`location` -> einzeilige Ortsangabe (None, wenn nichts Brauchbares).

    Die beiden Dialekte pflegen das Objekt unterschiedlich tief. RIM
    schreibt in `description` bereits die FERTIGE Adresse samt
    Raum ("Rathaus, Musterstr. 1, 12345 Musterstadt, Ratssaal"); dort noch
    `room` und `streetAddress` anzuhaengen doppelte den Text. cc-eGov
    nennt in `description` nur das Gebaeude ("Rathaus") und legt
    Strasse und Ort in eigene Felder. Unterschieden wird am Komma: eine
    `description` mit Komma ist bereits eine zusammengesetzte Adresse.

    `location` darf laut Spezifikation auch eine blosse URL sein. Die
    aufzuloesen kostete einen Request je Sitzung — dann lieber keine Angabe."""
    if not isinstance(location, dict):
        return None
    beschreibung = (location.get("description") or "").strip()
    if "," in beschreibung:
        return beschreibung
    plz_ort = " ".join(t for t in ((location.get("postalCode") or "").strip(),
                                   (location.get("locality") or "").strip()) if t)
    teile = [beschreibung, (location.get("room") or "").strip(),
             (location.get("streetAddress") or "").strip(), plz_ort]
    return ", ".join(t for t in teile if t) or None


def auszug_docs(meeting: dict) -> list:
    """Die Protokollauszüge einer Sitzung: ein Dokument je Tagesordnungspunkt.

    Quelle ist `agendaItem[].resolutionFile` — bei beiden Dialekten eingebettet
    im Meeting-JSON, also ohne einen einzigen Zusatz-Request (dieselbe Tatsache,
    auf der `termin_map` aufbaut).

    Warum das gebraucht wird: Ausschüsse im cc-eGov-Dialekt veröffentlichen oft
    kein `resultsProtocol`, wohl aber viele dieser Dateien. Ihr Inhalt ist wörtlich mit „P R O T O K O L L A U S Z U G"
    überschrieben und trägt Beratungsverlauf, Beschluss und Abstimmungsergebnis;
    für viele Gremien sind sie die EINZIGE Protokollquelle.
    Bei RIM heisst dieselbe Datei „Beschlusstext (<Betreff>)".

    Drei Regeln, die man dem Code sonst nicht ansieht:
    1. **Nur `resolutionFile`, nie `auxiliaryFile` des TOPs.** Letzteres sind
       Präsentationen und Sachberichte (live gegengeprüft an einem RIM-Portal) — sie
       sind kein Protokoll und dürfen keinen Protokollauszug vortäuschen.
    2. **Dedup über die Datei-Id.** Bei einer gemeinsamen Sitzung zweier Gremien
       listet cc-eGov denselben TOP zweimal, beide Male mit DERSELBEN Datei.
    3. **Das Label wird neu gebaut.** „Sammeldokument öffentlich" steht dreissig
       Mal je Sitzung und sagt nichts; TOP-Nummer und Betreff stehen am
       agendaItem. Der Betreff ist zugleich der einzige Zuordnungsschlüssel zur
       Vorlage, den RIM hergibt (im Auszug selbst steht dort keine Nummer).
    """
    out, seen = [], set()
    for item in meeting.get("agendaItem") or ():
        if not isinstance(item, dict) or item.get("deleted"):
            continue
        d = _file_doc(item.get("resolutionFile"), "protokollauszug")
        if not d or d["quelle_doc_id"] in seen:
            continue
        seen.add(d["quelle_doc_id"])
        nummer = (item.get("number") or "").strip().rstrip(".")
        betreff = " ".join((item.get("name") or "").split())
        if nummer and betreff:
            d["label"] = f"TOP {nummer} · {betreff}"
        elif betreff:
            d["label"] = betreff
        out.append(d)
    return out


def meeting_to_sitzung(meeting: dict, orgmap: dict = None, cfg: dict = None) -> dict:
    """OParl-Meeting -> Sitzung-dict + Sitzungsdokumente (Protokoll/Einladung)."""
    cfg = _pflicht(cfg)
    silfdnr = _num_from_web(meeting.get("web", ""), "SILFDNR") or _id_tail(meeting.get("id"))
    orgs = meeting.get("organization") or []
    if orgmap and orgs:
        gremium = " / ".join(orgmap.get(o, o) for o in orgs)
    else:
        gremium = meeting.get("name")

    docs = []
    # OParl-typisierte Sitzungsdokumente: Ergebnis-/Wortprotokoll = protokoll,
    # invitation = Einladung/Tagesordnung.
    rp = _file_doc(meeting.get("resultsProtocol"), "protokoll")
    if rp:
        docs.append(rp)
    vp = _file_doc(meeting.get("verbatimProtocol"), "protokoll")
    if vp:
        vp["status"] = vp["status"] or "wortprotokoll"
        docs.append(vp)
    inv = _file_doc(meeting.get("invitation"), "einladung")
    if inv:
        docs.append(inv)
    # Sitzungs-Sammelanlagen ("Alle Anlagen öffentlich") -> anlage
    for f in meeting.get("auxiliaryFile") or []:
        an = _file_doc(f, "anlage")
        if an:
            docs.append(an)
    docs.extend(auszug_docs(meeting))

    return {
        "source_id": silfdnr, "gremium": gremium,
        "sitzungsdatum": _iso_day(meeting.get("start")),
        # `start` traegt die volle Ortszeit; gehaertet wird sie einheitlich in
        # s3sitzungen.norm_uhrzeit (das dort auch den Platzhalter
        # "T00:00:00" mancher Altbestaende verwirft).
        "uhrzeit": meeting.get("start"),
        "ort": _ort_aus_location(meeting.get("location")),
        "oeffentlich": _oeffentlich(meeting.get("name")),
        "kommune": cfg["stadt"],
        "detail_url": meeting.get("web") or meeting.get("id"),
        "dokumente": docs,
    }


# ---------------------------------------------------------------------------
# Tagesordnungen (Paket B2): agendaItem -> tops[] im Schema aus Plan B1
#
# Beide Dialekte liefern `agendaItem` EINGEBETTET im Meeting-JSON (live geprüft,
# docs/b-recon-tops.md §3) — der Parser braucht deshalb kein Netz und kein
# get_meeting-Nachladen. Was die Dialekte trennt:
#  - cc-eGov: `public` je TOP. Eine `consultation` steht am
#    agendaItem erst NACH der Sitzung (am Paper nie) — der Kalender-Job sieht
#    also nur künftige Termine und damit keine; dort bleibt die Vorlagen-Kennung
#    leer und verknüpft wird über den Betreff. Für vergangene Sitzungen ist
#    dieselbe Referenz sehr wohl da: genau daraus baut `termin_map` die
#    Sitzungstermine der Beratungsfolge.
#  - RIM: kein `public`, dafür eigene Abschnitts-TOPs
#    ("I. Öffentliche Sitzung") und `consultation` als URL-Referenz.
# ---------------------------------------------------------------------------
# Abschnitts-TOPs tragen eine römische Nummer; nur sie dürfen die
# Öffentlichkeit der folgenden TOPs umschalten (ein normaler TOP mit dem Wort
# "öffentlich" im Betreff darf das nicht).
_ROEMISCH_RE = re.compile(r"^[IVXLC]+\.?$", re.I)


def _ist_abschnitt(number: str, name: str) -> bool:
    return bool(_ROEMISCH_RE.match((number or "").strip())
                and _oeffentlich(name) is not None)


def _vorlage_aus_map(item: dict, vorlage_map: dict):
    """(vorlage_source_id, vorlagennummer, consultation-URL) eines agendaItems.

    `consultation` ist im RIM-Dialekt eine URL (selten eine Liste/ein Objekt).
    Die Auflösung consultation -> paper kostet je TOP einen Request; deshalb
    nimmt der Parser eine fertige Map entgegen (build_vorlage_map), die der
    Kalender-Job aus den ohnehin gescrapten Papers oder aus gezielt geladenen
    consultations baut. Ohne Map bleibt die Kennung leer — das ist der
    Normalfall bei cc-eGov."""
    cons = item.get("consultation")
    if isinstance(cons, list):
        cons = cons[0] if cons else None
    curl = sid = ref = None
    if isinstance(cons, dict):
        curl = cons.get("id")
        sid = _id_tail(cons.get("paper"))
    elif isinstance(cons, str):
        curl = cons
    treffer = None
    for key in (item.get("id"), curl):
        if key and vorlage_map:
            treffer = vorlage_map.get(key)
            if treffer:
                break
    if isinstance(treffer, str):
        treffer = {"vorlage_source_id": _id_tail(treffer)}
    if isinstance(treffer, dict):
        sid = treffer.get("vorlage_source_id") or sid
        ref = treffer.get("vorlagennummer")
    return sid, ref, curl


def build_vorlage_map(papers=(), consultations=(), cfg: dict = None) -> dict:
    """Nachschlagetabelle agendaItem-/consultation-URL -> Vorlagen-Kennung.

    Zwei Quellen, beide netzfrei auswertbar:
    - `papers`: RIM-Papers tragen `consultation[]` MIT `agendaItem`- und
      `meeting`-URL -> inverser Join ohne einen einzigen Zusatz-Request.
      Nur hier ist auch die Vorlagennummer (`reference`) bekannt.
    - `consultations`: einzeln geladene Consultation-Objekte tragen `paper`.
    Beide Wege legen den Eintrag unter BEIDEN Schlüsseln ab, damit list_tops
    ihn über das agendaItem oder über die consultation-URL findet."""
    cfg = _pflicht(cfg)
    out = {}

    def _setze(keys, sid, ref):
        if not sid:
            return
        # EIN Eintrag unter beiden Schlüsseln, nicht zwei Kopien: agendaItem-URL
        # und consultation-URL meinen dieselbe Vorlage. Wer die Nummer später
        # über den einen Schlüssel nachträgt (der consultation-Weg kennt sie
        # nicht), soll sie über den anderen wiederfinden.
        eintrag = {"vorlage_source_id": sid, "vorlagennummer": ref}
        for k in keys:
            if k:
                out[k] = eintrag

    for p in papers or ():
        sid = _num_from_web(p.get("web", ""), "VOLFDNR") or _id_tail(p.get("id"))
        ref = p.get("reference")
        for c in p.get("consultation") or ():
            if isinstance(c, dict):
                _setze((c.get("agendaItem"), c.get("id")), sid, ref)
    for c in consultations or ():
        if isinstance(c, dict):
            _setze((c.get("agendaItem"), c.get("id")), _id_tail(c.get("paper")), None)
    return out


def list_tops(meeting: dict, vorlage_map: dict = None) -> list:
    """Tagesordnung eines OParl-Meetings im B1-Schema (rein, netzfrei).

    `meeting` ist das Roh-Meeting-JSON; ein Sitzungs-dict aus
    list_meetings_kuenftig (mit angehängtem `_meeting`) wird ebenfalls
    akzeptiert. Eine Sitzung ohne freigegebene Tagesordnung hat schlicht kein
    `agendaItem` -> leere Liste. Das ist der NORMALFALL bei künftigen
    Terminen, kein Fehler.

    Zusätzlich zu den B1-Feldern trägt jeder TOP `_consultation` (die
    consultation-URL, falls vorhanden) — der Kalender-Job kann damit die
    Vorlage nachträglich auflösen. Der Index verwirft das Feld
    (s3sitzungen._top_for_index nimmt nur die B1-Felder)."""
    if isinstance(meeting, dict) and "_meeting" in meeting:
        meeting = meeting["_meeting"] or {}
    items = [i for i in (meeting.get("agendaItem") or []) if isinstance(i, dict)]
    items = [i for i in items if not i.get("deleted")]
    # `order` ist die Ordnung der Quelle (cc-eGov zählt bei 100001 los); die
    # ausgegebene `reihenfolge` bleibt trotzdem 0-basiert (B1-Regel).
    if items and all(isinstance(i.get("order"), int) for i in items):
        items.sort(key=lambda i: i["order"])

    out, abschnitt = [], None
    for pos, item in enumerate(items):
        nummer = item.get("number")
        name = item.get("name")
        if _ist_abschnitt(nummer, name):
            abschnitt = _oeffentlich(name) == 1
        oeff = item.get("public")
        if oeff is None:
            oeff = abschnitt
        sid, ref, curl = _vorlage_aus_map(item, vorlage_map)
        out.append({
            "nummer": nummer, "betreff": name,
            "oeffentlich": None if oeff is None else bool(oeff),
            "reihenfolge": pos,
            "vorlage_source_id": sid, "vorlagennummer": ref,
            "vorlage_id": None,
            # OParl kennt keine Beschlussart am TOP; `result` ist der
            # Freitext-Zusatz der Quelle ("... abgesetzt.") -> bemerkung.
            "beschlussart": None, "bemerkung": item.get("result"),
            "_consultation": curl,
        })
    return out


# ---------------------------------------------------------------------------
# Personen (Stammdaten): OParl liefert Struktur + Historie, NICHT Foto/Kontakt
# ---------------------------------------------------------------------------
def _org_source_id(org_url: str):
    """OParl-Org-URL -> stabile, kollisionsfreie Gremium-source_id.

    '.../organizations/gr/4711' -> 'gr_4711' (der reine Tail '4711'
    kollidierte mit 'au/4711'); NULL bei fehlender Org."""
    if not org_url:
        return None
    tail = org_url.rstrip("/").split("/organizations/", 1)[-1]
    return tail.replace("/", "_")


def _is_fraktion(name: str) -> bool:
    n = (name or "").lower()
    return "fraktion" in n or "gruppe" in n


def _falte_perioden(mits: list) -> list:
    """Amtsperioden derselben (Gremium, Rolle) zu einer Mitgliedschaft falten.

    `mitgliedschaften` haelt je (Person, Gremium, Rolle) eine Zeile, OParl liefert
    je Amtsperiode ein Objekt. Ungefaltet entscheidet die Reihenfolge der API,
    welches Datum in der Zeile landet — und ein wiedergewaehltes Ratsmitglied sieht
    dann historisch aus. Regel: frueheste `von`, `bis` nur wenn KEINE Periode mehr
    laeuft (dann die spaeteste)."""
    out, nach_rolle = [], {}
    for m in mits:
        key = (m["gremium_source_id"], m["rolle"])
        treffer = nach_rolle.get(key)
        if treffer is None:
            nach_rolle[key] = dict(m)
            out.append(nach_rolle[key])
            continue
        if m["von"] and (not treffer["von"] or m["von"] < treffer["von"]):
            treffer["von"] = m["von"]
        if treffer["bis"] is None or m["bis"] is None:
            treffer["bis"] = None                      # eine laufende Periode genuegt
        else:
            treffer["bis"] = max(treffer["bis"], m["bis"])
        if treffer["stimmrecht"] is None:
            treffer["stimmrecht"] = m["stimmrecht"]
    return out


def person_to_records(person: dict, orgmap: dict = None, cfg: dict = None,
                      fraktionen=None, stichtag: str = None) -> dict:
    """OParl-Person -> {person: <store-Record>, mitgliedschaften: [<datiert>]}.

    Identität kompatibel: source_id = KPLFDNR aus dem web-Feld (wie der Alt-ALLRIS-
    Scraper) -> bestehende personen.id/canonical_id bleiben stabil. gender/status +
    die volle Mitgliedschafts-Historie (von/bis/rolle/stimmrecht) kommen von hier;
    Foto/Kontakt reichert die SOMACOS-HTML-Seite an. fraktion nur aus einer LAUFENDEN
    Fraktions-Mitgliedschaft (`store.laufend_am`) -> keine Falsch-Merges über
    Alt-Fraktionen. RIM datiert laufende auf das Ende der Wahlperiode:
    „bis leer" allein ließ dort die meisten ohne Fraktion.

    `fraktionen`: Organisationen mit `organizationType` Fraktion (`org_maps`).
    „Bündnis 90 / Die Grünen" trägt das Wort nicht im Namen."""
    cfg = _pflicht(cfg)
    orgmap = orgmap or {}
    fraktionen = fraktionen or set()
    heute = stichtag or date.today().isoformat()
    web = person.get("web") or ""
    source_id = _num_from_web(web, "KPLFDNR") or _id_tail(person.get("id"))
    status = person.get("status") or []
    mits, fraktion = [], None
    for m in person.get("membership") or []:
        org = m.get("organization")
        gname = orgmap.get(org)
        vr = m.get("votingRight")
        bis = m.get("endDate") or None
        mits.append({
            "org_id": org, "gremium_source_id": _org_source_id(org), "gremium_name": gname,
            "rolle": m.get("role"), "stimmrecht": None if vr is None else (1 if vr else 0),
            "von": m.get("startDate") or None, "bis": bis, "wahlperiode": None,
        })
        if (gname and (org in fraktionen or _is_fraktion(gname))
                and store.laufend_am(bis, heute, von=m.get("startDate")) and fraktion is None):
            fraktion = gname
    mits = _falte_perioden(store.ohne_kuenftige_neben_bestand(
        mits, heute, lambda m: (m["gremium_source_id"], m["rolle"])))
    person_rec = {
        "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": cfg["quelle"], "source_id": source_id,
        "name": person.get("name"), "vorname": person.get("givenName"),
        "nachname": person.get("familyName"),
        # OParl fuehrt Grade/Ehrentitel strukturiert ("Dr. E. h."). Sie gehoeren
        # ins eigene Feld: das Profil rendert sie vor dem Namen, der Match-
        # Schluessel bleibt titelfrei.
        "titel": " ".join(person.get("title") or []).strip() or None,
        "gender": person.get("gender"),
        "status": ", ".join(status) if status else None,
        "fraktion": fraktion, "oparl_id": _id_tail(person.get("id")),
        "detail_url": web or person.get("id"),
    }
    return {"person": person_rec, "mitgliedschaften": mits}


def _partei_aus_tabelle(soup) -> str:
    """Partei/Waehlergemeinschaft aus der Kiosk-Mitgliedschaftstabelle.

    OParl kennt keine Parteizugehoerigkeit — nur Fraktionen, und "ohne Fraktion"
    ist in manchem Portal selbst eine Fraktions-Organisation. Wer als Einzelvertreter
    im Rat sitzt, stand deshalb nur als "ohne Fraktion" im Profil. Die Kiosk-Seite
    fuehrt die Herkunft je Mitgliedschaft ("AfD", "CDU").

    Drei Faelle, die keine Partei sind und deshalb ausscheiden:
    - Die Herkunft steht in der Tabelle IRGENDWO auch als Art der Mitarbeit. Beim
      Oberbuergermeister traegt die Spalte seine Funktion statt einer Partei
      ("Oberbuergermeister"), und nur die Rats-Zeile verraet das durch die
      Gleichheit beider Spalten — die Ausschuss-Zeilen nennen daneben eine andere
      Rolle. Seine Partei steht nirgends im RIS, also lieber kein Wert als ein
      falscher.
    - beendete Mitgliedschaften (Spalte "bis" gefuellt) — sonst gewinnt eine
      frueher verlassene Partei.
    - **alles, was keine Partei IST** (`person_merge.normalisiere_partei`). Am
      Live-Index gemessen traegt die Spalte Dutzende distinkte Werte, davon nur eine
      Minderheit Parteien: Beiraete ("Migrationsbeirat", "Seniorenbeirat"),
      Verbaende, Kirchen, Gewerkschaften, Amtsbezeichnungen — und als
      HAEUFIGSTEN Wert ueberhaupt eine Gruppe ("Gruppe SPD/Grüne"). Die
      Rollen-Regel oben faengt davon nur einen Bruchteil.
    Gezaehlt wird ueber den normalisierten Schluessel (vier Gruene-Schreibweisen
    sind eine Partei); gewaehlt wird der haeufigste verbleibende Wert
    (Gleichstand: der erste), zurueckgegeben seine Vorzugsschreibweise."""
    for tab in soup.find_all("table"):
        kopf = tab.find("tr", class_="headers") or tab.find("tr")
        if kopf is None:
            continue
        spalten = [th.get_text(" ", strip=True).lower() for th in kopf.find_all("th")]
        if "herkunft" not in spalten:
            continue
        i_h, i_rolle = spalten.index("herkunft"), (
            spalten.index("art der mitarbeit") if "art der mitarbeit" in spalten else None)
        i_bis = spalten.index("bis") if "bis" in spalten else None
        zeilen = []
        for tr in tab.find_all("tr"):
            tds = tr.find_all("td")
            if len(tds) > i_h:
                zeilen.append([td.get_text(" ", strip=True) for td in tds])
        rollen = {z[i_rolle].casefold() for z in zeilen
                  if i_rolle is not None and len(z) > i_rolle and z[i_rolle]}
        zaehler = {}
        for werte in zeilen:
            herkunft = werte[i_h]
            if not herkunft or herkunft.casefold() in rollen:
                continue
            if i_bis is not None and len(werte) > i_bis and werte[i_bis]:
                continue
            partei = person_merge.normalisiere_partei(herkunft)
            if not partei:
                continue
            zaehler[partei] = zaehler.get(partei, 0) + 1
        if zaehler:
            return max(zaehler, key=lambda k: zaehler[k])
        return None
    return None


def parse_kiosk_person(html_text: str, page_url: str) -> dict:
    """ALLRIS-Publickiosk-Personenseite (KP020?KPLFDNR=...) -> Foto + Kontakt.

    OParl selbst traegt weder Foto noch Kontakt; die Kiosk-Seite
    (person['detail_url']) aber schon. Liefert {foto_url, email, telefon, mobil}
    (nur belegte Felder != None; apply_enrichment setzt ohnehin nur nicht-leere).

    Foto: <img class="kpfoto"> haengt an einer Wicket-Resource-URL
    ('kp020?<pageId>--adressPanel-picture&KPLFDNR=...'), die NUR in der Session
    gilt, die die Seite gerendert hat -> Seite und Bild muessen ueber dieselbe
    requests.Session laufen. Personen ohne Portrait haben kein kpfoto-Tag.

    Kontakt: <dl class="personDetails"> mit dt=Label / dd=Wert (leere Zeilen sind
    hidden wicket-placeholder). Labels variieren ("Tel. ö mobil", "E-Mail", ...)
    -> Klassifikation ueber Schluesselwoerter; "mobil" gewinnt vor "tel".

    Partei: aus der Mitgliedschaftstabelle, Spalte "Herkunft" (s. _partei_aus_tabelle).
    Reine Funktion (netzfrei, unit-getestet)."""
    from bs4 import BeautifulSoup
    from urllib.parse import urljoin
    soup = BeautifulSoup(html_text, "html.parser")
    out = {"foto_url": None, "email": None, "telefon": None, "mobil": None,
           "partei": _partei_aus_tabelle(soup)}
    img = soup.find("img", class_="kpfoto")
    src = (img.get("src") or "").strip() if img else ""
    if src:
        out["foto_url"] = urljoin(page_url, src)
    for dl in soup.find_all("dl", class_="personDetails"):
        dt, dd = dl.find("dt"), dl.find("dd")
        if dt is None or dd is None:
            continue
        label = dt.get_text(" ", strip=True).lower()
        wert = dd.get_text(" ", strip=True)
        mail_link = dd.find("a", href=lambda h: h and h.startswith("mailto:"))
        if mail_link and not out["email"]:
            out["email"] = mail_link["href"][7:].strip() or None
            continue
        if not label or not wert:
            continue
        if "mail" in label:
            out["email"] = out["email"] or wert
        elif "mobil" in label:
            out["mobil"] = out["mobil"] or wert
        elif "tel" in label:
            out["telefon"] = out["telefon"] or wert
    return out


def parse_kiosk_foto(html_text: str, page_url: str):
    """Nur die Foto-URL der Kiosk-Seite (s. parse_kiosk_person)."""
    return parse_kiosk_person(html_text, page_url)["foto_url"]


# ---------------------------------------------------------------------------
# Autorschaft ("eingebracht"): Personen-Autorschaft existiert strukturell nicht
# (0/20 Vorlagen mit originatorPerson) -> Urheber-Organisation (underDirectionOf)
# + Titel-Parsing ("Antrag der/des ..."). Reine Funktion (netzfrei, unit-getestet).
# ---------------------------------------------------------------------------
_ANTRAG_RE = re.compile(
    r"(?:Änderungs|Ergänzungs|Dringlichkeits|Zusatz|Interfraktioneller\s+|"
    r"Gemeinsamer\s+|Gemeinsame\s+)?[Aa]ntrag\s+(?:der|des|von|vom)\s+([^;(|]+)")


def _urheber_typ_from_text(text: str) -> str:
    t = (text or "").lower()
    if "fraktion" in t or "gruppe" in t:
        return "fraktion"
    if "ratsherr" in t or "ratsfrau" in t or "ratsmitglied" in t or "ratsmann" in t:
        return "person"
    return "fraktion"   # Anträge kommen ganz überwiegend von Fraktionen


def paper_urheber(paper: dict, orgmap: dict = None) -> list:
    """OParl-Paper -> Urheber-Zeilen (store.replace_vorlage_urheber-kompatibel).

    Aus underDirectionOf (Urheber-Organisation) UND dem Titel ("Antrag der/des ...").
    person_id bleibt None (keine strukturelle Personen-Autorschaft); die Zuordnung
    zu konkreten Personen macht der Profil-Build ueber die Fraktions-Mitgliedschaft.
    """
    orgmap = orgmap or {}
    out = []
    for org in paper.get("underDirectionOf") or []:
        name = orgmap.get(org)
        out.append({"urheber_typ": "fraktion" if _is_fraktion(name) else "amt",
                    "organization_id": _org_source_id(org), "person_id": None,
                    "quelle": "underDirectionOf", "roh_text": name or org})
    m = _ANTRAG_RE.search(paper.get("name") or "")
    if m:
        phrase = m.group(1).strip().rstrip(" .,-")
        out.append({"urheber_typ": _urheber_typ_from_text(phrase),
                    "organization_id": None, "person_id": None,
                    "quelle": "titel", "roh_text": phrase})
    return out


# ---------------------------------------------------------------------------
# Netz-/Pagination-Schicht
# ---------------------------------------------------------------------------
def _get_json(session, url):
    last = None
    for attempt in range(3):
        try:
            r = session.get(url, timeout=45)
            r.raise_for_status()
            return r.json()
        except zeitbudget.ZeitbudgetErreicht:
            raise   # Frist der Kommune um: kein Netzfehler, nicht wiederholen
        except Exception as ex:  # transiente Fehler / Gate -> kurz warten, retry
            last = ex
            time.sleep(1.0 * (attempt + 1))
    raise last


def _list_since(session, list_url, date_key, since_iso, cap_pages=None,
                cfg: dict = None, vollstaendig=None):
    """Jüngste Objekte einer OParl-Liste ab since_iso.

    OParl-Listen sind aufsteigend (älteste zuerst) -> von der LETZTEN Seite
    rückwärts blättern, Objekte mit <date_key> >= since sammeln, abbrechen sobald
    eine ganze Seite älter ist. Undatierte (alte) Objekte werden übersprungen.

    `cap_pages` ist die Notbremse gegen eine kaputte Gegenstelle (Default
    MAX_LIST_PAGES). Greift sie, WARNT die Funktion. Still abzubrechen wäre
    die gefährlichere Variante: ein gekapptes Listing sieht aus wie ein
    vollständiges.

    `vollstaendig` (Default VOLLSCAN) schaltet in den Archiv-Modus: kein
    Frühabbruch, kein Seiten-Deckel — jede Seite wird gelesen. Beides zugleich,
    damit ein Backfill nicht an einem vergessenen zweiten Schalter still kappt."""
    cfg = _pflicht(cfg)
    voll = VOLLSCAN if vollstaendig is None else vollstaendig
    cap = (MAX_LIST_PAGES if cap_pages is None else cap_pages)
    first = _get_json(session, _page_url(cfg, list_url, 1))
    total = int((first.get("pagination") or {}).get("totalPages", 1) or 1)
    out = []
    for i, page in enumerate(range(total, 0, -1)):
        if page == 1:
            data = first.get("data", [])
        else:
            time.sleep(REQUEST_PAUSE)
            data = _get_json(session, _page_url(cfg, list_url, page)).get("data", [])
        dated = [_iso_day(x.get(date_key)) for x in data if x.get(date_key)]
        out.extend(x for x in data if (_iso_day(x.get(date_key)) or "0000") >= since_iso)
        if voll:
            continue
        if dated and max(dated) < since_iso:
            break
        if i + 1 >= cap and page > 1:
            print(f"[oparl] WARN Seiten-Deckel {cap} erreicht bei {list_url} "
                  f"(Seite {page} von {total}) — Fenster ab {since_iso} ist "
                  f"womöglich unvollständig. OPARL_MAX_PAGES erhöhen oder "
                  f"OPARL_VOLLSCAN=1 setzen.", flush=True)
            break
    return out


def org_name_map(session, cap_pages=12, cfg: dict = None) -> dict:
    """id -> Name aller Organisationen (Gremien/Fraktionen) für die Beratungsfolge."""
    return org_maps(session, cap_pages, cfg)[0]


def org_maps(session, cap_pages=12, cfg: dict = None):
    """(id -> Name, Menge der ids mit `organizationType` Fraktion)."""
    cfg = _pflicht(cfg)
    url = _list_endpoint(cfg, "organizations")
    out, fraktionen = {}, set()
    first = _get_json(session, _page_url(cfg, url, 1))
    total = int((first.get("pagination") or {}).get("totalPages", 1) or 1)
    for page in range(1, min(total, cap_pages) + 1):
        if page == 1:
            data = first.get("data", [])
        else:
            time.sleep(REQUEST_PAUSE)
            data = _get_json(session, _page_url(cfg, url, page)).get("data", [])
        for o in data:
            if o.get("id"):
                out[o["id"]] = o.get("name")
                if (o.get("organizationType") or "").strip().lower() == "fraktion":
                    fraktionen.add(o["id"])
    return out, fraktionen


def list_papers_since(session, since: date, orgmap: dict = None, cfg: dict = None,
                      termine: dict = None, vollstaendig=None, ergebnisse: dict = None):
    """Vorlagen-Records ab `since` (Freigabedatum) via OParl-papers.

    Jeder Record traegt zusaetzlich `urheber` (paper_urheber) fuer die
    Autorschafts-Ableitung; der Schluessel wird von store.COLUMNS ignoriert.
    `termine` (s. termin_map_since) fuellt die Sitzungstermine der
    Beratungsfolge, `ergebnisse` (s. ergebnis_map) die Ergebnis-Labels —
    beides, soweit die Quelle sie schon kennt."""
    cfg = _pflicht(cfg)
    raws = _list_since(session, _list_endpoint(cfg, "papers"), "date", since.isoformat(),
                       cfg=cfg, vollstaendig=vollstaendig)
    out = []
    for p in raws:
        rec = paper_to_record(p, orgmap, cfg=cfg, termine=termine, ergebnisse=ergebnisse)
        rec["urheber"] = paper_urheber(p, orgmap)
        out.append(rec)
    return out


def rohe_meetings_since(session, since: date, cfg: dict = None, vollstaendig=None) -> list:
    """Roh-Meetings ab `since` (Sitzungstermin), ungefiltert und unnormalisiert.

    Netz-Shell. Bewusst eigenständig, weil der Nachtlauf aus EINEM Abruf ZWEI
    Karten baut (`termin_map` über die consultation-Referenz und
    `beratungstermine.termine_aus_meetings` über die TOP-Namen). Zweimal zu
    holen kostete eine große Stadt rund 25 Seiten extra.

    Das Fenster muss WEITER zurückreichen als das Vorlagen-Fenster: eine frisch
    freigegebene Vorlage nennt in ihrer Beratungsfolge auch Stationen, die schon
    stattgefunden haben."""
    cfg = _pflicht(cfg)
    return _list_since(session, _list_endpoint(cfg, "meetings"), "start",
                       since.isoformat(), cfg=cfg, vollstaendig=vollstaendig)


def termin_map_since(session, since: date, cfg: dict = None, vollstaendig=None) -> dict:
    """Termin-Karte (s. `termin_map`) aus dem Meetings-Fenster ab `since`."""
    return termin_map(rohe_meetings_since(session, since, cfg=cfg,
                                          vollstaendig=vollstaendig))


def list_meetings_since(session, since: date, orgmap: dict = None, cfg: dict = None,
                        vollstaendig=None):
    """Sitzungen ab `since` (Sitzungstermin) via OParl-meetings (inkl. Protokolle)."""
    cfg = _pflicht(cfg)
    raws = _list_since(session, _list_endpoint(cfg, "meetings"), "start", since.isoformat(),
                       cfg=cfg, vollstaendig=vollstaendig)
    return [meeting_to_sitzung(m, orgmap, cfg=cfg) for m in raws]


def _im_fenster(sitzungen, von_iso: str, bis_iso: str) -> list:
    """Sitzungen mit Termin in [von_iso, bis_iso] — beide Grenzen inklusive.

    Undatierte Sitzungen fallen RAUS: der Kalender-Job baut daraus eine
    Vorschau auf die nächsten Wochen, und ein Termin ohne Datum lässt sich
    weder einordnen noch anzeigen. Reine Filterlogik der Netz-Shell
    list_meetings_kuenftig, damit das Fenster testbar bleibt."""
    out = []
    for s in sitzungen or ():
        d = (s or {}).get("sitzungsdatum")
        if d and von_iso <= d[:10] <= bis_iso:
            out.append(s)
    return out


def list_meetings_kuenftig(session, von: date, bis: date, orgmap: dict = None,
                           cfg: dict = None):
    """Künftige Sitzungen im Fenster [von, bis] — samt Roh-Meeting als `_meeting`.

    Der Kalender-Job braucht mehr als der Vorlagen-Lauf: er will die
    Tagesordnung, und die steckt im Roh-JSON (`agendaItem`). Deshalb hängt
    diese Shell das Meeting unverändert an — `list_tops` nimmt beides an.

    Netz-Shell (nicht unit-getestet); das Fenster steckt rein in `_im_fenster`."""
    cfg = _pflicht(cfg)
    raws = _list_since(session, _list_endpoint(cfg, "meetings"), "start",
                       von.isoformat(), cfg=cfg)
    out = []
    for m in raws:
        if m.get("deleted"):
            continue
        s = meeting_to_sitzung(m, orgmap, cfg=cfg)
        s["_meeting"] = m
        out.append(s)
    return _im_fenster(out, von.isoformat(), bis.isoformat())


def loese_consultations(session, tops: list, cfg: dict = None, deckel: int = 60) -> dict:
    """Auflösungs-Map für die TOPs, deren Vorlage nur als consultation-URL dranhängt.

    **Warum überhaupt nötig:** Im RIM-Dialekt trägt ein
    agendaItem seine Vorlage nur als `consultation`-URL — ein String, kein
    eingebettetes Objekt. `list_tops` gibt diese URL als `_consultation`
    zurück, kann sie aber nicht auflösen (rein, netzfrei). Ohne diesen Schritt
    bliebe im RIM-Dialekt STRUKTURELL jeder Tagesordnungspunkt unverknüpft:
    der Betreff-Rückfall ist dort bewusst aus, und eine Vorlagennummer steht am
    TOP nicht.

    Kostet einen Request je unaufgelöstem TOP. `deckel` begrenzt das je Sitzung;
    was darüber liegt, bleibt unverknüpft statt den Lauf zu sprengen.
    Netz-Shell (nicht unit-getestet); die Map selbst baut `build_vorlage_map`.
    """
    cfg = _pflicht(cfg)
    urls = []
    for t in tops or ():
        u = t.get("_consultation")
        if u and not t.get("vorlage_source_id") and u not in urls:
            urls.append(u)
    cons = []
    for u in urls[:deckel]:
        try:
            c = _get_json(session, u)
        except Exception as ex:  # noqa: BLE001 — eine tote Referenz kippt nicht die Sitzung
            print(f"[oparl] consultation {u} nicht ladbar: {ex!r}", flush=True)
            continue
        if isinstance(c, dict):
            cons.append(c)
        time.sleep(REQUEST_PAUSE)
    return build_vorlage_map(consultations=cons, cfg=cfg)


def list_persons(session, orgmap: dict = None, cap_pages=40, cfg: dict = None,
                 fraktionen=None):
    """Alle Personen des Body via OParl (persons-Liste liegt UNTER dem Body,
    nicht /oparl/persons; ohne page&size -> HTTP 400).

    Rückgabe: Liste von person_to_records-Ergebnissen (person-Record inkl.
    raw_json + datierte mitgliedschaften). Netz-Shell (nicht unit-getestet); der
    reine Mapper person_to_records ist es."""
    import json
    cfg = _pflicht(cfg)
    url = _list_endpoint(cfg, "persons")
    out = []
    first = _get_json(session, _page_url(cfg, url, 1))
    total = int((first.get("pagination") or {}).get("totalPages", 1) or 1)
    for page in range(1, min(total, cap_pages) + 1):
        if page == 1:
            data = first.get("data", [])
        else:
            time.sleep(REQUEST_PAUSE)
            data = _get_json(session, _page_url(cfg, url, page)).get("data", [])
        for person in data:
            if person.get("deleted"):
                continue
            rec = person_to_records(person, orgmap, cfg=cfg, fraktionen=fraktionen)
            rec["person"]["raw_json"] = json.dumps(person, ensure_ascii=False)
            out.append(rec)
    return out


def get_meeting(session, silfdnr, orgmap: dict = None, cfg: dict = None):
    """Einzelne Sitzung per source_id nachladen (für die pending-Worklist).

    Protokolle erscheinen oft Monate nach der Sitzung — dann ist der Meeting-Termin
    längst aus dem list_meetings_since-Fenster. Diese Direktabfrage pollt eine
    bekannte Sitzung gezielt nach, bis ihr Protokoll auftaucht. Rückgabe:
    Sitzung-dict (wie meeting_to_sitzung) oder None, falls nicht (mehr) abrufbar.
    (cc-eGov: source_id=SILFDNR; RIM: source_id=OParl-id-Tail — beide sind der
    Meeting-Pfad-Schlüssel des jeweiligen Hosts.)"""
    cfg = _pflicht(cfg)
    try:
        m = _get_json(session, f"{cfg['meeting_detail']}{silfdnr}")
    except Exception:
        return None
    if not m or m.get("deleted"):
        return None
    return meeting_to_sitzung(m, orgmap, cfg=cfg)


def harvest_paper(session, s3, rec, save_local=False, cfg: dict = None):
    """Lädt die Dokumente eines OParl-Vorlagen-Records nach GCS (Ordner-pro-Vorlage).

    Idempotent über die GCS-Objekt-Existenz (gleicher Key wie der Alt-Scraper:
    <slug>/vorlagen/<sanitierte-Vorlagennummer>/<NN>_<rolle>.pdf). Rückgabe im
    selben Format wie adapter_session.fetch (pdf_*-Felder auf die Vorlage,
    res['dokumente'] mit S3-Keys)."""
    import hashlib
    import os
    import s3util
    from scrape_vorlagen import sanitize
    cfg = _pflicht(cfg)
    slug = cfg["slug"]
    stem = sanitize(rec.get("vorlagennummer") or rec["source_id"])
    res = {"ok": False, "skipped": False, "error": None, "vorlagennummer": rec.get("vorlagennummer"),
           "pdf_dateiname": None, "pdf_url": None, "pdf_doc_id": None, "dokument_label": None,
           "s3_key": None, "s3_url": None, "dokumente": [], "beratungen": rec.get("beratungen", [])}
    docs = rec.get("dokumente") or []
    if not docs:
        res["error"] = "keine Dokumente am OParl-Paper"
        return res
    try:
        stored, any_new = [], False
        for doc in docs:
            key = s3util.doc_key(slug, stem, doc["reihenfolge"], doc["rolle"], doc.get("label"))
            entry = {"reihenfolge": doc["reihenfolge"], "rolle": doc["rolle"], "label": doc.get("label"),
                     "quelle_doc_id": doc.get("quelle_doc_id"), "pdf_url": doc.get("pdf_url"),
                     "s3_key": key, "s3_url": s3util.s3_uri(key), "bytes": doc.get("bytes"), "sha256": None}
            existing = s3util.object_exists(s3, key)
            if existing and existing > 0:
                entry["bytes"] = existing
            else:
                time.sleep(REQUEST_PAUSE)
                rp = session.get(doc["pdf_url"], timeout=120)
                rp.raise_for_status()
                if not rp.content.startswith(b"%PDF"):
                    if doc["rolle"] == "vorlage":
                        res["error"] = f"kein PDF (ctype={rp.headers.get('content-type')})"
                        return res
                    continue
                s3util.put_pdf_bytes(s3, key, rp.content, metadata={
                    "vorlagennummer": rec.get("vorlagennummer") or "", "slug": slug,
                    "quelle": cfg["quelle"], "rolle": doc["rolle"]})
                entry["bytes"] = len(rp.content)
                entry["sha256"] = hashlib.sha256(rp.content).hexdigest()
                any_new = True
                if save_local:
                    d = os.path.join(os.path.dirname(os.path.abspath(__file__)), "pdfs")
                    os.makedirs(d, exist_ok=True)
                    with open(os.path.join(d, f"{slug}_{stem}_{doc['reihenfolge']:02d}.pdf"), "wb") as fh:
                        fh.write(rp.content)
            stored.append(entry)
        main = next((e for e in stored if e["rolle"] == "vorlage"), stored[0])
        res.update({"dokumente": stored, "ok": True, "skipped": not any_new,
                    "pdf_dateiname": f"{stem}/{os.path.basename(main['s3_key'])}",
                    "pdf_url": main["pdf_url"], "pdf_doc_id": main["quelle_doc_id"],
                    "dokument_label": main["label"], "s3_key": main["s3_key"], "s3_url": main["s3_url"]})
        return res
    except Exception as ex:
        res["error"] = repr(ex)
        return res

