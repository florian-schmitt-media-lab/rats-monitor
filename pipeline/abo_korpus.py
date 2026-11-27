"""Lesezugriff auf den Dokumentenbestand für das Themen-Abo.

Bündelt, was Vorfilter, Urteil und Simulation an Daten brauchen: Vorlagen aus
`data/explorer.json`, Sitzungsdokumente aus `data/sitzungen.json` und die
Volltexte aus den Text-Sidecars. Alles über die öffentlichen GCS-URLs, also
ohne Credentials.

Die docid-Ableitung wird bewusst aus `build_fulltext_db` IMPORTIERT und nicht
nachgebaut: sie existiert bereits in drei byte-genauen Ports (Python, zwei
TypeScript), und ein vierter, der irgendwann abweicht, liefert 404 statt
Volltext — der Fehler wäre ein stiller Recall-Verlust.

Volltexte werden lokal zwischengespeichert (`ABO_CACHE_DIR`, Default
`.abo-cache`). Ohne Cache zieht jeder Simulationslauf dieselben Sidecars
erneut; mit Cache kostet die zweite Iteration nichts, und genau davon leben
Kalibrier-Durchläufe.
"""

import json
import os
import pathlib
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import s3util
from build_fulltext_db import _docid_from_url, _session_docid, _text_key

BASE = s3util.PUBLIC_BASE
CACHE_DIR = pathlib.Path(os.environ.get("ABO_CACHE_DIR") or ".abo-cache")
TIMEOUT = 30


def _get(url: str, timeout: int = TIMEOUT) -> bytes:  # http-konvention: eigener Bucket (Aufrufer setzen BASE davor)
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return r.read()


def _cache_pfad(schluessel: str) -> pathlib.Path:
    sicher = urllib.parse.quote(schluessel, safe="")
    return CACHE_DIR / sicher


def _cached(schluessel: str, laden, *, ttl_sekunden: int = None) -> str:
    """Liest `schluessel` aus dem lokalen Cache oder holt ihn per `laden()`.

    Ein leerer Text (Sidecar wartet auf OCR) wird ebenfalls gecacht, aber als
    Leerdatei — sonst würde jeder Lauf erneut vergeblich anfragen."""
    p = _cache_pfad(schluessel)
    if p.exists():
        if ttl_sekunden is None:
            return p.read_text(encoding="utf-8")
        import time
        if time.time() - p.stat().st_mtime < ttl_sekunden:
            return p.read_text(encoding="utf-8")
    text = laden()
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return text


def lade_index(*, ttl_sekunden: int = 3600) -> list:
    """Alle Vorlagen aus data/explorer.json."""
    roh = _cached("explorer.json",
                  lambda: _get(f"{BASE}/data/explorer.json", 120).decode("utf-8"),
                  ttl_sekunden=ttl_sekunden)
    return json.loads(roh)


def lade_sitzungen(*, ttl_sekunden: int = 3600) -> list:
    roh = _cached("sitzungen.json",
                  lambda: _get(f"{BASE}/data/sitzungen.json", 120).decode("utf-8"),
                  ttl_sekunden=ttl_sekunden)
    return json.loads(roh)


def volltext(text_key: str) -> str:
    """Volltext eines Sidecars; leerer String, wenn er fehlt oder OCR aussteht."""
    def laden():
        try:
            return _get(f"{BASE}/{text_key}").decode("utf-8", "replace")
        except Exception:
            return ""
    return _cached(text_key, laden)


def volltexte(text_keys, *, workers: int = 8) -> dict:
    """Mehrere Sidecars parallel; Reihenfolge egal, Ergebnis als Map."""
    keys = list(dict.fromkeys(k for k in text_keys if k))
    if not keys:
        return {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        texte = list(ex.map(volltext, keys))
    return dict(zip(keys, texte))


def kandidat_aus_vorlage(rec: dict) -> dict:
    """Ein Vorlagen-Record als einheitliches Kandidaten-Dict.

    `text_keys` enthält Haupt-PDF und Anlagen: das Thema steht oft nur in einer
    Anlage, und ein Abo, das nur den Betreff prüft, verpasst genau die Fälle,
    für die der Ratsmonitor gebaut wurde.
    """
    keys = []
    for d in rec.get("dokumente") or []:
        if d.get("url"):
            keys.append(_text_key(rec.get("slug") or "", _docid_from_url(rec, d)))
    if not keys and rec.get("pdf_view_url"):
        keys.append(_text_key(rec.get("slug") or "",
                              _docid_from_url(rec, {"url": rec["pdf_view_url"]})))
    return {
        "id": rec.get("id"),
        "typ": "vorlage",
        "doktyp": "vorlage",
        "slug": rec.get("slug"),
        "stadt": rec.get("stadt"),
        "kommune": rec.get("kommune"),
        "betreff": rec.get("betreff") or "",
        "vorlagenart": rec.get("vorlagenart"),
        "vorlagennummer": rec.get("vorlagennummer"),
        "datum": rec.get("freigabedatum"),
        "detail_url": rec.get("detail_url"),
        "pdf_view_url": rec.get("pdf_view_url"),
        "beratungen": rec.get("beratungen") or [],
        "text_keys": list(dict.fromkeys(keys)),
    }


# Sitzungsdoktypen, die KEIN Abo-Kandidat werden.
#
# Der Protokollauszug ist der Protokollabschnitt EINES Tagesordnungspunkts. Zwei
# Gründe, beide gemessen:
#   1. Die Kandidaten-Id ist `<sitzung>#<doktyp>` — eine große Ratssitzung
#      bringt Dutzende Auszüge mit, die alle dieselbe Id trügen.
#      `zustellung.geliefert` merkt sich dann einen davon und verschluckt die
#      übrigen; ein eindeutiger Schlüssel wäre zwar zu bauen, aber:
#   2. inhaltlich ist der Auszug die Vorlage plus ihr Ergebnis, und die Vorlage
#      steht ohnehin im Korpus. Das Ergebnis erreicht das Abo über ihre neu
#      erzeugte Kurzzusammenfassung (build_beschluss_status/build_summaries) —
#      eine zweite Meldung zum selben Vorgang wäre Doppelzustellung.
_KEIN_KANDIDAT = frozenset({"protokollauszug"})


def kandidaten_aus_sitzung(sitz: dict) -> list:
    """Ein Kandidat pro Sitzungsdokument (Protokoll, Beschlussübersicht, …).

    Bewusst pro Dokument statt pro Sitzung: ein Protokoll und die zugehörige
    Tagesordnung sind für ein Abo verschiedene Ereignisse zu verschiedenen
    Zeitpunkten.

    AUSSER Protokollauszügen (`_KEIN_KANDIDAT`) — s. dort.
    """
    out = []
    slug = sitz.get("slug") or ""
    for d in sitz.get("dokumente") or []:
        url = d.get("url")
        if not url or d.get("doktyp") in _KEIN_KANDIDAT:
            continue
        name = url.split(f"/{slug}/", 1)[-1] if f"/{slug}/" in url else url
        key = _text_key(slug, _session_docid(f"{slug}/{name}", slug))
        out.append({
            "id": f"{sitz.get('id')}#{d.get('doktyp')}",
            "typ": "sitzung",
            "doktyp": d.get("doktyp"),
            "slug": slug,
            "stadt": sitz.get("stadt"),
            "kommune": sitz.get("kommune"),
            "betreff": d.get("label") or d.get("doktyp") or "",
            "gremium": sitz.get("gremium"),
            "datum": d.get("freigabedatum") or sitz.get("sitzungsdatum"),
            "sitzungsdatum": sitz.get("sitzungsdatum"),
            "detail_url": sitz.get("detail_url"),
            "pdf_view_url": url,
            "beratungen": [],
            "text_keys": [key],
        })
    return out


def alle_kandidaten(*, mit_sitzungen: bool = True) -> list:
    """Der komplette Bestand als Kandidaten-Liste."""
    out = [kandidat_aus_vorlage(r) for r in lade_index()]
    if mit_sitzungen:
        for s in lade_sitzungen():
            out.extend(kandidaten_aus_sitzung(s))
    return out
