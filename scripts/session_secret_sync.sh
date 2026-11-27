#!/usr/bin/env bash
# Überträgt USER_SESSION_SECRET aus frontend/.env.local in den Secret Manager
# (`user-session-secret`), aus dem der tägliche Kalttest (kalttest.py) liest.
#
# Aufgerufen von setup_kalttest_job.sh und session_secret_drehen.sh; von Hand
# nur nötig, wenn .env.local den richtigen Wert trägt und der Secret Manager
# nicht (etwa nach einem Hand-Eingriff). Legt nur dann eine neue Version an,
# wenn sich der Wert unterscheidet.
#
# WARUM SECRET MANAGER statt Env am Job: mit dem Secret signiert man ein
# Login-Cookie für JEDE Adresse der Allowlist, also jede Redakteurin. Als
# Klartext-Env stünde es im Job-Spec, lesbar für alle mit run.viewer (auch den
# CI-Deployer). Im Secret Manager liest es nur die Laufzeit-SA. Übergabe per
# stdin, nie als Argument (ps).
set -euo pipefail
cd "$(dirname "$0")/.."

PROJECT="${GCP_PROJECT:-example-gcp-project}"
SECRET_NAME="user-session-secret"
APP_SA_EMAIL="ratsmonitor-app@${PROJECT}.iam.gserviceaccount.com"

WERT="$(grep '^USER_SESSION_SECRET=' frontend/.env.local | cut -d= -f2- | tr -d '"')"
if [[ -z "$WERT" ]]; then
  echo "FEHLER: USER_SESSION_SECRET fehlt in frontend/.env.local." >&2
  exit 1
fi

gcloud services enable secretmanager.googleapis.com --project "$PROJECT" >/dev/null
if ! gcloud secrets describe "$SECRET_NAME" --project "$PROJECT" >/dev/null 2>&1; then
  printf '%s' "$WERT" | gcloud secrets create "$SECRET_NAME" \
    --project "$PROJECT" --replication-policy=automatic --data-file=- >/dev/null
  echo "Secret Manager: ${SECRET_NAME} angelegt."
elif [[ "$(gcloud secrets versions access latest --secret "$SECRET_NAME" --project "$PROJECT")" != "$WERT" ]]; then
  printf '%s' "$WERT" | gcloud secrets versions add "$SECRET_NAME" \
    --project "$PROJECT" --data-file=- >/dev/null
  echo "Secret Manager: neue Version von ${SECRET_NAME}."
else
  echo "Secret Manager: ${SECRET_NAME} ist schon aktuell."
fi
gcloud secrets add-iam-policy-binding "$SECRET_NAME" --project "$PROJECT" \
  --member="serviceAccount:${APP_SA_EMAIL}" --role=roles/secretmanager.secretAccessor >/dev/null
