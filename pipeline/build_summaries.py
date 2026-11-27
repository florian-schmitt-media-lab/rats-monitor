"""Entkoppelter Pass, der für jede unterstützte Vorlagenart eine redaktionelle
Kurzzusammenfassung per OpenAI (gpt-6-luna) erzeugt und in data/summaries.json
(public-read) pflegt.

Muster wie build_fulltext_db.py / ocr_backfill.py: liest data/explorer.json,
filtert die Vorlagen mit registriertem Prompt (summary_prompt.prompt_for; Anträge,
Änderungsanträge, Beschlussvorlagen), zieht deren bereits extrahierten Text-Sidecar
(<slug>/text/<docid>.txt), ruft OpenAI mit dem prompt-je-Vorlagenart und merged das
Ergebnis idempotent (read-merge-write per id) in data/summaries.json. Fehler
(OpenAI/Netz) werden gezählt und beim nächsten Lauf erneut versucht — es wird nie
eine leere Zusammenfassung gespeichert.

Seit v7 (2026-08-21) gibt es einen zweiten Anlass zu generieren: Eine
Beschlussvorlage, deren Beratungsergebnis inzwischen protokolliert vorliegt, wird
mit dem Protokollauszug NEU zusammengefasst — aus "soll beschließen" wird "hat
beschlossen". Den Auszug findet protokollauszug.py (Fundstellen-Index über die
Sitzungsprotokolle, NICHT über beratungen[].beschluss — das Feld friert beim
Erst-Scrape ein); ob eine gespeicherte Zusammenfassung überholt ist, entscheidet
der Fingerprint in ihrem Feld `stand`.

Aufruf: in-process aus scrape_incremental (run(s3=...) nach dem Fulltext-Append)
sowie als Standalone-CLI (Backfill).
"""

import argparse
import datetime as dt
import json
import os

from google.api_core import exceptions as gexc

import build_fulltext_db as ftidx
import build_markup
import llm_pool
import openai_summary
import pdfmarkup
import protokollauszug
import s3util
import summary_prompt

SUMMARIES_KEY = "data/summaries.json"
# Prompt/Modell-Konfig als publiziertes Daten-Artefakt (public-read): die
# Frontend-Regenerierung ("Erneut erstellen"-Button) liest Prompt + Modell von
# hier, statt sie als TS-Port zu duplizieren — die Python-Seite bleibt die
# einzige Quelle, eine Prompt-Änderung braucht keinen Frontend-Deploy.
PROMPT_ARTIFACT_KEY = "data/summary-prompt.json"
# Der Zusatzkontext je Vorlage (Protokollauszüge bzw. Beratungsergebnis) als
# eigenes Artefakt — NICHT im summaries-Eintrag. Grund: data/summaries.json liest
# jede Seitenauslieferung, das Kontext-Artefakt nur die Regenerierungs-Route.
# Ohne dieses Artefakt regeneriert "Erneut erstellen" eine beschlossene Vorlage
# still mit dem Vorlagen-Prompt und wirft den Protokollauszug weg.
KONTEXT_ARTIFACT_KEY = "data/summary-kontext.json"
# Read-Merge-Write-Konflikte (fremder Schreiber zwischen GET und PUT) werden
# über die GCS-Generation erkannt und begrenzt oft neu versucht.
STORE_WRITE_RETRIES = 5
# Höchstens so viele Protokolle wertet EIN Lauf neu aus. Der Erstlauf hat gut
# 800 vor sich; ohne Deckel läge er quer im 900-s-Budget des stündlichen Jobs
# (ein Sidecar-Read dauert Bruchteile einer Sekunde, 800 davon aber nicht).
# Der Rest läuft in den Folgestunden nach — der Index ist idempotent. Als
# Env-Hebel wie FULLTEXT_MAX_EXTRACT, damit sich das Tempo ohne Redeploy
# drosseln lässt, falls der Job knapp wird.
MAX_NEUE_PROTOKOLLE = int(os.environ.get("SUMMARIES_MAX_PROTOKOLLE", "120"))


def text_key_for(rec: dict):
    """GCS-Key des Text-Sidecars des Antragstextes (deckungsgleich mit
    build_fulltext_db) oder None, wenn kein Dokument vorliegt."""
    doc = ftidx.vorlage_doc(rec)
    if not doc:
        return None
    docid = ftidx._docid_from_url(rec, doc)
    return ftidx._text_key(rec.get("slug") or "", docid)


def _has_summary(existing: dict, id_: str) -> bool:
    return bool((existing.get(id_) or {}).get("text", "").strip())


def stand_fuer(rec: dict, index: dict) -> dict:
    """Der Beratungsstand einer Vorlage: welcher Prompt gilt, welcher
    Zusatzkontext geht mit, und wie lässt sich beides wiedererkennen.

    Gibt {} zurück, solange kein Ergebnis vorliegt — dann bleibt alles beim
    Vorlagen-Prompt (Stufe 0). Reine Auswertung, kein I/O."""
    art = (rec.get("vorlagenart") or "").strip()
    if art not in summary_prompt.PROMPTS_PROTOKOLL:
        return {}
    fundstellen = protokollauszug.fundstellen_fuer(index, rec.get("id"))
    kontext = summary_prompt.ergebnis_kontext(rec, fundstellen)
    if not kontext:
        return {}
    behandelt = any(f.get("ergebnis") for f in fundstellen)
    return {
        "stufe": "protokoll" if behandelt else "beratungsfolge",
        "fingerprint": summary_prompt.ergebnis_fingerprint(rec, fundstellen),
        "prompt": summary_prompt.PROMPTS_PROTOKOLL[art],
        "kontext": kontext,
    }


def _veraltet(rec: dict, eintrag: dict, index: dict) -> bool:
    """Ist die gespeicherte Zusammenfassung vom Beratungsstand überholt?

    Ein Alt-Eintrag ohne Feld `stand` gilt als auf Stufe 0 erzeugt: ohne
    Ergebnis bleibt er unangetastet (sonst löste die Auslieferung eine
    Neuerzeugung des gesamten Bestands aus), mit Ergebnis wird er nachgezogen.
    Gleicher Stand heisst immer 'nichts tun' — sonst regenerierte der Lauf
    stündlich dieselbe Vorlage auf eigene Kosten."""
    stand = stand_fuer(rec, index)
    if not stand:
        return False
    return stand["fingerprint"] != (eintrag.get("stand") or {}).get("fingerprint")


def pending(records: list, existing: dict, index: dict = None) -> list:
    """Die Vorlagen, die dieser Lauf zusammenfasst.

    Zwei Gruppen, in dieser Reihenfolge:
      1. noch ohne (nicht-leere) Zusammenfassung — wie bisher, Vorlagenart mit
         registriertem Prompt (summary_prompt.prompt_for);
      2. mit Zusammenfassung, aber überholtem Beratungsstand.
    Die Reihenfolge ist Absicht: der Lauf-Deckel trifft sonst die frischen
    Vorlagen, während der Nachzieh-Bestand ihn Stunde um Stunde aufbraucht."""
    index = index or {}
    fehlend = [r for r in records
               if summary_prompt.prompt_for(r) is not None
               and not _has_summary(existing, r.get("id"))]
    veraltet = [r for r in records
                if _has_summary(existing, r.get("id"))
                and _veraltet(r, existing.get(r.get("id")) or {}, index)]
    return fehlend + veraltet


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()


def _read_text(s3, text_key: str) -> str:
    """Text-Sidecar aus GCS lesen ('' wenn nicht vorhanden/leer)."""
    if not text_key:
        return ""
    blob = s3.get_blob(text_key)
    if blob is None:
        return ""
    return blob.download_as_bytes().decode("utf-8", "replace")


def _volltext_fuer(s3, rec: dict) -> str:
    """Nur der Text von `_volltext_und_quelle` (Kompatibilität)."""
    return _volltext_und_quelle(s3, rec)[0]


def _volltext_und_quelle(s3, rec: dict) -> tuple:
    """Der Modell-Input einer Vorlage: Markup-Sidecar vor Klartext-Sidecar.

    Das Markup-Sidecar trägt `[fett]…[/fett]` und `[gestrichen]…[/gestrichen]`
    (build_markup.py). Für einen Änderungsantrag ist genau das die Nachricht:
    gestrichener Alt-Wortlaut gegen fett gesetzten Neu-Wortlaut. Im Klartext ist
    die Unterscheidung prinzipbedingt weg, und das Modell liest den gestrichenen
    Absatz als Forderung mit.

    Fehlt das Markup (Bild-Scan, Bestand vor dem Backfill, Extraktionsfehler),
    gilt der Klartext wie vor dem Feature — lieber die Zusammenfassung von
    gestern als gar keine. Denselben Rückfall macht der Frontend-Zwilling in
    `app/api/regenerate-summary/route.ts`, damit "Erneut erstellen" nicht mit
    einem anderen Input arbeitet als der Nachtlauf.

    Rückgabe: (text, quelle) mit quelle "vorlage" oder "anlagen" (s.
    `_anlagen_text`); die Quelle landet als `text_quelle` im Eintrag.
    """
    markup = _read_text(s3, build_markup.markup_key_for(rec))
    if markup.strip():
        return markup, "vorlage"
    haupt_key = text_key_for(rec)
    text = _read_text(s3, haupt_key)
    if text.strip() or not haupt_key:
        return text, "vorlage"
    anlagen = _anlagen_text(s3, rec, haupt_key)
    return (anlagen, "anlagen") if anlagen.strip() else ("", "vorlage")


# Sidecar-Keys, deren OCR geantwortet hat, aber keinen nutzbaren Text fand
# (`ocr_backfill.BLANK_KEYS_KEY`). Für `_anlagen_text` der Beleg, dass ein leeres
# Haupt-Sidecar ein Deckblatt ist und kein Scan, dessen OCR noch aussteht.
OCR_BLANK_KEY = "data/ocr-blank.json"

# Ab so vielen leeren OCR-Läufen gilt ein Key als gesichert textlos und wird nie
# wieder ge-OCR-t — Zwilling von `ocr_backfill.BLANK_PERMANENT_AFTER` (per Test
# gekoppelt; nicht importiert, damit der Summary-Pass Document AI nicht lädt).
# Darunter heilt sich die Liste selbst: der tägliche Recheck kann doch noch Text
# finden, und eine vorher aus den Anlagen gebaute Zusammenfassung würde danach
# nie erneuert (`pending()` kennt keinen neuen Input).
OCR_BLANK_BESTAETIGT = 2


def _ocr_blank(s3) -> set:
    """Die Keys, deren Leere die OCR dauerhaft bestätigt hat."""
    raw = _read_text(s3, OCR_BLANK_KEY)
    try:
        keys = (json.loads(raw) or {}).get("keys") or {} if raw.strip() else {}
    except ValueError:
        return set()
    return {k for k, n in keys.items()
            if isinstance(n, int) and n >= OCR_BLANK_BESTAETIGT}


def _anlagen_text(s3, rec: dict, haupt_key: str) -> str:
    """Der Text der Anlagen, wenn das Hauptdokument ein Deckblatt ist.

    Beispielhof reicht Anträge und Anfragen als einseitiges Deckblatt ein
    („Siehe beigefügte Anfrage der Mehrheitsgruppe"), der Inhalt ist die
    Anlage. Das Deckblatt hat unter 200 Zeichen, geht durch die OCR und kommt
    als „blank" zurück. Ohne diesen Rückfall blieb eine solche Vorlage für
    immer ohne Zusammenfassung (2026-09-23: 12 im Bestand, 10 aus Beispielhof).

    Gegriffen wird NUR mit dem OCR-Beleg: ein Bild-Scan, dessen OCR noch
    aussteht, hat ebenfalls ein leeres Sidecar, und aus Plänen und Gutachten
    der Anlagen entstünde eine falsche Zusammenfassung, die nach der OCR nie
    erneuert würde. Zwilling: `frontend/app/api/regenerate-summary/route.ts`."""
    if haupt_key not in _ocr_blank(s3):
        return ""
    teile = []
    for doc in ftidx.dokumente_mit_hauptpdf(rec):
        key = ftidx._text_key(rec.get("slug") or "", ftidx._docid_from_url(rec, doc))
        if key == haupt_key:
            continue
        text = _read_text(s3, key).strip()
        if text:
            teile.append(text)
    return "\n\n".join(teile)


def _write_entry(s3, id_: str, entry: dict, log=print) -> None:
    """Einen Eintrag verlustfrei in data/summaries.json schreiben.

    Read-Merge-Write MIT Precondition (Muster build_entities._write_raw):
    frisch lesen (inkl. GCS-Generation), nur unseren Eintrag setzen und mit
    if_generation_match der gelesenen Generation schreiben. Schreibt ein
    fremder Prozess (z. B. die Frontend-Regenerierung) zwischen GET und PUT,
    wirft GCS PreconditionFailed -> erneut lesen+mergen. Verschwindet die
    gelesene Generation zwischen Metadaten und Download (fremder Schreiber
    ersetzt die Datei), antwortet GCS stattdessen mit NotFound — auch das ist
    ein Rennen und kein Fehler, also ebenfalls neu lesen."""
    last = None
    for _ in range(STORE_WRITE_RETRIES):
        try:
            fresh, generation = s3util.get_json_with_generation(
                s3, SUMMARIES_KEY, default={})
            merged = dict(fresh or {})
            merged[id_] = entry
            s3util.put_bytes(
                s3, SUMMARIES_KEY,
                json.dumps(merged, ensure_ascii=False, indent=2).encode("utf-8"),
                content_type="application/json; charset=utf-8",
                cache_control="public, max-age=300",
                if_generation_match=generation,
            )
            return
        except gexc.PreconditionFailed as exc:
            last = exc
            log("[summaries] summaries.json parallel geändert "
                "-> erneut lesen+mergen")
        except gexc.NotFound as exc:
            # Das LESEN ist gescheitert, nicht das Schreiben: GCS lädt den
            # Inhalt zu der Generation, die das Metadaten-Lesen gemeldet hat.
            # Ersetzt ein fremder Schreiber die Datei genau dazwischen, ist
            # diese Generation weg und GCS antwortet 404 statt 412. Gemessen am
            # 2026-08-21 um 06:00 UTC: der stündliche Job traf den lokalen
            # Backfill und riss ihn mit einem Traceback ab. Dieselbe Antwort wie
            # bei 412 — die nächste Runde liest den frischen Stand.
            last = exc
            log("[summaries] summaries.json unter uns ersetzt "
                "-> erneut lesen+mergen")
    raise RuntimeError(
        f"summaries.json: Schreib-Konflikt nach {STORE_WRITE_RETRIES} "
        f"Versuchen nicht auflösbar") from last


def build_prompt_artifact() -> dict:
    """Der Inhalt von data/summary-prompt.json: Prompt-Registry + Modell-Konfig,
    1:1 aus den Python-Quellen (summary_prompt/openai_summary) — damit liest die
    Frontend-Regenerierung exakt das, womit auch dieser Pass generiert."""
    mit_default = lambda d: {
        art: text.replace(summary_prompt.GEBIET_PLATZHALTER,
                          summary_prompt.GEBIET_DEFAULT)
        for art, text in d.items()
    }
    return {
        "prompt_version": summary_prompt.PROMPT_VERSION,
        # ABWÄRTSKOMPATIBEL gefüllt, nicht als Vorlage: {GEBIET} ist seit v8
        # hier schon durch GEBIET_DEFAULT ersetzt. Ein Frontend, das den
        # Platzhalter nicht kennt, baut damit exakt den Input, den es bis v7
        # gebaut hat — statt "{GEBIET}" wörtlich ans Modell zu schicken.
        "prompts": mit_default(summary_prompt.PROMPTS),
        # Zweite Registry: der Prompt, sobald das Ergebnis protokolliert ist.
        # Additiv — ein älteres Frontend ignoriert unbekannte Felder und
        # regeneriert weiter mit `prompts`.
        "prompts_protokoll": mit_default(summary_prompt.PROMPTS_PROTOKOLL),
        # Die Vorlagen MIT Platzhalter plus die Gebietskarte. Damit setzt die
        # Frontend-Regenerierung dieselbe Region ein wie dieser Pass, statt die
        # Karte als TS-Kopie zu pflegen (Muster input_prefix/input_suffix).
        "prompt_templates": dict(summary_prompt.PROMPTS),
        "prompts_protokoll_templates": dict(summary_prompt.PROMPTS_PROTOKOLL),
        "gebiete": dict(summary_prompt.GEBIETE),
        # Für die Kopfzeile (summary_prompt.kopf_fuer) auf dem Weg "Neu
        # erstellen": frontend/lib/summary-input.vorlagenKopf.
        "kommunen_amtlich": dict(summary_prompt.KOMMUNEN_AMTLICH),
        "gebiet_unbekannt": summary_prompt.GEBIET_UNBEKANNT,
        "gebiet_platzhalter": summary_prompt.GEBIET_PLATZHALTER,
        "input_prefix": summary_prompt.INPUT_PREFIX,
        "input_suffix": summary_prompt.INPUT_SUFFIX,
        "model": openai_summary._model(),
        "reasoning_effort": openai_summary._reasoning_effort(),
        "max_completion_tokens": openai_summary.MAX_COMPLETION_TOKENS,
    }


def build_kontext_artifact(records: list, index: dict) -> dict:
    """{vorlage_id: {stufe, fingerprint, kontext}} für alle Vorlagen mit
    protokolliertem Beratungsergebnis."""
    out = {}
    for rec in records:
        stand = stand_fuer(rec, index)
        if stand:
            out[rec.get("id")] = {"stufe": stand["stufe"],
                                  "fingerprint": stand["fingerprint"],
                                  "kontext": stand["kontext"]}
    return out


def _write_kontext_artifact(s3, records: list, index: dict) -> bool:
    """Schreibt das Kontext-Artefakt, aber nur bei echter Änderung.

    Es ist reine Ableitung aus explorer.json + Fundstellen-Index; ein Schreiben
    je Stundenlauf wäre ein Megabyte Schreiblast ohne Nutzen."""
    neu = json.dumps(build_kontext_artifact(records, index),
                     ensure_ascii=False, indent=1).encode("utf-8")
    blob = s3.get_blob(KONTEXT_ARTIFACT_KEY)
    if blob is not None and blob.download_as_bytes() == neu:
        return False
    s3util.put_bytes(s3, KONTEXT_ARTIFACT_KEY, neu,
                     content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=300")
    return True


def _write_prompt_artifact(s3) -> None:
    s3util.put_bytes(
        s3, PROMPT_ARTIFACT_KEY,
        json.dumps(build_prompt_artifact(), ensure_ascii=False,
                   indent=2).encode("utf-8"),
        content_type="application/json; charset=utf-8",
        cache_control="public, max-age=300",
    )


# Alters-Bremse fürs Archiv. Zwilling zu `ocr_backfill.MAX_ALTER_TAGE` — samt
# Begründung: Ein mehrjähriger Archiv-Backfill legt weit über tausend
# Alt-Vorlagen mit registriertem Prompt in den Bestand, und `pending()` reiht
# FEHLENDE Zusammenfassungen vor veralteten. Der stündliche Lauf hätte sie also
# nicht während des Backfills bezahlt, sondern danach, still, über mehrere Tage
# verteilt, zum selben Preis. Das Archiv soll ohne Zusammenfassungen
# bleiben; die Bremse muss deshalb dauerhaft am Job hängen und
# nicht am Einmal-Lauf.
#
# 500 Tage, rollierend statt festes Stichdatum: ein Datum müsste jemand pflegen
# und veraltet still. Gemessen am 2026-08-26 ist das älteste Vorlagendatum des
# laufenden Bestands 433 Tage alt, das Archiv-Fenster beginnt 1.912 Tage zurück.
#
# Default 0: ohne ausdrückliche Setzung ändert sich am Betrieb nichts.
MAX_ALTER_TAGE = int(os.environ.get("SUMMARY_MAX_ALTER_TAGE", "0"))


def juenger_als(records: list, max_alter_tage, *, heute: str) -> list:
    """Nur Vorlagen, die jünger sind als `max_alter_tage` (0/None = alle).

    Ein UNBEKANNTES oder unlesbares Freigabedatum bleibt drin — dieselbe Regel
    wie in `waehle_records(seit=…)` und `ocr_backfill._ab_datum`: ein fehlendes
    Datum ist keine Aussage über das Alter, und ALLRIS classic wie regisafe
    führen gar keins. Andersherum entschieden fielen zwei ganze RIS-Familien aus
    dem Feature. Rein, getestet."""
    if not max_alter_tage or max_alter_tage <= 0:
        return list(records)
    grenze = (dt.date.fromisoformat(heute)
              - dt.timedelta(days=max_alter_tage)).isoformat()
    out = []
    for r in records:
        tag = (r.get("freigabedatum") or "")[:10]
        if len(tag) != 10 or tag >= grenze:
            out.append(r)
    return out


# Einbau-Stichtag je Kommune: Zusammenfassungen für die letzten drei Monate vor
# dem Einbau, danach laufend. Der Bestand reicht wie überall zwölf Monate
# zurück, und ohne Stichtag holte der stündliche Lauf die übrigen neun Monate
# still nach (`pending()` reiht Fehlendes vor Veraltetem). Dauerhaft im Code,
# nicht als Einmal-Lauf — dieselbe Lehre wie bei `MAX_ALTER_TAGE`.
#
# Ein Stichtag statt eines rollierenden Fensters: das Fenster schnitte auch die
# Vorlagen ab, die NACH dem Einbau eingehen, sobald sie älter als drei Monate
# sind und ihr Beratungsstand sich ändert. Der Stichtag trifft nur den
# Altbestand. Eine neue Kommune ohne Eintrag bekommt ihren ganzen Bestand.
ZUSAMMENFASSUNG_AB = {
    "wangerland": "2026-06-23",
    "sande": "2026-06-23",
    "wilhelmshaven": "2026-06-23",
    "papenburg": "2026-06-23",
    "uetersen": "2026-06-25",
    "itzehoeland": "2026-07-01",
    "norden": "2026-07-15",
    "norderney": "2026-07-15",
    "aurich": "2026-07-15",
    "lkaurich": "2026-07-15",
    "dornum": "2026-07-15",
}

# Dasselbe je Vorlagenart: die Sitzungs- und Berichtsvorlagen bekamen ihren
# Prompt am 2026-09-23. Die drei Monate davor wurden einmalig gesondert
# zusammengefasst, um API-Kosten zu sparen; ohne Stichtag holte der stündliche
# Lauf den übrigen Altbestand im 500-Tage-Fenster still per OpenAI nach,
# gemessen 965 Vorlagen.
ZUSAMMENFASSUNG_AB_ART = {
    art: "2026-06-23"
    for art in ("Sitzungsvorlage", "Vorlage", "Allgemeine Vorlage",
                "Tischvorlage", "Tischvorlage Fürstenau", "Orientierungsvorlage",
                "Berichtsvorlage", "Bericht", "Bericht des Bürgermeisters")
}


def ab_stichtag(records: list) -> list:
    """Vorlagen vor dem Einbau-Stichtag ihrer Kommune oder ihrer Vorlagenart
    fallen heraus.

    Ohne bekanntes oder lesbares Datum bleibt die Vorlage drin (Regel von
    `juenger_als`). Rein, getestet."""
    out = []
    for r in records:
        stichtage = [ZUSAMMENFASSUNG_AB.get(r.get("slug")),
                     ZUSAMMENFASSUNG_AB_ART.get((r.get("vorlagenart") or "").strip())]
        ab = max((t for t in stichtage if t), default=None)
        tag = (r.get("freigabedatum") or "")[:10]
        if ab and len(tag) == 10 and tag[:4].isdigit() and tag < ab:
            continue
        out.append(r)
    return out


def waehle_records(records: list, *, slug: str = None, seit: str = None) -> list:
    """Die Vorlagen, die dieser Lauf ueberhaupt betrachtet.

    Zwei Einschraenkungen, beide fuer den nachtraeglichen Backfill gedacht:

    - `slug` nimmt **mehrere** Kommunen, komma-getrennt. Ein Backfill laeuft
      ueber eine Region; 13 Einzellaeufe wuerden 13 Mal den Fundstellen-Index
      pflegen und 13 Mal die Artefakte schreiben.
    - `seit` deckelt am **Freigabedatum**. Eine Vorlage OHNE Datum bleibt drin:
      ein fehlendes Datum ist keine Aussage ueber das Alter, und genau die
      Quellen ohne Freigabedatum (ALLRIS classic, regisafe) wuerden sonst
      vollstaendig aus jedem Fenster-Lauf fallen.
    """
    slugs = {t.strip() for t in (slug or "").split(",") if t.strip()}
    if slugs:
        records = [r for r in records if r.get("slug") in slugs]
    if seit:
        records = [r for r in records
                   if not r.get("freigabedatum") or r["freigabedatum"] >= seit]
    return records


def run(s3=None, *, records=None, sitzungen=None, limit=None, slug=None,
        seit=None, dry_run=False, rebuild_protokolle=False, now=None,
        generate=None, log=print) -> dict:
    """Erzeugt fehlende und überholte Zusammenfassungen; pflegt data/summaries.json.

    records/sitzungen/generate/now sind injizierbar (Tests); im Betrieb kommen
    sie aus explorer.json / sitzungen.json bzw. openai_summary. Schreibt nach
    JEDEM Erfolg (crash-sicher); OpenAI-Fehler werden gezählt und beim nächsten
    Lauf erneut versucht.
    Gibt Statistik zurück: {pending, generated, skipped_no_text, errors,
    protokoll, beratungsfolge}.
    """
    s3 = s3 or s3util.get_client()
    if records is None:
        records = ftidx._load_explorer()
    alle_records = records
    records = waehle_records(records, slug=slug, seit=seit)
    # Die Alters-Bremse trifft NUR die Auswahl fürs Zusammenfassen, nie
    # `alle_records`: aus denen entstehen weiter unten der Fundstellen-Index
    # (Grundlage von build_beschluss_status) und das Kontext-Artefakt für die
    # Frontend-Regenerierung. Beides fürs Archiv mit abzuschalten wäre ein
    # zweiter, ungewollter Verzicht.
    if MAX_ALTER_TAGE > 0:
        vorher = len(records)
        records = juenger_als(records, MAX_ALTER_TAGE,
                              heute=(now or _now_iso())[:10])
        ohne_datum = sum(1 for r in records if not (r.get("freigabedatum") or ""))
        if vorher != len(records):
            log(f"[summaries] Alters-Bremse {MAX_ALTER_TAGE} Tage: "
                f"{vorher - len(records)} Archiv-Vorlagen übersprungen, "
                f"{len(records)} bleiben ({ohne_datum} davon ohne bekanntes "
                f"Datum -> im Zweifel zusammengefasst)")
    vorher = len(records)
    records = ab_stichtag(records)
    if vorher != len(records):
        log(f"[summaries] Einbau-Stichtag: {vorher - len(records)} Vorlagen "
            f"aus der Zeit vor dem Anschluss ihrer Kommune übersprungen")
    if sitzungen is None:
        sitzungen = ftidx._load_sitzungen()
    generate = generate or openai_summary.generate_summary
    now = now or _now_iso()
    model = openai_summary._model()

    # Fundstellen-Index pflegen, BEVOR ausgewählt wird: erst dadurch wird ein
    # frisch eingetroffenes Protokoll überhaupt als neuer Stand sichtbar.
    index = protokollauszug.lade_index(s3)
    vor = len(index.get("gescannt") or {})
    index = protokollauszug.aktualisiere_index(
        s3, sitzungen=sitzungen,
        vorlagen=[r for r in alle_records
                  if (r.get("vorlagenart") or "").strip()
                  in summary_prompt.PROTOKOLL_INDEX_ARTEN],
        index=index, max_neu=None if rebuild_protokolle else MAX_NEUE_PROTOKOLLE,
        rebuild=rebuild_protokolle, log=log)
    if not dry_run and (rebuild_protokolle
                        or len(index.get("gescannt") or {}) != vor):
        protokollauszug.schreibe_index(s3, index, ersetzend=rebuild_protokolle)

    if not dry_run:
        # Prompt/Modell-Konfig für die Frontend-Regenerierung mitpublizieren
        # (idempotent, winzig; hält das Artefakt automatisch aktuell).
        _write_prompt_artifact(s3)

    store = s3util.get_json(s3, SUMMARIES_KEY, default={}) or {}
    todo = pending(records, store, index)
    if limit:
        todo = todo[:limit]

    if not dry_run:
        # Bewusst aus ALLEN Records, nicht aus der --slug-Auswahl: das Artefakt
        # deckt den ganzen Bestand ab, ein Ein-Kommunen-Lauf würde sonst die
        # Kontexte aller übrigen Kommunen löschen.
        _write_kontext_artifact(s3, alle_records, index)

    stats = {"pending": len(todo), "generated": 0, "skipped_no_text": 0,
             "errors": 0, "protokoll": 0, "beratungsfolge": 0,
             "tags_entfernt": 0}

    def arbeit(rec):
        """Der unabhängige Teil je Vorlage, läuft im Pool (llm_pool): Sidecar
        lesen, Modell fragen. Zählt nichts, loggt nichts, schreibt nichts —
        das macht die Schleife unten im Hauptthread, in Eingabereihenfolge."""
        text, text_quelle = _volltext_und_quelle(s3, rec)
        if not text.strip():
            return {"kein_text": True}
        stand = stand_fuer(rec, index)
        # {GEBIET} HIER füllen, nicht in prompt_for: beide Prompt-Wege
        # (Vorlagen-Prompt und Protokoll-Prompt aus stand_fuer) laufen durch
        # diese Zeile, prompt_for nur einer davon. `mit_gebiet` ist idempotent,
        # der zweite Durchlauf in build_input ändert also nichts mehr.
        prompt = summary_prompt.mit_gebiet(
            stand.get("prompt") or summary_prompt.prompt_for(rec),
            rec.get("slug"))
        try:
            summary = generate(text, prompt=prompt, kontext=stand.get("kontext"),
                               kopf=summary_prompt.kopf_fuer(rec))
        except openai_summary.OpenAIError as exc:
            # Als Wert zurück, nicht geworfen: ein Item-Fehler kippt nie die
            # Nachbarn (llm_pool.geordnet reicht Ausnahmen sonst durch).
            return {"fehler": exc}
        return {"summary": summary, "stand": stand, "text_quelle": text_quelle}

    with llm_pool.geordnet(arbeit, todo) as ergebnisse:
        for rec, erg in ergebnisse:
            rid = rec.get("id")
            if erg.get("kein_text"):
                # Noch kein (OCR-)Text -> überspringen; nächster Lauf holt es nach.
                stats["skipped_no_text"] += 1
                continue
            if "fehler" in erg:
                stats["errors"] += 1
                log(f"[summaries]  ERROR  {rid}: {erg['fehler']}")
                continue
            summary, stand = erg["summary"], erg["stand"]
            # Der Input trägt seit dem Markup-Sidecar [fett]/[gestrichen], und ein
            # Modell echot Eingabe-Markup gern zurück. Ein durchgerutschtes Tag
            # stünde wörtlich in data/summaries.json und wörtlich auf der
            # Vorlagenseite — der Renderer kennt nur **fett**. Kein Retry: ein
            # zweiter Aufruf kostet dasselbe Geld, der Text ohne Tags ist brauchbar.
            # Zwilling: frontend/lib/summary-markup.ts.
            ohne_tags = pdfmarkup.strip_markup(summary)
            if ohne_tags != summary:
                stats["tags_entfernt"] = stats.get("tags_entfernt", 0) + 1
                summary = ohne_tags
            stats["generated"] += 1
            if stand:
                stats[stand["stufe"]] += 1
            log(f"[summaries]  ok     {rid}"
                + (f"  ({stand['stufe']})" if stand else ""))
            if not dry_run:
                eintrag = {"text": summary, "model": model, "generated_at": now,
                           "prompt_version": summary_prompt.PROMPT_VERSION}
                if erg["text_quelle"] == "anlagen":
                    eintrag["text_quelle"] = "anlagen"
                if stand:
                    # Nur die Wiedererkennung wandert in den Eintrag, nicht der
                    # ganze Kontext — data/summaries.json wird von jeder Seite
                    # gelesen und soll nicht um die Protokollauszüge wachsen.
                    eintrag["stand"] = {"stufe": stand["stufe"],
                                        "fingerprint": stand["fingerprint"]}
                # Nur den EINEN Eintrag schreiben (frisch gelesen + Precondition),
                # damit parallele Schreiber nie verloren gehen. Der zu Beginn
                # gelesene store dient allein der pending()-Auswahl. Bewusst hier
                # im Hauptthread und nicht im Pool: s. llm_pool (Schreibrate je
                # GCS-Objekt, Konflikt-Runden).
                _write_entry(s3, rid, eintrag, log=log)
    return stats


def erneuern_kandidaten(s3, records: list, store: dict, *, art: str,
                        slug: str = None) -> list:
    """Vorhandene Zusammenfassungen einer Vorlagenart, deren Input sich geändert hat.

    Gemeint ist: das Markup-Sidecar liegt inzwischen da UND trägt wirklich eine
    Auszeichnung. Ohne diese zweite Bedingung bekäme das Modell exakt denselben
    Text wie beim ersten Mal — bezahlte Beschäftigung ohne Ergebnis.

    Bewusst NICHT in `pending()`: der stündliche Lauf würde den Bestand sonst
    still und auf eigene Kosten neu erzeugen. Die Neuerzeugung ist eine
    Kostenentscheidung und gehört deshalb an einen ausdrücklichen Aufruf.
    """
    raus = []
    for rec in records:
        if (rec.get("vorlagenart") or "").strip() != art:
            continue
        if slug and (rec.get("slug") or "") not in slug:
            continue
        if not _has_summary(store, rec.get("id")):
            continue  # fehlende Zusammenfassungen holt der normale Lauf
        if not pdfmarkup.hat_markup(_read_text(s3, build_markup.markup_key_for(rec))):
            continue
        raus.append(rec)
    return raus


def erneuern(s3=None, *, records=None, art: str, slug=None, limit=None,
             dry_run=False, generate=None, now=None, log=print) -> dict:
    """Bestehende Zusammenfassungen EINER Vorlagenart neu erzeugen.

    Der Anlass: bis zum Markup-Sidecar sah das Modell bei einem Änderungsantrag
    den durchgestrichenen Alt-Wortlaut wie jeden anderen Text und gab ihn als
    Forderung wieder. Diese Einträge sind inhaltlich falsch, aber `pending()`
    fasst sie nie an — es kennt nur „fehlt" und „Beratungsstand überholt", nicht
    „Input hat sich verbessert".

    Statistik {kandidaten, erneuert, errors, tags_entfernt}.
    """
    s3 = s3 or s3util.get_client()
    if records is None:
        records = ftidx._load_explorer()
    generate = generate or openai_summary.generate_summary
    now = now or _now_iso()
    model = openai_summary._model()
    store = s3util.get_json(s3, SUMMARIES_KEY, default={}) or {}

    todo = erneuern_kandidaten(s3, records, store, art=art, slug=slug)
    stats = {"kandidaten": len(todo), "erneuert": 0, "errors": 0,
             "tags_entfernt": 0, "ohne_fettung": 0, "nachgefasst": 0}
    if limit:
        todo = todo[:limit]
    if dry_run:
        log(f"[erneuern] {art}: {stats['kandidaten']} Kandidaten mit "
            f"Auszeichnung, {len(todo)} würde dieser Lauf erneuern")
        return stats

    def arbeit(rec):
        """Im Pool: Text lesen, Modell fragen, höchstens einmal nachfassen.
        Gibt (summary, nachgefasst) oder den OpenAIError als Wert zurück."""
        text = _volltext_fuer(s3, rec)
        prompt = summary_prompt.mit_gebiet(summary_prompt.prompt_for(rec),
                                           rec.get("slug"))
        nachgefasst = False
        try:
            summary = generate(text, prompt=prompt, slug=rec.get("slug"),
                               kopf=summary_prompt.kopf_fuer(rec))
            # Regel 5 verlangt zwingend genau eine **Fettung**, und das
            # Frontend rendert sie. Ihr Ausbleiben ist Modell-Streuung, kein
            # Prompt-Defekt: dieselbe Vorlage liefert im nächsten Anlauf eine
            # (an fünf Fällen nachgemessen). Deshalb genau EIN Nachfassen —
            # jeder weitere Aufruf wäre bei einem echten Prompt-Problem nur
            # bezahlte Wiederholung desselben Fehlers, und dass es eines gibt,
            # zeigt dann der Zähler `ohne_fettung`.
            if "**" not in summary:
                nachgefasst = True
                summary = generate(text, prompt=prompt, slug=rec.get("slug"),
                                   kopf=summary_prompt.kopf_fuer(rec))
        except openai_summary.OpenAIError as exc:
            return {"fehler": exc, "nachgefasst": nachgefasst}
        return {"summary": summary, "nachgefasst": nachgefasst}

    with llm_pool.geordnet(arbeit, todo) as ergebnisse:
        for rec, erg in ergebnisse:
            rid = rec.get("id")
            if erg["nachgefasst"]:
                stats["nachgefasst"] += 1
            if "fehler" in erg:
                stats["errors"] += 1
                log(f"[erneuern]  ERROR  {rid}: {erg['fehler']}")
                continue
            summary = erg["summary"]
            ohne_tags = pdfmarkup.strip_markup(summary)
            if ohne_tags != summary:
                stats["tags_entfernt"] += 1
                summary = ohne_tags
            # Auch nach dem Nachfassen ohne Fettung: regelwidrig, aber brauchbar.
            # Wegwerfen wäre schlechter als zeigen und zählen.
            if "**" not in summary:
                stats["ohne_fettung"] += 1
            stats["erneuert"] += 1
            log(f"[erneuern]  ok     {rid}")
            _write_entry(s3, rid, {"text": summary, "model": model,
                                   "generated_at": now,
                                   "prompt_version": summary_prompt.PROMPT_VERSION},
                         log=log)
    if stats["ohne_fettung"]:
        log(f"[erneuern] WARNUNG: {stats['ohne_fettung']} von "
            f"{stats['erneuert']} Zusammenfassungen ohne die verlangte "
            f"Fettung — Prompt oder Rahmen prüfen")
    log(f"[erneuern] {art}: {stats}")
    return stats


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Vorlagen-Kurzzusammenfassungen per OpenAI erzeugen/pflegen.")
    ap.add_argument("--limit", type=int, default=None,
                    help="Höchstens N fehlende Zusammenfassungen pro Lauf.")
    ap.add_argument("--slug", default=None,
                    help="Nur diese Kommune(n) — komma-getrennt fuer einen "
                         "Regions-Backfill (z.B. --slug amtsylt,gemeindesylt).")
    ap.add_argument("--seit", default=None, metavar="YYYY-MM-DD",
                    help="Nur Vorlagen, die seither freigegeben wurden. "
                         "Deckelt die Kosten eines Nachzugs.")
    ap.add_argument("--dry-run", action="store_true",
                    help="Nichts schreiben (nur zählen).")
    ap.add_argument("--rebuild-protokolle", action="store_true",
                    help="Alle Sitzungsprotokolle erneut auswerten (nach einer "
                         "Änderung der Auszug-Regeln in protokollauszug.py). "
                         "Ohne Deckel — nicht im stündlichen Job.")
    ap.add_argument("--publish-prompt", action="store_true",
                    help="NUR data/summary-prompt.json publizieren (sofort nach "
                         "einer Prompt-Änderung, ohne auf den nächsten "
                         "Pipeline-Lauf zu warten).")
    ap.add_argument("--erneuern-art", default=None, metavar="VORLAGENART",
                    help="Bestehende Zusammenfassungen DIESER Vorlagenart neu "
                         "erzeugen, aber nur wo inzwischen ein Markup-Sidecar "
                         "mit Auszeichnung vorliegt (z.B. --erneuern-art "
                         "Änderungsantrag). Kostet Geld und passiert nie von "
                         "allein — pending() kennt 'Input hat sich verbessert' "
                         "nicht. Erst mit --dry-run zählen.")
    args = ap.parse_args()
    if args.erneuern_art:
        stats = erneuern(art=args.erneuern_art, slug=args.slug,
                         limit=args.limit, dry_run=args.dry_run)
        print(f"[erneuern] fertig: {stats}", flush=True)
        return 1 if stats["errors"] else 0
    if args.publish_prompt:
        _write_prompt_artifact(s3util.get_client())
        print(f"[summaries] {PROMPT_ARTIFACT_KEY} publiziert "
              f"({summary_prompt.PROMPT_VERSION})", flush=True)
        return 0
    stats = run(limit=args.limit, slug=args.slug, seit=args.seit,
                dry_run=args.dry_run, rebuild_protokolle=args.rebuild_protokolle)
    print(f"[summaries] fertig: {stats}", flush=True)
    return 1 if stats["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
