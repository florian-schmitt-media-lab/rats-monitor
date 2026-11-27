"""Import der Funde einer Testseite in das Fund-Schema (docs/storyalarm.md).

Quelle: eine handgeschriebene Testseite (HTML), per `--seite`
übergeben. Erst kommen die ausführlichen Funde in Reihenfolge der Seite,
danach die Kurzliste.

Drei Schritte, getrennt testbar:

1. `parse_seite(html)`: deterministischer Parser (stdlib `html.parser`), liefert
   Funde ohne `vorlage_id`/`docid`; die Vorlagennummern der Seite stehen in
   `anker.vorlagennummern`.
2. `aufloesen(fund, lookup, lies=None)`: Vorlagennummer -> `vorlage_id` nur über
   einen echten Lookup im öffentlichen Index, `docid` über die bestehende
   Ableitung (`build_fulltext_db._docid_from_url` / `_session_docid`). Mit
   `lies` wird unter den Dokumenten der Vorlage das gewählt, in dem das Zitat
   steht.
3. `storyalarm_fund.pruefe_dossier`, wie für jeden Fund.

Was der Parser nicht füllen kann (verlauf, akten, beteiligte,
frage_pressestelle, kurz, kennzahl, ereignis_am), bleibt leer; das füllt eine
spätere Anreicherung.

CLI: `python storyalarm_import_testlauf.py --seite <html> --out <dir>` schreibt
`index/musterstadt.json`, `funde/musterstadt/<id>.json` und `fehlt.json` im Layout
des Buckets unter `storyalarm/` in ein lokales Verzeichnis. Liest nur öffentlich
(Index und Sidecars aus dem Daten-Bucket), schreibt nichts nach GCS.
"""
import argparse
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request
from html.parser import HTMLParser

import storyalarm_fund
import storyalarm_katalog

SLUG = "musterstadt"
GEFUNDEN_AM = "2026-09-21"
DATEN_BASIS = "https://storage.googleapis.com/example-ratsmonitor-data"

# Vorlagennummern der Testseite (Muster DS/2023/1955-03). Weitere Formate der
# RIS-Familien kommen erst mit weiteren Kommunen.
VORLAGENNUMMER = re.compile(r"\bDS/\d{4}/\d{3,5}(?:-\d{2})*\b")
_PDF_VORLAGE = re.compile(r"/vorlagen/(DS_\d{4}_\d{3,5}(?:-\d{2})*)(?:/|\.pdf)")

# Die Kurzliste ist auf der Seite nicht nach Themen gruppiert. Kategorie und
# Signal ihrer Funde ordnet, wer eine Seite importiert, hier redaktionell zu
# (Titelanfang -> (Kategorie, Signale)), etwa
#   "Ampel an der Schulstraße": ("vorhaben", ["wiederholte_anfrage"]).
# Ein Kurzlisten-Fund ohne Zuordnung bricht den Import ab.
KURZLISTE: dict = {}

_LINKTEXT_OHNE_INHALT = {"vorlage", "antrag", "anlage", "pdf", "protokoll"}


# --- Kleiner DOM über html.parser ----------------------------------------------

_LEER = {"br", "img", "meta", "link", "hr", "input", "source", "wbr"}


class Knoten:
    def __init__(self, tag, attrs=None, eltern=None):
        self.tag, self.attrs, self.eltern = tag, dict(attrs or {}), eltern
        self.kinder = []

    @property
    def klassen(self):
        return (self.attrs.get("class") or "").split()

    def elemente(self):
        return [k for k in self.kinder if isinstance(k, Knoten)]

    def alle(self, tag=None, klasse=None):
        for k in self.elemente():
            if (tag is None or k.tag == tag) and (klasse is None or klasse in k.klassen):
                yield k
            yield from k.alle(tag, klasse)

    def erstes(self, tag=None, klasse=None):
        return next(self.alle(tag, klasse), None)

    def text(self, ohne=None):
        teile = []
        for k in self.kinder:
            if isinstance(k, str):
                teile.append(k)
            elif ohne is None or not ohne(k):
                teile.append(k.text(ohne))
        return "".join(teile)


class _Baumbauer(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.wurzel = Knoten("#root")
        self.aktuell = self.wurzel

    def handle_starttag(self, tag, attrs):
        k = Knoten(tag, attrs, self.aktuell)
        self.aktuell.kinder.append(k)
        if tag not in _LEER:
            self.aktuell = k

    def handle_startendtag(self, tag, attrs):
        self.aktuell.kinder.append(Knoten(tag, attrs, self.aktuell))

    def handle_endtag(self, tag):
        k = self.aktuell
        while k is not None and k.tag != tag:
            k = k.eltern
        if k is not None and k.eltern is not None:
            self.aktuell = k.eltern

    def handle_data(self, data):
        self.aktuell.kinder.append(data)


def _baum(html: str) -> Knoten:
    b = _Baumbauer()
    b.feed(html)
    b.close()
    return b.wurzel


def _flach(text) -> str:
    return " ".join(str(text or "").replace("­", "").split())


# --- Bausteine ---------------------------------------------------------------------

def _kategorien_der_uebersicht(wurzel) -> dict:
    """{fund-N: kategorie} aus der Gruppierung der Übersicht (nav#uebersicht)."""
    nav = next((n for n in wurzel.alle("nav") if n.attrs.get("id") == "uebersicht"), None)
    if nav is None:
        raise ValueError("Übersicht (nav#uebersicht) fehlt")
    nach_label = {v: k for k, v in storyalarm_katalog.KATEGORIEN.items()}
    out, aktuell = {}, None
    for li in nav.alle("li"):
        if "tkopf" in li.klassen:
            aktuell = nach_label.get(_flach(li.text()))
            continue
        a = li.erstes("a")
        if a is not None and aktuell and (a.attrs.get("href") or "").startswith("#fund-"):
            out[a.attrs["href"][1:]] = aktuell
    return out


def zitat_teile(text: str):
    """(Zitate ohne Anführungszeichen, Text zwischen den Zitaten).

    „…“ zählt verschachtelt; ‚…‘ bleibt Teil des Zitats. Steht kein
    Anführungszeichen da, ist der ganze Text das Zitat.
    """
    if "„" not in text:
        return [_flach(text)], []
    zitate, zwischen, puffer, tiefe = [], [], [], 0
    aussen = []
    for z in text:
        if z == "„":
            if tiefe == 0:
                if _flach("".join(aussen)).strip(" ….,;:"):
                    zwischen.append(_flach("".join(aussen)))
                aussen = []
            else:
                puffer.append(z)
            tiefe += 1
        elif z == "“" and tiefe > 0:
            tiefe -= 1
            if tiefe == 0:
                zitate.append(_flach("".join(puffer)))
                puffer = []
            else:
                puffer.append(z)
        elif tiefe > 0:
            puffer.append(z)
        else:
            aussen.append(z)
    if puffer:
        zitate.append(_flach("".join(puffer)))
    if _flach("".join(aussen)).strip(" ….,;:"):
        zwischen.append(_flach("".join(aussen)))
    return [z for z in zitate if z], zwischen


_SATZENDE = re.compile(r"\.\s+(?=[A-ZÄÖÜ„])")


def _quelle_und_hinweis(qq):
    """Quelle = erster Satz der Quellzeile, Hinweis = der Rest. Linktexte wie
    „Vorlage“ fallen weg, sprechende Linktexte bleiben."""
    def ohne(k):
        return k.tag == "a" and _flach(k.text()).casefold() in _LINKTEXT_OHNE_INHALT
    text = _flach(qq.text(ohne=ohne))
    text = re.sub(r"\s+([.,;:])", r"\1", text).strip(" ·")
    m = _SATZENDE.search(text)
    if not m:
        return text, None
    return text[:m.start() + 1], text[m.end():].strip(" ·") or None


def _links(knoten) -> list:
    return [a.attrs["href"] for a in knoten.alle("a") if a.attrs.get("href", "").startswith("http")]


def _vorlagennummer_aus_url(url):
    m = _PDF_VORLAGE.search(url or "")
    return m.group(1).replace("_", "/") if m else None


def _tabelle(tabelle, titel=""):
    zeilen = [z for z in tabelle.alle("tr")]
    spalten, daten = [], []
    for z in zeilen:
        zellen = [k for k in z.elemente() if k.tag in ("th", "td")]
        werte = [_flach(k.text()) for k in zellen]
        if zellen and all(k.tag == "th" for k in zellen) and not spalten:
            spalten = werte
        else:
            daten.append(werte)
    return {"art": "tabelle", "titel": titel, "spalten": spalten, "zeilen": daten}


def _rumpf(nr, kategorie, signale, staerke, begruendung, titel, befund):
    return {
        "v": 1, "id": storyalarm_fund.fund_id_testlauf(nr, SLUG), "slug": SLUG, "gebiet": SLUG,
        "herkunft": "testlauf", "testlauf_nr": nr, "bestand": True,
        "kategorie": kategorie, "signale": signale,
        "staerke": staerke, "staerke_begruendung": begruendung,
        "titel": titel, "kurz": None, "kennzahl": None, "befund": befund,
        "ereignis_am": None, "gefunden_am": GEFUNDEN_AM,
        "anker": {"vorlage_ids": [], "vorlagennummern": []},
        "belege": [], "verlauf": None, "kontext": [], "offen": [], "akten": [], "beteiligte": [],
        "erzeugt": {"stufe": 3, "laufzeit": "parser", "modell": None, "am": GEFUNDEN_AM,
                    "prompt_version": None},
        "zuordnung": {"bestaetigt_durch": []},
    }


def _staerke(roh):
    roh = _flach(roh).casefold()
    if roh == "stark":
        return "stark", None
    if roh == "mittel":
        return "mittel", None
    return "mittel", roh  # „mittel bis stark“: Schema kennt zwei Stufen


def _nummern(*texte) -> list:
    out = []
    for t in texte:
        for n in VORLAGENNUMMER.findall(t or ""):
            if n not in out:
                out.append(n)
    return out


def _fund_ausfuehrlich(article, nr, kategorie) -> dict:
    titel = _flach(article.erstes("h3").text())
    grad = article.erstes("span", "grad")
    staerke, begruendung = _staerke(grad.text() if grad else "")
    signale = [_flach(s.text()) for s in article.alle("span", "marke")]
    befund_p = article.erstes("p", "befund")
    fund = _rumpf(nr, kategorie, signale, staerke, begruendung, titel,
                  _flach(befund_p.text()) if befund_p else "")

    abschnitt, gruppe, kontext_titel = None, None, ""
    for el in article.elemente():
        if el.tag == "h4":
            kopf = _flach(el.text())
            haupt, _, rest = kopf.partition(":")
            haupt, rest = haupt.strip().upper(), rest.strip()
            if haupt.startswith("BELEGE"):
                abschnitt, gruppe, kontext_titel = "belege", rest or None, rest
            elif haupt.startswith("KONTEXT"):
                abschnitt, kontext_titel = "kontext", rest
            elif haupt.startswith("OFFEN"):
                abschnitt = "offen"
            else:
                abschnitt = None
            continue
        if el.tag == "p" and "staerke" in el.klassen:
            b = el.erstes("b")
            text = _flach(el.text(ohne=lambda k: k is b))
            fund["staerke_begruendung"] = text or fund["staerke_begruendung"]
            continue
        if abschnitt == "belege" and el.tag == "blockquote":
            for q in el.alle("p", "q"):
                fund["belege"].append(_beleg(q, len(fund["belege"]) + 1, gruppe, fund["belege"]))
        elif abschnitt in ("belege", "kontext") and el.tag == "table":
            fund["kontext"].append(_tabelle(el, kontext_titel or ""))
            kontext_titel = ""
        elif abschnitt in ("belege", "kontext") and el.tag == "p":
            block = {"art": "absatz", "text": _flach(el.text())}
            if kontext_titel and abschnitt == "kontext":
                block["titel"] = kontext_titel
                kontext_titel = ""
            fund["kontext"].append(block)
        elif abschnitt == "offen" and el.tag == "div":
            for p in el.alle("p"):
                fund["offen"].append({"text": _flach(p.text()), "frage_pressestelle": None,
                                      "abwesenheit_geprueft": None})
    alles = [b["quelle"] for b in fund["belege"]] + [b["zitat"] for b in fund["belege"]]
    alles += [_vorlagennummer_aus_url(b["pdf_url"]) or "" for b in fund["belege"]]
    for block in fund["kontext"]:
        alles.append(block.get("text") or "")
        alles.extend(" ".join(z) for z in block.get("zeilen") or [])
    fund["anker"]["vorlagennummern"] = _nummern(*alles)
    return fund


def _beleg(q, nr, gruppe, bisher) -> dict:
    qq = q.erstes("span", "qq")
    roh = q.text(ohne=lambda k: k is qq)
    zitate, zwischen = zitat_teile(roh)
    quelle, hinweis = _quelle_und_hinweis(qq) if qq is not None else ("", None)
    links = _links(qq) if qq is not None else []
    beleg = {"nr": nr, "zitat": " […] ".join(zitate), "quelle": quelle, "hinweis": hinweis,
             "gruppe": gruppe, "vorlage_id": None, "docid": None,
             "pdf_url": links[0] if links else None, "geprueft": False}
    if len(links) > 1:
        beleg["links"] = links  # weitere Fundstellen der Quellzeile, Kandidaten für die Prüfung
    if zwischen:
        beleg["zwischentext"] = zwischen
    if verweist_auf_vorigen(quelle) and bisher:
        beleg["pdf_url"] = beleg["pdf_url"] or bisher[-1]["pdf_url"]
        beleg["ebenda"] = bisher[-1]["nr"]
    return beleg


_VORIGER = re.compile(r"^(?:ebenda|ebd\.|dasselbe dokument|derselbe protokollauszug)"
                      r"|im selben (?:protokoll|protokollauszug|dokument)"
                      r"|in (?:derselben vorlage|demselben protokoll)", re.I)


def verweist_auf_vorigen(quelle) -> bool:
    """„Ebenda“, „Dasselbe Dokument“, „im selben Protokollauszug“: dieselbe Fundstelle
    wie der vorige Beleg."""
    return bool(_VORIGER.search(quelle or ""))


def _fund_kurz(li, nr) -> dict:
    titel = _flach(li.erstes("span", "t").text())
    zuordnung = next((v for k, v in KURZLISTE.items() if titel.startswith(k)), None)
    if zuordnung is None:
        raise ValueError(f"Kurzliste: keine Zuordnung für {titel!r}")
    kategorie, signale = zuordnung
    g = li.erstes("span", "g")
    staerke, begruendung = _staerke(g.text() if g else "")
    d = li.erstes("span", "d")
    s = li.erstes("span", "s")
    befund = _flach(d.text()) if d else ""
    fund = _rumpf(nr, kategorie, list(signale), staerke, begruendung, titel, befund)
    if s is not None:
        quellen = _flach(s.text(ohne=lambda k: k.tag == "a"
                                and _flach(k.text()).casefold() in _LINKTEXT_OHNE_INHALT))
        fund["kontext"] = [{"art": "absatz", "text": "Quellen: " + quellen.rstrip(". ")}]
        links = _links(s)
        if links:
            fund["kontext"][0]["pdf_url"] = links[0]
        fund["anker"]["vorlagennummern"] = _nummern(quellen, *(_vorlagennummer_aus_url(u) or "" for u in links))
    return fund


def parse_seite(html: str) -> list:
    """Alle Funde der Seite: erst die ausführlichen (Nr. 1 bis n), dann die Kurzliste."""
    wurzel = _baum(html)
    kategorien = _kategorien_der_uebersicht(wurzel)
    funde = []
    for article in wurzel.alle("article", "fund"):
        nr = len(funde) + 1
        anker = article.attrs.get("id")
        if anker not in kategorien:
            raise ValueError(f"{anker}: nicht in der Übersicht")
        funde.append(_fund_ausfuehrlich(article, nr, kategorien[anker]))
    weitere = next((s for s in wurzel.alle("section") if s.attrs.get("id") == "weitere"), None)
    if weitere is not None:
        for li in weitere.alle("li"):
            if li.erstes("span", "t") is not None:
                funde.append(_fund_kurz(li, len(funde) + 1))
    return funde


# --- Auflösung ----------------------------------------------------------------------

def lookup_aus_records(records, slug=SLUG) -> dict:
    """{Vorlagennummer: Record} aus dem öffentlichen Index, nur für `slug`."""
    out = {}
    for r in records:
        if r.get("slug") == slug and r.get("vorlagennummer"):
            out.setdefault(r["vorlagennummer"], r)
    return out


def slug_aus_url(url):
    """Kommune eines Daten-Bucket-Links (`…/<slug>/vorlagen|sitzungen/…`), sonst None."""
    import s3util
    basis = f"{s3util.PUBLIC_BASE}/"
    if not (url or "").startswith(basis):
        return None
    m = re.match(r"([a-z0-9-]+)/(?:vorlagen|sitzungen)/", url[len(basis):])
    return m.group(1) if m else None


def docid_aus_url(url):
    """Sidecar-Docid über die bestehende Ableitung (build_fulltext_db), sonst None.
    Die Kommune steht im Link; eine Testseite kann auch den Landkreis zitieren."""
    import build_fulltext_db
    import s3util
    slug = slug_aus_url(url)
    if slug is None:
        return None
    basis = f"{s3util.PUBLIC_BASE}/"
    if url.startswith(f"{basis}{slug}/vorlagen/"):
        return build_fulltext_db._docid_from_url({"slug": slug}, {"url": url})
    return build_fulltext_db._session_docid(url[len(basis):], slug)


def _dokument_urls(record) -> list:
    docs = sorted(record.get("dokumente") or [], key=lambda d: d.get("reihenfolge") or 0)
    return [d["url"] for d in docs if d.get("url")]


def aufloesen(fund_roh, lookup, lies=None, protokolle=None):
    """(Fund mit vorlage_id/docid, Liste der Lücken). Die Eingabe bleibt unverändert."""
    import copy
    fund = copy.deepcopy(fund_roh)
    nr = fund.get("testlauf_nr")
    fehlt, gemeldet = [], set()

    def melde_nummer(n):
        if n not in gemeldet:
            gemeldet.add(n)
            fehlt.append({"art": "vorlagennummer", "nr": n, "fund": nr})

    vorige, vorige_url = None, None
    for b in fund.get("belege") or []:
        erbt = verweist_auf_vorigen(b.get("quelle"))
        nummer = _vorlagennummer_aus_url(b.get("pdf_url"))
        if nummer is None and erbt and vorige is not None:
            nummer = vorige
        if nummer is None and not (b.get("pdf_url") or "").count("/sitzungen/"):
            gefunden = _nummern(b.get("quelle"))
            nummer = gefunden[0] if gefunden else None
        vorige = nummer
        record = lookup.get(nummer) if nummer else None
        if nummer and record is None:
            melde_nummer(nummer)
        b["vorlage_id"] = record["id"] if record else None

        kandidaten = []
        urls = [vorige_url if erbt else None, b.get("pdf_url")] + list(b.get("links") or [])
        if record is not None:
            urls += _dokument_urls(record)
            urls += [fs.get("pdf_url") for fs in (protokolle or {}).get(record["id"]) or []]
        for u in urls:
            if u and u not in kandidaten:
                kandidaten.append(u)
        gewaehlt = kandidaten[0] if kandidaten else None
        if lies is not None:
            for url in kandidaten:
                text = lies(docid_aus_url(url))
                if text and storyalarm_fund.zitat_belegt(b.get("zitat"), text):
                    gewaehlt = url
                    break
        b["docid"] = docid_aus_url(gewaehlt)
        vorige_url = gewaehlt
        if gewaehlt and gewaehlt != b.get("pdf_url"):
            b["pdf_url"] = gewaehlt
        if b["docid"] is None:
            fehlt.append({"art": "beleg_ohne_docid", "fund": nr, "beleg": b.get("nr")})

    ids = []
    for n in (fund.get("anker") or {}).get("vorlagennummern") or []:
        record = lookup.get(n)
        if record is None:
            melde_nummer(n)
        else:
            ids.append(record["id"])
    ids += [b["vorlage_id"] for b in fund.get("belege") or [] if b.get("vorlage_id")]
    fund.setdefault("anker", {})["vorlage_ids"] = sorted(set(ids))
    return fund, fehlt


# --- Import und CLI ---------------------------------------------------------------

def _ein_fund(roh, lookup, lies, protokolle=None):
    fund, fehlt = aufloesen(roh, lookup, lies=lies, protokolle=protokolle)
    verworfen = []
    geprueft, grund, _ = storyalarm_fund.pruefe_dossier(
        fund, lies or (lambda _d: None), verworfen.append,
        ungeprueft_behalten=True, mindest_belege=0)
    if geprueft is None:  # nur ohne Titel möglich; die Seite hat keinen solchen Fund
        raise ValueError(f"Fund {roh.get('testlauf_nr')} verworfen: {grund}")
    for v in verworfen:
        if v["art"] == "beleg":
            art = "beleg_ungeprueft" if v["grund"].endswith("behalten") else "beleg_verworfen"
            fehlt.append({"art": art, "fund": roh.get("testlauf_nr"),
                          "beleg": v["nr"], "grund": v["grund"]})
        else:
            fehlt.append({"fund": roh.get("testlauf_nr"), **v})
    return geprueft, fehlt


def importiere(html, lookup, lies=None, parallel=1, protokolle=None):
    """(Funde, Lücken) für die ganze Seite, in Reihenfolge der Seite."""
    rohe = parse_seite(html)
    if parallel > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=parallel) as ex:
            ergebnisse = list(ex.map(lambda r: _ein_fund(r, lookup, lies, protokolle), rohe))
    else:
        ergebnisse = [_ein_fund(r, lookup, lies, protokolle) for r in rohe]
    funde = [f for f, _ in ergebnisse]
    fehlt = [l for _, ls in ergebnisse for l in ls]
    return funde, fehlt


def _hole(url, cache: pathlib.Path):  # http-konvention: eigener Bucket (DATEN_BASIS)
    """Öffentliche Datei lesen, mit lokalem Cache; 404 -> None."""
    ziel = cache / re.sub(r"[^A-Za-z0-9._-]", "_", url.split("://", 1)[-1])
    if ziel.exists():
        roh = ziel.read_bytes()
        return None if roh == b"\0404" else roh
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            roh = r.read()
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        roh = None
    cache.mkdir(parents=True, exist_ok=True)
    ziel.write_bytes(b"\0404" if roh is None else roh)
    return roh


def lookup_aus_netz(cache: pathlib.Path) -> dict:
    roh = _hole(f"{DATEN_BASIS}/data/explorer.json", cache)
    daten = json.loads(roh)
    records = daten.get("records", daten) if isinstance(daten, dict) else daten
    return lookup_aus_records(records)


def protokolle_aus_netz(cache: pathlib.Path) -> dict:
    """Fundstellen Vorlage -> Protokoll (`data/protokoll-index.json`): Zitate aus
    Abstimmungssatz und Beratungsverlauf stehen im Protokoll, nicht in der Vorlage."""
    roh = _hole(f"{DATEN_BASIS}/data/protokoll-index.json", cache)
    return (json.loads(roh) or {}).get("fundstellen") or {} if roh else {}


# Eine Testseite kann neben der Kommune den Landkreis zitieren. `lies(docid)`
# kennt die Kommune nicht; versucht wird in dieser Reihenfolge.
LESE_SLUGS = (SLUG, "lkos")


def leser_aus_netz(cache: pathlib.Path, slugs=LESE_SLUGS):
    def lies(docid):
        if not docid:
            return None
        for slug in slugs:
            roh = _hole(f"{DATEN_BASIS}/{slug}/text/{docid}.txt", cache)
            if roh is not None:
                text = roh.decode("utf-8", errors="replace")
                return text if text.strip() else None  # leer = Bild-Scan ohne OCR
        return None
    return lies


def zahlen(funde) -> dict:
    belege = [b for f in funde for b in f["belege"]]
    return {
        "funde": len(funde),
        "funde_mit_belegen": sum(1 for f in funde if f["belege"]),
        "belege": len(belege),
        "belege_mit_vorlage_id": sum(1 for b in belege if b.get("vorlage_id")),
        "belege_mit_docid": sum(1 for b in belege if b.get("docid")),
        "belege_geprueft": sum(1 for b in belege if b.get("geprueft")),
        "belege_verworfen": sum(f["pruefung"]["belege_verworfen"] for f in funde),
        "offen_umformuliert": sum(f["pruefung"]["entfallen"]["umformuliert"] for f in funde),
        "funde_mit_vorlage_id": sum(1 for f in funde if f["anker"]["vorlage_ids"]),
    }


def _schreibe(pfad: pathlib.Path, obj):
    pfad.parent.mkdir(parents=True, exist_ok=True)
    pfad.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main(argv=None) -> int:
    import os
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", required=True, help="Zielordner, entspricht storyalarm/ im Bucket")
    ap.add_argument("--seite", required=True, help="Testseite (HTML)")
    ap.add_argument("--cache", default=None, help="Cache für Index und Sidecars (Default <out>/.cache)")
    ap.add_argument("--ohne-netz", action="store_true", help="kein Lookup, keine Sidecars")
    ap.add_argument("--seriell", action="store_true")
    args = ap.parse_args(argv)

    out = pathlib.Path(args.out)
    cache = pathlib.Path(args.cache) if args.cache else out / ".cache"
    html = pathlib.Path(args.seite).read_text(encoding="utf-8")
    if args.ohne_netz:
        lookup, lies, protokolle = {}, None, {}
    else:
        lookup, lies = lookup_aus_netz(cache), leser_aus_netz(cache)
        protokolle = protokolle_aus_netz(cache)
    parallel = 1 if args.seriell else max(1, (os.cpu_count() or 4) - 2)
    funde, fehlt = importiere(html, lookup, lies=lies, parallel=parallel, protokolle=protokolle)

    stand = f"{GEFUNDEN_AM}T00:00:00+00:00"
    for f in funde:
        _schreibe(out / "funde" / SLUG / f"{f['id']}.json", f)
    eintraege = [storyalarm_fund.index_eintrag(f) for f in funde]
    _schreibe(out / "index" / f"{SLUG}.json", {"v": 1, "slug": SLUG, "stand": stand, "funde": eintraege})
    _schreibe(out / "verweise.json", {"v": 1, "stand": stand, **storyalarm_fund.verweise(eintraege)})
    _schreibe(out / "fehlt.json", fehlt)
    print(json.dumps(zahlen(funde), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
