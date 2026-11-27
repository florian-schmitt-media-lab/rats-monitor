"""Markup-Sidecars: der Vorlagentext mit Fettungen und Durchstreichungen.

Das Artefakt liegt **neben** dem Klartext-Sidecar, nicht darin:

    <slug>/text/<docid>.txt      Klartext — Suche, Snippets, Fundstellen, Abos
    <slug>/markup/<docid>.txt    derselbe Text mit [fett]/[gestrichen] — Zufas

Warum getrennt: der Klartext speist ein Dutzend Leser, die ihn roh gegen Regexe
und Belegtexte halten (`protokollauszug` segmentiert an "TOP 5", `beschluss_prompt`
prüft das Zitat des Modells als Teilzeichenkette). Tags mitten in diesem Text
brächen beides still, und die Längen-Fingerprints würden obendrein den gesamten
Zusammenfassungs-Bestand als überholt markieren. Ein neues Feld tritt neben das
alte.

Warum ein eigener Pass und nicht ein Einhängen in `build_fulltext_db`: dessen
`_ensure_sidecar` kehrt bei vorhandenem Klartext-Sidecar zurück, **ohne das PDF
zu laden** — der Bestand bekäme so nie Markup. Und die Volltext-Pipeline deckt
41.118 Dokumente ab (Anlagen, Protokolle, Tagesordnungen), von denen nur die
rund 7.000 Vorlagen mit registriertem Prompt je zusammengefasst werden. Markup
für den Rest wäre Download und Extraktion ohne Leser.

Zwei Einstiege, eine Regel:
  * `hole(s3, rec)` — im stündlichen Summaries-Lauf je Vorlage, die gerade
    zusammengefasst wird (liest, baut bei Bedarf, schreibt).
  * `main()` / `run()` — der einmalige Bestands-Backfill als Cloud-Run-Job.
"""
import argparse
import datetime as dt
import os
from concurrent import futures

import build_fulltext_db as ftidx
import pdfmarkup
import dokument_abruf
import s3util
import summary_prompt

DOWNLOAD_TIMEOUT = 30
# Muss zum Seitendeckel passen (pdftext.DEFAULT_MAXPAGES = 60). Knapper bemessen
# liefert ein langes Text-PDF "" — und ein leeres Ergebnis sieht hier aus wie
# ein Bild-Scan. Gemessen an 300 echten Vorlagen: schlimmster Fall 5,8 s.
EXTRACT_TIMEOUT = int(os.environ.get("MARKUP_EXTRACT_TIMEOUT", "120"))
# Deckel für den stündlichen Lauf. Er teilt sich das Job-Budget mit Scrape,
# Volltext und Zusammenfassungen; ein Rückstand drainiert über die Folgeläufe.
MAX_NEU = int(os.environ.get("MARKUP_MAX_NEU", "60"))
WORKERS = int(os.environ.get("MARKUP_WORKERS", "4"))

# Objekt-Metadatum mit der Kennung der Erkennungsregeln (pdfmarkup.FORMAT_VERSION).
# Es steht schon im list_blobs-Listing — deshalb kostet die Frage "ist dieses
# Sidecar von der aktuellen Auslegung?" kein einziges GET.
META_VERSION = "markup-version"
# Datum eines 0-Byte-Markers: die Extraktion lief, brachte aber nichts (Bild-Scan
# ohne Textebene, kaputtes PDF, Timeout). Ohne diesen Marker fehlte der Key im
# Listing, das Dokument wäre im nächsten Lauf wieder Kandidat — und weil
# explorer.json neueste zuerst sortiert, mahlte ein einziges pathologisches PDF
# monatelang JEDE STUNDE Download und Extraktion durch, ohne dass irgendwo ein
# Fehler steht. Genau die stille Verschwendung, die niemand bemerkt.
META_LEER = "markup-leer"
# Wie lange ein solcher Marker gilt. Danach ein neuer Versuch — ein bloß heute
# kaputtes PDF (halber Upload, Netz-Timeout) darf nicht für immer ohne Markup
# bleiben. Ein echter Bild-Scan kostet damit einen Versuch pro Woche statt 168.
LEER_GNADE_TAGE = int(os.environ.get("MARKUP_LEER_GNADE_TAGE", "7"))
# Ab wie vielen geschriebenen Sidecars ein Lauf GANZ ohne Auszeichnung als
# Defekt gilt. Gemessen an 300 echten Dokumenten trägt 99 % eine Fettung;
# drei Bild-Scans hintereinander sind Alltag, dreißig marken-lose Extraktionen
# sind es nicht.
MIN_FUER_LEERSIGNAL = 20


def markup_key(slug: str, docid: str) -> str:
    """`<slug>/markup/<docid>.txt` — Zwilling von `ftidx._text_key`."""
    return f"{slug}/markup/{docid}.txt"


def markup_key_for(rec: dict):
    """GCS-Key des Markup-Sidecars, oder None ohne Dokument.

    Die docid kommt aus `ftidx._docid_from_url` — dieselbe Ableitung wie beim
    Klartext-Sidecar. Eine zweite Ableitung hier hieße, dass die zwei
    byte-genauen TS-Ports (`frontend/lib/text-sidecar.ts` und `docid.ts` im
    Prompt-Loop-Repo) künftig DREI Regeln nachpflegen müssten.
    """
    doc = ftidx.vorlage_doc(rec)
    if not doc:
        return None
    return markup_key(rec.get("slug") or "", ftidx._docid_from_url(rec, doc))


def _ist_aktuell(eintrag, heute: str) -> bool:
    """Ob ein vorhandenes Sidecar den nächsten Versuch erspart.

    `eintrag` ist der Metadaten-Dict aus dem Listing (oder None bei einem
    Sidecar aus der Zeit vor der Versionskennung — das gilt als veraltet und
    wird nachgezogen). Zwei Gründe, es stehen zu lassen: es stammt von der
    laufenden Extraktor-Version, ODER es ist ein Leer-Marker, der noch keine
    `LEER_GNADE_TAGE` alt ist.
    """
    if not eintrag:
        return False
    if str(eintrag.get(META_VERSION) or "") != str(pdfmarkup.FORMAT_VERSION):
        return False
    leer = eintrag.get(META_LEER)
    if not leer:
        return True
    return _tage_her(leer, heute) < LEER_GNADE_TAGE


def _tage_her(datum: str, heute: str) -> int:
    """Tage zwischen zwei ISO-Daten; bei unlesbarem Wert „sehr lange her".

    Ein kaputtes Metadatum darf ein Dokument nicht dauerhaft aussperren —
    im Zweifel also erneut versuchen.
    """
    try:
        a = dt.date.fromisoformat(str(datum)[:10])
        b = dt.date.fromisoformat(str(heute)[:10])
    except ValueError:
        return LEER_GNADE_TAGE + 1
    return (b - a).days


def kandidaten(records, *, vorhanden=None, slug_filter=None, heute=None):
    """[(rec, key)] der Vorlagen, die ein Markup-Sidecar brauchen.

    Gefiltert wird über `summary_prompt.prompt_for`: hat eine Vorlagenart keinen
    Prompt, wird sie nie zusammengefasst und braucht kein Markup. Damit wächst
    die Menge automatisch mit, sobald die Registry eine Art dazubekommt — eine
    zweite, eigene Liste hier würde stumm auseinanderlaufen.

    `vorhanden` ist entweder eine Menge von Keys oder die reichere Karte
    key -> Metadaten aus `vorhandene_keys`. Mit der Karte fällt ein Sidecar
    einer ÄLTEREN `pdfmarkup.FORMAT_VERSION` von selbst wieder in den Topf:
    ein Bump der Erkennungsregeln heilt den Bestand dann über die nächsten
    Läufe, statt an einen gemerkten Handgriff gebunden zu sein.
    """
    vorhanden = vorhanden if vorhanden is not None else {}
    mit_version = isinstance(vorhanden, dict)
    heute = heute or dt.date.today().isoformat()
    raus = []
    for rec in records:
        if slug_filter and (rec.get("slug") or "") not in slug_filter:
            continue
        if summary_prompt.prompt_for(rec) is None:
            continue
        key = markup_key_for(rec)
        if not key:
            continue
        if mit_version:
            if _ist_aktuell(vorhanden.get(key), heute):
                continue
        elif key in vorhanden:
            continue
        raus.append((rec, key))
    return raus


def lauf_gesund(stats: dict) -> bool:
    """Ob ein Lauf plausibel gearbeitet hat — das Leer-Signal dieses Passes.

    Ein stiller Ausfall wirft nichts: liefert PyMuPDF nach einem Update zwar
    Text, aber nie mehr das Fett-Flag, schreibt der Pass munter marken-lose
    Sidecars und die Zusammenfassungen werden Stück für Stück schlechter, ohne
    dass irgendwo ein Fehler steht. Fettung ist in Ratsvorlagen allgegenwärtig
    (gemessen 99 %), deshalb ist ein größerer Lauf ganz ohne Auszeichnung ein
    Defekt. Ein kleiner Lauf nicht: drei Bild-Scans hintereinander sind Alltag.
    """
    geschrieben = stats.get("geschrieben", 0)
    if geschrieben < MIN_FUER_LEERSIGNAL:
        return True
    return stats.get("mit_marken", 0) > 0


def vorhandene_keys(s3, slugs) -> dict:
    """key -> Objekt-Metadaten aller schon gebauten Markup-Sidecars.

    Ein billiger Listen-Durchgang je Kommune, derselbe Zugriff wie
    `ftidx._sidecar_sizes` — tausende Einzel-HEADs wären der einzige andere Weg,
    den Lauf idempotent zu machen. Die Metadaten stehen im Listing mit drin und
    tragen die Extraktor-Version.
    """
    karte = {}
    for slug in slugs:
        for blob in s3.list_blobs(prefix=f"{slug}/markup/"):
            karte[blob.name] = getattr(blob, "metadata", None) or {}
    return karte


def _download(url: str):
    """PDF aus dem Bucket, sonst über die bewachte Session vom Portal."""
    return dokument_abruf.laden(url, timeout=DOWNLOAD_TIMEOUT, kennung="markup")


def _schreibe(s3, key: str, text: str, *, heute: str = None) -> None:
    """Sidecar ablegen — leerer Text wird zum datierten Leer-Marker.

    Der Marker ist 0 Byte, der Leseweg fällt also unverändert auf das
    Klartext-Sidecar zurück; er sagt nur diesem Pass, dass der Versuch schon
    gelaufen ist.
    """
    meta = {META_VERSION: pdfmarkup.FORMAT_VERSION}
    if not text.strip():
        meta[META_LEER] = heute or dt.date.today().isoformat()
    s3util.put_bytes(s3, key, text.encode("utf-8"),
                     content_type="text/plain; charset=utf-8",
                     cache_control="public, max-age=300",
                     metadata=meta)


def hole(s3, rec: dict, *, extrahieren: bool = True, force: bool = False) -> str:
    """Markup-Text einer Vorlage; baut ihn bei Bedarf und legt ihn ab.

    "" heißt "es gibt (noch) keinen" — der Aufrufer fällt dann auf das
    Klartext-Sidecar zurück. Zwei Fälle, in denen bewusst NICHTS geschrieben
    wird:

    * Ein gefülltes Sidecar liegt schon da und die Extraktion bringt heute
      nichts. Leer ersetzt nie gefüllt, auch bei `force` nicht.

    Bringt die Extraktion nichts und liegt auch nichts Gefülltes da (Bild-Scan
    ohne Textebene, kaputtes PDF, Timeout), entsteht ein DATIERTER 0-Byte-Marker
    (`META_LEER`). Er hält den nächsten Lauf `LEER_GNADE_TAGE` lang ab — ohne
    ihn liefe dasselbe PDF stündlich erneut durch Download und Extraktion.

    extrahieren=False liest nur (Frontend-Leseweg, `--dry-run`).
    """
    key = markup_key_for(rec)
    if not key:
        return ""
    alt = ""
    blob = s3.get_blob(key)
    if blob is not None:
        alt = blob.download_as_bytes().decode("utf-8", "replace")
        if alt.strip() and not force:
            return alt
    if not extrahieren:
        return alt
    doc = ftidx.vorlage_doc(rec)
    pdf = _download((doc or {}).get("url") or "")
    if not pdf:
        return alt
    neu = pdfmarkup.markup_aus_pdf(pdf, timeout=EXTRACT_TIMEOUT)
    if not neu.strip() and alt.strip():
        return alt  # leer ersetzt nie gefüllt
    _schreibe(s3, key, neu)
    return neu if neu.strip() else ""


def run(s3=None, *, records=None, slug=None, max_neu=MAX_NEU, dry_run=False,
        force=False, log=print) -> dict:
    """Fehlende Markup-Sidecars nachziehen.

    Statistik {kandidaten, geschrieben, leer, mit_marken, offen, gesund}.
    `offen` sagt, wie viel der Deckel hat liegen lassen (drainiert über die
    Folgeläufe), `gesund` ist das Urteil aus `lauf_gesund` — das Leer-Signal
    dieses Passes, das der Aufrufer meldet.
    """
    s3 = s3 or s3util.get_client()
    if records is None:
        records = ftidx._load_explorer()
    slug_filter = {s.strip() for s in slug.split(",")} if slug else None
    slugs = sorted({(r.get("slug") or "") for r in records
                    if not slug_filter or (r.get("slug") or "") in slug_filter})
    schon = {} if force else vorhandene_keys(s3, slugs)
    offen = kandidaten(records, vorhanden=schon, slug_filter=slug_filter)
    stats = {"kandidaten": len(offen), "geschrieben": 0, "leer": 0,
             "mit_marken": 0,
             "offen": max(0, len(offen) - (max_neu or len(offen)))}
    dran = offen[:max_neu] if max_neu else offen
    if dry_run:
        # `gesund` steht auch hier im Ergebnis: ein Aufrufer, der es liest, soll
        # nicht daran scheitern, dass gerade --dry-run gesetzt war.
        stats["gesund"] = True
        log(f"[markup] dry-run: {len(dran)} von {len(offen)} würden gebaut")
        return stats

    def arbeite(paar):
        rec, key = paar
        return key, hole(s3, rec, force=force)

    with futures.ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for key, text in ex.map(arbeite, dran):
            if text.strip():
                stats["geschrieben"] += 1
                if pdfmarkup.hat_markup(text):
                    stats["mit_marken"] += 1
            else:
                stats["leer"] += 1
            log(f"[markup] {'ok    ' if text.strip() else 'leer  '} {key}")
    stats["gesund"] = lauf_gesund(stats)
    log(f"[markup] {stats['geschrieben']} gebaut ({stats['mit_marken']} mit "
        f"Auszeichnung), {stats['leer']} ohne Text, {stats['offen']} offen")
    if not stats["gesund"]:
        log("[markup] WARNUNG: kein einziges Dokument trug eine Auszeichnung — "
            "das deutet auf einen defekten Extraktor, nicht auf den Bestand")
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Markup-Sidecars (Fett/Durchstreichung) bauen und pflegen.")
    ap.add_argument("--slug", default=None,
                    help="Nur diese Kommune(n), komma-getrennt.")
    ap.add_argument("--max-neu", type=int, default=MAX_NEU,
                    help="Deckel pro Lauf; 0 = ohne Deckel (Bestands-Backfill).")
    ap.add_argument("--force", action="store_true",
                    help="Vorhandene Sidecars neu extrahieren (nach einer "
                         "Änderung der Erkennungsregeln in pdfmarkup.py). "
                         "Ein leeres Ergebnis ersetzt trotzdem nie ein "
                         "gefülltes Sidecar.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Nichts schreiben, nur zählen.")
    args = ap.parse_args()
    stats = run(slug=args.slug, max_neu=args.max_neu or None,
                dry_run=args.dry_run, force=args.force)
    print(f"[markup] {stats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
