#!/usr/bin/env bash
# Werktaegliche Nutzungs-Mail an den Admin (analytics_nutzungsmail.py): Zahlen
# aus PostHog Cloud EU (HogQL-Query-API), Versand per Resend, Mo-Fr 6:00.
#
# WARUM 6:00: nach Rollup (4:45) und PostHog-Export (5:15). Der Export legt
# den Vortag nach PostHog; der Job vergleicht je Berichtstag die Seitenaufrufe
# in PostHog mit dem Rollup und warnt in der Mail, wenn PostHog noch nicht
# alles eingelesen hat.
#
# WARUM --max-retries 0 und Scheduler ohne Wiederholung: der Marker
# analytics/nutzungsmail/stand.json rueckt erst nach dem Versand vor; ein
# ausgefallener Tag kommt in der naechsten Mail mit. Eine Wiederholung koennte
# nur eine zweite Mail bringen (zwei parallele Executions lesen denselben Marker).
#
# WARUM --image: Ein-Image-Regel (docs/infra.md). Beim ALLERERSTEN Anlegen
# zuerst analytics_nutzungsmail.py pushen und den CI-Lauf abwarten.
#
# Pflicht-Env vor dem Aufruf:
#   export POSTHOG_PERSONAL_KEY=phx_...   # Personal API Key des PostHog-Projekts
#   export POSTHOG_PROJECT_ID=...         # numerische Projekt-ID in PostHog
#   export RESEND_API_KEY=re_...          # derselbe Key wie am -abo-lauf
#   export HC_PING_NUTZUNGSMAIL="https://healthchecks.example.org/ping/<uuid>"
# Optional: POSTHOG_DASHBOARD_URL (Link unter der Mail),
#   NUTZUNGSMAIL_TO (Default absender@example.org, Komma-Liste).
#   Gibt es je einen zweiten Empfaenger, bei JEDEM Re-Run mitgeben: --set-env-vars
#   ersetzt die ganze Env und setzte ihn sonst still auf den Default zurueck.
#
#   bash scripts/setup_nutzungsmail_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-nutzungsmail"
SCHEDULE="0 6 * * 1-5"
TZ_NAME="Europe/Berlin"
IMAGE="europe-west3-docker.pkg.dev/${PROJECT}/cloud-run-source-deploy/ratsmonitor-pipeline:${IMAGE_TAG:-latest}"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"

# --set-env-vars ersetzt bei jedem Re-Run die ganze Env: jede Pflicht-Var hart
# pruefen, sonst loescht ein Re-Run sie still.
for VAR in POSTHOG_PERSONAL_KEY POSTHOG_PROJECT_ID RESEND_API_KEY HC_PING_NUTZUNGSMAIL; do
  if [[ -z "${!VAR:-}" ]]; then
    echo "FEHLER: ${VAR} nicht gesetzt." >&2
    exit 1
  fi
done

ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
ENV_VARS="${ENV_VARS}|POSTHOG_PERSONAL_KEY=${POSTHOG_PERSONAL_KEY}|POSTHOG_PROJECT_ID=${POSTHOG_PROJECT_ID}"
[[ -n "${POSTHOG_DASHBOARD_URL:-}" ]] && ENV_VARS="${ENV_VARS}|POSTHOG_DASHBOARD_URL=${POSTHOG_DASHBOARD_URL}"
ENV_VARS="${ENV_VARS}|RESEND_API_KEY=${RESEND_API_KEY}"
ENV_VARS="${ENV_VARS}|HC_PING_NUTZUNGSMAIL=${HC_PING_NUTZUNGSMAIL}"
[[ -n "${NUTZUNGSMAIL_TO:-}" ]] && ENV_VARS="${ENV_VARS}|NUTZUNGSMAIL_TO=${NUTZUNGSMAIL_TO}"

echo "==> Cloud Run Job anlegen/aktualisieren (analytics_nutzungsmail.py, ${IMAGE})"
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --region "$REGION" \
  --image "$IMAGE" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "analytics_nutzungsmail.py" \
  --memory 512Mi --cpu 1 --task-timeout 600s --max-retries 0 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: Mo-Fr 6:00 Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-daily" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST --max-retry-attempts=0 \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "${JOB}-daily" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST --max-retry-attempts=0 \
       --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-daily  (${SCHEDULE} ${TZ_NAME})"
echo "Deadman:   ratsmonitor - Nutzungs-Mail (Schedule ${SCHEDULE}, Grace 6h)"
echo "NACH DEM ERSTEN ANLEGEN: der Job gehoert in BEIDE Schleifen von"
echo ".github/workflows/pipeline-deploy.yml (Image-Zeiger + Gegenprobe)."
