"""Werkzeuge des Recherche-Agenten (Storyalarm Stufe 2), lokal und nur lesend.

Vertrag: docs/storyalarm.md, Abschnitt „Drei Stufen“. Dieselben Werkzeuge
nutzen beide Laufzeiten: die OpenAI-Schleife im Nachtlauf
(`storyalarm_laufzeit_openai`) ruft `aufruf(name, args)`, ein Claude-Code-
Subagent im Rückblick ruft die CLI unten. Beide schreiben ein Protokoll.

Warum ein Protokoll: „dazu findet sich nichts“ ist eine Behauptung über den
ganzen Bestand. Sie gilt nur, wenn eine Suche mit genau
dieser Abfrage null Treffer hatte. `storyalarm_recherche` gleicht dafür jedes
`abwesenheit_geprueft` gegen `protokoll` ab; was dort nicht steht, wird zur
vorsichtigen Form.

Quellen: die FTS-DB des Volltexts (`build_fulltext_db`, Spalten `docs`), dazu
`explorer.json` (Vorlagen), `beschluss-status.json` und `personen-index.json`.
Der Text eines Dokuments kommt aus der DB (`body` ist der Sidecar-Text); fehlt
er dort, fragt `lies_sidecar(slug, docid)` nach.

CLI (JSON auf stdout, Protokoll als JSON-Zeilen):

    python3 storyalarm_werkzeug.py <db> [--daten DIR] [--protokoll DATEI] [--slug <slug>] \
        suche "<begriffe>" [--von JJJJ-MM-TT] [--bis JJJJ-MM-TT] [--limit 20]
        lies <docid> [--von 0] [--bis 12000]
        vorlage <vorlage_id oder Vorlagennummer>
        beschluss <vorlage_id>
        personen "<Name>"
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import sqlite3
import sys
import urllib.request

import s3util
import search_query
from build_fulltext_db import _docid_from_url, dokumente_mit_hauptpdf

LIES_FENSTER = 12000
SUCHE_LIMIT = 20
SUCHE_MAX = 50
# Interne Obergrenze der Trefferzählung; darüber heißt es „mindestens“.
SUCHE_ZAEHLEN_BIS = 1000
SNIPPET_WOERTER = 24
# Felder eines Suchtreffers, die das Modell nicht braucht (die Recherche holt
# `pdf_url` selbst aus dem Index); die CLI zeigt sie weiter.
_NUR_CLI = ("pdf_url", "slug")


def _heute():
    return dt.datetime.now(dt.timezone.utc).date().isoformat()


def _name_norm(name) -> str:
    """„Mustermann, Erika“ und „Erika Mustermann“ -> „erika mustermann“."""
    name = str(name or "").strip()
    if "," in name:
        nach, vor = name.split(",", 1)
        name = f"{vor.strip()} {nach.strip()}"
    return " ".join(name.casefold().split())


class LokaleWerkzeuge:
    """Suche, Lesen, Vorlage, Beschluss, Personen; jeder Aufruf landet in `protokoll`."""

    def __init__(self, db_path, explorer, beschluss_status, personen_index, lies_sidecar=None,
                 *, slug=None, heute=None):
        self.db_path = db_path
        self.slug = slug
        self.heute = heute or _heute()
        self.protokoll = []
        self._lies_sidecar = lies_sidecar or (lambda slug, docid: None)
        self._con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, check_same_thread=False)
        # Das Datum eines Treffers kennt die DB nur für Sitzungsdokumente; für
        # Vorlagen steht `freigabedatum` in explorer.json. Als SQL-Funktion greift
        # der Zeitfilter vor dem LIMIT (sonst schneidet die Relevanz die passenden
        # Treffer weg, und eine Suche mit Fundstellen sähe aus wie eine Nullsuche).
        self._con.create_function("sa_im_zeitraum", 6, self._im_zeitraum, deterministic=True)
        status = beschluss_status or {}
        self._status = status.get("status", status) if isinstance(status, dict) else {}
        self._personen = list(personen_index or [])
        self._vorlagen = {}
        self._nach_nummer = {}
        self._kommune = {}
        self._doc_vorlage = {}
        for rec in explorer or []:
            vid, slug_r = rec.get("id"), rec.get("slug")
            if not vid:
                continue
            self._vorlagen[vid] = rec
            if rec.get("vorlagennummer"):
                self._nach_nummer.setdefault((slug_r, rec["vorlagennummer"]), rec)
            if slug_r and (rec.get("kommune") or rec.get("stadt")):
                self._kommune.setdefault(slug_r, rec.get("kommune") or rec.get("stadt"))
            for d in dokumente_mit_hauptpdf(rec):
                if d.get("url"):
                    self._doc_vorlage.setdefault((slug_r, _docid_from_url(rec, d)), (rec, d))

    # --- Protokoll ------------------------------------------------------------

    def _melde(self, werkzeug, args, **ergebnis):
        eintrag = {"werkzeug": werkzeug, "args": args, **ergebnis,
                   "am": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
        self.protokoll.append(eintrag)
        return eintrag

    # --- suche ------------------------------------------------------------------

    @staticmethod
    def abfrage_text(q, slug, von=None, bis=None) -> str:
        """Die reproduzierbare Abfrage, wie sie in `abwesenheit_geprueft.abfrage` steht."""
        return f'suche q="{q}" slug={slug} von={von or "-"} bis={bis or "-"}'

    def _datum_und_vorlage(self, slug, docid, nummer, sitzungsdatum):
        rec = None
        paar = self._doc_vorlage.get((slug, docid))
        if paar:
            rec = paar[0]
        elif nummer:
            rec = self._nach_nummer.get((slug, nummer))
        if sitzungsdatum:
            return sitzungsdatum, (rec or {}).get("id")
        return (rec or {}).get("freigabedatum"), (rec or {}).get("id")

    def _im_zeitraum(self, slug, docid, nummer, sitzungsdatum, von, bis) -> int:
        """1, wenn das Datum des Dokuments im Zeitraum liegt oder fehlt."""
        datum = self._datum_und_vorlage(slug, docid, nummer, sitzungsdatum)[0]
        return int(not (datum and ((von and datum < von) or (bis and datum > bis))))

    def suche(self, q, slug=None, von=None, bis=None, limit=SUCHE_LIMIT) -> dict:
        slug = slug or self.slug
        limit = max(1, min(int(limit or SUCHE_LIMIT), SUCHE_MAX))
        abfrage = self.abfrage_text(q, slug, von, bis)
        match = search_query.build_match_query(q or "")
        treffer = []
        gekappt = False
        if match and slug:
            # Ohne Datum bleibt ein Treffer drin: eine Abwesenheitsprüfung
            # darf nicht an einer fehlenden Angabe scheitern.
            filter_sql, params = "", [match, slug]
            if von or bis:
                filter_sql = " AND sa_im_zeitraum(d.slug, d.doc_id, d.vorlagennummer, d.sitzungsdatum, ?, ?)"
                params += [von, bis]
            # Eine Zeile mehr als gezählt wird: so ist „genau die Grenze“ von „mehr“ zu unterscheiden.
            zeilen = self._con.execute(
                f"""SELECT d.doc_id, d.slug, d.vorlagennummer, d.betreff, d.rolle, d.label,
                           d.sitzungsdatum, d.sitzung_id, d.gremium, d.pdf_view_url,
                           snippet(docs_fts, 1, '«', '»', '…', {SNIPPET_WOERTER})
                      FROM docs_fts JOIN docs d ON d.id = docs_fts.rowid
                     WHERE docs_fts MATCH ? AND d.slug = ?{filter_sql}
                     ORDER BY {search_query.RANK}
                     LIMIT {SUCHE_ZAEHLEN_BIS + 1}""", params).fetchall()
            gekappt = len(zeilen) > SUCHE_ZAEHLEN_BIS
            for (docid, s, nummer, betreff, rolle, label, sdatum, sitzung, gremium, pdf,
                 snip) in zeilen[:SUCHE_ZAEHLEN_BIS]:
                datum, vid = self._datum_und_vorlage(s, docid, nummer, sdatum)
                treffer.append({"docid": docid, "slug": s, "vorlage_id": vid,
                                "vorlagennummer": nummer, "sitzung_id": sitzung,
                                "titel": betreff or label or "", "rolle": rolle, "gremium": gremium,
                                "datum": datum, "snippet": snip or "", "pdf_url": pdf})
        gesamt = len(treffer)
        # Vollständig heißt: die Suche lief wirklich und hat jeden Treffer gezählt.
        # Nur eine solche Suche mit null Treffern taugt als Abwesenheitsnachweis.
        vollstaendig = bool(match and slug) and not gekappt
        self._melde("suche", {"q": q, "slug": slug, "von": von, "bis": bis, "limit": limit},
                    abfrage=abfrage, treffer=gesamt, gekappt=gekappt, vollstaendig=vollstaendig)
        return {"abfrage": abfrage, "treffer_gesamt": gesamt, "gekappt": gekappt,
                "treffer": treffer[:limit]}

    # --- lies / volltext -----------------------------------------------------------

    def _text(self, docid, slug=None):
        """(slug, text) oder (None, None). Bei gleicher Docid in mehreren Kommunen
        gewinnt die verlangte, dann die Standard-Kommune, dann die erste."""
        if not docid:
            return None, None
        zeilen = self._con.execute("SELECT slug, body FROM docs WHERE doc_id = ?", (docid,)).fetchall()
        for wunsch in (slug, self.slug):
            if wunsch:
                for s, body in zeilen:
                    if s == wunsch:
                        return s, body or ""
        if zeilen and not slug:
            return zeilen[0][0], zeilen[0][1] or ""
        s = slug or self.slug
        text = self._lies_sidecar(s, docid) if s else None
        return (s, text) if text is not None else (None, None)

    def volltext(self, docid, slug=None):
        """Ungekürzter Text für `pruefe_dossier`; kein Werkzeugaufruf, kein Protokoll."""
        return self._text(docid, slug)[1]

    def lies(self, docid, von=0, bis=LIES_FENSTER, slug=None) -> dict:
        s, text = self._text(docid, slug)
        von = max(0, int(von or 0))
        if text is None:
            self._melde("lies", {"docid": docid, "von": von, "bis": bis}, laenge=None)
            return {"docid": docid, "fehler": "Dokument unbekannt oder ohne Text"}
        bis = len(text) if bis is None else min(int(bis), len(text))
        bis = max(bis, von)
        self._melde("lies", {"docid": docid, "von": von, "bis": bis}, laenge=len(text))
        return {"docid": docid, "slug": s, "laenge": len(text), "von": von, "bis": bis,
                "text": text[von:bis], "weiter": bis < len(text)}

    # --- dokument (intern) -------------------------------------------------------------

    def dokument(self, docid, slug=None):
        """Herkunft einer Docid (Vorlage, Sitzung, PDF, Datum) oder None. Intern,
        ohne Protokoll: damit füllt die Recherche `pdf_url` und `vorlage_id` der
        Belege, statt sie dem Modell zu glauben."""
        if not docid:
            return None
        zeilen = self._con.execute(
            "SELECT slug, vorlagennummer, betreff, rolle, label, sitzungsdatum, sitzung_id, gremium, "
            "pdf_view_url FROM docs WHERE doc_id = ?", (docid,)).fetchall()
        wunsch = [z for z in zeilen if z[0] == (slug or self.slug)] or zeilen
        if wunsch:
            s, nummer, betreff, rolle, label, sdatum, sitzung, gremium, pdf = wunsch[0]
            datum, vid = self._datum_und_vorlage(s, docid, nummer, sdatum)
            return {"docid": docid, "slug": s, "vorlage_id": vid, "vorlagennummer": nummer,
                    "sitzung_id": sitzung, "gremium": gremium, "rolle": rolle,
                    "titel": betreff or label or "", "datum": datum, "pdf_url": pdf}
        paar = self._doc_vorlage.get((slug or self.slug, docid))
        if paar:
            rec, d = paar
            return {"docid": docid, "slug": rec.get("slug"), "vorlage_id": rec.get("id"),
                    "vorlagennummer": rec.get("vorlagennummer"), "sitzung_id": None, "gremium": None,
                    "rolle": d.get("rolle"), "titel": rec.get("betreff") or "",
                    "datum": rec.get("freigabedatum"), "pdf_url": d.get("url")}
        return None

    # --- vorlage / beschluss ------------------------------------------------------------

    def _vorlage_rec(self, vorlage_id, slug=None):
        rec = self._vorlagen.get(vorlage_id)
        if rec is None and vorlage_id:
            rec = self._nach_nummer.get((slug or self.slug, vorlage_id))
        return rec

    def vorlage_daten(self, vorlage_id, slug=None):
        """Wie `vorlage`, ohne Protokoll (intern), None wenn unbekannt."""
        rec = self._vorlage_rec(vorlage_id, slug)
        if rec is None:
            return None
        docs = dokumente_mit_hauptpdf(rec)
        return {"vorlage_id": rec.get("id"), "slug": rec.get("slug"),
                "vorlagennummer": rec.get("vorlagennummer"), "betreff": rec.get("betreff"),
                "art": rec.get("vorlagenart"), "freigabe": rec.get("freigabedatum"),
                "beratungsfolge": [{k: b.get(k) for k in ("gremium", "sitzungsdatum", "status", "beschluss")}
                                   for b in rec.get("beratungen") or []],
                "docids": [_docid_from_url(rec, d) for d in docs if d.get("url")],
                "dokumente": [{"docid": _docid_from_url(rec, d), "rolle": d.get("rolle"),
                               "label": d.get("label")} for d in docs if d.get("url")],
                "pdf_url": rec.get("pdf_view_url") or (docs[0].get("url") if docs else None),
                "detail_url": rec.get("detail_url")}

    def vorlage(self, vorlage_id, slug=None) -> dict:
        daten = self.vorlage_daten(vorlage_id, slug)
        self._melde("vorlage", {"vorlage_id": vorlage_id}, gefunden=daten is not None)
        return daten or {"vorlage_id": vorlage_id, "fehler": "Vorlage nicht im Index"}

    def beschluss(self, vorlage_id) -> dict:
        rec = self._vorlage_rec(vorlage_id)
        vid = rec.get("id") if rec else vorlage_id
        e = self._status.get(vid) or {}
        self._melde("beschluss", {"vorlage_id": vorlage_id}, gefunden=bool(e))
        felder = ("ergebnis", "mehrheit", "stufe", "gremium", "sitzungsdatum", "beleg", "pdf_url")
        return {"vorlage_id": vid, **{k: e.get(k) for k in felder}}

    # --- personen ------------------------------------------------------------------------

    def kommune(self, slug=None):
        """Name der Kommune eines Slugs laut Index (für Prompt und Personensuche)."""
        return self._kommune.get(slug or self.slug)

    def person_daten(self, name, slug=None):
        """Eindeutige Person der Kommune oder Kandidatenzahl; intern, ohne Protokoll."""
        slug = slug or self.slug
        kommune = self._kommune.get(slug)
        ziel = _name_norm(name)
        treffer = {}
        for p in self._personen:
            if kommune and kommune not in (p.get("kommunen") or []):
                continue
            if _name_norm(p.get("name")) == ziel and p.get("canonical_id"):
                treffer[p["canonical_id"]] = p
        if len(treffer) != 1:
            return {"name": name, "person_id": None, "kandidaten": len(treffer)}
        p = next(iter(treffer.values()))
        return {"name": p.get("name"), "person_id": p["canonical_id"], "kandidaten": 1,
                "fraktion": (p.get("fraktion_je_kommune") or {}).get(kommune),
                "aktuell": p.get("aktuell")}

    def personen(self, name, slug=None) -> dict:
        daten = self.person_daten(name, slug)
        self._melde("personen", {"name": name, "slug": slug or self.slug},
                    eindeutig=daten["person_id"] is not None)
        return daten

    # --- Aufruf durch ein Modell -----------------------------------------------------------

    def aufruf(self, name, args) -> dict:
        """Ein Werkzeugaufruf aus der Modellschleife; Fehler werden Antwort, nie Ausnahme."""
        args = {k: v for k, v in (args or {}).items() if v is not None}
        try:
            if name == "suche":
                r = self.suche(args["q"], args.get("slug"), args.get("von"), args.get("bis"),
                               args.get("limit") or SUCHE_LIMIT)
                # Schlank fürs Modell: jede Suche bleibt bis zum Abschluss im Kontext
                # (Probelauf: fünf Suchen kosteten 33.000 Eingabe-Tokens je Folgerunde).
                r["treffer"] = [{k: v for k, v in t.items() if v is not None and k not in _NUR_CLI}
                                for t in r["treffer"]]
                return r
            if name == "lies":
                return self.lies(args["docid"], args.get("von") or 0, args.get("bis") or LIES_FENSTER)
            if name == "vorlage":
                return self.vorlage(args["vorlage_id"])
            if name == "beschluss":
                return self.beschluss(args["vorlage_id"])
            if name == "personen":
                return self.personen(args["name"], args.get("slug"))
        except (KeyError, TypeError, ValueError, sqlite3.Error) as ex:
            return {"fehler": f"{name}: {ex!r}"}
        return {"fehler": f"unbekanntes Werkzeug {name!r}"}


# --- CLI ----------------------------------------------------------------------------------

def sidecar_aus_netz(slug, docid):  # http-konvention: eigener Bucket
    """Text-Sidecar aus dem öffentlichen Daten-Bucket, None wenn nicht da."""
    try:
        with urllib.request.urlopen(f"{s3util.PUBLIC_BASE}/{slug}/text/{docid}.txt", timeout=30) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:                                   # noqa: BLE001
        return None


def _lade_json(pfad, default):
    try:
        return json.loads(pathlib.Path(pfad).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def aus_verzeichnis(db_path, daten_dir=None, *, slug=None, lies_sidecar=sidecar_aus_netz):
    """Werkzeuge mit `explorer.json`, `beschluss-status.json`, `personen-index.json`
    aus `daten_dir` (Default: das Verzeichnis der DB)."""
    d = pathlib.Path(daten_dir or os.path.dirname(os.path.abspath(db_path)))
    return LokaleWerkzeuge(db_path, _lade_json(d / "explorer.json", []),
                           _lade_json(d / "beschluss-status.json", {}),
                           _lade_json(d / "personen-index.json", []),
                           lies_sidecar, slug=slug)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Werkzeuge des Storyalarm-Recherche-Agenten (nur lesend).")
    ap.add_argument("db")
    ap.add_argument("--daten", help="Verzeichnis mit explorer.json, beschluss-status.json, personen-index.json")
    ap.add_argument("--protokoll", help="JSON-Zeilen-Datei, an die jeder Aufruf angehängt wird")
    ap.add_argument("--slug", default=None, help="Kommune, in der `suche` sucht")
    sub = ap.add_subparsers(dest="werkzeug", required=True)
    s = sub.add_parser("suche")
    s.add_argument("q")
    s.add_argument("--von")
    s.add_argument("--bis")
    s.add_argument("--limit", type=int, default=SUCHE_LIMIT)
    s = sub.add_parser("lies")
    s.add_argument("docid")
    s.add_argument("--von", type=int, default=0)
    s.add_argument("--bis", type=int, default=LIES_FENSTER)
    s = sub.add_parser("vorlage")
    s.add_argument("vorlage_id")
    s = sub.add_parser("beschluss")
    s.add_argument("vorlage_id")
    s = sub.add_parser("personen")
    s.add_argument("name")
    a = ap.parse_args(argv)
    w = aus_verzeichnis(a.db, a.daten, slug=a.slug)
    if a.werkzeug == "suche":
        aus = w.suche(a.q, a.slug, a.von, a.bis, a.limit)
    elif a.werkzeug == "lies":
        aus = w.lies(a.docid, a.von, a.bis)
    elif a.werkzeug == "vorlage":
        aus = w.vorlage(a.vorlage_id)
    elif a.werkzeug == "beschluss":
        aus = w.beschluss(a.vorlage_id)
    else:
        aus = w.personen(a.name, a.slug)
    if a.protokoll:
        with open(a.protokoll, "a", encoding="utf-8") as f:
            for e in w.protokoll:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
    json.dump(aus, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
