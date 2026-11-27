"""Claude-Code-Laufzeit des Recherche-Agenten (Storyalarm Rückblick).

Designziel: der Rückblick (Backfill über fünf Jahre) läuft über
Florians Claude-Code-Abo statt über die API. Dafür gibt es keine Schleife in
Python, sondern Dateien, die Claude-Code-Subagenten abarbeiten (Muster:
Memory „archiv-summaries-claude-workflow“, kompakte Itemliste für ein
resume-fähiges Workflow-Skript):

1. `auftraege_schreiben` legt je Item `auftrag-<id>.json` (System- und
   Nutzerprompt, Schema, Eingabe) ab, dazu `anleitung.md` (wie ein Subagent die
   Werkzeug-CLI nutzt und seine Antwort schreibt) und `items.json`
   (`[[id, signal], …]`).
2. Je Item ruft ein Subagent die CLI `storyalarm_werkzeug.py` mit
   `--protokoll protokoll-<id>.jsonl` und schreibt `antwort-<id>.json`.
3. `antworten_einlesen` schickt jede Antwort durch dieselbe Prüfung wie der
   Nachtlauf (`storyalarm_recherche.abschliessen`, darin
   `storyalarm_fund.pruefe_dossier`) und gleicht Abwesenheiten mit dem
   Protokoll ab.

Nichts hier schreibt nach GCS; veröffentlicht wird danach über
`storyalarm_store.veroeffentliche`.
"""
import json
import pathlib
import sys

import llm
import storyalarm_fund as sf
import storyalarm_katalog as katalog
import storyalarm_recherche as rc

HERKUNFT = "rueckblick"
WERKZEUG_CLI = pathlib.Path(__file__).resolve().parent / "storyalarm_werkzeug.py"

ANLEITUNG = """# Storyalarm-Recherche: Anleitung für einen Subagenten

Du bekommst eine Id `<id>`. Dein Auftrag steht in `{out}/auftrag-<id>.json`:
`system` (Rolle und Regeln), `user` (der Hinweis oder der zu ergänzende Fund) und
`schema` (das JSON-Schema deiner Antwort). Lies die Datei ganz und halte dich an
die Regeln in `system`.

## Werkzeuge

Alle Werkzeuge laufen über eine Kommandozeile und geben JSON aus. Hänge immer
`--protokoll {out}/protokoll-<id>.jsonl` an: das Protokoll ist der Nachweis für
jede Aussage, dass etwas fehlt (`abwesenheit_geprueft.abfrage` muss wörtlich die
`abfrage` einer Suche mit `treffer_gesamt: 0` sein).

```
{py} {cli} {db} --daten {daten} --protokoll {out}/protokoll-<id>.jsonl --slug {slug} suche "Begriffe" [--von JJJJ-MM-TT] [--bis JJJJ-MM-TT] [--limit 20]
{py} {cli} {db} --daten {daten} --protokoll {out}/protokoll-<id>.jsonl lies <docid> [--von 0] [--bis 12000]
{py} {cli} {db} --daten {daten} --protokoll {out}/protokoll-<id>.jsonl vorlage <vorlage_id oder DS/2025/0123>
{py} {cli} {db} --daten {daten} --protokoll {out}/protokoll-<id>.jsonl beschluss <vorlage_id>
{py} {cli} {db} --daten {daten} --protokoll {out}/protokoll-<id>.jsonl personen "Vorname Nachname"
```

- `suche`: alle Begriffe müssen vorkommen, Wortanfänge reichen. Liefert
  `abfrage`, `treffer_gesamt` und Treffer mit `docid`, `vorlage_id`, Titel,
  Datum, Ausschnitt.
- `lies`: Textfenster eines Dokuments; `laenge` und `weiter` zeigen, ob mehr
  folgt. Zitate kopierst du zeichengenau aus diesem Text.
- `vorlage`, `beschluss`, `personen`: Stammdaten, Abstimmungssatz, Mandatsträger.

## Antwort

Schreibe genau ein JSON-Objekt nach `schema` nach `{out}/antwort-<id>.json`
(ohne Text drumherum). Ids (`docid`, `vorlage_id`, `sitzung_id`) übernimmst du
aus den Werkzeugergebnissen. Die Prüfung danach verwirft jeden Beleg, dessen
Zitat nicht wörtlich im Dokument steht, und jede Abwesenheit ohne passende
Suche im Protokoll.
"""


def _schreibe(pfad, obj):
    pfad.write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def _item_kurz(item, modus):
    if modus == "neu":
        return [item.get("id"), item.get("signal")]
    return [item.get("id"), item.get("testlauf_nr") or (item.get("signale") or [None])[0]]


def auftraege_schreiben(kandidaten_oder_funde, out_dir, modus, *, kontext=None, db_path="<db>",
                        daten_dir="<daten>", python=None) -> list:
    """Je Item `auftrag-<id>.json`, dazu `anleitung.md` und `items.json`. Gibt die Ids zurück."""
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    kontext = {"herkunft": HERKUNFT, **(kontext or {})}
    meta = {k: kontext.get(k) for k in ("heute", "slug", "kommune", "herkunft")}
    items = []
    for item in kandidaten_oder_funde:
        a = rc.baue_auftrag(item, kontext, modus)
        _schreibe(out / f"auftrag-{a['id']}.json",
                  {**a, "schema": llm.cli_schema(a["schema"]), "kontext": meta})
        items.append(_item_kurz(item, modus))
    _schreibe(out / "items.json", items)
    (out / "anleitung.md").write_text(
        ANLEITUNG.format(out=out, py=python or sys.executable, cli=WERKZEUG_CLI, db=db_path,
                         daten=daten_dir, slug=meta.get("slug") or "<slug>"), encoding="utf-8")
    return [i[0] for i in items]


def _protokoll(pfad):
    if not pfad.exists():
        return []
    out = []
    for zeile in pfad.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(zeile))
        except ValueError:
            continue
    return out


class _NurLesen:
    """Ersatz-Werkzeuge, wenn nur `lies` übergeben wurde: Ids bleiben dann, wie die Antwort sie nennt."""

    def __init__(self, lies):
        self.volltext = lies
        self.protokoll = []


def antworten_einlesen(out_dir, lies, *, werkzeuge=None, modell="claude-code") -> dict:
    """Jede `antwort-<id>.json` durch die Prüfung. Rückgabe
    `{funde, verworfen, fehlend, bericht}`; `bericht` zählt über alle Items."""
    out = pathlib.Path(out_dir)
    werkzeuge = werkzeuge or _NurLesen(lies)
    funde, verworfen, fehlend = [], [], []
    bericht = {"auftraege": 0, "funde": 0, "verworfen": 0, "fehlend": 0, "belege_gesamt": 0,
               "belege_verworfen": 0, "abwesenheit_unbelegt": 0, "verlauf_zahl_ohne_zitat": 0}
    for pfad in sorted(out.glob("auftrag-*.json")):
        auftrag = json.loads(pfad.read_text(encoding="utf-8"))
        bericht["auftraege"] += 1
        aid = auftrag["id"]
        antwort = out / f"antwort-{aid}.json"
        if not antwort.exists():
            fehlend.append(aid)
            continue
        try:
            dossier = llm.extract_json(antwort.read_text(encoding="utf-8"))
            grund = None
        except llm.LLMError as ex:
            dossier, grund = None, f"Antwort unlesbar: {ex}"[:200]
        ergebnis = {"dossier": dossier, "abbruch": grund, "laufzeit": "claude", "modell": modell,
                    "kosten_usd": 0.0}
        r = rc.abschliessen(auftrag, ergebnis, werkzeuge, auftrag.get("kontext") or {}, lies=lies,
                            werkzeug_protokoll=_protokoll(out / f"protokoll-{aid}.jsonl"))
        for k in ("abwesenheit_unbelegt", "verlauf_zahl_ohne_zitat"):
            bericht[k] += r["bericht"].get(k, 0)
        if r["fund"]:
            funde.append(r["fund"])
            p = r["fund"].get("pruefung") or {}
            bericht["belege_gesamt"] += p.get("belege_gesamt", 0)
            bericht["belege_verworfen"] += p.get("belege_verworfen", 0) + p.get("belege_neu_verworfen", 0)
        else:
            verworfen.append(r["verworfen"])
    bericht["funde"], bericht["verworfen"], bericht["fehlend"] = len(funde), len(verworfen), len(fehlend)
    return {"funde": funde, "verworfen": verworfen, "fehlend": fehlend, "bericht": bericht}


# --- Rückblick: bündeln und ins Journal --------------------------------------------------------

FUNDSTELLE_HINWEIS = 400


def buendeln(kandidaten, funde):
    """Stufe-1-Kandidaten für den Rückblick vorbereiten. Rückgabe
    `(vertreter, buendel, zuordnung)`: `zuordnung` {kandidat_id: fund_id} für
    Kandidaten, die zu einem bestehenden Fund gehören (`storyalarm_fund.zuordnung`);
    vom Rest je Vorlage ein Vertreter (das Signal, das im Katalog vorn steht), die
    übrigen Signale derselben Vorlage reisen als `details.weitere_hinweise_derselben_vorlage`
    mit. Ein Agent je Vorlage statt je Signal: sonst recherchieren zwei Agenten
    denselben Vorgang und liefern zwei Funde. `buendel` {vertreter_id: [ids]}."""
    zuordnung, rest = {}, []
    for k in kandidaten:
        fid = sf.zuordnung(k, funde)
        if fid:
            zuordnung[k["id"]] = fid
        else:
            rest.append(k)
    rang = {s: i for i, s in enumerate(katalog.SIGNALE)}
    gruppen = {}
    for k in rest:
        gruppen.setdefault(k.get("vorlage_id") or k.get("sitzung_id") or k["id"], []).append(k)
    vertreter, buendel = [], {}
    for g in gruppen.values():
        g = sorted(g, key=lambda k: (rang.get(k.get("signal"), len(rang)), k["id"]))
        v = dict(g[0])
        if len(g) > 1:
            v["details"] = {**(v.get("details") or {}), "weitere_hinweise_derselben_vorlage": [
                {"signal": k.get("signal"), "fundstelle": (k.get("fundstelle") or "")[:FUNDSTELLE_HINWEIS],
                 "ausloeser": k.get("ausloeser")} for k in g[1:]]}
        vertreter.append(v)
        buendel[v["id"]] = [k["id"] for k in g]
    return vertreter, buendel, zuordnung


def rueckblick_ergebnis(eingelesen, buendel, vertreter, *, heute, doppelt=None):
    """Aus `antworten_einlesen` die zu veröffentlichenden Funde und die Journal-Updates
    ({kandidat_id: (status, info)}, Form von `storyalarm_stufe2._status_schreiben`).

    Doppelte Funde (der Vertreter gehört zu einem schon angenommenen Fund) gehen als
    Bestätigung an diesen; starke Funde werden zuerst angenommen. `doppelt`
    {fund_id: ziel_fund_id} trägt das Urteil „derselbe Vorgang“, das an den Vorlagen
    nicht zu sehen ist (ein Abgleich der Titel); liegt das Ziel nicht unter den neuen
    Funden, zeigen nur die Journal-Updates darauf, und der Aufrufer ergänzt dort
    `bestaetigt_durch`. Fehlende Antworten
    bleiben offen, damit ein zweiter Durchgang sie findet."""
    if not isinstance(vertreter, dict):     # Liste aus buendeln()
        vertreter = {v["id"]: v for v in vertreter}
    marke = {"am": heute, "rueckblick": True}
    funde = sorted(eingelesen.get("funde") or [],
                   key=lambda f: (f.get("staerke") != "stark", f.get("id")))
    angenommen, updates = [], {}
    for f in funde:
        rep_id = ((f.get("zuordnung") or {}).get("bestaetigt_durch") or [None])[0]
        ids = buendel.get(rep_id, [rep_id] if rep_id else [])
        rep = vertreter.get(rep_id)
        ziel_id = (doppelt or {}).get(f.get("id")) \
            or next((a["id"] for a in angenommen if a["id"] == f.get("id")), None) \
            or (sf.zuordnung(rep, angenommen) if rep else None)
        if ziel_id:
            ziel = next((a for a in angenommen if a["id"] == ziel_id), None)
            if ziel is not None:
                liste = ziel.setdefault("zuordnung", {}).setdefault("bestaetigt_durch", [])
                liste.extend(i for i in ids if i not in liste)
            for i in ids:
                updates[i] = ("fund", {"fund_id": ziel_id, "zugeordnet": True, **marke})
            continue
        f = {**f, "zuordnung": {**(f.get("zuordnung") or {}),
                                "bestaetigt_durch": list(dict.fromkeys(
                                    ((f.get("zuordnung") or {}).get("bestaetigt_durch") or []) + ids))}}
        angenommen.append(f)
        for i in ids:
            updates[i] = ("fund", {"fund_id": f["id"], "zugeordnet": i != rep_id, **marke})
    for v in eingelesen.get("verworfen") or []:
        for i in buendel.get(v.get("kandidat_id"), [v.get("kandidat_id")]):
            updates[i] = ("verworfen", {"grund": v.get("grund"), **marke})
    return angenommen, updates
