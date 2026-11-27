#!/usr/bin/env bash
# Zustell-Lauf des Storyalarm-Abos (storyalarm_abo_lauf.py).
#
# WARUM ein eigener Job neben ratsmonitor-abo-lauf und dem Gremien-Lauf:
#   - Kein Modell: was neu ist, steht im Index storyalarm/index/<slug>.json
#     (privater Bucket), was schon ging, am Abo (zustellung.geliefert). Der Lauf
#     kostet nur Downloads, deshalb darf er stuendlich laufen.
#   - Ein Scheduler-Eintrag fuer alle Takte, stuendlich 6 bis 20 Uhr Berlin:
#     "sofort" geht ab 7 Uhr (nach dem Nachtlauf im -fulltext-rebuild), "woche"
#     am gewaehlten Tag ab der gewaehlten Stunde (6 bis 20). Die Regel steht in
#     abo_storyalarm.faellig, nicht im Cron: kein Args-Override noetig.
#
# WARUM --image: Ein-Image-Regel (docs/infra.md). Der Job faehrt das Image, das
# .github/workflows/pipeline-deploy.yml beim Push baut. Beim ALLERERSTEN Anlegen
# zuerst storyalarm_abo_lauf.py pushen und den CI-Lauf abwarten (IMAGE_TAG=<sha>),
# DANACH den Job in ZIEL_JOBS (pipeline-deploy.yml) und JOBS
# (test_pipeline_deploy.py) eintragen. Vorher eingetragen, schluege jeder
# Deploy am fehlenden Job fehl.
#
# Pflicht-Env vor dem Aufruf (alle gitignored in .env.local):
#   export RESEND_API_KEY=...          # Mailversand
#   export ABO_TOKEN_SECRET=...        # signiert die Abmeldelinks (v2); MUSS
#                                      # derselbe Wert wie am Abo-Dienst sein
#   export HC_PING_STORYALARM_ABOS="https://healthchecks.example.org/ping/<uuid>"
#                                      # Check "ratsmonitor - Storyalarm-Abos",
#                                      # Cron "0 6-20 * * *" Europe/Berlin, Grace 11 h
#   export ANALYTICS_PSEUDONYM_SECRET=...  # signiert Klick-Links und Rueckmelde-Token
#                                      # (trifft zu / kein Fund / schon bekannt);
#                                      # derselbe Wert wie auf Vercel
# Optional:
#   export ANALYTICS_AUSSCHLUSS_EMAILS="flo@..,test@.."   # Eigen-Traffic im Versand-Journal
#   export STORYALARM_MAX_FUNDE_MAIL=6 # Deckel je Mail, der Rest als Link
#   export STORYALARM_ABO_SUPPRESS=1   # Kill-Switch: nichts senden, nichts vermerken
#
#   bash scripts/setup_storyalarm_lauf_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-storyalarm-lauf"
SCHEDULE="0 6-20 * * *"
TZ_NAME="Europe/Berlin"
SERVICE_URL="${ABO_SERVICE_URL:-https://ratsmonitor-abo-000000000000.europe-west3.run.app}"
WEB_URL="https://ratsmonitor.example.org"

IMAGE="europe-west3-docker.pkg.dev/${PROJECT}/cloud-run-source-deploy/ratsmonitor-pipeline:${IMAGE_TAG:-latest}"
APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"

# Harte Pruefung: jede dieser Luecken liesse den Job "gruen" laufen und
# trotzdem nichts Brauchbares tun.
fehlt=0
if [[ -z "${RESEND_API_KEY:-}" ]]; then
  echo "FEHLER: RESEND_API_KEY nicht gesetzt - ohne ihn geht keine Mail raus, und jeder Lauf bucht 'Versand abgelehnt'." >&2
  fehlt=1
fi
if [[ -z "${ABO_TOKEN_SECRET:-}" ]]; then
  echo "FEHLER: ABO_TOKEN_SECRET nicht gesetzt - die Abmeldelinks waeren mit leerem Schluessel signiert und faelschbar, und der Dienst wiese sie ab." >&2
  fehlt=1
fi
if [[ -z "${HC_PING_STORYALARM_ABOS:-}" ]]; then
  echo "FEHLER: HC_PING_STORYALARM_ABOS nicht gesetzt - ohne Deadman faellt ein stiller Ausfall (unlesbarer Index, Versandfehler) niemandem auf." >&2
  fehlt=1
fi
if [[ -z "${ANALYTICS_PSEUDONYM_SECRET:-}" ]]; then
  echo "FEHLER: ANALYTICS_PSEUDONYM_SECRET nicht gesetzt - die Mail ginge ohne Rueckmeldelinks und mit Direktlinks raus, PostHog saehe keinen Klick." >&2
  fehlt=1
fi
[[ "$fehlt" == 0 ]] || exit 1

# ^|^-Delimiter: die Schluessel enthalten Sonderzeichen, Kommas wuerden splitten.
ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
ENV_VARS="${ENV_VARS}|ABO_STORE=gcs|ABO_BASE_URL=${SERVICE_URL}|RATSMONITOR_BASE_URL=${WEB_URL}"
ENV_VARS="${ENV_VARS}|RESEND_API_KEY=${RESEND_API_KEY}|ABO_TOKEN_SECRET=${ABO_TOKEN_SECRET}"
ENV_VARS="${ENV_VARS}|HC_PING_STORYALARM_ABOS=${HC_PING_STORYALARM_ABOS}"
ENV_VARS="${ENV_VARS}|ANALYTICS_PSEUDONYM_SECRET=${ANALYTICS_PSEUDONYM_SECRET}"
[[ -n "${ANALYTICS_AUSSCHLUSS_EMAILS:-}" ]] && ENV_VARS="${ENV_VARS}|ANALYTICS_AUSSCHLUSS_EMAILS=${ANALYTICS_AUSSCHLUSS_EMAILS}"
[[ -n "${STORYALARM_MAX_FUNDE_MAIL:-}" ]] && ENV_VARS="${ENV_VARS}|STORYALARM_MAX_FUNDE_MAIL=${STORYALARM_MAX_FUNDE_MAIL}"
[[ -n "${STORYALARM_ABO_SUPPRESS:-}" ]] && ENV_VARS="${ENV_VARS}|STORYALARM_ABO_SUPPRESS=${STORYALARM_ABO_SUPPRESS}"

echo "==> Cloud Run Job auf das Pipeline-Image setzen (storyalarm_abo_lauf.py)"
# 512 MiB: Indexe je Slug (wenige hundert Eintraege) und ein paar Fund-Details.
# 600 s: Downloads plus ein Mailversand je Abo.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --image "$IMAGE" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "storyalarm_abo_lauf.py" \
  --memory 512Mi --cpu 1 --task-timeout 600s --max-retries 0 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

RUN_URI="https://run.googleapis.com/v2/projects/${PROJECT}/locations/${REGION}/jobs/${JOB}:run"
echo "==> Cloud Scheduler: stuendlich 6 bis 20 Uhr (${TZ_NAME})"
gcloud scheduler jobs create http "${JOB}-stunde" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST --oauth-service-account-email "$SCHED_SA_EMAIL" \
|| gcloud scheduler jobs update http "${JOB}-stunde" \
     --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
     --uri "$RUN_URI" --http-method POST --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})"
echo "           Probelauf: gcloud run jobs execute ${JOB} --region ${REGION} --args storyalarm_abo_lauf.py,--dry-run"
echo "Scheduler: ${JOB}-stunde (${SCHEDULE}) ${TZ_NAME}"
echo "Deadman:   ratsmonitor - Storyalarm-Abos (0 6-20 * * *, Grace 11h)"
echo "Danach:    ${JOB} in ZIEL_JOBS (.github/workflows/pipeline-deploy.yml) und"
echo "           JOBS (test_pipeline_deploy.py) eintragen."
echo
echo "MAX-RETRIES 0 ist Absicht: der Vermerk steht erst nach dem Versand, ein"
echo "zweiter Anlauf derselben Stunde braechte nichts Neues."
