#!/usr/bin/env bash
# Sperrt den Hand-Deploy der Cloud-Run-Ziele.
#
# `.github/workflows/pipeline-deploy.yml` baut bei jedem Push auf main EIN Image,
# lässt die Testsuite darüber laufen und setzt danach alle Ziele auf denselben
# Commit-SHA (docs/infra.md, „EIN Image für alle acht Ziele").
#
# Denselben Befehl daneben von Hand auszuführen hat drei Nebenwirkungen, die man
# dem grünen Job-Lauf hinterher nicht ansieht:
#   1. Er baut aus dem Arbeitsverzeichnis, nicht aus einem Commit: uncommitteter
#      Code landet in Produktion, ohne Commit und ohne grünen CI-Lauf.
#   2. Er überspringt die Testschranke des Workflows.
#   3. Er legt wieder ein Image pro Ziel an.
#
# Erlaubt bleibt alles, was den Zeiger nur umsetzt oder liest:
# `gcloud run jobs update --image`, `... execute`, `... describe`, `... list`.
set -uo pipefail

# Der Hook läuft bei JEDEM Bash-Aufruf, bewusst ohne `if`-Filter in der
# settings.json: die Permission-Regel `Bash(gcloud *)` matcht nur, wenn der
# Befehl mit gcloud BEGINNT — `cd /repo && gcloud run jobs deploy --source .`
# wäre daran vorbeigelaufen. Damit das nichts kostet, filtert eine rohe
# Zeichenkettenprüfung vor, bevor überhaupt jq startet.
ROH="$(cat)"
case "$ROH" in
  *gcloud*) ;;
  *) exit 0 ;;
esac

BEFEHL="$(printf '%s' "$ROH" | /usr/bin/env jq -r '.tool_input.command // ""' 2>/dev/null)"
[ -n "$BEFEHL" ] || exit 0

# gcloud muss an einer BEFEHLSPOSITION stehen: Zeilenanfang oder hinter einem
# Trenner (; && || | ( newline). Ohne diese Bedingung schlägt die Sperre auch
# zu, wenn der Befehl den Text nur transportiert — etwa beim Schreiben dieser
# Doku, dieses Hooks oder seines Tests per Heredoc. Genau das ist beim Bauen
# der Sperre passiert.
if ! printf '%s' "$BEFEHL" | /usr/bin/env grep -Eq \
  '(^|[;&|(]|&&|\|\|)[[:space:]]*gcloud[[:space:]]+run[[:space:]]+([a-z-]+[[:space:]]+)?deploy([[:space:]]|$)'; then
  exit 0
fi

# Nur die Quell-Build-Form. `--image` setzt bloß den Zeiger um und ist erlaubt.
case "$BEFEHL" in
  *--source*) ;;
  *) exit 0 ;;
esac

GRUND='Hand-Deploy der Cloud-Run-Ziele ist in diesem Repo gesperrt.

`gcloud run ... deploy --source` baut aus dem Arbeitsverzeichnis statt aus einem
Commit, überspringt die Testschranke und legt wieder ein Image pro Ziel an
(Ein-Image-Regel, docs/infra.md).

Richtig ist: committen und `git push origin main`. Der Workflow
.github/workflows/pipeline-deploy.yml baut EIN Image, testet es und setzt alle
acht Ziele auf denselben SHA. Stand prüfen mit
`gh run list --workflow pipeline-deploy.yml -L 3`.

Ist ein Ziel bereits abgewichen, holt der nächste Push es zurück; sofort geht
`gcloud run jobs update <job> --image <registry>/ratsmonitor-pipeline:<sha> --region europe-west3`.'

/usr/bin/env jq -nc --arg grund "$GRUND" '{
  hookSpecificOutput: {
    hookEventName: "PreToolUse",
    permissionDecision: "deny",
    permissionDecisionReason: $grund
  }
}'
exit 0
