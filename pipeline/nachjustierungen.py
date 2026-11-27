#!/usr/bin/env python3
"""Nachjustierungen finden: welcher fix-Commit korrigiert welchen Bau-Commit.

Jede Nachjustierung ist die Frage, ob eine automatische Prüfung den Fehler
künftig gleich meldet (docs/nachjustierungen.md). Dieses Skript liefert die
Kandidaten: für jeden `fix`-Commit die Commits, die die von ihm geänderten
Zeilen gebaut haben (`git blame` auf den Elternstand), mit ihrem Abstand in
Stunden. Tests und Doku zählen nicht, sie sind nicht der Fehler.

    ./.venv/bin/python nachjustierungen.py                 # letzte 7 Tage, nur offene
    ./.venv/bin/python nachjustierungen.py --seit 2026-09-29 --alle

„Offen" heißt: der Kurz-Hash steht noch nicht in docs/nachjustierungen.md.
"""
import os
import re
import subprocess
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
DOC = os.path.join(os.path.dirname(ROOT), "docs", "nachjustierungen.md")
# Ein Ursprung, der älter ist, zählt nicht als Nachjustierung, sondern als
# Altfehler (manche Ursache lag Wochen im Code); gezeigt wird er trotzdem.
FRISCH_STUNDEN = 72

_FIX = re.compile(r"^fix(\(|:|!)", re.I)
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? ")


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True, errors="replace").stdout


def _zaehlt(pfad) -> bool:
    name = os.path.basename(pfad)
    return not (pfad.startswith(("docs/", "tests/")) or "/docs/" in pfad
                or name.startswith("test_") or ".test." in name
                or pfad.endswith((".md", ".txt")))


def _geaenderte_zeilen(repo, commit):
    """{pfad: [(start, anzahl)]}: Zeilenbereiche im Elternstand, die der
    Commit entfernt oder ersetzt."""
    out, pfad = {}, None
    # Präfixe fest: `diff.noprefix` in der git-Config ließe sonst jede Datei aus.
    for zeile in _git(repo, "show", "--format=", "--unified=0", "--no-renames",
                      "--src-prefix=a/", "--dst-prefix=b/", commit).splitlines():
        if zeile.startswith("--- "):
            pfad = zeile[6:] if zeile.startswith("--- a/") else None
        elif zeile.startswith("@@") and pfad and _zaehlt(pfad):
            m = _HUNK.match(zeile)
            start, anzahl = int(m.group(1)), int(m.group(2) or 1)
            if anzahl:
                out.setdefault(pfad, []).append((start, anzahl))
    return out


def _blame(repo, commit, pfad, bereiche):
    args = ["blame", "--porcelain"]
    for start, anzahl in bereiche:
        args += ["-L", f"{start},+{anzahl}"]
    try:
        text = _git(repo, *args, f"{commit}^", "--", pfad)
    except subprocess.CalledProcessError:
        return []
    return [z.split()[0] for z in text.splitlines() if re.match(r"^[0-9a-f]{40} \d+ \d+", z)]


def _zeit(repo, commit):
    return int(_git(repo, "show", "-s", "--format=%ct", commit).strip())


def analysiere(repo=ROOT, seit=None) -> list:
    """[{fix, betreff, ursprung: [{commit, betreff, stunden, zeilen}]}], älteste
    zuerst. Nur fix-Commits mit mindestens einer geänderten Code-Zeile."""
    seit = seit or (datetime.now() - timedelta(days=7)).strftime("%Y-%m-%d")
    # Ein nacktes Datum liest git als „dieser Tag zur aktuellen Uhrzeit".
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", seit):
        seit += " 00:00:00"
    log = _git(repo, "log", "--reverse", "--no-merges", f"--since={seit}", "--format=%H%x09%s")
    funde = []
    for zeile in log.splitlines():
        voll, betreff = zeile.split("\t", 1)
        if not _FIX.match(betreff):
            continue
        zaehler = {}
        for pfad, bereiche in _geaenderte_zeilen(repo, voll).items():
            for h in _blame(repo, voll, pfad, bereiche):
                zaehler[h] = zaehler.get(h, 0) + 1
        if not zaehler:
            continue
        t_fix = _zeit(repo, voll)
        ursprung = []
        for h, n in sorted(zaehler.items(), key=lambda kv: -kv[1]):
            ursprung.append({"commit": h[:7], "betreff": _git(repo, "show", "-s", "--format=%s", h).strip(),
                             "stunden": round((t_fix - _zeit(repo, h)) / 3600, 1), "zeilen": n})
        funde.append({"fix": voll[:7], "betreff": betreff, "ursprung": ursprung})
    return funde


def offen(funde, doc_text) -> list:
    return [f for f in funde if f["fix"] not in doc_text]


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="fix-Commits und die Commits, die sie korrigieren.")
    ap.add_argument("--seit", help="Datum, Standard: vor 7 Tagen")
    ap.add_argument("--alle", action="store_true", help="auch schon ausgewertete zeigen")
    a = ap.parse_args(argv)
    funde = analysiere(ROOT, a.seit)
    if not a.alle:
        doc = open(DOC, encoding="utf-8").read() if os.path.exists(DOC) else ""
        funde = offen(funde, doc)
    for f in funde:
        frisch = [u for u in f["ursprung"] if u["stunden"] <= FRISCH_STUNDEN]
        print(f"{f['fix']} {f['betreff']}")
        print(f"    {'NACHJUSTIERUNG' if frisch else 'Altfehler'}")
        for u in f["ursprung"][:5]:
            print(f"    <- {u['commit']} ({u['stunden']:g} h, {u['zeilen']} Zeilen) {u['betreff']}")
    print(f"\n{len(funde)} fix-Commits{'' if a.alle else ' offen'}. "
          "Auswerten nach docs/nachjustierungen.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
