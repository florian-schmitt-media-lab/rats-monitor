#!/usr/bin/env bash
# Nachlese-Lauf der Beratungsfolge (beratung_nachlesen.py), nachts 01:30.
#
# WARUM ein eigener Job:
#   - Der Stundenlauf liest die Beratungsfolge einer Vorlage nur beim
#     Ersterfassen. Neue Stationen, verschobene Termine und Ergebnisse an der
#     Quelle kamen nie an. Dieser Lauf liest offene Vorlagen reihum neu, je
#     Vorlage ein Request, je Kommune gedeckelt.
#   - 01:30, damit der Rebuild um 03:00 (beratungstermine) danach abgeleitete
#     Termine und Ergebnisse auf die frischen Stationen legt. Das Budget
#     (BERATUNG_NACHLESEN_BUDGET_S) endet vor 03:00.
#   - Eigene Failure-Domain, eigener Deadman (HC_PING_BERATUNG_NACHLESEN).
#
# WARUM --image: Ein-Image-Regel (docs/infra.md). Beim ALLERERSTEN Anlegen
# zuerst beratung_nachlesen.py pushen und den CI-Lauf abwarten
# (IMAGE_TAG=<sha>), DANACH den Job in ZIEL_JOBS (pipeline-deploy.yml) und JOBS
# (test_pipeline_deploy.py) eintragen. Vorher eingetragen, schluege jeder
# Deploy am fehlenden Job fehl.
#
# Pflicht-Env vor dem Aufruf (gitignored in .env.local):
#   export HC_PING_BERATUNG_NACHLESEN="https://healthchecks.example.org/ping/<uuid>"
#                                            # Check "ratsmonitor - Beratungsfolge nachlesen",
#                                            # Cron "30 1 * * *" Europe/Berlin, Grace 48 h
# Optional (Bremsen, Defaults im Code):
#   BERATUNG_NACHLESEN_DECKEL (60, 0 = aus),
#   BERATUNG_NACHLESEN_FENSTER_TAGE (365), BERATUNG_NACHLESEN_BUDGET_S (2400, ab Prozessstart),
#   BERATUNG_NACHLESEN_WORKER (4)
#
#   IMAGE_TAG=<sha> bash scripts/setup_beratung_nachlesen_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-beratungen"
SCHEDULE="30 1 * * *"
TZ_NAME="Europe/Berlin"

IMAGE="europe-west3-docker.pkg.dev/${PROJECT}/cloud-run-source-deploy/ratsmonitor-pipeline:${IMAGE_TAG:-latest}"
APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"

fehlt=0
if [[ -z "${HC_PING_BERATUNG_NACHLESEN:-}" ]]; then
  echo "FEHLER: HC_PING_BERATUNG_NACHLESEN nicht gesetzt - ohne Deadman faellt ein stiller Ausfall niemandem auf." >&2
  fehlt=1
fi
[[ "$fehlt" == 0 ]] || exit 1

ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}"
ENV_VARS="${ENV_VARS}|HC_PING_BERATUNG_NACHLESEN=${HC_PING_BERATUNG_NACHLESEN}"
# Die OParl-Paper-Liste muss das ganze Fenster (365 Tage) abdecken: manche
# Portale liefern fest 25 je Seite, der Default-Deckel von 25 Seiten reicht nicht.
ENV_VARS="${ENV_VARS}|OPARL_MAX_PAGES=80"
for V in BERATUNG_NACHLESEN_DECKEL BERATUNG_NACHLESEN_FENSTER_TAGE \
         BERATUNG_NACHLESEN_BUDGET_S BERATUNG_NACHLESEN_WORKER RESEND_API_KEY; do
  [[ -n "${!V:-}" ]] && ENV_VARS="${ENV_VARS}|${V}=${!V}"
done

echo "==> Cloud Run Job auf das Pipeline-Image setzen (beratung_nachlesen.py)"
# 3600 s Task-Timeout ueber dem Budget von 2400 s: laufende Abrufe enden, danach
# schreibt der Lauf Sidecars, Index und Stand. --max-retries 0: ein zweiter
# Anlauf derselben Nacht laese dieselben Vorlagen noch einmal (der Stand
# rueckt erst am Ende vor) und kollidierte mit dem Rebuild um 03:00.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --image "$IMAGE" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "beratung_nachlesen.py" \
  --memory 2Gi --cpu 1 --task-timeout 3600s --max-retries 0 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

RUN_URI="https://run.googleapis.com/v2/projects/${PROJECT}/locations/${REGION}/jobs/${JOB}:run"
echo "==> Cloud Scheduler: taeglich 01:30 (${TZ_NAME})"
gcloud scheduler jobs create http "${JOB}-nightly" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST --oauth-service-account-email "$SCHED_SA_EMAIL" \
  --max-retry-attempts=3 --min-backoff=10s --max-backoff=120s \
|| gcloud scheduler jobs update http "${JOB}-nightly" \
     --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
     --uri "$RUN_URI" --http-method POST --oauth-service-account-email "$SCHED_SA_EMAIL" \
     --max-retry-attempts=3 --min-backoff=10s --max-backoff=120s

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})"
echo "           Probelauf: gcloud run jobs execute ${JOB} --region ${REGION} --args beratung_nachlesen.py,--dry-run,--limit,200"
echo "Scheduler: ${JOB}-nightly (${SCHEDULE}) ${TZ_NAME}"
echo "Danach:    ${JOB} in ZIEL_JOBS (.github/workflows/pipeline-deploy.yml) und"
echo "           JOBS (test_pipeline_deploy.py) eintragen."
