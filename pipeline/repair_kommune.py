#!/usr/bin/env python3
"""Einmal-Reparatur: Kommune des Bestands nach einer besseren Regel nachziehen.

**Warum nötig.** Die Kommune einer Vorlage oder Sitzung entsteht beim Erfassen
(`adapter_allrisnet.kommune_aus_gremien`), und der stündliche Lauf liest den
Bestand nie neu. Wird die Regel besser, bleibt alles schon Erfasste auf dem
alten Wert. Typischer Fall: ein Amtsportal schreibt „Gemeindevertretung
Musterdorf (Holstein)", die Registry „Gemeinde Musterdorf"; Rat, Fraktionen und
ihre Vorlagen und Sitzungen fielen aufs Amt (`doktypen.kommune_aus_suffix`).

**Nur der Rückfall wird ersetzt.** Nachgezogen wird ausschließlich ein Eintrag,
der die Portal-Stadt (das Amt) trägt und für den die Regel jetzt EINE Gemeinde
findet. Ein gesetzter Gemeinde-Wert bleibt, auch wenn die Regel heute anders
urteilt (`docs/kommunen.md` §1, „Nur auffüllen, nie neu berechnen").

Vorlage: Sidecar per `cas_update`, danach NUR `kommune` im Index. Sitzung: nur
`data/sitzungen.json` (Sitzungen haben kein Sidecar).

  ./.venv/bin/python repair_kommune.py --slug <slug> --dry-run
"""
import argparse

import adapter_allrisnet as AN
import s3index
import s3sitzungen
import s3util


def korrekturen(records, cfg, gremien_von) -> dict:
    """{id: (alt, neu)} für alle Einträge, die auf dem Amt stehen und nach der
    heutigen Regel genau einer Gemeinde gehören (reine Funktion)."""
    stadt = cfg["stadt"]
    namen = AN._namen(cfg)
    amtseigen = AN._amtseigen(cfg)
    fixes = {}
    for rec in records:
        if (rec.get("kommune") or stadt) != stadt:
            continue
        neu = AN.kommune_aus_gremien(gremien_von(rec), stadt, namen, amtseigen)
        if neu and neu != stadt:
            fixes[rec.get("id") or s3index.record_id(rec)] = (rec.get("kommune") or stadt, neu)
    return fixes


def sidecar_setzen(s3, slug, rec, alt, neu, feld="kommune") -> bool:
    """Setzt `feld` im Sidecar per CAS, nur wenn es noch `alt` trägt."""
    key = s3util.meta_key(slug, f"{rec['source_id']}.json")
    getroffen = {}

    def mutator(stand):
        getroffen["ja"] = False
        if not isinstance(stand, dict):
            return None
        wert = stand.get(feld) or (stand.get("stadt") if feld == "kommune" else None)
        if wert != alt:
            return None
        getroffen["ja"] = True
        return {**stand, feld: neu}

    s3util.cas_update(s3, key, mutator, default=None)
    return getroffen.get("ja", False)


def run(slug, dry_run=False, s3=None) -> dict:
    cfg = AN.CITIES[slug]
    s3 = s3 or s3util.get_client()
    vorlagen = s3index.load_records_from_gcs(s3, [slug])
    v_fix = korrekturen(vorlagen, cfg, lambda r: [b.get("gremium") for b in r.get("beratungen") or []])
    sitzungen = [s for s in s3sitzungen.load_index(s3) if s.get("slug") == slug]
    s_fix = korrekturen(sitzungen, cfg, lambda s: [s.get("gremium")])
    for vid, (alt, neu) in sorted(v_fix.items()):
        print(f"[kommune] vorlage {vid}: {alt} -> {neu}")
    for sid, (alt, neu) in sorted(s_fix.items()):
        print(f"[kommune] sitzung {sid}: {alt} -> {neu}")
    stats = {"vorlagen": len(v_fix), "sitzungen": len(s_fix)}
    if dry_run:
        return stats
    nach_id = {r.get("id") or s3index.record_id(r): r for r in vorlagen}
    gesetzt = {vid: an for vid, an in v_fix.items()
               if sidecar_setzen(s3, slug, nach_id[vid], *an)}
    stats["sidecars"] = len(gesetzt)
    stats["explorer"] = s3index.patch_kommune(s3, gesetzt)
    stats["sitzungen_index"] = s3sitzungen.patch_kommune(s3, s_fix)
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug", required=True, choices=sorted(AN.CITIES))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    print(f"[kommune] {a.slug}: {run(a.slug, dry_run=a.dry_run)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
