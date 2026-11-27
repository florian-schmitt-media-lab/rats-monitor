#!/usr/bin/env python3
"""Sitzungskalender: künftige Sitzungen samt Tagesordnung erfassen (Paket B3).

**Warum ein eigener Job und nicht ein Pass im stündlichen Lauf:** Der stündliche
Lauf hat 900 s Task-Timeout und teilt sie sich mit Volltext-Index und
Zusammenfassungen. Eine Tagesordnung kostet je Sitzung einen eigenen Request;
über alle Kommunen und ein Vorlauffenster von Wochen sind das Hunderte. Läge das
im selben Job, riskierte jede Kalender-Verzögerung die nachgelagerten Pässe samt
ihrer Deadman-Pings. Der stündliche Lauf bleibt deshalb unangetastet; seine
einzige Berührung mit diesem Job ist der feld-erhaltende Merge in `s3sitzungen`.

**Was der Job schreibt:** je künftiger Sitzung einen Index-Eintrag mit `tops`
und `tops_stand` und einer LEEREN `dokumente[]`. Beides ist Absicht:

- Eine leere `tops`-Liste heißt „nachgesehen, nichts gefunden" (die Quelle hat
  die Tagesordnung noch nicht freigegeben) — ein FEHLENDES Feld hieße „nie
  nachgesehen". Die Sitzungsseite unterscheidet beides nicht in der Anzeige,
  der Merge aber sehr wohl.
- Die leere `dokumente[]` ersetzt nie einen gefüllten Bestand
  (`s3sitzungen._feld_erhaltend`) — der Kalender kennt die Dokumente schlicht
  nicht.

Der Job schaut NIE zurück. Vergangenes ist Sache des stündlichen Laufs; ein
Rückblick hier überschriebe dessen Arbeit mit einer Tagesordnung, die viele
Portale nach der Sitzung gar nicht mehr zeigen.

CLI:
  ./.venv/bin/python scrape_sitzungskalender.py
  ./.venv/bin/python scrape_sitzungskalender.py --slug melle --dry-run
"""
import os
import json
import html as _html
import argparse
from datetime import date, timedelta, datetime

import s3util
import s3index
import s3sitzungen as s3sitz
import healthcheck as hc
import portal_sperre
import portal_block
import robots_txt
import top_verknuepfung as TV
import top_luecken as TL_LUECKEN
from notify_captcha import _send, ALERT_TO
from scrape_vorlagen import make_session
import adapter_session as A
import adapter_oparl as OP
import adapter_allris as AL
import adapter_regisafe as RG
import adapter_gremieninfo as GI
import adapter_allrisnet as AN

# Wie weit nach vorn der Kalender reicht. 90 Tage decken den Zyklus aller
# Familien ab (Session veröffentlicht am kürzesten voraus, OParl am
# längsten) und bleiben im Laufzeitbudget.
VORLAUF_TAGE = int(os.environ.get("KALENDER_VORLAUF_TAGE", "90"))
DEADMAN_SLUG = "sitzungen"      # Env HC_PING_SITZUNGEN

_REGISTRIES = (OP.CITIES, A.CITIES, AL.CITIES, RG.CITIES,
               GI.CITIES, AN.CITIES)

# Nur der OParl-Dialekt cc-eGov verknüpft über den Betreff. Grund: dieser Dialekt
# liefert am Tagesordnungspunkt WEDER eine consultation NOCH eine
# Vorlagennummer (verifiziert, s. docs/b-recon-tops.md §3b) — der Betreff ist
# dort der einzige Weg. Überall sonst wäre er ein Risiko statt eines Gewinns:
# ein gleichlautender Betreff aus einem anderen Jahr würde verlinkt, obwohl die
# Quelle die richtige Kennung mitliefert. Die Liste steht in top_verknuepfung,
# weil beratungstermine.py sie für dieselbe Brücke braucht.


def _fenster(heute: date, vorlauf: int = None):
    """(von, bis) des Kalenderfensters — beginnt IMMER heute, nie in der Vergangenheit."""
    vorlauf = VORLAUF_TAGE if vorlauf is None else vorlauf
    return heute, heute + timedelta(days=vorlauf)


def _kuenftige(sitzungen, von: date, bis: date) -> list:
    """Sitzungen mit Termin in [von, bis]; undatierte fallen raus."""
    lo, hi = von.isoformat(), bis.isoformat()
    return [s for s in sitzungen
            if (s.get("sitzungsdatum") or "") and lo <= s["sitzungsdatum"][:10] <= hi]


def _mit_betreff(cfg: dict) -> bool:
    return cfg.get("slug") in TV.BETREFF_SLUGS


def _sitzung_record(cfg: dict, sitzung: dict, tops: list, stand: str) -> dict:
    """Ein Sitzungs-Record für den Index — mit Tagesordnung, ohne Dokumente."""
    return {
        "slug": cfg["slug"], "stadt": cfg["stadt"],
        "kommune": sitzung.get("kommune") or cfg["stadt"],
        "source_id": sitzung.get("source_id"),
        "gremium": sitzung.get("gremium"),
        "sitzungsdatum": sitzung.get("sitzungsdatum"),
        # Anfangszeit und Ort stehen bei allen fünf Familien schon im
        # Kalender-Listing (Session in der Zeile, regisafe im JSON,
        # ALLRIS im ICS, OParl am Meeting) — kein Zusatz-Request. Gehärtet wird
        # beides in s3sitzungen.to_index_record.
        "uhrzeit": sitzung.get("uhrzeit"),
        "ort": sitzung.get("ort"),
        "oeffentlich": sitzung.get("oeffentlich"),
        "detail_url": sitzung.get("detail_url"),
        "dokumente": [],
        "tops": tops, "tops_stand": stand,
    }


# ---------------------------------------------------------------------------
# Kalenderweg je RIS-Familie
# ---------------------------------------------------------------------------
def _weg_oparl(session, cfg, von, bis):
    orgmap = OP.org_name_map(session, cfg=cfg)
    sitzungen = OP.list_meetings_kuenftig(session, von, bis, orgmap, cfg=cfg)
    # Die Tagesordnung steckt im Meeting-JSON selbst — kein Zusatzrequest.
    # Die VORLAGE dagegen hängt im RIM-Dialekt nur als
    # consultation-URL dran und braucht je Punkt einen Abruf. Ohne den bliebe
    # dort strukturell jeder Punkt unverknüpft (Betreff-Rückfall ist bewusst
    # aus, eine Vorlagennummer steht am TOP nicht). cc-eGov trägt
    # gar keine consultation — dort läuft die Schleife leer durch und kostet
    # nichts.
    def _tops(s):
        roh = OP.list_tops(s)
        karte = OP.loese_consultations(session, roh, cfg=cfg)
        return OP.list_tops(s, vorlage_map=karte) if karte else roh

    return [(s, lambda s=s: _tops(s)) for s in sitzungen]


def _weg_session(session, cfg, von, bis):
    sitzungen = A.list_sitzungen_kuenftig(session, cfg, von, bis)
    return [(s, lambda s=s: A.list_tops(session, cfg, s)) for s in sitzungen]


def _weg_allris(session, cfg, von, bis):
    # Der ICS-Export weiß weniger als die to010-Seite: als SUMMARY nennt er den
    # Sitzungs-BETREFF ("Sitzung des Ausschusses für ...") statt des Gremiums
    # ("Ausschuss für ..."), und die Öffentlichkeit kennt er gar nicht. Seit der
    # stündliche Dokumenten-Pass auch künftige Sitzungen erfasst, schreiben BEIDE
    # Jobs denselben Index-Eintrag — ohne Angleich überschreiben sie sich im
    # Wechsel (`_feld_erhaltend` schützt nur tops und dokumente). Sichtbare Folge
    # beim Gremium: nur der to010-Name trifft ein Gremium in gremien.json, das
    # Mitglieder-Popover der Sitzungsseite erschiene also mal und mal nicht.
    # Der to010-Abruf läuft für die TOPs ohnehin; der Kopf kostet nichts extra.
    # Die Markerseite ("Keine Information verfügbar") trägt keinen Kopf und darf
    # nichts überschreiben — dort ist der ICS-Stand alles, was es gibt.
    sitzungen = AL.list_sitzungen_kuenftig(session, cfg, von, bis)

    def _tops(s):
        kopf, tops = AL.kopf_und_tops(session, cfg, s)
        if kopf.get("gremium"):
            s["gremium"] = kopf["gremium"]
            # Dieselbe Rechnung wie im Dokumenten-Pass (Amtsportale): eine
            # SUMMARY mit Anhang („… Musterdorf - verlegt -") endet nicht auf dem
            # Ort und fiele aufs Amt — die Jobs überschrieben sich im Wechsel.
            s["kommune"] = AL.kommune_fuer_gremium(cfg, kopf["gremium"])
        if kopf.get("oeffentlich") is not None:
            s["oeffentlich"] = kopf["oeffentlich"]
        return tops

    return [(s, lambda s=s: _tops(s)) for s in sitzungen]


def _weg_regisafe(session, cfg, von, bis):
    sitzungen = RG.list_sitzungen_kuenftig(session, cfg, von, bis)
    return [(s, lambda s=s: RG.list_tops(session, cfg, s)) for s in sitzungen]


def _weg_gremieninfo(session, cfg, von, bis):
    """more! rubin: EIN Kalender-Abruf traegt das ganze Fenster, die
    Tagesordnung steht im Sitzungsdetail (ein Abruf je Sitzung)."""
    sitzungen = GI.list_sitzungen_kuenftig(session, cfg, von, bis)
    return [(s, lambda s=s: GI.list_tops(session, cfg, s)) for s in sitzungen]


def _weg_allrisnet(session, cfg, von, bis):
    """ALLRIS-net: `list_sitzungen_kuenftig` laedt das to010-Detail je Sitzung
    ohnehin (nur dort steht der Gremiumsname im Nominativ) und legt die
    Tagesordnung in einen Lauf-Cache — `list_tops` kostet danach nichts mehr."""
    sitzungen = AN.list_sitzungen_kuenftig(session, cfg, von, bis)
    return [(s, lambda s=s: AN.list_tops(session, cfg, s)) for s in sitzungen]


_WEGE = ((OP.CITIES, _weg_oparl), (A.CITIES, _weg_session),
         (AL.CITIES, _weg_allris), (RG.CITIES, _weg_regisafe),
         (GI.CITIES, _weg_gremieninfo), (AN.CITIES, _weg_allrisnet))


def _kalenderweg(cfg: dict):
    """Der Kalenderweg der Familie, zu der `cfg` gehört — oder None."""
    for registry, weg in _WEGE:
        if registry.get(cfg.get("slug")) is cfg:
            return weg
    return None


def _alle_kommunen() -> list:
    return [cfg for reg in _REGISTRIES for cfg in reg.values()]


# ---------------------------------------------------------------------------
# Lauf
# ---------------------------------------------------------------------------
def _verarbeite_alle(aufgaben, s3=None, sperr_stand=None):
    """Führt je Kommune eine eigene Fehler-Domäne aus.

    `aufgaben` = [(cfg, callable(cfg) -> [record, …]), …]. Eine geworfene
    Kommune killt die Geschwister NICHT (dasselbe Muster wie `_run_passes` im
    stündlichen Lauf). Rückgabe: (all_ok, records, fehler, gesperrt).

    Ein Portal, das uns sperrt (`portal_sperre`), ist kein Ausfall dieses Jobs:
    es wird vermerkt, damit alle Jobs pausieren, und landet in `gesperrt` statt
    in `fehler`. Ein pausierter Slug wird gar nicht erst angefragt. Ohne `s3`
    (Tests, Dry-Run) wird nichts vermerkt oder aufgehoben.
    """
    sperr_stand = sperr_stand or {}
    all_ok, records, fehler, gesperrt = True, [], [], []
    for cfg, fn in aufgaben:
        slug = cfg["slug"]
        if portal_sperre.pausiert(sperr_stand, slug):
            print(f"[{cfg['stadt']}] pausiert: Portal sperrt seit "
                  f"{sperr_stand[slug].get('seit')}", flush=True)
            gesperrt.append(slug)
            continue
        try:
            portal_block.vergessen()
            robots_txt.vergessen()
            neu = fn(cfg) or []
            # Eine je Sitzung geschluckte Sperre (Merker des Abruf-Wächters)
            # zählt wie eine geworfene: die still gekürzte Liste bleibt draußen.
            portal_block.pruefen(cfg["stadt"])
            robots_txt.pruefen(cfg["stadt"])
            records += neu
        except Exception as ex:  # noqa: BLE001 — eine Kommune darf den Lauf nie killen
            ex = portal_block.als_sperre(ex, cfg["stadt"])
            print(f"[{cfg['stadt']}] FEHLER: {ex!r}", flush=True)
            if portal_sperre.ist_sperre(ex):
                gesperrt.append(slug)
                if s3 is not None:
                    portal_sperre.vermerken(s3, slug, str(ex))
                continue
            all_ok = False
            fehler.append((cfg["stadt"], repr(ex)))
            continue
        if slug in sperr_stand and s3 is not None:
            portal_sperre.aufheben(s3, slug)
    return all_ok, records, fehler, gesperrt


def _deadman(all_ok: bool, gesperrt=()):
    """Erfolgs-Ping nur bei fehlerfreiem Lauf. Gesperrte Portale zählen nicht
    als Fehler (s. `_verarbeite_alle`), sie stehen im Ping-Rumpf.

    Bewusst KEIN /fail-Ping: der würde sofort alarmieren und die 16-h-Grace
    aushebeln, die einen einzelnen Aussetzer der Gegenstelle abfangen soll.
    16 h statt 6 h, weil zwischen dem 17:15- und dem 07:15-Lauf 14 h liegen:
    mit 6 h löste schon ein einziger fehlerhafter Abendlauf Alarm aus."""
    if all_ok:
        if gesperrt:
            hc.ping_success(DEADMAN_SLUG, body=f"Portal gesperrt, ausgelassen: "
                                               f"{', '.join(gesperrt)}")
        else:
            hc.ping_success(DEADMAN_SLUG)


def _kommune_lauf(cfg, session_factory, von, bis, vorlagen_index, stand, dry_run=False):
    """Eine Kommune: künftige Sitzungen holen, je Sitzung die Tagesordnung."""
    weg = _kalenderweg(cfg)
    if weg is None:
        raise RuntimeError(f"kein Kalenderweg für {cfg['slug']}")
    session = session_factory()
    paare = weg(session, cfg, von, bis)
    paare = [(s, hole) for s, hole in paare if _kuenftige([s], von, bis)]
    out = []
    for sitzung, hole_tops in paare:
        try:
            tops = hole_tops() or []
        except AN.PortalGesperrt:
            raise   # keine Einzelsitzung: das ganze Portal sperrt (portal_sperre)
        except Exception as ex:  # noqa: BLE001
            # Eine einzelne Sitzung ohne abrufbare Tagesordnung darf die anderen
            # der Kommune nicht mitreißen; ohne Aussage schreiben wir hier NICHTS
            # (kein leeres `tops`, das hieße faelschlich "nachgesehen").
            print(f"[{cfg['stadt']}] TO {sitzung.get('source_id')}: {ex!r}", flush=True)
            continue
        tops = TV.verknuepfe_tops(tops, cfg["slug"], vorlagen_index,
                                  mit_betreff=_mit_betreff(cfg),
                                  sitzungsdatum=sitzung.get("sitzungsdatum"))
        out.append(_sitzung_record(cfg, sitzung, tops, stand))
    n_tops = sum(len(r["tops"]) for r in out)
    print(f"[{cfg['stadt']}] {len(out)} künftige Sitzungen, {n_tops} TOPs"
          f"{' [DRY-RUN]' if dry_run else ''}", flush=True)
    return out


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Künftige Sitzungen + Tagesordnungen erfassen.")
    p.add_argument("--dry-run", action="store_true", help="nichts nach GCS schreiben")
    p.add_argument("--slug", action="append", dest="slugs", default=[], metavar="SLUG",
                   help="nur diese Kommune(n) (mehrfach angebbar)")
    p.add_argument("--vorlauf", type=int, default=None, metavar="TAGE",
                   help=f"Vorlauffenster in Tagen (Default {VORLAUF_TAGE})")
    return p.parse_args(argv)


def _melde_top_luecken(s3, records, stand: str, dry_run: bool) -> None:
    """Meldet den ersten echten Fall der bei der Abnahme ungeprüften TOP-Sorten.

    Läuft NIE fatal: dieser Wächter ist eine Bequemlichkeit, kein Teil der
    Erfassung. Ein Fehler hier darf weder den Lauf kippen noch den Deadman
    beeinflussen (s. top_luecken für das Warum des ganzen Wächters).
    """
    if dry_run or not records:
        return
    try:
        gemeldet = s3util.get_json(s3, TL_LUECKEN.GEMELDET_KEY, default={}) or {}
        gefunden = TL_LUECKEN.offene_faelle(records)
        neu = TL_LUECKEN.neue_faelle(gefunden, gemeldet)
        if not neu:
            return
        betreff, text = TL_LUECKEN.bericht(gefunden, neu)
        print(f"[top-luecken] {betreff}", flush=True)
        if not _send(ALERT_TO, betreff, f"<pre>{_html.escape(text)}</pre>", text):
            # Ohne RESEND_API_KEY schluckt `_send` still. Wer den Fall trotzdem
            # als gemeldet vermerkte, verlöre ihn für immer: der Wächter meldet
            # je Fall genau einmal.
            print("[top-luecken] Mail nicht verschickt — Fall bleibt offen.",
                  flush=True)
            return
        s3util.put_bytes(
            s3, TL_LUECKEN.GEMELDET_KEY,
            json.dumps(TL_LUECKEN.merke_gemeldet(gemeldet, neu, stand),
                       ensure_ascii=False).encode("utf-8"),
            "application/json", cache_control="no-cache")
    except Exception as e:      # noqa: BLE001 — bewusst geschluckt, s. oben
        print(f"[top-luecken] uebersprungen: {e}", flush=True)


def main(argv=None):
    args = parse_args(argv)
    heute = date.today()
    von, bis = _fenster(heute, args.vorlauf)
    stand = heute.isoformat()
    kommunen = _alle_kommunen()
    if args.slugs:
        gewaehlt = set(args.slugs)
        unbekannt = gewaehlt - {c["slug"] for c in kommunen}
        if unbekannt:
            raise SystemExit(f"Unbekannte(r) Slug(s): {', '.join(sorted(unbekannt))}")
        kommunen = [c for c in kommunen if c["slug"] in gewaehlt]

    print(f"[{datetime.now().isoformat(timespec='seconds')}] Sitzungskalender "
          f"{von} bis {bis} ({len(kommunen)} Kommunen)"
          f"{' [DRY-RUN]' if args.dry_run else ''}", flush=True)

    s3 = s3util.get_client()
    # Der Verknüpfer braucht den Vorlagen-Bestand. EINMAL laden, nicht je Kommune:
    # explorer.json ist mehrere MB groß.
    vorlagen_index = TV.baue_index(s3index.load_index(s3))

    aufgaben = [(cfg, lambda cfg=cfg: _kommune_lauf(
        cfg, make_session, von, bis, vorlagen_index, stand, args.dry_run))
        for cfg in kommunen]
    all_ok, records, fehler, gesperrt = _verarbeite_alle(
        aufgaben, s3=None if args.dry_run else s3, sperr_stand=portal_sperre.laden(s3))

    zusatz = f", gesperrt: {', '.join(gesperrt)}" if gesperrt else ""
    print(f"Gesamt: {len(records)} Sitzungen, {len(fehler)} Kommune(n) mit Fehler"
          f"{zusatz}", flush=True)
    if records and not args.dry_run:
        s3sitz.merge_new(s3, records)
    if not args.dry_run:
        # Der Kalender schaut nie zurück — die Verknüpfung des Bestands schon:
        # eine Vorlage, die erst nach dem letzten Kalenderlauf einer Sitzung im
        # Index erscheint, bekäme ihren Link sonst nie (s. verknuepfe_bestand).
        s3sitz.patch_verknuepfung(s3, vorlagen_index)
    _melde_top_luecken(s3, records, stand, args.dry_run)
    _deadman(all_ok and not args.dry_run, gesperrt)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
