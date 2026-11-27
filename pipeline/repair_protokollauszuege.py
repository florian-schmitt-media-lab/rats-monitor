#!/usr/bin/env python3
"""Einmal-Reparatur: die vorab veröffentlichten Protokollauszüge nachtragen.

**Warum nötig.** Ein Auszug ist der Protokollabschnitt EINES Tagesordnungspunkts
bzw. EINER Vorlage. Die RIS veröffentlichen ihn Wochen vor der vollständigen
Niederschrift, bei manchen Gremien ist er die EINZIGE Protokollquelle überhaupt.
Der Ratsmonitor hat ihn bis 2026-08-24 nicht erfasst (OParl) bzw. als
Vollprotokoll geführt (SessionNet). Beides ist repariert, aber:

- Der Bestand kommt nie wieder an einer Quelle vorbei, die ihn nachliefert. Der
  OParl-Protokoll-Pass läuft über ein 60-Tage-Fenster plus Worklist, das deckt
  die erfassten 12 Monate nicht ab.
- Die falsch einsortierten Bestands-Auszüge müssen in GCS UMZIEHEN, nicht nur
  umbenannt werden: der Objekt-Key trägt den Doktyp
  (`<slug>/sitzungen/<sitzung>/<doktyp>_<docid>.pdf`). Ohne Umzug lüde der
  nächste Lauf dasselbe PDF ein zweites Mal unter dem neuen Key — und
  `build_fulltext_db` enumeriert den Bucket, die Volltextsuche bekäme eine
  Dublette.

Zwei Teile, einzeln schaltbar:

  ./.venv/bin/python repair_protokollauszuege.py --dry-run
  ./.venv/bin/python repair_protokollauszuege.py --nur-reklassifizieren
  ./.venv/bin/python repair_protokollauszuege.py --slug <oparl-slug>

Teil 1 räumt zusätzlich den Fundstellen-Index auf (`index_bereinigen`) — die
alten `gescannt`-Einträge und Fundstellen der umgezogenen PDFs zeigen sonst auf
gelöschte Objekte und blockieren den neuen Auszug dauerhaft (das Warum steht
dort). Nach dem Lauf gehört `build_fulltext_db.py` nachgezogen (Text-Sidecars
und FTS-Zeilen der neuen Objekte); ein `build_summaries.py --rebuild-protokolle`
ist dank der Bereinigung NICHT nötig, der stündliche Lauf wertet die neuen
Auszüge von selbst aus.
"""
import argparse
import re
from datetime import date, timedelta
from urllib.parse import unquote

import doktypen
import s3util
import s3sitzungen as s3sitz
import protokollauszug
import build_fulltext_db as ftidx
from scrape_vorlagen import make_session
import adapter_session as A
import adapter_oparl as OP

# Wie weit zurück. 400 Tage decken den erfassten Bestand (~12 Monate) ab.
RUECKBLICK_TAGE = 400

# Doktypen, unter denen ein Auszug im Bestand gelandet sein kann. `protokoll`
# ist der SessionNet-Fall (Marker 'PRO' schlug das Label), `beschlussuebersicht`
# der Fall in ss-Schreibweise ("Beschlusstext VL-31/2026" traf die alte Regel
# `"beschluss" in label`). Die ß-Schreibweise landete in `sonstige` und
# wurde deshalb nie erfasst — dort gibt es nichts umzuhängen.
_UMHAENGBAR = ("protokoll", "beschlussuebersicht")


def _key_aus_url(url: str):
    """GCS-Objekt-Key aus einer öffentlichen Bucket-URL, oder None."""
    praefix = s3util.PUBLIC_BASE + "/"
    if not url or not url.startswith(praefix):
        return None
    return unquote(url[len(praefix):])


def reklassifizierungen(index: list) -> list:
    """Bestands-Dokumente, die durch den neuen Klassifizierer zum Auszug werden.

    Reine Funktion über `data/sitzungen.json`. Je Treffer steht da, wohin das
    PDF und sein Text-Sidecar umziehen. Ein Dokument, das noch auf das
    RIS-Original zeigt, hat kein GCS-Objekt und wird übersprungen.
    """
    out = []
    for sitzung in index:
        slug = sitzung.get("slug") or ""
        for doc in (sitzung.get("dokumente") or []):
            if doc.get("doktyp") not in _UMHAENGBAR:
                continue
            if doktypen.classify_doktyp(doc.get("label") or "") != "protokollauszug":
                continue
            alt_key = _key_aus_url(doc.get("url"))
            if not alt_key:
                continue
            kopf, _, datei = alt_key.rpartition("/")
            neu_datei = re.sub(r"^" + re.escape(doc["doktyp"]) + r"_",
                               "protokollauszug_", datei)
            if neu_datei == datei:
                continue                       # Alt-Layout, Key trägt den Doktyp nicht
            neu_key = f"{kopf}/{neu_datei}"
            out.append({
                "sitzung_id": sitzung.get("id"),
                "label": doc.get("label"),
                "alt_key": alt_key, "neu_key": neu_key,
                "alt_url": doc.get("url"), "neu_url": s3util.cdn_url(neu_key),
                "alt_sidecar": ftidx._text_key(slug, ftidx._session_docid(alt_key, slug)),
                "neu_sidecar": ftidx._text_key(slug, ftidx._session_docid(neu_key, slug)),
            })
    return out


def _umziehen(bucket, t: dict, dry: bool, log=print) -> bool:
    """Kopiert PDF und Sidecar auf den neuen Key und räumt den alten weg.

    Gibt zurück, ob der Index-Eintrag danach gepatcht werden MUSS — nicht, ob
    etwas kopiert wurde. Der Unterschied ist die Abbruchsicherheit: bricht ein
    Lauf zwischen Umzug und Index-Patch ab, fehlt beim nächsten Mal das
    Alt-Objekt, aber `reklassifizierungen()` findet den Eintrag weiterhin (der
    Index ist ja unverändert). Würde er dann übersprungen, bliebe der Index für
    immer auf einer toten URL stehen — der zweite Lauf zementierte den
    kaputten Zwischenstand, statt ihn zu heilen.
    """
    if dry:
        log(f"   WUERDE umziehen: {t['alt_key']} -> {t['neu_key']}")
        return True
    if not s3util.object_exists(bucket, t["alt_key"]):
        if s3util.object_exists(bucket, t["neu_key"]):
            log(f"   schon umgezogen, nur Index nachziehen: {t['neu_key']}")
            return True
        log(f"   uebersprungen (weder Alt- noch Neu-Objekt): {t['alt_key']}")
        return False
    if not s3util.object_exists(bucket, t["neu_key"]):
        s3util.copy_object(bucket, t["alt_key"], t["neu_key"])
    # Der Sidecar zieht mit: ihn wegzuwerfen hiesse bei einem gescannten Auszug,
    # die Document-AI-Erkennung erneut zu bezahlen.
    if (t["alt_sidecar"] and t["neu_sidecar"]
            and s3util.object_exists(bucket, t["alt_sidecar"])
            and not s3util.object_exists(bucket, t["neu_sidecar"])):
        s3util.copy_object(bucket, t["alt_sidecar"], t["neu_sidecar"])
        s3util.delete_object(bucket, t["alt_sidecar"])
    s3util.delete_object(bucket, t["alt_key"])
    return True


def index_bereinigen(index: dict, alt_urls) -> int:
    """Streicht die umgezogenen ALT-URLs aus dem Fundstellen-Index.

    Reine Funktion über `data/protokoll-index.json`; gibt die Zahl der
    entfernten Einträge zurück.

    Warum das sein muss — eine Kette aus drei einzeln richtigen Regeln:
    1. `gescannt` merkt sich das Dokument unter der alten URL. Ohne Streichung
       würde der Auszug erst nach einem `--rebuild-protokolle` ausgewertet.
    2. Eine Fundstelle aus der Zeit davor trägt kein Feld `quelle` und zählt
       deshalb als Vollprotokoll (Rang 3, s. `protokollauszug._rang` — bewusst
       so, damit der Bestand von der neuen Rangfolge unberührt bleibt).
    3. `_eintragen` lässt je Vorlage und Sitzung nur die ranghöchste Fundstelle
       stehen. Der neu ausgewertete Auszug (Rang 2) würde also für immer von
       einem Alt-Eintrag verdrängt, dessen `pdf_url` auf ein gelöschtes Objekt
       zeigt — und die tote URL wanderte als Beleg-Link in
       `summary-kontext.json` und `beschluss-status.json`.
    Schlimmer noch bei einer Sitzung, die vorher ZWEI `protokoll`-Dokumente
    hatte (echte Niederschrift plus fehlklassifizierter Auszug): beim Neu-Scan
    verwirft die Niederschrift ihren eigenen Alt-Eintrag über die URL-Gleichheit
    und wird dann vom stehengebliebenen Auszug-Eintrag verdrängt — die
    Niederschrift verlöre ihre Fundstelle ganz.
    """
    weg = {u for u in alt_urls if u}
    if not weg:
        return 0
    entfernt = 0
    gescannt = index.setdefault("gescannt", {})
    for u in list(gescannt):
        if u in weg:
            del gescannt[u]
            entfernt += 1
    fundstellen = index.setdefault("fundstellen", {})
    for vid in list(fundstellen):
        rest = [f for f in fundstellen[vid] if f.get("pdf_url") not in weg]
        entfernt += len(fundstellen[vid]) - len(rest)
        if rest:
            fundstellen[vid] = rest
        else:
            del fundstellen[vid]
    return entfernt


def reklassifizieren(bucket, dry: bool, log=print) -> int:
    """Teil 1: falsch einsortierte Bestands-Auszüge umhängen."""
    index = s3sitz.load_index(bucket)
    treffer = reklassifizierungen(index)
    log(f"[reklassifizieren] {len(treffer)} Bestands-Dokument(e) sind Auszüge")
    fixes = {}
    for t in treffer:
        if _umziehen(bucket, t, dry, log=log):
            fixes[t["alt_url"]] = {"doktyp": "protokollauszug", "url": t["neu_url"]}
    if dry or not fixes:
        return len(fixes)
    n = s3sitz.patch_dokument_typ(bucket, fixes)
    log(f"[reklassifizieren] {n} Index-Eintrag/Einträge gepatcht")
    pindex = protokollauszug.lade_index(bucket)
    weg = index_bereinigen(pindex, fixes)
    if weg:
        # ersetzend, weil dieses Werkzeug ENTFERNT: `index_bereinigen` loescht
        # eine Vorlage ganz aus `fundstellen`, wenn nach dem Streichen der toten
        # Alt-URLs nichts uebrig bleibt. Ein additiver Merge holte genau diesen
        # Schluessel aus dem fremden Stand zurueck — das Werkzeug meldete
        # "gestrichen" und die tote Fundstelle stuende wieder da. Gleiche
        # Begruendung wie beim Rebuild (s. protokollauszug.schreibe_index).
        protokollauszug.schreibe_index(bucket, pindex, ersetzend=True)
        log(f"[reklassifizieren] {weg} Eintrag/Einträge aus dem Fundstellen-Index "
            f"gestrichen (tote Alt-URLs)")
    return n


def _laden(bucket, session, cfg, sitzungen, adapter, dry: bool, log=print) -> int:
    """Lädt die Dokumente der Sitzungen nach GCS und zählt die Auszüge.

    **Es werden ALLE Dokumente der Sitzung durchgereicht, nicht nur die
    Auszüge** — obwohl nur die Auszüge das Ziel sind. Grund ist der Merge:
    `s3sitzungen.merge_new` ERSETZT die Dokument-Liste einer Sitzung
    (`_feld_erhaltend` schützt nur gegen eine LEERE Liste). Mit einer Liste, die
    bloss die Auszüge trägt, verlöre der Index Niederschrift, Einladung und
    Tagesordnung derselben Sitzung. Teuer ist das nicht: ein bereits erfasstes
    Dokument liegt in GCS, `fetch_sitzungsdokument` erkennt das und antwortet
    mit `skipped=True` ohne Download.
    """
    geladen, records = 0, []
    for s in sitzungen:
        alle = list(s.get("dokumente") or [])
        auszuege = [d for d in alle if d.get("doktyp") == "protokollauszug"]
        if not auszuege:
            continue
        if dry:
            geladen += len(auszuege)
            continue
        ok = []
        for doc in alle:
            res = adapter.fetch_sitzungsdokument(session, bucket, cfg, s, doc)
            if not res["ok"]:
                log(f"   FEHLER {s.get('source_id')}/{doc.get('quelle_doc_id')}: "
                    f"{res['error']}")
                continue
            ok.append(res)
            if not res["skipped"] and doc.get("doktyp") == "protokollauszug":
                geladen += 1
        if ok:
            records.append({"slug": cfg["slug"], "stadt": cfg["stadt"],
                            **{k: s.get(k) for k in ("source_id", "gremium",
                               "sitzungsdatum", "oeffentlich", "kommune", "detail_url")},
                            "dokumente": ok})
    if records:
        s3sitz.merge_new(bucket, records)
    return geladen


def backfill_oparl(bucket, slugs, dry: bool, log=print) -> int:
    """Teil 2: die OParl-Kommunen (agendaItem.resolutionFile)."""
    seit = date.today() - timedelta(days=RUECKBLICK_TAGE)
    gesamt = 0
    for slug, cfg in OP.CITIES.items():
        if slugs and slug not in slugs:
            continue
        session = make_session()
        orgmap = OP.org_name_map(session, cfg=cfg)
        sitzungen = OP.list_meetings_since(session, seit, orgmap, cfg=cfg)
        n = _laden(bucket, session, cfg, sitzungen, A, dry, log=log)
        gesamt += n
        log(f"[{cfg['stadt']}] {len(sitzungen)} Sitzungen, {n} Auszüge "
            f"{'(dry)' if dry else 'neu in GCS'}")
    return gesamt


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true",
                    help="nur zeigen, nichts schreiben")
    ap.add_argument("--slug", action="append", default=[],
                    help="nur diese Kommune(n) backfillen")
    ap.add_argument("--nur-reklassifizieren", action="store_true",
                    help="nur Teil 1 (Bestands-Auszüge umhängen)")
    ap.add_argument("--ohne-reklassifizieren", action="store_true",
                    help="Teil 1 überspringen")
    args = ap.parse_args()

    bucket = s3util.get_bucket(s3util.BUCKET)
    if not args.ohne_reklassifizieren:
        reklassifizieren(bucket, args.dry_run)
    if args.nur_reklassifizieren:
        return
    slugs = set(args.slug)
    backfill_oparl(bucket, slugs, args.dry_run)
    print("\nNachziehen: build_fulltext_db.py, dann "
          "build_summaries.py --rebuild-protokolle")


if __name__ == "__main__":
    main()
