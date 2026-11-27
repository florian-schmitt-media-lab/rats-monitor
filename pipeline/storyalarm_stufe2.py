"""Storyalarm Stufe 2 im Nachtlauf: offene Kandidaten zu Funden machen oder verwerfen.

Vertrag: docs/storyalarm.md („Drei Stufen“, „Betrieb“). Ablauf je Kommune:

1. Offene Kandidaten aus `storyalarm/zustand/<slug>.json` (Stufe 1,
   `storyalarm_zustand`), der jüngste zuerst.
2. **Zuordnung** gegen die bestehenden Funde (`storyalarm_fund.zuordnung`): ein
   Treffer erzeugt keinen zweiten Fund; der Kandidat steht danach in
   `zuordnung.bestaetigt_durch` des Funds und zählt als Treffer.
3. **Recherche** (`storyalarm_recherche.recherchiere`) bis zum Deckel
   `STORYALARM_RECHERCHE_MAX_PRO_LAUF` (Default 0 = Stufe 2 aus) und zum
   Monatsbudget `STORYALARM_BUDGET_USD_MONAT` (Default 0 = keine Recherche;
   Zähler `recherche_monat` in `storyalarm/stand.json`, nach jeder Recherche
   geschrieben, damit ein Absturz keine Ausgaben verliert).
4. Veröffentlichung über `storyalarm_store.veroeffentliche`, dann der
   Kandidatenstatus zurück ins Journal (CAS, Status nur vorwärts).

Ein Abbruch der Laufzeit (Budget, API-Fehler) lässt den Kandidaten offen; beim
zweiten Abbruch wird er verworfen, damit derselbe teure Fall nicht jede Nacht
wiederkommt. `s3` ist der **private** Bucket (`FEEDBACK_GCS_BUCKET`).
"""
import datetime as dt
import re

import s3util
import storyalarm_fund
import storyalarm_katalog
import storyalarm_laufzeit_openai
import storyalarm_recherche as rc
import storyalarm_store
import storyalarm_zustand as zustand

STAND_KEY = f"{zustand.PREFIX}stand.json"
STAND_LAEUFE = 30
MAX_VERSUCHE = 2
# Leer-Signal: so viele Recherchen in einer Nacht, alle verworfen, sind kein Zufall mehr.
ALLE_VERWORFEN_AB = 3


def _int(env, name, default=0):
    try:
        return int(str(env.get(name) or "").strip() or default)
    except ValueError:
        return default


def _float(env, name, default=0.0):
    try:
        return float(str(env.get(name) or "").strip() or default)
    except ValueError:
        return default


def _slugs(env):
    roh = str(env.get("STORYALARM_SLUGS") or "").strip()
    if roh:
        # Wie storyalarm.slugs_aus_env: am Job steht ein Semikolon, weil gcloud am Komma trennt.
        return [s for s in re.split(r"[,;\s]+", roh) if s]
    return [s for slugs in storyalarm_katalog.ABDECKUNG.values() for s in slugs]


def _neue_stats():
    return {"aus": False, "kandidaten_offen": 0, "zugeordnet": 0, "recherchiert": 0, "funde": 0,
            "verworfen": 0, "wiederholt": 0, "budget_abbrueche": 0, "fehler": 0, "stau": 0,
            "index_geheilt": 0, "kosten_usd": 0.0,
            "budget_erreicht": False, "monat_kosten_usd": 0.0, "fehlermeldungen": []}


def _monat_stand(s3, monat):
    stand = s3util.get_json(s3, STAND_KEY, default=None) or {}
    return dict((stand.get("recherche_monat") or {}).get(monat) or {"kosten_usd": 0.0, "recherchen": 0})


def _kosten_buchen(s3, monat, kosten):
    def mutator(alt):
        alt = alt or {"v": 1, "laeufe": []}
        rm = alt.setdefault("recherche_monat", {})
        m = rm.setdefault(monat, {"kosten_usd": 0.0, "recherchen": 0})
        m["kosten_usd"] = round((m.get("kosten_usd") or 0.0) + kosten, 6)
        m["recherchen"] = (m.get("recherchen") or 0) + 1
        return alt
    s3util.cas_update(s3, STAND_KEY, mutator, default=None, cache_control="no-store")


def _lauf_eintragen(s3, run_ts, s):
    zeile = {"am": run_ts, "stufe": 2, **{k: s.get(k) for k in (
        "kandidaten_offen", "zugeordnet", "recherchiert", "funde", "verworfen", "wiederholt",
        "budget_abbrueche", "fehler", "stau", "index_geheilt", "kosten_usd", "budget_erreicht")}, "befunde": befunde(s)}

    def mutator(alt):
        alt = alt or {"v": 1, "laeufe": []}
        alt["laeufe"] = ((alt.get("laeufe") or []) + [zeile])[-STAND_LAEUFE:]
        alt["stand"] = run_ts
        return alt
    s3util.cas_update(s3, STAND_KEY, mutator, default=None, cache_control="no-store")


def _status_schreiben(s3, slug, updates):
    """updates: {kandidat_id: (status, stufe2)}. Status nur vorwärts, fremde Kandidaten bleiben."""
    if not updates:
        return

    def mutator(alt):
        if not alt:
            return None
        geaendert = False
        for kid, (status, info) in updates.items():
            k = (alt.get("kandidaten") or {}).get(kid)
            if k is None:
                continue
            rang = zustand.STATUS_RANG
            if rang.get(status, 0) >= rang.get(k.get("status"), 0):
                k["status"] = status
            k["stufe2"] = {**(k.get("stufe2") or {}), **info}
            geaendert = True
        return alt if geaendert else None
    s3util.cas_update(s3, zustand.zustand_key(slug), mutator, default=None, cache_control="no-store")


def _funde_laden(s3, slug):
    out = []
    for e in storyalarm_store.lade_index(s3, slug).get("funde") or []:
        f = storyalarm_store.lade_fund(s3, slug, e.get("id"))
        if f:
            out.append(f)
    return out


def _bestaetigen(s3, fund, kandidat_id, jetzt):
    z = fund.get("zuordnung") or {}
    liste = list(z.get("bestaetigt_durch") or [])
    if kandidat_id in liste:
        return fund
    neu = {**fund, "zuordnung": {**z, "bestaetigt_durch": liste + [kandidat_id]}}
    storyalarm_store.veroeffentliche(s3, neu, jetzt)
    return neu


def run_stufe2(s3, werkzeuge, heute, stats, laufzeit, *, env=None, slugs=None, budget=None,
               run_ts=None) -> dict:
    """Stufe 2 über alle Storyalarm-Kommunen. Füllt `stats["stufe2"]`; wirft nicht,
    jeder Fehler zählt in `fehler` und landet über `befunde` beim Leer-Signal."""
    env = s3util._ENV if env is None else env
    s = stats.setdefault("stufe2", _neue_stats())
    run_ts = run_ts or dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    deckel = _int(env, "STORYALARM_RECHERCHE_MAX_PRO_LAUF")
    monatsbudget = _float(env, "STORYALARM_BUDGET_USD_MONAT")
    if deckel <= 0:
        s["aus"] = True
        return s
    budget = budget or storyalarm_laufzeit_openai.budget_aus_env(env)
    monat = heute[:7]
    try:
        ausgegeben = _monat_stand(s3, monat).get("kosten_usd") or 0.0
    except Exception as ex:                                     # noqa: BLE001
        s["fehler"] += 1
        s["fehlermeldungen"].append(f"stand.json: {ex!r}")
        return s
    for slug in slugs or _slugs(env):
        updates = {}
        try:
            if hasattr(werkzeuge, "slug"):
                werkzeuge.slug = slug
            journal = zustand.lade(s3, slug)
            offen = [k for k in (journal.get("kandidaten") or {}).values() if k.get("status") == "offen"]
            offen.sort(key=lambda k: (k.get("datum") or "", k.get("erkannt_am") or "", k.get("id")), reverse=True)
            s["kandidaten_offen"] += len(offen)
            funde = _funde_laden(s3, slug)
            kontext = {"heute": heute, "slug": slug, "herkunft": "nachtlauf",
                       "kommune": werkzeuge.kommune(slug) if hasattr(werkzeuge, "kommune") else slug,
                       "beispiele": rc.beispiele_aus_funde(funde)}
            for k in offen:
                fid = storyalarm_fund.zuordnung(k, funde)
                if fid:
                    fund = next(f for f in funde if f.get("id") == fid)
                    neu = _bestaetigen(s3, fund, k["id"], run_ts)
                    funde[funde.index(fund)] = neu
                    updates[k["id"]] = ("fund", {"fund_id": fid, "zugeordnet": True, "am": heute})
                    s["zugeordnet"] += 1
                    continue
                if s["recherchiert"] >= deckel:
                    s["stau"] += 1
                    continue
                if ausgegeben >= monatsbudget:
                    s["budget_erreicht"] = True
                    s["stau"] += 1
                    continue
                r = rc.recherchiere(k, kontext, werkzeuge, laufzeit, budget)
                s["recherchiert"] += 1
                kosten = r.get("kosten_usd") or 0.0
                ausgegeben += kosten
                s["kosten_usd"] = round(s["kosten_usd"] + kosten, 6)
                _kosten_buchen(s3, monat, kosten)
                versuche = ((k.get("stufe2") or {}).get("versuche") or 0) + 1
                info = {"am": heute, "kosten_usd": round(kosten, 6), "versuche": versuche}
                if r["fund"]:
                    storyalarm_store.veroeffentliche(s3, r["fund"], run_ts)
                    funde.append(r["fund"])
                    updates[k["id"]] = ("fund", {**info, "fund_id": r["fund"]["id"], "zugeordnet": False})
                    s["funde"] += 1
                    continue
                abbruch = (r.get("verworfen") or {}).get("abbruch")
                grund = (r.get("verworfen") or {}).get("grund")
                if abbruch == "budget":
                    s["budget_abbrueche"] += 1
                elif abbruch and str(abbruch).startswith("fehler"):
                    s["fehler"] += 1
                    s["fehlermeldungen"].append(f"{slug} {k['id']}: {abbruch}")
                if abbruch and versuche < MAX_VERSUCHE:
                    updates[k["id"]] = ("offen", {**info, "grund": grund})
                    continue
                # Falsch zitiert ist ein Fehler des Modells, nicht des Falls: noch ein Versuch.
                if not abbruch and storyalarm_fund.wiederholbar(grund) and versuche < MAX_VERSUCHE:
                    updates[k["id"]] = ("offen", {**info, "grund": grund})
                    s["wiederholt"] += 1
                    continue
                updates[k["id"]] = ("verworfen", {**info, "grund": grund})
                s["verworfen"] += 1
        except Exception as ex:                                 # noqa: BLE001
            s["fehler"] += 1
            s["fehlermeldungen"].append(f"{slug}: {ex!r}")
        finally:
            try:
                _status_schreiben(s3, slug, updates)
            except Exception as ex:                             # noqa: BLE001
                s["fehler"] += 1
                s["fehlermeldungen"].append(f"{slug} Journal: {ex!r}")
    s["monat_kosten_usd"] = round(ausgegeben, 6)
    _heilen(s3, slugs or _slugs(env), s, run_ts)
    try:
        _lauf_eintragen(s3, run_ts, s)
    except Exception as ex:                                     # noqa: BLE001
        s["fehlermeldungen"].append(f"stand.json: {ex!r}")
    return s


def _heilen(s3, slugs, s, run_ts):
    """Index und Verweise je Kommune nachziehen (storyalarm_store.index_heilen):
    ein früherer Lauf, der nach dem Detail oder dem Index starb, heilt hier. Jede
    Kommune für sich, damit ein Fehler die anderen nicht aufhält."""
    for slug in slugs:
        try:
            s["index_geheilt"] += storyalarm_store.index_heilen(s3, slug, run_ts) or 0
        except Exception as ex:                                 # noqa: BLE001
            s["fehler"] += 1
            s["fehlermeldungen"].append(f"{slug} Index heilen: {ex!r}")


def befunde(s) -> list:
    """Gründe für das Leer-Signal von Stufe 2; leer = gesund. Eine Nacht ohne
    Kandidaten ist Alltag, eine Nacht, in der jede Recherche scheitert, nicht."""
    if not s or s.get("aus"):
        return []
    out = [f"Fehler: {m}" for m in s.get("fehlermeldungen") or []]
    n = s.get("recherchiert") or 0
    weg = (s.get("verworfen") or 0) + (s.get("wiederholt") or 0)
    if n >= ALLE_VERWORFEN_AB and not s.get("funde") and weg == n:
        out.append(f"alle {n} Recherchen verworfen")
    if n and s.get("budget_abbrueche") == n:
        out.append(f"alle {n} Recherchen am Tokenbudget abgebrochen")
    if s.get("budget_erreicht"):
        out.append("Monatsbudget erreicht, Kandidaten stauen sich")
    return out
