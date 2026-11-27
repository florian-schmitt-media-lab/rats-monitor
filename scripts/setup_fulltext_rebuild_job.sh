#!/usr/bin/env bash
# Naechtlicher Volltext-Rebuild-Job: baut die FTS5-DB (data/fulltext-<hash>.db)
# einmal taeglich um 3 Uhr komplett neu + VACUUM (build_fulltext_db.py --rebuild).
#
# WARUM eigener Job statt im stuendlichen Scraper:
#   - Tagsueber haengt der Scraper-Job nur neue Docs an (append, schnell,
#     unauffaellig). Der volle Neubau defragmentiert die durch die stuendlichen
#     Inserts fragmentierte Datei und reconciled alles aus den Sidecars — das soll
#     nachts laufen, wenn niemand die Suche nutzt (3 Uhr, ausserhalb 8-18).
#   - Eigene Failure-Domain: ein fehlgeschlagener Rebuild darf weder den
#     alarm-kritischen Scraper-Deadman noch den OCR-Job beruehren. Die stuendlichen
#     Appends halten den Index derweil frisch und korrekt.
#
# Der Rebuild extrahiert NICHT massenhaft neu — er liest die bereits in GCS
# liegenden Text-Sidecars und extrahiert nur die wenigen noch fehlenden (gedeckelt
# per FULLTEXT_MAX_EXTRACT). Die Erst-Population bleibt ein einmaliger manueller
# Lauf: ./.venv/bin/python build_fulltext_db.py --rebuild --all
#
#   bash scripts/setup_fulltext_rebuild_job.sh
#
# Optional vorab die Deadman-Ping-URL exportieren, dann wird sie am Job gesetzt:
#   export HC_PING_FULLTEXT_REBUILD="https://hc-ping.com/<uuid>"
#   export HC_PING_BERATUNGSFOLGE="https://hc-ping.com/<uuid>"
#   export HC_PING_PLANZEITEN="https://hc-ping.com/<uuid>"   # Grace 4 Tage, s.u.
# (Checks in der eigenen healthchecks-Instanz anlegen,
#  --schedule "0 3 * * *" --tz Europe/Berlin --grace 21600.)
#
# Zwei Pings, weil der Job zwei Dinge tut, die unabhaengig sterben koennen: den
# Volltext-Rebuild und den Nachtrag von Terminen/Ergebnissen in der
# Beratungsfolge. Letzterer pingt NUR bei `beratungstermine.lauf_gesund` --
# sein typischer Defekt ist Status 200 mit null Zeilen, nicht ein Wurf
# (s. docs/alarme.md). Der dritte Ping gehoert dem Planzeiten-Nachtrag
# (sitzungszeiten.py) und ist bewusst grosszuegig (--grace 345600): der Pass
# holt jede ausgefallene Nacht beim naechsten gesunden Lauf vollstaendig nach.
#
# Storyalarm Stufe 1 (storyalarm.py, Pass nach dem DB-Upload): aus, solange
# STORYALARM_SLUGS leer ist. Einschalten, indem man vorab exportiert:
#   export STORYALARM_SLUGS="<slug1>;<slug2>"     # Slugs aus den CITIES-Registries, durch Semikolon getrennt
#   export HC_PING_STORYALARM="https://hc-ping.com/<uuid>"   # Check 0 3 * * *, Grace 6 h
# Bremsen mit Prod-Werten (ueberschreibbar, docs/storyalarm.md):
#   STORYALARM_MAX_ALTER_TAGE=120, STORYALARM_MAX_LAUFZEIT_SEC=600.
# Stufe 2 (Recherche-Agent, gpt-6-sol): aus, solange
# STORYALARM_RECHERCHE_MAX_PRO_LAUF 0 ist. Einschalten mit
#   export STORYALARM_RECHERCHE_MAX_PRO_LAUF=2 STORYALARM_BUDGET_USD_MONAT=40
# Die OpenAI-Keys kommen dann aus der Umgebung oder .env.local (wie setup_abo_service.sh).
# Der Pass schreibt nur in den privaten Bucket (FEEDBACK_GCS_BUCKET, Prefix
# storyalarm/); die bedingte IAM-Bindung dafuer legt setup_storyalarm_iam.sh an.
# ACHTUNG: --set-env-vars ersetzt ALLE Vars des Jobs. Wer den Pass eingeschaltet
# hat, muss STORYALARM_SLUGS und HC_PING_STORYALARM beim naechsten Lauf dieses
# Skripts wieder exportieren (am besten in .env.local festhalten), sonst ist er
# danach still aus.
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"   # privat: storyalarm/ (Journal der Stufe 1)
APP_SA="ratsmonitor-app"            # Runtime-Identitaet (Storage R/W via ADC)
SCHED_SA="ratsmonitor-scheduler"    # darf den Job triggern
JOB="ratsmonitor-fulltext-rebuild"
SCHEDULE="0 3 * * *"                     # taeglich 3 Uhr (Europe/Berlin)
TZ_NAME="Europe/Berlin"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Env-Vars: Deadman-Ping nur setzen, wenn exportiert (sonst pingt der Job nicht).
ENV_VARS="GCS_BUCKET=${BUCKET},GCP_PROJECT=${PROJECT}"
if [[ -n "${HC_PING_FULLTEXT_REBUILD:-}" ]]; then
  ENV_VARS="${ENV_VARS},HC_PING_FULLTEXT_REBUILD=${HC_PING_FULLTEXT_REBUILD}"
fi
if [[ -n "${HC_PING_BERATUNGSFOLGE:-}" ]]; then
  ENV_VARS="${ENV_VARS},HC_PING_BERATUNGSFOLGE=${HC_PING_BERATUNGSFOLGE}"
fi
if [[ -n "${HC_PING_PLANZEITEN:-}" ]]; then
  ENV_VARS="${ENV_VARS},HC_PING_PLANZEITEN=${HC_PING_PLANZEITEN}"
fi
# Storyalarm: Slugs leer = Pass aus (Code-Default). Semikolon statt Komma, weil
# --set-env-vars am Komma trennt.
ENV_VARS="${ENV_VARS},FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
ENV_VARS="${ENV_VARS},STORYALARM_SLUGS=${STORYALARM_SLUGS:-}"
ENV_VARS="${ENV_VARS},STORYALARM_MAX_ALTER_TAGE=${STORYALARM_MAX_ALTER_TAGE:-120}"
ENV_VARS="${ENV_VARS},STORYALARM_MAX_LAUFZEIT_SEC=${STORYALARM_MAX_LAUFZEIT_SEC:-600}"
if [[ -n "${HC_PING_STORYALARM:-}" ]]; then
  ENV_VARS="${ENV_VARS},HC_PING_STORYALARM=${HC_PING_STORYALARM}"
fi
ENV_VARS="${ENV_VARS},STORYALARM_RECHERCHE_MAX_PRO_LAUF=${STORYALARM_RECHERCHE_MAX_PRO_LAUF:-0}"
ENV_VARS="${ENV_VARS},STORYALARM_BUDGET_USD_MONAT=${STORYALARM_BUDGET_USD_MONAT:-0}"
ENV_VARS="${ENV_VARS},STORYALARM_RECHERCHE_MAX_INPUT_TOKENS=${STORYALARM_RECHERCHE_MAX_INPUT_TOKENS:-250000}"
if [[ "${STORYALARM_RECHERCHE_MAX_PRO_LAUF:-0}" != "0" ]]; then
  lies_env() {   # wie setup_abo_service.sh
    local name="$1" wert
    wert="$(grep -E "^${name}=" "${ROOT}/.env.local" 2>/dev/null | head -1 | cut -d= -f2- || true)"
    wert="${wert%\'}"; wert="${wert#\'}"
    wert="${wert%\"}"; wert="${wert#\"}"
    printf '%s' "$wert"
  }
  OPENAI_API_KEY="${OPENAI_API_KEY:-$(lies_env OPENAI_API_KEY)}"
  OPENAI_API_KEY_BACKUP="${OPENAI_API_KEY_BACKUP:-$(lies_env OPENAI_API_KEY_BACKUP)}"
  if [[ -z "$OPENAI_API_KEY" ]]; then
    echo "FEHLER: Stufe 2 an, aber OPENAI_API_KEY fehlt (Umgebung oder .env.local)." >&2
    exit 1
  fi
  ENV_VARS="${ENV_VARS},OPENAI_API_KEY=${OPENAI_API_KEY},OPENAI_API_KEY_BACKUP=${OPENAI_API_KEY_BACKUP}"
fi

echo "==> Cloud Run Job bauen & deployen (build_fulltext_db.py --rebuild)"
# 4Gi/3600s: der Voll-Rebuild + VACUUM haelt den ganzen Korpus + Temp-DB im tmpfs-RAM.
# 2Gi/1800s trugen einen Korpus von rund 30.000 Dokumenten (512 MB DB); ein
# Archiv-Backfill hebt ihn deutlich, und ein ungedeckelter Lauf lief dann in sein
# Timeout, wurde gekillt und pingte nicht, und der Deadman alarmierte jede Nacht.
# 8Gi: mit jeder neuen Kommunenwelle wächst der Korpus weiter, und ein Rebuild mit
# vielen frischen Extraktionen starb mit 4Gi an Signal 9 (Speicher), mitten in der
# Extraktion oder beim DB-Aufbau. Abgerechnet wird die Laufzeit, nicht das Limit.

gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --source "$ROOT" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "build_fulltext_db.py,--rebuild" \
  --memory 8Gi --cpu 2 --task-timeout 3600s --max-retries 1 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: taeglich 3 Uhr Berlin -> Run Jobs API"
RUN_URI="https://${REGION}-run.googleapis.com/apis/run.googleapis.com/v1/namespaces/${PROJECT}/jobs/${JOB}:run"
gcloud scheduler jobs create http "${JOB}-nightly" \
  --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
  --uri "$RUN_URI" --http-method POST \
  --oauth-service-account-email "$SCHED_SA_EMAIL" \
  || gcloud scheduler jobs update http "${JOB}-nightly" \
       --project "$PROJECT" --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST \
       --oauth-service-account-email "$SCHED_SA_EMAIL"

echo
echo "=== FERTIG ==="
echo "Job:       ${JOB} (${REGION})  ->  manuell: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-nightly  (${SCHEDULE} ${TZ_NAME})"
echo
echo "Erst-Population (einmalig, lokal, extrahiert ALLE PDFs):"
echo "  ./.venv/bin/python build_fulltext_db.py --rebuild --all"
