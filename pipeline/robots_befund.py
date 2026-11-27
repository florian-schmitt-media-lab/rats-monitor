#!/usr/bin/env python3
"""Befund: was erlaubt die robots.txt jedes eingetragenen Portals?

Fragt für jeden Host der Adapter-Registries (`CITIES`) und den Bürgerforen-Host
die robots.txt ab, mit demselben User-Agent und derselben Auslegung wie
`robots_txt` im Lauf, und prüft je Kommune die Pfade, die ihr Adapter
tatsächlich abruft (`PFADE`). Abgerufen wird nur die robots.txt, nichts sonst.

Schreibt `docs/robots-befund.md` (Datum, Host, Slugs, Status, Urteil je Pfad,
vollständiger Rohtext je Host; liefert ein Host HTML statt einer robots.txt,
steht dort nur ein Hinweis). Exit 1, sobald ein eingetragenes Portal einen
genutzten Pfad verbietet. Taugt damit als wiederkehrende Prüfung und als Schritt 0 vor dem
Einbau einer neuen Kommune (docs/kommune-einbauen.md).

Nutzung:
  python3 robots_befund.py                 # alle eingetragenen Portale
  python3 robots_befund.py --url https://ratsinfo.example.de/bi/   # ein neues Portal
  python3 robots_befund.py --kein-bericht  # nur prüfen, nichts schreiben
"""
import argparse
import datetime as dt
import os
import sys
from urllib.parse import urlsplit

import robots_txt

ROOT = os.path.dirname(os.path.abspath(__file__))
BERICHT = os.path.join(os.path.dirname(ROOT), "docs", "robots-befund.md")


# Pfade, die ein Adapter je Kommune abruft (relativ zu `base`). Wer einem
# Adapter einen neuen Weg gibt, trägt ihn hier ein; test_robots_befund prüft,
# dass jede Familie mit eingetragenen Kommunen Pfade hat.
def _pfade_session(cfg):
    import adapter_session as A
    return [A.maske(cfg, n) for n in ("si0040", "si0057", "vo0040", "vo0050", "vo0053",
                                       "do0040", "kp0040", "pe0051", "yvcs")] + \
           [A.maske(cfg, "getfile") + "?id=1&type=do"]


def _pfade_allris(cfg):
    import adapter_allris as AL
    return [AL.maske(cfg, n) for n in ("si010", "si018", "to010", "vo020", "kp020")] + \
           [cfg["base"] + "kp041.asp", cfg["base"] + "do027.asp"]


def _pfade_allrisnet(cfg):
    b = cfg["base"]
    return [b + p for p in ("vo040", "vo020?VOLFDNR=1", "si010", "to010?SILFDNR=1",
                            "kp020?KPLFDNR=1", "gr010", "gr020?GRLFDNR=1",
                            "wicket/resource/x/doc1.pdf")]


def _pfade_gremieninfo(cfg):
    b = cfg["base"]
    return [b + "api.php?json=1", b + "submission?id=1"]


def _pfade_regisafe(cfg):
    import adapter_regisafe as RG
    b = cfg["base"]
    return [b + RG._LOADSESSIONS_Q.format(year=2026), b + "sitzungen?sitzungId=1",
            b + RG._PERSONEN_Q.format(delta=RG.PERSONEN_DELTA, cur=1)]


def _pfade_oparl(cfg):
    return [cfg["base"], cfg.get("body") or cfg["base"],
            (cfg.get("body") or cfg["base"]) + "paper", (cfg.get("body") or cfg["base"]) + "meeting"]


PFADE = {
    "adapter_session": _pfade_session,
    "adapter_allris": _pfade_allris,
    "adapter_allrisnet": _pfade_allrisnet,
    "adapter_gremieninfo": _pfade_gremieninfo,
    "adapter_regisafe": _pfade_regisafe,
    "adapter_oparl": _pfade_oparl,
}


def eintraege():
    """[(familie, slug, cfg)] aller eingetragenen Portale plus Bürgerforen."""
    import importlib
    out = []
    for familie in PFADE:
        mod = importlib.import_module(familie)
        for slug, cfg in mod.CITIES.items():
            out.append((familie, slug, cfg))
    import scrape_buergerforen as BF
    out.append(("scrape_buergerforen", BF.SLUG + " (Bürgerforen)", {"base": BF.OVERVIEW}))
    return out


def pfade_fuer(familie, cfg):
    fn = PFADE.get(familie)
    try:
        extra = fn(cfg) if fn else []
    except KeyError:                    # cfg ohne Felder, die der Weg braucht
        extra = []
    return list(dict.fromkeys([cfg["base"]] + extra))


def pruefen(liste):
    """Je Eintrag die Urteile seiner Pfade, je Host Status und Rohtext."""
    roh = {}
    original = robots_txt._holen

    def holen(url):
        try:
            status, text = original(url)
            roh[url] = (status, text)
            return status, text
        except Exception as ex:  # noqa: BLE001
            roh[url] = (None, f"{type(ex).__name__}: {ex}")
            raise

    robots_txt.zuruecksetzen()
    robots_txt._holen = holen
    try:
        ergebnisse = []
        for familie, slug, cfg in liste:
            urteile = [(p, *robots_txt.urteil(p)) for p in pfade_fuer(familie, cfg)]
            ergebnisse.append({"familie": familie, "slug": slug, "cfg": cfg,
                               "urteile": urteile,
                               "erlaubt": all(ok for _, ok, _ in urteile),
                               "teilweise": any(ok for _, ok, _ in urteile)
                               and not all(ok for _, ok, _ in urteile)})
    finally:
        robots_txt._holen = original
    return ergebnisse, roh


def _origin(url):
    t = urlsplit(url)
    return f"{t.scheme}://{t.netloc}"


HTML_HINWEIS = "HTML statt robots.txt (keine Regeln)"


def _ist_html(text):
    """Antwort ist eine HTML-Seite (Startseite, Fehlerseite), keine robots.txt.
    `robots_txt` findet darin keine Regeln; in den Befund gehört sie nicht, sie
    trägt nur Markup, Skripte und mitunter Session-IDs."""
    return "<html" in (text or "")[:500].lower()


def _status(roh, origin):
    """Status der robots.txt für die Tabelle, mit Hinweis bei Sonderfällen."""
    status, text = roh.get(origin + "/robots.txt", (None, ""))
    if status is None:
        grund = (text or "").split(":", 1)[0] or "Fehler"
        return f"nicht erreichbar ({grund})"
    if status == 200 and _ist_html(text):
        return "200 (HTML statt robots.txt, keine Regeln)"
    return str(status)


def _zaun(text):
    """Codezaun, länger als jede Backtick-Folge im Rohtext."""
    laengste = 0
    lauf = 0
    for z in text:
        lauf = lauf + 1 if z == "`" else 0
        laengste = max(laengste, lauf)
    return "`" * max(3, laengste + 1)


def bericht(ergebnisse, roh, heute):
    hosts = {}
    for e in ergebnisse:
        hosts.setdefault(_origin(e["cfg"]["base"]), []).append(e)
    zeilen = [
        "# robots.txt-Befund",
        "",
        f"Stand {heute}, erzeugt von `robots_befund.py` mit User-Agent "
        f"`{robots_txt.USER_AGENT}`. Abgerufen wurde je Host nur die robots.txt.",
        "",
        "Geprüft wird je Kommune ihre Basis-URL und jeder Pfad, den ihr Adapter abruft "
        "(`robots_befund.PFADE`), nach der Auslegung in `robots_txt.py` (RFC 9309, "
        "längste Regel gewinnt; 401/403, 408/429, 5xx und Netzfehler heißen verboten, "
        "404 und übrige 4xx erlaubt; ohne Gruppe für uns oder `*` gilt eine Sperre für "
        "Googlebot oder Bingbot auch für uns). Die Rohtexte am Ende stehen vollständig da; "
        "liefert ein Host HTML statt einer robots.txt, steht dort nur dieser Hinweis.",
        "",
        "| Host | Slugs | robots.txt | Urteil |",
        "|---|---|---|---|",
    ]
    for origin, es in sorted(hosts.items()):
        status = _status(roh, origin)
        slugs = ", ".join(f"`{e['slug']}`" for e in es)
        if all(e["erlaubt"] for e in es):
            u = "erlaubt"
        elif any(e["teilweise"] for e in es):
            u = "**verboten** (teilweise)"
        else:
            u = "**verboten**"
        zeilen.append(f"| `{urlsplit(origin).netloc}` | {slugs} | {status} | {u} |")
    zeilen += ["", "## Verbotene Pfade", ""]
    verboten = [e for e in ergebnisse if not e["erlaubt"]]
    if not verboten:
        zeilen.append("Keiner.")
    for e in verboten:
        zeilen.append(f"- `{e['slug']}` ({e['familie']}):")
        for p, ok, grund in e["urteile"]:
            if not ok:
                zeilen.append(f"  - `{urlsplit(p).path or '/'}`: {grund}")
    zeilen += ["", "## Rohtexte", ""]
    for origin in sorted(hosts):
        status, text = roh.get(origin + "/robots.txt", (None, ""))
        zeilen.append(f"### {urlsplit(origin).netloc}")
        zeilen.append("")
        zeilen.append(f"Status: {status if status is not None else text}")
        if status == 200 and _ist_html(text):
            zeilen += ["", HTML_HINWEIS]
        elif status == 200:
            voll = (text or "").strip()
            zaun = _zaun(voll)
            zeilen += ["", zaun, voll or "(leer)", zaun]
        zeilen.append("")
    return "\n".join(zeilen).rstrip() + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--url", action="append", default=[],
                   help="statt der Registries diese Basis-URL(s) prüfen")
    p.add_argument("--kein-bericht", action="store_true")
    args = p.parse_args(argv)
    if args.url:
        liste = [("neu", u, {"base": u}) for u in args.url]
    else:
        liste = eintraege()
    ergebnisse, roh = pruefen(liste)
    for e in ergebnisse:
        print(f"{'OK      ' if e['erlaubt'] else 'VERBOTEN'} {e['slug']:28} {e['cfg']['base']}")
    if not args.url and not args.kein_bericht:
        heute = dt.date.today().isoformat()
        with open(BERICHT, "w", encoding="utf-8") as f:
            f.write(bericht(ergebnisse, roh, heute))
        print(f"Bericht: {BERICHT}")
    return 0 if all(e["erlaubt"] for e in ergebnisse) else 1


if __name__ == "__main__":
    sys.exit(main())
