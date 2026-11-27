#!/usr/bin/env python3
"""Geplanter Sitzungsbeginn aus der EINLADUNG.

**Warum nötig.** Nach der Sitzung ersetzen alle RIS-Familien den geplanten
Beginn durch den tatsächlichen aus dem Protokoll: OParl nennt dann etwa
„17:08", die Einladung „17:00".
`s3sitzungen.ist_plan_zeit_erlaubt` hält solche Werte seitdem aus dem Index;
den Plan einer vergangenen Sitzung kennt dann nur noch die Einladung. Deren
Klartext-Sidecar liegt ohnehin im Bucket (Volltext).

Nachts (`build_fulltext_db`) füllt der Pass Lücken und ersetzt Ist-Zeiten
vergangener Sitzungen durch die Einladungs-Zeit. Die Einmal-Reparatur des
Bestands ist derselbe Lauf mit `--entfernen-ist-zeiten`.

  ./.venv/bin/python sitzungszeiten.py --dry-run
  ./.venv/bin/python sitzungszeiten.py --rueckblick 400 --entfernen-ist-zeiten --backup PFAD
"""
import argparse
import datetime as dt
import json
import os
import re

import s3sitzungen

_MONATE = ("januar", "februar", "märz", "april", "mai", "juni", "juli",
           "august", "september", "oktober", "november", "dezember")

# Zeichen hinter dem Sitzungsdatum, in denen die Anfangszeit stehen muss. Gemessen
# an 1.339 Einladungen: sie folgt dem Datum praktisch immer direkt („Dienstag,
# 10.02.2026, 18:30 Uhr", „am 21. September 2026, ab 19:00 Uhr"); weiter weg
# stehen Tagesordnungspunkte mit eigenen Uhrzeiten.
FENSTER = 120

# Zweite Stufe: ein ausdrücklich als „Beginn" beschrifteter Wert darf weiter
# weg stehen. Manche Einladung setzt Ort und Tagesordnungs-Kopf zwischen
# Datum und Zeit, dann steht „(Beginn: 19:30 Uhr)" weit über `FENSTER` hinter
# dem Datum.

BEGINN_FENSTER = 400
_BEGINN_RE = re.compile(r"Beginn\W{0,5}(?:um\s+|ab\s+)?(?=\d)", re.IGNORECASE)

# Wie weit der Nachtlauf zurückschaut. Die Einladung einer Sitzung ändert sich
# nicht mehr; was nachkommt, ist ein spät per OCR lesbar gewordener Scan. Die
# Einmal-Reparatur fährt mit `--rueckblick 400` über den ganzen Bestand.
RUECKBLICK_TAGE = int(os.environ.get("SITZUNGSZEIT_RUECKBLICK_TAGE") or 120)

# Eine Zeitspanne („von 17:00 bis 19:00 Uhr", „17.00 - 19.30 Uhr") trägt das
# „Uhr" erst hinter dem Ende; ohne den optionalen Bereich träfe das Muster die
# Endzeit, und die liegt ebenso auf der Viertelstunde wie ein echter Plan.
_UHR_RE = re.compile(
    r"(?<![\d.:])([01]?\d|2[0-3])[:.]([0-5]\d)"
    r"(?:\s*(?:-|–|bis)\s*(?:ca\.\s*)?\d{1,2}[:.]\d{2})?\s*Uhr",
    re.IGNORECASE)


def _datum_re(sitzungsdatum: str):
    """Das Sitzungsdatum in den drei Schreibweisen der Einladungen."""
    try:
        jahr, monat, tag = (int(x) for x in str(sitzungsdatum)[:10].split("-"))
    except ValueError:
        return None
    if not 1 <= monat <= 12:
        return None
    return re.compile(
        rf"(?<!\d)0?{tag}\.\s*(?:0?{monat}\.\s*(?:{jahr}|{jahr % 100:02d})(?!\d)"
        rf"|{_MONATE[monat - 1]}\s+{jahr})",
        re.IGNORECASE)


def uhrzeit_aus_einladung(text: str, sitzungsdatum) -> str | None:
    """Erste Uhrzeit innerhalb `FENSTER` Zeichen NACH dem Sitzungsdatum, sonst
    eine als „Beginn" beschriftete innerhalb `BEGINN_FENSTER`, sonst None.

    Am Datum verankert, weil vor ihm fremde Uhrzeiten stehen: Öffnungszeiten im
    Briefkopf, eine „Niederschrift vom …". Gehärtet wie jede andere Uhrzeit
    (`norm_uhrzeit`, verwirft also auch den Platzhalter 00:00)."""
    muster = _datum_re(sitzungsdatum) if text and sitzungsdatum else None
    if muster is None:
        return None
    flach = re.sub(r"\s+", " ", text)
    for m in muster.finditer(flach):
        uhr = _UHR_RE.search(flach, m.end(), m.end() + FENSTER)
        if uhr:
            return s3sitzungen.norm_uhrzeit(f"{uhr.group(1)}:{uhr.group(2)}")
    for m in muster.finditer(flach):
        beginn = _BEGINN_RE.search(flach, m.end(), m.end() + BEGINN_FENSTER)
        uhr = beginn and _UHR_RE.match(flach, beginn.end())
        if uhr:
            return s3sitzungen.norm_uhrzeit(f"{uhr.group(1)}:{uhr.group(2)}")
    return None


def plan_zeit(texte, sitzungsdatum) -> str | None:
    """Plan-Zeit über ALLE Einladungen einer Sitzung (Nachtrag, zweite
    Ausfertigung). Widersprechen sie sich, gilt keine — lieber schweigen."""
    zeiten = {z for z in (uhrzeit_aus_einladung(t, sitzungsdatum) for t in texte) if z}
    return zeiten.pop() if len(zeiten) == 1 else None


def _ist_zeit_verdaechtig(uhrzeit: str) -> bool:
    """Liegt die Uhrzeit NEBEN der Viertelstunde, ist sie eine Ist-Zeit.

    Gemessen am 2026-09-23 an 1.012 vergangenen Sitzungen mit lesbarer
    Einladung: alle 848 bestätigten Plan-Zeiten liegen auf der Viertelstunde,
    von den 164 abweichenden Ist-Zeiten 163 daneben (17:08, 19:03, 18:47).
    Eine Ist-Zeit auf der Viertelstunde (20:15 statt 20:00) ist ohne Einladung
    nicht von einem Plan zu unterscheiden und bleibt stehen — im Zweifel zeigen."""
    try:
        return int(uhrzeit[-2:]) % 15 != 0
    except (TypeError, ValueError):
        return False


def _sidecar_key(url: str, slug: str) -> str:
    # Genau EINE Ableitung für Sitzungs-Sidecars (s. dort), kein weiterer Port.
    from build_sitzungs_summaries import _sidecar
    return _sidecar(url, slug)


def _termin_urls(dokumente) -> list:
    """Die Dokumente, die den geplanten Beginn tragen: die Einladung, und nur
    wenn es keine gibt, die Tagesordnung. Manches Portal hängt statt einer
    Einladung eine „Tagesordnung" an, die inhaltlich die Bekanntmachung ist
    („Sitzungstermin: Donnerstag, 24.09.2026, 19:00 Uhr")."""
    for doktyp in ("einladung", "tagesordnung"):
        urls = [d.get("url") for d in dokumente
                if d.get("doktyp") == doktyp and d.get("url")]
        if urls:
            return urls
    return []


def run(s3=None, *, sitzungen=None, heute=None, rueckblick_tage=RUECKBLICK_TAGE,
        entfernen_ist_zeiten=False, dry_run=False, lese_text=None, slugs=None) -> dict:
    """Plan-Zeiten aus den Einladungen in `data/sitzungen.json` tragen.

    Betrachtet werden Sitzungen ab `heute - rueckblick_tage`. Die Einladung
    füllt Lücken und ersetzt an einer VERGANGENEN Sitzung (inkl. heute, s.
    `s3sitzungen.ist_plan_zeit_erlaubt`) eine Ist-Zeit (`_ist_zeit_verdaechtig`).
    Einen Plan auf der Viertelstunde lässt sie stehen: der kam vor der Sitzung
    aus dem Listing und kennt eine Verlegung, die Einladung nicht.

    `entfernen_ist_zeiten` ist der Schalter der Einmal-Reparatur: eine
    vergangene Sitzung ohne Einladungs-Zeit verliert ihre Uhrzeit, wenn die
    neben der Viertelstunde liegt (`_ist_zeit_verdaechtig`). Der Nachtlauf setzt
    ihn nie. Seit dem Guard in `to_index_record` kommt keine neue Ist-Zeit mehr
    in den Index, es gibt im Betrieb also nichts zu entfernen.

    `lese_text(key) -> str` liest ein Sidecar (Tests injizieren ein dict).
    """
    heute = heute or s3sitzungen._heute()
    if lese_text is None:
        import build_summaries
        import s3util
        s3 = s3 or s3util.get_client()
        lese_text = lambda key: build_summaries._read_text(s3, key)  # noqa: E731
    if sitzungen is None:
        import s3util
        s3 = s3 or s3util.get_client()
        sitzungen = s3sitzungen.load_index(s3)
    ab = (heute - dt.timedelta(days=rueckblick_tage)).isoformat()

    stats = {"kandidaten": 0, "gelesen": 0, "ohne_treffer": 0}
    setzen, entfernen, erwartet = {}, set(), {}
    for s in sitzungen:
        datum = str(s.get("sitzungsdatum") or "")[:10]
        if not datum or datum < ab or (slugs and s.get("slug") not in slugs):
            continue
        vergangen = not s3sitzungen.ist_plan_zeit_erlaubt(datum, heute)
        bestand = s.get("uhrzeit")
        urls = _termin_urls(s.get("dokumente") or [])
        plan = None
        # Vergangen: nur eine Lücke oder eine Ist-Zeit ersetzen. Ein Bestand auf
        # der Viertelstunde kam vor der Sitzung aus dem Listing und ist der
        # jüngere Plan (Verlegung nach Versand der Einladung).
        offen = not bestand or (vergangen and _ist_zeit_verdaechtig(bestand))
        if urls and offen:
            stats["kandidaten"] += 1
            texte = [t for t in ((lese_text(_sidecar_key(u, s.get("slug"))) or "")
                                 for u in urls) if t.strip()]
            if texte:
                stats["gelesen"] += 1
                plan = plan_zeit(texte, datum)
                stats["ohne_treffer"] += plan is None
        if plan and plan != bestand:
            setzen[s["id"]] = plan
            erwartet[s["id"]] = bestand
        elif (not plan and entfernen_ist_zeiten and vergangen and bestand
              and _ist_zeit_verdaechtig(bestand)):
            entfernen.add(s["id"])
            erwartet[s["id"]] = bestand

    stats.update(geplant_setzen=len(setzen), geplant_entfernen=len(entfernen),
                 gesetzt=0, entfernt={})
    if dry_run:
        stats["vorschau"] = {"setzen": setzen, "entfernen": sorted(entfernen),
                             "erwartet": erwartet}
        return stats
    if setzen or entfernen:
        stats.update(s3sitzungen.patch_planzeit(s3, setzen, entfernen, erwartet))
    return stats


def lauf_gesund(stats: dict) -> bool:
    """Leer-Signal: gab es Einladungen zu prüfen, muss mindestens eine lesbar
    gewesen sein. Null gelesene Texte bei vorhandenen Kandidaten heißt kaputte
    Sidecar-Ableitung oder leerer Bucket — nicht „nichts zu tun"."""
    return stats.get("kandidaten", 0) == 0 or stats.get("gelesen", 0) > 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--rueckblick", type=int, default=RUECKBLICK_TAGE, metavar="TAGE")
    ap.add_argument("--slug", action="append", dest="slugs", default=[], metavar="SLUG")
    ap.add_argument("--entfernen-ist-zeiten", action="store_true",
                    help="Einmal-Reparatur: unbelegte Ist-Zeiten vergangener Sitzungen entfernen")
    ap.add_argument("--backup", metavar="PFAD",
                    help="entfernte/ersetzte Altwerte als JSON hierhin schreiben")
    ap.add_argument("--dry-run", action="store_true", help="nur lesen und melden")
    args = ap.parse_args(argv)

    import s3util
    s3 = s3util.get_client()
    sitzungen = s3sitzungen.load_index(s3)
    alt = {s.get("id"): s.get("uhrzeit") for s in sitzungen}
    stats = run(s3, sitzungen=sitzungen, rueckblick_tage=args.rueckblick,
                entfernen_ist_zeiten=args.entfernen_ist_zeiten, slugs=set(args.slugs),
                dry_run=True)
    vorschau = stats.pop("vorschau")
    print(json.dumps(stats, ensure_ascii=False), flush=True)
    if args.backup:
        backup = {"stand": dt.datetime.now(dt.timezone.utc).isoformat(),
                  "setzen": {k: {"alt": alt.get(k), "neu": v}
                             for k, v in vorschau["setzen"].items()},
                  "entfernen": {k: alt.get(k) for k in vorschau["entfernen"]}}
        with open(args.backup, "w", encoding="utf-8") as f:
            json.dump(backup, f, ensure_ascii=False, indent=1)
        print(f"Backup: {args.backup}", flush=True)
    if args.dry_run:
        print("(dry-run — nichts geschrieben)")
        return 0
    # Dieselbe Entscheidung schreiben, die gerade gemeldet wurde (kein zweites
    # Lesen der Sidecars). `patch_planzeit` arbeitet per CAS auf dem frischen Stand.
    ergebnis = s3sitzungen.patch_planzeit(s3, vorschau["setzen"], vorschau["entfernen"],
                                          vorschau["erwartet"])
    if args.backup:
        # Die Vorschau lag auf dem gelesenen Stand, der Write auf dem frischen
        # (CAS). Was wirklich wegging, gehört ins Backup.
        backup["entfernt_tatsaechlich"] = ergebnis["entfernt"]
        with open(args.backup, "w", encoding="utf-8") as f:
            json.dump(backup, f, ensure_ascii=False, indent=1)
    print(f"sitzungen.json: {ergebnis['gesetzt']} gesetzt, "
          f"{len(ergebnis['entfernt'])} entfernt", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
