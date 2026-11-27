"""Stammdaten-Diff zweier Personen-Stände (Auslöser 2 des Personen-Abos).

`stand_aus_profilen`/`stand_aus_index` verdichten einen Personen-Stand auf das,
was sich beobachten lässt; `diff` vergleicht zwei solche Stände. Der wöchentliche
Lauf (`build_personen_all.py`) ruft `publiziere` und legt das Ergebnis als
`data/personen-aenderungen.json` in den Bucket; der Abo-Dienst liest die Datei in
seinem Lauf und mailt an die betroffenen Personen-Abos. Bewusst über eine
Artefakt-Datei statt direkter Kopplung: die beiden Jobs bleiben getrennt
deploybar (Plan C2).

Ein Ereignis (der Vertrag zum Abo-Dienst):

    {"typ": "fraktionswechsel" | "gremium_neu" | "gremium_beendet"
            | "vorsitz" | "ausgeschieden",
     "person_id": "p-0081bff4b77e",   # canonical_id, Schlüssel des Abos
     "name": "Michael Schoster",
     "kommune": "Melle" | None,       # Name, KEINE Facette (s. Namensraum-Falle)
     "gremium": "Bauausschuss" | None,
     "alt": "CDU" | None,             # je Typ: Fraktion / Gremium / Rolle
     "neu": "SPD" | None,
     "text": "Fraktionswechsel in Melle: von CDU zu SPD"}   # fertig für die Mail

Warum ein eigener Stand statt „einfach die beiden Indexe vergleichen": Der
veröffentlichte `personen-index.json` ist bewusst schlank und kennt weder Gremien
noch Vorsitz — er kann drei der fünf Ereignisarten gar nicht tragen. Und ein Diff
aus zwei UNGLEICHEN Quellen (Index hier, gremien.json dort) erfindet Ereignisse
aus den Schema-Unterschieden der Quellen statt aus echten Änderungen; gremien.json
listet z.B. auch längst abdatierte Mitgliedschaften, der Stand nur die laufenden.
Darum kommen beide Seiten aus demselben Bauer, und der Lauf legt seinen Stand als
`data/personen-stand.json` ab, damit der nächste Lauf ihn als Alt-Stand vorfindet.

Durchgehende Vorsichtsregel: Der Diff läuft über ~1.700 Personen, und jedes
Ereignis kann zu einer Mail werden. Die teure Fehlklasse ist deshalb nicht das
verpasste, sondern das ERFUNDENE Ereignis. Im Zweifel schweigt der Vergleich —
fehlender Alt-Stand, unbekannte Gremien, neu aufgetauchte Person und
verschwundene Fraktion erzeugen jeweils NICHTS.
"""
import json
import re
from datetime import datetime, timedelta, timezone

import abo_person
import person_merge
import s3gremien
import s3util

# Bucket-Schlüssel: der verdichtete Stand dieses Laufs (Alt-Stand des nächsten)
# und die Ereignisse des letzten Laufs (wird ersetzt, kein Journal).
STAND_KEY = "data/personen-stand.json"
AENDERUNGEN_KEY = "data/personen-aenderungen.json"
INDEX_KEY = "data/personen-index.json"
#: Verlauf der Ereignisse für die Mandatsträger-Seite (Kachel „Veränderungen"),
#: s. `journal_ereignisse`/`journal_fortschreiben`.
JOURNAL_KEY = "data/personen-journal.json"
JOURNAL_TAGE = 120
#: Mindestanteil gemeinsamer Mitglieder, ab dem „altes Gremium weg, neues
#: Gremium da" eine Umbenennung ist (`_umbenennungen`).
UMBENENNUNG_QUOTE = 0.8
#: Fehler beim Journal-Write des letzten `publiziere`, sonst None. Der Lauf
#: liest es nach allen Writes und pingt dann /fail (build_personen_all.run):
#: ein kaputtes Journal soll die Woche Stammdaten nicht aufhalten, aber auch
#: nicht still bleiben.
LETZTER_JOURNAL_FEHLER = None


def stand_aus_profilen(profiles) -> dict:
    """Verdichtet die Profile eines Laufs auf den beobachtbaren Stand.

    Gezählt werden nur LAUFENDE Mitgliedschaften. Die Stammdaten-Tabelle löscht
    beendete Mitgliedschaften nicht, sie datiert sie ab (`close_stale_mitglied-
    schaften` setzt `bis`) — nur über `aktuell` wird ein Austritt überhaupt
    sichtbar.
    """
    stand = {}
    for p in profiles or []:
        mits = [m for m in (p.get("mitgliedschaften") or []) if _laeuft(m)]
        gremien = {}
        for m in mits:
            gid = m.get("gremium_id")
            if not gid:
                continue
            eintrag = gremien.setdefault(gid, {
                "name": m.get("gremium_name"),
                "stadt": m.get("stadt"),
                "vorsitz": False,
                # Additiv (2026-10-07): die Gremienart für das Journal; ein
                # Alt-Stand ohne sie ergibt dort `gremium_art: null`.
                "art": m.get("gremium_art"),
            })
            # Eine Person kann im selben Gremium mehrere Rollen führen (der
            # Primärschlüssel ist person+gremium+rolle) — eine davon reicht.
            # Die Vorsitz-Regel kommt aus s3gremien, damit „Vorsitz" hier und im
            # veröffentlichten gremien.json dasselbe heißt (die Stellvertretung
            # ist keiner).
            if s3gremien._is_vorsitz(m.get("rolle")):
                eintrag["vorsitz"] = True
        # Gewählt, noch nicht im Amt: der früheste künftige Beginn (additiv,
        # nur für den Journal-Text „im Amt ab").
        ab = None if mits else min(
            (m["von"] for m in (p.get("mitgliedschaften") or [])
             if m.get("kuenftig") and m.get("von")), default=None)
        stand[p["canonical_id"]] = {
            "name": p.get("name"),
            "kommunen": list(p.get("kommunen") or []),
            "fraktionen": _fraktion_je_kommune(mits),
            "gremien": gremien,
            **({"ab": ab} if ab else {}),
        }
    return stand


def stand_aus_index(index) -> dict:
    """Notbehelf-Stand aus dem veröffentlichten `personen-index.json`.

    Nur für den allerersten Lauf gedacht, solange noch kein `personen-stand.json`
    im Bucket liegt: so meldet schon der erste Lauf Fraktionswechsel und
    Ausgeschiedene, statt eine Woche stumm zu bleiben. Der Index kennt keine
    Gremien — `gremien=None` sagt genau das, und der Vergleich lässt Gremien- und
    Vorsitz-Ereignisse dann aus (statt sie zu erfinden).
    """
    stand = {}
    for e in index or []:
        kommunen = list(e.get("kommunen") or [])
        fraktionen = dict(e.get("fraktion_je_kommune") or {})
        if not fraktionen and len(kommunen) == 1 and len(e.get("fraktionen") or []) == 1:
            fraktionen = {kommunen[0]: e["fraktionen"][0]}
        stand[e["canonical_id"]] = {"name": e.get("name"), "kommunen": kommunen,
                                    "fraktionen": fraktionen, "gremien": None}
    return stand


def diff(alt, neu) -> list:
    """Änderungs-Ereignisse zwischen zwei Ständen, stabil sortiert.

    Leer, sobald eine Seite fehlt oder leer ist. Der Erstlauf hat keinen
    Alt-Stand — ohne diese Regel meldete er 1.700 Personen auf einmal. Ein leerer
    NEUER Stand ist umgekehrt ein kaputter Lauf, kein Massen-Ausscheiden.

    Verglichen wird nur, wer in BEIDEN Ständen steht. Eine neu aufgetauchte
    Person hat naturgemäß lauter „neue" Gremien; das ist Erstsichtung, keine
    Änderung, und würde sonst bei jeder frisch erfassten Kommune hochspülen.
    """
    return [{k: v for k, v in e.items() if k != "_gid"} for e in _diff(alt, neu)]


def _diff(alt, neu) -> list:
    """`diff` mit der internen Gremien-Kennung `_gid` je Gremien-Ereignis
    (das Journal braucht sie für Art und Umbenennung, die Abo-Datei nicht)."""
    if not alt or not neu:
        return []
    events = []
    for pid, a in alt.items():
        n = neu.get(pid)
        if n is None:
            events.append(_ausgeschieden_event(pid, a))
            continue
        events += _fraktions_events(pid, a, n)
        events += _gremien_events(pid, a, n)
    return sorted(events, key=_sortierschluessel)


def publiziere(profiles, melden: bool = True, ohne_kommunen=()) -> list:
    """Diff gegen den Alt-Stand bilden und beide Artefakte in den Bucket legen.

    MUSS laufen, BEVOR der neue Personen-Index geschrieben wird: der Notbehelf
    liest den Alt-Stand aus genau diesem Index, und ein bereits überschriebener
    Index verglichen mit sich selbst ergibt immer null Änderungen.

    `melden=False` schreibt den neuen Stand und eine leere Ereignisliste: für
    den ersten Lauf nach einem Parser-Fix, dessen Diff ein Artefakt des Fixes
    wäre (etwa wenn nach einem Fix jede alte Rolle als laufend galt und der
    Diff Dutzende längst vergangene Austritte als neu meldete).

    `ohne_kommunen`: Kommunen, die der Lauf bewusst ausgelassen hat
    (`PERSONEN_OHNE`). Wer nur dort geführt war, fehlt im neuen Stand, ist aber
    nicht ausgeschieden; der Vergleich lässt diese Personen aus.
    """
    s3 = s3util.get_client()
    alt = lade_alten_stand(s3)
    neu = stand_aus_profilen(profiles)
    ohne = set(ohne_kommunen or ())
    if alt and ohne:
        # Auch wer woanders weiter geführt wird, verliert dort keine Gremien:
        # die der ausgelassenen Kommune fallen aus dem Vergleich.
        alt = {pid: {**a, "gremien": (None if a.get("gremien") is None else
                                      {g: v for g, v in a["gremien"].items()
                                       if v.get("stadt") not in ohne})}
               for pid, a in alt.items()
               if not (a.get("kommunen") and set(a["kommunen"]) <= ohne)}
    global LETZTER_JOURNAL_FEHLER
    LETZTER_JOURNAL_FEHLER = None
    events = diff(alt, neu) if melden else []
    if not melden:
        print(f"[person-changes] Meldung ausgesetzt, Diff ungemeldet: "
              f"{len(diff(alt, neu))} Ereignisse", flush=True)
    erzeugt = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    _put(s3, AENDERUNGEN_KEY, {
        "erzeugt": erzeugt,
        "anzahl": len(events),
        "aenderungen": events,
    })
    print(f"[person-changes] {len(events)} Änderungen -> {AENDERUNGEN_KEY}", flush=True)
    # Das Journal NACH der Abo-Datei: es darf sie nie aufhalten. Ein Fehler
    # bleibt nicht still (LETZTER_JOURNAL_FEHLER -> /fail-Ping im Lauf).
    try:
        schreibe_journal(s3, journal_ereignisse(alt, neu, melden=melden), erzeugt)
    except Exception as ex:  # noqa: BLE001 - s. LETZTER_JOURNAL_FEHLER
        LETZTER_JOURNAL_FEHLER = f"{JOURNAL_KEY}: {ex!r}"
        print(f"[person-changes] WARN Journal nicht geschrieben: {ex!r}", flush=True)
    # Der Vergleichsstand rückt erst vor, wenn das Journal steht: sonst
    # verglich der nächste Lauf neu gegen neu, und die Ereignisse dieses Laufs
    # fehlten im Journal für immer. Das Abo verträgt die Wiederholung, es
    # dedupliziert über `abo_person.ereignis_id`.
    if LETZTER_JOURNAL_FEHLER is None:
        _put(s3, STAND_KEY, neu)
    return events


# --- Journal (Mandatsträger-Seite, Kachel „Veränderungen") -------------------
#
# Ein Journal-Ereignis ist ein Abo-Ereignis plus `gremium_art`, `id`
# (`abo_person.ereignis_id`, dieselbe Kennung wie im Abo) und `erkannt` (Lauf).
# Zwei Unterschiede zum Abo, beide nur hier:
# - `person_neu`: eine Person ohne Alt-Stand-Eintrag in einer Kommune, die der
#   Alt-Stand schon führte. Das Abo braucht das nicht (niemand beobachtet eine
#   Person, die es noch nicht gab), die Redaktion schon („neu im Rat"). In einer
#   neu angeschlossenen Kommune ist jede Person neu, das ist Erstsichtung.
# - Still gefaltet wird, was keine Nachricht ist: die Umbenennung eines Gremiums
#   (`_umbenennungen`) und die neue canonical_id derselben Person nach einem
#   geänderten Merge („ausgeschieden" + `person_neu` am selben Namen und Ort).
#   Das Abo meldet beides weiterhin wie bisher (`diff` ist unverändert).


def journal_ereignisse(alt, neu, melden: bool = True) -> list:
    """Die Journal-Ereignisse eines Laufs (ohne `id`/`erkannt`)."""
    if not melden or not alt or not neu:
        return []
    roh = _diff(alt, neu)
    still = _umbenennungen(alt, neu, roh)
    roh = [e for e in roh if (e["person_id"], e.get("_gid")) not in still]
    roh += _personen_neu(alt, neu)
    roh = _ohne_id_wechsel(roh, alt, neu)
    return [_journal_form(e, alt, neu) for e in sorted(roh, key=_sortierschluessel)]


def journal_fortschreiben(alt_journal, ereignisse, run_ts: str, jetzt=None) -> dict:
    """Neuer Journal-Stand: ADDITIV, dedupliziert über `abo_person.ereignis_id`
    (die erste Erkennung bleibt), älter als `JOURNAL_TAGE` fällt heraus.
    Wiederholbar (CAS-mutator): derselbe Lauf zweimal ergibt denselben Stand."""
    if alt_journal is None:
        alt_journal = {"v": 1, "laeufe": [], "ereignisse": []}
    if not isinstance(alt_journal, dict) or not isinstance(alt_journal.get("ereignisse"), list):
        raise ValueError(f"{JOURNAL_KEY} ist kein Journal, wird nicht überschrieben")
    jetzt = jetzt or datetime.now(timezone.utc)
    grenze = (jetzt - timedelta(days=JOURNAL_TAGE)).strftime("%Y-%m-%dT%H:%M:%SZ")
    bestand = [e for e in alt_journal["ereignisse"] if (e.get("erkannt") or "") >= grenze]
    bekannt = {e.get("id") for e in bestand}
    neu = []
    for e in ereignisse or ():
        eid = abo_person.ereignis_id(e)
        if eid not in bekannt:
            bekannt.add(eid)
            neu.append({"id": eid, "erkannt": run_ts, **e})
    alle = sorted(neu + bestand, key=lambda e: e.get("erkannt") or "", reverse=True)
    laeufe = [l for l in alt_journal.get("laeufe") or []
              if (l.get("run_ts") or "") >= grenze and l.get("run_ts") != run_ts]
    laeufe.append({"run_ts": run_ts,
                   "anzahl": sum(1 for e in alle if e.get("erkannt") == run_ts)})
    return {"v": 1, "laeufe": sorted(laeufe, key=lambda l: l["run_ts"]), "ereignisse": alle}


def schreibe_journal(s3, ereignisse, run_ts: str) -> dict:
    stand = _cas(s3, lambda alt: journal_fortschreiben(alt, ereignisse, run_ts))
    print(f"[person-changes] Journal: {len(ereignisse)} Ereignisse dieses Laufs, "
          f"{len((stand or {}).get('ereignisse') or [])} gesamt -> {JOURNAL_KEY}", flush=True)
    return stand


def _cas(s3, mutator):
    """Das Journal ist ein GELESENER Stand: nur über CAS (zwei Schreiber
    möglich, Wochenjob und Handlauf)."""
    return s3util.cas_update(s3, JOURNAL_KEY, mutator, default=None,
                             cache_control="public, max-age=300")


def _mitglieder(stand) -> dict:
    out = {}
    for pid, p in (stand or {}).items():
        for gid in (p.get("gremien") or {}):
            out.setdefault(gid, set()).add(pid)
    return out


def _umbenennungen(alt, neu, events) -> set:
    """{(person_id, gid)}: Gremien-Ereignisse, die eine Umbenennung sind.

    Ein Gremium heißt um, wenn dieselbe Person im selben Lauf ein Gremium
    verlässt und eines betritt, die alte Kennung danach bei niemandem mehr und
    die neue vorher bei niemandem stand, und mindestens `UMBENENNUNG_QUOTE` der
    Mitglieder dieselben sind (gemessen an der größeren Besetzung)."""
    m_alt, m_neu = _mitglieder(alt), _mitglieder(neu)
    je_person = {}
    for e in events:
        if e["typ"] in ("gremium_neu", "gremium_beendet") and e.get("_gid"):
            je_person.setdefault(e["person_id"], {}).setdefault(e["typ"], []).append(e["_gid"])
    still = set()
    for pid, t in je_person.items():
        for g_alt in t.get("gremium_beendet", []):
            for g_neu in t.get("gremium_neu", []):
                a, n = m_alt.get(g_alt, set()), m_neu.get(g_neu, set())
                if m_neu.get(g_alt) or m_alt.get(g_neu) or not a or not n:
                    continue
                if len(a & n) / max(len(a), len(n)) >= UMBENENNUNG_QUOTE:
                    still |= {(pid, g_alt), (pid, g_neu)}
    return still


def _personen_neu(alt, neu) -> list:
    bekannt = {k for p in alt.values() for k in (p.get("kommunen") or [])}
    out = []
    for pid, p in neu.items():
        if pid in alt:
            continue
        orte = [k for k in (p.get("kommunen") or []) if k in bekannt]
        if not orte:
            continue
        gremien = p.get("gremien") or {}
        rat = [(gid, g) for gid, g in gremien.items() if g.get("art") == "Rat"]
        wahl = rat[0] if rat else (next(iter(gremien.items())) if len(gremien) == 1 else None)
        gid, g = wahl if wahl else (None, {})
        kommune = g.get("stadt") if g.get("stadt") in orte else sorted(orte)[0]
        if g:
            text = f"Neu in {kommune}: {g.get('name')}"
        elif p.get("ab"):
            tag = _tag(p["ab"])
            text = f"Gewählt in {kommune}" + (f", im Amt ab {tag}" if tag else "")
        else:
            text = f"Neu in {kommune} erfasst"
        out.append(_event("person_neu", pid, p, kommune=kommune, gremium=g.get("name"),
                          gid=gid, text=text))
    return out


def _ohne_id_wechsel(events, alt, neu) -> list:
    """Ohne die Kennungswechsel eines geänderten Merges: „ausgeschieden", wenn
    derselbe Name in einer der alten Kommunen unter anderer Kennung weiter
    geführt wird (Zusammenführung, Neuvergabe), und `person_neu`, wenn er dort
    schon unter anderer Kennung stand (Aufteilung). Zwei gleichnamige Menschen
    in einer Kommune kosten dabei im Zweifel eine Meldung: lieber schweigen."""
    def namen(stand):
        out = {}
        for pid, p in stand.items():
            n = person_merge.normalize_name(p.get("name") or "")
            for k in p.get("kommunen") or []:
                out.setdefault((n, k), set()).add(pid)
        return out

    n_alt, n_neu = namen(alt), namen(neu)

    def anderswo(pid, p, verzeichnis):
        n = person_merge.normalize_name(p.get("name") or "")
        return any(verzeichnis.get((n, k), set()) - {pid} for k in p.get("kommunen") or [])

    return [e for e in events
            if not (e["typ"] == "ausgeschieden" and anderswo(e["person_id"], alt[e["person_id"]], n_neu))
            and not (e["typ"] == "person_neu" and anderswo(e["person_id"], neu[e["person_id"]], n_alt))]


def _journal_form(e, alt, neu) -> dict:
    gid = e.get("_gid")
    quelle = alt if e["typ"] == "gremium_beendet" else neu
    g = ((quelle.get(e["person_id"]) or {}).get("gremien") or {}).get(gid) or {}
    return {"typ": e["typ"], "person_id": e["person_id"], "name": e.get("name"),
            "kommune": e.get("kommune"), "gremium": e.get("gremium"),
            "gremium_art": g.get("art"), "alt": e.get("alt"), "neu": e.get("neu"),
            "text": _journal_text(e)}


def _journal_text(e) -> str:
    """Fertiger Satz für die Kachel, ohne Gedankenstriche (Text für Dritte)."""
    typ, gremium = e["typ"], e.get("gremium")
    if typ == "fraktionswechsel":
        return f"Fraktion gewechselt von {e.get('alt')} zu {e.get('neu')}"
    if typ == "gremium_neu":
        return f"Neu im Gremium: {gremium}"
    if typ == "gremium_beendet":
        return f"Nicht mehr im Gremium: {gremium}"
    if typ == "vorsitz":
        return (f"Vorsitz übernommen: {gremium}" if e.get("neu") == "Vorsitz"
                else f"Vorsitz abgegeben: {gremium}")
    if typ == "ausgeschieden":
        return (f"Wird in {e['kommune']} nicht mehr geführt" if e.get("kommune")
                else "Wird in den Stammdaten nicht mehr geführt")
    return e.get("text") or ""


def _tag(iso):
    """TT.MM.JJJJ aus einem ISO-Tag, sonst None (schweigen statt raten)."""
    if not re.match(r"\d{4}-\d{2}-\d{2}", iso or ""):
        return None
    j, m, t = iso[:10].split("-")
    return f"{t}.{m}.{j}"


def lade_alten_stand(s3):
    """Stand des letzten Laufs; ohne Stand-Datei der Notbehelf aus dem Index."""
    stand = s3util.get_json(s3, STAND_KEY, default=None)
    if isinstance(stand, dict) and stand:
        return stand
    index = s3util.get_json(s3, INDEX_KEY, default=None)
    if isinstance(index, list) and index:
        print(f"[person-changes] kein {STAND_KEY} — Alt-Stand aus {INDEX_KEY} "
              "(ohne Gremien)", flush=True)
        return stand_aus_index(index)
    return None


def _put(s3, key: str, obj) -> None:
    body = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
    s3util.put_bytes(s3, key, body, content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=300")


def _laeuft(mit: dict) -> bool:
    if "aktuell" in mit:
        return bool(mit["aktuell"])
    return not mit.get("bis")


def _fraktion_je_kommune(mits) -> dict:
    out = {}
    for m in mits:
        stadt, fraktion = m.get("stadt"), m.get("fraktion")
        if stadt and fraktion:
            out.setdefault(stadt, fraktion)
    return out


def _fraktions_events(pid, a, n) -> list:
    """Fraktionswechsel je Kommune.

    Ein Wechsel braucht BEIDE Seiten: eine Fraktion, die nur noch fehlt, ist fast
    immer eine Lücke im Scrape und kein Parteiaustritt. Und eine Kommune, die neu
    hinzukommt, bringt dort ihre erste Fraktion mit — auch das ist kein Wechsel.
    """
    out = []
    for kommune, alt_fraktion in (a.get("fraktionen") or {}).items():
        neu_fraktion = (n.get("fraktionen") or {}).get(kommune)
        if not neu_fraktion or neu_fraktion == alt_fraktion:
            continue
        out.append(_event(
            "fraktionswechsel", pid, n, kommune=kommune,
            alt=alt_fraktion, neu=neu_fraktion,
            text=f"Fraktionswechsel in {kommune}: von {alt_fraktion} zu {neu_fraktion}",
        ))
    return out


def _gremien_events(pid, a, n) -> list:
    """Gremien-Zu-/Abgänge und Vorsitz-Wechsel.

    Kennt eine der beiden Seiten die Gremien nicht (`None`, s. `stand_aus_index`),
    schweigt der Vergleich komplett: „unbekannt" darf nie als „keine Gremien"
    gelesen werden, sonst meldete der erste Lauf jedes Mandat als beendet.
    """
    alt_g, neu_g = a.get("gremien"), n.get("gremien")
    if alt_g is None or neu_g is None:
        return []
    out = []
    for gid, g in neu_g.items():
        if gid not in alt_g:
            out.append(_event("gremium_neu", pid, n, kommune=g.get("stadt"), gid=gid,
                              gremium=g.get("name"), alt=None, neu=g.get("name"),
                              text=f"Neu im Gremium „{g.get('name')}“"))
    for gid, g in alt_g.items():
        if gid not in neu_g:
            out.append(_event("gremium_beendet", pid, n, kommune=g.get("stadt"), gid=gid,
                              gremium=g.get("name"), alt=g.get("name"), neu=None,
                              text=f"Nicht mehr im Gremium „{g.get('name')}“"))
            continue
        jetzt = neu_g[gid]
        vorher, nachher = bool(g.get("vorsitz")), bool(jetzt.get("vorsitz"))
        if vorher == nachher:
            continue
        satz = "Übernimmt den Vorsitz" if nachher else "Gibt den Vorsitz ab"
        out.append(_event(
            "vorsitz", pid, n, kommune=jetzt.get("stadt"), gremium=jetzt.get("name"), gid=gid,
            alt=("Vorsitz" if vorher else "Mitglied"),
            neu=("Vorsitz" if nachher else "Mitglied"),
            text=f"{satz} im Gremium „{jetzt.get('name')}“"))
    return out


def _ausgeschieden_event(pid, a) -> dict:
    """Die Person steht nicht mehr im neuen Stand.

    Bewusst neutral „nicht mehr geführt" formuliert: der häufigste Grund ist ein
    echtes Ausscheiden, aber auch eine Zusammenführung zweier RIS-Identitäten
    lässt eine canonical_id verschwinden. Was davon zutrifft, weiß der Diff nicht.
    """
    kommunen = a.get("kommunen") or []
    kommune = kommunen[0] if len(kommunen) == 1 else None
    wo = f" in {kommune}" if kommune else ""
    return _event("ausgeschieden", pid, a, kommune=kommune,
                  alt=", ".join(kommunen) or None,
                  text=f"Wird in den Stammdaten{wo} nicht mehr geführt")


def _event(typ, pid, person, text, kommune=None, gremium=None, alt=None, neu=None,
           gid=None) -> dict:
    return {"typ": typ, "person_id": pid, "name": person.get("name"),
            "kommune": kommune, "gremium": gremium, "alt": alt, "neu": neu,
            "text": text, **({"_gid": gid} if gid else {})}


def _sortierschluessel(e: dict):
    return (e["person_id"], e["typ"], e["kommune"] or "", e["gremium"] or "")
