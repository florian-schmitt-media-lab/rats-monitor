#!/usr/bin/env python3
"""Einmal-Reparatur: Anfangszeit und Ort des Sitzungs-BESTANDS nachtragen.

**Warum nötig.** `uhrzeit` und `ort` kommen aus dem Kalender-LISTING jeder
RIS-Familie. Genau dort kommt eine bereits erfasste Sitzung nie wieder vorbei:
der Kalender-Job (`scrape_sitzungskalender.py`) schaut per Design nie zurück,
und der stündliche Dokumenten-Lauf sieht das Listing gar nicht. Ohne diesen Lauf
blieben also alle heute im Index stehenden Sitzungen für immer ohne Angabe —
auch die, die erst gestern stattgefunden haben.

Das Skript liest je Kommune das Kalender-Listing über ein weites Fenster neu und
patcht in `data/sitzungen.json` NUR die beiden Felder (`s3sitzungen.patch_termin`).
Kein Voll-Rebuild, keine anderen Felder, kein Sidecar. Danach hält der
Kalender-Job den Bestand von selbst aktuell.

**Was die Quellen hergeben** (2026-08-24 live geprüft): Session, ALLRIS,
regisafe und OParl im RIM-Dialekt liefern beides; die OParl-Meeting-LISTE im
cc-eGov-Dialekt trägt `location` gar nicht (nur die Detailseite), dort kommt nur
die Uhrzeit an.

**Vergangene Sitzungen**: eine Quelle, die ihren Plan auch nach der Sitzung
führt, markiert das mit `uhrzeit_quelle`; angenommen wird er auf der
Viertelstunde und nur in Lücken (s. `s3sitzungen._uhrzeit_aus_quelle`).

  ./.venv/bin/python repair_sitzungstermine.py --dry-run
  ./.venv/bin/python repair_sitzungstermine.py --slug melle
"""
import argparse
from datetime import date, timedelta

import store
import s3util
import s3sitzungen as s3sitz
from scrape_vorlagen import make_session
import adapter_session as A
import adapter_oparl as OP
import adapter_allris as AL
import adapter_regisafe as RG
import adapter_gremieninfo as GI
import adapter_allrisnet as AN

# Wie weit zurück. 400 Tage decken den erfassten Bestand (~12 Monate) ab.
RUECKBLICK_TAGE = 400
# Und wie weit nach vorn — der Kalender-Job hat sein eigenes 90-Tage-Fenster
# schon gefüllt, ein Überlapp schadet aber nicht und schließt Lücken.
VORLAUF_TAGE = 90


def _oparl(session, cfg, von, bis):
    return OP.list_meetings_kuenftig(session, von, bis,
                                     OP.org_name_map(session, cfg=cfg), cfg=cfg)


# Die Listen-Shells der Familien. Alle heißen „…_kuenftig", nehmen aber ein
# beliebiges Fenster entgegen (der Name stammt vom Kalender-Job, der sie als
# einziger benutzt) — hier wird dasselbe Fenster nach hinten aufgezogen.
_WEGE = ((OP.CITIES, _oparl),
         (A.CITIES, lambda s, cfg, von, bis: A.list_sitzungen_kuenftig(s, cfg, von, bis)),
         (AL.CITIES, lambda s, cfg, von, bis: AL.list_sitzungen_kuenftig(s, cfg, von, bis)),
         (RG.CITIES, lambda s, cfg, von, bis: RG.list_sitzungen(s, cfg, von, bis)),
         (GI.CITIES, lambda s, cfg, von, bis: GI.list_sitzungen(s, cfg, von, bis)),
         (AN.CITIES, lambda s, cfg, von, bis: AN.list_sitzungen(s, cfg, von, bis)))


def _weg(cfg: dict):
    for registry, fn in _WEGE:
        if registry.get(cfg.get("slug")) is cfg:
            return fn
    return None


def alle_kommunen() -> list:
    return [cfg for reg in (OP.CITIES, A.CITIES, AL.CITIES, RG.CITIES,
                            GI.CITIES, AN.CITIES)
            for cfg in reg.values()]


def fixes_aus_listing(cfg: dict, sitzungen) -> dict:
    """Listing-Sitzungen -> {sitzungs-id: {uhrzeit, ort}} (rein, kein Netz).

    Einträge ohne jede Angabe fallen raus: `patch_termin` würde sie ohnehin
    überspringen, und sie blähten nur die Meldung auf. Trägt das Listing eine
    `uhrzeit_quelle`, geht sie mit: nur dann nimmt
    `patch_termin` die Zeit einer vergangenen Sitzung an (s.
    `s3sitzungen._uhrzeit_aus_quelle`)."""
    out = {}
    for s in sitzungen:
        sid = s.get("source_id")
        if sid is None:
            continue
        uhrzeit, ort = s.get("uhrzeit"), s.get("ort")
        if not (uhrzeit or ort):
            continue
        fix = {"uhrzeit": uhrzeit, "ort": ort}
        if s.get("uhrzeit_quelle"):
            fix["uhrzeit_quelle"] = s["uhrzeit_quelle"]
        out[store.make_id(cfg["slug"], sid)] = fix
    return out


def _kommune(cfg, session, von, bis) -> dict:
    fn = _weg(cfg)
    if fn is None:
        raise RuntimeError(f"kein Kalenderweg für {cfg['slug']}")
    fixes = fixes_aus_listing(cfg, fn(session, cfg, von, bis) or [])
    print(f"[{cfg['stadt']}] {len(fixes)} Sitzungen mit Zeit oder Ort", flush=True)
    return fixes


def main(argv=None):
    kommunen = alle_kommunen()
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--slug", action="append", dest="slugs", default=[], metavar="SLUG",
                    choices=[c["slug"] for c in kommunen],
                    help="nur diese Kommune(n) (mehrfach angebbar)")
    ap.add_argument("--rueckblick", type=int, default=RUECKBLICK_TAGE, metavar="TAGE")
    ap.add_argument("--dry-run", action="store_true", help="nur lesen und melden")
    args = ap.parse_args(argv)
    if args.slugs:
        kommunen = [c for c in kommunen if c["slug"] in set(args.slugs)]

    heute = date.today()
    von = heute - timedelta(days=args.rueckblick)
    bis = heute + timedelta(days=VORLAUF_TAGE)
    print(f"Fenster {von} bis {bis} ({len(kommunen)} Kommunen)"
          f"{' [DRY-RUN]' if args.dry_run else ''}", flush=True)

    session = make_session()
    fixes, fehler = {}, []
    for cfg in kommunen:
        # Eine geworfene Kommune darf die Geschwister nicht mitreißen (gleiches
        # Muster wie `_verarbeite_alle` im Kalender-Job).
        try:
            fixes.update(_kommune(cfg, session, von, bis))
        except Exception as ex:      # noqa: BLE001
            fehler.append(cfg["stadt"])
            print(f"[{cfg['stadt']}] FEHLER: {ex!r}", flush=True)

    print(f"\ngesamt: {len(fixes)} Sitzungen aus dem Listing, "
          f"{len(fehler)} Kommune(n) mit Fehler", flush=True)
    if args.dry_run or not fixes:
        print("(dry-run — nichts geschrieben)" if args.dry_run else "(nichts zu schreiben)")
        return 0
    # Index erst JETZT lesen (nach der langen Lesephase), damit das Fenster zum
    # stündlichen merge_new so klein wie möglich bleibt.
    n = s3sitz.patch_termin(s3util.get_client(), fixes)
    print(f"sitzungen.json: {n} Einträge gepatcht", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
