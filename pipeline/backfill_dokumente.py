#!/usr/bin/env python3
"""Backfill: zieht für alle bereits erfassten Vorlagen die EINZELANLAGEN nach
(separate PDFs statt nur Vorlage/Sammeldokument) und erfasst die BERATUNGSFOLGE.

Hintergrund: Frühere Läufe haben pro Vorlage nur EIN PDF (die Vorlage selbst)
gespeichert; die Einzelanlagen fehlten komplett. Dieses Skript lädt je Vorlage
Vorlage + alle Einzelanlagen ins neue Ordner-pro-Vorlage-Layout
(<slug>/vorlagen/<stem>/00_vorlage.pdf, 01_…​.pdf), schreibt die Dokumente +
Beratungsfolge in die DB + Meta-JSON nach S3 und entfernt am Ende die alten
Einzeldatei-Keys (<slug>/vorlagen/<stem>.pdf). Zum Schluss wird data/explorer.json
komplett neu aus der DB gebaut.

Unterstützt die Quelle `session` (SessionNet); andere Quellen meldet der Lauf
als Fehler je Vorlage.

Idempotent: bereits im neuen Layout liegende PDFs werden per HeadObject übersprungen.

  ./.venv/bin/python backfill_dokumente.py                 # alle Kommunen
  ./.venv/bin/python backfill_dokumente.py --slug melle    # nur eine Kommune
  ./.venv/bin/python backfill_dokumente.py --no-index      # Index am Ende NICHT neu bauen
  ./.venv/bin/python backfill_dokumente.py --keep-old      # alte Flat-Keys NICHT löschen
"""
import os
import sys
import json
import argparse
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed

import s3util
import store
import s3index
import build_s3_index
from scrape_vorlagen import make_session
import adapter_session as A

_TL = threading.local()


def _sess_cli():
    s = getattr(_TL, "s", None) or make_session(); _TL.s = s
    c = getattr(_TL, "c", None) or s3util.get_client(); _TL.c = c
    return s, c


def _old_flat_key(row):
    """Bisheriger Einzeldatei-Key vor der Ordner-pro-Vorlage-Migration."""
    # session: Stamm ist die kvonr (source_id)
    return s3util.s3_key(row["slug"], f"{row['source_id']}.pdf")


def _fetch_one(row):
    """Ruft den passenden Adapter-fetch für eine Vorlage auf -> res-dict."""
    s, c = _sess_cli()
    q = row["quelle"]
    if q == "session":
        cfg = A.CITIES[row["slug"]]
        return A.fetch(s, c, cfg, row["source_id"], row["detail_url"],
                       row.get("vorlagenart") or "", fetch_meta=True)
    return {"ok": False, "error": f"unbekannte quelle {q}"}


def _meta_json(s3, row, res):
    rid = row["id"]
    body = {"id": rid, **{k: row.get(k) for k in store.COLUMNS if k != "id"},
            "vorlagennummer": res.get("vorlagennummer") or row.get("vorlagennummer"),
            "s3_key": res.get("s3_key"), "s3_url": res.get("s3_url"),
            "pdf_url": res.get("pdf_url"), "dokument_label": res.get("dokument_label"),
            "dokumente": res.get("dokumente", []), "beratungen": res.get("beratungen", [])}
    s3util.put_bytes(s3, s3util.meta_key(row["slug"], f"{row['source_id']}.json"),
                     json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"),
                     content_type="application/json")


def backfill_slug(conn, s3, slug, workers, delete_old):
    rows = [dict(r) for r in conn.execute(
        "SELECT * FROM vorlagen WHERE slug=? ORDER BY freigabedatum DESC", (slug,))]
    quelle = rows[0]["quelle"] if rows else "?"
    w = workers
    print(f"\n[{slug}] {len(rows)} Vorlagen (quelle={quelle}, workers={w})", flush=True)
    done = ok = anl = err = 0
    errors = []
    with ThreadPoolExecutor(max_workers=w) as ex:
        futs = {ex.submit(_fetch_one, r): r for r in rows}
        for fut in as_completed(futs):
            row = futs[fut]
            done += 1
            try:
                res = fut.result()
            except Exception as e:  # noqa: BLE001
                res = {"ok": False, "error": repr(e)}
            if not res.get("ok"):
                err += 1
                errors.append((row["id"], res.get("error")))
            else:
                ok += 1
                ndocs = len(res.get("dokumente") or [])
                anl += max(0, ndocs - 1)
                store.update_pdf(conn, row["id"], res)
                if res.get("vorlagennummer"):
                    conn.execute("UPDATE vorlagen SET vorlagennummer=? WHERE id=?",
                                 (res["vorlagennummer"], row["id"]))
                if res.get("dokumente"):
                    store.replace_dokumente(conn, row["id"], slug, res["dokumente"])
                if res.get("beratungen"):
                    store.replace_beratungen(conn, row["id"], slug, res["beratungen"])
                try:
                    _meta_json(s3, row, res)
                except Exception as e:  # noqa: BLE001 - Meta-JSON darf den Lauf nicht killen
                    print(f"   WARN meta {row['id']}: {e!r}", flush=True)
                if delete_old:
                    old = _old_flat_key(row)
                    if old != res.get("s3_key"):
                        try:
                            if s3util.object_exists(s3, old):
                                s3util.delete_object(s3, old)
                        except Exception as e:  # noqa: BLE001
                            print(f"   WARN delete {old}: {e!r}", flush=True)
            if done % 10 == 0:
                conn.commit()
            if done % 25 == 0 or done == len(rows):
                print(f"  {done}/{len(rows)} ok={ok} anlagen={anl} fehler={err}", flush=True)
    conn.commit()
    for rid, e in errors[:15]:
        print(f"   FEHLER {rid}: {e}", flush=True)
    return ok, anl, err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", default=None, help="nur eine Kommune (Default: alle)")
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--no-index", action="store_true", help="data/explorer.json am Ende NICHT neu bauen")
    ap.add_argument("--keep-old", action="store_true", help="alte Flat-Keys NICHT löschen")
    a = ap.parse_args()

    conn = store.connect()
    store.init_db(conn)
    s3 = s3util.get_client()
    slugs = ([a.slug] if a.slug else
             [r[0] for r in conn.execute("SELECT DISTINCT slug FROM vorlagen ORDER BY slug")])
    tot_ok = tot_anl = tot_err = 0
    for slug in slugs:
        ok, anl, err = backfill_slug(conn, s3, slug, a.workers, not a.keep_old)
        tot_ok += ok; tot_anl += anl; tot_err += err
    print(f"\n=== Backfill fertig: {tot_ok} Vorlagen ok, {tot_anl} Anlagen nachgeladen, "
          f"{tot_err} Fehler ===", flush=True)
    conn.close()

    if not a.no_index:
        print("\nBaue data/explorer.json neu aus der DB ...", flush=True)
        build_s3_index.main()


if __name__ == "__main__":
    main()
