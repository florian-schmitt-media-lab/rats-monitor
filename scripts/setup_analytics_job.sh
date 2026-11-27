#!/usr/bin/env bash
# Naechtlicher Rollup der Nutzungs-Analyse (analytics_rollup.py, SPEC §8/§13.1).
#
# WARUM ueberhaupt: Seit dem Analytics-v2-Umbau wandern die Rohereignisse
# unveraendert in den privaten Bucket (analytics/journal/<tag>/) und werden
# NICHT mehr beim Request hochgezaehlt. Ohne diesen Job gibt es also Rohdaten
# und keine einzige Kennzahl - /statistik liest die Tages-Aggregate, die hier
# entstehen.
#
# WARUM 4:45 UHR: nach dem Fulltext-Rebuild (3:00) und vor dem Abo-Lauf (6:30).
# Der Rollup verarbeitet den VORTAG; dessen Journal ist um diese Zeit
# garantiert vollstaendig (der letzte Beacon kommt vor Mitternacht).
#
# WARUM --max-retries 0: der Lauf schreibt den Stand-Marker ZULETZT. Ein
# zweiter Anlauf nach halbem Lauf wuerde denselben Tag ohnehin komplett
# wiederholen (alle Ausgaben sind ueberschreib-idempotent) - und ein
# automatischer Retry verdeckte nur, dass der erste Versuch scheiterte. Faellt
# ein Lauf aus, holt der naechste die Luecke von selbst nach (Catch-up ueber
# den Marker).
#
# Pflicht-Env vor dem Aufruf (alle gitignored in .env.local):
#   export ANALYTICS_PSEUDONYM_SECRET=...   # dasselbe wie auf Vercel/-abo/-abo-lauf/-search
#   export ANALYTICS_AUSSCHLUSS_EMAILS="flo@..,test@.."   # Eigen-Traffic (optional)
#   export HC_PING_ANALYTICS="https://healthchecks.example.org/ping/<uuid>"
#
#   bash scripts/setup_analytics_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-analytics"
SCHEDULE="45 4 * * *"
TZ_NAME="Europe/Berlin"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Ohne Secret rechnet der Rollup keine Pseudonyme: der Bestands-Snapshot bliebe
# ohne `nutzerMitAbo` (der Funnel-Schritt "abonniert" waere leer) und die
# Ausschlussliste griffe nicht. Fail-open heisst hier "keine Zuordnung", nie
# "Klartext-Adresse" - deshalb ist das ein harter Abbruch und keine Warnung.
if [[ -z "${ANALYTICS_PSEUDONYM_SECRET:-}" ]]; then
  echo "FEHLER: ANALYTICS_PSEUDONYM_SECRET nicht gesetzt - ohne das Secret sind Abo-Bestand und Ausschlussliste wirkungslos." >&2
  exit 1
fi

# ^|^-Delimiter: die Schluessel enthalten Sonderzeichen, Kommas wuerden splitten -
# und ANALYTICS_AUSSCHLUSS_EMAILS ist selbst eine Komma-Liste.
ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
ENV_VARS="${ENV_VARS}|ANALYTICS_PSEUDONYM_SECRET=${ANALYTICS_PSEUDONYM_SECRET}"
[[ -n "${ANALYTICS_AUSSCHLUSS_EMAILS:-}" ]] && ENV_VARS="${ENV_VARS}|ANALYTICS_AUSSCHLUSS_EMAILS=${ANALYTICS_AUSSCHLUSS_EMAILS}"
[[ -n "${HC_PING_ANALYTICS:-}" ]] && ENV_VARS="${ENV_VARS}|HC_PING_ANALYTICS=${HC_PING_ANALYTICS}"

echo "==> Cloud Run Job anlegen/aktualisieren (analytics_rollup.py)"
# 512 MiB reichen: gelesen wird ein Tag Journal-Objekte (winzig) plus einmal
# data/explorer.json fuer den Datums-Join. 900s ist grosszuegig; der Lauf
# dauert Minuten. Das Image kommt aus der CI (Ein-Image-Regel, docs/infra.md) -
# dieses Skript setzt nur Env, Command, Timeout und Service-Account.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --region "$REGION" \
  --source "$ROOT" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "analytics_rollup.py" \
  --memory 512Mi --cpu 1 --task-timeout 900s --max-retries 0 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: taeglich 4:45 Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-daily" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "${JOB}-daily" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST \
       --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-daily  (${SCHEDULE} ${TZ_NAME})"
echo "Deadman:   ratsmonitor - Analytics-Rollup (Schedule ${SCHEDULE}, Grace 6h)"
echo
echo "NACH DIESEM SKRIPT: der Job gehoert in BEIDE Schleifen von"
echo ".github/workflows/pipeline-deploy.yml (Image-Zeiger + Gegenprobe) - sonst"
echo "faehrt er ewig das Image, das dieses Skript einmal gebaut hat."
echo
echo "IAM-Voraussetzung (einmalig, SPEC §13.4): der App-SA braucht auf dem"
echo "privaten Bucket eine BEDINGTE objectAdmin-Bindung auf analytics/ -"
echo "sonst schreibt der Rollup gegen einen 403."
