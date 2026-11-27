#!/usr/bin/env python3
"""Storyalarm Stufe 1: der deterministische Nachtlauf (docs/storyalarm.md).

Läuft als Pass im nächtlichen `-fulltext-rebuild`-Job nach dem DB-Upload
(`build_fulltext_db._storyalarm_nachtlauf`) und erzeugt **Kandidaten**, keine
Funde, ohne Modellaufruf:

- Familie A aus `data/beschluss-status.json` (Feld `beleg`) und `data/explorer.json`:
  koalitionsbruch, abweichler, verwaltungsspitze_unterlegen,
  verwaltungsvorlage_abgelehnt, wiederholt_abgesetzt.
- Familie B aus den Texten der frisch gebauten FTS-DB (Spalte `body` = Sidecar):
  aufsichts_konflikt, vorhaben_aufgegeben, kostensprung, eilentscheidung,
  kontrolle_abgegeben, fraktionswechsel, mitwirkungsverbot.

Die Kandidaten landen additiv im Journal `storyalarm/zustand/<slug>.json` im
privaten Bucket; `storyalarm/gescannt/<slug>.json` hält fest, was schon
gelesen ist. Stufe 2 (Recherche-Agent) liest das Journal und macht daraus Funde
oder verwirft sie; sie hängt NICHT hier, s. `run_stufe2`.

Bremsen (Env am Job, Code-Default = aus bzw. 600 s):
  STORYALARM_SLUGS            leer = Pass aus (kein I/O, kein Ping)
  STORYALARM_MAX_ALTER_TAGE   0 = keine Altersgrenze; Prod 120
  STORYALARM_MAX_LAUFZEIT_SEC 600; danach sauberer Abbruch, Rest kommt morgen

CLI (lokal; liest die aktuelle FTS-DB aus dem Manifest oder --db):
  ./.venv/bin/python storyalarm.py --slug melle --dry-run
  ./.venv/bin/python storyalarm.py --slug melle --since 2025-01-01 --dry-run --kandidaten-nach /tmp/k
  ./.venv/bin/python storyalarm.py --slug melle --since 2025-01-01 --messen --dry-run
"""
import argparse
import datetime as dt
import json
import os
import re
import sqlite3
import time

import s3util
import storyalarm_signale as sig
import storyalarm_zustand as zustand

PREFIX = zustand.PREFIX
STAND_KEY = f"{PREFIX}stand.json"
STAND_LAEUFE = 30
MESSUNG_PREFIX = f"{PREFIX}messung/"

# Leer-Signal-Schwellen: dieselbe 20/0-Regel wie beim Markup-Pass.
LEER_MIN = 20
REST_QUOTE = 0.5


def slugs_aus_env(env=None):
    """Slugs mit Storyalarm-Nachtlauf. Code-Default leer = Pass aus.

    Trennt an Komma, Semikolon und Leerraum: `gcloud --set-env-vars` trennt selbst
    an Kommas, am Job steht die Liste deshalb mit Semikolon."""
    env = os.environ if env is None else env
    return [s for s in re.split(r"[,;\s]+", (env.get("STORYALARM_SLUGS") or "").strip()) if s]


def _int_env(name, default):
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


# ---------------------------------------------------------------------------
# Erkennung (ohne I/O)
# ---------------------------------------------------------------------------

def _docid_karte(records):
    """docid -> Explorer-Record über dieselbe Ableitung wie der Volltext-Bau."""
    import build_fulltext_db as bfd       # spät: build_fulltext_db importiert uns auch spät
    karte = {}
    for rec in records:
        for doc in bfd.dokumente_mit_hauptpdf(rec):
            if doc.get("url"):
                karte[bfd._docid_from_url(rec, doc)] = rec
    return karte


def _grenze(heute, max_alter_tage, since):
    if since:
        return since
    if max_alter_tage and max_alter_tage > 0:
        return (dt.date.fromisoformat(heute) - dt.timedelta(days=max_alter_tage)).isoformat()
    return None


def erkenne(slug, *, status, records, personen, dokumente, heute, gescannt=None,
            max_alter_tage=0, since=None, deadline=None, uhr=time.monotonic):
    """Kandidaten einer Kommune aus Belegen, Beratungsfolge und Texten.

    status:    {vorlage_id: Eintrag} aus beschluss-status.json (alle Kommunen ok)
    records:   explorer.json-Records (alle Kommunen ok)
    personen:  [{name, fraktion}] der Kommune
    dokumente: Iterable von {docid, rolle, body, sitzung_id?, sitzungsdatum?, ...};
               `body` darf eine Funktion sein (lazy, die DB liest erst bei Bedarf)
    gescannt:  Inkrement-Schlüssel; mit `since` wird er ignoriert (Backfill)
    deadline:  Zeitpunkt (uhr()), ab dem keine Dokumente mehr gelesen werden

    Rückgabe: (kandidaten, info) mit info = {abstimmungen, docids, belege, stats}
    """
    g = gescannt or zustand.gescannt_leer()
    voll = bool(since)
    grenze = _grenze(heute, max_alter_tage, since)
    records = [r for r in records if r.get("slug") == slug]
    rec_by_id = {r["id"]: r for r in records}
    nummer_zu_id = {r.get("vorlagennummer"): r["id"] for r in records if r.get("vorlagennummer")}
    s = {"belege_neu": 0, "sidecars_gescannt": 0, "zu_alt": 0, "abgebrochen": False}

    # --- Familie A ---
    neue_belege, beleg_hashes = {}, {}
    for vid, e in status.items():
        if not vid.startswith(slug + ":"):
            continue
        h = sig.beleg_hash(e)
        if not voll and g["belege"].get(vid) == h:
            continue
        datum = e.get("sitzungsdatum")
        if grenze and datum and datum < grenze:
            s["zu_alt"] += 1
            continue
        neue_belege[vid] = e
        beleg_hashes[vid] = h
    kandidaten, abstimmungen, a_stats = sig.kandidaten_aus_belegen(
        slug, neue_belege, rec_by_id, personen, heute)
    s["belege_neu"] = a_stats["belege"]
    s.update({k: v for k, v in a_stats.items() if k != "belege"})

    absetzungen = sig.kandidaten_absetzungen(slug, records, heute)
    kandidaten += [k for k in absetzungen if not grenze or (k["datum"] or "9") >= grenze]

    # --- Familie B ---
    karte = _docid_karte(records)
    docids = {}
    # Neueste zuerst nach dem abgeleiteten Datum (Freigabe der Vorlage, sonst
    # Sitzungsdatum; ohne Datum zuletzt): ein Abbruch am Zeitbudget trifft dann
    # die alten Dokumente und nicht die Vorlagen der letzten Nacht. Die DB kennt
    # für Vorlagen kein Datum, deshalb wird hier und nicht in SQL sortiert.
    reihe = []
    for d in dokumente:
        if (d.get("rolle") or "") not in sig.TEXT_ROLLEN:
            continue
        rec = karte.get(d["docid"])
        reihe.append(((rec or {}).get("freigabedatum") or d.get("sitzungsdatum") or "", d, rec))
    reihe.sort(key=lambda t: t[0], reverse=True)
    for datum, d, rec in reihe:
        datum = datum or None
        if grenze and datum and datum < grenze:
            s["zu_alt"] += 1
            continue
        laenge = d.get("laenge")
        if not voll and laenge is not None and g["docids"].get(d["docid"]) == laenge:
            continue
        if deadline is not None and uhr() > deadline:
            s["abgebrochen"] = True
            break
        body = d["body"]() if callable(d.get("body")) else (d.get("body") or "")
        if not body:
            continue                    # leeres Sidecar = OCR ausstehend, später wieder
        if not voll and g["docids"].get(d["docid"]) == len(body):
            continue
        vid = (rec or {}).get("id")
        meta = {"slug": slug, "vorlage_id": vid, "sitzung_id": d.get("sitzung_id"),
                "datum": datum, "betreff": (rec or {}).get("betreff") or d.get("betreff") or "",
                "vorlagenart": (rec or {}).get("vorlagenart"), "rolle": d.get("rolle"),
                "vorlagennummer": (rec or {}).get("vorlagennummer") or d.get("vorlagennummer"),
                "erkannt_am": heute, "ergebnis": (status.get(vid) or {}).get("ergebnis") if vid else None,
                "nummer_zu_id": nummer_zu_id}
        kandidaten += sig.kandidaten_aus_text(d["docid"], body, meta)
        docids[d["docid"]] = len(body)
        s["sidecars_gescannt"] += 1

    kandidaten = sig.dedup(kandidaten)
    s["kandidaten"] = len(kandidaten)
    s["je_signal"] = {}
    for k in kandidaten:
        s["je_signal"][k["signal"]] = s["je_signal"].get(k["signal"], 0) + 1
    s["registry_pruefen"] = sorted({k["vorlage_id"] or k["docid"] for k in kandidaten
                                    if k["signal"] == "fraktionswechsel"})
    return kandidaten, {"abstimmungen": abstimmungen, "docids": docids,
                        "belege": beleg_hashes, "stats": s}


# ---------------------------------------------------------------------------
# Quellen
# ---------------------------------------------------------------------------

def _personen_der_kommune(index, slug, records):
    """[{name, fraktion}] aus personen-index.json für die Stadt dieses Slugs."""
    stadt = next((r.get("stadt") or r.get("kommune") for r in records if r.get("slug") == slug), None)
    if not stadt:
        return []
    return [{"name": p.get("name"), "fraktion": (p.get("fraktion_je_kommune") or {}).get(stadt)}
            for p in index or [] if stadt in (p.get("kommunen") or [])]


def lade_quellen(s3):
    """Die drei öffentlichen Artefakte aus dem Daten-Bucket."""
    status = (s3util.get_json(s3, "data/beschluss-status.json", default={}) or {}).get("status") or {}
    records = s3util.get_json(s3, "data/explorer.json", default=[]) or []
    personen = s3util.get_json(s3, "data/personen-index.json", default=[]) or []
    return {"status": status, "records": records, "personen_index": personen}


class _DbDokumente:
    """Die DB-Zeilen einer Kommune ohne Text; `body` wird erst beim Lesen geholt.

    Kontextmanager, damit die Verbindung auch bei einem Abbruch am Zeitbudget
    oder einem Fehler mitten im Lesen geschlossen wird."""

    def __init__(self, db_path, slug):
        self.db_path, self.slug, self.con = db_path, slug, None

    def __enter__(self):
        if not self.db_path:
            return []
        self.con = sqlite3.connect(self.db_path)
        con = self.con

        def lesen(rowid):
            return lambda: (con.execute("SELECT body FROM docs WHERE id = ?", (rowid,)).fetchone() or [""])[0]
        return [{"docid": docid, "rolle": rolle, "laenge": laenge, "body": lesen(rowid),
                 "betreff": betreff, "vorlagennummer": nummer, "gremium": gremium,
                 "sitzungsdatum": datum, "sitzung_id": sitzung}
                for rowid, docid, rolle, laenge, betreff, nummer, gremium, datum, sitzung in con.execute(
                    "SELECT id, doc_id, rolle, length(body), betreff, vorlagennummer, gremium, "
                    "sitzungsdatum, sitzung_id FROM docs WHERE slug = ?", (self.slug,)).fetchall()]

    def __exit__(self, *exc):
        if self.con is not None:
            self.con.close()
        return False


def vorlagen_neu(records, slug, letzter_lauf):
    """Vorlagen mit Freigabe am oder nach dem Tag des letzten Laufs (None ohne
    Vorlauf). `>=`, weil der Nachtlauf um 01:00/02:00 UTC läuft und die Vorlagen
    seines Tages erst danach erscheinen; mit `>` bliebe das Leer-Signal stumm."""
    if not letzter_lauf:
        return None
    tag = letzter_lauf[:10]
    return sum(1 for r in records if r.get("slug") == slug and (r.get("freigabedatum") or "") >= tag)


def privat_bucket():
    name = (s3util._ENV.get("FEEDBACK_GCS_BUCKET") or "").strip()
    if not name:
        raise RuntimeError("FEEDBACK_GCS_BUCKET fehlt; der Storyalarm schreibt nur in den privaten Bucket")
    return s3util.get_bucket(name)


# ---------------------------------------------------------------------------
# Pass
# ---------------------------------------------------------------------------

def run_stufe1(s3, db_path, heute, stats, slugs, *, privat=None, quellen=None, dry_run=False,
               since=None, max_alter_tage=None, max_laufzeit_sec=None, uhr=time.monotonic,
               run_ts=None):
    """Stufe 1 für `slugs`. Füllt `stats` (auch im Fehlerfall) und gibt die
    Kandidaten je Slug zurück. Wirft nicht: jeder Fehler landet in
    `stats["fehler"]`, und `lauf_gesund` meldet ihn dem Deadman durch Schweigen."""
    stats.setdefault("slugs", {})
    stats.setdefault("fehler", [])
    run_ts = run_ts or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    max_alter_tage = _int_env("STORYALARM_MAX_ALTER_TAGE", 0) if max_alter_tage is None else max_alter_tage
    max_laufzeit_sec = _int_env("STORYALARM_MAX_LAUFZEIT_SEC", 600) if max_laufzeit_sec is None else max_laufzeit_sec
    deadline = uhr() + max_laufzeit_sec if max_laufzeit_sec else None
    ergebnis = {}
    try:
        if privat is None:
            try:
                privat = privat_bucket()
            except RuntimeError:
                if not dry_run:
                    raise
                privat = None       # Trockenlauf ohne privaten Bucket: alles gilt als ungelesen
        q = quellen if quellen is not None else lade_quellen(s3)
    except Exception as ex:                                     # noqa: BLE001
        stats["fehler"].append(f"Quellen: {ex!r}")
        return ergebnis
    for slug in slugs:
        try:
            personen = q.get("personen")
            if personen is None:
                personen = _personen_der_kommune(q.get("personen_index"), slug, q["records"])
            g = zustand.lade_gescannt(privat, slug) if privat is not None else zustand.gescannt_leer()
            with _DbDokumente(db_path, slug) as dokumente:
                kandidaten, info = erkenne(
                    slug, status=q["status"], records=q["records"], personen=personen,
                    dokumente=dokumente, heute=heute, gescannt=g, max_alter_tage=max_alter_tage,
                    since=since, deadline=deadline, uhr=uhr)
                db_zeilen = len(dokumente) if db_path else None
            s = info["stats"]
            s["vorlagen_neu"] = vorlagen_neu(q["records"], slug, g.get("lauf"))
            s["records_gesamt"] = sum(1 for r in q["records"] if r.get("slug") == slug)
            s["db_zeilen"] = db_zeilen
            stats["slugs"][slug] = s
            ergebnis[slug] = kandidaten
            print(f"[storyalarm] {slug}: {s['kandidaten']} Kandidaten {s['je_signal']}, "
                  f"{s['sidecars_gescannt']} Sidecars, {s['belege_neu']} Belege"
                  f"{', ABBRUCH Zeitbudget' if s['abgebrochen'] else ''}"
                  f"{' [dry-run]' if dry_run else ''}", flush=True)
            if s.get("a1_aus"):
                print(f"[storyalarm] {slug}: koalitionsbruch teilweise aus: {s['a1_aus'][-1]}", flush=True)
            if dry_run:
                continue
            # Erst das Journal, dann der Inkrement-Schlüssel: scheitert der zweite
            # Write, liest die nächste Nacht dieselben Dokumente noch einmal und
            # der idempotente Merge ändert nichts.
            zustand.merge_nach_gcs(privat, slug, kandidaten, run_ts, info["abstimmungen"])
            zustand.gescannt_nach_gcs(privat, slug, docids=info["docids"], belege=info["belege"],
                                      lauf=run_ts)
        except Exception as ex:                                 # noqa: BLE001
            stats["fehler"].append(f"{slug}: {ex!r}")
            print(f"[storyalarm] FEHLER {slug}: {ex!r}", flush=True)
    stats["gesund"] = lauf_gesund(stats)
    if not dry_run and privat is not None:
        try:
            _stand_fortschreiben(privat, run_ts, stats)
        except Exception as ex:                                 # noqa: BLE001
            print(f"[storyalarm] WARN stand.json: {ex!r}", flush=True)
    return ergebnis


def _stand_fortschreiben(privat, run_ts, stats):
    zeile = {"am": run_ts, "stufe": 1, "gesund": stats.get("gesund"), "fehler": stats.get("fehler"),
             "slugs": {s: {k: v.get(k) for k in ("kandidaten", "je_signal", "sidecars_gescannt",
                                                  "belege_neu", "abgebrochen", "zu_alt")}
                       for s, v in stats.get("slugs", {}).items()}}

    def mutator(alt):
        alt = alt or {"v": 1, "laeufe": []}
        alt["laeufe"] = (alt.get("laeufe") or []) + [zeile]
        alt["laeufe"] = alt["laeufe"][-STAND_LAEUFE:]
        alt["stand"] = run_ts
        return alt
    s3util.cas_update(privat, STAND_KEY, mutator, default=None, cache_control="no-store")


def run_stufe2(privat, db_path, heute, stats, *, quellen=None, s3=None, werkzeuge=None,
               laufzeit=None, slugs=None):
    """Stufe 2 (Recherche-Agent, `storyalarm_stufe2`): macht aus den offenen
    Kandidaten des Journals Funde oder verwirft sie (docs/storyalarm.md „Drei
    Stufen“). Aus, solange `STORYALARM_RECHERCHE_MAX_PRO_LAUF` 0 ist: dann
    werden weder Werkzeuge noch Modell angefasst. Wirft nicht; Fehler zählen in
    `stats["stufe2"]` und halten über `befunde` den Ping zurück."""
    import storyalarm_stufe2
    if _int_env("STORYALARM_RECHERCHE_MAX_PRO_LAUF", 0) <= 0:
        stats["stufe2"] = {"aus": True}
        return stats["stufe2"]
    try:
        if werkzeuge is None:
            import storyalarm_werkzeug as sw
            q = quellen if quellen is not None else lade_quellen(s3 or s3util.get_client())
            werkzeuge = sw.LokaleWerkzeuge(db_path, q["records"], {"status": q["status"]},
                                           q["personen_index"], sw.sidecar_aus_netz,
                                           slug=(slugs or slugs_aus_env() or [None])[0],
                                           heute=heute)
        if laufzeit is None:
            import storyalarm_laufzeit_openai
            laufzeit = storyalarm_laufzeit_openai.OpenAILaufzeit()
    except Exception as ex:                                     # noqa: BLE001
        stats["stufe2"] = {"fehlermeldungen": [f"Werkzeuge: {ex!r}"]}
        return stats["stufe2"]
    # Alle Slugs ausdrücklich: run_stufe2 setzt `werkzeuge.slug` je Kommune um.
    return storyalarm_stufe2.run_stufe2(privat, werkzeuge, heute, stats, laufzeit,
                                        slugs=slugs or slugs_aus_env() or None)


# ---------------------------------------------------------------------------
# Leer-Signal
# ---------------------------------------------------------------------------

def befunde(stats):
    """Gründe, den Deadman NICHT zu pingen. Leer = gesund; eine ruhige Nacht ist Alltag."""
    import storyalarm_stufe2
    out = [f"Fehler: {f}" for f in stats.get("fehler") or []]
    out += [f"Stufe 2: {b}" for b in storyalarm_stufe2.befunde(stats.get("stufe2"))]
    for slug, s in (stats.get("slugs") or {}).items():
        # Ein falsch geschriebener Slug („osnabrück“) oder eine DB ohne die
        # Kommune liefert 0 Records bzw. 0 Zeilen und sähe sonst jede Nacht gesund aus.
        if s.get("records_gesamt") == 0:
            out.append(f"{slug}: 0 Vorlagen in explorer.json (Slug unbekannt oder falsch geschrieben?)")
        if s.get("db_zeilen") == 0:
            out.append(f"{slug}: 0 Dokumente in der Volltext-DB")
        neu = s.get("vorlagen_neu") or 0
        if neu >= LEER_MIN and not s.get("sidecars_gescannt"):
            out.append(f"{slug}: {neu} neue Vorlagen seit dem letzten Lauf, aber 0 Sidecars gelesen "
                       "(Docid-Ableitung oder Prefix verschoben?)")
        belege = s.get("belege_neu") or 0
        if belege >= LEER_MIN:
            if not (s.get("form_akteure") or 0) + (s.get("form_zahlen") or 0):
                out.append(f"{slug}: {belege} neue Belege, keiner parsebar (Beleg-Parser passt nicht mehr)")
            elif (s.get("rest_unparsed") or 0) / belege > REST_QUOTE:
                out.append(f"{slug}: {s['rest_unparsed']} von {belege} Belegen mit unverstandenem Rest")
    return out


def lauf_gesund(stats):
    return not befunde(stats)


# ---------------------------------------------------------------------------
# Messung gegen eine Liste bekannter Funde
# ---------------------------------------------------------------------------

def messen(kandidaten, records, pfad):
    """Abdeckung bekannter Funde (JSON unter `pfad`) durch Stufe 1: je Fund die
    Treffer an seinen Vorlagen."""
    fix = json.load(open(pfad, encoding="utf-8"))
    slugs = {f.get("slug") for f in fix.get("funde", []) if f.get("slug")} or set(fix.get("slugs") or [])
    nr_zu_id = {r.get("vorlagennummer"): r["id"] for r in records
                if not slugs or r.get("slug") in slugs}
    je_vorlage = {}
    for k in kandidaten:
        je_vorlage.setdefault(k["vorlage_id"], set()).add(k["signal"])
    zeilen = []
    for f in fix["funde"]:
        treffer = sorted({(n, s) for n in f["vorlagen"] for s in je_vorlage.get(nr_zu_id.get(n), ())})
        zeilen.append({"nr": f["nr"], "titel": f["titel"], "plan_91": f["plan_91"],
                       "treffer": [{"vorlage": n, "signal": s} for n, s in treffer],
                       "erwartet_fehlt": [e for e in f["erwartet"]
                                          if (e["vorlage"], e["signal"]) not in set(treffer)]})
    return {"funde": zeilen, "mit_treffer": sum(1 for z in zeilen if z["treffer"]),
            "von": len(zeilen)}


def _db_aus_manifest(s3):
    import build_fulltext_db as bfd
    pfad = bfd._fetch_current_db(s3, bfd._load_manifest(s3))
    if not pfad:
        raise SystemExit("keine FTS-DB im Manifest")
    return pfad


def main(argv=None):
    ap = argparse.ArgumentParser(description="Storyalarm Stufe 1 (Kandidaten, ohne Modell).")
    ap.add_argument("--slug", action="append", help="Kommune (mehrfach); Default STORYALARM_SLUGS")
    ap.add_argument("--since", help="Backfill ab Datum (YYYY-MM-DD): ignoriert gescannt und Altersbremse")
    ap.add_argument("--dry-run", action="store_true", help="nichts schreiben")
    ap.add_argument("--messen", metavar="FUNDE_JSON", help="Abdeckung einer Liste bekannter Funde (JSON) ausgeben")
    ap.add_argument("--kandidaten-nach", metavar="DIR", help="Kandidaten je Slug als JSON in DIR ablegen")
    ap.add_argument("--db", help="lokale FTS-DB statt der aktuellen aus dem Manifest")
    a = ap.parse_args(argv)
    slugs = a.slug or slugs_aus_env()
    if not slugs:
        raise SystemExit("keine Kommune: --slug oder STORYALARM_SLUGS setzen "
                         "(ab Werk ist der Storyalarm ohne Abdeckung)")
    s3 = s3util.get_client()
    db = a.db or _db_aus_manifest(s3)
    heute = dt.datetime.now(dt.timezone.utc).date().isoformat()
    quellen = lade_quellen(s3)
    stats = {}
    privat = None if a.dry_run else privat_bucket()
    ergebnis = run_stufe1(s3, db, heute, stats, slugs, privat=privat, quellen=quellen,
                          dry_run=a.dry_run, since=a.since, max_laufzeit_sec=0)
    if a.kandidaten_nach:
        os.makedirs(a.kandidaten_nach, exist_ok=True)
        for slug, ks in ergebnis.items():
            with open(os.path.join(a.kandidaten_nach, f"{slug}.json"), "w", encoding="utf-8") as f:
                json.dump(ks, f, ensure_ascii=False, indent=1)
    if a.messen:
        m = messen([k for ks in ergebnis.values() for k in ks], quellen["records"], a.messen)
        for z in m["funde"]:
            print(f"{z['nr']:>2} {str(z['plan_91']):<9} {z['titel'][:60]:<60} "
                  f"{', '.join(t['signal'] + ' ' + t['vorlage'] for t in z['treffer'])}")
        print(f"Funde mit Stufe-1-Treffer: {m['mit_treffer']} von {m['von']}")
        if not a.dry_run:
            s3util.put_bytes(privat, f"{MESSUNG_PREFIX}{heute}.json",
                             json.dumps(m, ensure_ascii=False).encode("utf-8"),
                             "application/json; charset=utf-8", cache_control="no-store")
    print(json.dumps({"gesund": stats.get("gesund"), "befunde": befunde(stats)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
