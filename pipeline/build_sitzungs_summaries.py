"""Die Sitzungsvorschau aus der Einladung (data/sitzungs-summaries.json).

Ein eigener Pass neben `build_summaries`, bewusst kein Zweig darin:

- Eine Einladung ist KEINE Vorlage. Sie trägt keine `vorlagenart`, steht nicht
  in `explorer.json` und hat weder Beratungsfolge noch Protokollauszug — die
  drei Dinge, an denen `build_summaries.run` von oben bis unten hängt.
- Sie beschreibt eine KÜNFTIGE Sitzung. Der journalistische Wert ist der
  Relevanz-Radar („worüber wird nächste Woche gestritten"), nicht die
  Zusammenfassung eines Sachverhalts.
- Sie hat eine eigene Failure-Domain und einen eigenen Deadman: ein OpenAI-
  Ausfall hier darf den Vorlagen-Pass nicht mitreissen und umgekehrt.

Geteilt wird trotzdem alles, was sich teilen lässt: der Sidecar-Leser aus
`build_summaries`, die Key-Ableitung aus `build_fulltext_db` (die EINZIGE
Stelle, an der ein Sitzungs-Sidecar-Key entsteht), der CAS-Schreibweg aus
`s3util` und das Modell samt Deckel aus `openai_summary.generate_from_input`.

Vier Regeln, die man dem Code sonst nicht ansieht:

1. **Der Schlüssel ist die SITZUNG, nicht das Dokument.** Die Ausgabe ist eine
   Vorschau je Sitzung; mehrere Einladungs-PDFs (Nachtrag, zweite Ausfertigung)
   gehen gemeinsam in einen Input. Die Sitzungsseite und der Heute-Feed
   adressieren ohnehin über die Sitzungs-Id.
2. **Der Fingerprint ignoriert die Tagesordnung.** Der Sitzungskalender-Job
   schreibt `tops`/`tops_stand` mehrmals täglich; hinge die Neuerzeugung daran,
   erzeugte dieser Pass bis zu 795 Vorschauen pro Tag neu. Er hängt am Termin
   und an der Menge der Einladungs-Dokumente — eine Verschiebung und ein
   Nachtrag lösen aus, ein Kalenderlauf nicht. Die Vorschau beschreibt damit
   ausdrücklich den Stand der EINLADUNG; die Ansicht sagt das auch so.
3. **Der Lauf-Deckel zählt Modellaufrufe, nicht Kandidaten.** Anders als
   `build_summaries.pending()[:limit]`: dort brauchen übersprungene Records den
   Deckel auf. Stünden hier 25 Bild-Scans am Kopf der Liste, entstünde nie eine
   Vorschau und der Deadman meldete trotzdem „gesund".
4. **`zu_kurz` wird GESPEICHERT, `kein Text` nicht.** Ein 150-Zeichen-
   Anschreiben („Sie werden eingeladen, Tagesordnung siehe Anlage") wird durch
   einen zweiten Modellaufruf nicht länger, kostet aber jede Stunde erneut
   (dieselbe Abwägung wie `unklar` beim Beschluss-Status). Ein fehlendes
   Sidecar dagegen kommt per Document AI nach und bleibt deshalb offen.
"""
import argparse
import datetime as dt
import hashlib
import json
import os

import build_fulltext_db as ftidx
import build_summaries
import healthcheck
import llm_pool
import openai_summary
import s3util
import summary_prompt

ARTEFAKT_KEY = "data/sitzungs-summaries.json"

# Der publizierte Prompt — das Gegenstück zu `data/summary-prompt.json`, aber
# bewusst eine EIGENE Datei. Der Einladungs-Prompt steht nicht in der
# Vorlagen-Registry `PROMPTS` (eine Einladung hat keine `vorlagenart`), er hat
# seine eigene Version, und zwei Jobs sollen nicht dieselbe Datei schreiben.
# Die Oberfläche liest ihn, damit ein "Neu erstellen" auf der Sitzungsseite mit
# demselben Prompt, demselben Modell und denselben Rahmen arbeitet wie dieser
# Pass — statt eine TS-Kopie zu pflegen, die still auseinanderläuft.
PROMPT_ARTIFACT_KEY = "data/sitzungs-prompt.json"

# Eigene Version, entkoppelt von summary_prompt.PROMPT_VERSION: der
# Einladungs-Prompt ändert sich unabhängig von der Vorlagen-Registry.
PROMPT_VERSION = "einladung-v1-2026-09-16"

# Rollierendes Fenster über das SITZUNGSDATUM. Default 0 = Pass AUS.
#
# Bewusst umgekehrt zu `build_summaries.MAX_ALTER_TAGE`, wo 0 „keine Bremse"
# heisst: dort war das Feature schon live, als die Bremse dazukam. Hier wäre
# ein vergessenes Env der stille Erstlauf über alle 1.319 Einladungen. Die
# CLAUDE.md-Regel „eine Bremse muss dauerhaft am Job hängen" ist nur mit einem
# kostenfreien Default zu erfüllen.
FENSTER_TAGE = int(os.environ.get("SITZUNGS_SUMMARY_FENSTER_TAGE", "0"))

# Modellaufrufe je Lauf. Wie beim Vorlagen-Pass ein Deckel im geteilten
# Job-Budget, nicht eine Kostengrenze.
MAX_PRO_LAUF = int(os.environ.get("SITZUNGS_SUMMARY_MAX_PRO_LAUF", "25"))

# Ab wie vielen Zeichen ein Einladungstext überhaupt eine Vorschau trägt.
# Unter 200 Nicht-Whitespace-Zeichen schreibt `pdftext` gar kein Sidecar
# (ocr_pending); dazwischen liegt das reine Anschreiben ohne Tagesordnung, aus
# dem das Modell nur halluzinieren kann.
MIN_ZEICHEN = int(os.environ.get("SITZUNGS_SUMMARY_MIN_ZEICHEN", "400"))

DOKTYP = "einladung"

# Die Antwort, mit der das Modell abwinkt: die Tagesordnung traegt kein einziges
# Thema mit Publikumsinteresse (Ausgang im EINLADUNG_PROMPT). Sie wird als
# Marker gespeichert, nicht als Vorschau — und wie `zu_kurz` nie erneut gefragt.
#
# Warum es den Ausgang ueberhaupt braucht (Abnahme 2026-09-16):
# ohne ihn fuellt das Modell die Vorschau mit genau dem administrativen
# Rauschen, das es ausblenden soll, macht den einzigen nichtoeffentlichen Punkt
# zur Nachricht und erfindet eine Begruendung dafuer. Hausregel: lieber
# schweigen als raten.
KEINE_VORSCHAU = "KEINE VORSCHAU"


def build_prompt_artifact() -> dict:
    """Der Inhalt von `data/sitzungs-prompt.json`: Prompt, Rahmen und
    Modell-Konfig, 1:1 aus den Python-Quellen."""
    return {
        "prompt_version": PROMPT_VERSION,
        # ABWÄRTSKOMPATIBEL gefüllt (Muster build_summaries): ein Leser, der den
        # Platzhalter nicht kennt, schickt nicht "{GEBIET}" wörtlich ans Modell.
        "prompt": (summary_prompt.EINLADUNG_PROMPT or "").replace(
            summary_prompt.GEBIET_PLATZHALTER, summary_prompt.GEBIET_DEFAULT),
        # Die Vorlage MIT Platzhalter plus die Karte — damit setzt die
        # Oberfläche dieselbe Region ein wie dieser Pass.
        "prompt_template": summary_prompt.EINLADUNG_PROMPT,
        "gebiete": dict(summary_prompt.GEBIETE),
        "gebiet_unbekannt": summary_prompt.GEBIET_UNBEKANNT,
        "gebiet_platzhalter": summary_prompt.GEBIET_PLATZHALTER,
        # Die Rahmen des Modell-Inputs (s. summary_prompt.build_einladung_input).
        # Ohne sie baute die Oberfläche einen anderen Input als der Nachtlauf.
        "input_prefix": summary_prompt.EINLADUNG_PREFIX,
        "input_suffix": summary_prompt.EINLADUNG_SUFFIX,
        "max_einladungen": summary_prompt.MAX_EINLADUNGEN,
        "model": openai_summary._model(),
        "reasoning_effort": openai_summary._reasoning_effort(),
        "max_completion_tokens": openai_summary.MAX_COMPLETION_TOKENS,
    }


def _write_prompt_artifact(s3) -> None:
    s3util.put_bytes(
        s3, PROMPT_ARTIFACT_KEY,
        json.dumps(build_prompt_artifact(), ensure_ascii=False,
                   indent=2).encode("utf-8"),
        content_type="application/json; charset=utf-8",
        cache_control="public, max-age=300",
    )


def _winkt_ab(antwort: str) -> bool:
    """Ist das die Abwink-Antwort? Punkt, Anfuehrung und Rand sind egal.

    Bewusst als GANZE Antwort gepruefte Gleichheit, nicht als Substring: eine
    echte Vorschau, die den Begriff nur erwaehnt, bleibt eine Vorschau."""
    roh = (antwort or "").strip().strip('".\u201e\u201c\u00bb\u00ab \t\n')
    return roh.upper() == KEINE_VORSCHAU


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _heute() -> str:
    return dt.date.today().isoformat()


def im_fenster(sitzungen: list, fenster_tage, *, heute: str) -> list:
    """Sitzungen, deren Termin höchstens `fenster_tage` zurückliegt.

    Künftige Termine sind immer drin — sie sind der eigentliche Zweck.
    `0`/`None` schaltet den Pass ab (s. FENSTER_TAGE).

    Eine Sitzung OHNE lesbares Datum fällt raus. Das weicht von
    `build_summaries.juenger_als` ab, wo ein fehlendes Datum drin bleibt: dort
    führen zwei ganze RIS-Familien kein Freigabedatum, hier ist das
    Sitzungsdatum die Identität des Termins. Eine Vorschau auf „irgendwann"
    hat keinen Wert, und im Radar (`anstehendeSitzungen`) taucht sie nie auf.
    """
    if not fenster_tage or fenster_tage <= 0:
        return []
    grenze = (dt.date.fromisoformat(heute)
              - dt.timedelta(days=fenster_tage)).isoformat()
    return [s for s in sitzungen
            if len((s.get("sitzungsdatum") or "")[:10]) == 10
            and s["sitzungsdatum"][:10] >= grenze]


def _sidecar(url: str, slug: str) -> str:
    """Text-Sidecar-Key eines Sitzungs-PDFs aus seiner öffentlichen URL.

    Byte-genau dieselbe Ableitung, mit der `build_fulltext_db` das Sidecar
    schreibt (`_session_docid` + `_text_key`) — eine eigene Variante hier hiesse
    „kein Text" statt Vorschau, ohne Fehler und ohne Log.
    """
    key = (url or "").split(f"/{slug}/", 1)
    if len(key) != 2:
        return ""
    return ftidx._text_key(slug, ftidx._session_docid(f"{slug}/{key[1]}", slug))


def fingerprint(sitzung: dict, docs: list) -> str:
    """Kurzform des Stands, mit dem der letzte Lauf gearbeitet hat.

    Termin + Menge der Einladungs-Dokumente. Ausdrücklich OHNE `tops` — s.
    Regel 2 im Modul-Docstring."""
    roh = "|".join([(sitzung.get("sitzungsdatum") or "")[:10]]
                   + sorted(d["text_key"] for d in docs))
    return hashlib.sha1(roh.encode("utf-8")).hexdigest()[:16]


def kandidaten(sitzungen: list) -> list:
    """Die Sitzungen mit mindestens einer Einladung, als Arbeitspakete.

    Nichtöffentliche Sitzungen (`oeffentlich == 0`) bleiben draussen: ihre
    Einladung nennt nur Überschriften („Grundstücksangelegenheit"), daraus wird
    keine Vorschau. `oeffentlich is None` ist KEINE Aussage über die Sitzung —
    die meisten Adapter füllen das Feld gar nicht — und zählt deshalb als
    öffentlich (im Zweifel zeigen, nicht verstecken).
    """
    out = []
    for s in sitzungen:
        if s.get("oeffentlich") == 0:
            continue
        slug = s.get("slug") or ""
        docs = []
        for d in (s.get("dokumente") or []):
            if d.get("doktyp") != DOKTYP or not d.get("url"):
                continue
            key = _sidecar(d["url"], slug)
            if key:
                docs.append({"text_key": key, "url": d["url"],
                             "label": d.get("label") or ""})
        if docs:
            out.append({"sitzung": s, "docs": docs,
                        "fingerprint": fingerprint(s, docs)})
    return out


def pending(kandidaten_: list, store: dict) -> list:
    """Die Sitzungen, die dieser Lauf zusammenfasst.

    Ohne Eintrag oder mit überholtem Fingerprint — und zwar **die nächste
    Sitzung zuerst**. Der Vorlagen-Pass reiht „fehlend vor veraltet"; hier ist
    Zeitnähe das Kriterium, weil eine Vorschau nach der Sitzung wertlos ist.
    Ein `zu_kurz`-Marker mit gleichem Fingerprint gilt als erledigt (Regel 4).
    """
    offen = []
    for k in kandidaten_:
        alt = store.get(k["sitzung"].get("id")) or {}
        if alt.get("fingerprint") == k["fingerprint"] and (
                alt.get("text", "").strip() or alt.get("uebersprungen")):
            continue
        offen.append(k)
    return sorted(offen, key=lambda k: (k["sitzung"].get("sitzungsdatum") or "",
                                        k["sitzung"].get("id") or ""))


def lauf_gesund(stats: dict) -> bool:
    """Darf dieser Lauf den Deadman pingen?

    Nichts zu tun ist gesund (Leerphasen sind hier normal — an einem Montag
    ohne neue Einladung passiert schlicht nichts). Ein versuchter Lauf ohne
    eine einzige Antwort ist es nicht: genau so sieht „beide OpenAI-Keys tot"
    aus, und das ist der Ausfall, den dieser Ping fangen soll.
    """
    if stats.get("aus"):
        # Ein abgeschalteter Pass meldet KEINE Gesundheit. Faellt
        # SITZUNGS_SUMMARY_FENSTER_TAGE weg (vergessenes Env, frisch deployter
        # Job), stuende der Pass sonst still und der Deadman bliebe gruen —
        # exakt die Defektform, die er fangen soll. Wer ihn bewusst abschaltet,
        # pausiert den Check; ein gefaelschter Ping ist die falsche Antwort.
        return False
    return stats.get("errors", 0) == 0


def _speichere(s3, sid: str, eintrag: dict, log=print) -> None:
    def mutator(alt):
        neu = dict(alt or {})
        neu[sid] = eintrag
        return neu

    s3util.cas_update(s3, ARTEFAKT_KEY, mutator, default={},
                      cache_control="public, max-age=300", log=log)


def run(s3=None, *, sitzungen=None, limit=None, slug=None, dry_run=False,
        now=None, heute=None, generate=None, log=print) -> dict:
    """Erzeugt fehlende und überholte Sitzungsvorschauen.

    sitzungen/generate/now/heute sind injizierbar (Tests); im Betrieb kommen sie
    aus sitzungen.json bzw. openai_summary. Schreibt nach JEDEM Erfolg
    (crash-sicher). Gibt Statistik zurück.
    """
    leer = {"aus": True, "kandidaten": 0, "pending": 0, "versucht": 0,
            "generated": 0, "zu_kurz": 0, "kein_thema": 0,
            "skipped_no_text": 0, "errors": 0, "ohne_datum": 0}
    if not FENSTER_TAGE or FENSTER_TAGE <= 0:
        # VOR jedem I/O: sitzungen.json ist 8 MB. Sie stündlich zu laden, nur
        # um danach festzustellen, dass der Pass aus ist, wäre ein stiller
        # Dauer-Download im Job.
        return leer
    if not summary_prompt.EINLADUNG_PROMPT:
        # Ohne hinterlegten Einladungs-Prompt bleibt der Pass aus, auch mit
        # gesetztem Fenster (s. summary_prompt, Abschnitt Sitzungsvorschau).
        log("[sitzungs-summaries] kein Einladungs-Prompt hinterlegt, Pass aus")
        return leer
    s3 = s3 or s3util.get_client()
    if sitzungen is None:
        sitzungen = ftidx._load_sitzungen()
    generate = generate or openai_summary.generate_from_input
    if not dry_run:
        # Prompt/Modell-Konfig für das "Neu erstellen" der Oberfläche
        # mitpublizieren (idempotent, winzig; hält das Artefakt automatisch
        # aktuell — dieselbe Regel wie in build_summaries.run).
        _write_prompt_artifact(s3)
    now = now or _now_iso()
    heute = heute or _heute()
    limit = MAX_PRO_LAUF if limit is None else limit

    ohne_datum = sum(1 for s in sitzungen
                     if any(d.get("doktyp") == DOKTYP
                            for d in (s.get("dokumente") or []))
                     and len((s.get("sitzungsdatum") or "")[:10]) != 10)
    im = im_fenster(sitzungen, FENSTER_TAGE, heute=heute)
    if slug:
        slugs = {t.strip() for t in slug.split(",") if t.strip()}
        im = [s for s in im if s.get("slug") in slugs]
    kand = kandidaten(im)
    store = s3util.get_json(s3, ARTEFAKT_KEY, default={}) or {}
    todo = pending(kand, store)

    stats = {"aus": False, "kandidaten": len(kand), "pending": len(todo),
             "versucht": 0,
             "generated": 0, "zu_kurz": 0, "kein_thema": 0,
             "skipped_no_text": 0, "errors": 0, "ohne_datum": ohne_datum}
    log(f"[sitzungs-summaries] Fenster {FENSTER_TAGE} Tage: "
        f"{len(kand)} Sitzungen mit Einladung, {len(todo)} offen"
        + (f", {ohne_datum} ohne Termin übersprungen" if ohne_datum else ""))

    # Erst auswählen, dann fragen. Der Deckel zählt Modellaufrufe (Regel 3),
    # und ob ein Kandidat einen braucht, zeigt erst sein Sidecar — die Auswahl
    # bleibt deshalb seriell und liest genau so weit wie früher. Parallel
    # laufen danach nur die Modellaufrufe (llm_pool); verbucht wird wieder in
    # der Reihenfolge von `todo`, damit Log und Schreibfolge dieselben sind wie
    # im seriellen Lauf.
    plan = []
    versucht = 0
    for k in todo:
        if versucht >= limit:
            break
        s = k["sitzung"]
        texte = []
        for d in k["docs"]:
            t = build_summaries._read_text(s3, d["text_key"])
            if t.strip():
                texte.append((d["label"], t))
        if not texte:
            # Noch kein (OCR-)Text -> offen lassen, der nächste Lauf holt es.
            plan.append((k, "kein_text", None))
            continue
        # Nicht-Whitespace-Zeichen, wie `pdftext.is_usable` zählt: eine
        # Bekanntmachung besteht zur Hälfte aus Einrückung und Leerzeilen.
        if sum(len("".join(t.split())) for _, t in texte) < MIN_ZEICHEN:
            plan.append((k, "zu_kurz", None))
            continue
        modell_input = summary_prompt.build_einladung_input(
            texte, kommune=s.get("kommune") or s.get("stadt"),
            gremium=s.get("gremium"), sitzungsdatum=s.get("sitzungsdatum"),
            slug=s.get("slug"))
        versucht += 1
        plan.append((k, "dry_run" if dry_run else "modell", modell_input))

    def arbeit(schritt):
        """Im Pool: nur der Modellaufruf. Ein OpenAIError kommt als Wert
        zurück, damit er die Nachbarn nicht kippt."""
        _, art, modell_input = schritt
        if art != "modell":
            return None
        try:
            return {"text": generate(modell_input)}
        except openai_summary.OpenAIError as exc:
            return {"fehler": exc}

    with llm_pool.geordnet(arbeit, plan) as ergebnisse:
        for (k, art, _), erg in ergebnisse:
            s = k["sitzung"]
            sid = s.get("id")
            if art == "kein_text":
                stats["skipped_no_text"] += 1
                continue
            if art == "zu_kurz":
                stats["zu_kurz"] += 1
                log(f"[sitzungs-summaries]  zu kurz  {sid}")
                if not dry_run:
                    _speichere(s3, sid, {"uebersprungen": "zu_kurz",
                                         "fingerprint": k["fingerprint"],
                                         "geprueft_am": now}, log=log)
                continue
            stats["versucht"] += 1
            if art == "dry_run":
                log(f"[sitzungs-summaries]  dry-run  {sid}")
                continue
            if "fehler" in erg:
                stats["errors"] += 1
                log(f"[sitzungs-summaries]  ERROR  {sid}: {erg['fehler']}")
                continue
            text = erg["text"]
            if _winkt_ab(text):
                stats["kein_thema"] += 1
                log(f"[sitzungs-summaries]  kein Thema  {sid}")
                _speichere(s3, sid, {"uebersprungen": "kein_thema",
                                     "fingerprint": k["fingerprint"],
                                     "geprueft_am": now}, log=log)
                continue
            stats["generated"] += 1
            log(f"[sitzungs-summaries]  ok     {sid}")
            _speichere(s3, sid, {
                "text": text,
                "model": openai_summary._model(),
                "generated_at": now,
                "prompt_version": PROMPT_VERSION,
                "fingerprint": k["fingerprint"],
                "sitzungsdatum": (s.get("sitzungsdatum") or "")[:10] or None,
                "quellen": [{"url": d["url"], "label": d["label"]} for d in k["docs"]],
            }, log=log)
    return stats


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=None,
                    help=f"Modellaufrufe je Lauf (Default {MAX_PRO_LAUF})")
    ap.add_argument("--slug", help="nur diese Kommunen (komma-getrennt)")
    ap.add_argument("--dry-run", action="store_true",
                    help="nur zählen — anders als build_summaries --dry-run "
                         "wird das Modell NICHT gerufen")
    args = ap.parse_args()
    stats = run(limit=args.limit, slug=args.slug, dry_run=args.dry_run)
    print(f"[sitzungs-summaries] {stats}  ({PROMPT_VERSION})", flush=True)
    if lauf_gesund(stats):
        healthcheck.ping_success("sitzungs_summaries")


if __name__ == "__main__":
    main()
