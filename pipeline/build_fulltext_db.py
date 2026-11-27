"""Baut den client-abfragbaren Volltext-Index (data/fulltext.db) in GCS.

ENTKOPPELT vom Live-Scraper: liest die bereits in GCS liegenden PDFs (nicht das
RIS), extrahiert ihre Textebene, legt idempotente Text-Sidecars an und baut
daraus eine SQLite-FTS5-Datenbank, die das Frontend per HTTP-Range-Requests
(sql.js-httpvfs o.ä.) direkt abfragt.

Ablauf:
  1. data/explorer.json aus GCS laden (öffentliche URL).
  2. Pro Dokument (Haupt-Vorlage + jede Anlage, dedupliziert über die URL):
     stabilen text_key = <slug>/text/<docid>.txt herleiten. Existiert das
     Sidecar schon (und --all erzwingt keine Neu-Extraktion) -> überspringen.
     Sonst PDF von seiner öffentlichen GCS-URL laden, Text extrahieren +
     normalisieren, Sidecar hochladen. Nicht brauchbarer Text (Bild-Scans,
     ~28% der Anlagen) -> leeres Sidecar + als 'ocr_pending' vermerkt, NICHT
     indexiert.
  3. FTS5-DB exakt nach dem verifizierten Rezept bauen (page_size=1024, muss
     dem requestChunkSize des Clients entsprechen; DELETE-Journal; content-
     Tabelle docs + externe FTS docs_fts; optimize; VACUUM als letztes).
  4. DB content-gehasht nach data/fulltext-<hash>.db hochladen (OHNE gzip! das
     bricht HTTP-Range-Requests), cache-control public, max-age=300.
     Daneben data/fulltext-<hash>.db.zst (zstd -3, ~1/3 der Bytes) für den
     Kaltstart des Such-Dienstes; ein Fehler dabei kostet nur die Kopie.
  5. Manifest data/search-manifest.json schreiben (zeigt aufs aktuelle DB-
     Objekt -> Cache-Busting fürs Frontend). Alte DB-Objekte bleiben liegen
     (in-flight-Clients nicht brechen).

Fehlertolerant + geschwätzig ([fulltext] ...), niedrige Download-Concurrency
mit Timeout + skip-on-error (nie hängen).

CLI: build_fulltext_db.py [--all] [--limit N] [--slug SLUG] [--dry-run]
  --all      Text-Sidecars neu extrahieren (Cache ignorieren) und alle
             Kommunen indexieren.
  --limit N  nur die ersten N Dokumente verarbeiten (Test/Smoke).
  --slug S   nur eine Kommune indexieren.
  --dry-run  nur anzeigen, was passieren würde; kein Upload/DB-Schreiben.
"""
import argparse
import concurrent.futures as futures
import datetime as dt
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import urllib.request

import dokument_abruf
import s3util
import s3index
import s3split
import beratungstermine
import sitzungszeiten
import pdftext
import healthcheck as hc
import pingwache

# Öffentlicher Index, aus dem wir die zu indexierenden Dokumente ziehen.
EXPLORER_URL = f"{s3util.PUBLIC_BASE}/data/explorer.json"
# Sitzungs-Index (Protokolle/Beschlussübersichten/TO). Anreicherung (Gremium/Datum)
# der physisch im Bucket liegenden Sitzungs-PDFs; s. s3sitzungen.py.
SESSIONS_URL = f"{s3util.PUBLIC_BASE}/data/sitzungen.json"
MANIFEST_KEY = "data/search-manifest.json"

# Fallback-DB des Frontends (fulltext-worker.ts) — NIE prunen.
PROTO_DB_KEY = "data/fulltext-proto.db"
_EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)

# page_size MUSS dem requestChunkSize des Clients entsprechen (sql.js-httpvfs).
PAGE_SIZE = 1024

DOWNLOAD_TIMEOUT = 30  # Sekunden pro PDF-Download
WORKERS = int(os.environ.get("FULLTEXT_WORKERS", "4"))
# Hartes Timeout pro PDF-Extraktion. pdftext.extract_text kappt CPU-gebundene
# pdfminer-Hänger (pathologische Scan-PDFs) per Subprozess-Kill ab, damit EIN
# hängendes PDF den Lauf nicht blockiert.
# 240 s statt früher 60 s, weil der Seitendeckel von 15 auf 60 Seiten gestiegen
# ist (pdftext.DEFAULT_MAXPAGES). Zu knapp bemessen ist der Timeout aktiv
# schädlich: der Kill liefert "" -> leeres Sidecar -> das Dokument gilt als
# Bild-Scan und wandert unnötig an Document AI.
EXTRACT_TIMEOUT = int(os.environ.get("FULLTEXT_EXTRACT_TIMEOUT", "240"))

# --- Inkrementell vs. voller Rebuild --------------------------------------
# Der stündliche Job hängt nur neue/frisch-brauchbare Dokumente an die
# bestehende DB an (append). Damit die Datei durch die Inserts nicht
# fragmentiert, wird alle REBUILD_EVERY Läufe stattdessen von Grund auf neu
# gebaut (Rebuild inkl. VACUUM). Der Zähler dafür lebt im Manifest.
REBUILD_EVERY = int(os.environ.get("FULLTEXT_REBUILD_EVERY", "24"))
# Deckel, wie viele GENUIN NEUE PDFs (noch kein Sidecar) ein einzelner Lauf
# extrahiert. Schützt das 900s-Job-Budget vor einem Ansturm; ein Rückstand
# drainiert über die Folgeläufe. Für manuelle Voll-Läufe (--all) unbegrenzt.
MAX_EXTRACT = int(os.environ.get("FULLTEXT_MAX_EXTRACT", "80"))
# Wie viele content-gehashte DB-Objekte in GCS behalten werden (die neuesten).
# Bei stündlichem Cadence fielen sonst ~24 Alt-DBs/Tag an; in-flight-Clients
# bekommen mit >1 trotzdem einen Puffer.
KEEP_DBS = int(os.environ.get("FULLTEXT_KEEP", "3"))
# zstd-Stufe der komprimierten Kopie data/fulltext-<hash>.db.zst, die der
# Such-Dienst beim Kaltstart lädt (GCS→Cloud Run deckelt bei ~60–70 MiB/s je
# Instanz, also zählt jedes MiB). Gemessen 2026-09-24 an der 966-MiB-DB (Mac,
# ein Thread): Stufe 1 340 MiB / 1,5 s, **3 304 MiB / 2,4 s**, 5 291 MiB / 4,5 s,
# 9 272 MiB / 9,1 s, 12 267 MiB / 19,6 s; Entpacken jeweils 0,7 s. Ab Stufe 3
# kostet jedes gesparte MiB beim Download (~15 ms) ein Vielfaches an
# Kompressionszeit in JEDEM Append. Long-Distance-Matching (277 MiB) braucht ein
# 128-MiB-Fenster, im 2-GiB-Job neben der DB im tmpfs zu knapp.
ZST_LEVEL = int(os.environ.get("FULLTEXT_ZST_LEVEL", "3"))
# Pfad der zuletzt von `run` gebauten und hochgeladenen DB (lokal, tmpfs). Der
# Storyalarm-Pass liest seine Texte daraus, statt die DB ein zweites Mal zu laden.
LETZTE_DB = None


def _decide_mode(manifest: dict, *, force_rebuild: bool, rebuild_every: int) -> str:
    """Wählt 'append' oder 'rebuild' anhand des Manifest-Stands.

    rebuild, wenn erzwungen ODER kein anhängbarer Vorzustand existiert (kein
    Manifest / kein db-Key) ODER der Append-Zähler die Schwelle erreicht hat.
    Sonst append (Regelfall).
    """
    if force_rebuild:
        return "rebuild"
    if not manifest or not manifest.get("db"):
        return "rebuild"
    if manifest.get("appends_since_full", 0) >= rebuild_every:
        return "rebuild"
    return "append"


def _interleave(a, b):
    """Round-Robin-Mix zweier Kandidaten-Listen (a=Vorlagen, b=Sitzungen).

    Der append-Deckel (_cap_extractions) nimmt nur die ersten max_extract. Würden
    Sitzungs-Extrakte einfach HINTER die Vorlagen konkateniert, drängte ein
    Vorlagen-Rückstand (>= Deckel) die Sitzungen dauerhaft hinter den Deckel — sie
    bekämen im stündlichen Lauf nie ein Sidecar (erst der nächtliche, ungedeckelte
    Rebuild). Das Mischen gibt beiden Quellen im gedeckelten Lauf einen Anteil."""
    out = []
    for i in range(max(len(a), len(b))):
        if i < len(a):
            out.append(a[i])
        if i < len(b):
            out.append(b[i])
    return out


def _cap_extractions(ext_all, mode, max_extract):
    """Wie viele 'extract'-Kandidaten (sidecar-lose Docs) dieser Lauf anfasst.

    append (stündlich): auf max_extract gedeckelt — schützt Budget/Latenz. Weil die
    Kandidaten neueste-zuerst sortiert sind, würde ein DAUERHAFTER Rückstand > Deckel
    die älteste Spitze aushungern (nie ein Sidecar -> der OCR-Job sieht sie nie).
    rebuild (nächtlich, off-hours): UNGEDECKELT — der Reconciler legt für JEDEN noch
    sidecar-losen Doc eins an und schließt damit genau diese Starvation-Lücke.
    """
    return list(ext_all) if mode == "rebuild" else list(ext_all[:max_extract])


def _next_manifest(prev, *, mode, db_key, now_iso, usable, docs=None,
                   ocr_pending=None, db_zst=None, db_size=None) -> dict:
    """Neuer Manifest-Stand nach einem Lauf.

    rebuild: exakte Korpus-Zahlen (docs/ocr_pending vom Voll-Pass), Zähler zurück
    auf 0, full_built = jetzt. append: Zähler +1, full_built + Korpus-Totale bleiben
    der letzte Rebuild-Snapshot (append scannt den Korpus nicht komplett). `usable`
    ist in BEIDEN Modi exakt (aus der DB gezählt).

    `db_zst`/`db_size` (komprimierte Kopie + entpackte Größe) werden IMMER
    gesetzt, auch auf None: sonst erbte ein Lauf ohne Kopie die Kopie der
    vorigen DB, und der Such-Dienst lüde unter dem neuen Key den alten Stand.
    """
    m = dict(prev or {})
    m.update(db=db_key, built=now_iso, mode=mode, usable=usable,
             db_zst=db_zst, db_size=db_size if db_zst else None)
    if mode == "rebuild":
        m["full_built"] = now_iso
        m["appends_since_full"] = 0
        m["docs"] = docs
        m["ocr_pending"] = ocr_pending
    else:
        m["appends_since_full"] = (prev or {}).get("appends_since_full", 0) + 1
    return m


def _sanitize(name: str) -> str:
    """Wie scrape_vorlagen.sanitize, aber ohne Import-Zirkularität/harte
    Abhängigkeit — reine, dateisystem-/key-sichere Normalisierung."""
    name = (name or "").strip().replace("/", "_").replace("\\", "_")
    name = re.sub(r"\s+", "_", name)
    name = re.sub(r"[^A-Za-z0-9._-]", "", name)
    return name or "vorlage"


def _load_explorer() -> list:  # http-konvention: eigener Bucket
    """explorer.json per HTTPS-GET (öffentliche URL, keine Credentials nötig).

    Mit Cache-Buster-Query: der Append läuft direkt nach dem explorer.json-Merge und
    darf keine bis zu 60s alte (edge-gecachte, max-age=60) Kopie ohne die frisch
    gemergten Vorlagen lesen — sonst würden für die neuesten Docs diesen Lauf keine
    Sidecars angelegt (erst nächster Lauf). GCS ignoriert unbekannte Query-Params.
    """
    url = f"{EXPLORER_URL}?_cb={int(dt.datetime.now(dt.timezone.utc).timestamp())}"
    with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT) as r:
        data = json.loads(r.read())
    return data if isinstance(data, list) else []


def _load_sitzungen() -> list:  # http-konvention: eigener Bucket
    """data/sitzungen.json per HTTPS-GET (öffentlich). [] wenn es noch keine gibt.

    Cache-Buster wie bei explorer.json (der Append läuft direkt nach dem Merge).
    Fehlt die Datei (erster Lauf / noch nie geschrieben), ist [] das korrekte
    Ergebnis — die reine GCS-Enumeration deckt die PDFs dann ohne Anreicherung ab.
    """
    url = f"{SESSIONS_URL}?_cb={int(dt.datetime.now(dt.timezone.utc).timestamp())}"
    try:
        with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT) as r:
            data = json.loads(r.read())
    except Exception as e:  # noqa: BLE001 - kein Sitzungs-Index -> ohne Anreicherung weiter
        print(f"[fulltext] sitzungen.json nicht ladbar ({e!r}) -> ohne Anreicherung", flush=True)
        return []
    return data if isinstance(data, list) else []


def _load_manifest(s3) -> dict:
    """Aktuelles Search-Manifest (leeres dict, wenn es noch keins gibt)."""
    return s3util.get_json(s3, MANIFEST_KEY, default={}) or {}


def _sidecar_sizes(s3, slugs) -> dict:
    """text_key -> Größe aller vorhandenen Text-Sidecars (ein list_blobs je Slug).

    Ein einziger, billiger List-Durchgang je Kommune ersetzt tausende Einzel-HEADs
    und liefert die Klassifikationsbasis für _classify (fehlt = kein Sidecar,
    0 Byte = ocr_pending, >0 = brauchbar). Gleicher Zugriff wie ocr_backfill.
    """
    sizes = {}
    for slug in slugs:
        for blob in s3.list_blobs(prefix=f"{slug}/text/"):
            sizes[blob.name] = blob.size
    return sizes


def _fetch_current_db(s3, manifest) -> str | None:
    """Lädt die aktuelle DB (manifest['db']) in eine Temp-Datei; None wenn keine da."""
    key = (manifest or {}).get("db")
    if not key:
        return None
    blob = s3.get_blob(key)
    if blob is None:
        return None
    tmp = tempfile.NamedTemporaryFile(prefix="fulltext-cur-", suffix=".db", delete=False)
    tmp.close()
    blob.download_to_filename(tmp.name)
    return tmp.name


def _db_text_keys(path: str) -> set:
    """Alle bereits indexierten text_keys (aus slug + doc_id) der DB."""
    con = sqlite3.connect(path)
    try:
        return {_text_key(slug or "", docid or "")
                for slug, docid in con.execute("SELECT slug, doc_id FROM docs")}
    finally:
        con.close()


def _db_row_count(path: str) -> int:
    """Exakte Anzahl indexierter Dokumente (docs-Zeilen)."""
    con = sqlite3.connect(path)
    try:
        return con.execute("SELECT COUNT(*) FROM docs").fetchone()[0]
    finally:
        con.close()


def _row(rec, doc, docid, text) -> dict:
    """Eine docs-Zeile aus (rec, doc) + extrahiertem/OCR'tem Text (ohne id).

    Die Sitzungs-Spalten (gremium/sitzungsdatum/sitzung_id) sind für Vorlagen None
    und nur bei Protokoll-/Sitzungs-Zeilen gefüllt — daran erkennt das Frontend
    einen Sitzungs-Treffer (sitzung_id != null) und rendert eine Sitzungs-Karte."""
    return {"doc_id": docid, "slug": rec.get("slug"), "stadt": rec.get("stadt"),
            "vorlagennummer": rec.get("vorlagennummer"),
            "betreff": rec.get("betreff") or "", "rolle": doc.get("rolle"),
            "label": doc.get("label"), "body": text,
            "detail_url": rec.get("detail_url"), "pdf_view_url": doc.get("url"),
            "gremium": rec.get("gremium"), "sitzungsdatum": rec.get("sitzungsdatum"),
            "sitzung_id": rec.get("sitzung_id")}


def _docid_from_url(rec: dict, doc: dict) -> str:
    """Stabile, key-sichere Dokument-Identität für den text_key.

    Die PDF liegt bereits unter einem stabilen GCS-Key ab (Ordner-pro-Vorlage:
    <slug>/vorlagen/<stem>/<NN>_<...>.pdf). Wir spiegeln diesen Pfad ins
    text/-Layout: text_key = <slug>/text/<stem>__<NN>_<...>.txt. Damit ist die
    Identität deterministisch aus der URL abgeleitet (idempotent) und trägt
    zugleich Vorlage-Stem + reihenfolge/label wie gefordert.

    ACHTUNG: Diese Ableitung (inkl. _sanitize/_text_key) hat ZWEI byte-genaue
    TS-Port — frontend/lib/text-sidecar.ts. Bei jeder Änderung hier dort
    nachziehen (sonst 404 statt Volltext).
    """
    url = doc.get("url") or ""
    slug = rec.get("slug") or ""
    prefix = f"{s3util.PUBLIC_BASE}/{slug}/vorlagen/"
    if url.startswith(prefix):
        # Rest = <stem>/<NN>_<...>.pdf  ->  <stem>__<NN>_<...>
        rest = url[len(prefix):]
        rest = re.sub(r"\.pdf$", "", rest, flags=re.IGNORECASE)
        return _sanitize(rest.replace("/", "__"))
    # Fallback: aus Vorlage-ID + reihenfolge/label eine stabile ID bauen.
    rid = _sanitize(str(rec.get("id") or rec.get("vorlagennummer") or "vorlage"))
    reihen = doc.get("reihenfolge")
    lab = _sanitize(str(doc.get("label") or doc.get("rolle") or ""))[:60]
    suffix = f"{reihen:02d}" if isinstance(reihen, int) else "xx"
    return f"{rid}__{suffix}_{lab}".strip("_")


def dokumente_mit_hauptpdf(rec: dict) -> list:
    """Die Dokumente einer Vorlage, das Haupt-PDF vorn — auch wenn es nur in
    `pdf_view_url` steht und (noch) nicht als `dokumente[]`-Eintrag.

    EINE Quelle für alle, die daraus einen Sidecar-Key ableiten: dieses Modul,
    `build_summaries.text_key_for` und `build_markup.markup_key_for`. Als die
    Markup-Seite eine eigene, ärmere Kopie hatte, lieferte sie für 50 Vorlagen
    `None`, wo die Klartext-Seite einen Key lieferte — kein Fehler, kein Log,
    die Vorlage fiel nur still aus dem Markup-Pass. Wer hier etwas ändert,
    ändert es damit für alle Ableitungen gleichzeitig.
    """
    docs = list(rec.get("dokumente") or [])
    pv = rec.get("pdf_view_url")
    if pv and not any((d.get("url") == pv) for d in docs):
        docs.insert(0, {"rolle": "vorlage", "label": "Vorlage",
                        "url": pv, "reihenfolge": 0})
    return docs


def vorlage_doc(rec: dict):
    """Das Haupt-Dokument (der Antragstext) einer Vorlage, oder None.

    Bevorzugt `rolle == "vorlage"`, sonst das erste Dokument — über
    `dokumente_mit_hauptpdf`, damit ein nur in `pdf_view_url` geführtes PDF
    mitzählt.
    """
    docs = dokumente_mit_hauptpdf(rec)
    for d in docs:
        if (d.get("rolle") or "") == "vorlage":
            return d
    return docs[0] if docs else None


def _iter_docs(records: list, slug_filter: str = None):
    """Alle zu indexierenden (rec, doc)-Paare, dedupliziert über die PDF-URL.

    Pro Vorlage: das Haupt-PDF (pdf_view_url) plus jeder dokumente[]-Eintrag.
    Der Haupt-Link ist i.d.R. identisch mit dem dokumente[]-Eintrag rolle
    'vorlage' -> die URL-Dedup fängt das ab.
    """
    seen = set()
    for rec in records:
        if slug_filter and rec.get("slug") != slug_filter:
            continue
        docs = dokumente_mit_hauptpdf(rec)
        for doc in docs:
            url = doc.get("url")
            if not url or url in seen:
                continue
            seen.add(url)
            yield rec, doc


def _text_key(slug: str, docid: str) -> str:
    """Stabiler GCS-Key des Text-Sidecars einer Dokument-Identität."""
    return f"{slug}/text/{docid}.txt"


# --- Sitzungs-Dokumente (Protokolle) --------------------------------------
# Sitzungs-PDFs liegen unter <slug>/sitzungen/<stem>/<doktyp>_<docid>.pdf und
# stehen NICHT in explorer.json. Wir enumerieren sie direkt aus dem Bucket
# (autoritative Existenz) und reichern sie aus sitzungen.json (Gremium/Datum) an;
# fehlt der Eintrag, greifen die GCS-Objekt-Metadaten als dünnerer Fallback.

def _sitzungen_meta(sitzungen: list) -> dict:
    """Map PDF-URL -> Anreicherungs-Metadaten aus sitzungen.json.

    Pro Sitzung × Dokument ein Eintrag, damit die GCS-Enumeration je PDF die
    reichen Felder (Gremium/Datum/Doktyp-Label/detail_url/Stadt) findet."""
    out = {}
    for s in sitzungen:
        for d in (s.get("dokumente") or []):
            url = d.get("url")
            if not url:
                continue
            out[url] = {
                "slug": s.get("slug"), "stadt": s.get("stadt"),
                "kommune": s.get("kommune"), "gremium": s.get("gremium"),
                "sitzungsdatum": s.get("sitzungsdatum"), "sitzung_id": s.get("id"),
                "detail_url": s.get("detail_url"),
                "doktyp": d.get("doktyp"), "label": d.get("label"),
            }
    return out


def _session_id_from_key(key: str, slug: str) -> str:
    """Fallback-`sitzung_id` aus dem Sitzungs-Ordner im Key: `<slug>:<stem>`.

    Für Sitzungs-PDFs OHNE sitzungen.json-Eintrag (z.B. Nachzügler ohne Re-Scrape).
    KRITISCH fürs Frontend: `sitzung_id` MUSS gesetzt sein, sonst erkennt
    `isSitzungHit` den Treffer nicht und die Karte wird nie gerendert. Der Stem
    (`<sitzung>`-Ordner unter `<slug>/sitzungen/`) ist je Sitzung stabil -> alle
    Dokumente einer Sitzung teilen ihn und werden korrekt zu einer Karte gruppiert."""
    prefix = f"{slug}/sitzungen/"
    rest = key[len(prefix):] if key.startswith(prefix) else key
    stem = rest.split("/", 1)[0]
    return f"{slug}:{stem}"


def _session_docid(key: str, slug: str) -> str:
    """Stabile, kollisionsfreie Sidecar-Identität für ein Sitzungs-PDF.

    Spiegelt den <slug>/sitzungen/<rest>.pdf-Pfad ins text/-Layout und stellt ein
    'sitzung__'-Präfix voran, damit der Namensraum sauber von den Vorlagen-Sidecars
    (die aus <slug>/vorlagen/ kommen) getrennt bleibt."""
    prefix = f"{slug}/sitzungen/"
    rest = key[len(prefix):] if key.startswith(prefix) else key
    rest = re.sub(r"\.pdf$", "", rest, flags=re.IGNORECASE)
    return _sanitize("sitzung__" + rest.replace("/", "__"))


def _alle_slugs(records, sitzungen) -> list:
    """Die Kommunen, deren Bucket-Ordner enumeriert werden — aus BEIDEN Indexen.

    Nur aus `explorer.json` abgeleitet wäre eine Kommune OHNE Vorlagen komplett
    unsichtbar: `_session_candidates` bekäme ihren Slug nie, ihre Protokolle
    landeten nie im Volltext, und nichts davon fiele auf — der Lauf endet
    fehlerfrei, weil er gar nicht erst hinsieht. Genau so lag Amt Probemark am
    2026-08-25 da: 173 Sitzungsdokumente im Bucket, 0 Text-Sidecars, 0 Treffer
    in der Suche, und im Rebuild-Log kam der Slug kein einziges Mal vor.
    Das ist kein Sonderfall dieser einen Kommune — regisafe stellt dort schlicht
    keine Sitzungsvorlagen ein, und jede kuenftige Quelle, die nur Sitzungen
    veroeffentlicht, fiele in dieselbe Luecke.
    """
    aus_vorlagen = {r.get("slug") for r in records if r.get("slug")}
    aus_sitzungen = {s.get("slug") for s in sitzungen if s.get("slug")}
    return sorted(aus_vorlagen | aus_sitzungen)


def _session_candidates(s3, meta, slugs, stadt_by_slug, slug_filter=None) -> list:
    """Alle Sitzungs-PDFs im Bucket als (rec, doc, docid, key)-Kandidaten.

    Ein list_blobs je Kommune (symmetrisch zu _sidecar_sizes). Jedes PDF wird aus
    `meta` (sitzungen.json) angereichert; fehlt der Eintrag (z.B. Nachzügler ohne
    Re-Scrape), kommen Gremium/Doktyp aus den GCS-Objekt-Metadaten und die Stadt
    aus stadt_by_slug — so geht kein physisch vorhandenes Protokoll verloren."""
    out = []
    for slug in slugs:
        if slug_filter and slug != slug_filter:
            continue
        for blob in s3.list_blobs(prefix=f"{slug}/sitzungen/"):
            name = blob.name
            if not name.lower().endswith(".pdf"):
                continue
            url = s3util.cdn_url(name)
            m = meta.get(url) or {}
            md = getattr(blob, "metadata", None) or {}
            doktyp = m.get("doktyp") or md.get("doktyp")
            gremium = m.get("gremium") or md.get("gremium")
            rec = {
                "slug": slug,
                "stadt": m.get("stadt") or stadt_by_slug.get(slug),
                "kommune": m.get("kommune") or m.get("stadt") or stadt_by_slug.get(slug),
                "vorlagennummer": None,
                # betreff trägt das Gremium -> im Volltext (bm25 5:1) mitdurchsuchbar.
                "betreff": gremium or "",
                "gremium": gremium,
                "sitzungsdatum": m.get("sitzungsdatum"),
                # sitzung_id MUSS gesetzt sein (Frontend-Sichtbarkeit + Gruppierung):
                # aus sitzungen.json, sonst aus dem Key abgeleitet.
                "sitzung_id": m.get("sitzung_id") or _session_id_from_key(name, slug),
                "detail_url": m.get("detail_url"),
            }
            doc = {"rolle": doktyp, "label": m.get("label") or doktyp, "url": url}
            docid = _session_docid(name, slug)
            out.append((rec, doc, docid, _text_key(slug, docid)))
    return out


def _bucketize(items, have_keys, sidecar_size):
    """Teilt (rec,doc,docid,key)-Items in append/extract/pending — für Vorlagen
    UND Sitzungen dieselbe Logik (s. _classify für die Bedeutung der Töpfe)."""
    append, extract, pending = [], [], []
    for rec, doc, docid, key in items:
        if key in have_keys:
            continue  # bereits indexiert
        sz = sidecar_size.get(key)
        if sz is None:
            extract.append((rec, doc, docid, key))
        elif sz == 0:
            pending.append(key)
        else:
            append.append((rec, doc, docid, key))
    return {"append": append, "extract": extract, "pending": pending}


def _classify(records, have_keys, sidecar_size, slug_filter=None):
    """Teilt alle (rec,doc) in drei Töpfe — anhand DB-Stand + Sidecar-Größe.

    have_keys:    set der text_keys, die bereits in der FTS-DB stehen.
    sidecar_size: dict text_key -> Größe des Sidecars (Key fehlt = kein Sidecar).

    Rückgabe {append, extract, pending}:
      append  [(rec, doc, docid, key)] Sidecar da & > 0 Byte, aber nicht in der DB
              -> anhängen (fängt frisch Extrahiertes UND per OCR gefüllte Sidecars).
      extract [(rec, doc, docid, key)] kein Sidecar -> neu -> extrahieren (legt das
              Sidecar an; bei Bild-Scans ein leeres -> der OCR-Job übernimmt es).
      pending [key]                    leeres Sidecar (0 Byte) = ocr_pending ->
              überspringen (der stündliche OCR-Job ist zuständig).
    """
    def items():
        for rec, doc in _iter_docs(records, slug_filter=slug_filter):
            did = _docid_from_url(rec, doc)
            yield rec, doc, did, _text_key(rec.get("slug") or "", did)
    return _bucketize(items(), have_keys, sidecar_size)


def _download(url: str) -> bytes | None:
    """PDF aus dem Bucket, sonst über die bewachte Session vom Portal."""
    return dokument_abruf.laden(url, timeout=DOWNLOAD_TIMEOUT, kennung="fulltext")


def _ensure_sidecar(s3, rec, doc, docid, force: bool, dry_run: bool, extract: bool = True):
    """Sorgt dafür, dass ein Text-Sidecar existiert; extrahiert bei Bedarf.

    Rückgabe: dict {text, status} mit status ∈ {'cached','extracted','ocr_pending',
    'download_failed','skipped'} und `text` (leer bei nicht brauchbar/fehlgeschl.).

    extract=False (--no-extract): fehlende Sidecars werden NICHT nachgeladen/
    extrahiert, sondern übersprungen -> die DB entsteht allein aus den bereits in
    GCS liegenden Sidecars (schnell, immun gegen pdfminer-Hänger).
    """
    slug = rec.get("slug") or ""
    text_key = f"{slug}/text/{docid}.txt"

    if not force:
        blob = s3.get_blob(text_key)
        if blob is not None:
            # Sidecar existiert -> nicht neu extrahieren (idempotent, billig).
            body = blob.download_as_bytes().decode("utf-8", "replace")
            status = "cached" if pdftext.is_usable(body) else "ocr_pending"
            return {"text": body, "status": status, "text_key": text_key}

    if dry_run or not extract:
        return {"text": "", "status": "skipped", "text_key": text_key}

    pdf = _download(doc.get("url"))
    if pdf is None:
        return {"text": "", "status": "download_failed", "text_key": text_key}

    raw = pdftext.extract_text(pdf, timeout=EXTRACT_TIMEOUT)
    norm = pdftext.normalize_text(raw)
    usable = pdftext.is_usable(norm)

    if force and not usable:
        # Eine LEERE Extraktion darf ein GEFUELLTES Sidecar nie ueberschreiben.
        #
        # Bei einem Bild-Scan findet pdfminer prinzipbedingt nichts. Ohne diese
        # Regel wuerde ein --all-Lauf die per Document AI gefuellten
        # OCR-Sidecars (Stand 2026-08: 807 Stueck) durch leere ersetzen: die
        # gescannten Protokolle fielen aus der Volltextsuche, bis der OCR-Job
        # sie Stueck fuer Stueck neu erkannt haette — mit erneuten
        # Document-AI-Kosten und einer tagelangen Sichtbarkeitsluecke.
        #
        # Der Schutz ist bewusst allgemein (nicht "wenn in ocr-docs.json"):
        # vorhandener Text schlaegt kein Text, egal woher er kam.
        blob = s3.get_blob(text_key)
        if blob is not None:
            alt = blob.download_as_bytes().decode("utf-8", "replace")
            if pdftext.is_usable(alt):
                return {"text": alt, "status": "cached", "text_key": text_key}

    body = norm if usable else ""  # leeres Sidecar markiert 'OCR steht aus'
    s3util.put_bytes(s3, text_key, body.encode("utf-8"),
                     content_type="text/plain; charset=utf-8",
                     cache_control="public, max-age=300")
    return {"text": body, "status": "extracted" if usable else "ocr_pending",
            "text_key": text_key}


# Nach dem Feature ergänzte docs-Spalten (nur bei Sitzungs-/Protokoll-Zeilen
# gefüllt). Beim Anhängen an eine ältere DB werden sie per ALTER TABLE nachgezogen.
_SESSION_COLS = ("gremium", "sitzungsdatum", "sitzung_id")

# Ein INSERT für _build_db und _append_db (identisches Spalten-Set).
_INSERT_DOCS_SQL = """
    INSERT INTO docs(id, doc_id, slug, stadt, vorlagennummer, betreff,
                     rolle, label, body, detail_url, pdf_view_url,
                     gremium, sitzungsdatum, sitzung_id)
    VALUES(:id, :doc_id, :slug, :stadt, :vorlagennummer, :betreff,
           :rolle, :label, :body, :detail_url, :pdf_view_url,
           :gremium, :sitzungsdatum, :sitzung_id)
"""


def _ensure_session_columns(con):
    """Zieht fehlende Sitzungs-Spalten in einer älteren docs-Tabelle nach.

    Der stündliche Append lädt die zuletzt gebaute DB; stammt die noch aus der Zeit
    vor diesem Feature, fehlen gremium/sitzungsdatum/sitzung_id und das INSERT
    würde scheitern. Ein ALTER TABLE ADD COLUMN macht den Append selbst-heilend,
    bis der nächtliche Rebuild eine frische DB mit vollem Schema baut."""
    have = {r[1] for r in con.execute("PRAGMA table_info(docs)")}
    for col in _SESSION_COLS:
        if col not in have:
            con.execute(f"ALTER TABLE docs ADD COLUMN {col} TEXT")


def _build_db(rows: list, path: str):
    """Baut die FTS5-DB exakt nach dem verifizierten Rezept.

    rows = Liste dicts mit den docs-Spalten (nur brauchbare Text-Dokumente).
    """
    con = sqlite3.connect(path)
    try:
        cur = con.cursor()
        cur.execute(f"PRAGMA page_size = {PAGE_SIZE}")   # == requestChunkSize des Clients
        cur.execute("PRAGMA journal_mode = DELETE")
        cur.execute("""
            CREATE TABLE docs(
              id INTEGER PRIMARY KEY, doc_id TEXT, slug TEXT, stadt TEXT,
              vorlagennummer TEXT, betreff TEXT, rolle TEXT, label TEXT,
              body TEXT, detail_url TEXT, pdf_view_url TEXT,
              gremium TEXT, sitzungsdatum TEXT, sitzung_id TEXT
            )
        """)
        cur.execute("""
            CREATE VIRTUAL TABLE docs_fts USING fts5(
              betreff, body, content='docs', content_rowid='id',
              tokenize = "unicode61 remove_diacritics 2"
            )
        """)
        cur.executemany(_INSERT_DOCS_SQL, rows)
        cur.execute("INSERT INTO docs_fts(rowid, betreff, body) "
                    "SELECT id, betreff, body FROM docs")
        cur.execute("INSERT INTO docs_fts(docs_fts) VALUES('optimize')")
        con.commit()
        # VACUUM MUSS zuletzt (wendet page_size an + defragmentiert). Kein
        # laufendes Transaktions-/Journal-Statement dabei.
        con.execute("VACUUM")
    finally:
        con.close()


def _zst_key(db_key: str) -> str:
    """Key der komprimierten Kopie; der Such-Dienst prüft genau diese Bindung."""
    return f"{db_key}.zst"


def kopie_gesund(manifest) -> bool:
    """Nennt das Manifest eine komprimierte Kopie genau der aktuellen DB?

    Das Leer-Signal der Kopie (docs/alarme.md): scheitert ihr Upload, läuft der
    Pass trotzdem sauber durch, und der Such-Dienst fällt still auf die große
    DB zurück (Kaltstart ~20 statt ~5 s). Die Erfolgs-Pings von Append
    (`fulltext_index`) und Nacht-Neubau (`fulltext_rebuild`) hängen deshalb
    hieran. Dieselbe Bindung wie im Such-Dienst: `db_zst` = `<db>.zst`, dazu
    eine positive entpackte Größe.
    """
    if not manifest or not manifest.get("db"):
        return False
    size = manifest.get("db_size")
    return (manifest.get("db_zst") == _zst_key(manifest["db"])
            and isinstance(size, int) and size > 0)


def _db_basis(name: str) -> str:
    """DB-Key zu einem Objekt: die DB selbst oder die ihrer .zst-Kopie."""
    return name[:-len(".zst")] if name.endswith(".db.zst") else name


def _prune_old_dbs(s3, keep_key: str, keep: int = KEEP_DBS) -> list:
    """Löscht alte content-gehashte DB-Objekte, behält die neuesten `keep`.

    Bei stündlichem Append entstünde sonst je Lauf ein neues data/fulltext-<hash>.db.
    Der aktuelle Key (`keep_key`) und die Proto-Fallback-DB werden NIE gelöscht;
    in-flight-Clients bekommen über `keep` > 1 einen Puffer. Die komprimierte
    Kopie (`.db.zst`) teilt das Schicksal ihrer DB; eine Kopie ohne DB geht mit
    weg. Rückgabe: gelöschte Keys.
    """
    blobs = [b for b in s3.list_blobs(prefix="data/fulltext-")
             if (b.name.endswith(".db") or b.name.endswith(".db.zst"))
             and _db_basis(b.name) != PROTO_DB_KEY]
    dbs = sorted((b for b in blobs if b.name.endswith(".db")),
                 key=lambda b: b.time_created or _EPOCH, reverse=True)
    keep_names = {keep_key} | {b.name for b in dbs[:keep]}
    deleted = []
    for b in blobs:
        if _db_basis(b.name) in keep_names:
            continue
        try:
            b.delete()
            deleted.append(b.name)
        except Exception as e:  # noqa: BLE001 - Prune darf den Lauf nie killen.
            print(f"[fulltext] Prune-Fehler {b.name}: {e!r}", flush=True)
    return deleted


def _upload_zst(s3, path: str, db_key: str, level: int = ZST_LEVEL):
    """Lädt die zstd-komprimierte Kopie von `path` als `<db_key>.zst` hoch und
    liefert deren Key, bei jedem Fehler None (dann steht im Manifest keine
    Kopie, und der Such-Dienst lädt die normale DB: langsamer, aber korrekt).

    Streamend: Datei → Kompressor → GCS-Writer. Eine komprimierte Zwischendatei
    läge sonst mit ~300 MiB zusätzlich im tmpfs-RAM des 2-GiB-Append-Jobs, der
    dort schon die ganze DB hält. Kein content_encoding (GCS transcodiert nur
    gzip, und der Dienst entpackt selbst)."""
    import zstandard
    key = _zst_key(db_key)
    t0 = dt.datetime.now()
    try:
        blob = s3.blob(key)
        blob.cache_control = "public, max-age=300"
        groesse = os.path.getsize(path)
        # Prüfsumme im Frame: der Dienst entpackt im Download-Strom, und ein
        # fortgesetzter (206-)Download prüft GCS-seitig keine Prüfsumme mehr.
        cctx = zstandard.ZstdCompressor(level=level, write_checksum=True)
        with open(path, "rb") as src, \
                blob.open("wb", content_type="application/zstd", ignore_flush=True) as dst:
            cctx.copy_stream(src, dst, size=groesse)
    except Exception as e:  # noqa: BLE001 — die Kopie ist Beschleunigung, kein Muss
        print(f"[fulltext] zstd-Kopie gescheitert, Manifest ohne db_zst: "
              f"{type(e).__name__}: {e}", flush=True)
        return None
    sek = (dt.datetime.now() - t0).total_seconds()
    print(f"[fulltext] hochgeladen: {key} (zstd -{level}, {sek:.1f} s)", flush=True)
    return key


def zst_nachziehen(s3=None) -> dict | None:
    """Legt für die DB, die das Manifest gerade nennt, die komprimierte Kopie
    an und trägt sie per CAS ins Manifest ein (`--nur-zst`). Für den Übergang
    und als Reparatur, wenn der Upload der Kopie in einem Lauf scheiterte.

    Geschrieben wird nur, wenn das Manifest dann noch DIESELBE DB nennt: hat
    ein Append inzwischen eine neue geschrieben, trägt die ihre eigene Kopie
    (oder bewusst keine), und eine Kopie der alten DB gehörte nicht zu ihr.
    Rückgabe: der geschriebene Manifest-Stand oder None."""
    s3 = s3 or s3util.get_client()
    manifest = _load_manifest(s3)
    db_key = manifest.get("db")
    if not db_key:
        print("[fulltext] --nur-zst: Manifest nennt keine DB.", flush=True)
        return None
    path = _fetch_current_db(s3, manifest)
    if path is None:
        print(f"[fulltext] --nur-zst: {db_key} fehlt in GCS.", flush=True)
        return None
    try:
        groesse = os.path.getsize(path)
        zkey = _upload_zst(s3, path, db_key)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if zkey is None:
        return None

    def mutator(alt):
        if (alt or {}).get("db") != db_key:
            print(f"[fulltext] --nur-zst: Manifest nennt inzwischen "
                  f"{(alt or {}).get('db')}, lasse es stehen.", flush=True)
            return None
        return {**alt, "db_zst": zkey, "db_size": groesse}

    neu = s3util.cas_update(s3, MANIFEST_KEY, mutator, default={},
                            cache_control="public, max-age=60")
    if neu is not None:
        print(f"[fulltext] Manifest: {json.dumps(neu, ensure_ascii=False)}", flush=True)
    return neu


def _append_db(path: str, new_rows: list) -> int:
    """Hängt neue Zeilen an eine bestehende FTS5-DB an, ohne sie neu zu bauen.

    Die docs_fts-rowids schließen lückenlos an die docs.id-Sequenz an (external
    content muss man von Hand synchron halten). Bewusst KEIN VACUUM — das würde die
    ganze Datei umschreiben und den Inkrementell-Vorteil aufheben; gegen
    Fragmentierung läuft periodisch der volle Rebuild (_build_db). page_size ist in
    der Datei bereits 1024 und bleibt unangetastet. Rückgabe: angehängte Zeilen.
    """
    if not new_rows:
        return 0
    con = sqlite3.connect(path)
    try:
        cur = con.cursor()
        cur.execute("PRAGMA journal_mode = DELETE")
        _ensure_session_columns(con)  # ältere DB ohne Sitzungs-Spalten nachziehen
        (max_id,) = cur.execute("SELECT COALESCE(MAX(id), 0) FROM docs").fetchone()
        rows = [{**r, "id": max_id + i} for i, r in enumerate(new_rows, 1)]
        cur.executemany(_INSERT_DOCS_SQL, rows)
        cur.executemany("INSERT INTO docs_fts(rowid, betreff, body) "
                        "VALUES(:id, :betreff, :body)", rows)
        cur.execute("INSERT INTO docs_fts(docs_fts) VALUES('optimize')")
        con.commit()
    finally:
        con.close()
    return len(rows)


def _process_candidates(s3, cands, dry_run):
    """Verarbeitet Kandidaten parallel zu docs-Zeilen.

    Jeder Kandidat ist (rec, doc, docid, text_key, may_extract, force):
    may_extract=False liest nur das vorhandene Sidecar; may_extract=True extrahiert
    ein fehlendes PDF (legt dabei das Sidecar an -> OCR-Onboarding); force=True
    ignoriert den Cache (--all). Rückgabe: (rows, counts).
    """
    counts = {"cached": 0, "extracted": 0, "ocr_pending": 0,
              "download_failed": 0, "skipped": 0}

    def work(c):
        rec, doc, docid, _key, may_extract, force = c
        res = _ensure_sidecar(s3, rec, doc, docid, force=force, dry_run=dry_run,
                              extract=may_extract)
        return rec, doc, docid, res

    rows = []
    with futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for rec, doc, docid, res in ex.map(work, cands):
            counts[res["status"]] = counts.get(res["status"], 0) + 1
            print(f"[fulltext] {res['status']:>14}  {res['text_key']}", flush=True)
            if pdftext.is_usable(res["text"]):
                rows.append(_row(rec, doc, docid, res["text"]))
    return rows, counts


def run(*, mode="auto", dry_run=False, s3=None, slug=None, limit=None,
        force_all=False, no_extract=False, rebuild_every=REBUILD_EVERY,
        max_extract=MAX_EXTRACT, keep=KEEP_DBS, now_iso=None) -> dict:
    """Baut/aktualisiert den Volltext-Index in GCS. Rückgabe: das (neue) Manifest.

    mode='append'  – nur neue/frisch-brauchbare Docs an die bestehende DB anhängen
                     (Regelfall des stündlichen Jobs; bootstrappt zu 'rebuild', wenn
                     es noch keine Vorgänger-DB gibt).
    mode='rebuild' – DB komplett neu bauen + VACUUM (nächtlicher Defrag-Lauf).
    mode='auto'    – _decide_mode entscheidet anhand des Manifest-Zählers.
    force_all (--all): wie 'rebuild', aber ALLE Sidecars neu extrahieren
                     (Cache ignorieren; Erst-Population/Refresh).
    """
    global LETZTE_DB
    s3 = s3 or s3util.get_client()
    now_iso = now_iso or dt.datetime.now(dt.timezone.utc).isoformat()

    print(f"[fulltext] lade {EXPLORER_URL}", flush=True)
    records = _load_explorer()
    print(f"[fulltext] {len(records)} Vorlagen im Index", flush=True)

    manifest = _load_manifest(s3)
    if force_all:
        chosen = "rebuild"
    elif mode == "auto":
        chosen = _decide_mode(manifest, force_rebuild=False, rebuild_every=rebuild_every)
    else:
        chosen = mode

    # Sitzungs-Index laden + Sitzungs-PDFs aus dem Bucket enumerieren (Protokolle,
    # nicht in explorer.json). Anreicherung aus sitzungen.json, Fallback GCS-Metadaten.
    sitzungen = _load_sitzungen()
    slugs = [slug] if slug else _alle_slugs(records, sitzungen)
    stadt_by_slug = {r.get("slug"): r.get("stadt") for r in records if r.get("slug")}
    for s_ in sitzungen:
        stadt_by_slug.setdefault(s_.get("slug"), s_.get("stadt"))
    session_items = _session_candidates(s3, _sitzungen_meta(sitzungen), slugs,
                                        stadt_by_slug, slug_filter=slug)
    print(f"[fulltext] {len(sitzungen)} Sitzungen im Index, "
          f"{len(session_items)} Sitzungs-PDFs im Bucket", flush=True)

    # append: an die bestehende DB anhängen — oder bootstrappen, wenn keine da ist.
    have_keys, db_path = set(), None
    if chosen == "append":
        db_path = _fetch_current_db(s3, manifest)
        if db_path is None:
            print("[fulltext] keine anhängbare Vorgänger-DB -> voller Rebuild.", flush=True)
            chosen = "rebuild"
        else:
            have_keys = _db_text_keys(db_path)

    # Kandidaten bestimmen (Vorlagen aus explorer.json + Sitzungs-Dokumente).
    deferred = pending = 0
    if force_all:
        cands = []
        for rec, doc in _iter_docs(records, slug_filter=slug):
            did = _docid_from_url(rec, doc)
            cands.append((rec, doc, did, _text_key(rec.get("slug") or "", did), True, True))
        for (r, d, i, k) in session_items:
            cands.append((r, d, i, k, True, True))
    else:
        sidecar_size = _sidecar_sizes(s3, slugs)
        buckets = _classify(records, have_keys, sidecar_size, slug_filter=slug)
        sbuckets = _bucketize(session_items, have_keys, sidecar_size)
        may_ext = not no_extract
        read = [(r, d, i, k, False, False)
                for (r, d, i, k) in buckets["append"] + sbuckets["append"]]
        # rebuild (nachts) extrahiert ALLE fehlenden Sidecars; append (stündlich)
        # nur die ersten max_extract -> die Nacht drainiert die Rückstands-Spitze.
        # Vorlagen + Sitzungen mischen, damit der Deckel nicht eine Quelle aushungert.
        ext_all = _interleave(buckets["extract"], sbuckets["extract"])
        ext_take = _cap_extractions(ext_all, chosen, max_extract)
        ext = [(r, d, i, k, may_ext, False) for (r, d, i, k) in ext_take]
        deferred = (len(ext_all) - len(ext)) if may_ext else len(ext_all)
        pending = len(buckets["pending"]) + len(sbuckets["pending"])
        cands = read + ext

    if limit is not None:
        cands = cands[:limit]
    print(f"[fulltext] Modus={chosen} Kandidaten={len(cands)} "
          f"(ocr_pending übersprungen={pending}, extract-zurückgestellt={deferred})"
          f"{' [dry-run]' if dry_run else ''}", flush=True)

    rows, counts = _process_candidates(s3, cands, dry_run)
    print(f"[fulltext] Sidecars: {dict(counts)}; brauchbar={len(rows)}", flush=True)

    if dry_run:
        print("[fulltext] dry-run: baue/lade KEINE DB hoch.", flush=True)
        return manifest

    # DB erzeugen: anhängen oder frisch bauen.
    if chosen == "append":
        appended = _append_db(db_path, rows)
        if appended == 0:
            print("[fulltext] nichts Neues indexierbar -> kein Upload "
                  "(ggf. leere Sidecars für den OCR-Job angelegt).", flush=True)
            return manifest
        final_path = db_path
        docs_total = ocr_total = None  # append fortschreibt die Korpus-Totale nicht
    else:
        tmp = tempfile.NamedTemporaryFile(prefix="fulltext-", suffix=".db", delete=False)
        tmp.close()
        final_path = tmp.name
        _build_db([{**r, "id": i} for i, r in enumerate(rows, 1)], final_path)
        docs_total = len(cands) + pending
        ocr_total = counts.get("ocr_pending", 0) + pending

    # Content-Hash streamend (1-MiB-Chunks) statt die ganze DB als bytes in den Heap
    # zu ziehen — spart im speicherknappen Scraper-Job eine ganze DB-Größe Peak-RAM.
    h = hashlib.sha256()
    with open(final_path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    db_key = f"data/fulltext-{h.hexdigest()[:12]}.db"
    size = os.path.getsize(final_path)
    # Direkt aus der (tmpfs-)Datei hochladen (kein bytes-Heap-Peak). OHNE gzip —
    # content_encoding gzip bräche die HTTP-Range-Requests des httpvfs-Clients.
    blob = s3.blob(db_key)
    blob.cache_control = "public, max-age=300"
    blob.upload_from_filename(final_path, content_type="application/octet-stream")
    print(f"[fulltext] hochgeladen: {db_key} ({size} Bytes)", flush=True)
    LETZTE_DB = final_path
    # Die komprimierte Kopie für den Kaltstart des Such-Dienstes, VOR dem
    # Manifest: das Manifest nennt nur, was schon vollständig in GCS liegt.
    zst_key = _upload_zst(s3, final_path, db_key)

    new_manifest = _next_manifest(manifest, mode=chosen, db_key=db_key,
                                  now_iso=now_iso, usable=_db_row_count(final_path),
                                  docs=docs_total, ocr_pending=ocr_total,
                                  db_zst=zst_key, db_size=size)
    s3util.put_bytes(s3, MANIFEST_KEY,
                     json.dumps(new_manifest, ensure_ascii=False).encode("utf-8"),
                     content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=60")
    print(f"[fulltext] Manifest: {json.dumps(new_manifest, ensure_ascii=False)}", flush=True)

    pruned = _prune_old_dbs(s3, db_key, keep=keep)
    if pruned:
        print(f"[fulltext] alte DBs entfernt: {len(pruned)} ({pruned})", flush=True)
    print(f"[fulltext] fertig. DB-URL: {s3util.cdn_url(db_key)}", flush=True)
    return new_manifest


def _repair_index():
    """explorer.json gegen die GCS-Sidecars abgleichen und Fehlendes ergänzen."""
    try:
        from scrape_stammdaten import ALL_SLUGS
        rep = s3index.repair(s3util.get_client(), list(ALL_SLUGS), check_pdfs=True)
        print(f"[Index-Audit] Sidecars {rep['sidecars']} | explorer.json {rep['index']}"
              + (f" | ergänzt: {len(rep['missing_in_index'])} -> {rep['written']} Einträge"
                 if rep["repaired"] else " | keine Abweichung"), flush=True)
        for feld, text in (("index_only", "Karteileiche im Index (kein Sidecar)"),
                           ("unusable", "Sidecar ohne id/slug/source_id"),
                           ("orphan_pdfs", "PDF in GCS ohne Sidecar (nicht heilbar)")):
            if rep.get(feld):
                print(f"[Index-Audit] {len(rep[feld])}x {text}: "
                      f"{', '.join(rep[feld][:5])}"
                      + (" …" if len(rep[feld]) > 5 else ""), flush=True)
        if rep.get("aborted"):
            print(f"[Index-Audit] ABBRUCH: {rep['aborted']}", flush=True)
    except Exception as ex:
        # Ein Konsistenz-Problem darf nie den Suchindex mitreißen: der Rebuild
        # läuft weiter, der nächste Nachtlauf versucht die Heilung erneut.
        print(f"[Index-Audit] FEHLER (Volltext-Bau läuft trotzdem): {ex!r}", flush=True)


def _termine_nachtragen():
    """Fehlende Sitzungstermine der Beratungsfolge nachtragen (s. beratungstermine).

    Warum nachts und nicht im Stundenlauf: OParl nennt den Termin nicht am
    Beratungsschritt. Bei cc-eGov steht die Verbindung erst in der
    Tagesordnung — und die gibt das RIS oft Wochen nach der Vorlage frei. Beim
    Erfassen ist der Termin also schlicht noch nicht bekannt; der Nachtlauf holt
    ihn nach, sobald die Quelle ihn zeigt.
    """
    try:
        stats = beratungstermine.run()
    except Exception as ex:
        # Gleiche Haltung wie beim Index-Audit: ein Konsistenz-Schritt darf den
        # Suchindex nie mitreißen. Der nächste Nachtlauf versucht es erneut.
        # KEIN Erfolgs-Ping: der Deadman soll den toten Pass sehen.
        print(f"[termine] FEHLER (Volltext-Bau läuft trotzdem): {ex!r}", flush=True)
        return
    # Das eigene Leer-Signal des Passes. Der Deadman kennt nur "geworfen oder
    # nicht", und der typische Defekt ist hier Status 200 mit null Zeilen: die
    # Meeting-Liste kommt, die Tagesordnungen kommen, aber keine einzige
    # Referenz mehr. Bis zum 17.09.2026 pingte der Rebuild-Deadman in genau dem
    # Fall grün weiter, und der Pass war damit faktisch unüberwacht.
    if beratungstermine.lauf_gesund(stats):
        hc.ping_success("beratungsfolge")
    else:
        print(f"[termine] KEIN Erfolgs-Ping — Befund: {stats.get('befund')}", flush=True)


def _planzeiten_nachtragen():
    """Geplanten Sitzungsbeginn aus den Einladungen nachtragen (s. sitzungszeiten).

    Nach der Sitzung zeigt jedes RIS nur noch den tatsächlichen Beginn aus dem
    Protokoll; den Plan einer vergangenen Sitzung kennt dann allein die
    Einladung. Nachts, weil deren Text erst als Sidecar (oder per OCR) vorliegen
    muss. Ohne `entfernen_ist_zeiten`: das ist die Einmal-Reparatur.
    """
    try:
        stats = sitzungszeiten.run()
    except Exception as ex:
        # Gleiche Haltung wie die Nachbarn: darf den Suchindex nie mitreißen.
        print(f"[planzeiten] FEHLER (Volltext-Bau läuft trotzdem): {ex!r}", flush=True)
        return
    print(f"[planzeiten] {stats}", flush=True)
    # Eigenes Leer-Signal, aber ein GROSSZÜGIGER Deadman (Grace 4 Tage, s.
    # docs/alarme.md): der Pass schaut 120 Tage zurück und holt jede ausgefallene
    # Nacht beim nächsten gesunden Lauf vollständig nach. Alarm lohnt erst, wenn
    # er über Tage nicht mehr gesund läuft.
    if sitzungszeiten.lauf_gesund(stats):
        hc.ping_success("planzeiten")
    else:
        print("[planzeiten] KEIN Erfolgs-Ping — Einladungen vorhanden, aber kein "
              "einziger Text lesbar (Sidecar-Ableitung prüfen)", flush=True)


def _storyalarm_nachtlauf():
    """Storyalarm Stufe 1: Kandidaten aus Belegen und Texten (s. storyalarm.py).

    NACH dem Upload der neuen DB: ein Fehler hier kostet nie den Volltext. Eigene
    Fehler-Domäne, eigenes Zeitbudget (STORYALARM_MAX_LAUFZEIT_SEC), eigener
    Deadman. Aus, solange STORYALARM_SLUGS leer ist (Code-Default): dann kein
    I/O und kein Ping; wer den Pass abschaltet, pausiert den Check.
    """
    stats = {}
    try:
        import storyalarm
        slugs = storyalarm.slugs_aus_env()
        if not slugs:
            print("[storyalarm] aus (STORYALARM_SLUGS leer)", flush=True)
            return
        heute = dt.datetime.now(dt.timezone.utc).date().isoformat()
        s3 = s3util.get_client()
        quellen = storyalarm.lade_quellen(s3)
        storyalarm.run_stufe1(s3, LETZTE_DB, heute, stats, slugs, quellen=quellen)
        # Stufe 2 (Recherche-Agent) hat ihre eigene Bremse
        # STORYALARM_RECHERCHE_MAX_PRO_LAUF (0 = aus) und ihr Monatsbudget.
        storyalarm.run_stufe2(storyalarm.privat_bucket(), LETZTE_DB, heute, stats,
                              quellen=quellen, slugs=slugs)
    except Exception as ex:
        # Gleiche Haltung wie die Nachbarn: darf den Suchindex nie mitreißen.
        # KEIN Erfolgs-Ping: der Deadman soll den toten Pass sehen.
        print(f"[storyalarm] FEHLER (Volltext-Bau läuft trotzdem): {ex!r}", flush=True)
        return
    if storyalarm.lauf_gesund(stats):
        hc.ping_success("storyalarm")
    else:
        print(f"[storyalarm] KEIN Erfolgs-Ping — Befund: {storyalarm.befunde(stats)}", flush=True)


def _rebuild_pings(env=None):
    """Die Pings, die DIESER Lauf absetzen will. Ein abgeschalteter Storyalarm
    (STORYALARM_SLUGS leer) pingt nicht und braucht keine URL; sonst mailte der
    Wächter eine Lücke für einen Pass, der absichtlich aus ist."""
    env = os.environ if env is None else env
    an = bool((env.get("STORYALARM_SLUGS") or "").strip(" ,;"))
    return [n for n in pingwache.REBUILD_PINGS if an or n != "storyalarm"]


def _split_erneuern():
    """Die zeit-geteilten Frontend-Ableitungen unbedingt erneuern (s. s3split).

    Warum unbedingt und nicht nur nach einem Schreibvorgang: die Grenze
    zwischen „aktuell" und „Archiv" rollt monatlich weiter. Haengt die
    Ableitung nur an `merge_new`, wandert sie in einer stillen Woche nie — und
    der Explorer zeigte weiter einen Monat, der laengst ins Archiv gehoert
    (bzw. verschwiege einen, der hineingehoert).
    """
    try:
        s3split.veroeffentliche()
    except Exception as ex:
        # Gleiche Haltung wie beim Index-Audit: eine Anzeige-Ableitung darf den
        # Suchindex nie mitreissen. Der naechste Nachtlauf versucht es erneut.
        print(f"[s3split] FEHLER (Volltext-Bau laeuft trotzdem): {ex!r}", flush=True)


def main():
    ap = argparse.ArgumentParser(
        description="Baut/aktualisiert den Volltext-Index (FTS5) in GCS.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--append", action="store_const", const="append", dest="mode",
                   help="nur neue Docs an die bestehende DB anhängen (stündlich).")
    g.add_argument("--rebuild", action="store_const", const="rebuild", dest="mode",
                   help="DB komplett neu bauen + VACUUM (nächtlicher Defrag-Lauf).")
    ap.set_defaults(mode="auto")
    ap.add_argument("--all", action="store_true",
                    help="wie --rebuild, aber ALLE Sidecars neu extrahieren "
                         "(Cache ignorieren; Erst-Population/Refresh).")
    ap.add_argument("--limit", type=int, default=None,
                    help="nur die ersten N Kandidaten verarbeiten (Test/Smoke).")
    ap.add_argument("--slug", default=None, help="nur eine Kommune indexieren.")
    ap.add_argument("--no-extract", action="store_true",
                    help="nichts herunterladen/extrahieren; nur aus vorhandenen "
                         "Sidecars bauen (schnell, hang-sicher).")
    ap.add_argument("--dry-run", action="store_true",
                    help="nur anzeigen, nichts hochladen/schreiben.")
    ap.add_argument("--nur-zst", action="store_true",
                    help="nur die zstd-Kopie der aktuellen DB anlegen und per "
                         "CAS ins Manifest eintragen (Übergang/Reparatur).")
    args = ap.parse_args()
    if args.nur_zst:
        zst_nachziehen()
        return
    # Konsistenz-Stufe VOR dem Volltext-Bau: der Index (data/explorer.json) wird
    # sonst nur inkrementell gepflegt (merge_new). Ging ein Record verloren, fehlt
    # die Vorlage im Explorer UND in dieser DB (die ihre Vorlagen-Dokumente aus
    # explorer.json zieht) — still, ohne Heilungspfad. Der Nachtlauf gleicht ihn
    # daher gegen die GCS-Sidecars ab und ergänzt Fehlendes, bevor daraus indexiert
    # wird. Nur im Rebuild-Lauf: das Listing aller Sidecars + PDFs ist zu teuer für
    # den stündlichen Append. Fehler hier dürfen den Suchindex nicht mitreißen.
    if not args.dry_run and (args.all or args.mode == "rebuild"):
        _repair_index()
        # NACH der Index-Heilung: der Termin-Patch fasst vorhandene Einträge an,
        # der Repair ergänzt fehlende. In dieser Reihenfolge bekommen auch die
        # gerade ergänzten Einträge ihre Termine.
        _termine_nachtragen()
        _planzeiten_nachtragen()
        # NACH beidem: die Ableitung soll den geheilten Stand zeigen.
        _split_erneuern()
    manifest = run(mode=args.mode, dry_run=args.dry_run, slug=args.slug,
                   limit=args.limit, force_all=args.all, no_extract=args.no_extract)
    # Deadman-Ping NUR fuer einen echten Rebuild-Lauf (das ist die Invocation des
    # naechtlichen Jobs: --rebuild bzw. --all). Ein versehentlicher --append/auto-Lauf
    # in derselben Env darf den Rebuild-Deadman NICHT gruen pingen (sonst maskiert er
    # einen toten Rebuild). No-op ohne gesetzte HC_PING_FULLTEXT_REBUILD-Env-Var.
    # Gepingt wird zudem nur mit komprimierter Kopie der neuen DB (kopie_gesund).
    if not args.dry_run and (args.all or args.mode == "rebuild"):
        if kopie_gesund(manifest):
            hc.ping_success("fulltext_rebuild")
        else:
            print("[fulltext] KEIN Erfolgs-Ping: Manifest ohne passende zstd-Kopie, "
                  "der Such-Dienst lädt beim Kaltstart die volle DB.", flush=True)
        # Storyalarm NACH dem DB-Upload und dem Rebuild-Ping, VOR dem Wächter:
        # der Wächter prüft auch HC_PING_STORYALARM.
        _storyalarm_nachtlauf()
        # Der Wächter muss IN dem Job laufen, dessen Env er prüft: eine fehlende
        # HC_PING_*-Var am Rebuild-Job sieht der Stundenlauf nicht.
        #
        # OHNE `s3=`: `melden` holt sich den Client selbst, und zwar erst NACH
        # seiner CLOUD_RUN_JOB-Abfrage und innerhalb seines eigenen try/except.
        # Ein `s3=s3util.get_client()` hier wäre ein Argument, also ausgewertet
        # BEVOR der Wächter überhaupt läuft — und damit ausserhalb seiner Zusage,
        # nie zu werfen. In CI (keine GCP-Credentials) riss genau das den Test
        # dieses Laufs mit einem DefaultCredentialsError ab; im Job wäre es ein
        # Wurf nach erfolgreichem Rebuild und nach dem Erfolgs-Ping.
        pingwache.melden(namen=_rebuild_pings(), bereich="rebuild")


if __name__ == "__main__":
    main()
