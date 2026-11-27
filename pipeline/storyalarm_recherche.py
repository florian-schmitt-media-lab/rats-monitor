"""Recherche-Agent des Storyalarms (Stufe 2): aus einem Kandidaten ein Fund.

Vertrag: docs/storyalarm.md („Drei Stufen“, „Fund“). Der Agent
sucht im Volltext, liest verwandte Vorlagen, bildet Summe oder Trend und
schreibt Befund, Kontext und „Offen und zu prüfen“ wie die Testseite; jede
Aussage trägt ein Zitat, das `storyalarm_fund.pruefe_dossier` im Sidecar
findet.

Aufbau:
- `baue_auftrag` (rein): System- und Nutzerprompt plus Schema. Zwei Modi:
  `neu` (Kandidat aus Stufe 1) und `anreichern` (Funde der Testseite, deren
  Titel, Befund, Kontext und Belege feststehen).
- Eine **Laufzeit** führt den Auftrag aus: `fuehre_aus(auftrag, werkzeuge,
  budget) -> {dossier, abbruch, kosten_usd, modell, laufzeit, usage, aufrufe}`.
  OpenAI im Nachtlauf (`storyalarm_laufzeit_openai`), Claude Code im Rückblick
  (`storyalarm_laufzeit_claude`, schreibt Aufträge und liest Antworten).
- `abschliessen` macht aus dem Dossier einen Fund. Für beide Laufzeiten
  gleich, und nur hier wird dem Modell etwas abgenommen oder nicht geglaubt:
  Ids, `pdf_url` und `person_id` kommen aus dem Index; Abwesenheiten gelten
  nur mit einer protokollierten Suche ohne Treffer; Verlaufswerte nur, wenn
  die Zahl im Zitat steht; Akten werden chronologisch sortiert.

Prompt-Regeln sind positiv formuliert (Projekt-Lehre aus dem Markup-Sidecar:
ein Verbot im Prompt kostete 19 Pflicht-Fettungen); `test_storyalarm_recherche`
hält das fest.
"""
import copy
import json
import pathlib
import re

import storyalarm_fund
import storyalarm_katalog

PROMPT_VERSION = 2
MODI = ("neu", "anreichern")
# Laufende Nummern zweier Muster-Funde der importierten Testseite: einer aus der
# Kategorie Aufsicht, einer aus Abstimmungen mit Personen, alle Zitate im Sidecar
# geprüft. Bewusst keine Geld-Funde, damit das Modell den Ton übernimmt und nicht
# eine Kostenreihe abschreibt.
BEISPIEL_NRS = (4, 11)
KURZ_MAX = 220
AKTEN_ROLLEN = ["vorlage", "protokoll", "anfrage", "antrag", "anlage", "bericht", "sitzung"]

REGELN = [
    "Vorgehen in zwei Schritten: Zuerst findest du mit `suche` den ganzen Vorgang über Jahre und "
    "Gremien hinweg (frühere Beschlüsse, Fortschreibungen, Anfragen, Protokolle), mit Suchbegriffen "
    "aus dem Text der Akten und Vorlagennummern wie DS/2025/0123. Danach liest du die tragenden "
    "Dokumente mit `lies` und belegst wörtlich.",
    "Jede Aussage in Befund, Kontext, Verlauf und unter `offen` stützt sich auf einen Beleg: ein "
    "wörtliches Zitat aus einem Dokument, das du mit `lies` gelesen hast, samt seiner `docid`. Du "
    "kopierst das Zitat zeichengenau aus dem gelesenen Text. Eine Auslassung […] überspringt "
    f"höchstens {storyalarm_fund.AUSLASSUNG_MAX_ABSTAND} Zeichen (einen Einschub oder ein, zwei "
    "Sätze), und die Teile stehen in der Reihenfolge des Dokuments; weiter auseinanderliegende "
    "Stellen belegst du als eigene Belege mit eigener Nummer.",
    "Ids (`docid`, `vorlage_id`, `sitzung_id`) übernimmst du genau so, wie die Werkzeuge sie liefern.",
    "Der Titel benennt sachlich Gegenstand und Zahl oder Vorgang, im Stil „Feuerwache: von "
    "3,9 auf 6,7 Millionen Euro“. Die Bewertung überlässt du der Redaktion.",
    "Eine Person steht unter `beteiligte` mit dem wörtlichen Satz aus Protokoll oder Vorlage, der "
    "ihren Nachnamen trägt (meist der Abstimmungssatz), als `zitat`; derselbe Satz steht auch unter "
    "`belege`. Protokolle nennen Gegenstimmen und Enthaltungen; du formulierst so, dass es trägt: "
    "„X ist als Gegenstimme protokolliert“.",
    "Eine Aussage, dass etwas fehlt oder ausblieb, stützt du auf eine eigene `suche` mit null "
    "Treffern; deren `abfrage` trägst du wörtlich mit `treffer: 0` in `abwesenheit_geprueft` ein. "
    "Ohne eine solche Suche lautet der Satz „In den ausgewerteten öffentlichen Unterlagen findet "
    "sich dazu nichts.“",
    "Für Einschübe und Gegensätze nimmst du Komma, Doppelpunkt, Klammern oder einen neuen Satz. "
    "Den Strich setzt du allein in Spannen wie 2021–2026 oder 9–17 Uhr.",
    "`staerke` ist „stark“, wenn jede tragende Zahl und jeder tragende Satz wörtlich belegt ist und "
    "die Geschichte ohne weitere Annahme trägt, sonst „mittel“. `staerke_begruendung` sagt in ein "
    "bis zwei Sätzen, worauf das Urteil ruht.",
    "Unter `offen` stehen mindestens drei Punkte, die eine Redakteurin bei der Pressestelle der "
    "Stadt klären würde; jeder Punkt hat in `frage_pressestelle` eine fertige, höfliche und konkrete "
    "Frage, die sich ohne Vorwissen beantworten lässt.",
    "`verlauf` zeigt eine Zahlenreihe (Kosten, Anzahl oder Quote) mit mindestens zwei Punkten. "
    "Jeder Wert steht genau so im Zitat des Belegs, auf den `beleg_nr` zeigt. Eigene Summen und "
    "Differenzen gehören in den Befund, gekennzeichnet als eigene Rechnung. Ohne belegte Reihe ist "
    "`verlauf` null.",
    "Grafik und Schlagzeile erzählen dieselbe Geschichte: Vergleichen `titel` oder `kennzahl` zwei "
    "Werte („von 12,8 auf 19,4 Millionen Euro“, „+52 % gegenüber dem Ansatz“), stehen beide im "
    "`verlauf`. Der Ausgangswert ist der erste Punkt; nennen die Unterlagen nur den Betrag ohne Datum, "
    "steht er als `referenz` mit `rolle` „ausgang“ da. Eine Obergrenze, ein Ziel oder eine "
    "Gesamtsumme, an der die Reihe gemessen wird, ist `referenz` mit `rolle` „vergleich“. Eine "
    "Reihe zeigt eine einzige Größe im Lauf der Zeit, jeder Punkt mit Datum; stehen verschiedene "
    "Größen nebeneinander (Plan und Ergebnis, Antrag und Bewilligung, einzelne Tranchen und ihre "
    "Summe), kommen sie in eine Tabelle unter `kontext`.",
    "`akten` listet die Dokumente des Vorgangs chronologisch, das älteste zuerst, mit Datum, Rolle, "
    "kurzem Titel und der Id aus den Werkzeugen.",
    "`kategorie` ist ein Schlüssel aus dem Katalog unten, `signale` sind Signal-Schlüssel von dort, "
    "das auslösende Signal zuerst.",
    "`kurz` fasst den Fund in höchstens 220 Zeichen für Liste und Mail; `kennzahl` ist die eine "
    "Zahl, die ihn trägt (etwa „+87 % seit 2019“), sonst null. `ereignis_am` ist das Datum des "
    "jüngsten Ereignisses im Vorgang (JJJJ-MM-TT).",
    "Du liest Abstimmungssätze ganz: „Einstimmig angenommen“ im Ausschuss heißt oft, dass die "
    "Vorlage ohne Empfehlung weitergereicht wurde. Ein Formularfeld zu „Alternativen zum "
    "Beschlussvorschlag“ beschreibt verworfene Alternativen, also das Gegenteil des Beschlusses.",
]
REGEL_VERWERFEN = (
    "Zeigt die Recherche einen Fehlalarm (Formularfeld, Vertragsbaustein, verneinte Aussage, "
    "Routinevorgang ohne Abweichung), schreibst du den Grund in `verwerfen` und hältst die übrigen "
    "Felder knapp. Bei einer Geschichte ist `verwerfen` null.")


# --- Schema ------------------------------------------------------------------------------
# Von Hand strikt (additionalProperties false, alle Felder required), weil
# `llm.strict_schema` in `anyOf` nicht absteigt.

def _obj(props):
    return {"type": "object", "properties": props, "additionalProperties": False,
            "required": list(props)}


def _str(nullable=False):
    return {"type": ["string", "null"]} if nullable else {"type": "string"}


def _int(nullable=False):
    return {"type": ["integer", "null"]} if nullable else {"type": "integer"}


def _arr(items):
    return {"type": "array", "items": items}


def _oder_null(schema):
    return {"anyOf": [schema, {"type": "null"}]}


_BELEG = _obj({"nr": _int(), "zitat": _str(), "quelle": _str(), "hinweis": _str(True),
               "docid": _str(), "vorlage_id": _str(True)})
_VERLAUF = _obj({
    "art": {"type": "string", "enum": ["kosten", "zaehlung", "quote"]},
    "einheit": {"type": "string", "enum": ["EUR", "anzahl", "prozent"]},
    "titel": _str(),
    "punkte": _arr(_obj({"datum": _str(), "wert": {"type": "number"}, "label": _str(),
                         "vorlage_id": _str(True),
                         "status": {"type": "string", "enum": ["beschlossen", "kenntnis", "beantragt", "zitiert"]},
                         "beleg_nr": _int()})),
    "referenz": _oder_null(_obj({"wert": {"type": "number"}, "label": _str(),
                                 "rolle": {"type": "string", "enum": ["ausgang", "vergleich"]}})),
})
_KONTEXT = _obj({"art": {"type": "string", "enum": ["absatz", "tabelle"]}, "text": _str(True),
                 "titel": _str(True), "spalten": _arr(_str()), "zeilen": _arr(_arr(_str())),
                 "beleg_nrs": _arr(_int())})
_OFFEN = _obj({"text": _str(), "frage_pressestelle": _str(True),
               "abwesenheit_geprueft": _oder_null(_obj({"behauptung": _str(), "abfrage": _str(),
                                                        "treffer": _int()}))})
_AKTE = _obj({"datum": _str(True), "rolle": {"type": "string", "enum": AKTEN_ROLLEN}, "titel": _str(),
              "vorlage_id": _str(True), "sitzung_id": _str(True), "docid": _str(True)})
_BETEILIGT = _obj({"art": {"type": "string", "enum": ["person", "fraktion", "gremium", "institution"]},
                   "name": _str(), "rolle_text": _str(), "zitat": _str(True), "beleg_nr": _int(True)})

DOSSIER_SCHEMA = {"name": "storyalarm_dossier", "strict": True, "schema": _obj({
    "verwerfen": _str(True),
    "kategorie": {"type": "string", "enum": list(storyalarm_katalog.KATEGORIEN)},
    "signale": _arr({"type": "string", "enum": list(storyalarm_katalog.SIGNALE)}),
    "staerke": {"type": "string", "enum": ["stark", "mittel"]},
    "staerke_begruendung": _str(),
    "titel": _str(), "kurz": _str(), "kennzahl": _str(True), "befund": _str(),
    "ereignis_am": _str(True),
    "anker": _obj({"vorlage_ids": _arr(_str())}),
    "belege": _arr(_BELEG),
    "verlauf": _oder_null(_VERLAUF),
    "kontext": _arr(_KONTEXT),
    "offen": _arr(_OFFEN),
    "akten": _arr(_AKTE),
    "beteiligte": _arr(_BETEILIGT),
})}

ANREICHERN_SCHEMA = {"name": "storyalarm_anreicherung", "strict": True, "schema": _obj({
    "kurz": _str(), "kennzahl": _str(True), "ereignis_am": _str(True),
    "neue_belege": _arr(_BELEG),
    "verlauf": _oder_null(_VERLAUF),
    "offen": _arr(_OFFEN),
    "akten": _arr(_AKTE),
    "beteiligte": _arr(_BETEILIGT),
})}

# Werkzeuge im Format der Chat-Completions-API; die Claude-Laufzeit beschreibt
# dieselben fünf als CLI (storyalarm_werkzeug.py).
WERKZEUGE = [
    {"type": "function", "function": {
        "name": "suche", "strict": True,
        "description": "Volltextsuche (FTS5) über Vorlagen, Anlagen und Protokolle einer Kommune. "
                       "Alle Begriffe müssen vorkommen; Wortanfänge reichen (Feuer findet "
                       "Feuerwache). Liefert Trefferzahl, die reproduzierbare `abfrage` und "
                       "Treffer mit docid, vorlage_id, Titel, Datum und Textausschnitt.",
        "parameters": _obj({"q": _str(), "slug": _str(True), "von": _str(True), "bis": _str(True),
                            "limit": _int(True)})}},
    {"type": "function", "function": {
        "name": "lies", "strict": True,
        "description": "Text eines Dokuments, Fenster von `von` bis `bis` (Zeichen, Standard 0 bis "
                       "12000). `laenge` und `weiter` sagen, ob mehr Text folgt.",
        "parameters": _obj({"docid": _str(), "von": _int(True), "bis": _int(True)})}},
    {"type": "function", "function": {
        "name": "vorlage", "strict": True,
        "description": "Stammdaten einer Vorlage (vorlage_id wie melle:4711 oder "
                       "Vorlagennummer wie DS/2025/0123): Betreff, Art, Freigabe, Beratungsfolge, "
                       "Docids von Vorlage und Anlagen, PDF.",
        "parameters": _obj({"vorlage_id": _str()})}},
    {"type": "function", "function": {
        "name": "beschluss", "strict": True,
        "description": "Beschlussergebnis einer Vorlage aus dem Protokoll: Ergebnis, Mehrheit, "
                       "Gremium, Sitzungsdatum und der wörtliche Abstimmungssatz.",
        "parameters": _obj({"vorlage_id": _str()})}},
    {"type": "function", "function": {
        "name": "personen", "strict": True,
        "description": "Mandatsträger der Kommune nach Namen; liefert person_id und Fraktion nur "
                       "bei eindeutigem Treffer.",
        "parameters": _obj({"name": _str(), "slug": _str(True)})}},
]


# --- Beispiele ----------------------------------------------------------------------------

def _kuerze(text, n):
    text = str(text or "")
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " …"


def beispiel_kompakt(fund) -> dict:
    """Ein Fund der Testseite als Muster: Ton, Titel, Befund, Belege, Kontext, Offen."""
    return {
        "titel": fund.get("titel"), "kategorie": fund.get("kategorie"), "signale": fund.get("signale"),
        "staerke": fund.get("staerke"), "staerke_begruendung": fund.get("staerke_begruendung"),
        "befund": fund.get("befund"),
        "belege": [{"nr": b.get("nr"), "zitat": _kuerze(b.get("zitat"), 400), "quelle": b.get("quelle"),
                    "hinweis": b.get("hinweis")} for b in (fund.get("belege") or [])[:4]],
        "kontext": [{k: v for k, v in blk.items() if k in ("art", "text", "titel", "spalten", "zeilen")}
                    for blk in (fund.get("kontext") or [])[:2]],
        "offen": [{"text": o.get("text")} for o in (fund.get("offen") or [])[:3]],
    }


def beispiele_aus_funde(funde, nrs=BEISPIEL_NRS, ausser=()) -> list:
    """Die Muster-Funde (Testlauf-Nummern `nrs`, in dieser Reihenfolge) aus einer Fundliste."""
    nach_nr = {f.get("testlauf_nr"): f for f in funde
               if f.get("herkunft") == "testlauf" and f.get("id") not in set(ausser)}
    return [nach_nr[n] for n in nrs if n in nach_nr]


def lade_beispiele(import_dir, nrs=BEISPIEL_NRS, ausser=(), slug="musterstadt") -> list:
    """Muster aus dem lokalen Import (`storyalarm_import_testlauf.py --out`)."""
    d = pathlib.Path(import_dir) / "funde" / slug
    funde = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("f-*.json"))]
    return beispiele_aus_funde(funde, nrs, ausser)


# --- Auftrag --------------------------------------------------------------------------------

def _katalog_text() -> str:
    kat = "\n".join(f"- {k}: {v}" for k, v in storyalarm_katalog.KATEGORIEN.items())
    sig = "\n".join(f"- {k} ({v['label']}, Kategorie {v['kategorie']})"
                    for k, v in storyalarm_katalog.SIGNALE.items())
    return f"Kategorien:\n{kat}\n\nSignale:\n{sig}"


def _system(kontext, modus, eigene_id) -> str:
    regeln = REGELN + ([REGEL_VERWERFEN] if modus == "neu" else [])
    beispiele = [beispiel_kompakt(b) for b in (kontext.get("beispiele") or [])
                 if b.get("id") != eigene_id][:2]
    teile = [
        "Du bist der Recherche-Agent des Ratsmonitors für die Lokalpolitik-Redaktion einer "
        "Regionalzeitung. Du arbeitest mit den öffentlichen Ratsunterlagen einer Kommune "
        "(Vorlagen, Anlagen, Protokolle) und machst aus einem Hinweis einen belegten Fund, den eine "
        "Redakteurin ohne weitere Recherche einordnen und bei der Pressestelle nachfragen kann.",
        "REGELN\n" + "\n".join(f"{i}. {r}" for i, r in enumerate(regeln, 1)),
        "KATALOG\n" + _katalog_text(),
        "WERKZEUGE\nsuche, lies, vorlage, beschluss, personen. Jeder Aufruf wird protokolliert; "
        "die Abfrage einer Suche ohne Treffer ist dein Nachweis für eine Abwesenheit.",
    ]
    if beispiele:
        teile.append("MUSTER (Funde, die die Redaktion als sehr gut befunden hat; Ton, Titel, Befund, "
                     "Belege und offene Punkte so wie hier)\n"
                     + "\n\n".join(json.dumps(b, ensure_ascii=False, indent=1) for b in beispiele))
    teile.append("ANTWORT\nZum Schluss gibst du genau ein JSON-Objekt nach dem vorgegebenen Schema zurück.")
    return "\n\n".join(teile)


def _kandidat_text(k) -> dict:
    sig = storyalarm_katalog.SIGNALE.get(k.get("signal")) or {}
    return {"signal": k.get("signal"), "signal_label": sig.get("label"),
            "recherchefrage": sig.get("frage"), "docid": k.get("docid"),
            "vorlage_id": k.get("vorlage_id"), "sitzung_id": k.get("sitzung_id"),
            "datum": k.get("datum"), "fundstelle": k.get("fundstelle"),
            "ausloeser": k.get("ausloeser"), "details": k.get("details") or {}}


def _naechste_nr(fund) -> int:
    return max([b.get("nr") or 0 for b in fund.get("belege") or []] + [0]) + 1


def _fund_text(f) -> dict:
    return {"titel": f.get("titel"), "kategorie": f.get("kategorie"), "signale": f.get("signale"),
            "befund": f.get("befund"), "anker": f.get("anker"),
            "belege": [{k: b.get(k) for k in ("nr", "zitat", "quelle", "hinweis", "docid", "vorlage_id")}
                       for b in f.get("belege") or []],
            "kontext": f.get("kontext") or [],
            "offen": [{"index": i, "text": o.get("text")} for i, o in enumerate(f.get("offen") or [])]}


def baue_auftrag(kandidat, kontext, modus="neu") -> dict:
    """Rein: Prompt, Schema und Eingabe für eine Laufzeit."""
    if modus not in MODI:
        raise ValueError(f"unbekannter Modus {modus!r}")
    kontext = kontext or {}
    eigene_id = kandidat.get("id")
    kopf = (f"Kommune: {kontext.get('kommune') or kandidat.get('slug')} "
            f"(slug {kontext.get('slug') or kandidat.get('slug')}). Heute ist {kontext.get('heute')}.")
    if modus == "neu":
        user = (f"{kopf}\n\nDer Nachtlauf hat diesen Hinweis gefunden:\n"
                + json.dumps(_kandidat_text(kandidat), ensure_ascii=False, indent=1)
                + "\n\nRecherchiere den Vorgang und gib das Dossier zurück.")
        schema = DOSSIER_SCHEMA
    else:
        n = _naechste_nr(kandidat)
        user = (f"{kopf}\n\nDieser Fund steht fest; Titel, Befund, Kontext und Belege bleiben, wie sie sind:\n"
                + json.dumps(_fund_text(kandidat), ensure_ascii=False, indent=1)
                + "\n\nErgänze ihn: `kurz`, `kennzahl`, `ereignis_am`, `verlauf`, `akten` (alle Dokumente "
                "des Vorgangs, chronologisch), `beteiligte` und unter `offen` je bestehendem Punkt (gleiche "
                "Reihenfolge) die `frage_pressestelle`; weitere Punkte hängst du an, bis mindestens drei "
                "Fragen da sind. Für `verlauf`, `beteiligte` und neue Punkte brauchst du oft neue Belege: "
                f"die stehen unter `neue_belege`, nummeriert ab Nummer {n}. `verlauf` und `beteiligte` "
                "dürfen auf bestehende und neue Belegnummern zeigen.")
        schema = ANREICHERN_SCHEMA
    return {"id": eigene_id, "modus": modus, "prompt_version": PROMPT_VERSION,
            "system": _system(kontext, modus, eigene_id), "user": user, "schema": schema,
            "eingabe": kandidat}


# --- Prüfhilfen -------------------------------------------------------------------------------

_ZAHL = re.compile(r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:,\d+)?)\s*"
                   r"(Mrd\.?|Milliarden|Mio\.?|Millionen|Tsd\.?|Tausend)?", re.I)
_FAKTOR = {"mrd": 1e9, "milliarden": 1e9, "mio": 1e6, "millionen": 1e6, "tsd": 1e3, "tausend": 1e3}


def _zahlen(text):
    for m in _ZAHL.finditer(str(text or "")):
        x = float(m.group(1).replace(".", "").replace(",", "."))
        yield x
        if m.group(2):
            yield x * _FAKTOR[m.group(2).rstrip(".").lower()]


def zahl_im_zitat(wert, zitat) -> bool:
    """Steht `wert` als Zahl im Zitat (deutsche Schreibweise, auch „7,7 Millionen“)?"""
    try:
        wert = float(wert)
    except (TypeError, ValueError):
        return False
    return any(abs(x - wert) <= max(0.005, abs(wert) * 1e-6) for x in _zahlen(zitat))


def _datum(wert):
    return wert if isinstance(wert, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", wert) else None


def _kurz(text):
    text = " ".join(str(text or "").split())
    if len(text) <= KURZ_MAX:
        return text or None
    return text[:KURZ_MAX - 1].rsplit(" ", 1)[0].rstrip(" ,;:") + "…"


def _abwesenheit_pruefen(offen, werkzeug_protokoll, heute, bericht):
    """`abwesenheit_geprueft` bleibt nur mit einer vollständigen Suche dieser
    Abfrage und null Treffern. Eine gekappte Suche oder eine, aus der keine
    Abfrage wurde, ist kein Nachweis; ebenso ein Protokoll ohne diese Angabe."""
    leer = {e.get("abfrage") for e in werkzeug_protokoll or []
            if e.get("werkzeug") == "suche" and e.get("treffer") == 0
            and e.get("vollstaendig") is True and e.get("gekappt") is False}
    out = []
    for o in offen:
        o = dict(o)
        a = o.get("abwesenheit_geprueft")
        if a:
            if a.get("abfrage") in leer:
                o["abwesenheit_geprueft"] = {"behauptung": a.get("behauptung"), "abfrage": a["abfrage"],
                                             "treffer": 0, "geprueft_am": heute}
            else:
                o["abwesenheit_geprueft"] = None
                bericht["abwesenheit_unbelegt"] += 1
        else:
            o["abwesenheit_geprueft"] = None
        out.append(o)
    return out


def _belege_anreichern(belege, werkzeuge):
    """`vorlage_id` und `pdf_url` aus dem Index, nicht vom Modell."""
    out = []
    for b in belege or []:
        b = {k: b.get(k) for k in ("nr", "zitat", "quelle", "hinweis", "docid", "vorlage_id")}
        b["gruppe"] = None
        b["pdf_url"] = None
        if hasattr(werkzeuge, "dokument"):
            doc = werkzeuge.dokument(b.get("docid")) or {}
            b["vorlage_id"], b["pdf_url"] = doc.get("vorlage_id"), doc.get("pdf_url")
        out.append(b)
    return out


def _gueltige_vorlage(werkzeuge, vid):
    if not vid or not hasattr(werkzeuge, "vorlage_daten"):
        return None
    daten = werkzeuge.vorlage_daten(vid)
    return daten.get("vorlage_id") if daten else None


def _verlauf_normalisieren(verlauf, zitate, werkzeuge, bericht):
    if not verlauf:
        return None
    punkte = []
    for p in verlauf.get("punkte") or []:
        if not zahl_im_zitat(p.get("wert"), zitate.get(p.get("beleg_nr"), "")):
            bericht["verlauf_zahl_ohne_zitat"] += 1
            continue
        punkte.append({**p, "datum": _datum(p.get("datum")),
                       "label": storyalarm_fund.ohne_gedankenstrich(p.get("label")),
                       "vorlage_id": _gueltige_vorlage(werkzeuge, p.get("vorlage_id"))})
    punkte.sort(key=lambda p: p.get("datum") or "9999")
    return {**verlauf, "punkte": punkte}


def _akten_normalisieren(akten, werkzeuge):
    out = []
    for a in akten or []:
        vid = _gueltige_vorlage(werkzeuge, a.get("vorlage_id"))
        doc = werkzeuge.dokument(a.get("docid")) if a.get("docid") and hasattr(werkzeuge, "dokument") else None
        pdf = (doc or {}).get("pdf_url")
        if not pdf and vid:
            pdf = (werkzeuge.vorlage_daten(vid) or {}).get("pdf_url")
        out.append({"datum": _datum(a.get("datum")) or (doc or {}).get("datum"), "rolle": a.get("rolle"),
                    "titel": storyalarm_fund.ohne_gedankenstrich(a.get("titel")),
                    "vorlage_id": vid or (doc or {}).get("vorlage_id"),
                    "sitzung_id": (doc or {}).get("sitzung_id") or a.get("sitzung_id"),
                    "pdf_url": pdf})
    out.sort(key=lambda a: a.get("datum") or "9999")
    return out


def _beteiligte_normalisieren(beteiligte, werkzeuge, slug):
    out = []
    for b in beteiligte or []:
        b = {k: b.get(k) for k in ("art", "name", "rolle_text", "zitat", "beleg_nr")}
        b["person_id"] = None
        b["gremium_id"] = None
        if b.get("art") == "person" and hasattr(werkzeuge, "person_daten"):
            b["person_id"] = werkzeuge.person_daten(b.get("name"), slug).get("person_id")
        if b.get("beleg_nr") is None:
            b.pop("beleg_nr")
        out.append(b)
    return out


def _kontext_normalisieren(kontext):
    out = []
    for blk in kontext or []:
        if blk.get("art") == "tabelle":
            t = {"art": "tabelle", "titel": blk.get("titel") or "", "spalten": blk.get("spalten") or [],
                 "zeilen": blk.get("zeilen") or []}
            if blk.get("beleg_nrs") and len(blk["beleg_nrs"]) == len(t["zeilen"]):
                t["beleg_nrs"] = blk["beleg_nrs"]
            out.append(t)
        elif (blk.get("text") or "").strip():
            out.append({"art": "absatz", "text": blk["text"]})
    return out


def _pressefrage_sichern(fund):
    """Ein Fund ohne Frage bekommt die feste Frage des Signals."""
    if any(o.get("frage_pressestelle") for o in fund.get("offen") or []):
        return
    for s in fund.get("signale") or []:
        frage = (storyalarm_katalog.SIGNALE.get(s) or {}).get("frage")
        if frage:
            if fund.get("offen"):
                fund["offen"][0] = {**fund["offen"][0], "frage_pressestelle": frage}
            else:
                fund["offen"] = [{"text": frage, "frage_pressestelle": frage, "abwesenheit_geprueft": None}]
            return


def _zitate(belege):
    return {b.get("nr"): b.get("zitat") or "" for b in belege}


def _gebiet(slug):
    for gebiet, slugs in storyalarm_katalog.ABDECKUNG.items():
        if slug in slugs:
            return gebiet
    return slug


def _neuer_bericht():
    return {"abwesenheit_unbelegt": 0, "verlauf_zahl_ohne_zitat": 0, "belege_nummer_doppelt": 0}


# --- Abschluss -----------------------------------------------------------------------------------

def abschliessen(auftrag, ergebnis, werkzeuge, kontext, *, lies=None, werkzeug_protokoll=None):
    """Aus dem Laufzeit-Ergebnis ein geprüfter Fund oder ein Verwurf.

    Rückgabe `{fund, verworfen, protokoll, bericht, kosten_usd}`. Für beide
    Laufzeiten gleich; `werkzeug_protokoll` ist das Protokoll der Werkzeuge
    (Default `werkzeuge.protokoll`)."""
    kontext = kontext or {}
    heute = kontext.get("heute")
    eingabe = auftrag["eingabe"]
    modus = auftrag["modus"]
    lies = lies or werkzeuge.volltext
    werkzeug_protokoll = werkzeug_protokoll if werkzeug_protokoll is not None else getattr(werkzeuge, "protokoll", [])
    kosten = ergebnis.get("kosten_usd") or 0.0
    pruef_protokoll = []
    bericht = _neuer_bericht()

    def verwirf(grund, **extra):
        return {"fund": None, "kosten_usd": kosten, "protokoll": pruef_protokoll, "bericht": bericht,
                "verworfen": {"kandidat_id" if modus == "neu" else "fund_id": eingabe.get("id"),
                              "grund": grund, "abbruch": ergebnis.get("abbruch"), "am": heute, **extra}}

    dossier = ergebnis.get("dossier")
    if not dossier:
        return verwirf(ergebnis.get("abbruch") or "ohne Dossier")
    erzeugt = {"stufe": 2, "laufzeit": ergebnis.get("laufzeit"), "modell": ergebnis.get("modell"),
               "am": heute, "prompt_version": auftrag.get("prompt_version")}
    if modus == "neu":
        if (dossier.get("verwerfen") or "").strip():
            return verwirf(f"Agent: {dossier['verwerfen'].strip()}")
        fund = _neu_zusammensetzen(eingabe, dossier, werkzeuge, kontext, werkzeug_protokoll, bericht)
        geprueft, grund, _ = storyalarm_fund.pruefe_dossier(fund, lies, pruef_protokoll)
        if geprueft is None:
            return verwirf(grund)
        geprueft["erzeugt"] = erzeugt
    else:
        fund, neu_n, neu_weg = _anreichern_zusammensetzen(eingabe, dossier, werkzeuge, kontext,
                                                          werkzeug_protokoll, bericht, lies, pruef_protokoll)
        geprueft, grund, _ = storyalarm_fund.pruefe_dossier(fund, lies, pruef_protokoll,
                                                            ungeprueft_behalten=True)
        if geprueft is None:
            return verwirf(grund)
        geprueft["pruefung"]["belege_neu"] = neu_n
        geprueft["pruefung"]["belege_neu_verworfen"] = neu_weg
        geprueft["erzeugt"] = {**erzeugt, "vorher": eingabe.get("erzeugt")}
    _pressefrage_sichern(geprueft)
    geprueft["pruefung"]["bericht"] = bericht
    return {"fund": geprueft, "verworfen": None, "kosten_usd": kosten, "protokoll": pruef_protokoll,
            "bericht": bericht}


def _neu_zusammensetzen(kandidat, d, werkzeuge, kontext, werkzeug_protokoll, bericht):
    slug = kandidat.get("slug") or kontext.get("slug")
    signale = [kandidat.get("signal")] + [s for s in d.get("signale") or []
                                          if s in storyalarm_katalog.SIGNALE and s != kandidat.get("signal")]
    signale = [s for s in signale if s]
    kategorie = d.get("kategorie") if d.get("kategorie") in storyalarm_katalog.KATEGORIEN \
        else storyalarm_katalog.kategorie(signale)
    belege = _belege_anreichern(d.get("belege"), werkzeuge)
    anker = [v for v in (_gueltige_vorlage(werkzeuge, x) for x in (d.get("anker") or {}).get("vorlage_ids") or [])
             if v]
    k_vid = _gueltige_vorlage(werkzeuge, kandidat.get("vorlage_id"))
    if k_vid and k_vid not in anker:
        anker.insert(0, k_vid)
    if not anker:
        anker = sorted({b["vorlage_id"] for b in belege if b.get("vorlage_id")})
    anker = list(dict.fromkeys(anker))
    nummern = [n for n in ((werkzeuge.vorlage_daten(v) or {}).get("vorlagennummer") for v in anker) if n] \
        if hasattr(werkzeuge, "vorlage_daten") else []
    hauptsignal = signale[0] if signale else "unbekannt"
    herkunft = kontext.get("herkunft") or "nachtlauf"
    return {
        "v": 1, "id": storyalarm_fund.fund_id(slug, hauptsignal, anker), "slug": slug,
        "gebiet": _gebiet(slug), "herkunft": herkunft, "bestand": herkunft in ("testlauf", "rueckblick"),
        "kategorie": kategorie, "signale": signale, "staerke": d.get("staerke"),
        "staerke_begruendung": d.get("staerke_begruendung"), "titel": d.get("titel"),
        "kurz": _kurz(d.get("kurz")), "kennzahl": d.get("kennzahl"), "befund": d.get("befund"),
        "ereignis_am": _datum(d.get("ereignis_am")), "gefunden_am": kontext.get("heute"),
        "anker": {"vorlage_ids": anker, "vorlagennummern": nummern},
        "belege": belege,
        "verlauf": _verlauf_normalisieren(d.get("verlauf"), _zitate(belege), werkzeuge, bericht),
        "kontext": _kontext_normalisieren(d.get("kontext")),
        "offen": _abwesenheit_pruefen(d.get("offen") or [], werkzeug_protokoll, kontext.get("heute"), bericht),
        "akten": _akten_normalisieren(d.get("akten"), werkzeuge),
        "beteiligte": _beteiligte_normalisieren(d.get("beteiligte"), werkzeuge, slug),
        "zuordnung": {"bestaetigt_durch": [kandidat["id"]] if kandidat.get("id") else []},
    }


def _anreichern_zusammensetzen(alt, d, werkzeuge, kontext, werkzeug_protokoll, bericht, lies, pruef_protokoll):
    """Bestehender Fund plus Ergänzung. Neue Belege werden zuerst allein geprüft;
    die alten bleiben Zeichen für Zeichen, auch die ungeprüften des Imports."""
    fund = copy.deepcopy(alt)
    vergeben = {b.get("nr") for b in fund.get("belege") or []}
    kandidaten = []
    for b in _belege_anreichern(d.get("neue_belege"), werkzeuge):
        if b.get("nr") in vergeben or not isinstance(b.get("nr"), int):
            bericht["belege_nummer_doppelt"] += 1
            continue
        vergeben.add(b["nr"])
        kandidaten.append(b)
    # Jeder neue Beleg einzeln: die strenge Prüfung verwirft sonst alle, wenn einer fällt.
    neu_ok = []
    for b in kandidaten:
        probe, _, _ = storyalarm_fund.pruefe_dossier({"titel": "neuer Beleg", "belege": [b]}, lies,
                                                     pruef_protokoll)
        if probe:
            neu_ok.extend(probe["belege"])
    neu_weg = len(d.get("neue_belege") or []) - len(neu_ok)
    fund["belege"] = list(fund.get("belege") or []) + neu_ok
    slug = fund.get("slug") or kontext.get("slug")
    fund["kurz"] = _kurz(d.get("kurz")) or fund.get("kurz")
    fund["kennzahl"] = d.get("kennzahl") or fund.get("kennzahl")
    fund["ereignis_am"] = _datum(d.get("ereignis_am")) or fund.get("ereignis_am")
    fund["verlauf"] = _verlauf_normalisieren(d.get("verlauf"), _zitate(fund["belege"]), werkzeuge, bericht) \
        or fund.get("verlauf")
    fund["akten"] = _akten_normalisieren(d.get("akten"), werkzeuge) or fund.get("akten") or []
    fund["beteiligte"] = _beteiligte_normalisieren(d.get("beteiligte"), werkzeuge, slug) \
        or fund.get("beteiligte") or []
    ergaenzt = _abwesenheit_pruefen(d.get("offen") or [], werkzeug_protokoll, kontext.get("heute"), bericht)
    offen = []
    for i, o in enumerate(fund.get("offen") or []):
        frage = ergaenzt[i].get("frage_pressestelle") if i < len(ergaenzt) else None
        offen.append({**o, "frage_pressestelle": o.get("frage_pressestelle") or frage})
    offen.extend(ergaenzt[len(offen):])
    fund["offen"] = offen
    return fund, len(d.get("neue_belege") or []), neu_weg


# --- Einstieg --------------------------------------------------------------------------------------

def recherchiere(kandidat, kontext, werkzeuge, laufzeit, budget, modus="neu") -> dict:
    """Ein Kandidat (oder im Modus `anreichern` ein Fund) durch Laufzeit und Prüfung.

    Rückgabe `{fund | None, verworfen | None, protokoll, kosten_usd, bericht,
    laufzeit}`; `protokoll` sind die Werkzeugaufrufe und die Prüfvermerke."""
    auftrag = baue_auftrag(kandidat, kontext, modus)
    start = len(getattr(werkzeuge, "protokoll", []))
    ergebnis = laufzeit.fuehre_aus(auftrag, werkzeuge, budget or {})
    werkzeug_protokoll = list(getattr(werkzeuge, "protokoll", []))[start:]
    r = abschliessen(auftrag, ergebnis, werkzeuge, kontext, werkzeug_protokoll=werkzeug_protokoll)
    r["protokoll"] = {"werkzeuge": werkzeug_protokoll, "pruefung": r["protokoll"]}
    r["laufzeit"] = {k: ergebnis.get(k) for k in ("laufzeit", "modell", "usage", "aufrufe", "abbruch",
                                                    "sekunden")}
    return r
