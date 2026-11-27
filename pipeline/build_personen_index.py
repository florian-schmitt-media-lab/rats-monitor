#!/usr/bin/env python3
"""Backfill/Refresh: baut die Personenprofile aus der lokalen DB.

Schreibt (lokal oder nach GCS):
  <out>/data/personen/<canonical_id>.json   (ein Profil je Datei)
  <out>/data/personen-index.json            (schlanker Such-/Verlink-Index)
  <out>/data/person_registry.json           (persistente Merge-Registry)

und schreibt die vergebenen canonical_ids zurueck in die DB (personen.canonical_id
+ person_canonical_map), damit geteilte /person/<id>-Links ueber Laeufe stabil bleiben.

  ./.venv/bin/python build_personen_index.py --db ratsmonitor.db --out ./_local_out
"""
import argparse
import json
import os

import s3personen
import scrape_stammdaten
import store

OVERRIDES_PATH = "data/person_merge_overrides.yaml"
# Kuratierungs-Overrides aus der Frontend-Redaktion ("Ja, zusammenfuehren" /
# "Zusammenfuehrung aufheben") — liegen im PRIVATEN Feedback-Bucket, weil die
# Eintraege Audit-Felder (Redakteurs-E-Mail) tragen.
OVERRIDES_BUCKET_KEY = "overrides/person-merge.json"


def _bucket_overrides_env():
    """Name des privaten Buckets mit den Kuratierungs-Overrides (oder None)."""
    import s3util
    return s3util._ENV.get("FEEDBACK_GCS_BUCKET")


def _overrides_bucket(name: str):
    """Bucket-Handle fuer den privaten Feedback-Bucket (Netz-Shell)."""
    import s3util
    return s3util.get_bucket(name)


def _load_bucket_overrides() -> dict:
    """Kuratierungs-Overrides aus dem privaten Feedback-Bucket (Frontend-Klicks).

    Ohne konfigurierten Bucket (FEEDBACK_GCS_BUCKET) leer, fehlendes Objekt leer.
    Lesefehler (403/Netz) werfen BEWUSST: redaktionelle Entscheidungen duerfen nie
    still verloren gehen — ein Lauf ohne lesbare Overrides wuerde vorgemerkte
    Zusammenfuehrungen wieder auftrennen. Lieber kein GCS-Write + Deadman-Alarm."""
    name = _bucket_overrides_env()
    if not name:
        return {}
    blob = _overrides_bucket(name).get_blob(OVERRIDES_BUCKET_KEY)
    if blob is None:
        return {}
    return json.loads(blob.download_as_bytes().decode("utf-8"))


def _valid_pair(pair) -> bool:
    return (isinstance(pair, (list, tuple)) and len(pair) == 2
            and all(isinstance(x, str) and x for x in pair) and pair[0] != pair[1])


def merge_override_sources(repo: dict, bucket_doc: dict) -> dict:
    """Repo-YAML-Overrides + Bucket-Kuratierung -> EIN Dict fuer merge_persons.

    Repo-Eintraege sind blanke Paare ([[id,id],...]), Bucket-Eintraege tragen das
    Paar unter "pair" plus Audit-Felder (von/am), die hier abgestreift werden.
    Dedupe ueber das UNGEORDNETE Paar; kaputte Eintraege werden uebersprungen.
    Reine Funktion (unit-getestet)."""
    repo, bucket_doc = repo or {}, bucket_doc or {}
    out = {}
    for key in ("force_same", "force_split"):
        seen, pairs = set(), []
        raw = [p for p in (repo.get(key) or [])]
        raw += [e.get("pair") for e in (bucket_doc.get(key) or []) if isinstance(e, dict)]
        for pair in raw:
            if not _valid_pair(pair):
                continue
            fs = frozenset(pair)
            if fs in seen:
                continue
            seen.add(fs)
            pairs.append(list(pair))
        out[key] = pairs
    return out


def _load_overrides(path: str = OVERRIDES_PATH) -> dict:
    """Redaktionelle Merge-Overrides: Repo-YAML + Bucket-Kuratierung (Frontend)."""
    repo = {}
    if os.path.exists(path):
        try:
            import yaml  # optional
            with open(path, encoding="utf-8") as fh:
                data = yaml.safe_load(fh) or {}
            # `or []`: eine leere/auskommentierte YAML-Sektion liefert None ->
            # merge_persons wuerde ueber None iterieren.
            repo = {"force_same": data.get("force_same") or [],
                    "force_split": data.get("force_split") or []}
        except Exception as e:  # noqa: BLE001 - Repo-YAML ist git-reviewt, ein
            # Tippfehler dort soll den Wochenlauf nicht killen (anders als der
            # Bucket, s. _load_bucket_overrides).
            print(f"[personen] Repo-Overrides ignoriert ({e!r})", flush=True)
    return merge_override_sources(repo, _load_bucket_overrides())


def _write_local(out: str, res: dict) -> None:
    base = os.path.join(out, "data")
    pdir = os.path.join(base, "personen")
    os.makedirs(pdir, exist_ok=True)
    for prof in res["profiles"]:
        with open(os.path.join(pdir, f"{prof['canonical_id']}.json"), "w",
                  encoding="utf-8") as fh:
            json.dump(prof, fh, ensure_ascii=False, sort_keys=True, indent=None)
    with open(os.path.join(base, "personen-index.json"), "w", encoding="utf-8") as fh:
        json.dump(res["index"], fh, ensure_ascii=False, sort_keys=True)
    with open(os.path.join(base, "person_registry.json"), "w", encoding="utf-8") as fh:
        json.dump(res["registry"], fh, ensure_ascii=False, sort_keys=True, indent=0)


def _write_s3(res: dict) -> None:
    import s3util
    s3 = s3util.get_client()
    for prof in res["profiles"]:
        body = json.dumps(prof, ensure_ascii=False, sort_keys=True).encode("utf-8")
        s3util.put_bytes(s3, f"data/personen/{prof['canonical_id']}.json", body,
                         content_type="application/json; charset=utf-8",
                         cache_control="public, max-age=300")
    for key, obj in (("data/personen-index.json", res["index"]),
                     ("data/person_registry.json", res["registry"])):
        body = json.dumps(obj, ensure_ascii=False, sort_keys=True).encode("utf-8")
        s3util.put_bytes(s3, key, body, content_type="application/json; charset=utf-8",
                         cache_control="public, max-age=300")


def baue(conn, existing_registry=None, overrides=None) -> dict:
    """Registry, Profile und Index aus einer offenen DB — ohne GCS, damit testbar.

    Der Fraktionen-Resolver muss hier mit: er traegt bei Kommunen, deren RIS die
    Angabe gar nicht fuehrt (Hilter a.T.W.), `kommunen_ohne_fraktionen` ins
    Profil. Ohne ihn bliebe die Luecke im Dossier unerklaert.
    """
    return s3personen.build_from_db(
        conn, existing_registry=existing_registry, overrides=overrides,
        weist_fraktionen_aus=scrape_stammdaten.weist_fraktionen_aus)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=store.DB_PATH)
    ap.add_argument("--out", default="./_local_out", help="Zielordner (lokal)")
    ap.add_argument("--s3", action="store_true", help="zusaetzlich nach GCS schreiben")
    args = ap.parse_args()

    conn = store.connect(args.db)
    store.init_db(conn)
    existing = store.load_person_registry(conn)
    res = baue(conn, existing_registry=existing, overrides=_load_overrides())
    store.save_canonical_ids(conn, res["registry"])
    conn.commit()

    _write_local(args.out, res)
    if args.s3:
        _write_s3(res)
    conn.close()

    n_ris = len(res["registry"])
    n_canon = len(res["profiles"])
    n_merged = sum(1 for p in res["profiles"] if len(p["quellen"]) > 1)
    print(f"RIS-Personen={n_ris}  canonical_persons={n_canon}  "
          f"zusammengefuehrte_Profile={n_merged}")
    print(f"geschrieben nach {os.path.join(args.out, 'data')}/ "
          f"(personen/, personen-index.json, person_registry.json)"
          + ("  + GCS" if args.s3 else ""))


if __name__ == "__main__":
    main()
