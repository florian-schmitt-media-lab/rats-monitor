#!/usr/bin/env python3
"""Inkrementeller Vorlagen-Check für den stündlichen Lauf (ALLE Kommunen).

Prüft je Kommune ein rollierendes Zeitfenster und lädt nur die NEUEN (noch nicht
in S3 liegenden) Vorlagen als Original-PDF nach S3. Je RIS ein Adapter, je Kommune
eigene Fehler-Domäne (_run_passes) + eigener Deadman-Erfolgs-Ping:
- OParl (OP.CITIES): papers/meetings ab [heute-LOOKBACK], je Host eigene org-map
  (oparl_incremental / oparl_protokolle_incremental).
- Melle / Bersenbrück / GMHütte / … (Session, A.CITIES): do0040 ab [heute-LOOKBACK].
- Landkreis Osnabrück (ALLRIS classic, AL), regisafe (RG), gremien.info (GI) und
  ALLRIS net (AN): über den generischen html_vorlagen_incremental + den
  generischen Protokoll-Pass.

Jeder Abruf läuft über `make_session` und damit über die robots.txt-Prüfung
(robots_txt.py). Verbietet sie einen Abruf, scheitert die Kommune ohne Retry.

Dedup läuft zustandslos über GCS (Metadaten-GET auf den deterministischen Key),
daher cloud-tauglich OHNE lokale DB. Liegt lokal eine ratsmonitor.db, wird sie
zusätzlich aktualisiert; pro neuer Vorlage wird ein Metadaten-JSON nach
<slug>/meta/<id>.json geschrieben.

Cloud-Betrieb (Cloud Run Job / Cloud Scheduler): Credentials aus der Service-
Account-Identität (ADC), GCS_BUCKET/GCP_PROJECT als Env-Vars. Lokal: aus .env.local.

Nutzung:
  ./.venv/bin/python scrape_incremental.py            # echter Lauf, alle Städte
  ./.venv/bin/python scrape_incremental.py --dry-run  # nur anzeigen, nichts laden
  LOOKBACK_DAYS=14 ./.venv/bin/python scrape_incremental.py
"""
import os
import sys
import json
import argparse
import threading
import time
from datetime import date, timedelta, datetime
from concurrent.futures import ThreadPoolExecutor, as_completed

try:
    from zoneinfo import ZoneInfo
    _TODAY = datetime.now(ZoneInfo("Europe/Berlin")).date()
except Exception:
    _TODAY = date.today()

import s3util
import store
import s3index
import s3sitzungen as s3sitz
import healthcheck as hc
import doktypen
import notify_captcha
import notify_protocol
import pending_protocols
import leerlauf
import laufzeit
import zeitbudget
import portal_sperre
import portal_block
import pingwache
import robots_txt
from scrape_vorlagen import make_session, sanitize
import adapter_session as A
import adapter_oparl as OP
import adapter_allris as AL
import adapter_regisafe as RG
import adapter_gremieninfo as GI
import adapter_allrisnet as AN

LOOKBACK_DAYS = int(os.environ.get("LOOKBACK_DAYS", "30"))
FORWARD_DAYS = int(os.environ.get("FORWARD_DAYS", "30"))
# Protokolle erscheinen oft Wochen nach der Sitzung -> eigenes, breiteres Fenster.
PROTO_LOOKBACK_DAYS = int(os.environ.get("PROTO_LOOKBACK_DAYS", "60"))
# Wie weit die OParl-Termin-Karte hinter das Vorlagen-Fenster zurückgreift.
TERMIN_RUECKBLICK_DAYS = int(os.environ.get("TERMIN_RUECKBLICK_DAYS", "120"))
# Alarm nur für Dokumente, die WIRKLICH kürzlich freigegeben wurden (kein Cold-
# Start-Flood beim ersten Lauf / Backfill).
ALERT_MAX_AGE_DAYS = int(os.environ.get("ALERT_MAX_AGE_DAYS", "10"))
# Harter Alarm-Kill-Switch für den Archiv-Import: unterdrückt alle Protokoll-
# Alarme in einem (manuellen) Backfill-Lauf über alte Sitzungen.
ALERT_SUPPRESS = os.environ.get("ALERT_SUPPRESS") == "1"
WORKERS = int(os.environ.get("WORKERS", "6"))
# Zweiter Anlauf am Laufende für Kommunen, deren Pässe an transienten Netzfehlern
# gescheitert sind (s. _retry_failed). Pause davor, damit ein kurzer Aussetzer der
# Gegenstelle abklingen kann; eine Gruppe dauert 14-19 min, das Fenster
# bis zum nächsten Stundenlauf ist also reichlich.
RETRY_DELAY_SEC = float(os.environ.get("RETRY_DELAY_SEC", "45"))
# Obergrenze: fällt ein größerer Teil der Kommunen aus, ist das kein Aussetzer,
# sondern ein echter Ausfall (Sperre, Portal tot, kein Netz). Dann soll der
# Deadman alarmieren statt den ganzen Lauf zu verdoppeln.
RETRY_MAX_CITIES = int(os.environ.get("RETRY_MAX_CITIES", "8"))
# Zeitbudget: Der Cloud-Run-Job hat 3000 s Task-Timeout, eine Gruppe braucht
# 14-19 min (2026-09-23); am Job steht RETRY_MAX_RUNTIME_SEC=1800. Dauert der
# Scrape-Teil schon länger, wird NICHT mehr geretryt — ein Job-Timeout wäre
# schlimmer als der Fehlalarm: Cloud Run startete bei `max-retries 1` die ganze
# Gruppe ein zweites Mal.
RETRY_MAX_RUNTIME_SEC = float(os.environ.get("RETRY_MAX_RUNTIME_SEC", "600"))
# Zeitbudget je Kommune, nur im Stundenlauf (s. zeitbudget.py): ein Portal, das
# 20-115 s je Seite braucht, riss sonst die ganze Gruppe ins Task-Timeout.
# 900 s liegt weit über der langsamsten gesunden Kommune (docs/infra.md). Gedeckelt durch den Rest des Laufs bis
# LAUFZEIT_BUDGET_SEC abzüglich LAUF_RESERVE_SEC für Merge und Retry.
KOMMUNE_BUDGET_SEC = float(os.environ.get("KOMMUNE_BUDGET_SEC", "900"))
LAUF_RESERVE_SEC = float(os.environ.get("LAUF_RESERVE_SEC", "300"))
# Von main() gesetzt: Stundenlauf ja/nein und Startzeit (Restbudget).
_LAUF = {"stundenlauf": False, "t0": None, "s3": None, "sperren": set()}
# Modul-Konstante, die viele Pass-Funktionen lesen. Default aus; main() setzt sie
# aus den geparsten Args. NICHT beim Import aus sys.argv ableiten -> das Modul wird
# von Tests importiert und darf nicht auf pytest-Argumente reagieren.
DRY_RUN = False

# Die 9 Kommunen des ursprünglichen Rollouts. Diese Liste existiert nur zur
# Backfill-Abgrenzung: --only-new = "alle Slugs MINUS diese 9" (die 19 später
# hinzugekommenen Kommunen), damit ein gezielter Backfill nur die neuen trifft,
# ohne die längst vollständigen Alt-Kommunen erneut durchzunudeln.
_LEGACY_SLUGS = ("melle", "bersenbrueck", "georgsmarienhuette")

_REGISTRIES = (OP.CITIES, A.CITIES, AL.CITIES, RG.CITIES,
               GI.CITIES, AN.CITIES)

# Familie -> Gruppe des Stundenlaufs. Seit 2026-09-23 laufen die Gruppen als
# eigene Executions nebeneinander (je ein Scheduler mit `--gruppe`); seriell
# stand der Lauf bei 2.895 von 3.000 s. Gemessen am selben Tag: A ≈ 15 min,
# B ≈ 14, C ≈ 19. Geschnitten nach Familie, weil sie sich Hosts und
# Gate-Zustand teilt, und weil eine neue Kommune so von selbst in ihre Gruppe
# fällt. Ein neuer Adapter braucht hier einen Eintrag (Kopplungstest).
# Wächst eine Gruppe über ~60 % des Budgets, eine weitere abspalten
# (docs/infra.md, Abschnitt Laufzeit-Budget); so am 2026-10-01 mit ALLRIS net
# als Gruppe d geschehen, Messung dort.
# Eine Familie ohne eingetragene Kommune (ab Werk OParl, regisafe, ALLRIS net)
# bleibt in der Tabelle: ihre erste
# Kommune fällt dann von selbst hinein. Eine leere Gruppe läuft leer durch
# (main), statt auf „alle Kommunen" zu fallen.
GRUPPEN = {"a": (OP, A, GI), "b": (RG,), "c": (AL,), "d": (AN,)}


def gruppen_slugs(gruppe: str) -> list:
    """Die Slugs einer Gruppe, in Registry-Reihenfolge."""
    return [s for ad in GRUPPEN[gruppe] for s in ad.CITIES]


def lauf_plan(args) -> dict:
    """Wie die Wächter diesen Lauf sehen.

    Gruppe und `--alle` sind Stundenläufe mit eigenem Stand (`lauf`). Ein
    Teillauf mit `--slug`/`--only-new` ist ein Backfill mit weitem Fenster und
    eigenem Timeout: gegen 3.000 s gemessen mailte der Laufzeit-Wächter ab
    2.250 s, sein 365-Tage-Listing schlösse eine offene Leerphase als
    „gefüllt", und der Einmal-Job trägt bewusst keine HC_PING_*."""
    if args.gruppe:
        return {"lauf": f"incremental-{args.gruppe}", "stundenlauf": True}
    if args.alle:
        return {"lauf": "incremental-alle", "stundenlauf": True}
    return {"lauf": None, "stundenlauf": False}


def _only_new_slugs():
    """Die nach dem Erst-Rollout hinzugekommenen Slugs (alle minus _LEGACY_SLUGS)."""
    legacy = set(_LEGACY_SLUGS)
    return [s for reg in _REGISTRIES for s in reg if s not in legacy]


def select_cities(registries, slugs):
    """Filtert aus den Registries (Liste von CITIES-dicts) die zu verarbeitenden cfgs.

    Leere `slugs` -> alle cfgs (Reihenfolge der Registries). Sonst genau die cfgs
    der angegebenen Slugs (in der Reihenfolge der Slugs). Ein unbekannter Slug ist
    ein harter Fehler (SystemExit mit der Liste der gültigen Slugs) statt stillem
    Überspringen -> Tippfehler im Backfill fallen sofort auf."""
    all_cfgs = {}
    for reg in registries:
        for slug, cfg in reg.items():
            all_cfgs[slug] = cfg
    if not slugs:
        return list(all_cfgs.values())
    unknown = [s for s in slugs if s not in all_cfgs]
    if unknown:
        raise SystemExit(f"Unbekannte(r) Slug(s): {', '.join(unknown)}. "
                         f"Gültige Slugs: {', '.join(sorted(all_cfgs))}")
    return [all_cfgs[s] for s in slugs]


def parse_args(argv=None):
    """CLI-Args parsen. Wird NUR aus main() aufgerufen (nicht beim Import), damit
    argparse nicht auf pytest-/Fremd-Argumente in sys.argv reagiert."""
    p = argparse.ArgumentParser(description="Inkrementeller Vorlagen-/Protokoll-Check (alle Kommunen).")
    p.add_argument("--dry-run", action="store_true", help="nur anzeigen, nichts laden")
    p.add_argument("--slug", action="append", dest="slugs", default=[], metavar="SLUG",
                   help="nur diese Kommune(n) verarbeiten (mehrfach angebbar)")
    p.add_argument("--only-new", action="store_true",
                   help="Abkürzung für alle 19 nach dem Erst-Rollout hinzugekommenen Kommunen")
    p.add_argument("--gruppe", choices=sorted(GRUPPEN), default=None,
                   help="nur die Kommunen dieser Gruppe (RIS-Familien, s. GRUPPEN); so "
                        "startet der Scheduler die parallelen Stundenläufe. "
                        "Nicht mit --slug/--only-new kombinierbar")
    p.add_argument("--alle", action="store_true",
                   help="ausdrücklich alle Kommunen seriell (Archiv-Backfill, Test). "
                        "Der Stundenlauf sind die Gruppen; ohne Auswahl bricht "
                        "der Lauf ab, statt neben ihnen alles ein zweites Mal zu holen")
    p.add_argument("--no-summaries", action="store_true",
                   help="WIRKUNGSLOS seit dem 16.09.2026: die kostenpflichtigen "
                        "Pässe liegen im eigenen Job `nachlauf.py`. Dieser Lauf "
                        "kostet ohnehin kein LLM-Geld mehr. Wird nur noch "
                        "angenommen, damit alte Backfill-Rezepte nicht brechen.")
    args = p.parse_args(argv)
    if args.gruppe and (args.slugs or args.only_new):
        # Eine Gruppe ist eine feste Auswahl; eine zusätzliche wäre still ignoriert.
        p.error("--gruppe schließt --slug und --only-new aus")
    if args.alle and (args.gruppe or args.slugs or args.only_new):
        p.error("--alle schließt --gruppe, --slug und --only-new aus")
    if not (args.alle or args.gruppe or args.slugs or args.only_new):
        # Der Job-Default ohne Args scrapte seriell alle Kommunen: am Rand des
        # 3000-s-Budgets und tagsüber neben den Gruppen ein zweites Mal.
        p.error(f"Auswahl fehlt: --gruppe {'|'.join(sorted(GRUPPEN))}, --slug SLUG, "
                "--only-new oder --alle")
    if args.no_summaries:
        # Nicht still schlucken: wer die Flag setzt, will Geld sparen und soll
        # erfahren, dass dieser Lauf gar keins mehr ausgibt. Ein wortlos
        # wirkungsloses Argument ist genau die Sorte stiller Halbwahrheit, gegen
        # die der Rest dieses Repos gebaut ist.
        print("[Hinweis] --no-summaries ist wirkungslos: die LLM-Pässe liegen "
              "seit dem 16.09.2026 im Job `nachlauf.py`. Dieser Lauf kostet "
              "ohnehin kein OpenAI-Geld.", flush=True)
    if args.only_new:
        # --only-new expandiert auf die 19 neuen Slugs (plus evtl. explizit gegebene).
        seen = set(args.slugs)
        args.slugs = args.slugs + [s for s in _only_new_slugs() if s not in seen]
    if args.gruppe:
        args.slugs = gruppen_slugs(args.gruppe)
    return args


def _fail_if_gate_blocked(session, stadt: str):
    """Wertet einen durch Gate/WAF blockierten Lauf als FEHLER.

    Der Gate-Hook (gate.py) setzt session._gate_blocked, wenn er auf ein nicht
    Gate stößt. Der Hook wirft dann zwar selbst (`gate.GateBlockiert`), aber ein
    Adapter, der Abruffehler zu einer leeren Liste schluckt, liefe OHNE Exception
    durch -> hc.ping_success() feuerte -> Deadman bliebe grün. Wir werfen daher,
    damit der except-Zweig greift und der Erfolgs-Ping ausbleibt."""
    kind = getattr(session, "_gate_blocked", None)
    if kind:
        raise RuntimeError(f"{stadt}: Zugriff durch Gate blockiert (kind={kind})")


def _kommune_ok(slug: str, healthy: list):
    """Alle Pässe einer Kommune liefen fehlerfrei: Deadman sofort pingen und den slug
    für den AUFGESCHOBENEN Captcha-Grace-Reset vormerken (s. _reset_captcha_streaks —
    der Reset läuft erst am Laufende, nicht hier)."""
    hc.ping_success(slug)
    healthy.append(slug)
    if slug in _LAUF["sperren"] and not DRY_RUN:
        portal_sperre.aufheben(_LAUF["s3"], slug)


def _reset_captcha_streaks(healthy_slugs: list):
    """Aufgeschobener Captcha-Grace-Reset: erst NACHDEM alle Pässe aller Kommunen
    liefen (und damit alle Captcha-Alarme dieses Laufs `notify_captcha._alerted`
    gesetzt haben), die Streaks der voll gesunden Kommunen zurücksetzen.

    Verschoben wegen Mandanten, die sich einen Host teilen: `_city_for_url`
    kollabiert sie auf den Streak-Slug des zuerst registrierten Mandanten, während
    `record_ok` mit den Registry-Slugs läuft. Würde ein gesunder Mandant sofort
    `record_ok` rufen, löschte er den Streak eines erst SPÄTER blockierten
    Geschwister-Mandanten, bevor dessen Alarm den `record_ok`-Guard
    (`slug in _alerted`) setzt -> die 24h-Grace liefe nie ab. Am Laufende ist
    `_alerted` vollständig, der Guard greift, und nur wirklich blockfreie Hosts
    werden geräumt."""
    for slug in healthy_slugs:
        notify_captcha.record_ok(slug)


def _recent(iso: str, today: date, days: int) -> bool:
    """True, wenn iso (YYYY-MM-DD) höchstens `days` Tage vor `today` liegt."""
    if not iso:
        return False
    try:
        return 0 <= (today - date.fromisoformat(iso)).days <= days
    except ValueError:
        return False


def _kuenftig(sitzungsdatum) -> bool:
    """Liegt die Sitzung heute oder in der Zukunft?

    Fuer VERGANGENE Sitzungen bleibt die Bedingung "mindestens ein Dokument in
    GCS" bestehen — sie schuetzt den Index vor leeren Alt-Eintraegen, die aus
    einem abgebrochenen Lauf stammen. Fuer kuenftige Termine faellt sie weg: ein
    Sitzungskalender, der Termine erst mit Unterlagen zeigt, ist kein Kalender.
    Das Frontend schreibt dann "noch keine Unterlagen".
    """
    d = (sitzungsdatum or "")[:10]
    return bool(d) and d >= date.today().isoformat()


def _alert_recency_date(doc: dict, sitzung: dict, sitzungsdatum_fallback: bool = False):
    """Datum für die Protokoll-Alarm-Recency-Prüfung.

    Das `freigabedatum` des Dokuments gewinnt immer. Fehlt es, ist der Rückgriff auf
    den Sitzungstermin NUR für Adapter erlaubt, deren Sitzungsdokumente strukturell
    nie ein Freigabedatum tragen (ALLRIS/regisafe) — sonst hätten diese beiden nie
    einen Alarm (recent_fresh bliebe leer).

    Der Fallback darf NICHT global gelten: Session setzt `freigabedatum` nur bei
    vorhandener Detail-Liste. Ein globaler Fallback würde dort Alarme auslösen, die
    es vorher nicht gab (stille Verhaltensänderung an bestehenden Kommunen)."""
    fd = (doc or {}).get("freigabedatum")
    if fd:
        return fd
    return (sitzung or {}).get("sitzungsdatum") if sitzungsdatum_fallback else None


def _leerlauf_beobachten(slug, n, stadt):
    """`leerlauf.beobachte` für einen Listing-Pass. Eine nach Fristablauf
    abgeschnittene Liste darf den Leerlauf-Wächter nicht füttern: dann wirft
    das Zeitbudget, bevor er sie sieht."""
    zeitbudget.pruefen("Listing")
    leerlauf.beobachte(slug, n, stadt)


def _kommune_budget(verstrichen: float, stundenlauf: bool):
    """Sekunden für die nächste Kommune, oder None (kein Budget: Backfill,
    Einzellauf, KOMMUNE_BUDGET_SEC=0)."""
    if not stundenlauf or KOMMUNE_BUDGET_SEC <= 0:
        return None
    budget = KOMMUNE_BUDGET_SEC
    lauf = laufzeit._budget()
    if lauf:
        budget = min(budget, lauf - verstrichen - LAUF_RESERVE_SEC)
    return max(0.0, budget)


def _run_passes(passes, failed_out=None, slug=None):
    """Führt die unabhängigen Pässe EINER Kommune (Vorlagen, Protokolle, …) je in
    einer eigenen Fehler-Domäne aus.

    Wichtig: Vorlagen- und Protokoll-Pass lagen früher im selben try -> warf der
    Vorlagen-Pass (z.B. Gate), wurde der Protokoll-Pass stumm übersprungen.
    Hier killt ein fehlgeschlagener Pass die
    Geschwister-Pässe NICHT. Der Deadman-Erfolgs-Ping (Aufrufer) darf nur feuern,
    wenn ALLE Pässe fehlerfrei liefen -> `all_ok`.

    `passes` = Liste von (label, callable); jede callable gibt (up:int, err:list)
    oder (up:int, err:list, recs:list). Rückgabe: (all_ok, up_sum, errors, records).

    `failed_out` (optional): Liste, in die die GEWORFENEN (label, callable) gehängt
    werden — Futter für den Retry-Pass am Laufende (_retry_failed). Bewusst als
    Out-Parameter statt als fünftes Rückgabe-Element: die vier Call-Sites in main()
    und die bestehenden Tests entpacken das 4-Tupel.
    """
    all_ok, up_sum, errors, records = True, 0, [], []
    budget = (_kommune_budget(time.monotonic() - _LAUF["t0"], _LAUF["stundenlauf"])
              if _LAUF["t0"] is not None else None)
    t_kommune = time.monotonic()
    with zeitbudget.kommune(budget):
        # Je Kommune, nicht je Pass: ein ausgesetzter Host bleibt es für die
        # weiteren Pässe derselben Kommune.
        portal_block.vergessen()
        for label, fn in passes:
            try:
                zeitbudget.pruefen("vor dem Pass")
                robots_txt.vergessen()
                res = fn()
                up_sum += res[0]
                errors += res[1]
                if len(res) > 2 and res[2]:
                    records += res[2]
                # Eine Sperre, die ein Pool-Pass je Fetch geschluckt hat, holt
                # der Merker des Abruf-Wächters hier ein: Zweig `ist_sperre` unten.
                portal_block.pruefen(label)
                # Dasselbe für ein robots.txt-Verbot an einem Nebenweg.
                robots_txt.pruefen(label)
                # Nach dem Pass: die Pool-Pässe fangen die Abweisung des Wächters
                # je Fetch als Einzelfehler und kehren normal zurück — mit ihren
                # bis dahin gesicherten Records, die oben schon übernommen sind.
                zeitbudget.pruefen("nach dem Pass")
            except Exception as ex:
                all_ok = False
                # Eine geschluckte Sperre hinter einem anderen Fehler zählt als
                # Sperre (kein Retry, Pause), auch wenn zugleich die Frist um ist.
                ex = portal_block.als_sperre(ex, label)
                # Ein Folgefehler nach Fristablauf („Export nicht erreichbar:
                # ZeitbudgetErreicht") ist auch das Budget. Kein Retry: er schenkte
                # dem langsamen Portal ein zweites Budget; der nächste Stundenlauf
                # ist der Retry.
                if zeitbudget.abgelaufen() and not portal_sperre.ist_sperre(ex):
                    msg = f"Zeitbudget erreicht ({budget:.0f} s)"
                    print(f"[{label}] FEHLER: {msg} — Kommune abgebrochen, kein "
                          f"Deadman-Ping, kein Retry; {len(records)} Vorlagen bis "
                          f"dahin gesichert (Auslöser: {ex!r})", flush=True)
                    errors.append((label, msg))
                    # Auch ein früher transient gescheiterter Pass geht NICHT in
                    # den Retry: der wiederholte nur ihn und pingte, obwohl der
                    # abgebrochene Pass nie fertig wurde.
                    if failed_out is not None:
                        failed_out.clear()
                    break
                print(f"[{label}] FEHLER: {ex!r}", flush=True)
                errors.append((label, repr(ex)))
                if isinstance(ex, robots_txt.RobotsVerboten):
                    # Die robots.txt verbietet den Abruf: weitere Pässe und der
                    # Retry fragten nur erneut an, was nicht erlaubt ist. Rot
                    # bleibt die Kommune über den ausbleibenden Deadman-Ping.
                    if failed_out is not None:
                        failed_out.clear()
                    break
                if portal_sperre.ist_sperre(ex):
                    # Das Portal sperrt uns: jeder weitere Pass und der Retry
                    # wären nur neue Anfragen, die die Sperre verlängern können.
                    if failed_out is not None:
                        failed_out.clear()
                    if slug and not DRY_RUN:
                        portal_sperre.vermerken(_LAUF["s3"], slug, str(ex))
                    break
                if failed_out is not None:
                    failed_out.append((label, fn))
    if budget is not None and passes:
        print(f"[{passes[0][0]}] Kommune fertig in {time.monotonic() - t_kommune:.0f} s "
              f"(Budget {budget:.0f} s)", flush=True)
    return all_ok, up_sum, errors, records


def _oparl_retry_passes(cfg, s3, conn, start, proto_start):
    """Retry-Pässe einer OParl-Kommune, deren org-map-Abruf gescheitert ist.

    Der org-map-Abruf hängt VOR beiden Pässen (die Body-Endpoints unterscheiden sich
    je Host); wirft er, übersprang main() die Kommune komplett — derselbe transiente
    Netzfehler, dieselbe Fehlalarm-Folge. Hier wird die org-map beim Retry EINMAL
    neu geholt (Box-Cache) und an beide Pässe gereicht. Scheitert sie erneut, werfen
    beide Pässe -> kein Erfolgs-Ping, wie es sein soll."""
    box = {}

    def _om():
        if "v" not in box:
            box["v"] = OP.org_name_map(make_session(), cfg=cfg)
        return box["v"]

    return [
        (cfg["stadt"], lambda: oparl_incremental(cfg, s3, conn, start, _om())),
        (cfg["stadt"], lambda: oparl_protokolle_incremental(cfg, s3, conn, proto_start, _om())),
    ]


def _kommune_done(ok, slug, failed, healthy_slugs, retry_queue):
    """Abschluss einer Kommune: entweder Deadman-Ping (alle Pässe sauber) oder die
    gescheiterten Pässe für den zweiten Anlauf am Laufende vormerken."""
    if ok:
        _kommune_ok(slug, healthy_slugs)
    elif failed:
        # Ohne gescheiterte Pässe (Zeitbudget) KEIN Eintrag: ein Retry mit null
        # Pässen liefe „erfolgreich" durch und pingte die Kommune.
        retry_queue.append((slug, failed))


def _retry_failed(queue, healthy_slugs, delay=None, elapsed=0.0):
    """Zweiter Anlauf für die Kommunen aus `queue` = [(slug, [(label, fn), …]), …].

    Warum überhaupt: Die Pass-Fehler sind fast durchweg transient (Read-Timeout,
    SSL-Reset, ein ausgesetzter Host nach 5xx); Sperren (Gate, 429, wiederholte
    403) kommen gar nicht erst hierher — der nächste stündliche
    Lauf heilt sie stumm. Nur im LETZTEN Lauf des Tages (18 Uhr, Scheduler 0 8-18)
    gibt es kein 'nächstes Mal' mehr: die 6h-Grace des Deadman läuft in die
    Nachtlücke, der Check kippt um Mitternacht und mailt einen Fehlalarm für eine
    Kommune, die längst wieder gesund ist.
    Ein zweiter Versuch im selben Lauf schließt genau diese Lücke.

    Wiederholt werden NUR die gescheiterten Pässe, nicht die gesunden Geschwister
    derselben Kommune — kein doppelter Traffic auf ohnehin funktionierende Quellen.
    Gepingt wird nur, wenn diesmal ALLE Pässe der Kommune durchlaufen (all_ok);
    der Deadman bleibt damit so streng wie zuvor.

    Rückgabe: (up_sum, records) des Retrys — der Ertrag muss noch in den
    explorer.json-Merge, deshalb läuft der Retry VOR s3index.merge_new.
    """
    if not queue:
        return 0, []
    if elapsed > RETRY_MAX_RUNTIME_SEC:
        print(f"\n[Retry] Lauf dauert bereits {elapsed:.0f}s (> {RETRY_MAX_RUNTIME_SEC:.0f}s) — "
              f"kein Retry, damit der Job nicht ins Task-Timeout läuft.", flush=True)
        return 0, []
    if len(queue) > RETRY_MAX_CITIES:
        print(f"\n[Retry] {len(queue)} Kommunen gescheitert (> {RETRY_MAX_CITIES}) — "
              f"das ist ein Ausfall, kein Aussetzer: kein Retry, Deadman soll alarmieren.",
              flush=True)
        return 0, []

    wait = RETRY_DELAY_SEC if delay is None else delay
    print(f"\n[Retry] zweiter Anlauf für {len(queue)} Kommune(n): "
          f"{', '.join(slug for slug, _ in queue)} (in {wait:.0f}s)", flush=True)
    if wait:
        time.sleep(wait)

    up_sum, records = 0, []
    for slug, passes in queue:
        # Fehler des Retrys NICHT erneut in total_err: derselbe Defekt würde sonst
        # doppelt im Lauf-Protokoll stehen. Der Erst-Fehler bleibt sichtbar.
        ok, up, _errs, recs = _run_passes(passes, slug=slug)
        up_sum += up
        records += recs
        print(f"[Retry] {slug}: {'erfolgreich' if ok else 'erneut gescheitert'}", flush=True)
        if ok:
            _kommune_ok(slug, healthy_slugs)
    return up_sum, records

_TL = threading.local()


def _open_db():
    return store.connect() if os.path.exists(store.DB_PATH) else None


def _meta_json(s3, slug, id_, record):
    body = {"id": id_, **{k: record.get(k) for k in store.COLUMNS if k != "id"},
            "dokumente": record.get("dokumente", []),
            "beratungen": record.get("beratungen", [])}
    s3util.put_bytes(s3, s3util.meta_key(slug, f"{record['source_id']}.json"),
                     json.dumps(body, ensure_ascii=False, indent=2).encode("utf-8"),
                     content_type="application/json")


def _persist_relations(conn, rid, slug, res):
    """Schreibt Dokumente (Vorlage + Anlagen) und Beratungsfolge einer Vorlage in die DB."""
    if not conn:
        return
    if res.get("dokumente"):
        store.replace_dokumente(conn, rid, slug, res["dokumente"])
    if res.get("beratungen"):
        store.replace_beratungen(conn, rid, slug, res["beratungen"])


# ---------------------------------------------------------------------------
# OParl-Kommunen (offizielle API, EIN Adapter je Host)
# ---------------------------------------------------------------------------
def oparl_incremental(cfg, s3, conn, start, orgmap=None):
    """Vorlagen (papers) einer OParl-Kommune ab `start` -> Original-PDFs nach GCS.

    slug/stadt kommen aus `cfg` (OP.CITIES-Eintrag); alle OP-Aufrufe reichen cfg
    durch. Identitätskompatibel zu einem ALLRIS-Vorgänger (source_id=VOLFDNR,
    GCS-Key aus der Vorlagennummer) -> bereits geladene Vorlagen dedupen weiter.
    Papers ohne `urheber`-Schlüssel -> leere Liste ist ok."""
    slug, stadt = cfg["slug"], cfg["stadt"]
    session = make_session()
    orgmap = orgmap if orgmap is not None else OP.org_name_map(session, cfg=cfg)
    # Sitzungstermin UND Ergebnis der Beratungsfolge: OParl nennt beides am
    # Beratungsschritt nicht, sie stehen an der Sitzung bzw. an deren
    # Tagesordnungspunkt (s. adapter_oparl.termin_map/ergebnis_map). Das Fenster
    # reicht bewusst weiter zurück als das Vorlagen-Fenster — eine frische
    # Vorlage nennt auch schon gelaufene Stationen. Scheitert der Abruf, bleiben
    # beide leer; nachgetragen wird ohnehin nachts (beratungstermine.py).
    # EIN Abruf, ZWEI Karten: Termin und Ergebnis stehen in derselben Antwort
    # (`agendaItem` ist im Meeting-JSON eingebettet). Ein zweiter Abruf für das
    # Ergebnis wäre verschenkt.
    try:
        rohe = OP.rohe_meetings_since(session, start - timedelta(days=TERMIN_RUECKBLICK_DAYS),
                                      cfg=cfg)
        termine, ergebnisse = OP.termin_map(rohe), OP.ergebnis_map(rohe, cfg=cfg)
    except Exception as ex:                                      # noqa: BLE001
        print(f"[{stadt}/OParl] Meeting-Karten nicht ladbar: {ex!r}", flush=True)
        termine, ergebnisse = {}, {}
    records = [r for r in OP.list_papers_since(session, start, orgmap, cfg=cfg,
                                               termine=termine, ergebnisse=ergebnisse)
               if r.get("vorlagennummer")]

    def key_of(r):
        return s3util.doc_key(slug, sanitize(r["vorlagennummer"]), 0, "vorlage")

    _leerlauf_beobachten(slug, len(records), stadt)
    missing = [r for r in records if not s3util.object_exists(s3, key_of(r))]
    print(f"[{stadt}/OParl] Papers ab {start}: {len(records)} Vorlagen, {len(missing)} neu", flush=True)
    for r in missing:
        print(f"   NEU {stadt}: {r['vorlagennummer']} | {r['freigabedatum']} | {(r['betreff'] or '')[:55]}", flush=True)
    if DRY_RUN or not missing:
        return 0, [], []
    if conn:
        store.upsert_meta(conn, records)
        # Autorschaft (eingebracht): Urheber-Org + Titel-Parsing je Vorlage.
        for r in records:
            store.replace_vorlage_urheber(conn, store.make_id(slug, r["source_id"]),
                                          slug, r.get("urheber", []))
        conn.commit()

    uploaded, errors, new_records = 0, [], []

    def work(r):
        sess = getattr(_TL, "s", None) or make_session(); _TL.s = sess
        cli = getattr(_TL, "c", None) or s3util.get_client(); _TL.c = cli
        return r, OP.harvest_paper(sess, cli, r, cfg=cfg)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for fut in as_completed([ex.submit(work, r) for r in missing]):
            r, res = fut.result()
            if not res["ok"]:
                errors.append((r["vorlagennummer"], res["error"])); continue
            if res.get("skipped"):
                continue
            uploaded += 1
            rid = store.make_id(slug, r["source_id"])
            merged = {**r, **{k: res[k] for k in ("pdf_dateiname", "pdf_url", "pdf_doc_id",
                                                  "dokument_label", "s3_key", "s3_url")},
                      "dokumente": res.get("dokumente", []), "beratungen": res.get("beratungen", [])}
            _meta_json(s3, slug, rid, merged)
            new_records.append(merged)
            if conn:
                store.update_pdf(conn, rid, res)
                _persist_relations(conn, rid, slug, res)
                conn.commit()
    return uploaded, errors, new_records


def oparl_protokolle_incremental(cfg, s3, conn, start, orgmap=None):
    """Protokolle/Einladungen ab `start` via OParl-meetings (nativ typisiert).

    resultsProtocol/verbatimProtocol -> Protokoll, invitation -> Einladung. Idempotent
    über GCS; Zwei-Stufen-Alarm bei frisch geladenem Protokoll/BÜ einer jüngeren
    Sitzung (OParl-Files tragen kein Freigabedatum -> Recency über den Sitzungstermin).

    Pending-Worklist: Protokolle erscheinen oft Monate nach der Sitzung, dann liegt
    der Meeting-Termin außerhalb des list_meetings_since-Fensters. Sitzungen ohne
    Protokoll landen daher in einer je Kommune persistierten Worklist und werden je
    Lauf gezielt per SILFDNR nachgepollt, bis das Protokoll erscheint (resolve) oder
    die Sitzung nach 120 Tagen veraltet (expire). Worklist läuft pro slug -> jede
    OParl-Kommune hat ihre eigene."""
    slug, stadt = cfg["slug"], cfg["stadt"]
    session = make_session()
    orgmap = orgmap if orgmap is not None else OP.org_name_map(session, cfg=cfg)
    sitzungen = OP.list_meetings_since(session, start, orgmap, cfg=cfg)
    today = _TODAY.isoformat()

    # Bekannte, noch offene Sitzungen außerhalb des Fensters gezielt nachladen.
    state = {} if DRY_RUN else pending_protocols.load(s3, slug)
    window_ids = {s["source_id"] for s in sitzungen}
    if not DRY_RUN:
        for key in pending_protocols.due(state, today):
            if key in window_ids:
                continue                                   # kommt ohnehin aus dem Fenster
            extra = OP.get_meeting(session, key, orgmap, cfg=cfg)
            if extra:
                sitzungen.append(extra)

    n_docs = sum(len(s["dokumente"]) for s in sitzungen)
    print(f"[{stadt}/OParl] Meetings ab {start}: {len(sitzungen)} Sitzungen "
          f"(inkl. {len(sitzungen) - len(window_ids)} nachgepollt), {n_docs} Dokumente", flush=True)

    def _upsert_sitzung(s):
        if conn:
            store.upsert_sitzung(conn, {"slug": slug, "stadt": stadt, "quelle": OP.QUELLE,
                                        **{k: s[k] for k in ("source_id", "gremium", "sitzungsdatum",
                                                             "oeffentlich", "kommune", "detail_url")}})

    harvested, errors, sitz_records = 0, [], []
    for s in sitzungen:
        _upsert_sitzung(s)
        sid = store.make_id(slug, s["source_id"])
        new_found, docs_ok = set(), []
        for doc in s["dokumente"]:
            if DRY_RUN:
                new_found.add(doc["doktyp"])
                print(f"   NEU? {stadt} [{doc['doktyp']}] {(s['gremium'] or '')[:40]} {s['sitzungsdatum']}", flush=True)
                continue
            # A.fetch_sitzungsdokument nutzt nur cfg['slug'] (absolute pdf_url) -> cfg direkt reichen.
            res = A.fetch_sitzungsdokument(session, s3, cfg, s, doc)
            if not res["ok"]:
                errors.append((f"{s['source_id']}/{doc['quelle_doc_id']}", res["error"])); continue
            docs_ok.append(res)  # in GCS vorhanden (frisch oder skipped) -> in den Sitzungs-Index
            new_found.add(doc["doktyp"])
            if not res["skipped"]:
                harvested += 1
            if conn:
                store.upsert_sitzungsdokument(conn, sid, slug, res)
        if conn:
            conn.commit()
        if DRY_RUN:
            continue
        if docs_ok or _kuenftig(s.get("sitzungsdatum")):
            sitz_records.append({"slug": slug, "stadt": stadt,
                                 **{k: s.get(k) for k in ("source_id", "gremium",
                                    "sitzungsdatum", "oeffentlich", "kommune", "detail_url")},
                                 "dokumente": docs_ok})
        # Alarm-Anker: der Fund-Übergang auf einer bereits verfolgten Sitzung ggü.
        # dem persistierten Worklist-Stand (OParl-Files tragen kein Freigabedatum ->
        # Sitzungstermin-Recency verpasste die Spät-Protokolle). Erstsichtung alarmiert
        # nie (backfill- und re-alarm-sicher); ALERT_SUPPRESS schaltet hart ab.
        due = pending_protocols.alerts_due(
            state, s, new_found,
            suppress=ALERT_SUPPRESS, alarm_doktypen=notify_protocol.ALARM_DOKTYPEN)
        if due:
            _fire_stage_alerts(s, new_found - due, new_found, _TODAY)
        # Worklist: Protokoll da -> resolve; sonst (weiter) pending + heute geprüft.
        # WICHTIG nach alerts_due (reconcile mutiert den persistierten found-Stand).
        pending_protocols.reconcile(state, {**s, "slug": slug}, new_found, today)

    if not DRY_RUN:
        # Sitzungs-Index (Gremium/Datum-Anreicherung für Volltext + Frontend) mitpflegen.
        if sitz_records:
            s3sitz.merge_new(s3, sitz_records)
        expired = pending_protocols.expire(state, today)
        if expired:
            print(f"[{stadt}/OParl] Worklist: {len(expired)} Sitzung(en) ohne Protokoll "
                  f"nach 120 Tagen verworfen", flush=True)
        pending_protocols.save(s3, slug, state)
    print(f"[{stadt}/OParl] Protokolle: {harvested} neu nach GCS, {len(errors)} Fehler, "
          f"{len(state)} offen in Worklist", flush=True)
    for k, e in errors[:10]:
        print(f"   FEHLER {k}: {e}", flush=True)
    return harvested, errors


# ---------------------------------------------------------------------------
# Session-Kommunen (Melle / Bersenbrück / Georgsmarienhütte)
# ---------------------------------------------------------------------------
def session_incremental(cfg, s3, conn, start):
    session = make_session()
    records = A.list_vorlagen(session, cfg, start)
    _fail_if_gate_blocked(session, cfg["stadt"])
    rows = list(records.values())

    def key_of(r):
        return s3util.doc_key(cfg["slug"], r["source_id"], 0, "vorlage")

    _leerlauf_beobachten(cfg["slug"], len(rows), cfg["stadt"])
    missing = [r for r in rows if not s3util.object_exists(s3, key_of(r))]
    print(f"[{cfg['stadt']}] Fenster ab {start} (smcadat={A.jdn(start)}): "
          f"{len(rows)} Vorlagen, {len(missing)} neu", flush=True)
    for r in missing:
        print(f"   NEU {cfg['stadt']}: kvonr={r['source_id']} | {r['freigabedatum']} | {r['betreff'][:55]}", flush=True)
    if DRY_RUN or not missing:
        return 0, [], []
    if conn:
        store.upsert_meta(conn, records.values())

    uploaded, errors, new_records = 0, [], []

    def work(r):
        sess = getattr(_TL, "s", None) or make_session(); _TL.s = sess
        cli = getattr(_TL, "c", None) or s3util.get_client(); _TL.c = cli
        return r, A.fetch(sess, cli, cfg, r["source_id"], r["detail_url"],
                          r.get("_art_raw", ""), fetch_meta=False)

    with ThreadPoolExecutor(max_workers=WORKERS) as ex:
        for fut in as_completed([ex.submit(work, r) for r in missing]):
            r, res = fut.result()
            if not res["ok"]:
                errors.append((r["source_id"], res["error"])); continue
            if res["skipped"]:
                continue
            uploaded += 1
            rid = store.make_id(cfg["slug"], r["source_id"])
            merged = {**r, "vorlagennummer": res.get("vorlagennummer") or r.get("vorlagennummer"),
                      **{k: res[k] for k in ("pdf_dateiname", "pdf_url", "pdf_doc_id",
                                             "dokument_label", "s3_key", "s3_url")},
                      "dokumente": res.get("dokumente", []), "beratungen": res.get("beratungen", [])}
            _meta_json(s3, cfg["slug"], rid, merged)
            new_records.append(merged)
            if conn:
                conn.execute("UPDATE vorlagen SET vorlagennummer=? WHERE id=?",
                             (merged["vorlagennummer"], rid))
                store.update_pdf(conn, rid, res)
                _persist_relations(conn, rid, cfg["slug"], res)
                conn.commit()
    return uploaded, errors, new_records


# ---------------------------------------------------------------------------
# Session-Sitzungsdokumente: Protokolle / Beschlussübersichten / Tagesordnungen
# ---------------------------------------------------------------------------
def _fire_stage_alerts(sitzung, prev_found, new_found, today):
    """Zwei-Stufen-Alarm für eine Sitzung (nur für kürzlich freigegebene Docs).

    Feuert je neu abgeschlossener Stufe (beschluss/protokoll) eine Mail. Der
    Dedup ist zustandslos: `prev_found` = schon in GCS liegende Doktypen (skipped),
    `new_found` = inkl. der jetzt frisch geladenen -> decide_alerts liefert genau
    die neu fälligen Stufen.

    ALERT_SUPPRESS greift HIER (Chokepoint aller Pfade), damit auch der
    Session-/ALLRIS-/regisafe-Pfad abgedeckt ist — die alerts_due-Prüfung
    im OParl-Pfad allein ließ diese Pfade weitermailen."""
    if ALERT_SUPPRESS:
        return
    stages = notify_protocol.decide_alerts(prev_found, new_found)
    for stufe in stages:
        if DRY_RUN:
            print(f"   ALARM[{stufe}] {sitzung.get('gremium')} {sitzung.get('sitzungsdatum')}", flush=True)
        else:
            notify_protocol.alert_protocol(stufe, sitzung)


def session_protokolle_incremental(cfg, s3, conn, start, adapter=A):
    """Erfasst Protokolle/BÜ/Tagesordnungen einer Kommune ab `start`.

    Session (do0040) ist nach Freigabedatum sortiert -> spät veröffentlichte
    Protokolle tauchen am Release-Tag im Fenster wieder auf. Zustandsloses
    Nachziehen, idempotent über die GCS-Objekt-Existenz. `adapter` ist das
    RIS-Modul (A=Session, AL=ALLRIS classic, RG=regisafe, GI, AN).

    Der Adapter deklariert über `SITZUNGSDOK_HAT_FREIGABEDATUM` (Default True), ob
    seine Sitzungsdokumente ein Freigabedatum tragen können; nur wenn nicht, darf die
    Alarm-Recency auf den Sitzungstermin zurückfallen (s. _alert_recency_date)."""
    sitzungsdatum_fallback = not getattr(adapter, "SITZUNGSDOK_HAT_FREIGABEDATUM", True)
    session = make_session()
    sitzungen = adapter.list_sitzungsdokumente(session, cfg, start)
    _fail_if_gate_blocked(session, cfg["stadt"])
    n_docs = sum(len(s["dokumente"]) for s in sitzungen)
    print(f"[{cfg['stadt']}] Sitzungsdokumente ab {start}: {len(sitzungen)} Sitzungen, "
          f"{n_docs} relevante Dokumente", flush=True)

    harvested, errors, sitz_records = 0, [], []
    for s in sitzungen:
        if conn:
            store.upsert_sitzung(conn, {
                "slug": cfg["slug"], "stadt": cfg["stadt"], "quelle": adapter.QUELLE,
                "source_id": s["source_id"], "gremium": s["gremium"],
                "sitzungsdatum": s["sitzungsdatum"], "oeffentlich": s["oeffentlich"],
                "kommune": s.get("kommune"), "detail_url": s.get("detail_url")})
        sid = store.make_id(cfg["slug"], s["source_id"])
        prev_found, new_found, docs_ok = set(), set(), []
        for doc in s["dokumente"]:
            if DRY_RUN:
                new_found.add(doc["doktyp"])
                print(f"   NEU? {cfg['stadt']} [{doc['doktyp']}] {s['gremium']} "
                      f"{s['sitzungsdatum']} freigabe={doc.get('freigabedatum')}", flush=True)
                continue
            res = adapter.fetch_sitzungsdokument(session, s3, cfg, s, doc)
            if not res["ok"]:
                errors.append((f"{s['source_id']}/{doc['quelle_doc_id']}", res["error"]))
                continue
            docs_ok.append(res)  # in GCS vorhanden (frisch oder skipped) -> in den Sitzungs-Index
            new_found.add(doc["doktyp"])
            if res["skipped"]:
                prev_found.add(doc["doktyp"])          # lag schon in GCS
            else:
                harvested += 1
            if conn:
                store.upsert_sitzungsdokument(conn, sid, cfg["slug"], res)
        if conn:
            conn.commit()
        if not DRY_RUN and (docs_ok or _kuenftig(s.get("sitzungsdatum"))):
            rec = {
                "slug": cfg["slug"], "stadt": cfg["stadt"], "kommune": s.get("kommune"),
                "source_id": s["source_id"], "gremium": s["gremium"],
                "sitzungsdatum": s["sitzungsdatum"], "oeffentlich": s["oeffentlich"],
                "detail_url": s.get("detail_url"), "dokumente": docs_ok}
            # Nur eine markierte Quelle (`uhrzeit_quelle`) bringt Uhrzeit und
            # Ort mit; ob die Zeit in den Index darf, entscheidet s3sitzungen.
            if s.get("uhrzeit_quelle"):
                rec.update({k: s.get(k) for k in ("uhrzeit", "ort", "uhrzeit_quelle")})
            sitz_records.append(rec)
        # Alarm nur, wenn ein FRISCH geladenes Dokument kürzlich freigegeben wurde.
        # Recency = freigabedatum; ersatzweise der Sitzungstermin, aber nur bei
        # Adaptern, die strukturell kein Freigabedatum liefern -> s. _alert_recency_date.
        recent_fresh = {d["doktyp"] for d in s["dokumente"]
                        if d["doktyp"] in (new_found - prev_found)
                        and _recent(_alert_recency_date(d, s, sitzungsdatum_fallback),
                                    _TODAY, ALERT_MAX_AGE_DAYS)}
        if recent_fresh and not DRY_RUN:
            _fire_stage_alerts(s, prev_found, prev_found | recent_fresh, _TODAY)
    # Sitzungs-Index (Gremium/Datum-Anreicherung für Volltext + Frontend) mitpflegen.
    if not DRY_RUN and sitz_records:
        s3sitz.merge_new(s3, sitz_records)
    print(f"[{cfg['stadt']}] Sitzungsdokumente: {harvested} neu nach GCS, {len(errors)} Fehler", flush=True)
    for k, e in errors[:10]:
        print(f"   FEHLER {k}: {e}", flush=True)
    return harvested, errors


# ---------------------------------------------------------------------------
# HTML-RIS-Kommunen mit eigenem Adapter (ALLRIS classic = LKOS, regisafe)
# ---------------------------------------------------------------------------
def html_vorlagen_incremental(cfg, s3, conn, start, adapter):
    """Generischer Vorlagen-Pass für die HTML-RIS-Adapter (AL=ALLRIS, RG=regisafe).

    Struktur: list_vorlagen -> doc_key-Dedup -> ThreadPool
    fetch -> _meta_json + s3index-Records). Besonderheit: das Listing dieser Adapter
    trägt für vorlagenart/dienststelle/vorlagennummer nur Platzhalter; die echten
    Werte entstehen erst im fetch (ALLRIS vo020: #voart/#voamt/#vonr). Wir ziehen
    daher aus `res` nach, BEVOR _meta_json/s3index den Record bekommen — analog zu
    session_incremental, das `vorlagennummer` aus res nachzieht.

    Ist-Datenlage der Adapter: beide liefern in res die nachgezogene
    `vorlagennummer`; adapter_allris.fetch reicht zusätzlich vorlagenart/_art_raw/
    dienststelle/betreff aus vo020_r durch. adapter_regisafe kennt die Vorlagenart
    schon im Listing. Das res.get()-Nachziehen greift für beide gleich."""
    session = make_session()
    records = adapter.list_vorlagen(session, cfg, start)
    _fail_if_gate_blocked(session, cfg["stadt"])          # Konvention (AL/RG haben kein Gate)
    rows = list(records.values())

    def key_of(r):
        return s3util.doc_key(cfg["slug"], r["source_id"], 0, "vorlage")

    _leerlauf_beobachten(cfg["slug"], len(rows), cfg["stadt"])
    missing = [r for r in rows if not s3util.object_exists(s3, key_of(r))]
    print(f"[{cfg['stadt']}] Fenster ab {start}: {len(rows)} Vorlagen, {len(missing)} neu", flush=True)
    for r in missing:
        print(f"   NEU {cfg['stadt']}: {r.get('vorlagennummer')} | {r['freigabedatum']} | {(r['betreff'] or '')[:55]}", flush=True)
    if DRY_RUN or not missing:
        return 0, [], []
    if conn:
        store.upsert_meta(conn, records.values())

    uploaded, errors, new_records = 0, [], []

    def work(r):
        sess = getattr(_TL, "s", None) or make_session(); _TL.s = sess
        cli = getattr(_TL, "c", None) or s3util.get_client(); _TL.c = cli
        return r, adapter.fetch(sess, cli, cfg, r)

    # Kleine Quellen/robots-sensibel -> Parallelität am Adapter deckeln (AL/RG.WORKERS).
    with ThreadPoolExecutor(max_workers=min(WORKERS, adapter.WORKERS)) as ex:
        for fut in as_completed([ex.submit(work, r) for r in missing]):
            r, res = fut.result()
            if not res["ok"]:
                errors.append((r["source_id"], res["error"])); continue
            if res["skipped"]:
                continue
            uploaded += 1
            rid = store.make_id(cfg["slug"], r["source_id"])
            # echte Werte aus dem Detail (fetch) nachziehen, sonst Listing-Fallback
            merged = {**r,
                      "vorlagennummer": res.get("vorlagennummer") or r.get("vorlagennummer"),
                      "vorlagenart": res.get("vorlagenart") or r.get("vorlagenart"),
                      "dienststelle": res.get("dienststelle") or r.get("dienststelle"),
                      "betreff": res.get("betreff") or r.get("betreff"),
                      # Die Kommune kann erst das Detail wissen: bei more! rubin
                      # steht sie an der Körperschaft des beratenden Gremiums,
                      # nicht in der Trefferliste. AL/RG setzen sie im fetch nicht
                      # -> `or` behält dort den Listing-Wert unverändert.
                      "kommune": res.get("kommune") or r.get("kommune"),
                      "_art_raw": res.get("_art_raw") or r.get("_art_raw"),
                      **{k: res[k] for k in ("pdf_dateiname", "pdf_url", "pdf_doc_id",
                                             "dokument_label", "s3_key", "s3_url")},
                      "dokumente": res.get("dokumente", []), "beratungen": res.get("beratungen", [])}
            _meta_json(s3, cfg["slug"], rid, merged)
            new_records.append(merged)
            if conn:
                conn.execute("UPDATE vorlagen SET vorlagennummer=?, vorlagenart=?, dienststelle=? WHERE id=?",
                             (merged["vorlagennummer"], merged["vorlagenart"], merged["dienststelle"], rid))
                store.update_pdf(conn, rid, res)
                _persist_relations(conn, rid, cfg["slug"], res)
                conn.commit()
    return uploaded, errors, new_records


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main(argv=None):
    global DRY_RUN
    args = parse_args(argv)
    DRY_RUN = args.dry_run
    if args.gruppe and not args.slugs:
        print(f"[Gruppe {args.gruppe}] keine eingetragene Kommune, nichts zu tun", flush=True)
        return 0
    # Registry-Filter: leere slugs (nur mit --alle) -> alle Kommunen. Unbekannter Slug -> SystemExit.
    selected_slugs = {c["slug"] for c in select_cities(_REGISTRIES, args.slugs)}
    filtered = bool(args.slugs)
    plan = lauf_plan(args)
    lauf, stundenlauf = plan["lauf"], plan["stundenlauf"]
    if args.gruppe:
        auswahl = f" [GRUPPE {args.gruppe}: {len(selected_slugs)} Kommunen]"
    elif filtered:
        auswahl = f" [FILTER: {', '.join(sorted(selected_slugs))}]"
    else:
        auswahl = ""
    print(f"[{datetime.now().isoformat(timespec='seconds')}] Inkrementeller Check "
          f"(heute={_TODAY}, Berlin, lookback={LOOKBACK_DAYS}d)"
          f"{' [DRY-RUN]' if DRY_RUN else ''}{auswahl}", flush=True)
    t0 = time.monotonic()   # Laufzeit-Budget für den Retry-Pass (s. _retry_failed)
    _LAUF.update(stundenlauf=stundenlauf, t0=t0)   # Zeitbudget je Kommune
    s3 = s3util.get_client()
    # Portal-Sperre: ein pausierter Slug wird gar nicht erst angefragt, sonst
    # verlängert der Stundenlauf die Sperre selbst.
    # Kein Ping: sein Slug-Deadman bleibt rot, das ist das Signal.
    sperr_stand = portal_sperre.laden(s3)
    _LAUF.update(s3=s3, sperren=set(sperr_stand))
    alle_slugs = set(selected_slugs)
    for slug in sorted(selected_slugs):
        if portal_sperre.pausiert(sperr_stand, slug):
            e = sperr_stand[slug]
            print(f"[{slug}] pausiert: Portal sperrt seit {e.get('seit')}, "
                  f"nächste Probe nach {portal_sperre.pause_stunden(e):.0f} h ab "
                  f"{e.get('letzte_probe')}", flush=True)
            selected_slugs.discard(slug)
    conn = _open_db()
    start = _TODAY - timedelta(days=LOOKBACK_DAYS)
    proto_start = _TODAY - timedelta(days=PROTO_LOOKBACK_DAYS)

    total_new, total_err, new_records = 0, [], []
    healthy_slugs = []   # gesunde Kommune-Slugs für den aufgeschobenen Captcha-Reset
    retry_queue = []     # (slug, gescheiterte Pässe) für den zweiten Anlauf am Laufende
    # Deadman-Switch (healthchecks.io): pro Kommune ein Erfolgs-Ping, wenn ihr
    # Lauf ohne Exception durchlief. Bleibt der Ping 6 Laeufe (=6h) in Folge aus,
    # alarmiert healthchecks.io per Mail. KEIN Ping im except-Zweig -> ein
    # einzelner Fehlschlag alarmiert nicht sofort (s. healthcheck.py).
    # Vorlagen- und Protokoll-Pass jeder Kommune laufen als GETRENNTE Fehler-
    # Domänen (_run_passes): ein WAF-Block im Vorlagen-Pass darf den Protokoll-Pass
    # nicht mehr mit-überspringen. Der Deadman-Erfolgs-Ping feuert nur, wenn ALLE
    # Pässe der Kommune fehlerfrei liefen (all_ok).
    # OParl-Kommunen: je Host eigene org-map (die Body-
    # Endpoints unterscheiden sich), eigene Fehler-Domäne, eigener Erfolgs-Ping.
    for cfg in OP.CITIES.values():
        if cfg["slug"] not in selected_slugs:
            continue
        try:
            portal_block.vergessen()
            orgmap = OP.org_name_map(make_session(), cfg=cfg)  # je Kommune, an beide Pässe reichen
        except Exception as ex:
            ex = portal_block.als_sperre(ex, cfg["stadt"])
            print(f"[{cfg['stadt']}] FEHLER: {ex!r}", flush=True)
            total_err.append((cfg["stadt"], repr(ex)))
            if portal_sperre.ist_sperre(ex):
                # Kein Retry an ein Portal, das uns sperrt.
                if not DRY_RUN:
                    portal_sperre.vermerken(s3, cfg["slug"], str(ex))
                continue
            retry_queue.append((cfg["slug"],
                                _oparl_retry_passes(cfg, s3, conn, start, proto_start)))
            continue
        failed = []
        ok, up, errs, recs = _run_passes([
            (cfg["stadt"], lambda cfg=cfg, om=orgmap: oparl_incremental(cfg, s3, conn, start, om)),
            (cfg["stadt"], lambda cfg=cfg, om=orgmap: oparl_protokolle_incremental(cfg, s3, conn, proto_start, om)),
        ], failed_out=failed, slug=cfg["slug"])
        total_new += up; total_err += errs; new_records += recs
        _kommune_done(ok, cfg["slug"], failed, healthy_slugs, retry_queue)

    for cfg in A.CITIES.values():
        if cfg["slug"] not in selected_slugs:
            continue
        failed = []
        ok, up, errs, recs = _run_passes([
            (cfg["stadt"], lambda cfg=cfg: session_incremental(cfg, s3, conn, start)),
            # Protokolle/Beschlussübersichten/Tagesordnungen derselben Kommune
            # (breiteres Fenster, da Protokolle Wochen später kommen).
            (cfg["stadt"], lambda cfg=cfg: session_protokolle_incremental(cfg, s3, conn, proto_start)),
        ], failed_out=failed, slug=cfg["slug"])
        total_new += up; total_err += errs; new_records += recs
        _kommune_done(ok, cfg["slug"], failed, healthy_slugs, retry_queue)

    # ALLRIS classic (Landkreis Osnabrück) und regisafe: eigener
    # Adapter, aber generischer Vorlagen- (html_vorlagen_incremental) und Protokoll-
    # Pass (session_protokolle_incremental). Protokoll-Fenster wie Session (60d).
    for adapter in (AL, RG, GI, AN):
        for cfg in adapter.CITIES.values():
            if cfg["slug"] not in selected_slugs:
                continue
            failed = []
            ok, up, errs, recs = _run_passes([
                (cfg["stadt"], lambda cfg=cfg, ad=adapter: html_vorlagen_incremental(cfg, s3, conn, start, ad)),
                (cfg["stadt"], lambda cfg=cfg, ad=adapter: session_protokolle_incremental(
                    cfg, s3, conn, proto_start, adapter=ad)),
            ], failed_out=failed, slug=cfg["slug"])
            total_new += up; total_err += errs; new_records += recs
            _kommune_done(ok, cfg["slug"], failed, healthy_slugs, retry_queue)

    # Zweiter Anlauf für die an transienten Netzfehlern gescheiterten Kommunen.
    # Muss VOR dem Captcha-Reset (healthy_slugs wächst hier noch) und VOR dem
    # explorer.json-Merge laufen (der Retry-Ertrag gehört in den Index).
    retry_new, retry_recs = _retry_failed(retry_queue, healthy_slugs,
                                          elapsed=time.monotonic() - t0)
    total_new += retry_new; new_records += retry_recs

    # Captcha-Grace-Streaks der gesunden Kommunen JETZT zurücksetzen — aufgeschoben
    # ans Laufende, damit alle Alarme dieses Laufs den record_ok-Guard gesetzt haben
    # (geteilte Hosts, s. _reset_captcha_streaks).
    _reset_captcha_streaks(healthy_slugs)

    # Leerlauf-Wächter: schlägt an, wenn das Vorlagen-Listing einer Kommune über
    # Monate leer bleibt (still umgebautes RIS -> 0 Zeilen, HTTP 200, keine
    # Exception, Deadman grün). Schwelle je Kommune aus ihrer eigenen Historie,
    # bewusst großzügig — die Sommerpause darf nie mailen (s. leerlauf.py).
    # Er wacht nur, wirft nie und rührt den Deadman nicht an.
    #
    # Ping-Wächter: `hc.ping_success` überspringt ohne HC_PING_*-Var wortlos.
    # Fehlt sie am Job, sieht ein Pass hier überwacht aus und ist es nicht —
    # genau so blieb `beschluss_status` wochenlang unbemerkt ohne Deadman
    # (docs/alarme.md). Geprüft wird, was dieser Lauf wirklich pingen wird:
    # die eigenen Pässe plus je eine Kommune aus der Auswahl.
    if not DRY_RUN:
        if stundenlauf:
            leerlauf.melden_gesammelte(s3)
        # Nur die Kommunen-Slugs: die fünf PASS_PINGS hängen seit dem
        # 16.09.2026 am Nachlauf-Job und müssen in DESSEN Umgebung stehen.
        # Stünden sie hier, meldete dieser Job fünf Lücken, die ihn nichts
        # angehen — und der Nachlauf-Job schwiege über seine eigenen.
        if stundenlauf:
            pingwache.melden(namen=sorted(alle_slugs), s3=s3, bereich=lauf)

    print(f"\nFertig: {total_new} neu nach S3, {len(total_err)} Fehler", flush=True)
    for n, e in total_err[:30]:
        print(f"   FEHLER {n}: {e}", flush=True)

    # Aggregierten Web-App-Index (data/explorer.json) um die neuen Vorlagen
    # ergaenzen, damit der oeffentliche Explorer sie automatisch anzeigt.
    if new_records and not DRY_RUN:
        s3index.merge_new(s3, new_records)

    # HIER ENDET DER SCRAPE-JOB. Volltext-Index, Markup, Kurzzusammenfassungen,
    # Beschluss-Status und Sitzungsvorschau hingen bis zum 16.09.2026 an dieser
    # Stelle und sind seitdem ein eigener Job (`nachlauf.py`, Cloud Run
    # `ratsmonitor-nachlauf`, Scheduler versetzt nach dem Scrape).
    #
    # Warum getrennt — FEHLER-DOMÄNEN, nicht Laufzeit: im gemeinsamen Job konnte
    # ein WAF-Block beim Scrapen die Zusammenfassungen mitreißen und ein
    # OpenAI-Ausfall am Scrape-Deadman hängen. Und wer das Budget riss, verlor
    # die späten Pässe kommentarlos: sie stehen hinten, also sterben sie zuerst.
    # Genau das passierte am 16.09. zweimal, während der Deadman grün blieb,
    # weil die Kommunen-Pässe längst gepingt hatten.
    #
    # Wer hier einen Pass wieder anhängt, nimmt beides zurück. Die Deadmen der
    # fünf Pässe (HC_PING_FULLTEXT_INDEX, _MARKUP, _SUMMARIES,
    # _BESCHLUSS_STATUS, _SITZUNGS_SUMMARIES) hängen am Nachlauf-Job.

    # Laufzeit-Wächter: meldet, wenn dieser Lauf sein Task-Timeout-Budget
    # auffrisst. GANZ zuletzt, damit `dauer` wirklich den ganzen Lauf misst.
    # Warum das nötig ist: der Deadman sieht nur "ohne Exception gelaufen", nicht
    # wie knapp es war — am 16.09.2026 kam ein Lauf mit vier Sekunden Reserve
    # durch und pingte grün. Wacht nur, wirft nie, rührt den Deadman nicht an;
    # ohne LAUFZEIT_BUDGET_SEC am Job ein No-op.
    if not DRY_RUN and stundenlauf:
        laufzeit.melden(dauer=time.monotonic() - t0, s3=s3, lauf=lauf)

    if conn:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
