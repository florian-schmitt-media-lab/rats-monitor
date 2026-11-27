"""Die Doku darf nicht wieder zum Hand-Deploy anleiten.

Am 2026-08-21 stand in `docs/runbook.md` noch das Rezept von vor dem CI-Umbau
(`gcloud run jobs deploy … --source .`). Eine Session ist ihm gefolgt — korrekt,
die Doku war ja die Anweisung — und hat damit zwei Cloud-Run-Ziele von der
Ein-Image-Regel abgebracht. Der PreToolUse-Hook
`.claude/hooks/guard-cloud-run-deploy.sh` sperrt inzwischen die Ausführung; dieser
Test sperrt die Anleitung dazu. Beides zusammen, weil der Hook nur Agenten
schützt, die in diesem Repo arbeiten — die Doku lesen auch Menschen.
"""

import pathlib
import re

WURZEL = pathlib.Path(__file__).resolve().parent.parent

# Gesucht wird die Quell-Build-Form `gcloud run [jobs] deploy … --source`.
_REZEPT = re.compile(
    r"gcloud\s+run\s+(?:[a-z-]+\s+)?deploy\b[^\n`]*--source", re.IGNORECASE)

# Eine Zeile darf den Befehl nennen, wenn sie ihn ausdrücklich als verboten oder
# als Vergangenheit beschreibt — dann trägt sie diesen Marker. Bewusst ein
# Marker und KEINE Stichwortliste („falsch|veraltet|niemals"): die erste Fassung
# des Tests hatte so eine Liste, und sie ließ am 2026-08-21 genau die zwei
# Zeilen durch, die wirklich noch zum Hand-Deploy anleiteten — beide erklärten
# vorher brav, das sei nur für den Notfall. Den Marker muss man dagegen
# absichtlich tippen; versehentlich stumm schalten lässt sich der Test nicht.
MARKER = "<!-- kein-rezept -->"


def _fundstellen(pfad: pathlib.Path) -> list:
    treffer = []
    for nr, zeile in enumerate(pfad.read_text(encoding="utf-8").splitlines(), 1):
        if _REZEPT.search(zeile) and MARKER not in zeile:
            treffer.append(f"{pfad.relative_to(WURZEL)}:{nr}: {zeile.strip()[:120]}")
    return treffer


def test_doku_leitet_nicht_zum_hand_deploy_an():
    treffer = []
    for pfad in sorted((WURZEL / "docs").glob("*.md")):
        treffer += _fundstellen(pfad)
    treffer += _fundstellen(WURZEL / "CLAUDE.md")
    assert not treffer, (
        "Die Doku nennt `gcloud run … deploy --source` wieder als Rezept. "
        "Richtig ist der Push auf main (pipeline-deploy.yml baut EIN Image für "
        "alle acht Ziele). Eine Zeile, die ihn absichtlich als verboten zitiert, "
        f"trägt {MARKER}. Fundstellen:\n  " + "\n  ".join(treffer))


def test_die_sperre_ist_verdrahtet():
    """Der Hook nützt nur, solange er auch in der settings.json steht."""
    import json

    hook = WURZEL / ".claude" / "hooks" / "guard-cloud-run-deploy.sh"
    assert hook.is_file(), "Hook-Skript fehlt"

    einstellungen = json.loads(
        (WURZEL / ".claude" / "settings.json").read_text(encoding="utf-8"))
    befehle = [
        h.get("command", "")
        for eintrag in einstellungen.get("hooks", {}).get("PreToolUse", [])
        if eintrag.get("matcher") == "Bash"
        for h in eintrag.get("hooks", [])
    ]
    assert any("guard-cloud-run-deploy.sh" in b for b in befehle), (
        "Der Hook ist nicht als PreToolUse/Bash registriert")
