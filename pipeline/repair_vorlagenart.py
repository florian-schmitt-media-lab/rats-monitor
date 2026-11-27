#!/usr/bin/env python3
"""Einmal-Reparatur: Vorlagenart des Bestands nach der Registry-Karte nachziehen.

**Warum nötig.** Die Vorlagenart entsteht beim Erfassen
(`doktypen.vorlagenart_nach_karte`), und der stündliche Lauf liest den Bestand nie
neu. Bekommt ein Portal eine `vorlagenart_karte` (etwa „Vorlage" =
Beschlussvorlage, oder „Sitzungsvorlage" in Papenburg), bliebe alles schon Erfasste auf der Sammelart,
ohne Beschluss-Status und Protokoll-Prompt.

Nachgezogen wird nur, was noch eine Art aus der Karte trägt; Sidecar per
`cas_update`, danach NUR `vorlagenart` im Index. Danach `build_summaries.py
--rebuild-protokolle` (der Fundstellen-Index sucht nur Beschluss-Arten) und
`build_beschluss_status.py --slug … --backend openai`.

  ./.venv/bin/python repair_vorlagenart.py --slug <slug> --dry-run
"""
import argparse

import importlib

import doktypen
import s3index
import s3util
from repair_kommune import sidecar_setzen


_FAMILIEN = ("adapter_allrisnet", "adapter_gremieninfo",
             "adapter_session", "adapter_allris", "adapter_regisafe", "adapter_oparl")


def mit_karte() -> dict:
    """{slug: cfg} aller Portale mit `vorlagenart_karte`, über alle Familien."""
    out = {}
    for name in _FAMILIEN:
        for slug, cfg in getattr(importlib.import_module(name), "CITIES", {}).items():
            if cfg.get("vorlagenart_karte"):
                out[slug] = cfg
    return out


def korrekturen(records, slug) -> dict:
    """{id: (alt, neu)} für alle Vorlagen, deren Art die Karte umdeutet (rein)."""
    cfg = mit_karte()[slug]
    karte = cfg["vorlagenart_karte"]
    fixes = {}
    for rec in records:
        alt = rec.get("vorlagenart")
        if alt not in karte:
            continue
        neu = doktypen.refine_vorlagenart(doktypen.vorlagenart_nach_karte(cfg, alt),
                                          rec.get("betreff"))
        if neu != alt:
            fixes[rec.get("id") or s3index.record_id(rec)] = (alt, neu)
    return fixes


def run(slug, dry_run=False, s3=None) -> dict:
    s3 = s3 or s3util.get_client()
    vorlagen = s3index.load_records_from_gcs(s3, [slug])
    fixes = korrekturen(vorlagen, slug)
    stats = {"vorlagen": len(fixes)}
    if dry_run:
        return stats
    nach_id = {r.get("id") or s3index.record_id(r): r for r in vorlagen}
    gesetzt = {vid: an for vid, an in fixes.items()
               if sidecar_setzen(s3, slug, nach_id[vid], *an, feld="vorlagenart")}
    stats["sidecars"] = len(gesetzt)
    stats["explorer"] = s3index.patch_feld(s3, "vorlagenart", gesetzt)
    return stats


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug", required=True,
                    choices=sorted(mit_karte()))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    print(f"[vorlagenart] {a.slug}: {run(a.slug, dry_run=a.dry_run)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
