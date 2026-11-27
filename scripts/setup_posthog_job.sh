#!/usr/bin/env bash
# Naechtliche Weiterleitung des Analytics-Journals an PostHog Cloud EU
# (analytics_posthog.py). PostHog ist eine ABLEITUNG: das Journal bleibt die
# Wahrheit, Rollup und /statistik laufen unveraendert daneben.
#
# WARUM ein eigener Job und kein Schritt im Rollup: ein PostHog-Ausfall soll den
# Rollup nicht einmal theoretisch beruehren (Florian, 2026-09-23: die eigene
# Statistik laeuft unveraendert parallel). Getrennter Prozess, eigener Marker
# (analytics/posthog/stand.json), eigener Deadman.
#
# WARUM 5:15 UHR: eine halbe Stunde nach dem Rollup (4:45), damit dessen
# Bestands-Snapshot des Vortags schon liegt; vor dem Abo-Lauf (6:30).
#
# WARUM --max-retries 0: wie beim Rollup. Ein gescheiterter Tag haelt den
# Marker zurueck und wird am naechsten Morgen wiederholt; PostHog dedupliziert
# die schon angekommenen Pakete ueber die UUID.
#
# WARUM --image statt Quellverzeichnis: Ein-Image-Regel (docs/infra.md). Das
# Image baut die CI bei jedem Push auf main; dieses Skript setzt nur Env,
# Command, Timeout und Service-Account. Beim ALLERERSTEN Anlegen also zuerst
# analytics_posthog.py pushen und den CI-Lauf abwarten, sonst fehlt die Datei
# im Image (`latest`).
#
# Pflicht-Env vor dem Aufruf (lokal gitignored in .env.local):
#   export POSTHOG_PROJECT_KEY=phc_...
#   export ANALYTICS_PSEUDONYM_SECRET=...           # fuer die Ausschlussliste
#   export ANALYTICS_AUSSCHLUSS_EMAILS="a@..,b@.."  # Eigen-Traffic
#   export HC_PING_POSTHOG="https://healthchecks.example.org/ping/<uuid>"
#
#   bash scripts/setup_posthog_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-posthog"
SCHEDULE="15 5 * * *"
TZ_NAME="Europe/Berlin"
IMAGE="europe-west3-docker.pkg.dev/${PROJECT}/cloud-run-source-deploy/ratsmonitor-pipeline:${IMAGE_TAG:-latest}"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"

if [[ -z "${POSTHOG_PROJECT_KEY:-}" ]]; then
  echo "FEHLER: POSTHOG_PROJECT_KEY nicht gesetzt - ohne Key sendet der Job nichts." >&2
  exit 1
fi
# Ohne Secret greift die Ausschlussliste nicht, und Florians eigener Traffic
# ginge mit an PostHog. Deshalb harter Abbruch statt Warnung.
if [[ -z "${ANALYTICS_PSEUDONYM_SECRET:-}" ]]; then
  echo "FEHLER: ANALYTICS_PSEUDONYM_SECRET nicht gesetzt - ohne das Secret greift die Ausschlussliste nicht." >&2
  exit 1
fi

# Pflicht, nicht optional: --set-env-vars ersetzt bei jedem Re-Run die ganze
# Env. Ein Re-Run ohne die Liste loeschte sie still, und Florians eigener
# Traffic ginge an den Drittverarbeiter (Gegenlesen 2026-09-23).
if [[ -z "${ANALYTICS_AUSSCHLUSS_EMAILS:-}" ]]; then
  echo "FEHLER: ANALYTICS_AUSSCHLUSS_EMAILS nicht gesetzt - ohne die Liste ginge Eigen-Traffic an PostHog." >&2
  exit 1
fi

# ^|^-Delimiter: ANALYTICS_AUSSCHLUSS_EMAILS ist selbst eine Komma-Liste.
ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
ENV_VARS="${ENV_VARS}|POSTHOG_PROJECT_KEY=${POSTHOG_PROJECT_KEY}"
ENV_VARS="${ENV_VARS}|ANALYTICS_PSEUDONYM_SECRET=${ANALYTICS_PSEUDONYM_SECRET}"
[[ -n "${POSTHOG_HOST:-}" ]] && ENV_VARS="${ENV_VARS}|POSTHOG_HOST=${POSTHOG_HOST}"
[[ -n "${POSTHOG_MONATSBUDGET:-}" ]] && ENV_VARS="${ENV_VARS}|POSTHOG_MONATSBUDGET=${POSTHOG_MONATSBUDGET}"
ENV_VARS="${ENV_VARS}|ANALYTICS_AUSSCHLUSS_EMAILS=${ANALYTICS_AUSSCHLUSS_EMAILS}"
[[ -n "${HC_PING_POSTHOG:-}" ]] && ENV_VARS="${ENV_VARS}|HC_PING_POSTHOG=${HC_PING_POSTHOG}"

echo "==> Cloud Run Job anlegen/aktualisieren (analytics_posthog.py, ${IMAGE})"
# 512 MiB reichen: ein Tag Journal-Objekte ist winzig.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --region "$REGION" \
  --image "$IMAGE" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "analytics_posthog.py" \
  --memory 512Mi --cpu 1 --task-timeout 900s --max-retries 0 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: taeglich 5:15 Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-daily" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST --max-retry-attempts=3 --min-backoff=10s --max-backoff=120s \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "${JOB}-daily" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST --max-retry-attempts=3 --min-backoff=10s --max-backoff=120s \
       --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-daily  (${SCHEDULE} ${TZ_NAME})"
echo "Deadman:   ratsmonitor - PostHog-Export (Schedule ${SCHEDULE}, Grace 6h)"
echo "NACH DEM ERSTEN ANLEGEN: der Job gehoert in BEIDE Schleifen von"
echo ".github/workflows/pipeline-deploy.yml (Image-Zeiger + Gegenprobe)."
