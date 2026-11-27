#!/usr/bin/env python3
"""Beratungsfolge offener Vorlagen an der Quelle nachlesen (Cloud-Run-Job).

**Warum es diesen Lauf gibt.** Der Stundenlauf liest die Beratungsfolge einer
Vorlage genau einmal, beim Ersterfassen; danach entscheidet die Existenz des
Vorlagen-PDFs, dass es nichts zu tun gibt (`scrape_incremental`, Dedup über
`object_exists`). Der Nachtlauf `beratungstermine` füllt nur LEERE Termine und
Ergebnisse aus abgeleiteten Karten. Was das RIS danach an der Vorlage selbst
ändert, kam deshalb nie an: eine neu angesetzte Station, ein verschobener
Termin, das Ergebnis des Ausschusses. Gemessen am 14.10.2026: von 4.778 offenen
Vorlagen der letzten sechs Monate trugen 86 einen künftigen Termin.
"""
import os
import re
import time
from datetime import date, timedelta

import s3index
import s3util

_FELDER = ("gremium", "sitzungsdatum", "status", "beschluss", "oeffentlich")


def _leer(wert) -> bool:
    return wert is None or (isinstance(wert, str) and not wert.strip())


def _norm(station: dict) -> dict:
    """Beide Seiten auf dieselbe Form: `""` heißt dasselbe wie `None`."""
    out = dict(station)
    for feld in _FELDER:
        wert = out.get(feld)
        out[feld] = None if _leer(wert) else wert
    if out["sitzungsdatum"]:
        out["sitzungsdatum"] = str(out["sitzungsdatum"])[:10]
    return out


def verschmelze(alt, neu, *, heute: str):
    """Frisch gelesene Folge `neu` mit der gespeicherten `alt` verschmelzen.

    Rückgabe `(liste, geaendert)`. Die Quelle bestimmt Stationen und
    Reihenfolge und gewinnt bei jedem gefüllten Wert; ein leerer Wert der
    Quelle ersetzt nie einen gefüllten der zugeordneten alten Station.
    """
    alt = [_norm(s) for s in (alt or [])]
    neu = [_norm(s) for s in (neu or [])]
    if not neu:
        return alt, False
    paare = _zuordnen(alt, neu)
    # Je Ergebnis-Station die alte, aus der sie hervorging (oder None).
    liste, herkunft = [], []
    for j, frisch in enumerate(neu):
        i = paare.get(j)
        if i is None:
            liste.append(frisch)
            herkunft.append(None)
            continue
        station = dict(alt[i])
        for feld, wert in frisch.items():
            if not _leer(wert) or feld not in station:
                station[feld] = wert
        liste.append(station)
        herkunft.append(i)
    # Alte Stationen ohne Gegenstück: ein Beleg (vergangen oder mit Ergebnis)
    # bleibt, hinter seinem alten Vorgänger; ein Plan, den die Quelle
    # gestrichen hat, fällt.
    for i, station in enumerate(alt):
        if i in herkunft or not _belegt(station, heute):
            continue
        pos = 0
        for k in range(i - 1, -1, -1):
            if k in herkunft:
                pos = herkunft.index(k) + 1
                break
        liste.insert(pos, station)
        herkunft.insert(pos, i)
    return liste, liste != alt


def _belegt(station: dict, heute: str) -> bool:
    datum = station.get("sitzungsdatum")
    return bool(station.get("beschluss")) or bool(datum and datum < heute)


def _zuordnen(alt, neu) -> dict:
    """{index in neu: index in alt}, jede Station höchstens einmal.

    Drei Stufen, die engste zuerst: dieselbe OParl-consultation; dasselbe
    Gremium am selben Tag; dasselbe Gremium, wenn eine Seite noch kein Datum
    trägt, in Listenreihenfolge. Zwei VERSCHIEDENE Termine desselben Gremiums
    sind zwei Sitzungen (vertagt, dann entschieden) und werden nie gepaart.
    """
    import beratungstermine as BT
    gk_alt = [BT.gremium_key(s["gremium"]) for s in alt]
    gk_neu = [BT.gremium_key(s["gremium"]) for s in neu]
    frei = list(range(len(alt)))
    paare = {}

    def stufe(passt):
        for j in range(len(neu)):
            if j in paare:
                continue
            for i in frei:
                if passt(i, j):
                    paare[j] = i
                    frei.remove(i)
                    break

    stufe(lambda i, j: bool(neu[j].get("_consultation"))
          and alt[i].get("_consultation") == neu[j]["_consultation"])
    def andere_consultation(i, j):
        a, n = alt[i].get("_consultation"), neu[j].get("_consultation")
        return bool(a and n and a != n)

    stufe(lambda i, j: gk_alt[i] == gk_neu[j] and not andere_consultation(i, j)
          and neu[j]["sitzungsdatum"]
          and alt[i]["sitzungsdatum"] == neu[j]["sitzungsdatum"])
    stufe(lambda i, j: gk_alt[i] == gk_neu[j] and not andere_consultation(i, j)
          and not (alt[i]["sitzungsdatum"] and neu[j]["sitzungsdatum"]))
    return paare


# ---------------------------------------------------------------------------
# Auswahl: was die Quelle noch ändern kann
# ---------------------------------------------------------------------------
# Ein Ergebnis, nach dem die Vorlage wiederkommt. "(offen)" schreibt
# manches ALLRIS classic an eine noch nicht beratene Station.

_WIEDER = re.compile(r"vertag|zur(?:ü|ue)ckgestellt|abgesetzt|verwiesen|\(offen\)", re.I)

# Eine Station, deren Sitzung in so vielen Tagen ist, wird vor dem Altbestand
# nachgelesen: kurz vorher setzt das RIS Tagesordnung und Termin.
DRINGLICH_TAGE = 7


def ist_offen(rec: dict, heute: str) -> bool:
    """Kann die Quelle an dieser Beratungsfolge noch etwas ändern?

    Offen ist eine leere Folge (Stationen kommen oft erst mit der ersten
    Sitzung), eine Station ohne Termin, mit künftigem Termin oder ohne
    Ergebnis, und eine Folge, deren letzte Station vertagt oder verwiesen ist.
    """
    folge = rec.get("beratungen") or []
    if not folge:
        return True
    for s in folge:
        datum = s.get("sitzungsdatum")
        if not datum or str(datum)[:10] >= heute or _leer(s.get("beschluss")):
            return True
    return bool(_WIEDER.search(str(folge[-1].get("beschluss") or "")))


def _bezugsdatum(rec: dict):
    """Freigabe, sonst der jüngste Termin der Folge (für das Fenster)."""
    if rec.get("freigabedatum"):
        return str(rec["freigabedatum"])[:10]
    daten = [str(s["sitzungsdatum"])[:10] for s in rec.get("beratungen") or []
             if s.get("sitzungsdatum")]
    return max(daten) if daten else None


def _dringlich(rec: dict, heute: str, bis: str) -> bool:
    return any(s.get("sitzungsdatum") and heute <= str(s["sitzungsdatum"])[:10] <= bis
               for s in rec.get("beratungen") or [])


def kandidaten(records, stand, *, heute: str, fenster_tage: int,
               deckel_je_slug: int, familie_von) -> list:
    """Die Vorlagen, die dieser Lauf nachliest, je Slug gedeckelt.

    Reihenfolge je Slug: zuerst dringlich (nie geprüft oder Sitzung in den
    nächsten `DRINGLICH_TAGE`), dann die am längsten nicht geprüfte. So kommt
    unter dem Deckel jede offene Vorlage reihum dran, und die übermorgen
    beratene wartet nicht hinter dem Altbestand.
    """
    geprueft = (stand or {}).get("geprueft") or {}
    ab = (date.fromisoformat(heute) - timedelta(days=fenster_tage)).isoformat()
    bis = (date.fromisoformat(heute) + timedelta(days=DRINGLICH_TAGE)).isoformat()
    je_slug = {}
    for r in records:
        if not familie_von(_slug(r)):
            continue
        bezug = _bezugsdatum(r)
        if not bezug or bezug < ab or not ist_offen(r, heute):
            continue
        je_slug.setdefault(_slug(r), []).append(r)
    out = []
    for slug in sorted(je_slug):
        def rang(r):
            zuletzt = geprueft.get(_rid(r)) or ""
            dringlich = not zuletzt or _dringlich(r, heute, bis)
            return (0 if dringlich else 1, zuletzt)
        # Bei gleichem Rang die jüngere Freigabe zuerst (stabile Sortierung).
        reihe = sorted(je_slug[slug], key=lambda r: (_bezugsdatum(r), _rid(r)), reverse=True)
        deckel = deckel_je_slug(slug) if callable(deckel_je_slug) else deckel_je_slug
        out += sorted(reihe, key=rang)[:deckel]
    return out


def _slug(rec: dict):
    """Ältere Sidecars tragen kein `slug`; der Ordner im Key sagt es."""
    return rec.get("slug") or (rec.get("_meta_key") or "").split("/")[0] or None


def _rid(rec: dict) -> str:
    return rec.get("id") or f"{_slug(rec)}:{rec.get('source_id')}"


# ---------------------------------------------------------------------------
# Leer-Signal und Erfolgsmaß
# ---------------------------------------------------------------------------
# Unter so vielen Abrufen je Kommune sagt eine Quote nichts.
LEER_MINDEST = int(os.environ.get("BERATUNG_NACHLESEN_LEER_MINDEST", "10"))


def lauf_gesund(stats: dict) -> bool:
    """Hat der Lauf die Quelle wirklich gelesen, oder nur nichts geworfen?

    Der typische Defekt ist Status 200 ohne Stationen: umgebautes Markup,
    Gate-Seite. Gemessen wird deshalb, ob
    Vorlagen, die eine Beratungsfolge HATTEN, sie an der Quelle noch haben,
    nicht ob der Lauf etwas geändert hat (ein gesunder Lauf ändert oft
    nichts). Unter `LEER_MINDEST` Abrufen schweigt die Quote, ein Gate nicht.
    Gesperrte Portale stehen gar nicht im Befund (`portal_sperre`).
    """
    befund = stats.get("befund") or {}
    offen = (stats.get("kandidaten") or 0) - (stats.get("kandidaten_gesperrt") or 0)
    if offen > 0 and not any(e.get("abgerufen") for e in befund.values()):
        return False
    for e in befund.values():
        if e.get("gate"):
            return False
        abgerufen = e.get("abgerufen") or 0
        if abgerufen < LEER_MINDEST:
            continue
        if (e.get("fehler") or 0) * 2 >= abgerufen:
            return False
        if abgerufen - (e.get("fehler") or 0) >= LEER_MINDEST and not e.get("mit_stationen"):
            return False
        vorher = e.get("gefuellt_vorher") or 0
        if vorher >= LEER_MINDEST and (e.get("leer_bei_gefuellt") or 0) * 2 >= vorher:
            return False
    return True


def kennzahlen(records, *, heute: str, fenster_tage: int) -> dict:
    """Je Kommune: Vorlagen im Fenster, davon offen, mit künftigem Termin,
    mit einer Station ohne Datum. Das Erfolgsmaß des Laufs, vorher/nachher."""
    ab = (date.fromisoformat(heute) - timedelta(days=fenster_tage)).isoformat()
    out = {}
    for r in records:
        bezug = _bezugsdatum(r)
        if not bezug or bezug < ab:
            continue
        k = out.setdefault(_slug(r), {"vorlagen": 0, "offen": 0,
                                           "mit_kuenftigem_termin": 0, "ohne_datum": 0})
        folge = r.get("beratungen") or []
        k["vorlagen"] += 1
        k["offen"] += ist_offen(r, heute)
        k["mit_kuenftigem_termin"] += any(
            s.get("sitzungsdatum") and str(s["sitzungsdatum"])[:10] >= heute for s in folge)
        k["ohne_datum"] += any(not s.get("sitzungsdatum") for s in folge)
    return out


# ---------------------------------------------------------------------------
# Lauf: auswählen, abrufen, verschmelzen, schreiben
# ---------------------------------------------------------------------------
STAND_KEY = "data/beratung-nachlesen.json"
SCHREIB_WORKER = 8
LAEUFE_BEHALTEN = 30


def _befund(kand, ergebnis) -> dict:
    """Je Slug, was der Abruf gesehen hat (Grundlage für `lauf_gesund`)."""
    frisch, fehler = ergebnis["frisch"], ergebnis["fehler"]
    befund = {}
    for r in kand:
        slug, rid = _slug(r), _rid(r)
        if slug in ergebnis["gesperrt"]:
            continue
        e = befund.setdefault(slug, {"abgerufen": 0, "fehler": 0, "mit_stationen": 0,
                                     "gefuellt_vorher": 0, "leer_bei_gefuellt": 0,
                                     "gate": slug in ergebnis["gate"]})
        if rid in fehler:
            e["abgerufen"] += 1
            e["fehler"] += 1
        elif rid in frisch:
            e["abgerufen"] += 1
            e["mit_stationen"] += bool(frisch[rid])
            if r.get("beratungen"):
                e["gefuellt_vorher"] += 1
                e["leer_bei_gefuellt"] += not frisch[rid]
    return befund


def _schreibe_sidecar(s3, key, neu, heute):
    """Verschmelzen auf dem FRISCHEN Sidecar (CAS): zwischen dem Lesen am
    Laufanfang und hier liegt der ganze Abruf, und ein unbedingter Write machte
    die Änderung eines anderen Schreibers spurlos rückgängig."""
    def mutator(alt):
        if not alt:
            return None                      # Sidecar weg: nichts neu anlegen
        liste, geaendert = verschmelze(alt.get("beratungen"), neu, heute=heute)
        if not geaendert:
            return None
        alt["beratungen"] = liste
        return alt
    return s3util.cas_update(s3, key, mutator)


def _index_abweichungen(s3, kand) -> dict:
    """Kandidaten, deren Index-Eintrag nicht dem Sidecar entspricht.

    Sidecar und Index werden nacheinander geschrieben. Scheitert der Index-Patch
    (Abbruch, Task-Timeout), trägt das Sidecar den neuen Stand schon, und der
    nächste Lauf sähe „unverändert": der Explorer bliebe dauerhaft alt. Der
    Stand rückt in dem Fall nicht vor, die Vorlagen kommen also wieder dran,
    und hier wird nachgezogen, was dem Index fehlt.
    """
    index = {e.get("id"): e.get("beratungen") or [] for e in s3index.load_index(s3)}
    out = {}
    for r in kand:
        rid = _rid(r)
        if r.get("beratungen") and rid in index \
                and index[rid] != s3index._beratungen_for_index(r):
            out[rid] = r.get("beratungen") or []
    return out


def _stand_fortschreiben(s3, gelesen, lauf, heute, fenster_tage):
    ab = (date.fromisoformat(heute) - timedelta(days=fenster_tage)).isoformat()

    def mutator(alt):
        stand = alt if isinstance(alt, dict) else {}
        geprueft = {k: v for k, v in (stand.get("geprueft") or {}).items() if v >= ab}
        geprueft.update({rid: heute for rid in gelesen})
        laeufe = (list(stand.get("laeufe") or []) + [lauf])[-LAEUFE_BEHALTEN:]
        return {"v": 1, "stand": lauf["stand"], "geprueft": geprueft, "laeufe": laeufe}
    s3util.cas_update(s3, STAND_KEY, mutator, default={})


def run(s3, *, abrufen, familie_von, heute=None, slugs=None, deckel,
        fenster_tage: int, dry_run=False) -> dict:
    """Ein Lauf. `abrufen(kandidaten)` liest die Quelle und gibt
    `{"frisch": {rid: beratungen}, "fehler": {rid: grund}, "gate": {slug},
    "gesperrt": {slug}}` zurück; injiziert, damit der Lauf ohne Netz testbar
    ist (Standard: `abrufen_pool`).

    Reihenfolge mit Absicht: der Index wird erst nach der langen Abrufphase
    gepatcht, ein Write je Lauf.
    """
    from datetime import datetime, timezone
    from scrape_stammdaten import ALL_SLUGS

    heute = heute or date.today().isoformat()
    slugs = sorted(slugs or [s for s in ALL_SLUGS if familie_von(s)])
    records = s3index.load_records_from_gcs(s3, slugs)
    stand = s3util.get_json(s3, STAND_KEY, default={}) or {}
    vorher = kennzahlen(records, heute=heute, fenster_tage=fenster_tage)

    kand = kandidaten(records, stand, heute=heute, fenster_tage=fenster_tage,
                      deckel_je_slug=deckel, familie_von=familie_von)
    ergebnis = abrufen(kand)
    befund = _befund(kand, ergebnis)

    fixes, diffs, schreiben = {}, [], []
    for r in kand:
        rid = _rid(r)
        neu = ergebnis["frisch"].get(rid)
        if not neu:
            continue
        liste, geaendert = verschmelze(r.get("beratungen"), neu, heute=heute)
        if not geaendert:
            continue
        if dry_run:
            fixes[rid] = liste
            diffs.append((rid, r.get("beratungen") or [], liste))
        else:
            schreiben.append((rid, r["_meta_key"], neu))
    # Je Sidecar ein GET und ein PUT; parallel, sonst fräßen ein paar tausend
    # Writes den Rest bis zum Task-Timeout.
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=SCHREIB_WORKER) as ex:
        for (rid, _, _), geschrieben in zip(schreiben, ex.map(
                lambda j: _schreibe_sidecar(s3, j[1], j[2], heute), schreiben)):
            if geschrieben:
                fixes[rid] = geschrieben["beratungen"]

    if not dry_run:
        fixes = {**_index_abweichungen(s3, kand), **fixes}
    for r in records:
        if _rid(r) in fixes:
            r["beratungen"] = fixes[_rid(r)]
    nachher = kennzahlen(records, heute=heute, fenster_tage=fenster_tage)
    stats = {"kandidaten": len(kand),
             "kandidaten_gesperrt": sum(_slug(r) in ergebnis["gesperrt"] for r in kand),
             "abgerufen": len(ergebnis["frisch"]),
             "fehler": len(ergebnis["fehler"]), "geaendert": len(fixes),
             "gesperrt": sorted(ergebnis["gesperrt"]), "befund": befund,
             "kennzahlen_vorher": vorher, "kennzahlen_nachher": nachher, "index": 0,
             "diffs": diffs}
    stats["gesund"] = lauf_gesund(stats)
    if dry_run:
        return stats
    stats["index"] = s3index.patch_beratungen(s3, fixes)
    lauf = {"stand": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            **{k: stats[k] for k in ("kandidaten", "abgerufen", "fehler", "geaendert",
                                     "gesund", "kennzahlen_nachher")}}
    # Auch Fehler und Unbekannte rücken nach hinten: sonst stünde eine dauerhaft
    # kaputte Vorlage jede Nacht als „nie geprüft" vorn.
    angefragt = set(ergebnis["frisch"]) | set(ergebnis["fehler"]) | set(ergebnis.get("unbekannt", ()))
    _stand_fortschreiben(s3, angefragt, lauf, heute, fenster_tage)
    return stats


# ---------------------------------------------------------------------------
# Abruf: eine Lane je Host, seriell innerhalb, parallel über die Hosts
# ---------------------------------------------------------------------------
def _host(cfg: dict) -> str:
    from urllib.parse import urlsplit
    return urlsplit(cfg.get("base") or cfg.get("body") or "").hostname or "?"


def abrufen_pool(kand, *, leser, session_fabrik, workers: int, pause: float = 0.3,
                 frist: float = None, uhr=None, vermerken=None) -> dict:
    """Liest die Beratungsfolge der Kandidaten an der Quelle.

    Eine Lane je HOST, nicht je Slug: mehrere Portale teilen sich einen Server
    (etwa gremien.info), und der verträgt nur einen Abruf zur Zeit. Je Lane eine
    eigene Session (Gate-Zustand). Sperrt ein Portal, wird es vermerkt
    (`portal_sperre`) und nicht weiter angefragt. Verbietet die robots.txt einen
    Abruf, zählt er als Fehler, und die Kommune wird in diesem Lauf nicht weiter
    angefragt.
    Nach Ablauf der `frist` (Sekunden ab Start) beginnt keine Lane einen neuen
    Abruf mehr; was dann ungelesen ist, kommt im nächsten Lauf zuerst dran.

    `leser(slug)` gibt `(lies, cfg)` zurück, `lies(session, cfg, rec)` die
    frische Folge, `None`, wenn die Quelle die Vorlage nicht (mehr) führt,
    oder wirft.
    """
    import time
    from concurrent.futures import ThreadPoolExecutor
    import portal_sperre
    import robots_txt

    uhr = uhr or time.monotonic
    ende = uhr() + frist if frist else None
    lanes = {}
    for r in kand:
        lies, cfg = leser(_slug(r))
        lanes.setdefault(_host(cfg), []).append((r, lies, cfg))
    gesamt = {"frisch": {}, "fehler": {}, "unbekannt": set(), "gate": set(),
              "gesperrt": set()}

    def lane(eintraege):
        session = session_fabrik()
        out = {"frisch": {}, "fehler": {}, "unbekannt": set(), "gate": set(),
               "gesperrt": set()}
        verboten = set()
        for r, lies, cfg in eintraege:
            if _slug(r) in out["gesperrt"] or _slug(r) in verboten:
                continue
            if ende is not None and uhr() >= ende:
                break
            try:
                folge = lies(session, cfg, r)
                if folge is None:
                    out["unbekannt"].add(_rid(r))
                else:
                    out["frisch"][_rid(r)] = folge
            except Exception as ex:                              # noqa: BLE001
                if isinstance(ex, robots_txt.RobotsVerboten):
                    out["fehler"][_rid(r)] = repr(ex)[:200]
                    verboten.add(_slug(r))
                    continue
                if portal_sperre.ist_sperre(ex):
                    out["gesperrt"].add(_slug(r))
                    if vermerken:
                        vermerken(_slug(r), str(ex))
                    continue
                out["fehler"][_rid(r)] = repr(ex)[:200]
            if getattr(session, "_gate_blocked", None):
                # Jede weitere Anfrage träfe dieselbe Gate-Seite.
                out["gate"].add(_slug(r))
                break
            if pause:
                time.sleep(pause)
        return out

    with ThreadPoolExecutor(max_workers=max(1, workers)) as ex:
        for teil in ex.map(lane, lanes.values()):
            gesamt["frisch"].update(teil["frisch"])
            gesamt["fehler"].update(teil["fehler"])
            gesamt["unbekannt"] |= teil["unbekannt"]
            gesamt["gate"] |= teil["gate"]
            gesamt["gesperrt"] |= teil["gesperrt"]
    return gesamt


# ---------------------------------------------------------------------------
# Leser je RIS-Familie: dünne Schalen um die getesteten Parser, ohne PDFs
# ---------------------------------------------------------------------------
def _lies_session(session, cfg, rec):
    """SessionNet: die Beratungsfolge hat eine eigene Seite (vo0053). Eigener
    GET statt `adapter_session.parse_beratungen`: der schluckt jeden Fehler zu
    `[]`, und ein Ausfall sähe dann aus wie „keine Beratungsfolge"."""
    import adapter_session as A
    r = session.get(A.maske(cfg, "vo0053") + f"?__kvonr={rec['source_id']}",
                    timeout=A._timeout(cfg))
    r.raise_for_status()
    r.encoding = "utf-8"
    if "Fehlercode" in r.text and "smc-card" not in r.text:
        return None     # „Zum Öffnen des Vorgangs fehlt die Berechtigung" (200)
    return A.parse_beratungen_html(r.text)


def _lies_allris(session, cfg, rec):
    import adapter_allris as AL
    url = rec.get("detail_url") or (AL.maske(cfg, "vo020") + f"?VOLFDNR={rec['source_id']}")
    rd, err = AL._get(session, url)
    if rd is None:
        raise RuntimeError(err)         # auch „Zugriff verweigert" (200)
    detail = AL.parse_vorlage_detail(rd.text, cfg["base"])
    if not detail.get("vorlagennummer") and not detail.get("betreff"):
        return None     # keine Vorlagen-Seite (zurückgezogen)
    return detail["beratungen"]


def _lies_allrisnet(session, cfg, rec):
    import adapter_allrisnet as AN
    html_text = AN._seite(session, cfg, f"vo020?VOLFDNR={rec['source_id']}")
    detail = AN.parse_vorlage_detail(html_text, cfg["base"], cfg)
    if not detail["vorlagennummer"] and not detail["betreff"]:
        return None     # zurückgezogen: das Portal zeigt die Suchmaske (200)
    return detail["beratungen"]


def _lies_rubin(session, cfg, rec):
    import adapter_gremieninfo as GI
    daten = GI._api(session, cfg, {"id": "submissions", "action": "get",
                                   "submission_id": rec["source_id"]})
    return GI.parse_vorlage_detail(daten)["beratungen"]


# OParl: ein Paper einzeln abzurufen setzte eine URL voraus, die der Sidecar
# nicht trägt (`source_id` ist bei cc-eGov die VOLFDNR der HTML-Seite). Gelesen
# wird deshalb die Paper-Liste ab der ältesten Kandidatin, einmal je Kommune und
# Lauf, wie in repair_beratungsfolge. Ohne Termin- und Ergebnis-Karten: Termin
# und Ergebnis gehören bei OParl dem Nachtlauf (`beratungstermine`), dieser Lauf
# bringt nur die Struktur (neue oder gestrichene consultations). Weil die Liste
# ohnehin alle Kandidaten trägt, gilt für OParl kein Deckel (`_deckel_fuer`);
# `OPARL_MAX_PAGES` am Job muss das Fenster abdecken (Seitengröße je Portal).


def _lies_oparl(session, cfg, rec):
    import adapter_oparl as OP
    cache = session.__dict__.setdefault("_oparl_papers", {})
    if cfg["slug"] not in cache:
        since = date.today() - timedelta(days=FENSTER_TAGE)
        orgmap = OP.org_name_map(session, cfg=cfg)
        cache[cfg["slug"]] = {str(r["source_id"]): r["beratungen"]
                              for r in OP.list_papers_since(session, since, orgmap, cfg=cfg)}
    return cache[cfg["slug"]].get(str(rec["source_id"]))   # None: nicht gelistet


def _familien():
    """Familie -> (Registry, Leser). regisafe fehlt mit Absicht: das Portal
    trägt die Folge nur im unveränderlichen Vorlagen-PDF, die Ämter gar nicht."""
    import adapter_allris
    import adapter_allrisnet
    import adapter_gremieninfo
    import adapter_oparl
    import adapter_session
    return {"oparl": (adapter_oparl.CITIES, _lies_oparl),
            "session": (adapter_session.CITIES, _lies_session),
            "allris": (adapter_allris.CITIES, _lies_allris),
            "allrisnet": (adapter_allrisnet.CITIES, _lies_allrisnet),
            "rubin": (adapter_gremieninfo.CITIES, _lies_rubin)}


def familie_von(slug):
    for name, (cities, _) in _familien().items():
        if slug in cities:
            return name
    return None


def leser(slug):
    cities, lies = _familien()[familie_von(slug)]
    return lies, cities[slug]


# ---------------------------------------------------------------------------
# Entrypoint des Jobs `ratsmonitor-beratungen`
# ---------------------------------------------------------------------------
# Bremsen, dauerhaft als Env am Job (eine Bremse muss am Job hängen, ein
# ausgelassener Lauf genügt nicht). DECKEL 0 schaltet den Lauf ab.
DECKEL = int(os.environ.get("BERATUNG_NACHLESEN_DECKEL", "60"))
START = time.monotonic()
FENSTER_TAGE = int(os.environ.get("BERATUNG_NACHLESEN_FENSTER_TAGE", "365"))
# Endet sicher vor dem Rebuild um 03:00, der danach Termine und Ergebnisse auf
# die frischen Stationen legt (`beratungstermine`).
# Gezählt ab Prozessstart; danach folgen noch Sidecar-Writes, Index-Patch und
# Stand, deshalb mit Abstand zum Task-Timeout (3600 s).
BUDGET_S = int(os.environ.get("BERATUNG_NACHLESEN_BUDGET_S", "2400"))
WORKER = int(os.environ.get("BERATUNG_NACHLESEN_WORKER", "4"))



def _deckel_fuer(slug) -> int:
    if familie_von(slug) == "oparl":
        return 10 ** 6                  # eine Liste für alle, kein Request je Vorlage
    return DECKEL


def _bericht(stats) -> str:
    zeilen = [f"Kandidaten {stats['kandidaten']}, gelesen {stats['abgerufen']}, "
              f"Fehler {stats['fehler']}, geändert {stats['geaendert']}, "
              f"Index {stats['index']}, gesund {stats['gesund']}"]
    if stats.get("gesperrt"):
        zeilen.append(f"Portal gesperrt, ausgelassen: {', '.join(stats['gesperrt'])}")
    zeilen.append("Kommune: offen, künftiger Termin vorher -> nachher, ohne Datum vorher -> nachher")
    vorher, nachher = stats["kennzahlen_vorher"], stats["kennzahlen_nachher"]
    for slug in sorted(nachher, key=str):
        v, n = vorher.get(slug, {}), nachher[slug]
        zeilen.append(f"  {slug}: {n['offen']}, {v.get('mit_kuenftigem_termin', 0)} -> "
                      f"{n['mit_kuenftigem_termin']}, {v.get('ohne_datum', 0)} -> "
                      f"{n['ohne_datum']}")
    for slug, e in sorted(stats["befund"].items()):
        if e["fehler"] or e["gate"] or e["leer_bei_gefuellt"]:
            zeilen.append(f"  Befund {slug}: {e}")
    return "\n".join(zeilen)


def _kurz(folge) -> str:
    return " | ".join(f"{s.get('gremium')} {s.get('sitzungsdatum') or '–'} "
                      f"{s.get('beschluss') or ''}".strip() for s in folge)


def main(argv=None):
    import argparse
    import healthcheck as hc
    import pingwache
    import portal_sperre
    from scrape_stammdaten import ALL_SLUGS
    from scrape_vorlagen import make_session

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug", action="append", metavar="SLUG",
                    help="nur diese Kommune(n), mehrfach angebbar")
    ap.add_argument("--dry-run", action="store_true", help="lesen und melden, nichts schreiben")
    ap.add_argument("--limit", type=int, default=0,
                    help="höchstens N Vorlagen je Kommune (Probe)")
    ap.add_argument("--messen", action="store_true",
                    help="nur die Kennzahlen je Kommune, kein Abruf")
    ap.add_argument("--seriell", action="store_true", help="eine Lane nach der anderen")
    args = ap.parse_args(argv)

    if not args.messen and not args.dry_run:
        pingwache.melden(namen=list(pingwache.NACHLESEN_PINGS), bereich="nachlesen")
    if DECKEL <= 0 and not args.messen:
        print("[nachlesen] BERATUNG_NACHLESEN_DECKEL=0: Lauf abgeschaltet", flush=True)
        return 0

    alle = [s for s in ALL_SLUGS if familie_von(s)]
    slugs = args.slug or alle
    unbekannt = set(slugs) - set(alle)
    if unbekannt:
        raise SystemExit(f"Kein Nachlesen für: {', '.join(sorted(unbekannt))} "
                         f"(gültig: {', '.join(alle)})")
    s3 = s3util.get_client()
    heute = date.today().isoformat()

    if args.messen:
        records = s3index.load_records_from_gcs(s3, slugs)
        for slug, k in sorted(kennzahlen(records, heute=heute,
                                         fenster_tage=FENSTER_TAGE).items()):
            print(f"{slug:22} {k}", flush=True)
        return 0

    sperr_stand = portal_sperre.laden(s3)
    pausiert = sorted(s for s in slugs if portal_sperre.pausiert(sperr_stand, s))
    slugs = [s for s in slugs if s not in pausiert]

    def session_fabrik():
        # Ohne Captcha-Alarm: der gehört dem Stundenlauf (Grace-Streak in
        # data/captcha-alerts.json, Mail); dieser Lauf meldet ein Gate über
        # sein eigenes Leer-Signal und beendet die Lane.
        return make_session(captcha_alarm=False)

    def abrufen(kand):
        rest = max(60.0, BUDGET_S - (time.monotonic() - START))
        return abrufen_pool(
            kand, leser=leser, session_fabrik=session_fabrik,
            workers=1 if args.seriell else WORKER, frist=rest,
            vermerken=None if args.dry_run else
            (lambda slug, grund: portal_sperre.vermerken(s3, slug, grund)))

    deckel = (lambda slug: min(args.limit, _deckel_fuer(slug))) if args.limit else _deckel_fuer
    stats = run(s3, abrufen=abrufen, familie_von=familie_von, heute=heute, slugs=slugs,
                deckel=deckel, fenster_tage=FENSTER_TAGE, dry_run=args.dry_run)
    stats["gesperrt"] = sorted(set(stats["gesperrt"]) | set(pausiert))
    bericht = _bericht(stats)
    print(bericht, flush=True)
    for rid, alt, neu in stats["diffs"]:
        print(f"\n{rid}\n  alt: {_kurz(alt)}\n  neu: {_kurz(neu)}", flush=True)
    if stats["gesund"] and not args.dry_run and not args.slug and not args.limit:
        hc.ping_success("beratung_nachlesen", body=bericht)   # HC_PING_BERATUNG_NACHLESEN
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
