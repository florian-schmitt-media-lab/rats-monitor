"""Aggregierter Sitzungs-Index (data/sitzungen.json) — Schwester zu s3index.py.

s3index.py pflegt data/explorer.json (ein Eintrag pro Vorlage); dieses Modul
pflegt data/sitzungen.json (ein Eintrag pro Sitzung samt ihrer Dokumente:
Protokoll/Niederschrift, Beschlussübersicht, Tagesordnung ...). PDF-Links sind
bereits als öffentliche GCS-URL aufgelöst.

Wozu: Die Volltext-Pipeline (build_fulltext_db) und das Frontend sind vom Scraper
entkoppelt und lesen nur GCS. Die reinen Sitzungs-PDFs im Bucket tragen als
Objekt-Metadaten nur slug/doktyp/gremium — NICHT das Sitzungsdatum. sitzungen.json
liefert genau diese Anreicherung (Gremium + Datum + Doktyp-Label + detail_url), aus
der echte Sitzungs-Trefferkarten gebaut werden.

Datenfluss analog explorer.json:
- Laufend (stündlicher Lauf): scrape_incremental ruft merge_new() mit den
  verarbeiteten Sitzungen -> read-merge-write auf data/sitzungen.json.
- Backfill: ein Lauf mit weitem Fenster populiert die Altbestände (die PDFs liegen
  per GCS-Idempotenz schon; die Meeting-Liste liefert Gremium/Datum frisch).

Der Merge ist fehlertolerant (wirft nie): ein fehlgeschlagener Index-Update darf
den Scraping-Lauf nicht abbrechen.
"""
import datetime as dt
import json
import re

import s3util
import store

# Einziger aggregierter Sitzungs-Index (Web-App-Anzeige + Volltext-Anreicherung).
INDEX_KEY = "data/sitzungen.json"


_UHRZEIT_RE = re.compile(r"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?!\d)")


def norm_uhrzeit(wert) -> str | None:
    """Beliebige Quellen-Schreibweise -> "HH:MM" (24 h), sonst None.

    Die fünf RIS-Familien schreiben die Anfangszeit fünf verschiedene Arten:
    "16:30 Uhr" (Session), "18:00 " (regisafe), "2026-08-26T18:00:00" (Termine-JSON),
    "2026-10-28T19:30:00+01:00" (OParl). Alle nennen ORTSZEIT — hier wird
    deshalb nur die Wanduhr abgelesen, nie eine Zeitzone gerechnet. Wer aus
    einer UTC-Quelle speist (der ALLRIS-ICS-Export), rechnet vorher um.

    **"00:00" gilt als KEINE Angabe.** Keine Ratssitzung beginnt um Mitternacht;
    der Wert ist der Platzhalter, den Quellen ohne gepflegte Uhrzeit schreiben —
    manches OParl-Portal setzt ihn für den gesamten Altbestand. Ihn anzuzeigen wäre
    eine falsche Tatsachenbehauptung über den Sitzungsbeginn.
    """
    if wert is None:
        return None
    m = _UHRZEIT_RE.search(str(wert))
    if not m:
        return None
    hhmm = f"{int(m.group(1)):02d}:{m.group(2)}"
    return None if hhmm == "00:00" else hhmm


def _heute() -> dt.date:
    """Heute in Europe/Berlin (der Job läuft in UTC). Monkeypatchbar in Tests."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Europe/Berlin")).date()
    except Exception:                                   # pragma: no cover
        return dt.date.today()


def ist_plan_zeit_erlaubt(sitzungsdatum, heute: dt.date | None = None) -> bool:
    """Darf eine Uhrzeit aus der QUELLE (Listing, Meeting-JSON) noch als geplanter
    Beginn gelten?

    Nur solange die Sitzung bevorsteht. Danach tragen alle RIS-Familien den
    TATSÄCHLICHEN Beginn aus dem Protokoll ein (etwa „17:08" statt
    „17:00" laut Einladung) — und genau so sieht die Zahl in der Kopfzeile nach
    einer Tatsachenbehauptung über den Sitzungsbeginn aus. Der Sitzungstag
    selbst zählt schon als vergangen: die Quelle kann abends die Ist-Zeit
    tragen, der Plan-Wert steht seit dem Vortag im Index. Ohne Datum kein
    Plan-Wert. Den geplanten Beginn vergangener Sitzungen liefert die
    EINLADUNG (`sitzungszeiten.py`).
    """
    tag = _tag(sitzungsdatum)
    return tag is not None and tag > (heute or _heute())


def _tag(sitzungsdatum) -> dt.date | None:
    try:
        return dt.date.fromisoformat(str(sitzungsdatum or "")[:10])
    except ValueError:
        return None


# Markierung (`uhrzeit_quelle`) einer Quelle, deren Uhrzeit auch NACH der
# Sitzung der Plan bleibt, solange sie auf der Viertelstunde liegt. Bisher nur
# das Termine-JSON (s. `_uhrzeit_aus_quelle`).
UHRZEIT_PLAN_VIERTEL = "plan_viertel"


def _auf_viertelstunde(wert) -> bool:
    hhmm = norm_uhrzeit(wert)
    return bool(hhmm) and hhmm[-2:] in ("00", "15", "30", "45")


def _uhrzeit_aus_quelle(wert, sitzungsdatum, bestand=None, quelle=None):
    """Die Quellen-Uhrzeit, die in den Index darf — sonst None.

    Vor dem Sitzungstag immer (`ist_plan_zeit_erlaubt`). AM Sitzungstag nur als
    Lückenfüller: eine kurzfristig angesetzte Sitzung, erstmals heute gelistet,
    braucht ihre Uhrzeit genau heute; einen vorhandenen Plan überschreibt die
    Quelle an diesem Tag aber nicht mehr, sie kann abends schon die Ist-Zeit
    tragen. Danach nie.

    Die eine Ausnahme: eine Quelle mit `quelle == UHRZEIT_PLAN_VIERTEL` füllt
    auch an einer VERGANGENEN Sitzung eine Lücke, wenn die Zeit auf der
    Viertelstunde liegt. Gemessen an einem Termine-JSON (2026-10-06): fast alle vergangenen
    Sitzungen tragen dort genau die Plan-Zeit, fast alle Abweichler (Ist-Zeit)
    liegen neben der Viertelstunde. Ein
    Bestand bleibt immer stehen, auch der eine Abweichler auf der
    Viertelstunde überschreibt also keinen Plan."""
    if not wert:
        return None
    if ist_plan_zeit_erlaubt(sitzungsdatum):
        return wert
    tag = _tag(sitzungsdatum)
    if tag is None or bestand:
        return None
    if tag == _heute():
        return wert
    return wert if (quelle == UHRZEIT_PLAN_VIERTEL and _auf_viertelstunde(wert)) else None


# Reine Feldlabels, die manche Quellen anstelle einer Angabe drucken. Manches RIS
# hängt an das Adressfeld immer eine dritte Zeile mit dem Raum — ist keiner
# gepflegt, steht dort das blanke Wort "Raum".
_ORT_LEERLABEL = {"raum", "ort", "-", "n.n.", "nn"}


def norm_ort(wert) -> str | None:
    """Ortsangabe der Quelle -> EINE Zeile, sonst None.

    Manches RIS liefert einen mehrzeiligen Adressblock (Haus / PLZ Ort / Raum),
    OParl eine fertige `description`, Session und regisafe je eine Zeile. Der
    Index hält einheitlich eine Zeile: das Frontend setzt den Ort in die
    Kopfzeile der Sitzungsseite, nicht als Adressblock.
    """
    if wert is None:
        return None
    teile = [t.strip(" \t,") for t in str(wert).replace("\r", "\n").split("\n")]
    teile = [re.sub(r"\s+", " ", t) for t in teile if t]
    teile = [t for t in teile if t.lower() not in _ORT_LEERLABEL]
    return ", ".join(teile) or None


def _docs_for_index(rec: dict) -> list:
    """Dokument-Liste einer Sitzung mit öffentlicher GCS-URL fürs Frontend/Index.

    PDF-Button zeigt auf die stabile GCS-Kopie (s3_key), Fallback RIS-Original."""
    out = []
    for d in (rec.get("dokumente") or []):
        url = s3util.cdn_url(d.get("s3_key")) or d.get("pdf_url")
        if not url:
            continue
        eintrag = {
            "doktyp": d.get("doktyp"),
            "label": d.get("label"),
            "status": d.get("status"),
            "freigabedatum": d.get("freigabedatum"),
            "url": url,
        }
        # Die Vorlage des Punktes, an dem der Auszug hängt (more! rubin): ohne
        # Nummer und Betreff im Auszug der einzige Weg zur Fundstelle.
        if d.get("vorlage_source_id"):
            eintrag["vorlage_source_id"] = str(d["vorlage_source_id"])
        out.append(eintrag)
    return out


# Die Felder eines Tagesordnungspunkts. Verbindlich, weil zwei Jobs und das
# Frontend darauf rechnen — Definitionen in docs/b-recon-tops.md.
_TOP_FELDER = ("nummer", "betreff", "oeffentlich", "reihenfolge",
               "vorlage_source_id", "vorlagennummer", "vorlage_id",
               "beschlussart", "bemerkung")


def _top_for_index(top: dict, i: int) -> dict:
    """Haertet einen Roh-TOP eines Adapters auf das Index-Schema."""
    def txt(k):
        v = top.get(k)
        if v is None:
            return None
        v = str(v).strip()
        return v or None

    reihenfolge = top.get("reihenfolge")
    try:
        reihenfolge = int(reihenfolge)
    except (TypeError, ValueError):
        # Kein brauchbarer Wert -> die Listenposition. Besser eine Ordnung, die
        # aus der Quelle stammt, als gar keine.
        reihenfolge = i

    oeffentlich = top.get("oeffentlich")
    if oeffentlich is not None:
        oeffentlich = bool(oeffentlich)

    return {
        "nummer": txt("nummer"),
        "betreff": txt("betreff"),
        "oeffentlich": oeffentlich,
        "reihenfolge": reihenfolge,
        "vorlage_source_id": txt("vorlage_source_id"),
        "vorlagennummer": txt("vorlagennummer"),
        "vorlage_id": txt("vorlage_id"),
        "beschlussart": txt("beschlussart"),
        "bemerkung": txt("bemerkung"),
    }


def _tops_for_index(tops) -> list:
    """Sortiert nach `reihenfolge` — Nummern-Strings sortieren nicht
    ("Oe 10" stuende sonst vor "Oe 2")."""
    out = [_top_for_index(t, i) for i, t in enumerate(tops) if isinstance(t, dict)]
    return sorted(out, key=lambda t: t["reihenfolge"])


def to_index_record(rec: dict) -> dict:
    """Normalisiert einen Sitzungs-/Scraper-Record auf das schlanke Index-Schema."""
    slug = rec.get("slug")
    sid = rec.get("source_id")
    rid = rec.get("id") or (store.make_id(slug, sid) if slug and sid is not None else None)
    out = {
        "id": rid,
        "slug": slug,
        "stadt": rec.get("stadt"),
        # Mitgliedskommune (Samtgemeinde-Aufsplittung); Fallback = Portal-Stadt.
        "kommune": rec.get("kommune") or rec.get("stadt"),
        "source_id": sid,
        "gremium": rec.get("gremium"),
        "sitzungsdatum": rec.get("sitzungsdatum"),
        "oeffentlich": rec.get("oeffentlich"),
        "detail_url": rec.get("detail_url"),
        "dokumente": _docs_for_index(rec),
    }
    # Anfangszeit und Ort kennt nur, wer die Sitzung aus einem KALENDER-Listing
    # gelesen hat. Ein fehlendes Feld heisst deshalb "weiss ich nicht" — genau
    # wie bei `tops`, und aus demselben Grund: der stündliche Dokumenten-Lauf
    # kennt beides nicht und darf es nicht wegraeumen (s. `_NUR_KALENDER`).
    # Die Uhrzeit nur, solange sie noch der PLAN ist (s. `_uhrzeit_aus_quelle`);
    # danach fehlt das Feld, und der Merge behält den Plan-Wert des Bestands.
    for feld, norm in (("uhrzeit", norm_uhrzeit), ("ort", norm_ort)):
        wert = norm(rec.get(feld))
        if feld == "uhrzeit":
            wert = _uhrzeit_aus_quelle(wert, rec.get("sitzungsdatum"),
                                       quelle=rec.get("uhrzeit_quelle"))
        if wert:
            out[feld] = wert
    # `tops` wird nur gesetzt, wenn der Lauf ueberhaupt nachgesehen hat. Ein
    # FEHLENDES Feld heisst "weiss ich nicht" (stündlicher Dokumenten-Lauf),
    # eine LEERE Liste heisst "nachgesehen, nichts gefunden". Der Merge unten
    # hängt an genau diesem Unterschied.
    tops = rec.get("tops")
    if tops is not None:
        out["tops"] = _tops_for_index(tops)
        out["tops_stand"] = rec.get("tops_stand")
    return out


def _sorted(records):
    # Neueste Sitzung zuerst (analog explorer: nach Datum absteigend).
    return sorted(records, key=lambda r: (r.get("sitzungsdatum") or ""), reverse=True)


def load_index(s3) -> list:
    """Liest den aktuellen Index aus GCS (leere Liste, falls noch nicht vorhanden)."""
    data = s3util.get_json(s3, INDEX_KEY, default=[])
    return data if isinstance(data, list) else []


def _split_veroeffentlichen(s3, records) -> None:
    """Die Zeit-geteilte Ableitung fuer das Frontend nachziehen (s. s3split).

    Fehlertolerant: `data/sitzungen.json` ist die Wahrheit und steht bereits;
    eine Anzeige-Ableitung darf einen Lauf nie killen. Der Nachtlauf erneuert
    sie ohnehin unbedingt."""
    import s3split
    try:
        s3split.schreibe_sitzungen(s3, records)
    except Exception as e:  # noqa: BLE001
        print(f"[s3sitzungen] Zeit-Split fehlgeschlagen (ignoriert): {e!r}", flush=True)


def write_index(s3, records) -> int:
    """Schreibt den kompletten Index UNBEDINGT nach GCS (Vollbau).

    Überschreibt, was gerade dasteht — richtig für einen Bestand, der von
    Grund auf neu erzeugt wurde, FALSCH für jedes Read-Modify-Write. Wer einen
    gelesenen Stand verändert, nimmt `_cas` (s. dort): sonst macht der Upload
    die Änderung eines parallelen Schreibers still rückgängig.
    """
    records = _sorted(records)
    body = json.dumps(records, ensure_ascii=False).encode("utf-8")
    s3util.put_bytes(s3, INDEX_KEY, body,
                     content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=60")
    _split_veroeffentlichen(s3, records)
    return len(records)


def _cas(s3, mutator, *, log=None):
    """Read-Modify-Write auf `data/sitzungen.json` MIT Precondition.

    `mutator(index_liste)` gibt die neue Liste zurück oder `None` für "nichts
    zu tun" (dann wird nicht geschrieben — der Index behält seine Generation
    und das Frontend seinen Cache). Rückgabe: Anzahl geschriebener Sitzungen,
    `None` wenn nichts geschrieben wurde.

    Der mutator läuft bei einem Konflikt ein zweites Mal auf dem frischen
    Stand — er darf deshalb nichts ausserhalb hochzählen, ohne es zu Beginn
    zurückzusetzen.
    """
    def _inner(alt):
        neu = mutator(alt if isinstance(alt, list) else [])
        return None if neu is None else _sorted(neu)

    ergebnis = s3util.cas_update(
        s3, INDEX_KEY, _inner, default=[],
        cache_control="public, max-age=60", log=log, mit_generation=True)
    if ergebnis is None:
        return None                      # nichts geschrieben -> nichts abzuleiten
    geschrieben, generation = ergebnis
    import s3split
    s3split.nachziehen(s3, INDEX_KEY, geschrieben, generation, _split_veroeffentlichen)
    return len(geschrieben)


# Felder, die NUR ein Teil der Jobs kennt. Wer sie nicht mitbringt, darf sie
# auch nicht löschen — sonst räumte der stündliche Dokumenten-Lauf jede
# Stunde die Tagesordnungen des Kalender-Laufs weg und umgekehrt. Uhrzeit und
# Ort stehen aus demselben Grund hier: beide kommen aus dem Kalender-LISTING,
# das der Dokumenten-Lauf nie sieht.
_NUR_KALENDER = ("tops", "tops_stand", "uhrzeit", "ort")


def _feld_erhaltend(alt: dict, neu: dict) -> dict:
    """Merged einen neuen Eintrag über einen alten, ohne fremde Felder zu verlieren."""
    out = dict(neu)
    for k in _NUR_KALENDER:
        if k not in neu and k in alt:
            out[k] = alt[k]
    # Am Sitzungstag füllt die Quelle nur eine Lücke (s. `_uhrzeit_aus_quelle`).
    if "uhrzeit" in neu and alt.get("uhrzeit") and not _uhrzeit_aus_quelle(
            neu["uhrzeit"], neu.get("sitzungsdatum"), alt["uhrzeit"]):
        out["uhrzeit"] = alt["uhrzeit"]
    # Dasselbe in die andere Richtung: der Kalenderlauf kennt die Dokumente
    # nicht und meldet eine leere Liste. Eine leere Liste darf einen gefuellten
    # Bestand nie ersetzen — Dokumente verschwinden nicht wieder.
    if not out.get("dokumente") and alt.get("dokumente"):
        out["dokumente"] = alt["dokumente"]
    return out


def patch_termin(s3, fixes: dict) -> int:
    """Setzt gezielt `uhrzeit`/`ort` einzelner Index-Einträge (Einmal-Reparatur).

    Der laufende Betrieb braucht das nicht: der Kalender-Job schreibt beides beim
    Erfassen mit. Der BESTAND kommt aber nie wieder an einem Kalender-Listing
    vorbei — der Kalender schaut nie zurück, und der stündliche Dokumenten-Lauf
    kennt weder Zeit noch Ort. Ohne diesen Gegenpfad blieben alle heute erfassten
    Sitzungen für immer ohne Angabe (s. repair_sitzungstermine.py).

    `fixes` ist `{sitzungs-id: {"uhrzeit": …, "ort": …}}` mit ROHEN Werten aus
    der Quelle; gehärtet wird hier, damit die Reparatur nicht andere Werte
    schreibt als der Kalender-Lauf. Ein Feld, für das die Quelle nichts
    hergibt, lässt den Bestandswert stehen — eine Reparatur darf nie löschen.
    Ohne Treffer wird NICHT geschrieben: der Index behält seine Generation und
    das Frontend seinen Cache.
    """
    if not fixes:
        return 0
    zaehler = {}

    def mutator(idx):
        zaehler["n"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        for entry in idx:
            neu = fixes.get(entry.get("id"))
            if not neu:
                continue
            gesetzt = False
            for feld, norm in (("uhrzeit", norm_uhrzeit), ("ort", norm_ort)):
                wert = norm(neu.get(feld))
                # Ein Listing-Rückblick liest für vergangene Sitzungen die
                # Ist-Zeit aus dem Protokoll, nicht den Plan (s. dort).
                if feld == "uhrzeit":
                    wert = _uhrzeit_aus_quelle(wert, entry.get("sitzungsdatum"),
                                               entry.get("uhrzeit"),
                                               quelle=neu.get("uhrzeit_quelle"))
                if wert and wert != entry.get(feld):
                    entry[feld] = wert
                    gesetzt = True
            zaehler["n"] += 1 if gesetzt else 0
        return idx if zaehler["n"] else None

    _cas(s3, mutator)
    return zaehler.get("n", 0)


def patch_kommune(s3, fixes: dict) -> int:
    """Ersetzt gezielt `kommune` einzelner Index-Einträge (Einmal-Reparatur).

    `fixes` ist `{index-id: (alt, neu)}`. Geschrieben wird nur, wo der Eintrag
    noch `alt` trägt: was ein anderer Lauf inzwischen gesetzt hat, bleibt.
    Ohne Treffer wird NICHT geschrieben (s. `patch_beratungen`).
    """
    if not fixes:
        return 0
    zaehler = {}

    def mutator(idx):
        zaehler["n"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        for entry in idx:
            alt_neu = fixes.get(entry.get("id"))
            if alt_neu and entry.get("kommune") == alt_neu[0]:
                entry["kommune"] = alt_neu[1]
                zaehler["n"] += 1
        return idx if zaehler["n"] else None

    _cas(s3, mutator)
    return zaehler.get("n", 0)


def patch_planzeit(s3, setzen: dict, entfernen=frozenset(), erwartet=None) -> dict:
    """Setzt den geplanten Beginn aus der EINLADUNG (`sitzungszeiten.py`).

    Anders als `patch_termin` ungeachtet des Sitzungsdatums: die Einladung
    nennt den Plan auch dann noch, wenn die Quelle längst die Ist-Zeit aus dem
    Protokoll zeigt — genau dafür gibt es diesen Weg. `setzen` ist
    `{sitzungs-id: "HH:MM"}`.

    `entfernen` (Sitzungs-Ids) nimmt die Uhrzeit ersatzlos weg. Das braucht nur
    die Einmal-Reparatur des Bestands, der Nachtlauf übergibt es NIE: es ist die
    eine Stelle, an der „lieber schweigen als raten" die Regel „ein Lauf löscht
    nie" schlägt. Rückgabe `{"gesetzt": n, "entfernt": {id: alter_wert}}` —
    die entfernten Werte sind das Backup. Ohne Änderung kein Write.

    `erwartet` (`{sitzungs-id: uhrzeit | None}`) ist der Stand, auf dem der
    Aufrufer entschieden hat. Steht beim Schreiben etwas anderes da, hat
    inzwischen der Kalender geschrieben (Lücke gefüllt, Sitzung verlegt) — der
    Eintrag bleibt dann, wie er ist. Ohne `erwartet` wird nicht geprüft.
    """
    setzen = {k: norm_uhrzeit(v) for k, v in (setzen or {}).items()}
    entfernen = set(entfernen or ())
    ergebnis = {}

    def mutator(idx):
        # jeder Versuch fängt bei null an (s. `_cas`)
        ergebnis.clear()
        ergebnis.update(gesetzt=0, entfernt={})
        for entry in idx:
            sid = entry.get("id")
            if erwartet is not None and sid in erwartet and \
                    entry.get("uhrzeit") != erwartet[sid]:
                continue
            wert = setzen.get(sid)
            if wert and wert != entry.get("uhrzeit"):
                entry["uhrzeit"] = wert
                ergebnis["gesetzt"] += 1
            elif sid in entfernen and sid not in setzen and entry.get("uhrzeit"):
                ergebnis["entfernt"][sid] = entry.pop("uhrzeit")
        return idx if (ergebnis["gesetzt"] or ergebnis["entfernt"]) else None

    if setzen or entfernen:
        _cas(s3, mutator)
    return dict(ergebnis) or {"gesetzt": 0, "entfernt": {}}


def patch_dokument_typ(s3, fixes: dict) -> int:
    """Setzt gezielt `doktyp`/`url` einzelner DOKUMENTE (Einmal-Reparatur).

    Gebraucht, wenn ein Bestands-Dokument neu klassifiziert wird und deshalb in
    GCS umzieht: der Objekt-Key traegt den Doktyp (`s3util.sitzungsdok_key`),
    ein Protokollauszug liegt also woanders als ein Protokoll. Der stündliche
    Lauf könnte das nicht heilen — er sieht ein bereits erfasstes Dokument nur
    wieder, wenn die Quelle es erneut listet, und traefe dann auf einen anderen
    Key, also auf ein zweites Objekt.

    `fixes` ist `{alte-pdf-url: {"doktyp": …, "url": …}}`. Ohne Treffer wird
    NICHT geschrieben (Index behält Generation, Frontend seinen Cache).
    """
    if not fixes:
        return 0
    zaehler = {}

    def mutator(idx):
        zaehler["n"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        for entry in idx:
            for doc in (entry.get("dokumente") or []):
                neu = fixes.get(doc.get("url"))
                if not neu:
                    continue
                doc.update({k: v for k, v in neu.items() if v})
                zaehler["n"] += 1
        return idx if zaehler["n"] else None

    _cas(s3, mutator)
    return zaehler.get("n", 0)


def patch_verknuepfung(s3, vorlagen_index: dict) -> int:
    """Verknüpft die Tagesordnungen des ganzen Bestands neu (`top_verknuepfung.
    verknuepfe_bestand`). Läuft nach jedem Kalenderlauf; ohne Änderung kein
    Write. Nie fatal: ein Fehler hier darf den Kalenderlauf nicht kippen."""
    import top_verknuepfung as TV
    zaehler = {}

    def mutator(idx):
        zaehler["n"] = TV.verknuepfe_bestand(idx, vorlagen_index)  # je Versuch neu
        return idx if zaehler["n"] else None

    try:
        _cas(s3, mutator)
    except Exception as e:  # noqa: BLE001 — s. Docstring
        print(f"[s3sitzungen] Nachverknüpfung übersprungen: {e!r}", flush=True)
        return 0
    print(f"[s3sitzungen] Nachverknüpfung: {zaehler.get('n', 0)} Sitzungen geändert",
          flush=True)
    return zaehler.get("n", 0)


def merge_new(s3, new_records) -> int | None:
    """Merged neue Sitzungen idempotent (per id) in den Index (read-merge-write).

    Ersetzt vorhandene Einträge durch den neuen Stand (z.B. nachgereichtes
    Protokoll -> aktualisierte Dokument-Liste). Fehlertolerant: schlägt der Update
    fehl, wird das geloggt und None zurückgegeben — der Scraping-Lauf läuft weiter.
    """
    zaehler = {}

    def mutator(existing):
        zaehler["added"] = 0  # jeder Versuch fängt bei null an (s. `_cas`)
        by_id = {r.get("id"): r for r in existing if r.get("id")}
        for rec in new_records:
            ir = to_index_record(rec)
            if not ir["id"]:
                continue
            alt = by_id.get(ir["id"])
            if alt is None:
                zaehler["added"] += 1
            else:
                ir = _feld_erhaltend(alt, ir)
            by_id[ir["id"]] = ir
        return list(by_id.values())

    try:
        n = _cas(s3, mutator)
        print(f"[s3sitzungen] {INDEX_KEY}: {n} Sitzungen "
              f"({zaehler.get('added', 0)} neu)", flush=True)
        return n
    except Exception as e:  # noqa: BLE001 - Index-Update darf den Lauf nie killen
        print(f"[s3sitzungen] Merge fehlgeschlagen (ignoriert): {e!r}", flush=True)
        return None
