#!/usr/bin/env python3
"""Einmal-Reparatur: abgeschnittene Beratungs-Status ('zur') neu einlesen.

Hintergrund: `parse_beratungen` las den Status bis 2026-08-06 mit einem
Ein-Wort-Muster. Die Session-Instanzen, die 'öffentlich - zur Vorberatung'
statt 'öffentlich - Vorberatung' schreiben (bohmte,
hilter), landeten damit mit dem blossen Fuellwort 'zur' im Index — im Explorer
stand als Badge der Beratungsfolge ein sinnloses 'zur'.

Der Parser ist gefixt, aber der stündliche Lauf holt die Beratungsfolge einer
schon erfassten Vorlage nicht erneut (`fetch_meta=False`) — der Bestand bleibt
also falsch, bis er gezielt neu gelesen wird. Genau das macht dieses Skript:
je betroffener Vorlage vo0053.asp neu lesen, das Sidecar zurueckschreiben und
anschliessend NUR das Feld `beratungen` der betroffenen Einträge in
data/explorer.json patchen (kein Voll-Rebuild, kein Anfassen anderer Felder).

  ./.venv/bin/python repair_beratung_status.py --dry-run
  ./.venv/bin/python repair_beratung_status.py
"""
import argparse
import json

import adapter_session as A
import s3index
import s3util
from scrape_vorlagen import make_session

# Nur Session-Kommunen können betroffen sein (nur ihr RIS schreibt 'zur <Status>').
SLUGS = sorted(A.CITIES)


def ist_abgeschnitten(beratungen) -> bool:
    """True, wenn ein Status nur aus dem Fuellwort 'zur' besteht."""
    return any((b.get("status") or "").strip().lower() == "zur"
               for b in (beratungen or []))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true",
                    help="nur lesen und melden, nichts schreiben")
    ap.add_argument("--limit", type=int, default=0, help="max. N Vorlagen (Test)")
    args = ap.parse_args()

    bucket = s3util.get_client()
    records = s3index.load_records_from_gcs(bucket, SLUGS)
    betroffen = [r for r in records if ist_abgeschnitten(r.get("beratungen"))]
    if args.limit:
        betroffen = betroffen[: args.limit]
    print(f"Sidecars gelesen: {len(records)} | betroffen: {len(betroffen)}")

    session = make_session()
    fixes = {}          # index-id -> neue beratungen
    unverändert = fehler = 0
    for i, rec in enumerate(betroffen, 1):
        slug, kvonr = rec.get("slug"), rec.get("source_id")
        neu = A.parse_beratungen(session, A.CITIES[slug], kvonr)
        if not neu or ist_abgeschnitten(neu):
            fehler += 1
            print(f"  [{i}/{len(betroffen)}] {slug}:{kvonr} — nicht reparierbar: {neu}")
            continue
        alt = rec.get("beratungen") or []
        if neu == alt:
            unverändert += 1
            continue
        fixes[s3index.record_id(rec)] = neu
        if not args.dry_run:
            rec["beratungen"] = neu
            s3util.put_bytes(bucket, s3util.meta_key(slug, f"{kvonr}.json"),
                             json.dumps(rec, ensure_ascii=False).encode("utf-8"),
                             content_type="application/json; charset=utf-8")
        if i <= 5 or i % 50 == 0:
            print(f"  [{i}/{len(betroffen)}] {slug}:{kvonr} "
                  f"{[b['status'] for b in alt]} -> {[b['status'] for b in neu]}")

    print(f"\nkorrigiert: {len(fixes)} | unverändert: {unverändert} | Fehler: {fehler}")
    if args.dry_run or not fixes:
        print("(dry-run — nichts geschrieben)" if args.dry_run else "(nichts zu schreiben)")
        return

    # Index erst JETZT anfassen (nach der langen Scrape-Phase), damit das
    # Fenster zum stündlichen merge_new-Lauf so klein wie möglich bleibt —
    # und über `patch_beratungen`, weil das mit Precondition schreibt: ein
    # Lauf, der nebenher den stündlichen Job trifft, verlor sonst dessen neue
    # Vorlagen still (s. s3util.cas_update).
    getroffen = s3index.patch_beratungen(bucket, fixes)
    print(f"explorer.json: {getroffen} Einträge gepatcht")
    if getroffen != len(fixes):
        print(f"WARNUNG: {len(fixes) - getroffen} Fixes fanden keinen Index-Eintrag")


if __name__ == "__main__":
    main()
