"""Einmaliger, gebundener OCR-Backfill für die bereits erkannten Bild-Scans.

Löst die als ocr_pending markierten (LEEREN) Text-Sidecars per Document AI OCR
auf und pflegt die Provenance-Datei data/ocr-docs.json (Frontend-Toggle "nur per
OCR durchsuchbar gemachte Dokumente").

Bewusst schlank + robust und NUR über die vorhandenen leeren Sidecars — nicht
über den ganzen Korpus: die Textebenen-Extraktion nicht-indexierter PDFs ist
Sache von build_fulltext_db (kann an pdfminer-Hängern bei Riesen-PDFs leiden;
darum hier für die Seitenzählung PyMuPDF statt pdfminer). Pro Dokument
try/except + Download-Timeout -> ein kaputtes/riesiges PDF bricht den Lauf nie ab.

    ./.venv/bin/python ocr_backfill.py [--recovered-keys DATEI] [--workers N] [--dry-run] [--recheck-blank]

--recovered-keys: Textdatei mit text_keys (eine pro Zeile) eines abgebrochenen
  Laufs, deren Sidecars schon gefüllt sind -> deren URLs kommen ohne erneutes OCR
  in data/ocr-docs.json (Provenance-Recovery).
"""
import argparse
import concurrent.futures as futures
import os
import io
import json
from datetime import datetime, timedelta, timezone

import dokument_abruf
import s3util
import pdftext
import docai_ocr
import healthcheck as hc
# Nur die stabilen (Parallel-Chat-)Helfer importieren -> ocr_backfill bleibt
# funktionsfähig, auch wenn build_fulltext_db anderweitig überarbeitet wird.
from build_fulltext_db import (_iter_docs, _docid_from_url, _load_explorer,
                               _load_sitzungen, _session_candidates,
                               _sitzungen_meta)

# Provenance-Datei fürs Frontend (Toggle "nur per OCR durchsuchbar gemacht").
OCR_DOCS_KEY = "data/ocr-docs.json"

# Skip-Liste: Sidecar-Keys reiner Bild-PDFs (Pläne, Luftbilder, Fotos), die aus
# der OCR dauerhaft leer ("blank") zurückkommen. Sie bleiben 0-Byte und würden
# sonst jeden stündlichen Lauf neu vergeblich ge-OCR-t (Download + Document AI).
# -> hier persistiert und aus dem Pool genommen (--recheck-blank prüft sie erneut).
BLANK_KEYS_KEY = "data/ocr-blank.json"

# Ein Sidecar, das so viele Recheck-Läufe in Folge leer blieb, gilt als gesichert
# textlos (reines Bild) und wird PERMANENT nicht mehr ge-OCR-t (auch nicht im
# täglichen Recheck). Bis dahin läuft es zur Selbstheilung im Recheck mit -> ein
# transient falsch geblacklistetes Dokument fängt sich innerhalb dieser Tage.
BLANK_PERMANENT_AFTER = 2

# Fehler-Quarantäne: Sidecar-Keys, deren PDF Document AI wiederholt ABLEHNT.
# Anlass (2026-09-23): vier kaputte PDFs lieferten jede Stunde `InvalidArgument`,
# blieben ocr_pending und hielten den Deadman-Ping vier Wochen lang an — 26
# Fehlalarme. Ein Key, der QUARANTAENE_AB Läufe in Folge scheitert, zählt nicht
# mehr für die Gesundheitsentscheidung und wird nur noch alle
# QUARANTAENE_RETRY_TAGE erneut versucht (Selbstheilung, falls das PDF an der
# Quelle ersetzt wurde). Format: {"keys": {key: {"fehler": n, "zuletzt": "JJJJ-MM-TT"}}}
FEHLER_KEYS_KEY = "data/ocr-errors.json"
QUARANTAENE_AB = 3
QUARANTAENE_RETRY_TAGE = 7

# Schutz gegen das Maskieren eines echten Ausfalls (drei Riegel):
# 1. Nur Dokument-Fehler zählen: Document AI hat GENAU diese Anfrage als
#    ungültig abgelehnt (InvalidArgument). Ausfall-Fehler (Unavailable,
#    PermissionDenied, NotFound am Processor, Quota, Timeout), Download-Fehler
#    und fehlendes URL-Mapping zählen nie, egal was sonst im Lauf passiert.
# 2. Nur bei nachgewiesenem Lebenszeichen: im selben Lauf hat Document AI auf
#    ein echtes Dokument geantwortet ('ocr'/'blank'), oder ein Kanarien-PDF
#    (eine Seite mit bekanntem Text, durch denselben Code-Pfad `ocr_pdf`) kam
#    mit Text zurück. Ein Ausfall, der sich als InvalidArgument für alles
#    tarnt (falscher Processor-Typ, Code-Fehler im Request), scheitert auch am
#    Kanarienvogel -> nichts zählt, der Ping bleibt aus.
# 3. Deckel: Würden in einem Lauf MEHR als so viele frische Dokumente
#    abgelehnt, sieht das nach Code-/Konfigurationsfehler aus, nicht nach einer
#    Häufung kaputter PDFs -> dann zählt keiner davon, und der Lauf alarmiert.
QUARANTAENE_MAX_ABGELEHNT_JE_LAUF = 10

_DOKUMENT_FEHLER = {"InvalidArgument"}

# Eigener Download mit großzügigem Timeout: die OCR-Ziele sind gescannte Pläne,
# oft deutlich größer als die textbasierten PDFs (build_fulltext_db nutzt 30s).
DOWNLOAD_TIMEOUT = 120

# Grenze der synchronen Document-AI-API je Datei (40 MB für alle Processor-
# Typen). Größere PDFs sind fast immer Karten und Pläne: sie werden nicht
# geladen und kommen als `zu_gross` auf eine EIGENE Skip-Liste. Nicht in
# ocr-blank.json: dort ist ein Key für build_summaries der Beleg „Deckblatt ohne
# Text" und schaltet auf den Text der Anlagen um. Format {"keys": {key: datum}}.
DOCAI_MAX_BYTES = 40 * 1000 * 1000
ZU_GROSS = dokument_abruf.ZU_GROSS
ZU_GROSS_KEY = "data/ocr-zu-gross.json"
# Nach so vielen Tagen wird ein zu großes PDF erneut angesehen (nur der Kopf der
# Antwort), falls die Quelle es durch ein kleineres ersetzt hat.
ZU_GROSS_RECHECK_TAGE = 30

# Wie viele Bild-Scans EIN Lauf höchstens erkennt. Der Job hat 900 s
# Task-Timeout und braucht je PDF grob 3-4 s (Download + Document AI); ohne
# Deckel sprengt ein Schwall frischer Scans (etwa nach einem Archiv-Backfill)
# das Budget, der Job wird gekillt, der Erfolgs-Ping bleibt
# aus und der Deadman alarmiert für einen Rückstand, den der nächste
# Stundenlauf ohnehin weiter abträgt. Der Rest ist nie verloren: die leeren
# Sidecars bleiben leer und stehen im nächsten Lauf wieder im Topf.
# 0 = ungedeckelt (bewusster Einmal-Lauf, bei dem jemand zusieht).
MAX_PRO_LAUF = int(os.environ.get("OCR_MAX_PRO_LAUF", "150"))


# Ab welchem Dokumentalter NICHT mehr ge-OCR-t wird (0 = keine Grenze).
# Document AI kostet je Seite. Fuer den laufenden Bestand ist das richtig
# investiert; fuer das Archiv nicht — ein gescanntes Protokoll von 2022 ist
# Recherche-Material und rechtfertigt die Seitenkosten nicht (bewusste
# Kostenentscheidung).
#
# Rollierend statt festes Stichdatum: ein Datum muesste jemand pflegen und
# veraltet still. Zum Einordnen der Zahl (gemessen 2026-08-26): das aelteste
# Vorlagendatum im laufenden Bestand ist 433 Tage alt, das Archiv-Fenster
# beginnt 1.912 Tage zurueck — 500 trennt beides sauber.
#
# Default 0: ohne ausdrueckliche Setzung aendert sich am Betrieb nichts.
MAX_ALTER_TAGE = int(os.environ.get("OCR_MAX_ALTER_TAGE", "0"))


def _ab_datum(keys: list, key2datum: dict, max_alter_tage: int, *, heute: str) -> list:
    """Nur Dokumente, die juenger sind als `max_alter_tage` (0 = alle).

    Ein UNBEKANNTES oder unlesbares Datum bleibt drin: es ist kein Beleg fuer
    „alt". Andersherum entschieden naehme eine Luecke in der Anreicherung ein
    frisches Dokument still aus der Volltextsuche — der teurere Fehler.
    Rein, getestet."""
    if not max_alter_tage or max_alter_tage <= 0:
        return list(keys)
    grenze = (datetime.fromisoformat(heute).date()
              - timedelta(days=max_alter_tage)).isoformat()
    out = []
    for k in keys:
        tag = (key2datum.get(k) or "")[:10]
        if len(tag) != 10 or tag >= grenze:
            out.append(k)
    return out


def _gedeckelt(pending: list, limit) -> list:
    """Die ersten `limit` offenen Keys (0/None/negativ = alle). Rein, getestet.

    Negativ wird ausdruecklich als "kein Deckel" gelesen und nicht an den Slice
    durchgereicht: `pending[:-1]` schnitte sonst vom ENDE ab und liesse still
    genau einen Scan liegen — ein Tippfehler in der Env-Var duerfte nicht in
    einem stillen Datenverlust enden.
    """
    return pending[:limit] if limit and limit > 0 else list(pending)


def _download(url: str):
    """PDF-Bytes, `ZU_GROSS` über der Grenze der synchronen API, None bei Fehler.

    Die Grenze greift vor dem Lesen: sechs Worker mit je einer 46-MB-Karte
    sprengten den Job (2026-09-24), und Document AI hätte sie ohnehin abgelehnt."""
    return dokument_abruf.laden(url, timeout=DOWNLOAD_TIMEOUT,
                                max_bytes=DOCAI_MAX_BYTES, kennung="ocr")


def _text_key_to_url(records):
    """Map <slug>/text/<docid>.txt -> öffentliche PDF-URL, aus explorer.json."""
    out = {}
    for rec, doc in _iter_docs(records):
        docid = _docid_from_url(rec, doc)
        key = f"{rec.get('slug')}/text/{docid}.txt"
        if doc.get("url"):
            out[key] = doc["url"]
    return out


def _text_key_to_datum(records):
    """Map <slug>/text/<docid>.txt -> Freigabedatum der Vorlage (aus explorer.json).

    Zwilling zu `_text_key_to_url`: dieselbe Schluesselbildung, nur das Datum
    statt der URL. Getrennt gehalten, weil die Alters-Bremse optional ist und
    der URL-Weg von ihr unberuehrt bleiben muss."""
    out = {}
    for rec, doc in _iter_docs(records):
        docid = _docid_from_url(rec, doc)
        out[f"{rec.get('slug')}/text/{docid}.txt"] = rec.get("freigabedatum")
    return out


def _session_text_key_to_datum(s3, slugs, meta):
    """Map Sitzungs-Sidecar-Key -> Sitzungsdatum.

    Braucht `meta` aus sitzungen.json — ohne das traegt der Kandidat kein
    Datum (die GCS-Objekt-Metadaten fuehren keins), und die Alters-Bremse
    liesse jedes Protokoll durch."""
    return {key: (rec.get("sitzungsdatum") or None)
            for (rec, _doc, _docid, key) in _session_candidates(s3, meta, slugs, {})}


def _session_text_key_to_url(s3, slugs):
    """Map <slug>/text/sitzung__<...>.txt -> öffentliche PDF-URL für Sitzungs-Docs.

    Sitzungs-PDFs (Protokolle) stehen NICHT in explorer.json -> _text_key_to_url
    kennt sie nicht. Wir enumerieren sie direkt aus dem Bucket (dieselbe Logik wie
    build_fulltext_db) und mappen ihren Sidecar-Key auf die PDF-URL, damit der
    OCR-Job auch gescannte Protokolle auflösen kann."""
    return {key: doc["url"]
            for (_rec, doc, _docid, key) in _session_candidates(s3, {}, slugs, {})}


def _parse_blank_doc(data):
    """data/ocr-blank.json -> (counts:dict, last_recheck:str|None).

    `counts` = Key -> Anzahl bestätigter Blanks. Robust gegen das Alt-Format (nur
    eine Key-Liste -> je Key count 1) und gegen Müll (leer starten statt crashen)."""
    if isinstance(data, dict):
        keys = data.get("keys")
        counts = {k: int(v) for k, v in keys.items()} if isinstance(keys, dict) else {}
        return (counts, data.get("last_recheck"))
    if isinstance(data, list):
        return ({k: 1 for k in data}, None)
    return ({}, None)


def _keys_to_skip(counts, *, daily_recheck, force_recheck, permanent_after=BLANK_PERMANENT_AFTER):
    """Welche leeren Sidecars in diesem Lauf NICHT ge-OCR-t werden.

    - force_recheck (--recheck-blank): nichts überspringen, alles neu prüfen.
    - daily_recheck (erster Lauf des Tages): nur als permanent gesicherte Blanks
      (count >= permanent_after) überspringen; frische laufen zur Selbstheilung mit.
    - sonst (stündlich): alle bekannten Blanks überspringen."""
    if force_recheck:
        return set()
    if daily_recheck:
        return {k for k, c in counts.items() if c >= permanent_after}
    return set(counts)


def _should_recheck(today, last_recheck):
    """Selbstheilung: einmal pro Kalendertag die noch nicht permanenten Blanks neu
    prüfen (transient falsch geblacklistete Dokumente heilen sich binnen weniger
    Tage). True, wenn heute noch kein Recheck lief."""
    return last_recheck != today


def _update_blank_counts(existing, results):
    """Persistierte Zähler fortschreiben: 'blank' erhöht den Key-Zähler (Richtung
    permanent), 'ocr' entfernt den Key (jetzt lesbar -> Selbstheilung), andere
    Status (Fehler) lassen ihn unberührt."""
    out = dict(existing)
    for key, _url, status in results:
        if status == "blank":
            out[key] = out.get(key, 0) + 1
        elif status == "ocr":
            out.pop(key, None)
    return out


def _update_zu_gross(existing: dict, results, *, heute: str) -> dict:
    """Skip-Liste der zu großen PDFs fortschreiben: 'zu_gross' nimmt auf bzw.
    bestätigt mit heutigem Datum, eine Antwort ('ocr'/'blank') gibt frei."""
    out = dict(existing)
    for key, _url, status in results:
        if status == "zu_gross":
            out[key] = heute
        elif status in ("ocr", "blank"):
            out.pop(key, None)
    return out


def _zu_gross_skip(liste: dict, *, heute: str, tage: int = ZU_GROSS_RECHECK_TAGE) -> set:
    """Die zu großen PDFs, die dieser Lauf überspringt: alle, deren letzte
    Bestätigung jünger als `tage` ist."""
    grenze = (datetime.fromisoformat(heute) - timedelta(days=tage)).date().isoformat()
    return {k for k, d in liste.items() if isinstance(d, str) and d > grenze}


def _parse_error_doc(data) -> dict:
    """data/ocr-errors.json -> {key: {"fehler": int, "zuletzt": str|None}}.

    Robust gegen Müll und fehlende Felder: im Zweifel leer starten statt den
    Lauf zu crashen (schlimmstenfalls zählt die Quarantäne von vorn)."""
    keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(keys, dict):
        return {}
    out = {}
    for k, v in keys.items():
        if not isinstance(v, dict):
            continue
        try:
            n = int(v.get("fehler", 0))
        except (TypeError, ValueError):
            continue
        if n > 0:
            out[k] = {"fehler": n, "zuletzt": v.get("zuletzt")}
            if v.get("grund"):
                out[k]["grund"] = v["grund"]
    return out


def _quarantaene(errs: dict, ab: int = QUARANTAENE_AB) -> set:
    """Keys, die mindestens `ab` Läufe in Folge dokument-spezifisch scheiterten."""
    return {k for k, v in errs.items() if v.get("fehler", 0) >= ab}


def _retry_faellig(errs: dict, quarantaene: set, *, heute: str,
                   retry_tage: int = QUARANTAENE_RETRY_TAGE) -> set:
    """Quarantäne-Keys, deren letzter Versuch mindestens `retry_tage` zurückliegt.

    Ein fehlendes/unlesbares Datum gilt als fällig (lieber einmal zu oft
    versuchen als ein Dokument für immer liegen lassen)."""
    grenze = (datetime.fromisoformat(heute).date()
              - timedelta(days=retry_tage)).isoformat()
    out = set()
    for k in quarantaene:
        tag = (errs.get(k, {}).get("zuletzt") or "")[:10]
        if len(tag) != 10 or tag <= grenze:
            out.add(k)
    return out


def _update_error_counts(existing: dict, results, abgelehnt: set, quarantaene: set,
                         *, heute: str, docai_lebt: bool, gruende: dict = None,
                         max_je_lauf: int = QUARANTAENE_MAX_ABGELEHNT_JE_LAUF) -> dict:
    """Fehlerzähler fortschreiben, einmal je Lauf und Key. Rein, getestet.

    - 'ocr'/'blank' (Document AI hat geantwortet): Key raus, die Serie ist gebrochen.
    - Quarantäne-Key (Stand Laufbeginn), der beim Retry wieder scheitert:
      Zähler bleibt, nur `zuletzt` rückt vor (Retry-Takt), kein Hochzählen.
    - 'ocr_error' zählt +1 nur, wenn ALLE drei Riegel offen sind (s. Kommentar
      an QUARANTAENE_MAX_ABGELEHNT_JE_LAUF): Key in `abgelehnt` (InvalidArgument),
      `docai_lebt` (echte Antwort oder Kanarien-PDF im selben Lauf), und nicht
      mehr als `max_je_lauf` frische Ablehnungen in diesem Lauf.
    - Alles andere (Download-Fehler, fehlendes URL-Mapping, Ausfall-Fehler)
      lässt den Zähler unverändert: weder hoch noch zurück.
    """
    out = {k: dict(v) for k, v in existing.items()}
    welle = _abgelehnt_welle(results, abgelehnt, quarantaene, max_je_lauf)
    for key, _url, status in results:
        if status in ("ocr", "blank"):
            out.pop(key, None)
        elif key in quarantaene:
            if key in out:
                out[key]["zuletzt"] = heute
        elif (status == "ocr_error" and key in abgelehnt
              and docai_lebt and not welle):
            eintrag = out.get(key, {"fehler": 0})
            out[key] = {"fehler": eintrag.get("fehler", 0) + 1, "zuletzt": heute}
            grund = (gruende or {}).get(key) or eintrag.get("grund")
            if grund:
                out[key]["grund"] = grund
    return out


def _abgelehnt_welle(results, abgelehnt: set, quarantaene: set,
                     max_je_lauf: int = QUARANTAENE_MAX_ABGELEHNT_JE_LAUF) -> bool:
    """True, wenn in diesem Lauf mehr als `max_je_lauf` frische (nicht schon
    quarantänierte) Dokumente abgelehnt wurden -> Riegel 3."""
    n = sum(1 for k, _u, s in results
            if s == "ocr_error" and k in abgelehnt and k not in quarantaene)
    return n > max_je_lauf


def _braucht_kanarie(results, abgelehnt: set, quarantaene: set) -> bool:
    """Ob ein Kanarien-PDF nötig ist, weil kein echtes Dokument Leben bewiesen hat:

    - frische Ablehnungen, aber keine einzige Antwort -> ohne Lebenszeichen
      dürften sie nicht Richtung Quarantäne zählen (Riegel 2);
    - alles Offene steht in Quarantäne -> der Lauf sieht ruhig aus, beweist
      aber nichts über Document AI (s. `_gesund`);
    - lauter `blank` und kein einziger Text (`_nur_blanks`)."""
    if _nur_blanks(results):
        return True
    if any(s in ("ocr", "blank") for _k, _u, s in results):
        return False
    frisch = any(s == "ocr_error" and k in abgelehnt and k not in quarantaene
                 for k, _u, s in results)
    n_relevant, _ = _relevante_ergebnisse(results, quarantaene)
    return frisch or (n_relevant == 0 and _ungeprueft(results, quarantaene))


# Ab so vielen `blank` ohne ein einziges `ocr` in einem Lauf zählen die Blanks
# nicht als Lebenszeichen. Käme `document.text` systematisch leer zurück
# (Feldmaske, Processor-Wechsel), sähe der Lauf sonst grün aus, und nach zwei
# Rechecks stünde der ganze Bestand permanent auf der Skip-Liste. Einzelne
# echte Bild-PDFs (Karten, Fotos) bleiben darunter.
ALLE_BLANK_AB = 5


def _nur_blanks(results) -> bool:
    status = [s for _k, _u, s in results]
    return status.count("blank") >= ALLE_BLANK_AB and "ocr" not in status


def _fuer_skip_liste(results, kanarie_ok):
    """Die Ergebnisse, die `ocr-blank.json` fortschreiben dürfen: ohne die
    Blanks eines Laufs, der nur Blanks brachte und dessen Kanarie keinen Text
    lieferte (`_nur_blanks`)."""
    if _nur_blanks(results) and not kanarie_ok:
        return [r for r in results if r[2] != "blank"]
    return results


def _ungeprueft(results, quarantaene: set) -> bool:
    """Offenes stand an, aber nichts davon erreichte Document AI: Quarantäne
    oder durchweg zu große PDFs. Das ist kein ruhiger Tag."""
    return bool(quarantaene) or any(s == "zu_gross" for _k, _u, s in results)


def _gesund(results, quarantaene: set, *, kanarie_ok=None) -> bool:
    """Deadman-Entscheidung mit Quarantäne. Rein, getestet.

    Quarantäne-Keys (Stand Laufbeginn) zählen nicht (`_relevante_ergebnisse`).
    Randfall: bleibt danach NICHTS übrig, obwohl Dokumente in Quarantäne offen
    sind, ist das kein ruhiger Tag, sondern ungeprüft -> gesund nur mit
    Lebenszeichen des Kanarien-PDFs. Sonst entscheidet `_run_healthy`."""
    if _nur_blanks(results):
        return bool(kanarie_ok)
    n, counts = _relevante_ergebnisse(results, quarantaene)
    if n == 0 and _ungeprueft(results, quarantaene):
        # Eine Antwort auf einen Quarantäne-Key (Retry-Tag, Dokument geheilt)
        # beweist genauso, dass Document AI lebt, wie die Kanarie.
        return bool(kanarie_ok) or any(s in ("ocr", "blank") for _k, _u, s in results)
    return _run_healthy(n, counts)


KANARIEN_TEXT = "Ratsmonitor Lebenszeichen"


def _kanarien_pdf() -> bytes:
    """Eine Seite mit großem, bekanntem Text (PyMuPDF, ohnehin Dependency)."""
    import fitz
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((72, 144), KANARIEN_TEXT, fontsize=36)
        return doc.tobytes()


def _kanarie(client, proc) -> bool:
    """Lebt Document AI? Ein Kanarien-PDF durch denselben Pfad wie jedes
    Dokument (`docai_ocr.ocr_pdf`); ok nur, wenn der bekannte Text zurückkommt.
    Kostet eine Seite und läuft nur, wenn kein echtes Dokument geantwortet hat."""
    try:
        raw = docai_ocr.ocr_pdf(_kanarien_pdf(), client, proc)
    except Exception as e:  # noqa: BLE001
        print(f"[ocr] Kanarien-PDF: KEIN Lebenszeichen von Document AI ({e!r})", flush=True)
        return False
    ok = "lebenszeichen" in (raw or "").lower()
    print(f"[ocr] Kanarien-PDF: {'Document AI lebt' if ok else 'KEIN Lebenszeichen'} "
          f"(Antwort {(raw or '')[:60]!r})", flush=True)
    return ok


def _relevante_ergebnisse(results, quarantaene: set):
    """(n, counts) nur über die Keys, die zu Laufbeginn NICHT in Quarantäne
    standen — das ist die Menge, über die `_run_healthy` entscheidet."""
    counts = {}
    n = 0
    for key, _url, status in results:
        # `zu_gross` hat Document AI nie erreicht: kein Lebenszeichen, kein Ausfall.
        if key in quarantaene or status == "zu_gross":
            continue
        n += 1
        counts[status] = counts.get(status, 0) + 1
    return n, counts


def _empty_sidecar_keys(s3, slugs):
    """Alle vorhandenen, LEEREN (0-Byte) Text-Sidecars = ocr_pending.

    `slugs` wird aus dem Index abgeleitet (keine hartkodierte Kommunen-Liste)."""
    keys = []
    for slug in slugs:
        for blob in s3.list_blobs(prefix=f"{slug}/text/"):
            if blob.size == 0:
                keys.append(blob.name)
    return keys


def _run_healthy(n_pending: int, counts: dict) -> bool:
    """Deadman-Kriterium für den Erfolgs-Ping am Laufende.

    Weil jeder OCR-Fehler PRO Dokument abgefangen wird (try/except), läuft
    main() auch bei einem TOTALEN Document-AI-Ausfall bis zum Ende durch -> ein
    naiver Ping am Laufende würde den Ausfall grün maskieren. Darum unterscheiden:

    - `n_pending == 0`: nichts zu tun (ruhiger Tag / alles erledigt) -> gesund,
      sonst gäbe es an jedem stillen Tag Fehlalarm.
    - sonst gesund gdw. Document AI auf mind. ein Dokument geantwortet hat
      (>=1 'ocr' ODER 'blank'; 'blank' = geantwortet, nur kein nutzbarer Text).
      Arbeit vorhanden, aber KEINE einzige Antwort (alles 'ocr_error'/
      'download_failed'/'kein_url_mapping') = systematischer Ausfall -> KEIN Ping
      -> der Deadman läuft in die Grace und alarmiert.

    Ein einzelnes kaputtes PDF neben sonstigem Erfolg bleibt gesund. Dauerhaft
    kaputte PDFs (Fehler-Quarantäne, FEHLER_KEYS_KEY) filtert der Aufrufer
    vorher heraus (`_relevante_ergebnisse`), sie gehen hier gar nicht ein.
    """
    if n_pending == 0:
        return True
    return counts.get("ocr", 0) + counts.get("blank", 0) > 0


def main():
    ap = argparse.ArgumentParser(description="OCR-Backfill für leere Text-Sidecars.")
    ap.add_argument("--recovered-keys", default=None,
                    help="Datei mit bereits OCR'ten text_keys (Provenance-Recovery).")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--max-pro-lauf", type=int, default=MAX_PRO_LAUF,
                    metavar="N", help="höchstens N Scans je Lauf (0 = alle)")
    ap.add_argument("--max-alter-tage", type=int, default=MAX_ALTER_TAGE,
                    metavar="N", help="Dokumente älter als N Tage nicht OCR-en "
                                      "(0 = keine Grenze; hält das Archiv aus "
                                      "Document AI heraus)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--recheck-blank", action="store_true",
                    help="Bekannte 'blank'-Sidecars (data/ocr-blank.json) erneut prüfen "
                         "statt überspringen (z.B. nach Processor-Update).")
    args = ap.parse_args()

    s3 = s3util.get_client()
    records = _load_explorer()
    key2url = _text_key_to_url(records)
    print(f"[ocr] explorer: {len(records)} Vorlagen, {len(key2url)} Dokument-Keys", flush=True)

    slugs = sorted({rec.get("slug") for rec in records if rec.get("slug")})
    # Sitzungs-Dokumente (Protokolle) stehen nicht in explorer.json -> ihr
    # Sidecar->URL-Mapping separat aus dem Bucket ziehen und mergen.
    session_map = _session_text_key_to_url(s3, slugs)
    key2url.update(session_map)
    print(f"[ocr] + {len(session_map)} Sitzungs-Dokument-Keys", flush=True)
    empty = _empty_sidecar_keys(s3, slugs)
    print(f"[ocr] leere Sidecars (ocr_pending): {len(empty)}", flush=True)

    # Alters-Bremse: das Archiv wird bewusst NICHT per Document AI erschlossen
    # (s. MAX_ALTER_TAGE). Die Datums-Karte wird nur gebaut, wenn die Bremse
    # ueberhaupt gesetzt ist — sonst kostete sie einen Zusatz-Read von
    # sitzungen.json fuer nichts.
    if args.max_alter_tage and args.max_alter_tage > 0:
        heute_iso = datetime.now(timezone.utc).date().isoformat()
        datum_map = _text_key_to_datum(records)
        datum_map.update(_session_text_key_to_datum(
            s3, slugs, _sitzungen_meta(_load_sitzungen())))
        vorher = len(empty)
        empty = _ab_datum(empty, datum_map, args.max_alter_tage, heute=heute_iso)
        ohne_datum = sum(1 for k in empty if not (datum_map.get(k) or ""))
        print(f"[ocr] Alters-Bremse {args.max_alter_tage} Tage: "
              f"{vorher - len(empty)} Archiv-Dokumente uebersprungen, "
              f"{len(empty)} bleiben ({ohne_datum} davon ohne bekanntes Datum "
              f"-> im Zweifel erfasst)", flush=True)

    # Bekannte Bild-PDFs ohne Textebene ('blank') aus dem Pool nehmen -> nicht
    # jede Stunde neu vergeblich ge-OCR-t. --recheck-blank hebt den Skip auf.
    # Robust gegen korrupte/halb-geschriebene Skip-Liste: im Zweifel leer starten
    # (schlimmstenfalls ein Lauf mit den ~94 Blanks wie vor dem Feature) statt den
    # ganzen (deadman-losen) Job vor dem ersten OCR crashen zu lassen.
    try:
        counts_before, last_recheck = _parse_blank_doc(
            s3util.get_json(s3, BLANK_KEYS_KEY, default=None))
    except Exception as e:  # noqa: BLE001
        print(f"[ocr] Warnung: {BLANK_KEYS_KEY} nicht lesbar ({e!r}), "
              f"starte mit leerer Skip-Liste", flush=True)
        counts_before, last_recheck = {}, None
    # Selbstheilung: der erste Lauf jedes Tages prüft die noch nicht permanenten
    # Blanks neu; ab BLANK_PERMANENT_AFTER Bestätigungen bleibt ein Key dauerhaft
    # draußen. --recheck-blank prüft sofort alles (auch permanente).
    today = datetime.now(timezone.utc).date().isoformat()
    daily_recheck = _should_recheck(today, last_recheck)
    did_recheck = args.recheck_blank or daily_recheck
    skip = _keys_to_skip(counts_before, daily_recheck=daily_recheck,
                         force_recheck=args.recheck_blank)
    try:
        zu_gross_before = (s3util.get_json(s3, ZU_GROSS_KEY, default=None) or {}).get("keys") or {}
    except Exception as e:  # noqa: BLE001 - schlimmstenfalls je Key ein Kopf-Abruf mehr
        print(f"[ocr] Warnung: {ZU_GROSS_KEY} nicht lesbar ({e!r})", flush=True)
        zu_gross_before = {}
    if not args.recheck_blank:
        skip = skip | _zu_gross_skip(zu_gross_before, heute=today)
    pending = [k for k in empty if k not in skip]
    if did_recheck:
        print(f"[ocr] Recheck-Lauf (letzter: {last_recheck or 'nie'}): "
              f"{len(skip)} permanente Blanks übersprungen, Rest wird geprüft", flush=True)
    print(f"[ocr] übersprungen (bekannt blank): {len(empty) - len(pending)}, "
          f"zu OCR-en: {len(pending)}", flush=True)

    # Fehler-Quarantäne: wiederholt abgelehnte PDFs nur alle
    # QUARANTAENE_RETRY_TAGE erneut versuchen, und dann ans Ende (der Deckel
    # soll frische Scans bevorzugen). Einträge, deren Sidecar nicht mehr offen
    # ist (inzwischen gefüllt, gelöscht, aus der Alters-Bremse gefallen), fliegen
    # aus der Datei, damit sie nicht endlos wächst.
    try:
        errs_raw = _parse_error_doc(s3util.get_json(s3, FEHLER_KEYS_KEY, default=None))
    except Exception as e:  # noqa: BLE001
        print(f"[ocr] Warnung: {FEHLER_KEYS_KEY} nicht lesbar ({e!r}), "
              f"starte mit leerer Quarantäne", flush=True)
        errs_raw = {}
    offen_set = set(empty)
    errs_before = {k: v for k, v in errs_raw.items() if k in offen_set}
    quar = _quarantaene(errs_before)
    faellig = _retry_faellig(errs_before, quar, heute=today)
    pending = ([k for k in pending if k not in quar]
               + [k for k in pending if k in faellig])
    offen = len(pending)
    pending = _gedeckelt(pending, args.max_pro_lauf)
    if len(pending) < offen:
        print(f"[ocr] Deckel {args.max_pro_lauf}/Lauf: {offen - len(pending)} "
              f"bleiben offen und kommen im nächsten Lauf dran.", flush=True)
    if quar:
        print(f"[ocr] Quarantäne ({len(quar)} Dokumente, >= {QUARANTAENE_AB} "
              f"Fehlschläge in Folge, zählen nicht für den Deadman; "
              f"{len(faellig & set(pending))} jetzt erneut versucht): "
              f"{sorted(quar)}", flush=True)

    # Provenance-Recovery: URLs schon gefüllter, in einem Abbruch OCR'ter Sidecars.
    recovered_urls = set()
    if args.recovered_keys:
        with open(args.recovered_keys) as f:
            for line in f:
                k = line.strip()
                if k and k in key2url:
                    recovered_urls.add(key2url[k])
        print(f"[ocr] Provenance-Recovery: {len(recovered_urls)} URLs aus {args.recovered_keys}",
              flush=True)

    client, proc = (None, None)
    if not args.dry_run:
        client, proc = docai_ocr.get_processor()
        print(f"[ocr] Document AI Processor {proc}", flush=True)

    abgelehnt = set()  # Keys, die Document AI als ungültig zurückwies (dokument-spezifisch)
    gruende = {}       # Key -> gekürzte Fehlermeldung (Diagnose direkt an ocr-errors.json)

    def work(key):
        url = key2url.get(key)
        if not url:
            return key, None, "kein_url_mapping"
        if args.dry_run:
            return key, url, "dry-run"
        pdf = _download(url)
        if pdf is ZU_GROSS:
            return key, url, "zu_gross"
        if pdf is None:
            return key, url, "download_failed"
        try:
            raw = docai_ocr.ocr_pdf(pdf, client, proc)  # Seitenzahl intern (PyMuPDF)
        except Exception as e:  # noqa: BLE001
            print(f"[ocr] OCR-Fehler {key}: {e!r}", flush=True)
            if type(e).__name__ in _DOKUMENT_FEHLER:
                abgelehnt.add(key)
                gruende[key] = str(e)[:160]
            return key, url, "ocr_error"
        norm = pdftext.normalize_text(raw)
        if not pdftext.is_usable(norm):
            return key, url, "blank"  # reiner Bild-Scan ohne Text (z.B. Plan) -> bleibt leer
        s3util.put_bytes(s3, key, norm.encode("utf-8"),
                         content_type="text/plain; charset=utf-8",
                         cache_control="public, max-age=300")
        return key, url, "ocr"

    fresh_urls = set()
    counts = {}
    results = []
    with futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for key, url, status in ex.map(work, pending):
            results.append((key, url, status))
            counts[status] = counts.get(status, 0) + 1
            print(f"[ocr] {status:>16}  {key}", flush=True)
            if status == "ocr" and url:
                fresh_urls.add(url)

    print(f"[ocr] Ergebnis: {counts}", flush=True)

    all_urls = recovered_urls | fresh_urls
    if args.dry_run:
        print(f"[ocr] dry-run: würde {len(all_urls)} URLs nach {OCR_DOCS_KEY} schreiben.", flush=True)
        return

    # Lebenszeichen: hat kein echtes Dokument geantwortet, entscheidet ein
    # Kanarien-PDF, ob Document AI lebt (Riegel 2 der Quarantäne, Randfall
    # "alles Offene in Quarantäne" in `_gesund`).
    antwort = any(st in ("ocr", "blank") for _k, _u, st in results)
    kanarie_ok = None
    if _braucht_kanarie(results, abgelehnt, quar):
        kanarie_ok = _kanarie(client, proc)
    # Lauter Blanks ohne einen Text beweisen nichts (`_nur_blanks`).
    docai_lebt = (antwort and not _nur_blanks(results)) or bool(kanarie_ok)

    # Skip-Liste fortschreiben: erneut-blank erhöht den Zähler (Richtung permanent),
    # jetzt-lesbare raus. last_recheck nur an einem Recheck-Lauf auf heute setzen.
    # Lauter Blanks bei toter Kanarie zählen nicht: sonst stünde der Bestand bei
    # systematisch leerem `document.text` nach zwei Rechecks permanent draußen.
    counts_after = _update_blank_counts(counts_before, _fuer_skip_liste(results, kanarie_ok))
    last_recheck_after = today if did_recheck else last_recheck
    if counts_after != counts_before or last_recheck_after != last_recheck:
        s3util.put_bytes(s3, BLANK_KEYS_KEY,
                         json.dumps({"keys": dict(sorted(counts_after.items())),
                                     "last_recheck": last_recheck_after},
                                    ensure_ascii=False).encode("utf-8"),
                         content_type="application/json; charset=utf-8",
                         cache_control="public, max-age=300")
    zu_gross_after = _update_zu_gross(zu_gross_before, results, heute=today)
    if zu_gross_after != zu_gross_before:
        def _zu_gross_fortschreiben(alt):
            neu = _update_zu_gross((alt or {}).get("keys") or {}, results, heute=today)
            return {"keys": dict(sorted(neu.items()))}
        s3util.cas_update(s3, ZU_GROSS_KEY, _zu_gross_fortschreiben, default=None,
                          cache_control="public, max-age=300")
    n_perm = sum(1 for c in counts_after.values() if c >= BLANK_PERMANENT_AFTER)
    print(f"[ocr] {BLANK_KEYS_KEY}: {len(counts_after)} bekannte Bild-PDFs ohne Text "
          f"({n_perm} permanent), last_recheck={last_recheck_after}; "
          f"{len(zu_gross_after)} über {DOCAI_MAX_BYTES // 1_000_000} MB in {ZU_GROSS_KEY}", flush=True)

    if _abgelehnt_welle(results, abgelehnt, quar):
        print(f"[ocr] WARNUNG: mehr als {QUARANTAENE_MAX_ABGELEHNT_JE_LAUF} frische "
              f"Ablehnungen in einem Lauf -> sieht systematisch aus, keine zählt "
              f"Richtung Quarantäne", flush=True)

    existing = s3util.get_json(s3, OCR_DOCS_KEY, default=[]) or []
    merged = set(existing if isinstance(existing, list) else []) | all_urls
    s3util.put_bytes(s3, OCR_DOCS_KEY,
                     json.dumps(sorted(merged), ensure_ascii=False).encode("utf-8"),
                     content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=300")
    print(f"[ocr] {OCR_DOCS_KEY}: {len(merged)} OCR-Dokumente "
          f"({len(fresh_urls)} frisch, {len(recovered_urls)} recovered)", flush=True)

    # Fehlerzähler fortschreiben. Über cas_update, weil ein gelesener Stand
    # verändert wird (manueller Lauf neben dem Scheduler-Lauf): der Mutator
    # rechnet auf dem FRISCHEN Stand neu und ist damit wiederholbar.
    ergebnis = {"errs": errs_before}

    def _fortschreiben(alt):
        frisch = {k: v for k, v in _parse_error_doc(alt).items() if k in offen_set}
        neu = _update_error_counts(frisch, results, abgelehnt, quar,
                                   heute=today, docai_lebt=docai_lebt,
                                   gruende=gruende)
        ergebnis["errs"] = neu
        if neu == _parse_error_doc(alt):
            return None  # nichts geändert -> nicht schreiben
        return {"keys": dict(sorted(neu.items()))}

    # Steht bewusst HINTER dem Provenance-Merge: wirft cas_update nach zu
    # vielen Konflikten, darf das die frischen URLs in ocr-docs.json nicht
    # kosten. Ein verlorener Zählerstand ist harmlos (nächster Lauf zählt weiter).
    try:
        s3util.cas_update(s3, FEHLER_KEYS_KEY, _fortschreiben, default=None,
                          cache_control="no-store")
        errs_after = ergebnis["errs"]
    except Exception as e:  # noqa: BLE001
        print(f"[ocr] Warnung: {FEHLER_KEYS_KEY} nicht geschrieben ({e!r}), "
              f"Quarantäne-Stand bleibt wie zu Laufbeginn", flush=True)
        errs_after = errs_before
    quar_after = _quarantaene(errs_after)
    neu_quar = sorted(quar_after - quar)
    geheilt = sorted(quar - quar_after)
    print(f"[ocr] {FEHLER_KEYS_KEY}: {len(errs_after)} Dokumente mit Fehlerserie, "
          f"{len(quar_after)} in Quarantäne"
          + (f", NEU in Quarantäne: {neu_quar}" if neu_quar else "")
          + (f", aus Quarantäne geheilt: {geheilt}" if geheilt else ""), flush=True)

    # Deadman-Switch (healthchecks.io): EIN Erfolgs-Ping am Ende eines gesunden
    # Laufs. Analog healthcheck.py KEIN /fail-Ping -> bleibt der Ping ~6 Läufe in
    # Folge aus (Doc-AI-Ausfall, Job-Crash, pausierter Scheduler), alarmiert
    # healthchecks.io per Mail. Eigene Failure-Domain: HC_PING_OCR ist unabhängig
    # von den Scraper-Pings (HC_PING_<slug>). No-op ohne gesetzte Env-Var.
    # Quarantäne-Keys (Stand Laufbeginn) zählen dabei nicht: ein dauerhaft
    # kaputtes PDF darf den Ping nicht wochenlang anhalten (`_gesund`).
    n_relevant, counts_relevant = _relevante_ergebnisse(results, quar)
    if _gesund(results, quar, kanarie_ok=kanarie_ok):
        hc.ping_success("ocr")
    elif _nur_blanks(results):
        print(f"[ocr] KEIN Deadman-Ping: {counts_relevant} ohne einen einzigen Text, "
              "und das Kanarien-PDF bekam keinen -> Deadman alarmiert.", flush=True)
    elif n_relevant == 0:
        print("[ocr] KEIN Deadman-Ping: alles Offene steht in Quarantäne oder war "
              "zu groß, und das "
              "Kanarien-PDF bekam keine Antwort -> Deadman alarmiert.", flush=True)
    else:
        print("[ocr] KEIN Deadman-Ping: Arbeit vorhanden, aber keine einzige "
              f"Document-AI-Antwort ({counts_relevant}) -> Deadman alarmiert.", flush=True)


if __name__ == "__main__":
    main()
