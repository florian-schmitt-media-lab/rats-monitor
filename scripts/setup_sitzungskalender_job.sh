#!/usr/bin/env bash
# Sitzungskalender-Job (Paket B3): erfasst kuenftige Sitzungen samt Tagesordnung
# fuer alle Kommunen und schreibt sie mit `tops`/`tops_stand` nach
# data/sitzungen.json (scrape_sitzungskalender.py).
#
# WARUM ein eigener Job statt eines Passes im stuendlichen Lauf:
#   - Eine Tagesordnung kostet je Sitzung einen eigenen Request. Ueber alle
#     Kommunen und 90 Tage Vorlauf sind das hunderte — das 900s-Budget des
#     stuendlichen Laufs traegt das nicht, und ein Ueberlauf haette die
#     nachgelagerten Paesse (Volltext-Index, Summaries) samt ihrer
#     Deadman-Pings mitgerissen.
#   - Tagesordnungen aendern sich langsam (Tage bis Wochen vor der Sitzung),
#     stuendlich waere Verschwendung. 3x taeglich reicht, davon einer vor dem
#     Redaktionsmorgen.
#   - Eigene Failure-Domain + eigener Deadman (HC_PING_SITZUNGEN).
#
# Env vor dem Aufruf (gitignored in .env.local):
#   export HC_PING_SITZUNGEN="https://healthchecks.example.org/ping/<uuid>"
#
#   bash scripts/setup_sitzungskalender_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
APP_SA="ratsmonitor-app"            # Runtime-Identitaet (Storage R/W via ADC)
SCHED_SA="ratsmonitor-scheduler"    # darf den Job triggern
JOB="ratsmonitor-sitzungen"
SCHEDULE="15 7,12,17 * * *"             # versetzt zu Scraper (0 8-18) und OCR (30 8-18)
TZ_NAME="Europe/Berlin"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|KALENDER_VORLAUF_TAGE=90"
if [[ -n "${HC_PING_SITZUNGEN:-}" ]]; then
  ENV_VARS="${ENV_VARS}|HC_PING_SITZUNGEN=${HC_PING_SITZUNGEN}"
fi
# Der Waechter ueber die ungeprueften TOP-Faelle (top_luecken.py) meldet per
# Mail. Ohne Key schluckt `notify_captcha._send` still — der Fall bleibt dann
# offen stehen (der Lauf vermerkt ihn bewusst NICHT als gemeldet).
if [[ -n "${RESEND_API_KEY:-}" ]]; then
  ENV_VARS="${ENV_VARS}|RESEND_API_KEY=${RESEND_API_KEY}"
fi

echo "==> Cloud Run Job bauen & deployen (scrape_sitzungskalender.py)"
# 1800s: je Kommune 1 Kalenderabruf + 1 Request je kuenftiger Sitzung, dazu der
# Takt aus Crawl-delay der robots.txt. Grosszuegig
# gewaehlt — der Job laeuft nur 3x taeglich und blockiert nichts.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --source "$ROOT" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "scrape_sitzungskalender.py" \
  --memory 1Gi --cpu 1 --task-timeout 1800s --max-retries 1 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: 7:15/12:15/17:15 Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-3x" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "${JOB}-3x" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST \
       --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-3x  (${SCHEDULE} ${TZ_NAME})"
echo "Deadman:   ratsmonitor – Sitzungskalender (Grace 16h)"
