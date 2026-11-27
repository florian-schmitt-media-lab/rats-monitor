#!/usr/bin/env python3
"""Wöchentlicher Personen-Build (eigener Cloud-Run-Job, eigener Deadman).

Kette (nicht der stündliche Lauf — Stammdaten ändern sich selten):
  1. Stammdaten-Scrape aller Kommunen (inkl. Personen-Anreicherung: Foto/Kontakt/
     Historie je RIS).
  2. data/gremien.json neu (mit person_ref -> Namen werden klickbar).
  3. Personenprofile + Index + Registry nach GCS (data/personen/*).
  4. data/raete.json (Ratsansicht der Mandatsträger-Seite, `raete.py`).

Deadman (HC_PING_PERSONEN): Erfolgs-Ping nur, wenn ALLE Kommunen gescrapt
wurden. Fällt eine aus (auch nach dem zweiten Versuch), behält sie ihren letzten
Stand (`stammdaten_stand`), der Lauf schreibt den Rest, und ein /fail-Ping meldet
sie sofort (Florians Entscheidung 2026-09-28: die Mail schon im ersten
betroffenen Wochenlauf, nicht erst nach der Grace-Zeit). Geschrieben wird gar
nicht, wenn eine ausgefallene Kommune live Bestand, aber keinen frischen Stand
hat; s. `entscheide`. Ein gesperrtes Portal (`portal_sperre`) mit gedecktem Stand
pingt grün, die Sperre meldet sein Scraper-Check (Entscheidung 2026-10-08).

Abdeckungs-Halt (Florians Entscheidung 2026-09-29): verliert eine Kommune im
frischen Scrape NEU ihren Rat oder ihr Spitzenamt, wird sie nicht geschrieben,
behält ihren letzten Stand, und eine eigene Mail meldet es; der Ping bleibt
grün (`_halte_abdeckung`, docs/alarme.md).

Die GCP-Job-Anlage (Scheduler, Image, Env HC_PING_PERSONEN) ist ein Deploy-Schritt
und in docs/infra.md / docs/runbook.md beschrieben (Handoff). Lokal testen ohne
GCS/Ping:
  ./.venv/bin/python build_personen_all.py --all --local
"""
import argparse
import os
import time
import traceback
from datetime import date

import store
import person_changes
import s3personen
import scrape_stammdaten
import build_personen_index as BPI
import gremien_besetzung
import healthcheck
import mitgliedschafts_historie as mh
import s3util
import stammdaten_stand as stand
import portal_sperre
import portal_block
import robots_txt
import abdeckung
import raete


def entscheide(slugs, ok, rehydriert, ohne_bestand, blockiert, n_profiles,
               zurueckgehalten=None, gesperrt=()) -> dict:
    """Schreiben ja/nein und welcher Deadman-Ping, mit Begründung.

    Der Personen-Index ist ein VOLL-REBUILD: eine Kommune, die fehlt, fiele mit
    ihren Personen aus dem Live-Index (Prod-Vorfall 2026-07-09: 4/9 ok galt als
    gesund, der Index fiel von 859 auf 756 Profile). Bis 2026-09-28 hieß das
    „jede ausgefallene Kommune: nichts schreiben", und seit ein Portal jede Anfrage
    sperrt, schrieb der Lauf gar nicht mehr.

    Jetzt zählt, ob die Lücke gefüllt ist: `rehydriert` hat ihren letzten Stand
    zurück, `ohne_bestand` hatte live nie etwas (nichts fällt weg), `blockiert`
    hat live Bestand, aber keinen frischen Stand, und hält den Lauf wie bisher an.
    Jede Abweichung vom vollen Erfolg pingt /fail: der Job läuft wöchentlich, eine
    Grace-Zeit als Toleranz hieße eine Woche Schweigen.

    `zurueckgehalten` (Abdeckungs-Halt) ist NICHT ausgefallen: der Scrape lief,
    ihm fehlt nur neu Rat oder Spitzenamt. Das meldet `abdeckung.halte_melden`
    per Mail; Datenqualität geht nicht über den Deadman.

    Ein `gesperrt`es Portal (`portal_sperre`) mit gehaltenem oder ohne Bestand
    ist auch nicht ausgefallen: die Sperre meldet schon der rote Scraper-Check
    der Kommune, ein zweiter roter Check für dieselbe Ursache wäre Rauschen
    (Florians Entscheidung 2026-10-08). Blockiert es, meldet der Deadman weiter."""
    zurueckgehalten = zurueckgehalten or {}
    gedeckt = set(gesperrt) & (set(rehydriert) | set(ohne_bestand))
    ausgefallen = [s for s in slugs
                   if s not in set(ok) | set(zurueckgehalten) | gedeckt]
    schreiben = bool(ok) and n_profiles > 0 and not blockiert
    gruende = []
    if gedeckt:
        gruende.append(f"Portal gesperrt, Stand gedeckt (meldet der Scraper-Check): "
                       f"{', '.join(s for s in slugs if s in gedeckt)}")
    if [s for s in rehydriert if s not in gedeckt]:
        gruende.append("letzter Stand gehalten: "
                       + ", ".join(s for s in rehydriert if s not in gedeckt))
    if zurueckgehalten:
        gruende.append("Abdeckung, alter Stand gehalten: " + ", ".join(
            f"{s} ({'/'.join(g['befunde'])})" for s, g in sorted(zurueckgehalten.items())))
    if ohne_bestand:
        gruende.append(f"ohne Bestand ausgelassen: {', '.join(ohne_bestand)}")
    if blockiert:
        gruende.append(f"Bestand ohne frischen Stand, KEIN Write: {', '.join(blockiert)}")
    if not ok:
        gruende.append("alle Kommunen gehalten, KEIN Write" if zurueckgehalten
                       else "keine Kommune gescrapt, KEIN Write")
    if n_profiles <= 0:
        gruende.append("0 Profile, KEIN Write")
    voll = schreiben and not ausgefallen
    return {"schreiben": schreiben, "ping": "success" if voll else "fail",
            "text": f"{len(ok) + len(zurueckgehalten)}/{len(slugs)} Kommunen gescrapt, "
                    f"{n_profiles} Profile"
                    + (f"; {'; '.join(gruende)}" if gruende else "")}


#: Pause vor dem zweiten Versuch einer gescheiterten Kommune (Sekunden).
WIEDERHOLUNG_PAUSE = int(os.environ.get("PERSONEN_WIEDERHOLUNG_PAUSE", "60"))


def scrape_alle(slugs, pause=None, s3=None, sperr_stand=None) -> list:
    """Scrapt jede Kommune; wer wirft, bekommt am Ende EINEN zweiten Versuch.

    Ein Portal kann kurz zucken (ein einzelnes 502), und ohne zweiten Versuch
    schriebe ein langer Lauf wegen einer Kommune gar nichts. Der zweite
    Versuch ändert am Kriterium nichts, eine Kommune, die zweimal wirft, gilt
    als ausgefallen (`entscheide`). Idempotent: die Upserts tragen dasselbe `run_ts`.

    Ein Portal, das uns sperrt (`portal_sperre`), bekommt keinen zweiten Versuch
    und wird vermerkt; ein pausiertes wird gar nicht angefragt. Beide gelten als
    gescheitert; `entscheide` hält sie aus dem Deadman, solange ihr Stand gedeckt ist.
    Rückgabe: (ok, gescheitert, gesperrt), `gesperrt` ist Teil von `gescheitert`."""
    pause = WIEDERHOLUNG_PAUSE if pause is None else pause
    sperr_stand = sperr_stand or {}
    ok, gescheitert, gesperrt = [], [], []
    for durchgang, liste in ((1, list(slugs)), (2, None)):
        if durchgang == 2:
            liste, gescheitert = gescheitert, []
            if not liste:
                break
            print(f"[personen-all] zweiter Versuch für {liste} in {pause}s", flush=True)
            time.sleep(pause)
        for s in liste:
            if portal_sperre.pausiert(sperr_stand, s):
                print(f"[personen-all] {s} pausiert: Portal sperrt seit "
                      f"{sperr_stand[s].get('seit')}", flush=True)
                gesperrt.append(s)
                continue
            try:
                portal_block.vergessen()
                robots_txt.vergessen()
                scrape_stammdaten.scrape_slug(s)
                # Eine im Scrape geschluckte Sperre oder ein geschlucktes
                # robots.txt-Verbot (Merker der Abruf-Wächter).
                portal_block.pruefen(s)
                robots_txt.pruefen(s)
                ok.append(s)
                if s in sperr_stand and s3 is not None:
                    portal_sperre.aufheben(s3, s)
            except Exception as ex:  # noqa: BLE001 - eine Kommune darf den Lauf nicht killen
                ex = portal_block.als_sperre(ex, s)
                print(f"[personen-all] Scrape {s} fehlgeschlagen "
                      f"(Versuch {durchgang}): {ex!r}", flush=True)
                if portal_sperre.ist_sperre(ex):
                    gesperrt.append(s)
                    if s3 is not None:
                        portal_sperre.vermerken(s3, s, str(ex))
                    continue
                traceback.print_exc()
                gescheitert.append(s)
    return ok, gescheitert + gesperrt, gesperrt


def baue_profile(conn, existing_registry=None, overrides=None) -> dict:
    """Die Profile dieses Laufs — ueber build_personen_index.baue, nicht daneben.

    Hier stand bis 2026-08-13 ein EIGENER Aufruf von s3personen.build_from_db.
    Der ging am Fraktionen-Resolver vorbei, und weil dieser Job der einzige ist,
    der woechentlich laeuft, blieb die Kennzeichnung „RIS fuehrt keine
    Fraktionen" im Dossier unsichtbar — waehrend sie im Gremien-Popover
    erschien, dessen Weg (refresh_index_to_s3) den Resolver traegt. Ein Bauer,
    ein Weg: was `build_personen_index.baue` kann, kann dieser Job auch.
    """
    return BPI.baue(conn, existing_registry=existing_registry, overrides=overrides)


def _halte_letzten_stand(conn, s3, ausgefallen, run_ts):
    """Füllt ausgefallene Kommunen mit ihrem letzten Stand auf.

    Rückgabe (rehydriert, ohne_bestand, blockiert). Ohne frischen Schnappschuss
    entscheidet der Live-Bestand in `gremien.json` (per Slug geschlüsselt): wer
    dort nichts hat, verliert beim Voll-Rebuild nichts."""
    rehydriert, ohne_bestand, blockiert = [], [], []
    if not ausgefallen:
        return rehydriert, ohne_bestand, blockiert
    gremien_live = s3util.get_json(s3, "data/gremien.json", default={})
    for slug in ausgefallen:
        doc = stand.lade(s3, slug)
        if stand.ist_frisch(doc, run_ts):
            n = stand.rehydriere(conn, doc)
            print(f"[personen-all] {slug}: letzter Stand vom {doc['run_ts']} "
                  f"({n} Zeilen)", flush=True)
            rehydriert.append(slug)
        elif doc or stand.hat_bestand(gremien_live, slug):
            blockiert.append(slug)
        else:
            # Was ein abgebrochener Scrape schon eingetragen hat, ist kein Stand.
            stand.rehydriere(conn, {"slug": slug})
            ohne_bestand.append(slug)
    return rehydriert, ohne_bestand, blockiert


def _guter_stand(doc) -> bool:
    """Trägt der Stand seine Befunde, und fehlt ihm weder Rat noch Spitzenamt?
    Ein Stand ohne Befunde (vor dem Halt geschrieben) ist ungeprüft: auf ihn
    zurückzufallen hieße womöglich, einen kaputten Stand acht Wochen zu halten."""
    return (isinstance(doc, dict) and "befunde" in doc
            and not set(doc["befunde"] or []) & set(abdeckung.HALTE_BEFUNDE))


def _halte_abdeckung(conn, s3, ok, profile, run_ts, halten=True):
    """Rat/Spitzenamt-Halt vor dem Write. Rückgabe (gehalten {slug: {"befunde",
    "messung"}}, staende {slug: Stand-Doc}, befunde_je {slug: [Befund]}).

    `befunde_je` misst jede gescrapte Kommune, auch ohne Halt (Teil-Lauf,
    blockiert): der neue Stand trägt sie mit, damit ein späterer Halt nur auf
    einen belegt guten Stand zurückfällt (`_guter_stand`).

    Bis zur Entscheidung best-effort: jeder Fehler ergibt ({}, {}, {}), und der
    Lauf schreibt wie bisher (der Wächter meldet nach dem Write). Ohne frischen,
    guten Stand ist Halten unmöglich, dann geht der Bruch ebenfalls live. Ab dem
    Rehydrieren wirft ein Fehler wie jeder DB-Fehler: eine halb
    zurückgeladene Kommune darf nicht veröffentlicht werden."""
    try:
        subset = scrape_stammdaten.baue_gremien_subset(conn, ok)
        messungen = abdeckung.messe(ok, subset, profile)
        befunde_je = {s: abdeckung.befunde(s, messungen[s], abdeckung._grenzen(s)) for s in ok}
        gehalten, docs = {}, {}
        if halten:
            for slug, k in abdeckung.halte_pruefen(s3, ok, subset, profile).items():
                doc = stand.lade(s3, slug)
                if stand.ist_frisch(doc, run_ts) and _guter_stand(doc):
                    gehalten[slug], docs[slug] = k, doc
                else:
                    print(f"[personen-all] {slug}: {', '.join(k['befunde'])}, kein frischer "
                          "guter Stand, wird geschrieben; der Abdeckungs-Wächter meldet",
                          flush=True)
    except Exception as ex:                             # noqa: BLE001
        print(f"[personen-all] WARN Abdeckungs-Halt ausgefallen: {ex!r}", flush=True)
        return {}, {}, {}
    for slug, doc in docs.items():
        n = stand.rehydriere(conn, doc)
        print(f"[personen-all] {slug}: ABDECKUNG gehalten, Stand vom {doc['run_ts']} "
              f"({n} Zeilen)", flush=True)
    return gehalten, docs, befunde_je


def run(slugs, to_s3=True, out="./_local_out", run_ts=None, melden=True, ausgelassen=()):
    """Führt die Kette aus; mit to_s3 schreibt und pingt sie nach `entscheide`.

    `ausgelassen`: Slugs, die bewusst nicht laufen (`PERSONEN_OHNE`/`--ohne`);
    ihre Personen meldet der Stammdaten-Diff nicht als ausgeschieden."""
    # Ein Laufdatum für alle Schritte: der Schnappschuss der Historie und die
    # daraus abgeleitete Besetzung müssen denselben Tag tragen, sonst liefe die
    # Beobachtung gegen sich selbst. Injizierbar, damit Tests nicht an der Uhr
    # hängen (Muster `run_ts` in scrape_stammdaten).
    run_ts = run_ts or date.today().isoformat()
    s3 = s3util.get_client() if to_s3 else None
    ok, _, gesperrt = scrape_alle(
        slugs, s3=s3, sperr_stand=portal_sperre.laden(s3) if to_s3 else {})
    conn = store.connect()
    store.init_db(conn)
    alt = mh.lade(s3) if to_s3 else None
    verdaechtig = []
    if to_s3:
        # Das eigene Leer-Signal dieser Pipeline, VOR jedem Schreiben: eine
        # Leerlieferung (Status 200 mit null Zeilen, umgebautes RIS, WAF-Gate)
        # schriebe eine Massen-Abwahl ins Journal, das nichts zurücknimmt. Der
        # Wächter braucht nur die Zeilen, nicht `person_ref`, und läuft deshalb
        # vor dem Profilbau; eine verdächtige Kommune wird wie eine ausgefallene
        # behandelt.
        verdaechtig = mh.pruefe_leerlauf(alt, mh.lauf_snapshot(conn, ok, run_ts))
        if verdaechtig:
            print(f"[personen-all] LEER-SIGNAL {verdaechtig}", flush=True)
    ok = [s for s in ok if s not in set(verdaechtig)]
    ausgefallen = [s for s in slugs if s not in set(ok)]
    rehydriert, ohne_bestand, blockiert = (
        _halte_letzten_stand(conn, s3, ausgefallen, run_ts) if to_s3
        else ([], [], []))
    # ZUERST die canonical_ids dieses Laufs in die DB schreiben, DANN erst
    # gremien.json bauen (das person_ref = personen.canonical_id liest) -> sonst
    # traegt gremien.json die IDs des Vorlaufs.
    existing = store.load_person_registry(conn)
    overrides = BPI._load_overrides()
    res = baue_profile(conn, existing_registry=existing, overrides=overrides)
    # Abdeckungs-Halt VOR save_canonical_ids: `ok` muss endgültig sein, bevor
    # Journal, Stand, Besetzung und gremien.json es lesen, `res`, bevor Profile
    # und Stammdaten-Diff es veröffentlichen, und der kaputte Bau darf keine
    # canonical_id pinnen (eine Kreisperson, die im kaputten Scrape ihrer
    # Gemeinde fehlt, bekäme sonst ihre Kreis-ID, und Abos auf die alte liefen
    # leer). Gehalten wird nur im Voll-Lauf (ein Teil-Lauf sieht nur einen Teil
    # der Profile) und nicht, wenn ohnehin nichts geschrieben wird.
    zurueckgehalten, halte_staende, befunde_je = {}, {}, {}
    if to_s3:
        zurueckgehalten, halte_staende, befunde_je = _halte_abdeckung(
            conn, s3, ok, res["profiles"], run_ts,
            halten=not blockiert and abdeckung.ist_voll_lauf(slugs, ausgelassen))
        if zurueckgehalten:
            ok = [s for s in ok if s not in zurueckgehalten]
            # Zweiter Bau auf der zurückgeladenen DB, mit derselben Registry.
            res = baue_profile(conn, existing_registry=existing, overrides=overrides)
    store.save_canonical_ids(conn, res["registry"])
    conn.commit()
    # NACH save_canonical_ids und SOLANGE die Verbindung offen ist: der
    # Schnappschuss trägt `person_ref` mit, und das wäre sonst einen Lauf alt.
    # Nur gescrapte Kommunen; rehydrierte Zeilen tragen ein altes `last_seen`.
    snapshot = mh.lauf_snapshot(conn, ok, run_ts)
    staende = [{**stand.exportiere(conn, s, run_ts),
                **({"befunde": befunde_je[s]} if s in befunde_je else {})}
               for s in ok] if to_s3 else []
    # Die Räte brauchen die offene DB (Rollen, künftige Mandate) und die
    # canonical_ids dieses Laufs; nur gescrapte Kommunen, die übrigen behalten
    # ihren Stand in raete.json. Ein Fehler hier kostet die Räte, nicht den Lauf.
    nachgelagert = []
    try:
        raete_neu = raete.baue(conn, ok, res["profiles"])
    except Exception as ex:                             # noqa: BLE001
        raete_neu = None
        nachgelagert.append(f"raete.json nicht gebaut: {ex!r}")
        traceback.print_exc()
    conn.close()

    e = entscheide(slugs, ok, rehydriert, ohne_bestand, blockiert, len(res["profiles"]),
                   zurueckgehalten=zurueckgehalten, gesperrt=gesperrt)
    print(f"[personen-all] {e['text']} -> "
          f"{'schreiben' if e['schreiben'] else 'KEIN GCS-Write'}, Ping {e['ping']}", flush=True)

    BPI._write_local(out, res)   # lokal immer (Debug/Smoke)
    if not to_s3:
        if raete_neu is not None:
            raete.schreibe_lokal(out, raete_neu)
        return res
    if e["schreiben"]:
        # gremien.json (person_ref) UND Personen-Index/Profile bilden EINE
        # Konsistenz-Domaene; beide sehen dieselbe DB, rehydrierte Kommunen
        # eingeschlossen. gremien.json, Journal und Besetzung schreiben nur die
        # gescrapten Kommunen, die übrigen behalten ihren Eintrag.
        #
        # Stammdaten-Diff ZUERST (Auslöser 2 des Personen-Abos, Plan C2): sein
        # Notbehelf-Alt-Stand kommt aus dem noch alten data/personen-index.json
        # (s. person_changes.publiziere). Eine rehydrierte Kommune liefert
        # dieselben Profile wie im Vorlauf und damit keine Ereignisse.
        person_changes.LETZTER_JOURNAL_FEHLER = None
        person_changes.publiziere(res["profiles"], melden=melden,
                                  ohne_kommunen=kommunen_von(ausgelassen))
        if person_changes.LETZTER_JOURNAL_FEHLER:
            nachgelagert.append(person_changes.LETZTER_JOURNAL_FEHLER)
        # Erst die Historie (die Wahrheit, per CAS), dann ihre Ableitung.
        stand_journal = mh.merge_nach_gcs(s3, snapshot, run_ts)
        gremien_besetzung.schreibe(s3, stand_journal, ok)
        scrape_stammdaten.refresh_index_to_s3(ok)   # data/gremien.json (mit person_ref)
        BPI._write_s3(res)
        if raete_neu is not None:
            try:
                raete.schreibe(s3, raete_neu, ok)
            except Exception as ex:                     # noqa: BLE001
                nachgelagert.append(f"raete.json nicht geschrieben: {ex!r}")
                traceback.print_exc()
        # Abdeckung je Kommune gegen Invarianten (docs/abdeckung-pruefen.md):
        # gemessen wird, was eben veröffentlicht wurde. Mailt nur Übergänge,
        # wirft nie und lässt den Deadman in Ruhe.
        abdeckung.waechter(s3, res["profiles"], slugs, run_ts, ausgelassen=ausgelassen,
                           zurueckgehalten=zurueckgehalten)
    # Auch ohne Write (alle gehalten): der Halt ist die Auskunft, warum.
    if zurueckgehalten:
        abdeckung.halte_melden(s3, zurueckgehalten, halte_staende,
                               abdeckung._namen(res["profiles"]), run_ts)
    # Der Stand, auf den ein späterer Lauf zurückfallen darf: nur gescrapte
    # Kommunen, ein gehaltener Stand altert ehrlich. Auch ohne Index-Write, denn
    # der Scrape selbst war gut; sonst entstünde nach dem Deploy nie ein Stand,
    # solange eine Kommune mit Bestand blockiert.
    for doc in staende:
        stand.schreibe(s3, doc)
    # Journal und Räte hängen hinter dem Lauf: ihr Fehler hält die Stammdaten
    # nicht auf, aber er macht den Lauf nicht „voll erfolgreich" (Mail sofort).
    if e["ping"] == "success" and not nachgelagert:
        healthcheck.ping_success("personen", e["text"])
    else:
        healthcheck.ping_fail("personen", "; ".join([e["text"], *nachgelagert]))
    return res


def kommunen_von(slugs) -> set:
    """Die `stadt`-Namen der Slugs, wie der Personen-Stand sie führt."""
    registries = (scrape_stammdaten.adapter_session,
                  scrape_stammdaten.adapter_oparl, scrape_stammdaten.adapter_allris,
                  scrape_stammdaten.adapter_regisafe, scrape_stammdaten.adapter_gremieninfo,
                  scrape_stammdaten.adapter_allrisnet)
    return {r.CITIES[s]["stadt"] for s in slugs for r in registries if s in r.CITIES}


def slugs_fuer(alle: bool, slug, ohne) -> list:
    """Die Kommunen eines Laufs. `ohne` (CLI `--ohne`, dazu die Job-Env
    `PERSONEN_OHNE`, kommagetrennt) nimmt einzelne heraus: für eine Kommune, die
    so lange ausfällt, dass ihr Stand veraltet ist (`stammdaten_stand.MAX_TAGE`),
    ist das Auslassen eine Entscheidung, keine Automatik."""
    ohne = set(ohne or []) | {s.strip() for s in os.environ.get("PERSONEN_OHNE", "").split(",")
                               if s.strip()}
    basis = list(scrape_stammdaten.ALL_SLUGS) if alle else ([slug] if slug else [])
    return [s for s in basis if s not in ohne]


def main():
    ap = argparse.ArgumentParser(description="Wöchentlicher Personen-Build + Deadman.")
    ap.add_argument("--slug", help="eine Kommune (z.B. melle)")
    ap.add_argument("--all", action="store_true", help="alle Kommunen")
    ap.add_argument("--ohne", action="append", default=[],
                    help="Kommune auslassen (mehrfach möglich), z.B. ein gesperrtes Portal")
    ap.add_argument("--ohne-meldung", action="store_true",
                    help="Stammdaten-Diff nicht an die Personen-Abos melden (erster Lauf nach einem Parser-Fix)")
    ap.add_argument("--local", action="store_true", help="kein GCS-Schreiben, kein Ping")
    ap.add_argument("--out", default="./_local_out", help="lokaler Zielordner")
    a = ap.parse_args()
    slugs = slugs_fuer(a.all, a.slug, a.ohne)
    if not slugs:
        ap.error("entweder --all oder --slug <kommune>")
    ausgelassen = ([s for s in scrape_stammdaten.ALL_SLUGS if s not in set(slugs)]
                   if a.all else [])
    run(slugs, to_s3=not a.local, out=a.out, melden=not a.ohne_meldung,
        ausgelassen=ausgelassen)


if __name__ == "__main__":
    main()
