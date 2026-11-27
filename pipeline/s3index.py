"""Aggregierter S3-Index für die Web-App (data/explorer.json).

Die Web-App (Next.js auf Vercel) liest NICHT die lokale SQLite-DB, sondern eine
einzige aggregierte JSON-Datei aus S3 — ein Array mit genau einem schlanken
Eintrag pro Vorlage. So braucht der öffentliche Explorer nur einen GET, bleibt
schnell und zeigt neue Vorlagen automatisch, sobald der stündliche Lauf den
Index aktualisiert.

Datenfluss:
- Backfill (einmalig, lokal): build_s3_index.py schreibt den kompletten Index
  aus ratsmonitor.db.
- Laufend (stündliches Lambda): scrape_incremental.py ruft merge_new() mit den
  neu gefundenen Records auf -> read-merge-write auf data/explorer.json.

Der Merge ist fehlertolerant (wirft nie): ein fehlgeschlagener Index-Update darf
den Scraping-Lauf nicht abbrechen.
"""
import json

import beratungsfolge
import doktypen
import s3util
import store

# Einziger aggregierter Index, den die Web-App liest.
INDEX_KEY = "data/explorer.json"

# Schrumpf-Schutz für den Voll-Rebuild (s. repair): ein neu gebauter Index, der
# weniger als diesen Anteil des Bestands hätte, wird nicht geschrieben.
MIN_REBUILD_RATIO = 0.95

# Schlanke, fürs Frontend nötige Felder (PDF-Link bereits als öffentliche
# GCS-URL aufgelöst, damit die Web-App nichts über das Storage-Layout wissen muss).
INDEX_FIELDS = [
    "id", "slug", "stadt", "kommune", "vorlagennummer", "betreff", "dienststelle",
    "vorlagenart", "freigabedatum", "detail_url", "pdf_view_url",
    "dokumente", "beratungen",
]


def kommune_facette(rec: dict):
    """Kommune-Facette eines Records (Samtgemeinde-Split), nie leer.

    Reihenfolge: gesetzter Wert > Mitgliedsgemeinde aus dem Mandanten-Freitext >
    Portal-Stadt. Der mittlere Schritt ist der Grund, warum hier nicht schlicht
    auf `stadt` zurückgefallen wird: bei den Samtgemeinde-Portalen (EIN Slug für
    mehrere Räte) steckt die Mitgliedsgemeinde nur in der Dienststelle — ein
    Rückfall auf die Portal-Stadt machte aus einer Rieste-Vorlage eine der
    Samtgemeinde und zöge sie im Explorer unter den falschen Chip.

    `nur_mandant=True`, weil dasselbe Feld in den anderen RIS-Familien das
    Gremium trägt ("Rat der Gemeinde Musterdorf") — s. `doktypen`.
    """
    return rec.get("kommune") or doktypen.kommune_from_dienststelle(
        rec.get("dienststelle"), rec.get("stadt"), nur_mandant=True)


def heal_kommune(records) -> int:
    """Füllt leere `kommune`-Felder im Bestand auf (in-place); Zahl der Lücken.

    ADDITIV, nie ersetzend — wie der nächtliche Index-Rebuild: ein gefüllter Wert
    bleibt unangetastet. Nötig, weil `merge_new` Bestandseinträge nie wieder
    anfasst: die Alt-Einträge aus der Zeit vor dem Fallback in `to_index_record`
    trugen `kommune: null` und hätten es ohne diesen Pass für immer behalten.
    """
    n = 0
    for r in records:
        if not r.get("kommune"):
            neu = kommune_facette(r)
            if neu:
                r["kommune"] = neu
                n += 1
    return n


def _docs_for_index(rec: dict) -> list:
    """Dokument-Liste (Vorlage + Anlagen) mit öffentlicher GCS-URL fürs Frontend."""
    out = []
    for d in (rec.get("dokumente") or []):
        url = s3util.cdn_url(d.get("s3_key")) or d.get("pdf_url")
        if not url:
            continue
        out.append({"rolle": d.get("rolle"), "label": d.get("label"),
                    "url": url, "reihenfolge": d.get("reihenfolge")})
    return out


def _beratungen_for_index(rec: dict) -> list:
    """Projektion auf die Index-Felder — und der Ort, an dem die Beratungsfolge
    ihre Reihenfolge bekommt.

    OParl (`consultation[]`) kennt kein Reihenfolge-Feld, und cc-eGov liefert
    die Stationen tatsächlich ungeordnet (gemessen: die meisten mehrfach
    datierten Vorlagen eines solchen Portals nicht chronologisch). Die Ordnung
    steht bewusst NICHT im Sidecar: sie hängt am Terminstand, und der wächst
    nachts weiter. Hier dagegen läuft jeder Speiseweg vorbei — `to_index_record`
    beim Rebuild und `patch_beratungen` bei jedem Termin-/Ergebnis-Nachtrag —,
    also wird sie mit dem jeweils neuesten Stand neu abgeleitet.
    """
    keep = ("gremium", "sitzungsdatum", "status", "beschluss", "oeffentlich")
    stationen = rec.get("beratungen") or []
    if beratungsfolge.ist_ohne_quellordnung(stationen):
        stationen = beratungsfolge.ordne_ohne_quellordnung(stationen)
    return [{k: b.get(k) for k in keep} for b in stationen]


def to_index_record(rec: dict) -> dict:
    """Normalisiert einen DB-/Scraper-Record auf das schlanke Index-Schema."""
    slug = rec.get("slug")
    sid = rec.get("source_id")
    rid = rec.get("id") or (store.make_id(slug, sid) if slug and sid is not None else None)
    # PDF-Button zeigt auf die stabile GCS-Kopie, Fallback RIS-Original.
    pdf_view = s3util.cdn_url(rec.get("s3_key")) or rec.get("pdf_url")
    return {
        "id": rid,
        "slug": slug,
        "stadt": rec.get("stadt"),
        # Mitgliedskommune (Samtgemeinde-Aufsplittung); Fallback = Portal-Stadt.
        "kommune": kommune_facette(rec),
        "vorlagennummer": rec.get("vorlagennummer"),
        "betreff": rec.get("betreff"),
        "dienststelle": rec.get("dienststelle"),
        # 'Änderungsantrag' wird von den RIS nicht typisiert, steckt aber im
        # Titel -> am Index-Choke-Point ableiten (greift bei jedem Rebuild auch
        # rückwirkend, ohne Re-Scrape).
        "vorlagenart": doktypen.refine_vorlagenart(rec.get("vorlagenart"), rec.get("betreff")),
        "freigabedatum": rec.get("freigabedatum"),
        "detail_url": rec.get("detail_url"),
        "pdf_view_url": pdf_view,
        "dokumente": _docs_for_index(rec),
        "beratungen": _beratungen_for_index(rec),
    }


def load_records_from_gcs(s3, slugs, workers=16) -> list:
    """Liest die Metadaten-Sidecars `<slug>/meta/*.json` ALLER `slugs` aus GCS.

    Das ist die autoritative Quelle für einen Voll-Rebuild des Index: die Sidecars
    entstehen im selben Schritt wie das PDF (`scrape_incremental._meta_json`) und
    tragen alle Felder, die `to_index_record` braucht — inkl. `kommune`, das die
    alte DB-Quelle (`build_s3_index.FIELDS`) gar nicht mitlas.

    Wirft, wenn ein gelistetes Sidecar nicht lesbar ist: ein Rebuild darf lieber
    abbrechen als einen stillschweigend unvollständigen Index schreiben (der würde
    Vorlagen aus Explorer UND Volltextsuche entfernen).
    """
    from concurrent.futures import ThreadPoolExecutor

    keys = []
    for slug in slugs:
        prefix = f"{s3util.meta_prefix(slug)}/"
        keys += [b.name for b in s3.list_blobs(prefix=prefix) if b.name.endswith(".json")]

    def _load(key):
        rec = s3util.get_json(s3, key, default=None)
        if not isinstance(rec, dict):
            raise RuntimeError(f"Sidecar unlesbar oder kein JSON-Objekt: {key}")
        rec["_meta_key"] = key       # Herkunft, damit audit unverwertbare melden kann
        return rec

    with ThreadPoolExecutor(max_workers=workers) as ex:
        return list(ex.map(_load, keys))


def _stem(key: str):
    """Ordner-Stamm eines Vorlagen-Objekt-Keys, layout-unabhängig.

    `<slug>/vorlagen/<stem>.pdf` (Alt-Einzeldatei) und
    `<slug>/vorlagen/<stem>/00_vorlage.pdf` (Ordner-pro-Vorlage) liefern denselben
    Stamm — beide Layouts liegen im Bucket nebeneinander und viele Alt-Sidecars
    zeigen noch auf die Einzeldatei.
    """
    if "/vorlagen/" not in key:
        return None
    slug, rest = key.split("/vorlagen/", 1)
    if not rest:
        return None
    stem = rest.split("/", 1)[0]
    if "/" not in rest and stem.endswith(".pdf"):
        stem = stem[: -len(".pdf")]
    return f"{slug}/vorlagen/{stem}"


def _orphan_pdfs(s3, slugs, records) -> list:
    """Vorlagen-PDFs in GCS, die KEIN Sidecar referenziert (nach Ordner-Stamm)."""
    referenziert = set()
    for r in records:
        for key in [r.get("s3_key")] + [d.get("s3_key") for d in (r.get("dokumente") or [])]:
            st = _stem(key or "")
            if st:
                referenziert.add(st)
    vorhanden = set()
    for slug in slugs:
        for b in s3.list_blobs(prefix=f"{s3util.vorlagen_prefix(slug)}/"):
            if b.name.endswith(".pdf"):
                st = _stem(b.name)
                if st:
                    vorhanden.add(st)
    return sorted(vorhanden - referenziert)


def record_id(rec: dict):
    """Index-Identität eines Sidecar-Records (wie to_index_record sie bildet)."""
    rid = rec.get("id")
    if rid:
        return rid
    slug, sid = rec.get("slug"), rec.get("source_id")
    return store.make_id(slug, sid) if slug and sid is not None else None


def audit(s3, slugs, check_pdfs=False) -> dict:
    """Vergleicht die GCS-Sidecars mit `data/explorer.json`.

    Rückgabe: `{sidecars, index, missing_in_index, index_only, drift, records}`.
    `missing_in_index` = in GCS erfasst, aber im Explorer (und damit in der
    Volltextsuche, die ihre Vorlagen-Dokumente aus explorer.json zieht) unsichtbar.
    `index_only` = Karteileichen im Index ohne Sidecar in GCS.
    """
    alle = load_records_from_gcs(s3, slugs)
    records = [r for r in alle if record_id(r)]
    unusable = sorted(r.get("_meta_key") or "?" for r in alle if not record_id(r))
    sidecar_ids = {record_id(r) for r in records}
    index = load_index(s3)
    index_ids = {r.get("id") for r in index if r.get("id")}
    missing = sorted(sidecar_ids - index_ids)
    extra = sorted(index_ids - sidecar_ids)
    # Alt-Einträge ohne Kommune-Facette (Samtgemeinde-Filter + Kommunen-Kennzahl).
    # Nur die geprüften Slugs zählen, sonst meldete `--slug melle` fremde Lücken.
    geprüft = set(slugs)
    kommune_luecken = sum(1 for r in index
                          if not r.get("kommune") and r.get("slug") in geprüft)
    orphans = _orphan_pdfs(s3, slugs, records) if check_pdfs else []
    return {"sidecars": len(sidecar_ids), "index": len(index_ids),
            "missing_in_index": missing, "index_only": extra,
            "unusable": unusable, "orphan_pdfs": orphans,
            "kommune_luecken": kommune_luecken,
            "drift": bool(missing or extra or orphans or kommune_luecken),
            "records": records}


def _merge_fields(alt: dict, neu: dict) -> dict:
    """Feldweiser Merge für --force: der frisch aus dem Sidecar gebaute Eintrag
    gewinnt, aber ein leerer Wert überschreibt nie einen gefüllten Bestandswert."""
    out = dict(alt)
    for k, v in neu.items():
        if v not in (None, "", [], {}):
            out[k] = v
    return out


def _merged_index(bestehend: list, sidecar_records: list, force=False) -> list:
    """Bestehenden Index um die fehlenden Sidecar-Vorlagen ergänzen — additiv.

    KEIN Ersetzen: Sidecars sind nicht durchweg die reichste Quelle. Alt-Sidecars
    tragen teils leere `dokumente`/`beratungen` und noch den Alt-Layout-Key, während
    der Index-Eintrag (aus einem späteren Merge) Anlagen und Beratungsfolge kennt.
    Ein ersetzender Rebuild löschte die Anlagen-Links — und mit ihnen die Anlagen
    aus der Volltextsuche, die ihre Dokumente aus explorer.json zieht.

    Vorhandene Einträge bleiben deshalb unangetastet; fehlende kommen aus dem
    Sidecar dazu (dort ist es die einzige Quelle). Karteileichen im Index (kein
    Sidecar) werden NICHT gelöscht — es gibt legitime Alt-Bestände ohne
    verwertbares Sidecar; die meldet der Audit, entfernt werden sie von Hand.
    """
    out = {r.get("id"): r for r in bestehend if r.get("id")}
    for rec in sidecar_records:
        rid = record_id(rec)
        if not rid:
            continue
        if rid not in out:
            out[rid] = to_index_record(rec)
        elif force:
            # Ableitungen (refine_vorlagenart …) rückwirkend anwenden, ohne die
            # reicheren Bestandsfelder (dokumente/beratungen) zu verlieren.
            out[rid] = _merge_fields(out[rid], to_index_record(rec))
    return list(out.values())


def repair(s3, slugs, dry_run=False, force=False, check_pdfs=False,
           min_ratio=MIN_REBUILD_RATIO) -> dict:
    """Prüft auf Drift und schreibt den Index bei Bedarf komplett aus den Sidecars neu.

    Ohne Drift wird NICHT geschrieben (der Index behält seine Generation, das
    Frontend seinen Cache). `min_ratio` ist der Schrumpf-Schutz: würde der
    Neu-Aufbau den Index auf weniger als diesen Anteil des Bestands eindampfen,
    stimmt etwas mit der Quelle nicht (unvollständiges Listing, falscher Bucket,
    halb migrierter Bestand) — dann lieber gar nicht schreiben und melden, statt
    Vorlagen aus Explorer UND Volltextsuche zu löschen.
    """
    report = audit(s3, slugs, check_pdfs=check_pdfs)
    records = report.pop("records")
    report["repaired"] = False
    report["written"] = 0
    # Nur ID-Drift ist durch einen Rebuild heilbar. Waisen (PDF ohne Sidecar) haben
    # keine Metadaten -> nur melden, sonst schriebe der Nachtlauf ewig denselben Index.
    heilbar = bool(report["missing_in_index"] or report["index_only"]
                   or report["kommune_luecken"])
    if (not heilbar and not force) or dry_run:
        return report
    if report["index"] and len(records) < report["index"] * min_ratio:
        report["aborted"] = (f"Neu-Aufbau hätte {len(records)} statt {report['index']} "
                             f"Einträge (< {min_ratio:.0%}) — nicht geschrieben.")
        return report
    # Read-Modify-Write: der Merge sitzt IM mutator, damit ein paralleler
    # Schreiber (stündlicher Lauf) nicht überbügelt wird.
    report["written"] = _cas(s3, lambda idx: _merged_index(idx, records, force=force))
    report["repaired"] = True
    return report


def _sorted(records):
    # Neueste zuerst (gleiche Default-Sortierung wie der Explorer).
    return sorted(records, key=lambda r: (r.get("freigabedatum") or ""), reverse=True)


def load_index(s3) -> list:
    """Liest den aktuellen Index aus GCS (leere Liste, falls noch nicht vorhanden)."""
    data = s3util.get_json(s3, INDEX_KEY, default=[])
    return data if isinstance(data, list) else []


def write_index(s3, records) -> int:
    """Schreibt den kompletten Index UNBEDINGT nach GCS (Vollbau).

    Überschreibt, was gerade dasteht — richtig für einen Bestand, der von
    Grund auf neu erzeugt wurde, FALSCH für jedes Read-Modify-Write. Wer einen
    gelesenen Stand verändert, nimmt `_cas`: sonst macht der Upload die
    Änderung eines parallelen Schreibers still rückgängig.

    Heilt dabei leere `kommune`-Felder des Bestands (s. `heal_kommune`). Der
    Chokepoint sitzt bewusst hier: so kann kein Schreibweg einen Eintrag ohne
    Kommune-Facette hinterlassen. Ausgelöst wird er von beiden Seiten — vom
    stündlichen `merge_new` (sobald der Lauf überhaupt eine neue Vorlage findet)
    und vom Nacht-Rebuild, der die Lücken über `audit` als Drift sieht.
    """
    records = _fertig(records)
    body = json.dumps(records, ensure_ascii=False).encode("utf-8")
    s3util.put_bytes(s3, INDEX_KEY, body,
                     content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=60")
    _split_veroeffentlichen(s3, records)
    return len(records)


def _split_veroeffentlichen(s3, records) -> None:
    """Die Zeit-geteilte Ableitung fuer das Frontend nachziehen (s. s3split).

    Fehlertolerant wie `merge_new` selbst: `data/explorer.json` ist die
    Wahrheit und steht bereits; eine Anzeige-Ableitung darf einen Scrape-Lauf
    nie killen. Der naechste Lauf — spaetestens der Nachtlauf, der sie
    unbedingt erneuert — holt sie nach."""
    import s3split
    try:
        s3split.schreibe_explorer(s3, records)
    except Exception as e:  # noqa: BLE001
        print(f"[s3index] Zeit-Split fehlgeschlagen (ignoriert): {e!r}", flush=True)


def _fertig(records) -> list:
    """Sortieren + Kommune heilen — der Chokepoint, den beide Schreibwege teilen."""
    records = _sorted(records)
    geheilt = heal_kommune(records)
    if geheilt:
        print(f"[s3index] kommune ergänzt: {geheilt} Einträge", flush=True)
    return records


def _cas(s3, mutator, *, log=None):
    """Read-Modify-Write auf `data/explorer.json` MIT Precondition.

    `mutator(index_liste)` gibt die neue Liste zurück oder `None` für "nichts
    zu tun" (dann wird nicht geschrieben — der Index behält seine Generation
    und das Frontend seinen Cache). Rückgabe: Anzahl geschriebener Einträge,
    `None` wenn nichts geschrieben wurde.

    Ohne die Precondition machte der Zweite von zwei Schreibern die Änderung
    des Ersten still rückgängig; hier treffen stündlicher Lauf, Nacht-Rebuild
    und lokale Reparaturläufe aufeinander. Der mutator läuft bei einem
    Konflikt ein zweites Mal auf dem frischen Stand — er darf deshalb nichts
    ausserhalb hochzählen, ohne es zu Beginn zurückzusetzen.
    """
    def _inner(alt):
        neu = mutator(alt if isinstance(alt, list) else [])
        return None if neu is None else _fertig(neu)

    ergebnis = s3util.cas_update(
        s3, INDEX_KEY, _inner, default=[],
        cache_control="public, max-age=60", log=log, mit_generation=True)
    if ergebnis is None:
        return None                      # nichts geschrieben -> nichts abzuleiten
    geschrieben, generation = ergebnis
    import s3split
    s3split.nachziehen(s3, INDEX_KEY, geschrieben, generation, _split_veroeffentlichen)
    return len(geschrieben)


def patch_beratungen(s3, fixes: dict) -> int:
    """Ersetzt gezielt das Feld `beratungen` einzelner Index-Einträge.

    Der Rebuild-Merge ist additiv (`_merged_index`) und fasst Bestandseinträge
    nicht an — ein nachträglich im Sidecar ergänzter Sitzungstermin erreicht
    `data/explorer.json` also nie von selbst. Diese Funktion ist der gezielte
    Gegenpfad: nur das eine Feld, nur die genannten IDs, kein Voll-Rebuild.

    `fixes` ist `{index-id: beratungen}` mit den ROHEN Beratungen aus dem Sidecar;
    die Projektion auf die Index-Felder passiert hier (streift u.a. die internen
    Join-Schlüssel `_consultation`/`_meeting`). Ohne Treffer wird NICHT
    geschrieben: der Index behält seine Generation, das Frontend seinen Cache.
    """
    if not fixes:
        return 0
    zaehler = {}

    def mutator(idx):
        zaehler["n"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        for entry in idx:
            neu = fixes.get(entry.get("id"))
            if neu is None:
                continue
            entry["beratungen"] = _beratungen_for_index({"beratungen": neu})
            zaehler["n"] += 1
        return idx if zaehler["n"] else None

    _cas(s3, mutator)
    return zaehler.get("n", 0)


def patch_feld(s3, feld: str, fixes: dict) -> int:
    """Ersetzt gezielt EIN Feld einzelner Index-Einträge (Einmal-Reparatur).

    `fixes` ist `{index-id: (alt, neu)}`. Geschrieben wird nur, wo der Eintrag
    noch `alt` trägt: was ein anderer Lauf inzwischen gesetzt hat, bleibt.
    Ohne Treffer wird NICHT geschrieben (s. `patch_beratungen`).
    """
    if not fixes:
        return 0
    zaehler = {}

    def mutator(idx):
        zaehler["n"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        for entry in idx:
            alt_neu = fixes.get(entry.get("id"))
            if alt_neu and entry.get(feld) == alt_neu[0]:
                entry[feld] = alt_neu[1]
                zaehler["n"] += 1
        return idx if zaehler["n"] else None

    _cas(s3, mutator)
    return zaehler.get("n", 0)


def patch_kommune(s3, fixes: dict) -> int:
    """`kommune` nachziehen (s. `patch_feld`, `repair_kommune.py`)."""
    return patch_feld(s3, "kommune", fixes)

def _gleicher_inhalt(a: list, b: list) -> bool:
    """Dieselben Stationen, egal in welcher Reihenfolge?"""
    schluessel = lambda xs: sorted(json.dumps(x, sort_keys=True, ensure_ascii=False)
                                   for x in xs)
    return schluessel(a) == schluessel(b)


def ordne_bestand(s3, soll: dict) -> int:
    """Bringt die Beratungsfolge bestehender Index-Einträge in die Ordnung von
    `_beratungen_for_index` — und tut sonst nichts.

    **Warum es das gibt.** Die Ordnung entsteht am Choke-Point, also nur, wenn
    ein Speiseweg den Eintrag anfasst. Der Altbestand wird nie wieder
    angefasst: in einem OParl-Portal standen deshalb Hunderte Vorlagen noch in
    OParl-Reihenfolge, der nichtöffentliche Verwaltungsausschuss hinter der
    Ratsentscheidung, die er vorbereitet.

    `soll` ist `{index-id: rohe Beratungen aus dem Sidecar}`. Das Sidecar wird
    gebraucht, weil nur es weiß, ob die Quelle eine Reihenfolge hat, und weil
    die consultation-IDs die Reihenfolge undatierter Stationen entscheiden.

    **Reine Umordnung.** Geschrieben wird nur, wenn der Index dieselben
    Stationen trägt wie die Ableitung aus dem Sidecar, nur anders sortiert.
    Weicht der Inhalt ab, bleibt der Eintrag stehen (das ist ein Fall für
    `patch_beratungen`, nicht für eine Reparatur der Reihenfolge). Ohne
    Änderung wird NICHT geschrieben.
    """
    if not soll:
        return 0
    zaehler = {}

    def mutator(idx):
        zaehler["n"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        for entry in idx:
            roh = soll.get(entry.get("id"))
            if roh is None:
                continue
            alt = entry.get("beratungen") or []
            neu = _beratungen_for_index({"beratungen": roh})
            if neu != alt and _gleicher_inhalt(neu, alt):
                entry["beratungen"] = neu
                zaehler["n"] += 1
        return idx if zaehler["n"] else None

    _cas(s3, mutator)
    return zaehler.get("n", 0)


def merge_new(s3, new_records) -> int | None:
    """Merged neue Records idempotent (per id) in den S3-Index (read-merge-write).

    Fehlertolerant: Schlägt der Update fehl, wird das geloggt und None zurück-
    gegeben — der Scraping-Lauf läuft normal weiter.
    """
    zaehler = {}

    def mutator(existing):
        zaehler["added"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        by_id = {r.get("id"): r for r in existing if r.get("id")}
        for rec in new_records:
            ir = to_index_record(rec)
            if not ir["id"]:
                continue
            if ir["id"] not in by_id:
                zaehler["added"] += 1
            by_id[ir["id"]] = ir
        return list(by_id.values())

    try:
        n = _cas(s3, mutator)
        print(f"[s3index] {INDEX_KEY}: {n} Einträge "
              f"({zaehler.get('added', 0)} neu)", flush=True)
        return n
    except Exception as e:  # noqa: BLE001 - Index-Update darf den Lauf nie killen
        print(f"[s3index] Merge fehlgeschlagen (ignoriert): {e!r}", flush=True)
        return None
