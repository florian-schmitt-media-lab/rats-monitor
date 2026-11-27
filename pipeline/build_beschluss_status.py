"""Entkoppelter Pass, der je Vorlage das Beratungsergebnis feststellt und in
data/beschluss-status.json (public-read) pflegt — die Datengrundlage des
Explorer-Filters „Beschluss-Status".

Muster wie build_summaries.py: liest data/explorer.json und den Fundstellen-Index
data/protokoll-index.json, wählt die Vorlagen mit neuem/geändertem Beratungsstand
und schreibt das Ergebnis idempotent (Fingerprint) zurück.

Zwei Stufen, absteigend nach Belastbarkeit — und nur die erste kostet Geld:

* **protokoll** — es gibt einen Protokollauszug mit Ergebnis-Marker. Ein
  LLM-Aufruf (`llm.STELLEN["beschluss"]`, striktes JSON-Schema) liest daraus
  Ergebnis, Mehrheitsverhältnis und einen wörtlichen Beleg.
* **beratungsfolge** — es gibt nur das Ergebnis-Label aus `beratungen[].beschluss`
  (ALLRIS). Das ist eine Allowlist mit elf festen Werten, also eine reine
  Tabellen-Zuordnung ohne Modell. Ein Abstimmungsverhältnis kennt diese Stufe
  prinzipbedingt nicht — `mehrheit` bleibt dort immer „unklar".

Was NICHT hier entschieden wird: der Unterschied zwischen „noch nicht beraten"
und „beraten, Ergebnis noch nicht dokumentiert". Der hängt am heutigen Datum und
würde in einem nachts geschriebenen Artefakt bis zum nächsten Lauf falsch stehen;
das Frontend leitet ihn aus `beratungen[].sitzungsdatum` ab (lib/beschluss-status.ts).

Aufruf: in-process aus scrape_incremental (run(s3=...) nach dem Summaries-Pass,
der unmittelbar davor den Fundstellen-Index aktualisiert hat) sowie als
Standalone-CLI (Backfill, Stichprobe).
"""

import argparse
import datetime as dt
import json
import os
import random

from google.api_core import exceptions as gexc

import beratungsfolge
import beschluss_prompt
import build_fulltext_db as ftidx
import llm
import llm_pool
import protokollauszug
import s3util
import summary_prompt

STATUS_KEY = "data/beschluss-status.json"

# Token-Budget je Klassifikation. Der Auszug ist auf 6.000 Zeichen gedeckelt
# (protokollauszug.MAX_AUSZUG); bei einem Reasoning-Modell zählen die Denk-Tokens
# mit, und eine an `length` abgeschnittene Antwort wird verworfen.
MAX_TOKENS = 3000

# Schema-Version des Artefakts (nicht die des Klassifikators, s.
# beschluss_prompt.SCHEMA_VERSION). Das Frontend ignoriert unbekannte Felder.
ARTEFAKT_VERSION = 1

# Read-Merge-Write-Konflikte (fremder Schreiber zwischen GET und PUT) werden
# über die GCS-Generation erkannt und begrenzt oft neu versucht.
STORE_WRITE_RETRIES = 5

# Höchstens so viele Klassifikationen pro Lauf. Ein Nano-Aufruf dauert ein bis
# drei Sekunden; 40 passen bequem ins Restbudget des 900-s-Stundenjobs, den
# sich dieser Pass mit Scrape, Volltext und Summaries teilt.
MAX_PRO_LAUF = int(os.environ.get("BESCHLUSS_MAX_PRO_LAUF", "40"))


def stand_fuer(rec: dict, index: dict) -> dict:
    """Der Beratungsstand einer Vorlage: welche Stufe gilt, welche Station ist
    zu bewerten, und wie lässt sich beides wiedererkennen.

    Gibt {} zurück, solange kein Ergebnis belegt ist. Reine Auswertung, kein I/O.
    """
    art = (rec.get("vorlagenart") or "").strip()
    if art not in beschluss_prompt.STATUS_ARTEN:
        return {}
    fundstellen = protokollauszug.fundstellen_fuer(index, rec.get("id"))
    fp = beschluss_prompt.fingerprint(rec, fundstellen)
    if not fp:
        return {}
    behandelt = [f for f in fundstellen
                 if f.get("ergebnis") and (f.get("auszug") or "").strip()]
    vermerk = label_stand(rec, fp)
    if behandelt:
        # Nur der aktuellste Stand zählt: die Beratung läuft von der
        # Vorberatung zur Entscheidung, und `fundstellen_fuer` liefert sie
        # chronologisch (protokollauszug._sortiert).
        quelle = behandelt[-1]
        # Ein JÜNGERER Ergebnis-Vermerk des RIS schlägt das ältere Protokoll:
        # die Niederschrift der späteren Sitzung ist oft noch nicht erschienen,
        # und sonst stünde über einem Beschluss weiter das Urteil der
        # Vorberatung (Protokoll der ersten Sitzung „vertagt", RIS zur
        # späteren Sitzung „ungeändert beschlossen"). Gleicher Tag: Protokoll gewinnt.
        tag = quelle.get("sitzungsdatum")
        if vermerk and tag and (vermerk["quelle"].get("sitzungsdatum") or "") > tag:
            return vermerk
        return {"fingerprint": fp, "stufe": "protokoll", "quelle": quelle}
    return {"fingerprint": fp, "stufe": "beratungsfolge",
            "quelle": _massgebliche_station(summary_prompt.ergebnis_stationen(rec))}


def label_stand(rec: dict, fingerprint: str, *, nicht_aelter_als: str = None) -> dict:
    """Der Stand der Stufe `beratungsfolge` als ERSATZ für ein Protokoll-Urteil,
    sofern der Ergebnis-Vermerk des RIS ein eindeutiges Ergebnis trägt — sonst {}.

    Rückfall für die Protokoll-Stufe: dort bleibt rund jedes zwanzigste Urteil
    `unklar` (Auszug ohne lesbare Abstimmung), und die Karte zeigte dann GAR
    KEINE Pille, obwohl das RIS „ungeändert beschlossen" ausweist (gemeldet aus
    der Redaktion). Drei Sperren, weil hier ein Vermerk ein
    Protokoll verdrängt:

    * „ohne Empfehlung" zählt nicht — es bildet selbst auf `unklar` ab.
    * „zur Kenntnis genommen" zählt nicht: manche Stadt reicht Ratsbeschlüsse an
      die Fachausschüsse durch, und nicht jede Station trägt ihre Beratungsart,
      an der `_massgebliche_station` das sonst erkennt.
    * Mit `nicht_aelter_als` (dem Tag der Protokoll-Station) nur ein Vermerk
      vom selben oder einem späteren Tag. Ein Ausschuss-„abgelehnt" über einer
      Vorlage, deren spätere Ratssitzung unklar protokolliert ist, wäre eine
      falsche Tatsachenbehauptung über den Rat."""
    stationen = [b for b in summary_prompt.ergebnis_stationen(rec)
                 if beschluss_prompt.aus_label(b.get("beschluss"))
                 not in (None, "unklar", "kenntnisnahme")]
    if nicht_aelter_als:
        stationen = [b for b in stationen
                     if (b.get("sitzungsdatum") or "") >= nicht_aelter_als]
    if not stationen:
        return {}
    return {"fingerprint": fingerprint, "stufe": "beratungsfolge",
            "quelle": _massgebliche_station(stationen)}


def _massgebliche_station(stationen: list) -> dict:
    """Welche Station das Schicksal der Vorlage trägt — die letzte, die etwas
    entschieden hat.

    `ergebnis_stationen` liefert chronologisch, und die zeitlich letzte ist
    nicht immer die maßgebliche: manche Stadt reicht beschlossene Vorlagen
    anschließend durch die Fachausschüsse („Rat, ungeändert beschlossen", dann
    „Fachausschuss, einige Wochen später, zur Kenntnis genommen"). Die Pille
    zeigte sonst `kenntnisnahme`, wo ein Ratsbeschluss steht — dieselbe
    Ausnahme, die `ist_vorberatung` schon kennt. Trägt KEINE Station eine
    entscheidende Absicht (auch: `status` gar nicht gefüllt), bleibt es bei der
    letzten: eine nur zur Kenntnis genommene Vorlage behält ihr Ergebnis.
    """
    entscheidend = [b for b in stationen
                    if not beratungsfolge.ist_nur_kenntnis(b.get("status"))]
    return (entscheidend or stationen)[-1]


def klassifiziere(rec: dict, stand: dict, *, llm_aufruf=None,
                  model: str = None, backend: str = None) -> dict:
    """{ergebnis, mehrheit, beleg} für den ermittelten Stand.

    Auf der Stufe `beratungsfolge` eine reine Tabellen-Zuordnung; das Label ist
    eine Allowlist mit elf festen Werten, ein Modell hätte dort nichts zu tun.
    Eine Mehrheit kennt diese Stufe nie — was im Protokoll steht, weiss die
    Beratungsfolge nicht (dieselbe Regel wie `BERATUNGSFOLGE_PREFIX`).

    Auf der Stufe `protokoll` genau EIN Modellaufruf über den Auszug der
    jüngsten Station. `llm_aufruf` ist der Injektionspunkt für Tests; im Betrieb
    ist es `llm.complete_json`. Wirft weiter, was der Aufruf wirft — der
    Aufrufer zählt den Fehler und versucht es im nächsten Lauf erneut, statt
    ein halbes Ergebnis zu speichern.
    """
    if stand.get("stufe") == "beratungsfolge":
        ergebnis = beschluss_prompt.aus_label(stand["quelle"].get("beschluss"))
        if not ergebnis:
            return dict(beschluss_prompt.UNBEURTEILT)
        return {"ergebnis": ergebnis, "mehrheit": "unklar", "beleg": ""}

    auszug = stand["quelle"].get("auszug") or ""
    if llm_aufruf is None:
        llm_aufruf = llm.complete_json
    antwort = llm_aufruf(
        beschluss_prompt.SYSTEM_PROMPT,
        beschluss_prompt.build_user_input(rec, stand["quelle"]),
        schema=beschluss_prompt.SCHEMA, backend=backend,
        model=model or llm.modell("beschluss"),
        reasoning_effort=llm.effort("beschluss"), max_tokens=MAX_TOKENS)
    return beschluss_prompt.pruefe_antwort(antwort, auszug)


def leeres_artefakt() -> dict:
    return {"version": ARTEFAKT_VERSION,
            "arten": sorted(beschluss_prompt.STATUS_ARTEN), "status": {}}


def pending(records: list, artefakt: dict, index: dict) -> list:
    """Die Vorlagen, die dieser Lauf klassifiziert, als (record, stand)-Paare.

    Zwei Gruppen, in dieser Reihenfolge:
      1. noch ohne Eintrag,
      2. mit Eintrag, aber überholtem Beratungsstand (anderer Fingerprint).
    Die Reihenfolge ist Absicht — der Lauf-Deckel trifft sonst die frischen
    Beschlüsse, während der Nachzieh-Bestand ihn Stunde um Stunde aufbraucht
    (dieselbe Lehre wie in `build_summaries.pending`).
    """
    gespeichert = artefakt.get("status") or {}
    fehlend, veraltet = [], []
    for rec in records:
        stand = stand_fuer(rec, index)
        if not stand:
            continue
        alt = gespeichert.get(rec.get("id"))
        if alt is None:
            fehlend.append((rec, stand))
        elif alt.get("fingerprint") != stand["fingerprint"]:
            veraltet.append((rec, stand))
    return fehlend + veraltet


# Beratungsabsichten, die NICHTS mehr entscheiden. Sie stehen im Feld
# `beratungen[].status` (ALLRIS/Session/OParl füllen es, regisafe nicht). Die
# Menge liegt in `beratungsfolge`, weil die Reihenfolge-Regel dieselbe braucht.
_NUR_KENNTNIS = beratungsfolge.KENNTNIS


def ist_vorberatung(rec: dict, sitzungsdatum: str) -> bool:
    """Steht nach dieser Station noch eine ENTSCHEIDENDE auf der Beratungsfolge?

    Dann hat das bewertete Gremium nicht abschließend entschieden, auch wenn
    sein Protokoll „beschlossen" sagt. Genau so schreiben es die ALLRIS-
    Fachausschüsse: der Auszug zum Kreistags-Beschluss VO/2026/137 endet mit
    „Abstimmungsergebnis: Einstimmig beschlossen bei 1 Enthaltung", während
    Kreisausschuss und Kreistag erst danach tagen.

    Zwei Ausnahmen, beide an echten Fällen gefunden:

    * **Undatierte Stationen zählen nicht.** Ohne Termin ist keine Reihenfolge
      feststellbar, und der nichtöffentliche Verwaltungsausschuss trägt in
      manchem Portal nie einen.
    * **Eine spätere KENNTNISNAHME zählt nicht.** Manche Stadt reicht beschlossene
      Vorlagen anschließend durch die Fachausschüsse — „Rat, Entscheidung"
      gefolgt von „Fachausschuss, Kenntnisnahme". Ohne diese Ausnahme würde aus
      echten Ratsbeschlüssen eine „Empfehlung". Fehlt die Angabe, bleibt es bei der
      vorsichtigen Lesart: Session und OParl füllen `status` nicht durchgängig,
      und eine zu vorsichtige Einstufung ist der bessere Fehler.
    """
    if not sitzungsdatum:
        return False
    return any((b.get("sitzungsdatum") or "") > sitzungsdatum
               and " ".join(str(b.get("status") or "").split()).casefold()
               not in _NUR_KENNTNIS
               for b in (rec.get("beratungen") or []))


def _abgeschwaecht(ergebnis: str, rec: dict, sitzungsdatum: str):
    """(ergebnis, roh_ergebnis|None) nach der Vorberatungs-Regel.

    Nur `angenommen` wird zu `empfohlen`. Für eine abgelehnte Vorberatung gibt
    es bewusst KEINEN eigenen Wert: das hieße, die Taxonomie für vier Fälle im
    Bestand zu verdoppeln, und eine Ablehnung im Fachausschuss ist auch als
    Ablehnung dieses Gremiums richtig beschrieben. Welche Station gemeint ist,
    sagt der Tooltip der Karte.
    """
    if ergebnis != "angenommen" or not ist_vorberatung(rec, sitzungsdatum):
        return ergebnis, None
    return "empfohlen", ergebnis


def baue_eintrag(stand: dict, urteil: dict, *, model: str, now: str,
                 rec: dict = None) -> dict:
    """Der Artefakt-Eintrag einer Vorlage.

    `gremium`/`sitzungsdatum`/`pdf_url` beschreiben die Station, auf die sich
    das Urteil stützt — sie tragen die Nachprüfbarkeit (Karte: „laut Protokoll
    des Rates vom 17. Juni", Detailseite: Sprung ins PDF).

    `rec` wird für die Vorberatungs-Regel gebraucht (s. `_abgeschwaecht`); ohne
    ihn bleibt das Urteil unverändert."""
    quelle = stand["quelle"]
    ergebnis, roh = _abgeschwaecht(urteil["ergebnis"], rec or {},
                                   quelle.get("sitzungsdatum"))
    eintrag = {
        "ergebnis": ergebnis,
        "mehrheit": urteil["mehrheit"],
        "stufe": stand["stufe"],
        "gremium": quelle.get("gremium"),
        "sitzungsdatum": quelle.get("sitzungsdatum"),
        "fingerprint": stand["fingerprint"],
        "klassifiziert_am": now,
    }
    if roh:
        # Was das Modell (bzw. das Label) wirklich gelesen hat — damit die
        # Abschwächung nachvollziehbar und `nachziehen` idempotent bleibt.
        eintrag["roh_ergebnis"] = roh
    if stand["stufe"] == "protokoll":
        eintrag["beleg"] = urteil.get("beleg") or ""
        eintrag["pdf_url"] = quelle.get("pdf_url")
        eintrag["model"] = model
    return eintrag


def nachziehen(records: list, artefakt: dict) -> int:
    """Die DETERMINISTISCHEN Regeln auf den gespeicherten Bestand neu anwenden.

    Das Urteil des Modells ist teuer und wird gecacht; alles, was daraus
    abgeleitet wird (heute: die Vorberatungs-Abschwächung), ist eine reine
    Funktion und darf sich ändern, ohne einen einzigen Aufruf zu kosten.
    Verändert `artefakt` in-place und gibt die Zahl der geänderten Einträge
    zurück; ein zweiter Lauf ändert nichts mehr (`roh_ergebnis` hält das
    ursprüngliche Urteil fest).
    """
    status = artefakt.get("status") or {}
    n = 0
    for rec in records:
        eintrag = status.get(rec.get("id"))
        if not eintrag:
            continue
        if eintrag.get("ergebnis") == "unklar":
            # Ein unklares Protokoll-Urteil weicht dem RIS-Vermerk, sobald es
            # einen gibt (s. `label_stand`) — ohne Modellaufruf.
            vermerk = label_stand(rec, eintrag.get("fingerprint"),
                                  nicht_aelter_als=eintrag.get("sitzungsdatum") or "9999")
            if vermerk:
                status[rec.get("id")] = baue_eintrag(
                    vermerk, klassifiziere(rec, vermerk), model=None,
                    now=eintrag.get("klassifiziert_am"), rec=rec)
                n += 1
            continue
        roh = eintrag.get("roh_ergebnis") or eintrag.get("ergebnis")
        neu_erg, neu_roh = _abgeschwaecht(roh, rec, eintrag.get("sitzungsdatum"))
        if neu_erg == eintrag.get("ergebnis") and \
                (neu_roh or None) == (eintrag.get("roh_ergebnis") or None):
            continue
        eintrag["ergebnis"] = neu_erg
        if neu_roh:
            eintrag["roh_ergebnis"] = neu_roh
        else:
            eintrag.pop("roh_ergebnis", None)
        n += 1
    return n


def _write_entry(s3, id_: str, eintrag: dict, log=print) -> None:
    """Einen Eintrag verlustfrei in data/beschluss-status.json schreiben.

    Read-merge-write MIT Precondition (Muster `build_summaries._write_entry`):
    frisch lesen, nur unseren Eintrag setzen, mit `if_generation_match` der
    gelesenen Generation schreiben. Schreibt ein fremder Prozess dazwischen
    (der stündliche Job trifft einen lokalen Backfill — genau das ist am
    2026-08-21 bei summaries.json passiert), antwortet GCS mit 412 oder — wenn
    die gelesene Generation zwischen Metadaten und Download verschwindet — mit
    404. Beides ist ein Rennen und kein Fehler: neu lesen und mergen.
    """
    last = None
    for _ in range(STORE_WRITE_RETRIES):
        try:
            fresh, generation = s3util.get_json_with_generation(
                s3, STATUS_KEY, default=None)
            merged = fresh if isinstance(fresh, dict) and fresh.get("status") \
                else leeres_artefakt()
            merged["version"] = ARTEFAKT_VERSION
            merged["arten"] = sorted(beschluss_prompt.STATUS_ARTEN)
            merged.setdefault("status", {})[id_] = eintrag
            s3util.put_bytes(
                s3, STATUS_KEY,
                json.dumps(merged, ensure_ascii=False, indent=1).encode("utf-8"),
                content_type="application/json; charset=utf-8",
                cache_control="public, max-age=300",
                if_generation_match=generation)
            return
        except gexc.PreconditionFailed as exc:
            last = exc
            log("[status] beschluss-status.json parallel geändert "
                "-> erneut lesen+mergen")
        except gexc.NotFound as exc:
            last = exc
            log("[status] beschluss-status.json unter uns ersetzt "
                "-> erneut lesen+mergen")
    raise RuntimeError(
        f"beschluss-status.json: Schreib-Konflikt nach {STORE_WRITE_RETRIES} "
        f"Versuchen nicht auflösbar") from last


def _write_artefakt(s3, artefakt: dict, log=print) -> None:
    """Das GANZE Artefakt schreiben (nur für `nachziehen`, das jeden Eintrag
    anfassen kann). Ohne Precondition: die Nachzieh-Regeln sind rein und
    idempotent, ein paralleler Schreiber verliert dadurch höchstens eine
    Abschwächung, die der nächste Lauf ohnehin erneut anwendet."""
    s3util.put_bytes(
        s3, STATUS_KEY,
        json.dumps(artefakt, ensure_ascii=False, indent=1).encode("utf-8"),
        content_type="application/json; charset=utf-8",
        cache_control="public, max-age=300")


def lade_artefakt(s3) -> dict:
    daten = s3util.get_json(s3, STATUS_KEY, default=None)
    if not isinstance(daten, dict) or not isinstance(daten.get("status"), dict):
        return leeres_artefakt()
    return daten


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def run(s3=None, *, records=None, index=None, limit=None, slug=None,
        dry_run=False, backend=None, model=None, llm_aufruf=None, now=None,
        log=print) -> dict:
    """Klassifiziert die Vorlagen mit neuem/geändertem Beratungsstand.

    records/index/llm_aufruf/now sind injizierbar (Tests); im Betrieb kommen
    sie aus explorer.json bzw. dem Fundstellen-Index. Schreibt nach JEDEM
    Erfolg (crash-sicher); Modellfehler werden gezählt und beim nächsten Lauf
    erneut versucht.

    Ein `unklar` ist KEIN Fehler und wird gespeichert: der Auszug trägt dann
    kein lesbares Ergebnis, und ihn Stunde um Stunde erneut zu bezahlen ändert
    daran nichts. Ein neuer Versuch kommt erst mit einem neuen Auszug oder
    einem Bump von `beschluss_prompt.SCHEMA_VERSION`.
    """
    s3 = s3 or s3util.get_client()
    if records is None:
        records = ftidx._load_explorer()
    if slug:
        records = [r for r in records if r.get("slug") == slug]
    if index is None:
        index = protokollauszug.lade_index(s3)
    now = now or _now_iso()
    model = model or llm.modell("beschluss")

    artefakt = lade_artefakt(s3)
    # Erst die deterministischen Regeln auf den Bestand nachziehen (kostenlos),
    # dann auswählen. Sonst schleppte eine Regeländerung den alten Stand so
    # lange mit, bis die Vorlage zufällig ohnehin neu klassifiziert wird.
    geaendert = nachziehen(records, artefakt)
    if geaendert and not dry_run:
        _write_artefakt(s3, artefakt)
        log(f"[status] {geaendert} Einträge nachgezogen (ohne Modellaufruf)")
    todo = pending(records, artefakt, index)
    stats = {"pending": len(todo), "klassifiziert": 0, "protokoll": 0,
             "beratungsfolge": 0, "unklar": 0, "nachgezogen": geaendert,
             "errors": 0}
    if limit:
        todo = todo[:limit]

    def arbeit(paar):
        """Im Pool (llm_pool): das Urteil je Vorlage. Der einzige teure Teil ist
        `klassifiziere` auf der Protokoll-Stufe; der Rückfall auf den RIS-Vermerk
        ist eine reine Tabellen-Zuordnung und läuft gleich mit. Zählen, loggen
        und schreiben macht die Schleife unten im Hauptthread."""
        rec, stand = paar
        try:
            urteil = klassifiziere(rec, stand, llm_aufruf=llm_aufruf,
                                   model=model, backend=backend)
        except llm.LLMError as exc:
            # Als Wert zurück: ein Item-Fehler kippt nie die Nachbarn.
            return {"fehler": exc}
        if urteil["ergebnis"] == "unklar" and stand["stufe"] == "protokoll":
            vermerk = label_stand(
                rec, stand["fingerprint"],
                nicht_aelter_als=stand["quelle"].get("sitzungsdatum") or "9999")
            if vermerk:
                stand, urteil = vermerk, klassifiziere(rec, vermerk)
        return {"stand": stand, "urteil": urteil}

    with llm_pool.geordnet(arbeit, todo) as ergebnisse:
        for (rec, _), erg in ergebnisse:
            if "fehler" in erg:
                stats["errors"] += 1
                log(f"[status]  ERROR  {rec.get('id')}: {erg['fehler']}")
                continue
            stand, urteil = erg["stand"], erg["urteil"]
            stats["klassifiziert"] += 1
            stats[stand["stufe"]] += 1
            if urteil["ergebnis"] == "unklar":
                stats["unklar"] += 1
            log(f"[status]  ok     {rec.get('id')}  "
                f"{urteil['ergebnis']}/{urteil['mehrheit']} ({stand['stufe']})")
            if not dry_run:
                # Im Hauptthread, nicht im Pool: s. llm_pool (Schreibrate je
                # GCS-Objekt, Konflikt-Runden von `_write_entry`).
                _write_entry(s3, rec.get("id"),
                             baue_eintrag(stand, urteil, model=model, now=now,
                                          rec=rec),
                             log=log)
    return stats


def stichprobe(s3, n: int = 20, seed: int = None, log=print) -> int:
    """Zufällige Einträge zur Handkontrolle ausgeben.

    Der Beleg ist das ganze Werkzeug: er steht wörtlich im Protokoll, also ist
    jede Zeile in Sekunden gegen das PDF prüfbar. Genau so lief die Kontrolle
    des Protokoll-Backfills am 2026-08-21."""
    eintraege = list((lade_artefakt(s3).get("status") or {}).items())
    if not eintraege:
        log("[status] noch keine Einträge")
        return 1
    rng = random.Random(seed)
    for vid, e in rng.sample(eintraege, min(n, len(eintraege))):
        log(f"\n{vid}  [{e.get('stufe')}]  {e.get('ergebnis')} / {e.get('mehrheit')}"
            f"\n  {e.get('gremium')}, {e.get('sitzungsdatum')}"
            f"\n  Beleg: {e.get('beleg') or '—'}"
            f"\n  {e.get('pdf_url') or ''}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Beschluss-Status je Vorlage feststellen und pflegen.")
    ap.add_argument("--limit", type=int, default=None,
                    help="Höchstens N Vorlagen pro Lauf.")
    ap.add_argument("--slug", default=None, help="Nur diese Kommune.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Nichts schreiben (nur zählen).")
    ap.add_argument("--backend", default=None, choices=list(llm.BACKENDS),
                    help="LLM-Backend. Ohne Angabe entscheidet ABO_LLM bzw. der "
                         "Default 'claude' (lokal kostenneutral). Der Cloud-Job "
                         "setzt hart 'openai' — dort gibt es kein claude-CLI.")
    ap.add_argument("--nachziehen", action="store_true",
                    help="NUR die deterministischen Regeln neu anwenden "
                         "(kein Modellaufruf, keine Kosten).")
    ap.add_argument("--stichprobe", type=int, metavar="N", default=None,
                    help="NUR N zufällige Einträge zur Handkontrolle ausgeben.")
    args = ap.parse_args()

    if args.stichprobe:
        return stichprobe(s3util.get_client(), args.stichprobe)
    if args.nachziehen:
        s3 = s3util.get_client()
        artefakt = lade_artefakt(s3)
        n = nachziehen(ftidx._load_explorer(), artefakt)
        if n:
            _write_artefakt(s3, artefakt)
        print(f"[status] {n} Einträge nachgezogen", flush=True)
        return 0
    stats = run(limit=args.limit, slug=args.slug, dry_run=args.dry_run,
                backend=args.backend)
    print(f"[status] fertig: {stats}", flush=True)
    return 1 if stats["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
