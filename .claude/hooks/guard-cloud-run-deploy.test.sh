#!/usr/bin/env bash
# Testet .claude/hooks/guard-cloud-run-deploy.sh ohne Netzwerk und ohne gcloud:
# der Hook liest nur die Hook-Nutzlast von stdin und antwortet mit JSON.
# Lauf: bash .claude/hooks/guard-cloud-run-deploy.test.sh
set -uo pipefail

HIER="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HOOK="$HIER/guard-cloud-run-deploy.sh"

GRUEN=0
ROT=0

entscheidung() {
  local ausgabe
  ausgabe="$(printf '{"tool_name":"Bash","tool_input":{"command":%s}}' \
    "$(printf '%s' "$1" | /usr/bin/env jq -Rs .)" | bash "$HOOK")"
  # Kein Output heisst: der Hook mischt sich nicht ein. jq wuerde bei leerer
  # Eingabe ebenfalls nichts ausgeben, deshalb hier abfangen statt per // .
  [ -n "$ausgabe" ] || { echo erlaubt; return; }
  printf '%s' "$ausgabe" | /usr/bin/env jq -r '.hookSpecificOutput.permissionDecision'
}

pruefe() {
  local erwartet="$1" befehl="$2" ist
  ist="$(entscheidung "$befehl")"
  if [ "$ist" = "$erwartet" ]; then
    GRUEN=$((GRUEN + 1))
  else
    ROT=$((ROT + 1))
    echo "FEHLER: erwartet '$erwartet', war '$ist'"
    echo "        Befehl: $befehl"
  fi
}

G="gcloud run"

# --- gesperrt: jede Form des Quell-Builds ----------------------------------
# Genau dieser Befehl hat am 2026-08-21 zwei Jobs von der Ein-Image-Regel
# abgebracht; er stand so in docs/runbook.md.
pruefe deny "$G jobs deploy ratsmonitor-incremental --source . --region europe-west3"
pruefe deny "$G deploy ratsmonitor-search --source . --region europe-west3"
# Der Aufruf muss nicht am Anfang stehen — daran wäre ein `if`-Filter mit
# Permission-Regel-Syntax (Bash(gcloud *)) vorbeigelaufen.
pruefe deny "cd /Users/x/repo && $G jobs deploy ratsmonitor-ocr --source ."
pruefe deny "true; $G jobs deploy ratsmonitor-personen --region europe-west3 --source ."

# --- erlaubt: Zeiger umsetzen, ausführen, nachsehen ------------------------
# Das ist der Reparaturweg aus der Fehlermeldung; er darf nicht mitgesperrt sein.
pruefe erlaubt "$G jobs update ratsmonitor-incremental --image registry/ratsmonitor-pipeline:abc --region europe-west3"
pruefe erlaubt "$G jobs execute ratsmonitor-incremental --region europe-west3"
pruefe erlaubt "$G jobs describe ratsmonitor-ocr --region europe-west3"
pruefe erlaubt "$G jobs list --region europe-west3"
pruefe erlaubt "gcloud auth list"
pruefe erlaubt "git push origin main"
pruefe erlaubt "ls -la"

# --- erlaubt: der Befehl wird nur TRANSPORTIERT, nicht ausgeführt -----------
# Ohne diese Unterscheidung sperrt der Hook das Schreiben seiner eigenen Doku,
# seines Quelltexts und dieses Tests aus. Beim Bauen der Sperre genau passiert.
pruefe erlaubt "grep -rn '$G jobs deploy --source' docs/"
pruefe erlaubt "echo \"$G jobs deploy foo --source .\" >> docs/runbook.md"

echo "guard-cloud-run-deploy: $GRUEN grün, $ROT rot"
[ "$ROT" -eq 0 ]
