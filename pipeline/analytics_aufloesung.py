#!/usr/bin/env python3
"""Pseudonym <-> Adresse, ausschließlich lokal und ausschließlich hier (SPEC §4.3).

**Warum es dieses Skript gibt und warum nur als CLI.** Die Nutzungs-Analyse
speichert überall dort ein Pseudonym, wo die Adresse stünde. Für Produktarbeit
muss Florian gelegentlich trotzdem wissen, wer hinter einer Zeile steckt
(„drei Leute nutzen das Themen-Monitoring intensiv — wer?"). Die Weboberfläche
zeigt das NIE, auch nicht hinter dem Admin-Passwort: dass die Auflösung einen
lokalen Rechner, den Bucket-Zugriff UND das Secret braucht, ist der Kern der
Position, die im Zweifel gegenüber einem Betriebsrat vertreten werden muss
(SPEC §15).

**Es gibt bewusst KEINE gespeicherte Zuordnungstabelle.** `--wer` ist ein
Wörterbuch-Angriff auf die eigenen Daten: das Skript sammelt Kandidaten-Adressen
(aus `abos/abos.json` und optional aus einer Textdatei), hasht jede und
vergleicht. Wer nie ein Abo angelegt hat und in keiner Kandidatenliste steht,
ist damit nicht auflösbar. Das ist so gewollt — eine vollständige Nutzerliste
existiert absichtlich nirgends.

  ANALYTICS_PSEUDONYM_SECRET=… ./.venv/bin/python analytics_aufloesung.py \
      --email a.muster@redaktion.example
  ANALYTICS_PSEUDONYM_SECRET=… ./.venv/bin/python analytics_aufloesung.py \
      --wer 3f9ab2c1d4e5f607 [--kandidaten adressen.txt]
"""
import argparse
import sys

import analytics_pseudonym as ap

ABOS_KEY = "abos/abos.json"


def kandidaten_aus_abos(abos) -> list:
    """Alle Adressen, die in den Abos vorkommen (auch die inaktiven).

    Ein gelöschtes oder stillgelegtes Abo macht seinen Besitzer nicht
    unauflösbar; für die Zuordnung zählt allein, dass die Adresse je auftauchte."""
    return [a.get("email") for a in (abos or ())
            if isinstance(a, dict) and a.get("email")]


def kandidaten_aus_datei(pfad) -> list:
    """Eine Adresse je Zeile; `#` leitet einen Kommentar ein."""
    if not pfad:
        return []
    with open(pfad, encoding="utf-8") as f:
        return [z.split("#", 1)[0].strip() for z in f if z.split("#", 1)[0].strip()]


def aufloese(pseudonym: str, kandidaten, secret: str) -> list:
    """Alle Kandidaten-Adressen, deren Pseudonym passt (rein, damit testbar).

    Eine Liste und kein einzelner Treffer: 64 Bit kollidieren praktisch nie,
    aber eine Adresse kann in mehreren Quellen stehen, und eine stille Auswahl
    unter mehreren Treffern wäre die schlechtere Antwort."""
    ziel = (pseudonym or "").strip().lower()
    gefunden = []
    for adresse in kandidaten or ():
        p = ap.pseudonym(adresse, secret)
        if p and p == ziel and ap.normiere(adresse) not in gefunden:
            gefunden.append(ap.normiere(adresse))
    return gefunden


def _abos_aus_gcs() -> list:
    """Der Abo-Bestand aus dem privaten Bucket (lokaler App-SA-Key)."""
    import s3util
    name = (s3util._ENV.get("FEEDBACK_GCS_BUCKET") or "").strip()
    if not name:
        raise SystemExit("FEEDBACK_GCS_BUCKET fehlt (.env.local)")
    daten = s3util.get_json(s3util.get_bucket(name), ABOS_KEY, default=[])
    return daten if isinstance(daten, list) else []


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Pseudonym zu einer Adresse — und zurück, per Wörterbuch.")
    p.add_argument("--email", metavar="ADRESSE", help="Pseudonym zu dieser Adresse")
    p.add_argument("--wer", metavar="PSEUDONYM", help="Adresse zu diesem Pseudonym")
    p.add_argument("--kandidaten", metavar="DATEI",
                   help="zusätzliche Adressen, eine je Zeile")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    secret = ap.secret_aus_env()
    if not secret:
        raise SystemExit("ANALYTICS_PSEUDONYM_SECRET fehlt — ohne das Secret gibt "
                         "es keine Zuordnung, und genau das ist der Zweck.")
    if bool(args.email) == bool(args.wer):
        raise SystemExit("Genau eines von --email / --wer angeben.")

    if args.email:
        print(ap.pseudonym(args.email, secret))
        return 0

    kandidaten = kandidaten_aus_datei(args.kandidaten) + kandidaten_aus_abos(_abos_aus_gcs())
    treffer = aufloese(args.wer, kandidaten, secret)
    if not treffer:
        print(f"{args.wer}: keine der {len(kandidaten)} Kandidaten-Adressen passt "
              f"(wer nie ein Abo anlegte, steht nirgends — s. --kandidaten).",
              file=sys.stderr)
        return 1
    for adresse in treffer:
        print(f"{args.wer}  ->  {adresse}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
