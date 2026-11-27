#!/usr/bin/env bash
# Täglicher Kalttest der Live-Seite (kalttest.py, Budgets in frontend/perf-budgets.json).
#
# WARUM 5:30 UHR: um diese Zeit hat seit Stunden niemand die Seite benutzt.
# Die Vercel-Funktionen und der Such-Dienst (min-instances=0) sind kalt, also
# misst der Lauf den Weg, den der erste Redakteur des Tages geht. Später am
# Morgen wären die Instanzen von echten Nutzern schon warm.
#
# WARUM --max-retries 0: ein zweiter Versuch träfe warme Instanzen und meldete
# den kalten Ausreißer als grün. Genau den soll der Test finden. Ein
# ausgefallener Lauf ist einen Tag später wieder dran.
#
# WARUM DAS CI-IMAGE: kalttest.py und perf-budgets.json liegen im gemeinsamen
# Pipeline-Image (Dockerfile). Dieses Skript baut nichts, es setzt nur Env,
# Command, Timeout und Service-Account; den Image-Zeiger zieht danach
# .github/workflows/pipeline-deploy.yml bei jedem Push nach.
#
# Env (optional):
#   HC_PING_KALTTEST=...   # ohne: der Wert, der schon am Job steht
#   SEARCH_URL=...         # ohne: der Such-Dienst unten
# USER_SESSION_SECRET kommt aus frontend/.env.local über session_secret_sync.sh
# in den Secret Manager, nie über die Shell.
#
#   bash scripts/setup_kalttest_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail
cd "$(dirname "$0")/.."

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
IMAGE="europe-west3-docker.pkg.dev/${PROJECT}/cloud-run-source-deploy/ratsmonitor-pipeline:latest"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-kalttest"
SCHEDULE="30 5 * * *"
TZ_NAME="Europe/Berlin"
SEARCH_URL="${SEARCH_URL:-https://ratsmonitor-search-000000000000.europe-west3.run.app}"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"

SECRET_NAME="user-session-secret"

# Ohne Secret kein Cookie: jede Seite antwortete mit der Umleitung auf
# /anmelden, der Lauf wäre jeden Morgen „nicht messbar".
echo "==> Secret ${SECRET_NAME} (Secret Manager)"
bash scripts/session_secret_sync.sh

# --set-env-vars ersetzt ALLE Env des Jobs: ohne HC_PING_KALTTEST in der Shell
# den Wert übernehmen, der schon dran steht, statt den Deadman abzuklemmen.
if [[ -z "${HC_PING_KALTTEST:-}" ]]; then
  HC_PING_KALTTEST="$(gcloud run jobs describe "$JOB" --project "$PROJECT" --region "$REGION" \
    --format=json 2>/dev/null | python3 -c 'import json,sys
try:
    env = json.load(sys.stdin)["spec"]["template"]["spec"]["template"]["spec"]["containers"][0].get("env", [])
    print(next((e["value"] for e in env if e["name"] == "HC_PING_KALTTEST"), ""))
except Exception:
    print("")')"
fi
# Ohne Ping misst der Job, aber niemand erfährt davon: harter Abbruch statt
# Warnung, sonst stünde danach still ein Job ohne Deadman da.
if [[ -z "${HC_PING_KALTTEST:-}" ]]; then
  echo "FEHLER: HC_PING_KALTTEST weder in der Shell noch am bestehenden Job (docs/infra.md nennt den Check)." >&2
  exit 1
fi

ENV_VARS="^|^SEARCH_URL=${SEARCH_URL}"
[[ -n "${HC_PING_KALTTEST:-}" ]] && ENV_VARS="${ENV_VARS}|HC_PING_KALTTEST=${HC_PING_KALTTEST}"

echo "==> Cloud Run Job anlegen/aktualisieren (kalttest.py)"
# 512 MiB: der größte Brocken ist explorer-aktuell.json (~9 MB JSON) für die
# Stichprobe. 900 s: ein Lauf dauert unter einer Minute, aber hängt alles bis
# zum HTTP-Timeout (3 Indexe + Vorlage + 5 Seiten à 60 s, Warmup + Suche à
# 120 s = 780 s), muss main() noch den /fail-Ping mit Grund absetzen können.
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --region "$REGION" \
  --image "$IMAGE" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "kalttest.py" \
  --memory 512Mi --cpu 1 --task-timeout 900s --max-retries 0 \
  --set-env-vars "$ENV_VARS" \
  --set-secrets "USER_SESSION_SECRET=${SECRET_NAME}:latest"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

# Retry wie an allen Schedulern des Projekts (docs/infra.md, 2026-09-16): ohne
# retryCount kostet ein 503 des Run-Admin-API den Lauf lautlos.
echo "==> Cloud Scheduler: täglich 5:30 Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-daily" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  --max-retry-attempts=3 --min-backoff=10s --max-backoff=120s \
  || gcloud scheduler jobs update http "${JOB}-daily" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST \
       --oauth-service-account-email "$SCHED_SA_EMAIL" \
       --max-retry-attempts=3 --min-backoff=10s --max-backoff=120s

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "           (ein Hand-Lauf mitten am Tag misst warme Instanzen, nicht den Kaltstart)"
echo "Scheduler: ${JOB}-daily  (${SCHEDULE} ${TZ_NAME})"
echo "Deadman:   ratsmonitor - Kalttest (Schedule ${SCHEDULE} ${TZ_NAME}); der Job"
echo "           pingt /fail bei Budget-Verletzung und bei 'nicht messbar' (dann Exit 1)."
echo
echo "Der Job steht in BEIDEN Schleifen von .github/workflows/pipeline-deploy.yml."
echo "Dieses Skript muss laufen, BEVOR der Workflow das erste Mal mit ihm läuft:"
echo "sonst scheitert 'gcloud run jobs update' am fehlenden Job."
