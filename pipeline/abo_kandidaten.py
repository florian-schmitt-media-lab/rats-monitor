"""Kandidatengewinnung — welche Dokumente kommen überhaupt vors Urteil?

Gemessen am echten Bestand ist das die Stelle, an der ein Themen-Abo gewinnt
oder verliert. Eine Kandidatur allein über Metadaten (Betreff, Kommune) fand
für ein Windkraft-Thema in einer Samtgemeinde NULL Dokumente, während der Volltext-Index 18
liefert: das Thema steht im Dokumenttext, nicht in der Betreffzeile. Genau
dafür existiert der Ratsmonitor.

Deshalb zwei Wege, die vereinigt werden:

1. VOLLTEXT — der bestehende Such-Service (FTS5 über Betreff und Volltext).
   Er kennt keine Filter, dafür den gesamten Dokumenttext. Seine Treffer
   tragen `slug` und `doc_id`, woraus sich der Text-Sidecar-Key und damit das
   zugehörige Dokument eindeutig ergibt - kein URL-Raten nötig.
2. METADATEN — der lokale Vorfilter über Betreff, Kommune und Gremium. Er
   fängt, was der Volltext-Index (noch) nicht hat: frisch erfasste Dokumente,
   deren Sidecar noch leer ist, und gescannte PDFs, die auf Texterkennung
   warten.

Beide Wege liefern nur Vorschläge. Rahmen (Portal, Kommune, Dokumentart) und
Ausschlüsse werden anschließend auf die Vereinigung angewendet, damit ein
FTS-Treffer aus der Nachbarkommune nicht durchrutscht.
"""

import json
import os
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import abo_regel
import s3util

SEARCH_URL = (os.environ.get("SEARCH_URL")
              or s3util._ENV.get("SEARCH_URL")
              or "https://ratsmonitor-search-000000000000.europe-west3.run.app")
FTS_LIMIT = 500
TIMEOUT = 60


def fts_suche(term: str, *, limit: int = FTS_LIMIT) -> list:  # http-konvention: eigener Such-Dienst
    """Ein Suchbegriff gegen den Volltext-Index. Fehler sind nie fatal:
    fällt die Suche aus, bleibt der Metadaten-Weg."""
    url = (f"{SEARCH_URL}/search?q={urllib.parse.quote(term)}"
           f"&limit={int(limit)}")
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception:
        return []


def text_key_aus_hit(hit: dict) -> str:
    """Sidecar-Key eines Suchtreffers — die Brücke zurück zum Dokument."""
    slug, doc_id = hit.get("slug"), hit.get("doc_id")
    return f"{slug}/text/{doc_id}.txt" if slug and doc_id else ""


def text_key_index(alle: list) -> dict:
    """Map Sidecar-Key -> Kandidat. Ein Kandidat kann mehrere Keys haben
    (Vorlage plus Anlagen), jeder zeigt auf dasselbe Dokument."""
    out = {}
    for kand in alle:
        for key in kand.get("text_keys") or []:
            out.setdefault(key, kand)
    return out


def suchbegriffe(regel: dict) -> list:
    """Welche Begriffe gehen an den Volltext-Index?

    Nur die erste Gruppe (das Sachthema). Die weiteren Gruppen grenzen den
    Vorgang ein; sie als Suchbegriff zu nutzen hieße, nach "neubau" zu suchen
    und den halben Landkreis einzusammeln.
    """
    gruppen = regel.get("any_of") or []
    return list(gruppen[0]) if gruppen else []


def kandidaten(regel: dict, alle: list, *, workers: int = 6,
               limit: int = FTS_LIMIT, suche=None) -> list:
    """Vereinigung beider Wege, danach Rahmen und Ausschlüsse."""
    suche = suche or fts_suche
    per_key = text_key_index(alle)
    gefunden = {}

    begriffe = suchbegriffe(regel)
    if begriffe:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            trefferlisten = list(ex.map(
                lambda t: suche(t, limit=limit), begriffe))
        for hits in trefferlisten:
            for hit in hits or []:
                kand = per_key.get(text_key_aus_hit(hit))
                if kand:
                    gefunden[kand["id"]] = kand

    for kand in alle:
        if kand["id"] not in gefunden and abo_regel.trifft_grob(regel, kand):
            gefunden[kand["id"]] = kand

    # Der Volltext-Index kennt keine Filter - Portal, Kommune, Dokumentart und
    # Ausschlüsse gelten trotzdem.
    return [k for k in gefunden.values() if abo_regel._rahmen_passt(regel, k)]
