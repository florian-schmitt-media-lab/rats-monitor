#!/usr/bin/env python3
"""Vollständigkeits-Audit für den Archiv-Backfill: Listing ⨯ Bucket.

**Die Frage, die sonst niemand stellt.** Der stündliche Lauf garantiert
Vollständigkeit nur für sein rollierendes Fenster. Ein einmaliger Archiv-Lauf
über Jahre hat kein „nächstes Mal", das eine Lücke von selbst heilt — und eine
Lücke ist hier still: das PDF fehlt, der Sidecar fehlt, der Index vermisst
nichts, `build_s3_index --check` findet keine Drift (es vergleicht zwei unserer
eigenen Ableitungen miteinander) und `paritaet.py` misst nur Verhältnisse.

Verglichen wird deshalb, was die QUELLE im Fenster listet, gegen das, was im
BUCKET liegt:

  ./.venv/bin/python verify_backfill.py --slug <oparl-slug> --von 2021-06-01
  ./.venv/bin/python verify_backfill.py --slug <oparl-slug> --von 2021-06-01 --json
  ./.venv/bin/python verify_backfill.py --slug <oparl-slug> --von 2021-06-01 --ohne-sitzungen

Zwei bewusste Nicht-Vergleiche:
- **Nicht gegen `ratsmonitor.db`.** Die lokale SQLite pflegt der Cloud-Lauf
  nicht; ein Diff dagegen meldete den halben Bestand als fehlend. Genau dieser
  Denkfehler steckte im gelöschten `verify_last3m.py`.
- **Nicht gegen `data/explorer.json`.** Der Index ist Ableitung, der Bucket ist
  die Wahrheit — und der Nachtlauf heilt den Index ohnehin aus den Sidecars.

Gelistet wird im VOLLSCAN-Modus (`adapter_oparl`, kein Frühabbruch, kein
Seiten-Deckel): ein Verifizierer, der selbst kappt, bestätigt nur seine eigene
Lücke. Exit 1, sobald etwas fehlt.
"""
import argparse
import json
import sys
from datetime import date

import s3util
import s3index
import adapter_oparl as OP
from scrape_vorlagen import make_session, sanitize


# ---------------------------------------------------------------------------
# Reine Diff-Logik (kein Netz, kein GCS)
# ---------------------------------------------------------------------------
def vorlage_stem(rec: dict):
    """GCS-Ordner-Stamm einer Vorlage — identisch zu `key_of` im Erntepfad.

    Die Ableitung steht hier EINMAL, damit Ernten und Prüfen nicht auseinander
    laufen können: ein Verifizierer mit eigener Key-Bildung meldet entweder
    Phantom-Lücken oder, schlimmer, übersieht echte."""
    nr = rec.get("vorlagennummer")
    return sanitize(nr) if nr else None


def vorlagen_diff(records: list, vorhandene_stems: set) -> dict:
    """Gelistete Vorlagen ⨯ Ordner-Stämme im Bucket.

    Vorlagen ohne Vorlagennummer zählen NICHT mit — der Erntepfad verwirft sie
    selbst (`scrape_incremental.oparl_incremental` filtert darauf), als Lücke
    gemeldet wären sie ein Dauer-Fehlalarm."""
    gelistet = [r for r in records if vorlage_stem(r)]
    fehlt = [r["vorlagennummer"] for r in gelistet
             if vorlage_stem(r) not in vorhandene_stems]
    return {"gelistet": len(gelistet), "vorhanden": len(gelistet) - len(fehlt),
            "fehlt": sorted(fehlt)}


def sitzungs_diff(slug: str, sitzungen: list, vorhandene_keys: set) -> dict:
    """Gelistete Sitzungsdokumente ⨯ Objekt-Keys im Bucket.

    Geprüft wird je DOKUMENT, nicht je Sitzung: eine Sitzung, von der das
    Vollprotokoll da ist und drei Auszüge fehlen, sähe sonst vollständig aus.
    Ein Dokument ohne `quelle_doc_id` hat keinen ableitbaren Key und zählt
    nicht mit."""
    gelistet, fehlt = 0, []
    for s in sitzungen or ():
        sid = s.get("source_id")
        for doc in s.get("dokumente") or ():
            did = doc.get("quelle_doc_id")
            if not (sid and did):
                continue
            gelistet += 1
            key = s3util.sitzungsdok_key(slug, sid, doc.get("doktyp"), did)
            if key not in vorhandene_keys:
                fehlt.append(key)
    return {"gelistet": gelistet, "vorhanden": gelistet - len(fehlt),
            "fehlt": sorted(fehlt)}


# ---------------------------------------------------------------------------
# Bucket-/Netz-Shells (Repo-Konvention: nicht unit-getestet außer dem Fake)
# ---------------------------------------------------------------------------
def bucket_stems(s3, slug: str) -> set:
    """Ordner-Stämme aller Vorlagen-PDFs einer Kommune (ein list_blobs).

    Über `s3index._stem`, damit Alt-Layout (`<stem>.pdf`) und
    Ordner-pro-Vorlage (`<stem>/00_vorlage.pdf`) denselben Stamm liefern —
    beide liegen im echten Bucket nebeneinander. `_stem` gibt den Stamm samt
    Pfad zurück; hier zählt nur das letzte Segment, denn `vorlage_stem` bildet
    genau dieses aus der Vorlagennummer."""
    out = set()
    for b in s3.list_blobs(prefix=f"{s3util.vorlagen_prefix(slug)}/"):
        if b.name.endswith(".pdf"):
            st = s3index._stem(b.name)
            if st:
                out.add(st.rsplit("/", 1)[-1])
    return out


def bucket_sitzungskeys(s3, slug: str) -> set:
    """Alle Sitzungsdokument-Keys einer Kommune (ein list_blobs)."""
    return {b.name for b in s3.list_blobs(prefix=f"{slug}/sitzungen/")
            if b.name.endswith(".pdf")}


def pruefe(slug: str, von: date, *, mit_sitzungen=True) -> dict:
    """Listet die Quelle im Vollscan und vergleicht sie mit dem Bucket."""
    cfg = OP.CITIES[slug]
    session = make_session()
    s3 = s3util.get_client()
    orgmap = OP.org_name_map(session, cfg=cfg)

    records = OP.list_papers_since(session, von, orgmap, cfg=cfg, vollstaendig=True)
    bericht = {"slug": slug, "von": von.isoformat(),
               "vorlagen": vorlagen_diff(records, bucket_stems(s3, slug))}
    if mit_sitzungen:
        sitzungen = OP.list_meetings_since(session, von, orgmap, cfg=cfg,
                                           vollstaendig=True)
        bericht["sitzungen"] = sitzungs_diff(slug, sitzungen,
                                             bucket_sitzungskeys(s3, slug))
    bericht["vollstaendig"] = not any(t.get("fehlt")
                                      for t in bericht.values() if isinstance(t, dict))
    return bericht


def _drucke(b: dict) -> None:
    v = b["vorlagen"]
    print(f"[verify] {b['slug']} ab {b['von']}", flush=True)
    print(f"  Vorlagen:           {v['vorhanden']}/{v['gelistet']} im Bucket", flush=True)
    for nr in v["fehlt"][:30]:
        print(f"     FEHLT {nr}", flush=True)
    if len(v["fehlt"]) > 30:
        print(f"     … und {len(v['fehlt']) - 30} weitere", flush=True)
    s = b.get("sitzungen")
    if s:
        print(f"  Sitzungsdokumente:  {s['vorhanden']}/{s['gelistet']} im Bucket", flush=True)
        for k in s["fehlt"][:30]:
            print(f"     FEHLT {k}", flush=True)
        if len(s["fehlt"]) > 30:
            print(f"     … und {len(s['fehlt']) - 30} weitere", flush=True)
    print("  => vollständig" if b["vollstaendig"] else "  => LÜCKEN", flush=True)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug", required=True, choices=sorted(OP.CITIES),
                    help="OParl-Kommune aus adapter_oparl.CITIES")
    ap.add_argument("--von", required=True, metavar="JJJJ-MM-TT",
                    help="Beginn des zu prüfenden Fensters")
    ap.add_argument("--ohne-sitzungen", action="store_true",
                    help="nur die Vorlagen prüfen (spart das Meetings-Listing)")
    ap.add_argument("--json", action="store_true", help="Bericht als JSON")
    a = ap.parse_args(argv)

    bericht = pruefe(a.slug, date.fromisoformat(a.von),
                     mit_sitzungen=not a.ohne_sitzungen)
    if a.json:
        print(json.dumps(bericht, ensure_ascii=False, indent=2))
    else:
        _drucke(bericht)
    return 0 if bericht["vollstaendig"] else 1


if __name__ == "__main__":
    sys.exit(main())
