"""Entkoppelter Pass, der per OpenAI (Modell: llm.STELLEN["entitaeten"])
Entitäten aus den Volltext-Sidecars extrahiert und das Themen-Register in GCS pflegt (Feature „Themen").

Zwei Schichten (s. entities_merge):
  1. data/entities-raw.json — idempotenter LLM-Cache: je text_key EINE Extraktion,
     bereits vorhandene Keys werden NIE erneut extrahiert (wie data/summaries.json).
  2. Register — bei JEDEM Lauf komplett deterministisch aus raw + Doc-Metadaten
     neu gebaut (entities_merge.build_registry): data/entities-index.json,
     data/entities/<id>.json (Detail je Entität, on-demand), data/entities-bydoc.json
     (Chips + PDF-Viewer). Merge-Verbesserungen wirken so rückwirkend ohne
     neue LLM-Kosten.

Dokumentmenge: Vorlagen+Anlagen aus explorer.json (via build_fulltext_db._iter_docs)
plus Sitzungsdokumente aus sitzungen.json — jeweils im --since-Fenster (Default
heute−60 Tage; Vorlagen nach freigabedatum, Sitzungsdocs nach sitzungsdatum),
nur mit brauchbarem Sidecar (>= 400 Bytes) und ohne Plan-/Karten-Anlagen
(Label-/Docid-Skip-Regex — Lagepläne etc. enthalten keinen Fließtext).

Aufruf: Standalone-CLI (Backfill/Cron), Muster build_summaries.py.
"""

import argparse
import concurrent.futures as futures
import datetime as dt
import json
import os
import re
import urllib.parse
import urllib.request

from google.api_core import exceptions as gexc

import build_fulltext_db as ftidx
import entities_merge
import entities_prompt
import llm
import openai_entities
import s3util

RAW_KEY = "data/entities-raw.json"
INDEX_KEY = "data/entities-index.json"
BYDOC_KEY = "data/entities-bydoc.json"
DETAIL_PREFIX = "data/entities/"
PERSONEN_INDEX_KEY = "data/personen-index.json"

# Default-Fenster: die letzten 60 Tage (wie das Scrape-Fenster).
SINCE_DAYS = 60
WORKERS = 6
# Den LLM-Cache nach je N frischen Extraktionen zwischenspeichern: crash-sicher
# genug, ohne nach JEDEM Doc das ganze raw-File hochzuladen (O(n²)-Uploads).
FLUSH_EVERY = 25
# Begrenzte Retries beim bedingten raw-Flush (Lost-Update-Schutz): mehr als ein
# paar Konflikte in Folge deuten auf einen Dauer-Schreiber -> lieber abbrechen.
RAW_WRITE_RETRIES = 5

# Sidecars unter dieser Größe (Bytes) enthalten keinen extrahierbaren Fließtext
# (Deckblätter, OCR-Reste) -> kein LLM-Call.
MIN_SIDECAR_BYTES = 400
# Plan-/Karten-Anlagen (Label ODER Docid): reine Zeichnungen ohne Fließtext,
# deren OCR-Text nur Koordinaten/Legenden liefert -> überspringen.
_SKIP_RE = re.compile(
    r"lageplan|bersichtsplan|planzeichnung|luftbild|karte\b|kartierung"
    r"|biotoptypen|flurkarte|abgrenzungsplan|\bvep\b", re.IGNORECASE)


def pdf_key_from_url(url):
    """GCS-Objekt-Key (unquoted, ohne Bucket-Prefix) aus einer dokumente[].url.

    Exakt das, was der PDF-Viewer (/pdf?src=…) nach resolvePdfSrc als Pfad sieht
    — der Schlüssel von data/entities-bydoc.json. None für fremde URLs
    (RIS-Original statt GCS-Kopie) — solche Docs bleiben ohne bydoc-Eintrag.
    """
    prefix = f"{s3util.PUBLIC_BASE}/"
    if not url or not url.startswith(prefix):
        return None
    return urllib.parse.unquote(url[len(prefix):])


def _vorlage_meta(rec: dict, doc: dict) -> dict:
    """Doc-Metadaten (Schema von entities/<id>.json -> docs[]) einer Vorlage/Anlage."""
    url = doc.get("url")
    return {"pdf_key": pdf_key_from_url(url), "pdf_url": url,
            "slug": rec.get("slug"), "stadt": rec.get("stadt"),
            "kommune": rec.get("kommune") or rec.get("stadt"),
            "datum": rec.get("freigabedatum"), "betreff": rec.get("betreff"),
            "label": doc.get("label"), "rolle": doc.get("rolle"),
            "art": "vorlage", "vorlage_id": rec.get("id"),
            "vorlagennummer": rec.get("vorlagennummer"),
            "sitzung_id": None, "gremium": None}


def _sitzung_meta(s: dict, d: dict) -> dict:
    """Doc-Metadaten eines Sitzungsdokuments (Protokoll/BÜ/TO aus sitzungen.json)."""
    url = d.get("url")
    return {"pdf_key": pdf_key_from_url(url), "pdf_url": url,
            "slug": s.get("slug"), "stadt": s.get("stadt"),
            "kommune": s.get("kommune") or s.get("stadt"),
            "datum": s.get("sitzungsdatum"), "betreff": None,
            "label": d.get("label") or d.get("doktyp"), "rolle": d.get("doktyp"),
            "art": "sitzung", "vorlage_id": None, "vorlagennummer": None,
            "sitzung_id": s.get("id"), "gremium": s.get("gremium")}


def enumerate_docs(records: list, sitzungen: list, sidecar_sizes: dict, *,
                   since: str, slug: str = None) -> dict:
    """{text_key: Doc-Metadaten} aller Kandidaten im --since-Fenster.

    Quellen: Vorlagen+Anlagen aus explorer.json (build_fulltext_db._iter_docs,
    dedupliziert über die PDF-URL) + Sitzungsdokumente aus sitzungen.json.
    Filter: Datum >= since (Vorlagen freigabedatum, Sitzungsdocs sitzungsdatum;
    ohne Datum -> raus), Sidecar vorhanden + >= MIN_SIDECAR_BYTES, keine
    Plan-/Karten-Anlage (_SKIP_RE auf Label + Docid) und nur PDFs mit
    GCS-Objekt-Key (pdf_key = bydoc-Schlüssel).
    """
    out = {}

    def add(text_key, docid, label, datum, meta):
        if not datum or datum < since:
            return
        if _SKIP_RE.search(label or "") or _SKIP_RE.search(docid):
            return
        if (sidecar_sizes.get(text_key) or 0) < MIN_SIDECAR_BYTES:
            return
        if not meta["pdf_key"]:
            return
        out.setdefault(text_key, meta)

    for rec, doc in ftidx._iter_docs(records, slug_filter=slug):
        docid = ftidx._docid_from_url(rec, doc)
        add(ftidx._text_key(rec.get("slug") or "", docid), docid,
            doc.get("label"), rec.get("freigabedatum"), _vorlage_meta(rec, doc))

    for s in sitzungen:
        sslug = s.get("slug") or ""
        if slug and sslug != slug:
            continue
        for d in (s.get("dokumente") or []):
            key = pdf_key_from_url(d.get("url"))
            if not key:
                continue
            docid = ftidx._session_docid(key, sslug)
            add(ftidx._text_key(sslug, docid), docid,
                d.get("label") or d.get("doktyp"), s.get("sitzungsdatum"),
                _sitzung_meta(s, d))
    return out


def _load_sitzungen_strict() -> list:  # http-konvention: eigener Bucket
    """data/sitzungen.json per HTTPS-GET — HART: jeder Ladefehler wirft.

    Bewusst NICHT ftidx._load_sitzungen (das schluckt jeden Fehler zu []):
    ein transienter Fehler würde hier das voll überschreibende Register
    schrumpfen — Sitzungs-Entitäten fielen aus Index/bydoc, ihre Detail-JSONs
    würden als Orphans gelöscht. Lieber den Lauf abbrechen (kein Register-Write)
    als ein kaputtes Register publizieren. Cache-Buster wie bei ftidx.
    """
    url = (f"{ftidx.SESSIONS_URL}"
           f"?_cb={int(dt.datetime.now(dt.timezone.utc).timestamp())}")
    with urllib.request.urlopen(url, timeout=ftidx.DOWNLOAD_TIMEOUT) as r:
        data = json.loads(r.read())
    return data if isinstance(data, list) else []


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _default_since(today: dt.date = None) -> str:
    """Default-Fenster-Start: heute − SINCE_DAYS (ISO-Datum)."""
    today = today or dt.date.today()
    return (today - dt.timedelta(days=SINCE_DAYS)).isoformat()


def _read_text(s3, text_key: str) -> str:
    """Text-Sidecar aus GCS lesen ('' wenn nicht vorhanden/leer)."""
    blob = s3.get_blob(text_key)
    if blob is None:
        return ""
    return blob.download_as_bytes().decode("utf-8", "replace")


def _put_json(s3, key: str, obj, *, if_generation_match=None) -> None:
    s3util.put_bytes(
        s3, key, json.dumps(obj, ensure_ascii=False).encode("utf-8"),
        content_type="application/json; charset=utf-8",
        cache_control="public, max-age=300",
        if_generation_match=if_generation_match)


def _write_raw(s3, raw_docs: dict, log=print) -> None:
    """LLM-Cache hochladen — verlustfrei gegen parallele Läufe (Lost Update).

    Read-Merge-Write MIT Precondition: frisch lesen (inkl. GCS-Generation),
    fremde text_keys behalten (unsere Extraktionen gewinnen je Key) und mit
    if_generation_match der gelesenen Generation schreiben. Schreibt ein
    anderer Lauf zwischen GET und PUT, wirft GCS PreconditionFailed -> erneut
    lesen+mergen (begrenzt auf RAW_WRITE_RETRIES, dann Fehler statt Endlosschleife).
    """
    last = None
    for _ in range(RAW_WRITE_RETRIES):
        fresh, generation = s3util.get_json_with_generation(s3, RAW_KEY,
                                                            default=None)
        merged = dict(((fresh or {}).get("docs")) or {})
        merged.update(raw_docs)
        try:
            _put_json(s3, RAW_KEY,
                      {"prompt_version": entities_prompt.PROMPT_VERSION,
                       "model": openai_entities._model(),
                       "docs": merged},
                      if_generation_match=generation)
            return
        except gexc.PreconditionFailed as exc:
            last = exc
            log("[entities] entities-raw.json parallel geändert "
                "-> erneut lesen+mergen")
    raise RuntimeError(
        f"entities-raw.json: Schreib-Konflikt nach {RAW_WRITE_RETRIES} "
        f"Versuchen nicht auflösbar") from last


def _write_registry_s3(s3, index_obj, details, bydoc_obj, log=print) -> None:
    """Register nach GCS — Publikations-Reihenfolge ist Konsistenz-kritisch:
    ERST alle Detail-Files (sequenzielle PUTs über tausende Entitäten =
    Minuten-Fenster), DANN Index+bydoc (ab jetzt werden die Details verlinkt,
    sie existieren schon -> kein 404-Fenster; ein Crash davor lässt das alte
    Register intakt), ZULETZT verwaiste data/entities/<id>.json löschen
    (Entität ist nicht mehr gelistet -> Löschung gefahrlos)."""
    for eid, obj in details.items():
        _put_json(s3, f"{DETAIL_PREFIX}{eid}.json", obj)
    _put_json(s3, INDEX_KEY, index_obj)
    _put_json(s3, BYDOC_KEY, bydoc_obj)
    wanted = {f"{DETAIL_PREFIX}{eid}.json" for eid in details}
    for blob in list(s3.list_blobs(prefix=DETAIL_PREFIX)):
        if blob.name in wanted:
            continue
        try:
            blob.delete()
            log(f"[entities] verwaist gelöscht: {blob.name}")
        except Exception as e:  # noqa: BLE001 - Aufräumen darf den Lauf nie killen
            log(f"[entities] Orphan-Löschung fehlgeschlagen {blob.name}: {e!r}")


def _write_registry_local(out_dir: str, index_obj, details, bydoc_obj) -> None:
    """Register in ein lokales Verzeichnis (Frontend-Dev, ENTITIES_LOCAL_DIR):
    <dir>/entities-index.json, <dir>/entities-bydoc.json, <dir>/entities/<id>.json."""
    os.makedirs(os.path.join(out_dir, "entities"), exist_ok=True)
    def write(path, obj):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=1)
    write(os.path.join(out_dir, "entities-index.json"), index_obj)
    write(os.path.join(out_dir, "entities-bydoc.json"), bydoc_obj)
    for eid, obj in details.items():
        write(os.path.join(out_dir, "entities", f"{eid}.json"), obj)


def run(s3=None, *, records=None, sitzungen=None, personen=None, since=None,
        limit=None, slug=None, dry_run=False, workers=WORKERS, local_out=None,
        now=None, extract=None, log=print) -> dict:
    """Extrahiert fehlende Entitäten und baut/schreibt das komplette Register.

    records/sitzungen/personen/extract/now sind injizierbar (Tests); im Betrieb
    kommen sie aus explorer.json/sitzungen.json/personen-index.json bzw.
    openai_entities. Bereits in data/entities-raw.json gecachte text_keys gehen
    NIE erneut ans LLM. Einzelne LLM-Fehler werden gezählt und beim nächsten
    Lauf erneut versucht. Gibt Statistik inkl. Token-Usage/Kosten zurück.
    """
    s3 = s3 or s3util.get_client()
    if records is None:
        records = ftidx._load_explorer()
    if sitzungen is None:
        sitzungen = _load_sitzungen_strict()
    if personen is None:
        personen = s3util.get_json(s3, PERSONEN_INDEX_KEY, default=[]) or []
    extract = extract or openai_entities.extract_entities
    now = now or _now_iso()
    since = since or _default_since()

    slugs = sorted({r.get("slug") for r in records if r.get("slug")} |
                   {s.get("slug") for s in sitzungen if s.get("slug")})
    sizes = ftidx._sidecar_sizes(s3, slugs)
    # doc_meta IMMER voll enumerieren (ohne slug): das Register wird bei jedem
    # Lauf komplett überschrieben — eine slug-verengte Enumeration würde die
    # Entitäten aller anderen Kommunen aus Index/bydoc werfen und deren
    # Detail-JSONs als Orphans löschen. --slug verengt NUR die Extraktion (todo).
    doc_meta = enumerate_docs(records, sitzungen, sizes, since=since)

    raw = s3util.get_json(s3, RAW_KEY, default=None) or {}
    raw_docs = dict(raw.get("docs") or {})

    # Neueste zuerst (bei --limit zählt das Aktuellste), deterministisch.
    todo = sorted((k for k in doc_meta if k not in raw_docs
                   and (not slug or doc_meta[k].get("slug") == slug)),
                  key=lambda k: (doc_meta[k].get("datum") or "", k), reverse=True)
    if limit:
        todo = todo[:limit]

    stats = {"candidates": len(doc_meta), "todo": len(todo),
             "cached": sum(1 for k in doc_meta if k in raw_docs),
             "extracted": 0, "skipped_no_text": 0, "errors": 0,
             "usage": {"prompt_tokens": 0, "completion_tokens": 0},
             "cost_usd": 0.0, "entities": 0}

    if dry_run:
        for k in todo:
            log(f"[entities]  todo   {k}")
        log(f"[entities] dry-run: {stats['todo']} zu extrahieren, "
            f"{stats['cached']} im Cache — nichts geschrieben.")
        return stats

    def work(text_key):
        text = _read_text(s3, text_key)
        if not text.strip():
            return text_key, None, None
        ents, usage = extract(text, stadt=doc_meta[text_key].get("stadt"))
        return text_key, ents, usage

    dirty = 0
    # try/finally: bezahlte Extraktionen auch bei spätem Crash/hartem Abbruch
    # (BaseException wie KeyboardInterrupt, die das except unten bewusst nicht
    # fängt) noch in den Cache flushen — sonst kosten sie beim Retry erneut.
    try:
        with futures.ThreadPoolExecutor(max_workers=workers) as ex:
            futs = {ex.submit(work, k): k for k in todo}
            for fut in futures.as_completed(futs):
                key = futs[fut]
                try:
                    text_key, ents, usage = fut.result()
                except Exception as exc:  # noqa: BLE001 - auch GCS-/sonstige Worker-Fehler zählen wie LLM-Fehler (Retry im nächsten Lauf), nie den Lauf crashen
                    stats["errors"] += 1
                    log(f"[entities]  ERROR  {key}: {exc!r}")
                    continue
                if ents is None:
                    # Noch kein (OCR-)Text -> überspringen; nächster Lauf holt es nach.
                    stats["skipped_no_text"] += 1
                    continue
                raw_docs[text_key] = {"entities": ents, "extracted_at": now,
                                      "usage": usage}
                stats["extracted"] += 1
                stats["usage"]["prompt_tokens"] += usage.get("prompt_tokens") or 0
                stats["usage"]["completion_tokens"] += usage.get("completion_tokens") or 0
                log(f"[entities]  ok     {text_key} ({len(ents)} Entitäten)")
                dirty += 1
                if dirty >= FLUSH_EVERY:
                    _write_raw(s3, raw_docs, log=log)
                    dirty = 0
    finally:
        if dirty:
            _write_raw(s3, raw_docs, log=log)

    # Register bei JEDEM Lauf deterministisch neu bauen (Merge-Verbesserungen
    # wirken rückwirkend, raw bleibt reiner LLM-Cache).
    index_obj, details, bydoc_obj = entities_merge.build_registry(
        raw_docs, doc_meta, personen, generated_at=now, since=since)
    stats["entities"] = len(index_obj["entities"])
    if local_out:
        # Frontend-Dev: Register lokal STATT nach GCS (Live-Daten unangetastet).
        _write_registry_local(local_out, index_obj, details, bydoc_obj)
    else:
        _write_registry_s3(s3, index_obj, details, bydoc_obj, log=log)

    usage = stats["usage"]
    # Preis des tatsächlich benutzten Modells (llm.PREISE_JE_M); ein
    # unbekanntes Modell weist keine Kosten aus, statt falsche zu nennen.
    modell = openai_entities._model()
    preis_in, preis_out = llm.PREISE_JE_M.get(modell, (None, None))
    stats["cost_usd"] = None if preis_in is None else round(
        (usage["prompt_tokens"] * preis_in
         + usage["completion_tokens"] * preis_out) / 1e6, 6)
    log(f"[entities] Docs: {stats['candidates']} Kandidaten, "
        f"{stats['extracted']} neu extrahiert, {stats['cached']} im Cache, "
        f"{stats['skipped_no_text']} ohne Text, {stats['errors']} Fehler")
    kosten = ("Preis unbekannt" if stats["cost_usd"] is None else
              f"${stats['cost_usd']:.4f} (${preis_in}/M in, ${preis_out}/M out)")
    log(f"[entities] Tokens: {usage['prompt_tokens']} input, "
        f"{usage['completion_tokens']} output, {modell} -> {kosten}")
    log(f"[entities] Register: {stats['entities']} Entitäten, "
        f"{len(bydoc_obj['docs'])} Docs mit Einträgen")
    return stats


def _run_failed(stats: dict) -> bool:
    """Exit-Code-Regel: einzelne LLM-Fehler tolerieren (Retry im nächsten Lauf),
    fehlschlagen NUR, wenn alle Calls scheiterten (systematischer Ausfall —
    kein Key, OpenAI down)."""
    return bool(stats.get("errors")) and not stats.get("extracted")


def _iso_date(value: str) -> str:
    """argparse-Typ für --since: nur echte ISO-Daten (YYYY-MM-DD) durchlassen.

    Das Fenster wird lexikographisch verglichen — ein Nicht-ISO-Datum wie
    '09.05.2026' würde es still deaktivieren (jedes ISO-Datum ist "größer")
    und einen Voll-Archiv-LLM-Lauf auslösen. Lieber sofort am Parser scheitern.
    """
    try:
        return dt.date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"kein ISO-Datum (YYYY-MM-DD): {value!r}") from exc


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Entitäten-Register (Feature „Themen“) per OpenAI bauen/pflegen.")
    ap.add_argument("--since", default=None, type=_iso_date, metavar="YYYY-MM-DD",
                    help=f"Fenster-Start (Default: heute − {SINCE_DAYS} Tage).")
    ap.add_argument("--limit", type=int, default=None,
                    help="höchstens N fehlende Extraktionen pro Lauf.")
    ap.add_argument("--workers", type=int, default=WORKERS,
                    help=f"parallele LLM-Calls (Default {WORKERS}).")
    ap.add_argument("--slug", default=None, help="nur diese Kommune.")
    ap.add_argument("--local-out", default=None, metavar="DIR",
                    help="Register-Artefakte in DIR statt nach GCS schreiben "
                         "(Frontend-Dev; der LLM-Cache geht weiter nach GCS).")
    ap.add_argument("--dry-run", action="store_true",
                    help="nur zählen/auflisten, kein LLM-Call, nichts schreiben.")
    args = ap.parse_args()
    stats = run(since=args.since, limit=args.limit, slug=args.slug,
                dry_run=args.dry_run, workers=args.workers,
                local_out=args.local_out)
    print(f"[entities] fertig: {stats}", flush=True)
    return 1 if _run_failed(stats) else 0


if __name__ == "__main__":
    raise SystemExit(main())
