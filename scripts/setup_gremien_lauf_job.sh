#!/usr/bin/env bash
# Zustell-Lauf der Gremien- und Sitzungs-Abos (abo_gremien_lauf.py).
#
# WARUM ein eigener Job neben ratsmonitor-abo-lauf:
#   - Kein Modell: was neu ist, ergibt ein Schnappschuss-Diff der oeffentlichen
#     Indexe gegen den Zustand je Abo (abos/gremien-stand/<id>.json). Der Lauf
#     kostet nur Downloads, deshalb darf er stuendlich laufen.
#   - "Sofort" heisst: kurz nach dem Scrape (0 8-18 * * *). Der stuendliche
#     Eintrag laeuft um :35 und bedient NUR Abos mit Takt sofort; was der
#     Scrape bis dahin nicht geschafft hat, kommt eine Stunde spaeter.
#   - Der Morgenlauf 06:35 bedient alle Takte (taeglich, 1-4 Wochen) und holt
#     fuer "sofort" die Nacht nach. Themen-/Personen-Abos bleiben im 6:30-Lauf.
#
# WARUM --image: Ein-Image-Regel (docs/infra.md). Der Job faehrt das Image, das
# .github/workflows/pipeline-deploy.yml beim Push baut; danach setzt der Workflow
# auch diesen Job bei jedem Push auf denselben SHA. Beim ALLERERSTEN Anlegen
# zuerst abo_gremien_lauf.py pushen und den CI-Lauf abwarten (IMAGE_TAG=<sha>).
#
# EIN Job, ZWEI Scheduler-Eintraege mit Args-Override (--takt morgen|stunde).
# Der Override braucht am Job roles/run.jobsExecutorWithOverrides fuer den
# Scheduler-SA (run.invoker traegt run.jobs.runWithOverrides nicht; ohne die
# Rolle 403 und keine Execution, s. setup_gcp.sh).
#
# Pflicht-Env vor dem Aufruf (alle gitignored in .env.local):
#   export RESEND_API_KEY=...          # Mailversand
#   export ABO_TOKEN_SECRET=...        # signiert die Abmeldelinks (v2); MUSS
#                                      # derselbe Wert wie am Abo-Dienst sein
#   export HC_PING_GREMIEN_ABOS="https://healthchecks.example.org/ping/<uuid>"
#                                      # Check "ratsmonitor - Gremien-Abos",
#                                      # Cron "35 6,8-18 * * *" Europe/Berlin, Grace 13 h
#   export ANALYTICS_PSEUDONYM_SECRET=...  # signiert die Klick-Links der Mail; derselbe
#                                      # Wert wie auf Vercel und am Abo-Lauf
# Optional:
#   export ANALYTICS_AUSSCHLUSS_EMAILS="flo@..,test@.."   # Eigen-Traffic im Versand-Journal
#   export GREMIEN_ABO_SUPPRESS=1      # Kill-Switch: nichts senden, alles bleibt offen
#
#   bash scripts/setup_gremien_lauf_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-gremien-abo-lauf"
SCHEDULE_MORGEN="35 6 * * *"
SCHEDULE_STUNDE="35 8-18 * * *"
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
if [[ -z "${HC_PING_GREMIEN_ABOS:-}" ]]; then
  echo "FEHLER: HC_PING_GREMIEN_ABOS nicht gesetzt - ohne Deadman faellt ein stiller Ausfall (leere Quelle, Versandfehler) niemandem auf." >&2
  fehlt=1
fi
if [[ -z "${ANALYTICS_PSEUDONYM_SECRET:-}" ]]; then
  echo "FEHLER: ANALYTICS_PSEUDONYM_SECRET nicht gesetzt - die Mail ginge mit Direktlinks raus, PostHog saehe nie einen Klick auf eine Gremien-Mail." >&2
  fehlt=1
fi
[[ "$fehlt" == 0 ]] || exit 1

# ^|^-Delimiter: die Schluessel enthalten Sonderzeichen, Kommas wuerden splitten.
ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
ENV_VARS="${ENV_VARS}|ABO_STORE=gcs|ABO_BASE_URL=${SERVICE_URL}|RATSMONITOR_BASE_URL=${WEB_URL}"
ENV_VARS="${ENV_VARS}|RESEND_API_KEY=${RESEND_API_KEY}|ABO_TOKEN_SECRET=${ABO_TOKEN_SECRET}"
ENV_VARS="${ENV_VARS}|HC_PING_GREMIEN_ABOS=${HC_PING_GREMIEN_ABOS}"
ENV_VARS="${ENV_VARS}|ANALYTICS_PSEUDONYM_SECRET=${ANALYTICS_PSEUDONYM_SECRET}"
[[ -n "${ANALYTICS_AUSSCHLUSS_EMAILS:-}" ]] && ENV_VARS="${ENV_VARS}|ANALYTICS_AUSSCHLUSS_EMAILS=${ANALYTICS_AUSSCHLUSS_EMAILS}"
[[ -n "${GREMIEN_ABO_SUPPRESS:-}" ]] && ENV_VARS="${ENV_VARS}|GREMIEN_ABO_SUPPRESS=${GREMIEN_ABO_SUPPRESS}"

echo "==> Cloud Run Job auf das Pipeline-Image setzen (abo_gremien_lauf.py)"
# 1 GiB: Sitzungs- und Vorlagen-Index (Aktuell-Fenster, ~17 MB JSON) im
# Speicher. 900 s: Downloads plus ein Mailversand je Adresse.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --image "$IMAGE" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "abo_gremien_lauf.py,--takt,morgen" \
  --memory 1Gi --cpu 1 --task-timeout 900s --max-retries 0 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker + Args-Override)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.jobsExecutorWithOverrides >/dev/null

# Die v2-URI, weil nur sie `overrides` kennt.
RUN_URI="https://run.googleapis.com/v2/projects/${PROJECT}/locations/${REGION}/jobs/${JOB}:run"
plane() {
  local name="$1" schedule="$2" takt="$3"
  local body="{\"overrides\":{\"containerOverrides\":[{\"args\":[\"abo_gremien_lauf.py\",\"--takt\",\"${takt}\"]}]}}"
  gcloud scheduler jobs create http "$name" \
    --project "$PROJECT" --location "$REGION" --schedule "$schedule" --time-zone "$TZ_NAME" \
    --uri "$RUN_URI" --http-method POST --headers Content-Type=application/json \
    --message-body "$body" --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "$name" \
       --project "$PROJECT" --location "$REGION" --schedule "$schedule" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST --update-headers Content-Type=application/json \
       --message-body "$body" --oauth-service-account-email "$SCHED_SA_EMAIL"
}
echo "==> Cloud Scheduler: Morgenlauf 06:35 (alle Takte) und stuendlich :35 8-18 Uhr (sofort)"
plane "${JOB}-morgen" "$SCHEDULE_MORGEN" morgen
plane "${JOB}-stunde" "$SCHEDULE_STUNDE" stunde

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})"
echo "           Probelauf: gcloud run jobs execute ${JOB} --region ${REGION} --args abo_gremien_lauf.py,--takt,morgen,--dry-run"
echo "Scheduler: ${JOB}-morgen (${SCHEDULE_MORGEN}), ${JOB}-stunde (${SCHEDULE_STUNDE}) ${TZ_NAME}"
echo "Deadman:   ratsmonitor - Gremien-Abos (35 6,8-18 * * *, Grace 13h)"
echo
echo "MAX-RETRIES 0 ist Absicht: der Vermerk je Adresse steht erst nach dem"
echo "Versand, ein zweiter Anlauf derselben Stunde braechte nichts Neues."
