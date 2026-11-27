#!/usr/bin/env python3
"""Claude-Code-Hook: Wer die Oberfläche ändert, nimmt die Nutzungsanalyse mit.

Liegt unter .claude/hooks/analyse-erinnerung.py, eingestellt über
.claude/analyse-erinnerung.json, eingehängt in .claude/settings.json:

  UserPromptSubmit: python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/analyse-erinnerung.py" start
  Stop:             python3 "$CLAUDE_PROJECT_DIR/.claude/hooks/analyse-erinnerung.py" stop

„start“ merkt sich je Sitzung, wie das Repo vor dem Auftrag aussah (HEAD und
die Prüfsumme jeder schon geänderten Datei). „stop“ ermittelt daraus, welche
Dateien im Turn geändert wurden, egal auf welchem Weg (Edit, Bash, Subagent,
Commit). Sind Oberflächen-Dateien darunter, läuft die Prüfung aus der
Einstellung; ist sie rot oder wurde nichts an der Analyse geändert, blockiert
der Hook genau einmal je Auftrag mit einer Erinnerung. Danach entscheidet
Claude: nachziehen oder in einem Satz begründen, warum nichts nötig ist.

Einstellung (.claude/analyse-erinnerung.json), Muster nach fnmatch, also
überspannt „*“ auch Verzeichnisse:
  {
    "oberflaeche": ["app/*.tsx", "components/*.tsx"],
    "analyse":     ["lib/analyse/*", "docs/analyse.md"],
    "ausnahmen":   ["app/admin/*", "*.test.tsx"],
    "pruefung":    "node scripts/analyse-selbsttest.mjs",
    "regel":       "docs/analyse.md, Abschnitt „Pflege“"
  }
Nie wirft der Hook einen Fehler in die Sitzung: Was schiefgeht, lässt den Turn
durch.
"""
import fnmatch
import hashlib
import json
import os
import subprocess
import sys
import time


def git(wurzel, *args):
    return subprocess.run(["git", "-C", wurzel, *args], capture_output=True, text=True).stdout


def pruefsumme(pfad):
    try:
        with open(pfad, "rb") as f:
            return hashlib.sha1(f.read()).hexdigest()
    except OSError:
        return "fehlt"


def schmutzig(wurzel):
    """Geänderte und neue Dateien gegenüber HEAD, mit Prüfsumme."""
    namen = set(git(wurzel, "diff", "HEAD", "--name-only").split("\n"))
    namen |= set(git(wurzel, "ls-files", "--others", "--exclude-standard").split("\n"))
    return {n: pruefsumme(os.path.join(wurzel, n)) for n in namen if n}


def zustand_pfad(wurzel, sitzung):
    gitdir = git(wurzel, "rev-parse", "--absolute-git-dir").strip()
    ordner = os.path.join(gitdir, "analyse-erinnerung")
    os.makedirs(ordner, exist_ok=True)
    return os.path.join(ordner, f"{sitzung}.json")


def alte_zustaende_weg(pfad, tage=14):
    """Je Sitzung bleibt eine kleine Datei liegen; was zwei Wochen ruht, ist erledigt."""
    ordner, grenze = os.path.dirname(pfad), time.time() - tage * 86400
    for name in os.listdir(ordner):
        datei = os.path.join(ordner, name)
        if os.path.getmtime(datei) < grenze:
            os.remove(datei)


def passt(name, muster):
    return any(fnmatch.fnmatch(name, m) for m in muster)


def start(wurzel, sitzung):
    stand = {"head": git(wurzel, "rev-parse", "HEAD").strip(), "schmutzig": schmutzig(wurzel), "erinnert": False}
    pfad = zustand_pfad(wurzel, sitzung)
    with open(pfad, "w") as f:
        json.dump(stand, f)
    alte_zustaende_weg(pfad)


def geaendert_seit(wurzel, stand):
    jetzt = schmutzig(wurzel)
    namen = set(git(wurzel, "diff", stand["head"], "--name-only").split("\n")) if stand["head"] else set()
    namen |= set(jetzt)
    vorher = stand["schmutzig"]
    # Was schon vor dem Auftrag geändert war, zählt nur, wenn es sich seitdem bewegt hat.
    return sorted(n for n in namen if n and (n not in vorher or jetzt.get(n, pruefsumme(os.path.join(wurzel, n))) != vorher[n]))


def stop(wurzel, sitzung, eingabe):
    pfad = zustand_pfad(wurzel, sitzung)
    if eingabe.get("stop_hook_active") or not os.path.exists(pfad):
        return
    with open(pfad) as f:
        stand = json.load(f)
    if stand.get("erinnert"):
        return
    with open(os.path.join(wurzel, ".claude", "analyse-erinnerung.json")) as f:
        regel = json.load(f)
    geaendert = geaendert_seit(wurzel, stand)
    ui = [n for n in geaendert if passt(n, regel["oberflaeche"]) and not passt(n, regel.get("ausnahmen", []))]
    if not ui:
        return
    analyse = [n for n in geaendert if passt(n, regel["analyse"])]
    gruende = []
    if regel.get("pruefung"):
        lauf = subprocess.run(regel["pruefung"], shell=True, cwd=wurzel, capture_output=True, text=True, timeout=240)
        if lauf.returncode != 0:
            ausgabe = (lauf.stdout + lauf.stderr).strip().splitlines()
            gruende.append(f"Die Analyse-Prüfung `{regel['pruefung']}` ist rot:\n" + "\n".join(ausgabe[-25:]))
    if not analyse:
        gruende.append("In diesem Auftrag hast du die Oberfläche geändert, aber nichts an der Nutzungsanalyse ("
                       + ", ".join(regel["analyse"]) + ").")
    if not gruende:
        return
    stand["erinnert"] = True
    with open(pfad, "w") as f:
        json.dump(stand, f)
    text = ("Nutzungsanalyse (PostHog) nachziehen. Geänderte Oberfläche: " + ", ".join(ui[:12]) + ".\n\n"
            + "\n\n".join(gruende)
            + f"\n\nRegel: {regel.get('regel', 'CLAUDE.md')}. Jede neue Funktion und jeder neue Ausgang wird erfasst, "
              "im Zweifel lieber zu viel als zu wenig, auch wenn der Auftrag nur eine Datei nennt: Katalog, "
              "Doku und Melder gehören immer dazu. Ist wirklich nichts zu erfassen (reine Optik, Text, Auf- und "
              "Zuklappen), sag das in einem Satz und beende den Turn; diese Erinnerung kommt je Auftrag nur einmal.")
    print(json.dumps({"decision": "block", "reason": text}, ensure_ascii=False))


def main():
    try:
        eingabe = json.load(sys.stdin)
    except ValueError:
        eingabe = {}
    wurzel = git(eingabe.get("cwd") or os.environ.get("CLAUDE_PROJECT_DIR") or ".", "rev-parse", "--show-toplevel").strip()
    sitzung = str(eingabe.get("session_id") or "ohne-sitzung").replace("/", "_")
    if not wurzel:
        return
    if sys.argv[1:] == ["start"]:
        start(wurzel, sitzung)
    elif sys.argv[1:] == ["stop"]:
        stop(wurzel, sitzung, eingabe)


if __name__ == "__main__":
    try:
        main()
    except Exception as fehler:  # Ein kaputter Hook darf keine Sitzung aufhalten.
        print(f"analyse-erinnerung: {fehler}", file=sys.stderr)
