#!/usr/bin/env python3
"""Voll-Rebuild / Konsistenzprüfung des Web-App-Index data/explorer.json.

Quelle sind die Metadaten-Sidecars `<slug>/meta/<source_id>.json` in GCS — sie
entstehen im selben Schritt wie das PDF und sind damit autoritativ für "was ist
erfasst". Der laufende stündliche Job hält den Index über `s3index.merge_new()`
inkrementell aktuell; dieses Skript ist das Netz darunter.

Warum nicht mehr aus der lokalen SQLite-DB (bis 2026-08-05): die DB wird nur bei
LOKALEN Läufen gefüllt — der Cloud-Job schreibt keine. Ein Vollbau aus ihr hätte
den Produktions-Index auf den Stand des letzten lokalen Laufs zurückgeschrieben
und alle seither in der Cloud erfassten Vorlagen gelöscht (Stand 05.08.2026:
2.507 statt 3.941 Einträge). Zusätzlich las die DB-Variante `kommune` gar nicht
mit (Samtgemeinde-Aufsplittung im Explorer-Filter).

  ./.venv/bin/python build_s3_index.py --check   # nur prüfen, Exit 1 bei Drift
  ./.venv/bin/python build_s3_index.py           # bei Drift reparieren
  ./.venv/bin/python build_s3_index.py --force   # immer komplett neu schreiben
"""
import argparse
import sys

import s3index
import s3util
from scrape_stammdaten import ALL_SLUGS


def _print_report(rep):
    print(f"Sidecars in GCS: {rep['sidecars']} | explorer.json: {rep['index']}")
    if rep["missing_in_index"]:
        print(f"  FEHLT im Index ({len(rep['missing_in_index'])}) — in GCS erfasst, "
              f"aber weder im Explorer noch in der Volltextsuche sichtbar:")
        for i in rep["missing_in_index"][:20]:
            print(f"    {i}")
        if len(rep["missing_in_index"]) > 20:
            print(f"    … und {len(rep['missing_in_index']) - 20} weitere")
    if rep.get("unusable"):
        print(f"  UNVERWERTBAR ({len(rep['unusable'])}) — Sidecar ohne id/slug/source_id "
              f"(Alt-Bestand, nicht bewertbar):")
        for k in rep["unusable"][:20]:
            print(f"    {k}")
    if rep.get("orphan_pdfs"):
        print(f"  WAISEN ({len(rep['orphan_pdfs'])}) — PDF in GCS ohne Sidecar, also "
              f"weder im Explorer noch in der Volltextsuche (nicht automatisch heilbar):")
        for k in rep["orphan_pdfs"][:20]:
            print(f"    {k}")
    if rep.get("kommune_luecken"):
        print(f"  OHNE KOMMUNE ({rep['kommune_luecken']}) — Alt-Einträge ohne "
              f"Kommune-Facette; sie fehlen im Samtgemeinde-Filter und in der "
              f"Kommunen-Kennzahl des Explorers (beim Schreiben geheilt).")
    if rep["index_only"]:
        print(f"  NUR im Index ({len(rep['index_only'])}) — Karteileiche ohne Sidecar:")
        for i in rep["index_only"][:20]:
            print(f"    {i}")
    if rep.get("aborted"):
        print(f"  ABBRUCH: {rep['aborted']}")
    if rep["repaired"]:
        print(f"  -> {s3index.INDEX_KEY} neu geschrieben: {rep['written']} Einträge")
    elif not rep["drift"]:
        print("  keine Abweichung — nichts zu tun")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="nur prüfen, nichts schreiben (Exit 1 bei Drift)")
    ap.add_argument("--force", action="store_true",
                    help="Index auch ohne Drift komplett neu schreiben (z.B. nachdem "
                         "sich to_index_record geändert hat)")
    ap.add_argument("--slug", action="append", dest="slugs", default=None,
                    help="nur diese Kommune(n) prüfen (mehrfach angebbar)")
    ap.add_argument("--no-pdf-check", action="store_true",
                    help="Vorlagen-PDFs nicht gegen die Sidecars prüfen (schneller)")
    args = ap.parse_args(argv)

    slugs = args.slugs or list(ALL_SLUGS)
    rep = s3index.repair(s3util.get_client(), slugs, dry_run=args.check,
                         force=args.force, check_pdfs=not args.no_pdf_check)
    _print_report(rep)
    if args.check and rep["drift"]:
        return 1
    if rep.get("aborted"):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
