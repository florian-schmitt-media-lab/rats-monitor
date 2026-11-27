#!/usr/bin/env python3
"""Golden-Korpus: echte Gremiennamen und echte Rollen der Kommunen,
mit dem Ergebnis, das `classify_art`, `aemter.amt` und (als Namenspräfix)
`aemter.amt_aus_name` heute dafür liefern.

Wozu: eine Parser-Änderung wird an einem Beispiel getestet und bricht an einer
anderen Kommune (an einem Amtsportal 0 von 24 Bürgermeistern, obwohl
alle Tests grün waren). `test_korpus` rechnet alle echten Werte nach und wird bei
jeder geänderten Einordnung rot. Ist die Änderung gewollt:

    ./.venv/bin/python korpus.py --update

und den Diff von tests/fixtures/korpus.json mitcommitten; er zeigt jede
betroffene Kommune. Nach einer neuen Kommune (docs/kommune-einbauen.md
Schritt 9) ebenso, damit ihre Namen dazukommen. Das Update ergänzt nur, es
vergisst keinen alten Wert.
"""
import json
import os

import aemter
from scrape_stammdaten import classify_art

PFAD = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tests", "fixtures", "korpus.json")


def _amt_key(art, rolle):
    return f"{art}|{rolle}"


def _amt(key):
    art, _, rolle = key.partition("|")
    return aemter.amt(rolle, art or None)


# Ein erfundener Name hinter dem echten Amt: `amt_aus_name` braucht zwei
# Namensbestandteile nach dem Amtswort.
_NAME = "Erika Mustermann"


def _praefix(amt_text):
    return aemter.amt_aus_name(f"{amt_text} {_NAME}")


def lade(pfad=PFAD) -> dict:
    with open(pfad, encoding="utf-8") as f:
        return json.load(f)


def schreibe(korpus: dict, pfad=PFAD):
    """Ein Wert je Zeile: der Diff im Commit zeigt jede geänderte Einordnung
    als eigene Zeile."""
    teile = []
    for was in sorted(korpus):
        zeilen = [f"  {json.dumps(k, ensure_ascii=False)}: "
                  f"{json.dumps(v, ensure_ascii=False, sort_keys=True)}"
                  for k, v in sorted(korpus[was].items())]
        teile.append(f"{json.dumps(was)}: {{\n" + ",\n".join(zeilen) + "\n}")
    with open(pfad, "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(teile) + "\n}\n")


def baue(gremien_json: dict, alt: dict = None) -> dict:
    """Alte Eingaben plus alle aus `gremien_json`, jede mit dem Ergebnis des
    heutigen Codes."""
    alt = alt or {}
    namen = set(alt.get("classify_art") or {})
    rollen = set(alt.get("amt") or {})
    praefixe = set(alt.get("amt_aus_name") or {})
    for gremien in gremien_json.values():
        for g in gremien or []:
            if g.get("name"):
                namen.add(g["name"])
            for m in g.get("mitglieder") or []:
                if m.get("rolle"):
                    rollen.add(_amt_key(g.get("art") or "", m["rolle"]))
                # Jedes echte Amt bis zum Ratsvorsitz auch als Namenspräfix
                # („Samtgemeindebürgermeister Erika Mustermann", Form mit dem Amt vor dem Namen).
                for teil in aemter.rollen(m.get("rolle")):
                    a = aemter.amt(teil.strip(), g.get("art") or None)
                    if a and a["rang"] <= aemter.RANG_RATSVORSITZ:
                        praefixe.add(teil.strip())
    return {"classify_art": {n: classify_art(n) for n in sorted(namen)},
            "amt": {k: _amt(k) for k in sorted(rollen)},
            "amt_aus_name": {t: _praefix(t) for t in sorted(praefixe)}}


def abweichungen(korpus: dict) -> dict:
    """{"classify_art"|"amt": [(eingabe, festgehalten, jetzt)]}."""
    return {
        "classify_art": [(n, alt, jetzt) for n, alt in (korpus.get("classify_art") or {}).items()
                         if (jetzt := classify_art(n)) != alt],
        "amt": [(k, alt, jetzt) for k, alt in (korpus.get("amt") or {}).items()
                if (jetzt := _amt(k)) != alt],
        "amt_aus_name": [(t, alt, jetzt) for t, alt in (korpus.get("amt_aus_name") or {}).items()
                         if (jetzt := _praefix(t)) != alt],
    }


def meldung(was, diff, zeigen=30) -> str:
    zeilen = [f"{len(diff)} echte Werte liefern bei {was} ein anderes Ergebnis als festgehalten:"]
    zeilen += [f"  {e!r}: {alt!r} -> {jetzt!r}" for e, alt, jetzt in diff[:zeigen]]
    if len(diff) > zeigen:
        zeilen.append(f"  … und {len(diff) - zeigen} weitere")
    zeilen.append("Gewollt? ./.venv/bin/python korpus.py --update und den Diff mitcommitten.")
    return "\n".join(zeilen)


def main(argv=None) -> int:
    import argparse
    import urllib.request

    import s3util
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--update", action="store_true",
                    help="Live-gremien.json ergänzen und Ergebnisse neu festhalten")
    a = ap.parse_args(argv)
    alt = lade() if os.path.exists(PFAD) else {}
    if not a.update:
        for was, diff in abweichungen(alt).items():
            print(meldung(was, diff) if diff else f"{was}: keine Abweichung")
        return 0
    with urllib.request.urlopen(s3util.cdn_url("data/gremien.json"), timeout=120) as r:  # http-konvention: eigener Bucket
        gremien_json = json.load(r)
    if not gremien_json:
        raise SystemExit("gremien.json leer, kein Update")
    neu = baue(gremien_json, alt)
    for was in ("classify_art", "amt", "amt_aus_name"):
        vorher = alt.get(was) or {}
        geaendert = sum(1 for k, v in neu[was].items() if k in vorher and vorher[k] != v)
        print(f"{was}: {len(neu[was])} Werte, {len(neu[was]) - len(vorher)} neu, "
              f"{geaendert} mit geändertem Ergebnis")
    schreibe(neu)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
