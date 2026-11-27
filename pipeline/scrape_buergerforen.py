#!/usr/bin/env python3
"""Sammler für die Osnabrücker Bürgerforen-Protokolle.

BEWUSST AUSSERHALB des RIS-Adapter-Modells: die Bürgerforen liegen nicht in einem
Ratsinformationssystem, sondern auf der TYPO3-Website demokratisch.osnabrueck.de.
Ein Übersichts-GET liefert die (aktuell 8) Foren; jede Forumsseite listet ihre
Protokolle als direkte PDF-Links (kein Paginieren, komplette Historie inline).

Reine Parser (parse_forum_links/parse_protokolle/parse_datum) sind netzfrei
unit-getestet. Der Netz-Teil (harvest) lädt neue Protokoll-PDFs idempotent nach
GCS unter osnabrueck/buergerforen/<forum>/<datei>.pdf.

Abgerufen wird über `scrape_vorlagen.make_session`, also mit robots.txt-Prüfung
und ehrlichem User-Agent. Die Foren hängen am Slug `osnabrueck`. Der Stundenlauf
ruft dieses Modul nicht auf, es bleibt ein eigenständiger Sammler.

CLI:
  ./.venv/bin/python scrape_buergerforen.py            # nach GCS laden
  ./.venv/bin/python scrape_buergerforen.py --dry-run  # nur anzeigen
"""
import os
import re
import sys
import time
from urllib.parse import urljoin

from bs4 import BeautifulSoup

import s3util
from scrape_vorlagen import make_session, sanitize

HOST = "https://demokratisch.osnabrueck.de"
OVERVIEW = HOST + "/de/mitwirken/buergerforen/alle-buergerforen-im-ueberblick/"
SLUG = "osnabrueck"
PAUSE = 0.3

_MONATE = {
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5,
    "juni": 6, "juli": 7, "august": 8, "september": 9, "oktober": 10,
    "november": 11, "dezember": 12,
}


def parse_forum_links(overview_html: str, host: str = HOST):
    """Absolute URLs aller Bürgerforen aus der Übersichtsseite (dedupliziert)."""
    soup = BeautifulSoup(overview_html, "html.parser")
    urls, seen = [], set()
    for a in soup.find_all("a", href=True):
        href = a["href"]
        if "buergerforum-" not in href:
            continue
        full = urljoin(host + "/", href)
        if full not in seen:
            seen.add(full)
            urls.append(full)
    return urls


def parse_datum(dateiname: str, titel: str):
    """ISO-Datum (YYYY-MM-DD) aus Dateiname (bevorzugt) oder Titel.

    Formate: ISO (2026-03-11), DD.MM.YYYY (21.05.2025), DD-MM-YYYY (14-12-2023),
    Fallback deutsches Datum im Titel ('28. Oktober 2025')."""
    s = dateiname or ""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m = re.search(r"(\d{2})[.\-](\d{2})[.\-](\d{4})", s)
    if m:
        return f"{m.group(3)}-{m.group(2)}-{m.group(1)}"
    m = re.search(r"(\d{1,2})\.\s*([A-Za-zÄÖÜäöüß]+)\s+(\d{4})", titel or "")
    if m and m.group(2).lower() in _MONATE:
        return f"{m.group(3)}-{_MONATE[m.group(2).lower()]:02d}-{int(m.group(1)):02d}"
    return None


def parse_protokolle(forum_html: str, host: str = HOST):
    """Protokoll-PDFs einer Forumsseite (dedupliziert per URL).

    Rückgabe: [{pdf_url, titel, dateiname, datum}]."""
    soup = BeautifulSoup(forum_html, "html.parser")
    out, seen = [], set()
    for a in soup.find_all("a", href=re.compile(r"\.pdf$", re.I)):
        href = a["href"]
        if "protokolle_buergerforen" not in href.lower():
            continue
        pdf_url = urljoin(host + "/", href)
        if pdf_url in seen:
            continue
        seen.add(pdf_url)
        titel = (a.get("title") or a.get_text(" ", strip=True) or "").strip()
        dateiname = (a.get("download") or href.rsplit("/", 1)[-1]).strip()
        out.append({"pdf_url": pdf_url, "titel": titel, "dateiname": dateiname,
                    "datum": parse_datum(dateiname, titel)})
    return out


# ---------------------------------------------------------------------------
# Netz-Teil (harvest)
# ---------------------------------------------------------------------------
def _forum_slug(url: str) -> str:
    m = re.search(r"(buergerforum-[^/]+)", url)
    return m.group(1) if m else sanitize(url)[:60]


def bf_key(forum_slug: str, dateiname: str) -> str:
    return f"{SLUG}/buergerforen/{forum_slug}/{sanitize(dateiname)}"


def harvest(dry_run=False):
    """Lädt neue Bürgerforen-Protokolle idempotent nach GCS."""
    s3 = None if dry_run else s3util.get_client()
    http = make_session()
    ov = http.get(OVERVIEW, timeout=60)
    ov.raise_for_status()
    forums = parse_forum_links(ov.text)
    print(f"[Bürgerforen] {len(forums)} Foren", flush=True)
    total_new = 0
    for furl in forums:
        fslug = _forum_slug(furl)
        try:
            time.sleep(PAUSE)
            fr = http.get(furl, timeout=60)
            fr.raise_for_status()
        except Exception as ex:
            print(f"   FEHLER {fslug}: {ex!r}", flush=True)
            continue
        prot = parse_protokolle(fr.text)
        print(f"   {fslug}: {len(prot)} Protokolle", flush=True)
        for p in prot:
            key = bf_key(fslug, p["dateiname"])
            if dry_run:
                print(f"      NEU? {p['datum']} {p['titel'][:50]} -> {key}", flush=True)
                continue
            if s3util.object_exists(s3, key):
                continue
            try:
                time.sleep(PAUSE)
                rp = http.get(p["pdf_url"], timeout=120)
                rp_ok = rp.status_code < 300 and rp.content[:4] == b"%PDF"
                if not rp_ok:
                    print(f"      SKIP (kein PDF) {p['pdf_url']}", flush=True)
                    continue
                s3util.put_pdf_bytes(s3, key, rp.content, metadata={
                    "slug": SLUG, "forum": fslug, "datum": p["datum"] or "",
                    "titel": p["titel"]})
                total_new += 1
            except Exception as ex:
                print(f"      FEHLER {p['pdf_url']}: {ex!r}", flush=True)
    print(f"[Bürgerforen] {total_new} neu nach GCS", flush=True)
    return total_new


if __name__ == "__main__":
    harvest(dry_run="--dry-run" in sys.argv)
