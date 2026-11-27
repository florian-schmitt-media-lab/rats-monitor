#!/usr/bin/env bash
# Woechentlicher Personen-Job: scrapt alle Kommunen inkl. Personen-Detailseiten
# (SOMACOS pe0051 -> Foto/Kontakt, OParl -> Historie), cacht
# Portraits nach GCS und schreibt gremien.json + Personen-Index + Registry
# NUR gemeinsam bei gesundem Lauf (build_personen_all.run / _run_healthy).
#
# WARUM eigener woechentlicher Job statt im stuendlichen Scraper:
#   - Stammdaten aendern sich selten; SOMACOS macht EINEN pe0051-Request pro
#     Person -> deutlich mehr Requests als der stuendliche Lauf vertragen soll.
#   - Der Mitgliedschafts-Snapshot (close_stale_mitgliedschaften) braucht ein
#     fortschreitendes run_ts — woechentlich rueckt es zuverlaessig vor.
#   - Eigene Failure-Domain + eigener Deadman (HC_PING_PERSONEN): ein kaputter
#     Personen-Lauf beruehrt weder Scraper- noch OCR-/Fulltext-Checks.
#
# Env vor dem Aufruf (gitignored in .env.local):
#   export HC_PING_PERSONEN="https://hc-ping.com/<uuid>"   # Check "ratsmonitor – Personen"
#   export RESEND_API_KEY="re_..."          # Mail des Abdeckungs-Waechters
#
#   bash scripts/setup_personen_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
APP_SA="ratsmonitor-app"            # Runtime-Identitaet (Storage R/W via ADC)
SCHED_SA="ratsmonitor-scheduler"    # darf den Job triggern
JOB="ratsmonitor-personen"
SCHEDULE="0 5 * * 1"                     # montags 5 Uhr (Europe/Berlin), vor dem Tagesfenster
TZ_NAME="Europe/Berlin"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# FEEDBACK_GCS_BUCKET: privater Bucket mit den Kuratierungs-Overrides
# (overrides/person-merge.json, "Ja, zusammenfuehren" aus dem Frontend). Der
# App-SA hat dafuer objectViewer auf dem Feedback-Bucket (nur lesen).
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"

ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
if [[ -n "${HC_PING_PERSONEN:-}" ]]; then
  ENV_VARS="${ENV_VARS}|HC_PING_PERSONEN=${HC_PING_PERSONEN}"
fi
# Optional (stammdaten_stand, seit 2026-09-28): Alter, bis zu dem eine
# ausgefallene Kommune ihren letzten Stand behält (Default 56 Tage), und
# Kommunen, die der Lauf bewusst auslässt (kommagetrennt).
# RESEND_API_KEY (+ optional RATSMONITOR_ALERT_TO): Mail des Abdeckungs-
# Waechters (abdeckung.py, seit 2026-09-29). Ohne Key ueberspringt _send den
# Versand still, und der Waechter meldet jede Woche ins Leere.
for V in PERSONEN_STAND_MAX_TAGE PERSONEN_OHNE RESEND_API_KEY RATSMONITOR_ALERT_TO; do
  if [[ -n "${!V:-}" ]]; then ENV_VARS="${ENV_VARS}|${V}=${!V}"; fi
done

echo "==> Cloud Run Job bauen & deployen (build_personen_all.py --all)"
# 3600s: ein pe0051-Request pro SOMACOS-Person (im Takt der robots.txt)
# brauchen deutlich laenger als die 900s der uebrigen Jobs.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --source "$ROOT" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "build_personen_all.py,--all" \
  --memory 1Gi --cpu 1 --task-timeout 3600s --max-retries 1 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: montags 5 Uhr Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-weekly" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "${JOB}-weekly" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST \
       --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-weekly  (${SCHEDULE} ${TZ_NAME})"
