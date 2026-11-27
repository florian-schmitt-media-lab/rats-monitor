"""Aggregierter S3-Stammdaten-Index für die Web-App (data/gremien.json).

Analog zu s3index.py (explorer.json), aber für die Gremien-/Personen-Stammdaten
("Golden Records"). Bewusst eine SEPARATE Datei: explorer.json ist per-Vorlage,
die Stammdaten sind per-Kommune-Referenz und ändern sich selten (nicht stündlich).

Struktur (dict, ein Key je Kommune-Slug):
  { "<slug>": [
      { "id", "name", "art", "vorsitz": "...",
        "mitglieder": [ {"name", "fraktion", "rolle"} ],
        "fraktionen": {"CDU": 7, "SPD": 6, ...},
        "kommune": "Gemeinde Musterdorf" },   # nur bei Amtsportalen, s. build_for_slug
      ... ] }

Datenfluss:
- Backfill/Refresh (build_gremien_index.py): baut den Index aus ratsmonitor.db.
- Der Index wird komplett oder pro Slug (merge_slugs) geschrieben. Fehlertolerant
  wie s3index (ein fehlgeschlagener Update darf den Lauf nicht abbrechen).
"""
import datetime
import json

import store

import aemter
import s3util

GREMIEN_KEY = "data/gremien.json"


def _is_vorsitz(rolle: str, gremium_art=None) -> bool:
    """Führt diese Rolle den Vorsitz DIESES Gremiums?

    Die Regel liegt in `aemter.ist_vorsitz` — dieselbe, die auch das Amt neben
    dem Namen bestimmt. Früher stand hier ein Substring-Test auf „vorsitz";
    seit die Adapter mehrere Angaben in eine Rolle schreiben ("Ratsmitglied,
    Fraktionsvorsitzender") machte der den Fraktionsvorsitzenden zum
    Vorsitzenden des RATES."""
    return aemter.ist_vorsitz(rolle, gremium_art)


def _partei_zusatz(partei: str, fraktion: str) -> str:
    """Die Partei, sofern die Fraktionsangabe sie nicht ohnehin nennt.

    Gleiche Regel wie s3personen._parteien (Liste/Dossier), hier je Mitglied:
    ein "(CDU)" neben "CDU-Fraktion" wäre Rauschen; gemeint ist der Fall
    "fraktionslos" + Partei: die Fraktionsangabe stimmt, verschweigt aber die
    Partei, für die die Person im Rat sitzt."""
    p = (partei or "").strip()
    if not p or p.casefold() in (fraktion or "").casefold():
        return ""
    return p


def _hat_beendete_mitgliedschaften(conn, gremium_id: str, stichtag: str) -> bool:
    """Beleg dafür, dass ein Gremium ohne laufende Mitglieder AUFGELOEST ist.

    "Leer" allein belegt das nicht: Fachbereiche, Referate und
    Fraktions-Geschaeftsstellen (OParl `organizationType: Verwaltungsbereich`)
    und die AKTUELLEN Buergerforen haben an der Quelle ueberhaupt keine
    Mitgliedschaften — die sind nicht aufgelöst, über sie ist nur nichts
    bekannt. Erst eine beendete Mitgliedschaft zeigt, dass es hier einmal ein
    besetztes Gremium gab und die Besetzung ausgelaufen ist.

    Eine Mitgliedschaft, die erst beginnt (`store.kuenftig_am`), belegt das
    Gegenteil: eine Fraktion der neuen Wahlperiode ist vor dem 01.11.2026 leer,
    aber nicht aufgelöst."""
    hat = conn.execute(
        "SELECT 1 FROM mitgliedschaften WHERE gremium_id=? LIMIT 1", (gremium_id,)).fetchone()
    kommt = conn.execute(
        f"SELECT 1 FROM mitgliedschaften WHERE gremium_id=? AND {store.sql_kuenftig()} LIMIT 1",
        (gremium_id, stichtag)).fetchone()
    return hat is not None and kommt is None


#: So viele DATIERTE laufende Mitgliedschaften braucht ein Gremium, damit
#: `besetzung_seit` etwas aussagt. Aus zwei Werten einen Median zu ziehen ist
#: eine Zahl ohne Aussage — und SOMACOS liefert zu einer
#: Mitgliedschaft oft gar kein Datum.
BESETZUNG_MIN_DATIERT = 3


def _besetzung_seit(rows) -> str | None:
    """Der Monat, ab dem mindestens die Hälfte der HEUTIGEN Mitglieder dabei ist.

    Gebraucht wird die Angabe erst durch den Archiv-Backfill: `gremien.json`
    führt den Amtsstand, im Bestand liegt seit 2026-08 aber die Kommunalwahl
    vom 12.09.2021. Ohne ein Datum am Gremium kann keine Ansicht erkennen, dass
    die Liste neben einer Sitzung von 2021 die falsche Besetzung zeigt.

    Es ist der MEDIAN, nicht der früheste und nicht der späteste Eintritt.
    Ein OParl-Portal setzt `von` nicht unbedingt je Wahlperiode zurück: über
    die Ratsmitglieder streuen die Werte dann über Jahrzehnte, der früheste
    Rand läge also weit daneben. Der Median trifft die konstituierende Sitzung — und trägt zugleich die
    Aussage, die die Oberfläche dann macht: liegt ein Datum davor, gehörte
    mindestens die Hälfte der heute aufgeführten Mitglieder dem Gremium
    damals noch nicht an.

    Je Person zählt ihr FRÜHESTER Eintritt: die Tabelle hält je (Person,
    Gremium, Rolle) eine Zeile, und wer 2021 einzog und 2024 den Vorsitz
    übernahm, gehört dem Gremium seit 2021 an.
    """
    je_person: dict = {}
    alle_personen = set()
    for r in rows:
        key = r["person_ref"] or (r["name"], r["fraktion"])
        alle_personen.add(key)
        von = (r["von"] or "").strip()
        if not von:
            continue
        if key not in je_person or von < je_person[key]:
            je_person[key] = von
    daten = sorted(je_person.values())
    # ALLE aufgeführten Mitglieder müssen datiert sein, nicht nur drei.
    # Sonst deckt der Satz sich selbst nicht mehr: der Median liegt über den
    # DATIERTEN, behauptet wird aber etwas über die AUFGEFÜHRTEN. Bei 3
    # datierten von 30 Mitgliedern wären hinter dem Median 2 Personen — „die
    # Hälfte" wäre dann schlicht falsch. In der Praxis trennt die Regel sauber:
    # OParl datiert durchgehend, SOMACOS/regisafe gar nicht; ein
    # gemischtes Gremium schweigt lieber, als zu viel zu behaupten.
    if len(daten) < BESETZUNG_MIN_DATIERT or len(daten) < len(alle_personen):
        return None
    # Bei gerader Anzahl der SPÄTERE der beiden mittleren Werte: erst davor
    # gilt „mindestens die Hälfte war noch nicht dabei" wirklich.
    return daten[len(daten) // 2][:7]


def build_for_slug(conn, slug: str, fraktionen_im_ris: bool = True,
                   stichtag: str = None) -> list:
    """Baut die Gremien-Liste einer Kommune aus den Stammdaten-Tabellen.

    `fraktionen_im_ris=False` heisst: das RIS dieser Kommune fuehrt die Angabe
    ueberhaupt nicht (Hilter a.T.W., 0 von 66 Zeilen). Das Flag wird als
    Parameter hereingereicht statt aus dem Adapter importiert — dieses Modul
    gehört zum Core und kennt bewusst keinen Adapter (Muster
    `SITZUNGSDOK_HAT_FREIGABEDATUM`). Gesetzt wird das Feld nur im Fall `False`:
    additiv, damit alte Index-Staende und alte Leser unberuehrt bleiben.
    """
    # `kommune` nur auswaehlen, wenn die Spalte da ist: `build_gremien_index.baue`
    # laeuft auch auf einer Feld-DB, die die Migration noch nicht gesehen hat.
    stichtag = stichtag or datetime.date.today().isoformat()
    hat_kommune = any(r[1] == "kommune"
                      for r in conn.execute("PRAGMA table_info(gremien)"))
    spalten = "id, name, art, detail_url" + (", kommune" if hat_kommune else "")
    gremien = [dict(r) for r in conn.execute(
        f"SELECT {spalten} FROM gremien WHERE slug=? ORDER BY name", (slug,))]
    out = []
    for g in gremien:
        # Nur LAUFENDE Mitgliedschaften. Ohne den Filter stand im Popover die
        # komplette OParl-Historie über Jahrzehnte (ein Vielfaches der Sitze). Was
        # „laufend" heisst, entscheidet `store.laufend_am` fuer ALLE Ausgabewege
        # gemeinsam — ein `bis` in der Zukunft ist ein angekuendigtes Ende, kein
        # eingetretenes, und `bis IS NULL` leerte deshalb einmal einen ganzen
        # Rat, dessen RIS das Ende der Wahlperiode vorab eingetragen hatte.
        rows = [dict(r) for r in conn.execute(f"""
            SELECT p.name AS name, p.fraktion AS fraktion, m.rolle AS rolle,
                   p.canonical_id AS person_ref, p.partei AS partei,
                   m.von AS von
            FROM mitgliedschaften m
            JOIN personen p ON p.id = m.person_id
            WHERE m.gremium_id = ? AND {store.sql_laufend("m")}
            ORDER BY (CASE WHEN p.fraktion IS NULL THEN 1 ELSE 0 END), p.fraktion, p.nachname, p.name
        """, (g["id"], stichtag))]
        # Eine Zeile je Person, nicht je Rolle: die Tabelle hält je (Person,
        # Gremium, Rolle) eine Zeile, ein Rollenwechsel erzeugt also mehrere.
        mitglieder = []
        nach_person = {}
        for r in rows:
            key = r["person_ref"] or (r["name"], r["fraktion"])
            treffer = nach_person.get(key)
            if treffer is None:
                treffer = {"name": r["name"], "fraktion": r["fraktion"],
                           "rolle": r["rolle"], "person_ref": r["person_ref"]}
                partei = _partei_zusatz(r["partei"], r["fraktion"])
                if partei:
                    treffer["partei"] = partei
                nach_person[key] = treffer
                mitglieder.append(treffer)
            elif r["rolle"] and r["rolle"] not in (treffer["rolle"] or "").split(", "):
                treffer["rolle"] = ", ".join(x for x in (treffer["rolle"], r["rolle"]) if x)
        # Fraktionsverteilung: distinkte Personen je Fraktion (eine Person kann
        # mehrere Rollen im selben Gremium haben).
        seen_person = set()
        fraktionen = {}
        vorsitz = None
        for r in rows:
            if _is_vorsitz(r["rolle"], g["art"]) and not vorsitz:
                vorsitz = r["name"]
            key = (r["name"], r["fraktion"])
            if key in seen_person:
                continue
            seen_person.add(key)
            if r["fraktion"]:
                fraktionen[r["fraktion"]] = fraktionen.get(r["fraktion"], 0) + 1
        eintrag = {
            "id": g["id"], "name": g["name"], "art": g["art"],
            "detail_url": g["detail_url"], "vorsitz": vorsitz,
            "mitglieder": mitglieder, "fraktionen": fraktionen,
        }
        # Die Mitgliedsgemeinde eines Amtsportals. Nur wenn gefuellt (Muster
        # `aufgeloest`/`partei`): `gremien.json` geht komplett an jeden Client,
        # und die 27 Ein-Kommune-Portale haetten hier nichts zu sagen.
        if g.get("kommune"):
            eintrag["kommune"] = g["kommune"]
        if not fraktionen_im_ris:
            eintrag["fraktionen_im_ris"] = False
        # Seit wann die HEUTIGE Besetzung besteht — additiv und optional wie
        # `kommune`/`partei`/`aufgeloest`: fehlt das Feld (Alt-Index, undatierte
        # Quelle), schweigt die Ansicht, statt ein Datum zu raten.
        seit = _besetzung_seit(rows)
        if seit:
            eintrag["besetzung_seit"] = seit
        if not mitglieder and _hat_beendete_mitgliedschaften(conn, g["id"], stichtag):
            eintrag["aufgeloest"] = True
        out.append(eintrag)
    return out


def build_from_db(conn, weist_fraktionen_aus=None) -> dict:
    """Kompletter Index (alle Kommunen mit Gremien-Stammdaten).

    `weist_fraktionen_aus(slug) -> bool` entscheidet je Kommune, ob ihr RIS
    Fraktionen ueberhaupt fuehrt (s. build_for_slug). Ohne Resolver bleibt der
    Index exakt wie zuvor — ein Aufrufer ändert sich nie stillschweigend.
    """
    slugs = [r[0] for r in conn.execute(
        "SELECT DISTINCT slug FROM gremien ORDER BY slug").fetchall()]
    return {slug: build_for_slug(
        conn, slug,
        fraktionen_im_ris=True if weist_fraktionen_aus is None else weist_fraktionen_aus(slug),
    ) for slug in slugs}


def load_index(s3) -> dict:
    """Liest den aktuellen Index aus GCS (leeres dict, falls noch nicht vorhanden)."""
    data = s3util.get_json(s3, GREMIEN_KEY, default={})
    return data if isinstance(data, dict) else {}


def write_index(s3, data: dict) -> int:
    """Schreibt den kompletten Index UNBEDINGT nach GCS (Vollbau).

    Überschreibt, was gerade dasteht — richtig für einen Bestand, der von
    Grund auf neu erzeugt wurde, FALSCH für jedes Read-Modify-Write (dafür
    `merge_slugs`): sonst macht der Upload die Änderung eines parallelen
    Schreibers still rückgängig.
    """
    body = json.dumps(data, ensure_ascii=False).encode("utf-8")
    s3util.put_bytes(s3, GREMIEN_KEY, body,
                     content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=300")
    return sum(len(v) for v in data.values())


def merge_slugs(s3, data_subset: dict):
    """Ersetzt im S3-Index die übergebenen Slugs (read-merge-write).

    Fehlertolerant: ein fehlgeschlagener Update wird geloggt, nie geworfen."""
    def mutator(existing):
        existing.update(data_subset)
        return existing

    try:
        # MIT Precondition: der Personen-Wochenjob und ein lokaler Lauf fassen
        # denselben Index an — ohne Schutz verlöre der Zweite die Slugs des
        # Ersten still (s. s3util.cas_update).
        geschrieben = s3util.cas_update(
            s3, GREMIEN_KEY, mutator, default={},
            cache_control="public, max-age=300")
        n = sum(len(v) for v in (geschrieben or {}).values())
        print(f"[s3gremien] {GREMIEN_KEY}: {n} Gremien "
              f"({', '.join(sorted(data_subset))} aktualisiert)", flush=True)
        return n
    except Exception as e:  # noqa: BLE001 - Index-Update darf den Lauf nie killen
        print(f"[s3gremien] Merge fehlgeschlagen (ignoriert): {e!r}", flush=True)
        return None
