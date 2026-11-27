#!/usr/bin/env bash
# Stuendlicher OCR-Job: macht die als ocr_pending markierten (leeren) Text-
# Sidecars per Document AI durchsuchbar (ocr_backfill.py) und pflegt
# data/ocr-docs.json (Frontend-Toggle).
#
# BEWUSST getrennt vom Scraper-Job (ratsmonitor-incremental): eigener
# Failure-Domain, damit ein OCR-/Document-AI-Ausfall NICHT den alarm-kritischen
# Scraper-Deadman ausloest. Laeuft zeitversetzt (:30) nach dem Scraper (:00).
#
# Eigener Deadman-Switch: Optional vorab die Ping-URL exportieren, dann wird sie
# am Job gesetzt und ocr_backfill.py pingt healthchecks.io am Ende eines gesunden
# Laufs (systematischer Doc-AI-Ausfall/Crash/pausierter Scheduler -> Ping bleibt
# aus -> Alarm nach Grace). Unabhaengig vom Scraper-Deadman.
#   export HC_PING_OCR="https://hc-ping.com/<uuid>"
# (Check in der eigenen healthchecks-Instanz anlegen:
#  --schedule "30 8-18 * * *" --tz Europe/Berlin --grace 21600.)
#
# Robust + gebunden: ocr_backfill.py geht NUR vorhandene leere Sidecars an (keine
# Massen-Textextraktion -> kein pdfminer-Haenger), pro Dokument mit Timeout +
# Fehlerfang. Die Textebenen-Extraktion nicht-indexierter PDFs bleibt Sache von
# build_fulltext_db (Volltext-Pipeline).
#
#   bash scripts/setup_ocr_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler; raeumt den alten
# ratsmonitor-fulltext-Job/-Scheduler ab, falls noch vorhanden.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
APP_SA="ratsmonitor-app"            # Runtime-Identitaet (Storage R/W + documentai.apiUser)
SCHED_SA="ratsmonitor-scheduler"    # darf den Job triggern
JOB="ratsmonitor-ocr"
OLD_JOB="ratsmonitor-fulltext"      # Vorgaenger-Name (wird abgeraeumt)
SCHEDULE="30 8-18 * * *"                # stündlich :30, 8-18 Uhr (Europe/Berlin), 30 Min nach dem Scraper
TZ_NAME="Europe/Berlin"

DOCAI_LOCATION="eu"
DOCAI_PROCESSOR_ID="${DOCAI_PROCESSOR_ID:?DOCAI_PROCESSOR_ID setzen (ID des Document-AI-OCR-Prozessors)}"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "==> Alten ${OLD_JOB}-Scheduler/-Job abraeumen (falls vorhanden)"
gcloud --project "$PROJECT" scheduler jobs delete "${OLD_JOB}-hourly" --location "$REGION" --quiet 2>/dev/null || true
gcloud --project "$PROJECT" run jobs delete "$OLD_JOB" --region "$REGION" --quiet 2>/dev/null || true

echo "==> Document AI API aktivieren (idempotent)"
gcloud --project "$PROJECT" services enable documentai.googleapis.com

echo "==> App-SA darf Document AI aufrufen (documentai.apiUser)"
gcloud --project "$PROJECT" projects add-iam-policy-binding "$PROJECT" \
  --member="serviceAccount:${APP_SA_EMAIL}" --role="roles/documentai.apiUser" \
  --condition=None >/dev/null

# Env-Vars: Deadman-Ping nur setzen, wenn exportiert (sonst pingt der Job nicht).
# OCR_MAX_ALTER_TAGE=500: das Archiv wird NICHT per Document AI erschlossen
# (Florians Entscheidung, ~10 EUR für Recherche-Material). Die Bremse muss
# dauerhaft am Job hängen — der Volltext-Bau legt für jeden Bild-Scan ein
# leeres Sidecar an, und der stündliche OCR-Lauf zieht JEDES leere Sidecar; ein
# einmaliges Pausieren des Schedulers hätte die Archiv-Scans also nur nach
# hinten verschoben. Steht hier mit, weil dieses Skript die zweite Wahrheit ist:
# wer es fährt, ohne dass der Wert drinsteht, schaltet die Bremse still ab.
ENV_VARS="GCS_BUCKET=${BUCKET},GCP_PROJECT=${PROJECT},DOCAI_LOCATION=${DOCAI_LOCATION},DOCAI_PROCESSOR_ID=${DOCAI_PROCESSOR_ID},OCR_MAX_ALTER_TAGE=500"
if [[ -n "${HC_PING_OCR:-}" ]]; then
  ENV_VARS="${ENV_VARS},HC_PING_OCR=${HC_PING_OCR}"
fi

echo "==> Cloud Run Job bauen & deployen (ocr_backfill.py)"
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --source "$ROOT" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "ocr_backfill.py" \
  --memory 2Gi --cpu 1 --task-timeout 900s --max-retries 1 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: stündlich :30, 8-18 Uhr Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-hourly" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "${JOB}-hourly" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST \
       --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-hourly  (${SCHEDULE} ${TZ_NAME})"
