#!/usr/bin/env python3
"""Nachlauf: die teuren Pässe, die auf den Scrape folgen.

Volltext-Index, Markup-Sidecars, Kurzzusammenfassungen, Beschluss-Status und
Sitzungsvorschau. Bis zum 16.09.2026 hingen sie hinten an `scrape_incremental`
und teilten sich dessen Job-Budget.

Warum sie ausgezogen sind — GETRENNTE FEHLER-DOMÄNEN, nicht Laufzeit: im
gemeinsamen Job konnte ein WAF-Block beim Scrapen die Zusammenfassungen
mitreißen und ein OpenAI-Ausfall am Scrape-Deadman hängen. Und wer das Budget
riss, verlor die späten Pässe kommentarlos — sie stehen hinten, also sterben sie
zuerst. Genau das ist am 16.09. zweimal passiert, und der Deadman blieb grün,
weil die Kommunen-Pässe vorher gepingt hatten.

Reihenfolge ist Absicht und darf nicht umgestellt werden:
  1. Volltext-Index  liest explorer.json, das der Scrape gerade gemerged hat
  2. Markup          braucht die Text-Sidecars aus Schritt 1
  3. Summaries       liest das Markup aus Schritt 2
  4. Beschluss-Status liest den Fundstellen-Index, den Schritt 3 aktualisiert hat
  5. Sitzungsvorschau hängt an keinem Vorgänger, steht aber weiter hinten,
     weil sie die billigste Verzichtsentscheidung ist

Jeder Pass hat seine eigene Fehler-Domäne: ein Fehler kippt weder die
Geschwister noch den Lauf. Anders als früher werden die Fehler am Ende aber
BERICHTET — im alten Aufbau lief `total_err` nach dem „Fertig:"-Block ins Leere.

CLI:
  python nachlauf.py                 # alle Pässe
  python nachlauf.py --nur summaries # einzelner Pass (Hand-Lauf, Debugging)
"""
import argparse
import os
import sys
import time

import healthcheck as hc
import laufzeit
import pingwache
import build_fulltext_db as ftidx
import build_markup
import build_beschluss_status as beschluss_status
import build_summaries as summarize
import build_sitzungs_summaries as sitzungsvorschau


def _s3():
    import s3util
    return s3util.get_client()


# --- die fünf Pässe ---------------------------------------------------------
# Jeder gibt eine Liste von Fehlermeldungen zurück (leer = sauber). Geworfen
# wird hier nie; das Einsammeln macht `main`.

def _fulltext(s3):
    """Volltext-Index inkrementell nachziehen (neue Vorlagen + OCR-Sidecars).

    Tagsüber ausschliesslich 'append' (schnell, unauffällig) — der nächtliche
    Voll-Rebuild + Defrag läuft im eigenen 3-Uhr-Job. Läuft auch ohne neue
    Vorlagen, weil die OCR-Nachträge nicht am Scrape-Ertrag hängen.
    """
    manifest = ftidx.run(mode="append", s3=s3)
    # Gepingt wird nur mit komprimierter Kopie der aktuellen DB: fehlt sie, lädt
    # der Such-Dienst beim Kaltstart still die volle DB (~20 statt ~5 s), und der
    # ausbleibende Ping ist das einzige Signal (docs/alarme.md).
    if not ftidx.kopie_gesund(manifest):
        return ["Manifest ohne passende zstd-Kopie der Such-DB, kein Erfolgs-Ping"]
    hc.ping_success("fulltext_index")
    return []


def _markup(s3):
    """Markup-Sidecars <slug>/markup/<docid>.txt (Fett/Durchstreichung aus dem PDF).

    Der Ping feuert nur bei `lauf_gesund` — und das ist bewusst mehr als „nicht
    abgestürzt": liefert der Extraktor zwar Text, aber nie mehr eine Auszeichnung
    (PyMuPDF-Update, geändertes Flag), sähe der Lauf gesund aus und die
    Zusammenfassungen würden still schlechter.
    """
    stats = build_markup.run(s3=s3)
    print(f"[Markup] {stats}", flush=True)
    if stats["gesund"]:
        hc.ping_success("markup")
        return []
    return [f"{stats['geschrieben']} Sidecars gebaut, aber keines trug eine Auszeichnung"]


def _summaries(s3):
    """Kurzzusammenfassungen per OpenAI; idempotent über data/summaries.json.

    Pro Lauf gedeckelt gegen Ausreisser. Erfolgs-Ping nur, wenn keine einzige
    Vorlage an OpenAI scheiterte.
    """
    stats = summarize.run(s3=s3, limit=25)
    print(f"[Summaries] {stats}", flush=True)
    if stats["errors"]:
        return [f"{stats['errors']} OpenAI-Fehler"]
    hc.ping_success("summaries")
    return []


def _beschluss(s3):
    """Beschluss-Status je Vorlage (Grundlage des Explorer-Filters).

    `backend="openai"` steht hart hier und kommt bewusst NICHT aus der Umgebung:
    `llm.resolve_backend` fiele ohne ABO_LLM auf das claude-CLI zurück, das es im
    Cloud-Job nicht gibt. Eine vergessene Env-Var wäre ein stiller Dauerfehler —
    jeder Aufruf ein LLMError, kein Datenverlust, aber auch nie ein Status.
    """
    stats = beschluss_status.run(s3=s3, limit=beschluss_status.MAX_PRO_LAUF,
                                 backend="openai")
    print(f"[Beschluss-Status] {stats}", flush=True)
    if stats["errors"]:
        return [f"{stats['errors']} LLM-Fehler"]
    hc.ping_success("beschluss_status")
    return []


def _sitzungsvorschau(s3):
    """Sitzungsvorschau aus der Einladung (data/sitzungs-summaries.json).

    Ohne SITZUNGS_SUMMARY_FENSTER_TAGE am Job ein No-op — die Kostenbremse hängt
    dauerhaft an der Env, nicht am Einmal-Lauf.
    """
    stats = sitzungsvorschau.run(s3=s3)
    print(f"[Sitzungsvorschau] {stats}", flush=True)
    if stats["errors"]:
        return [f"{stats['errors']} OpenAI-Fehler"]
    if sitzungsvorschau.lauf_gesund(stats):
        hc.ping_success("sitzungs_summaries")
    return []


# Reihenfolge ist Absicht, s. Modul-Docstring.
PAESSE = (
    ("Fulltext-Index", _fulltext),
    ("Markup", _markup),
    ("Summaries", _summaries),
    ("Beschluss-Status", _beschluss),
    ("Sitzungsvorschau", _sitzungsvorschau),
)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--nur", metavar="PASS",
                   help="nur diesen Pass fahren (Name aus PAESSE, "
                        "Gross-/Kleinschreibung egal)")
    p.add_argument("--dry-run", action="store_true",
                   help="nur zeigen, welche Paesse liefen — nichts schreiben")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    t0 = time.monotonic()
    nur = (args.nur or "").strip().lower()
    print(f"[nachlauf] Start{f' [NUR {nur}]' if nur else ''}"
          f"{' [DRY-RUN]' if args.dry_run else ''}", flush=True)
    if args.dry_run:
        for name, _ in PAESSE:
            if not nur or nur == name.lower():
                print(f"  wuerde laufen: {name}", flush=True)
        return 0

    s3 = _s3()
    fehler = []
    for name, fn in PAESSE:
        if nur and nur != name.lower():
            continue
        try:
            for meldung in fn(s3):
                fehler.append((name, meldung))
        except Exception as ex:                         # noqa: BLE001
            # Eigene Fehler-Domaene je Pass: ein Ausfall darf die Geschwister
            # nicht mitreissen. Genau dafuer ist dieser Job da.
            print(f"[{name}] FEHLER: {ex!r}", flush=True)
            fehler.append((name, repr(ex)))

    dauer = time.monotonic() - t0
    print(f"\n[nachlauf] Fertig in {dauer:.0f}s, {len(fehler)} Fehler", flush=True)
    for name, meldung in fehler[:30]:
        print(f"   FEHLER {name}: {meldung}", flush=True)

    # Ping-Wache: prueft, ob fuer JEDEN Ping, den dieser Job absetzt, auch eine
    # HC_PING_*-URL in SEINER Umgebung steht. Muss hier laufen und nicht im
    # Scrape-Job, weil Env-Vars am Job haengen und nicht am Repo. Ohne diese
    # Pruefung waere der Umzug der fuenf Paesse genau der Defekt, der
    # `build_beschluss_status` wochenlang erwischt hat: `hc.ping_success`
    # ueberspringt ohne Var wortlos, der Code saehe ueberwacht aus, und die
    # Checks liefen still in ihre Grace-Zeit.
    pingwache.melden(namen=list(pingwache.PASS_PINGS), s3=s3, bereich="nachlauf")

    # Laufzeit-Waechter: meldet, wenn dieser Lauf sein Task-Timeout-Budget
    # auffrisst. Wacht nur, wirft nie, ruehrt den Deadman nicht an; ohne
    # LAUFZEIT_BUDGET_SEC am Job ein No-op.
    laufzeit.melden(dauer=dauer, s3=s3, lauf="nachlauf")

    # Exit 0 auch bei Pass-Fehlern: die Deadmen sind das Alarm-Signal, nicht der
    # Exit-Code. Ein Nicht-Null-Code liesse Cloud Run den ganzen Lauf per
    # max-retries wiederholen und damit die bereits gelungenen Paesse (und ihre
    # OpenAI-Kosten) ein zweites Mal fahren.
    return 0


if __name__ == "__main__":                              # pragma: no cover
    sys.exit(main(sys.argv[1:]))
