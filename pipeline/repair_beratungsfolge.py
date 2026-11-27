#!/usr/bin/env python3
"""Einmal-Reparatur: Beratungsfolge des Bestands neu aus der Quelle lesen.

**Warum nötig.** Der stündliche Lauf liest die Beratungsfolge einer bereits
erfassten Vorlage nie erneut. Zwei Parser-Fehler blieben deshalb im Bestand
stehen, obwohl sie behoben sind:

- **Landkreis Osnabrück (ALLRIS classic):** ALLRIS rendert jede Beratungsstation
  als ZWEI Tabellenzeilen; der alte Parser machte daraus zwei Einträge. Folge:
  doppelt so lange Beratungsfolge, Gremiennamen im Genitiv ("Kreisausschusses")
  und das Sitzungsdatum losgelöst vom Gremium. 50,6 % der Schritte trugen
  überhaupt ein Datum.
- **OParl:** Die Beratungsschritte trugen weder einen
  Termin noch die Join-Schlüssel, über die `beratungstermine.py` ihn nachträgt.
- **regisafe:** Portale dieser Familie haben gar keine Beratungsfolge — nicht wegen eines
  Parser-Fehlers, sondern weil die Quelle im HTML keine anbietet. Sie steht nur
  im Vorlagen-PDF (Details in `docs/kommunen.md`). Dieser Zweig fragt deshalb als
  einziger **nicht die Quelle**, sondern liest die PDFs aus dem Bucket.

Das Skript liest je Vorlage die Beratungsfolge neu, schreibt das Sidecar zurück
und patcht anschließend NUR das Feld `beratungen` in `data/explorer.json` — kein
Voll-Rebuild, keine anderen Felder. Danach hält der Nachtlauf den Bestand von
selbst aktuell.

  ./.venv/bin/python repair_beratungsfolge.py --dry-run
  ./.venv/bin/python repair_beratungsfolge.py --slug lkos
"""
import re
import argparse
from datetime import date, timedelta

import s3util
import s3index
import beratungstermine as BT
import adapter_allris as AL
import adapter_allrisnet as AN
import adapter_oparl as OP
import adapter_regisafe as RG
from scrape_vorlagen import make_session

# Die Wege fuer regisafe, OParl und ALLRIS net bleiben fuer Portale dieser
# Familien, auch wenn ab Werk keines eingetragen ist (docs/robots-befund.md).
#
# Aus den Registries gelesen, nicht abgeschrieben (zur Aufrufzeit):
def pdf_block():
    """regisafe-Portale, deren Beratungsfolge auf Seite 1 des Vorlagen-PDFs steht."""
    return tuple(s for s, c in RG.CITIES.items() if not c.get("ohne_pdf_block"))


def aemter_ohne_block():
    """regisafe-Aemter, die den Block gar nicht drucken (gemessen 0 von 720
    Vorlagen an zwei Aemtern); in der cfg mit `ohne_pdf_block` markiert."""
    return tuple(s for s, c in RG.CITIES.items() if c.get("ohne_pdf_block"))


def oparl():
    return tuple(OP.CITIES)


def slugs_alle():
    """Nur diese Kommunen hatten einen kaputten bzw. fehlenden Beratungsfolge-Parser."""
    return ("lkos", *pdf_block(), *aemter_ohne_block(), *oparl())

_SITZUNGS_ID = re.compile(r"[?&]sitzungId=(\d+)")


def sitzungs_id(detail_url) -> str | None:
    """Die Sitzung, an der eine regisafe-Vorlage haengt (aus ihrer detail_url)."""
    m = _SITZUNGS_ID.search(str(detail_url or ""))
    return m.group(1) if m else None


def station_aus_sitzung(sitzung: dict) -> list:
    """Die EINE belegte Beratungsstation einer Vorlage — oder gar keine.

    Erfunden wird nichts: Gremium und Termin stehen so in `sitzungen.json`,
    und dass die Vorlage dort beraten wird, sagt die Quelle selbst (sie haengt
    als Dokument an genau dieser Sitzung). `status` (Behandlungsabsicht) und
    `beschluss` (Ergebnis) kennt dieser Weg NICHT und behauptet sie deshalb
    auch nicht — ein erfundenes Ergebnis waere genau die falsche
    Tatsachenbehauptung, die `build_beschluss_status` sonst mit Belegpflicht
    verhindert.

    Fehlt Gremium oder Datum, entsteht keine Station: eine Beratungsfolge ohne
    beides ist im Frontend eine leere Zeile und im Gremien-Filter unbrauchbar.
    """
    gremium = (sitzung.get("gremium") or "").strip()
    datum = (sitzung.get("sitzungsdatum") or "").strip()
    if not gremium or not datum:
        return []
    return [{"gremium": gremium, "sitzungsdatum": datum,
             "status": None, "beschluss": None,
             "oeffentlich": sitzung.get("oeffentlich")}]


def beratungen_aus_sitzungen(records, sitzungen) -> dict:
    """{record_id: [station]} fuer jede Vorlage OHNE eigene Beratungsfolge.

    Der Schluessel ist (slug, sitzungId) und nicht die sitzungId allein: sie
    ist nur INNERHALB eines Portals eindeutig, und die drei Aemter laufen durch
    denselben Aufruf.
    """
    je_sitzung = {(s.get("slug"), str(s.get("source_id"))): s for s in sitzungen}
    out = {}
    for rec in records:
        if rec.get("beratungen"):
            continue        # gefuellt schlaegt abgeleitet, immer
        sid = sitzungs_id(rec.get("detail_url"))
        if not sid:
            continue
        sitzung = je_sitzung.get((rec.get("slug"), sid))
        if not sitzung:
            continue
        station = station_aus_sitzung(sitzung)
        if station:
            out[s3index.record_id(rec)] = station
    return out


def _aemter_aus_sitzungen(bucket, records, slugs):
    """Netz-Schale: `sitzungen.json` holen und den Join fahren."""
    todo = [r for r in records if r.get("slug") in set(slugs) & set(aemter_ohne_block())]
    if not todo:
        return {}
    roh = s3util.get_json(bucket, "data/sitzungen.json", default={}) or {}
    sitzungen = list(roh.values()) if isinstance(roh, dict) else list(roh)
    fix = beratungen_aus_sitzungen(todo, sitzungen)
    print(f"regisafe-Aemter: {len(fix)} von {len(todo)} Vorlagen einer Sitzung "
          f"zugeordnet ({len(sitzungen)} Sitzungen im Index)", flush=True)
    return fix


def _allris_neu_lesen(session, records, slug, limit=0):
    """Je Vorlage eines ALLRIS-classic-Portals die vo020-Detailseite neu
    parsen. Ein GET je Vorlage."""
    todo = [r for r in records if r.get("slug") == slug]
    if limit:
        todo = todo[:limit]
    cfg = AL.CITIES[slug]
    out, fehler = {}, 0
    for i, rec in enumerate(todo, 1):
        url = rec.get("detail_url") or (AL.maske(cfg, "vo020") + f"?VOLFDNR={rec['source_id']}")
        rd, err = AL._get(session, url)
        if rd is None:
            fehler += 1
            print(f"  [{i}/{len(todo)}] {slug}:{rec['source_id']} — nicht ladbar: {err}", flush=True)
            continue
        out[s3index.record_id(rec)] = AL.parse_vorlage_detail(rd.text, cfg["base"])["beratungen"]
        if i % 50 == 0:
            print(f"  [{i}/{len(todo)}] {slug} gelesen", flush=True)
    print(f"{slug}: {len(out)} Detailseiten gelesen, {fehler} Fehler", flush=True)
    return out


def _allrisnet_neu_lesen(session, records, slug, limit=0):
    """Je Vorlage eines ALLRIS-net-Portals die vo020-Detailseite neu parsen.
    Ein GET je Vorlage; `_seite` wirft bei der Sperrseite, statt
    sie als leere Folge zu lesen."""
    todo = [r for r in records if r.get("slug") == slug]
    if limit:
        todo = todo[:limit]
    cfg = AN.CITIES[slug]
    out, fehler = {}, 0
    for i, rec in enumerate(todo, 1):
        try:
            html_text = AN._seite(session, cfg, f"vo020?VOLFDNR={rec['source_id']}")
        except AN.PortalGesperrt:
            raise
        except Exception as ex:  # noqa: BLE001 — Einzelfehler kostet nur die Vorlage
            fehler += 1
            print(f"  [{i}/{len(todo)}] {slug}:{rec['source_id']} — nicht ladbar: {ex!r}",
                  flush=True)
            continue
        out[s3index.record_id(rec)] = AN.parse_vorlage_detail(
            html_text, cfg["base"], cfg)["beratungen"]
        if i % 50 == 0:
            print(f"  [{i}/{len(todo)}] {slug} gelesen", flush=True)
    print(f"{slug}: {len(out)} Detailseiten gelesen, {fehler} Fehler", flush=True)
    return out


def _regisafe_neu_lesen(bucket, records, limit=0):
    """regisafe: Beratungsfolge aus Seite 1 des Vorlagen-PDFs im Bucket.

    Als einziger Zweig ohne einen Request an die Quelle: das regisafe-Portal
    kennt gar keine Beratungsfolge, sie steht nur im Vorlagen-PDF — und das liegt
    für den ganzen Bestand längst in GCS. Wir lesen also aus dem eigenen Bucket
    statt aus dem RIS und belastet das Portal nicht."""
    todo = [r for r in records if r.get("slug") in pdf_block()]
    if limit:
        todo = todo[:limit]
    out, fehler = {}, 0
    for i, rec in enumerate(todo, 1):
        slug = rec["slug"]
        key = rec.get("s3_key") or s3util.doc_key(slug, rec["source_id"], 0, "vorlage")
        blob = bucket.get_blob(key)
        if blob is None:
            fehler += 1
            print(f"  [{i}/{len(todo)}] {slug}:{rec['source_id']} — PDF fehlt: {key}", flush=True)
            continue
        out[s3index.record_id(rec)] = RG.parse_beratungsfolge_pdf(
            blob.download_as_bytes(), kuerzel=RG.CITIES[slug].get("gremium_kuerzel"))
        if i % 25 == 0:
            print(f"  [{i}/{len(todo)}] regisafe-PDFs gelesen", flush=True)
    print(f"regisafe-PDF: {len(out)} PDFs gelesen, {fehler} ohne PDF", flush=True)
    return out


def _oparl_neu_lesen(session, since):
    """Je OParl-Kommune die Papers-Liste neu abbilden — mit Join-Schlüsseln und,
    soweit die Quelle sie schon kennt, mit Terminen."""
    out = {}
    for slug, cfg in OP.CITIES.items():
        orgmap = OP.org_name_map(session, cfg=cfg)
        termine = OP.termin_map_since(session, since, cfg=cfg)
        recs = OP.list_papers_since(session, since, orgmap, cfg=cfg, termine=termine)
        for r in recs:
            out[f"{slug}:{r['source_id']}"] = r["beratungen"]
        print(f"{slug}: {len(recs)} Papers ab {since}, {len(termine)} Termin-Referenzen",
              flush=True)
    return out


def schreibe_beratungen(bucket, key, neu):
    """Nur `beratungen` im Sidecar ersetzen, per CAS auf dem frischen Stand.

    Der Record wurde am Laufanfang gelesen; schreibt der Stundenlauf den
    Sidecar inzwischen (neue Anlage, Kommune), bliebe das sonst still auf der
    Strecke (CLAUDE.md, „Sidecars sind die Wahrheit")."""
    def setzen(alt):
        if not alt:
            return None   # Sidecar verschwunden: nichts neu anlegen
        alt["beratungen"] = neu
        return alt
    return s3util.cas_update(bucket, key, setzen)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug", action="append", choices=slugs_alle(), metavar="SLUG",
                    help=f"nur diese Kommune(n) (Default: {', '.join(slugs_alle())})")
    ap.add_argument("--since", metavar="YYYY-MM-DD",
                    help="OParl-Fenster (Default heute-400d)")
    ap.add_argument("--dry-run", action="store_true", help="nur lesen und melden")
    ap.add_argument("--limit", type=int, default=0,
                    help="max. N Vorlagen je Kommune (Test); wirkt auf ALLRIS classic/net und die regisafe-PDFs")
    args = ap.parse_args()
    slugs = sorted(args.slug or slugs_alle())
    since = date.fromisoformat(args.since) if args.since else date.today() - timedelta(days=400)

    bucket = s3util.get_client()
    records = s3index.load_records_from_gcs(bucket, slugs)
    print(f"Sidecars gelesen: {len(records)} ({', '.join(slugs)})", flush=True)

    session = make_session()
    frisch = {}
    for slug in slugs:
        if slug in AL.CITIES:
            frisch.update(_allris_neu_lesen(session, records, slug, limit=args.limit))
        elif slug in AN.CITIES:
            frisch.update(_allrisnet_neu_lesen(session, records, slug, limit=args.limit))
    if set(slugs) & set(pdf_block()):
        frisch.update(_regisafe_neu_lesen(
            bucket, [r for r in records if r.get("slug") in slugs], limit=args.limit))
    if set(slugs) & set(aemter_ohne_block()):
        frisch.update(_aemter_aus_sitzungen(bucket, records, slugs))
    if set(oparl()) & set(slugs):
        frisch.update({k: v for k, v in _oparl_neu_lesen(session, since).items()
                       if k.split(":")[0] in slugs})

    fixes, abgelehnt = {}, 0
    for rec in records:
        rid = s3index.record_id(rec)
        neu = frisch.get(rid)
        if neu is None:
            continue
        if not BT.uebernehmen(rec.get("beratungen"), neu):
            abgelehnt += 1
            continue
        fixes[rid] = neu
        if not args.dry_run:
            schreibe_beratungen(bucket, rec["_meta_key"], neu)

    mit_datum = sum(1 for b in (b for v in fixes.values() for b in v) if b.get("sitzungsdatum"))
    gesamt = sum(len(v) for v in fixes.values())
    print(f"\nersetzt: {len(fixes)} Vorlagen ({gesamt} Beratungsschritte, "
          f"{mit_datum} mit Termin) | unverändert/abgelehnt: {abgelehnt}", flush=True)
    if args.dry_run or not fixes:
        print("(dry-run — nichts geschrieben)" if args.dry_run else "(nichts zu schreiben)")
        return
    # Index erst JETZT lesen (nach der langen Lesephase), damit das Fenster zum
    # stündlichen merge_new so klein wie möglich bleibt.
    print(f"explorer.json: {s3index.patch_beratungen(bucket, fixes)} Einträge gepatcht",
          flush=True)


if __name__ == "__main__":
    main()
