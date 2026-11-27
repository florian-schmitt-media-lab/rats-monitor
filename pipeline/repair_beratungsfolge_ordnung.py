#!/usr/bin/env python3
"""Einmal-Reparatur: die Beratungsfolge des OParl-Bestands in die Ordnung bringen.

**Warum nötig.** Seit dem 17.09.2026 ordnet `s3index._beratungen_for_index` die
Beratungsfolge aus Quellen ohne eigene Reihenfolge (OParl) — aber nur, wenn
ein Speiseweg den Index-Eintrag anfasst. Der Altbestand wird nie wieder
angefasst und bliebe in OParl-Reihenfolge stehen; typisch der
nichtöffentliche Verwaltungsausschuss (strukturell ohne Termin) hinter der
Ratsentscheidung, die er vorbereitet.

**Was es tut.** Liest die Sidecars der OParl-Kommunen, um zu wissen, welche
Einträge aus einer Quelle ohne Reihenfolge stammen (das weiß nur das Sidecar),
und ordnet genau diese Einträge im Index um (`s3index.ordne_bestand`). Reine
Umordnung: geschrieben wird nur, wo der Index dieselben Stationen trägt wie das
Sidecar; kein anderes Feld wird angefasst. Ein zweiter Lauf ist ein No-Op.

  ./.venv/bin/python repair_beratungsfolge_ordnung.py --dry-run
  ./.venv/bin/python repair_beratungsfolge_ordnung.py
"""
import argparse

import beratungsfolge
import s3index
import s3util

# Die Kommunen, deren Beratungsfolge aus OParl kommt. Entscheidend ist trotzdem
# das Sidecar: nur wo `_consultation` steht, fehlt der Quelle die Reihenfolge.
import adapter_oparl
SLUGS = tuple(adapter_oparl.CITIES)


def soll_ohne_quellordnung(sidecars) -> dict:
    """`{index-id: rohe Beratungen}` der Sidecars ohne Quellordnung."""
    return {s3index.record_id(r): r["beratungen"] for r in sidecars
            if beratungsfolge.ist_ohne_quellordnung(r.get("beratungen"))}


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="nur lesen und melden")
    args = ap.parse_args()

    bucket = s3util.get_client()
    sidecars = s3index.load_records_from_gcs(bucket, SLUGS)
    soll = soll_ohne_quellordnung(sidecars)
    print(f"Sidecars gelesen: {len(sidecars)}, davon ohne Quellordnung: {len(soll)}",
          flush=True)

    betroffen, abweichend = {}, 0
    for e in s3index.load_index(bucket):
        roh = soll.get(e.get("id"))
        if roh is None:
            continue
        alt = e.get("beratungen") or []
        neu = s3index._beratungen_for_index({"beratungen": roh})
        if neu == alt:
            continue
        if s3index._gleicher_inhalt(neu, alt):
            betroffen[e["id"]] = roh
        else:
            abweichend += 1
    print(f"Index-Einträge in falscher Reihenfolge: {len(betroffen)} "
          f"| Inhalt weicht vom Sidecar ab (bleibt stehen): {abweichend}", flush=True)
    for rid in list(betroffen)[:5]:
        print(f"  z.B. {rid}")
    if args.dry_run or not betroffen:
        print("(dry-run, nichts geschrieben)" if args.dry_run else "(nichts zu tun)")
        return
    # Umgeordnet wird im mutator auf dem frischen Stand, nicht auf der Liste
    # oben: dazwischen kann der stündliche Lauf geschrieben haben.
    print(f"explorer.json: {s3index.ordne_bestand(bucket, betroffen)} Einträge umgeordnet",
          flush=True)


if __name__ == "__main__":
    main()
