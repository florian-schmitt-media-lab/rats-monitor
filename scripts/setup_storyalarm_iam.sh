#!/usr/bin/env bash
# Schreibrecht des App-SA auf storyalarm/ im privaten Bucket (docs/storyalarm.md).
#
# Der Storyalarm legt Funde, Index, Verweise, Journal und Nutzerzustand im
# PRIVATEN Bucket ab (ein Fund ist ein KI-formuliertes Urteil über benannte
# Personen). Geschrieben wird dort von der Pipeline, die als App-SA
# `ratsmonitor-app` läuft. Der hat auf dem Feedback-Bucket nur
# objectViewer plus zwei BEDINGTE objectAdmin-Bindungen:
#   nur-abos          -> objects/abos/       (setup_abo_service.sh)
#   analytics-prefix  -> objects/analytics/  (docs/infra.md)
# Dieses Skript hängt eine DRITTE daneben:
#   storyalarm-prefix -> objects/storyalarm/
#
# NEBEN, nicht statt: eine Bindung trägt genau eine Bedingung. Wer die neue für
# ein Update einer bestehenden hält und diese ersetzt, nimmt dem Abo-Dienst oder
# dem Analytics-Rollup still das Schreibrecht. `add-iam-policy-binding` mit
# eigenem Condition-Titel fügt hinzu und lässt die anderen stehen; die Kontrolle
# am Ende listet alle drei.
#
#   bash scripts/setup_storyalarm_iam.sh
#
# Idempotent: ein zweiter Lauf findet die Bindung vor und ändert nichts.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"   # PRIVAT, kein allUsers
SA="ratsmonitor-app@${PROJECT}.iam.gserviceaccount.com"
TITEL="storyalarm-prefix"
AUSDRUCK='resource.name.startsWith("projects/_/buckets/'"${FEEDBACK_BUCKET}"'/objects/storyalarm/")'

echo "==> Vorhandene bedingte Bindungen des App-SA auf gs://${FEEDBACK_BUCKET}"
POLICY="$(gcloud storage buckets get-iam-policy "gs://${FEEDBACK_BUCKET}" --project "$PROJECT" --format=json)"
if printf '%s' "$POLICY" | grep -q "\"title\": \"${TITEL}\""; then
  echo "    ${TITEL} ist schon gesetzt, nichts zu tun."
else
  echo "==> Bedingte Bindung ${TITEL} (objectAdmin nur unter storyalarm/) hinzufügen"
  gcloud storage buckets add-iam-policy-binding "gs://${FEEDBACK_BUCKET}" \
    --project "$PROJECT" \
    --member="serviceAccount:${SA}" \
    --role=roles/storage.objectAdmin \
    --condition="title=${TITEL},description=Nur Objekte unterhalb von storyalarm/,expression=${AUSDRUCK}" \
    >/dev/null
  echo "    gesetzt."
fi

echo "==> Kontrolle: alle bedingten objectAdmin-Bindungen des App-SA"
gcloud storage buckets get-iam-policy "gs://${FEEDBACK_BUCKET}" --project "$PROJECT" --format=json \
  | python3 -c '
import json, sys
sa = sys.argv[1]
titel = sorted(b["condition"]["title"] for b in json.load(sys.stdin).get("bindings", [])
               if b.get("role") == "roles/storage.objectAdmin" and b.get("condition")
               and f"serviceAccount:{sa}" in b.get("members", []))
print("    " + ", ".join(titel))
fehlt = {"nur-abos", "analytics-prefix", "storyalarm-prefix"} - set(titel)
if fehlt:
    sys.exit("FEHLER: es fehlt " + ", ".join(sorted(fehlt)) + " (siehe Kopf dieses Skripts)")
' "$SA"
