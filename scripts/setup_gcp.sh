#!/usr/bin/env bash
# Einmaliges GCP-Setup fuer den Ratsmonitor (nach Billing-Unblock auszufuehren).
# Legt Bucket, Service-Accounts, IAM, Cloud Run Job und Cloud Scheduler an.
# Idempotent gehalten (Re-Run ueberspringt vorhandene Ressourcen, wo moeglich).
#
#   bash scripts/setup_gcp.sh
#
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"   # dediziertes, isoliertes Projekt (hat Billing)
REGION="${GCP_REGION:-europe-west3}"            # Frankfurt
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
APP_SA="ratsmonitor-app"     # Storage R/W: lokale Tools + Cloud-Run-Job-Identitaet
SCHED_SA="ratsmonitor-scheduler"  # darf den Job triggern
JOB="ratsmonitor-incremental"
SCHEDULE="0 8-18 * * *"          # stuendlich 8-18 Uhr (Europe/Berlin)
TZ_NAME="Europe/Berlin"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"

echo "==> Projekt setzen"
gcloud config set project "$PROJECT"

echo "==> APIs aktivieren"
gcloud services enable \
  storage.googleapis.com \
  run.googleapis.com \
  cloudscheduler.googleapis.com \
  cloudbuild.googleapis.com \
  artifactregistry.googleapis.com

echo "==> Bucket anlegen (uniform access)"
gcloud storage buckets create "gs://${BUCKET}" \
  --project="$PROJECT" --location="$REGION" \
  --uniform-bucket-level-access \
  || echo "   (Bucket existiert bereits)"

echo "==> Bucket public-read (allUsers:objectViewer) — oeffentliche PDFs + JSON-Index"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member=allUsers --role=roles/storage.objectViewer

echo "==> CORS setzen (cors.json) — Pflicht fuer den pdf.js-Inline-Viewer im Frontend"
# Ohne CORS laedt der direkte PDF-Link zwar, aber der eingebettete pdf.js-Viewer
# (fetch mit Range-Requests) wird vom Browser geblockt -> "PDF konnte nicht geladen".
gcloud storage buckets update "gs://${BUCKET}" --cors-file="${ROOT}/pipeline/cors.json"

echo "==> App-Service-Account (Storage R/W)"
gcloud iam service-accounts create "$APP_SA" \
  --display-name="Ratsmonitor App (Storage R/W)" \
  || echo "   (SA existiert bereits)"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member="serviceAccount:${APP_SA_EMAIL}" --role=roles/storage.objectAdmin

echo "==> Lokalen SA-Key erzeugen -> .env.local (GCP_SA_KEY, base64)"
KEY_FILE="$(mktemp)"
gcloud iam service-accounts keys create "$KEY_FILE" --iam-account="$APP_SA_EMAIL"
SA_KEY_B64="$(base64 -i "$KEY_FILE" | tr -d '\n')"
rm -f "$KEY_FILE"
# GCP_SA_KEY-Zeile in .env.local ersetzen.
if grep -q '^GCP_SA_KEY=' "$ROOT/.env.local"; then
  tmp="$(mktemp)"; grep -v '^GCP_SA_KEY=' "$ROOT/.env.local" > "$tmp"; mv "$tmp" "$ROOT/.env.local"
fi
printf 'GCP_SA_KEY=%s\n' "$SA_KEY_B64" >> "$ROOT/.env.local"
echo "   GCP_SA_KEY in .env.local gesetzt."

echo "==> Cloud Run Job bauen & deployen (Build from source via Dockerfile)"
# 2Gi: der stündliche Lauf zieht am Ende die aktuelle FTS5-DB in den tmpfs-RAM
# (build_fulltext_db.run append) — der wächst mit dem Korpus. 1Gi reichte bis zu
# einer DB von 512 MB; ein Archiv-Backfill hebt sie
# schnell um ein paar hundert MB, deshalb 2Gi. 512Mi wäre schon vorher knapp gewesen.
#
# SUMMARY_MAX_ALTER_TAGE=500: das Archiv bekommt keine Kurzzusammenfassungen
# (Florians Entscheidung, ~8 EUR). Zwilling der OCR-Bremse und aus demselben
# Grund dauerhaft am Job: `build_summaries.pending` reiht FEHLENDE
# Zusammenfassungen vorrangig, dieser Lauf macht 25 pro Durchgang — ohne die
# Bremse zöge er die ~1.900 Alt-Vorlagen über drei Tage still nach.
# Der Kommentar steht VOR dem Kommando: ein `#` zwischen zwei per `\` fort-
# gesetzten Zeilen beendet das Kommando, und `--set-env-vars` liefe danach als
# eigener Befehl ins Leere (mit `set -e` bricht das Skript ab).
#
# SITZUNGS_SUMMARY_FENSTER_TAGE=90: die Sitzungsvorschau aus der Einladung
# (build_sitzungs_summaries.py) laeuft rollierend ueber die letzten 90 Tage plus
# alle kuenftigen Termine — Florians Vorgabe "erst einmal die letzten drei
# Monate, dann fortlaufend, aber nicht das ganze Archiv". Der Code-Default ist 0
# und heisst dort PASS AUS (nicht "alles", anders als bei SUMMARY_MAX_ALTER_TAGE):
# ein vergessenes Env waere sonst ein stiller Erstlauf ueber alle 1.319
# Einladungen. Ohne diese Zeile schaltet ein Skript-Lauf den Pass still ab.
# RETRY_MAX_RUNTIME_SEC und LAUFZEIT_BUDGET_SEC muessen hier mitstehen, aus dem
# gleichen Grund wie die Zeile darueber: beide haben Code-Defaults, die NICHT der
# Betriebsstand sind. RETRY_MAX_RUNTIME_SEC faellt im Code auf 600 zurueck, und
# das ist seit dem Kommunen-Ausbau immer schon gerissen, wenn der Retry-Pass
# drankommt -- der Fehlalarm-Schutz fuer den 18-Uhr-Lauf waere nach einem
# Skript-Lauf also still wieder tot. LAUFZEIT_BUDGET_SEC hat gar keinen Default:
# ohne die Var wacht der Laufzeit-Waechter nicht. Beide Werte gehoeren zum
# --task-timeout darueber; wer den aendert, zieht sie mit.
# `--command python` steht ausdrücklich da: das Dockerfile hat nur CMD, und
# die Gruppen-Scheduler ersetzen die Args (`scrape_incremental.py --gruppe a`).
# Ohne festen Command wären die Args das ganze Kommando. Die Default-Args
# tragen bewusst keine Auswahl: ein `execute` ohne `--args` bricht ab, statt
# neben den Gruppen alle Kommunen ein zweites Mal seriell zu holen.
gcloud run jobs deploy "$JOB" \
  --source "$ROOT" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --memory 2Gi --cpu 1 --task-timeout 3000s --max-retries 1 \
  --command python --args scrape_incremental.py \
  --set-env-vars "GCS_BUCKET=${BUCKET},GCP_PROJECT=${PROJECT},LOOKBACK_DAYS=30,FORWARD_DAYS=30,WORKERS=6,SUMMARY_MAX_ALTER_TAGE=500,SITZUNGS_SUMMARY_FENSTER_TAGE=90,RETRY_MAX_RUNTIME_SEC=1800,LAUFZEIT_BUDGET_SEC=3000"

echo "==> Scheduler-Service-Account (darf den Job triggern)"
gcloud iam service-accounts create "$SCHED_SA" \
  --display-name="Ratsmonitor Scheduler" \
  || echo "   (SA existiert bereits)"
gcloud run jobs add-iam-policy-binding "$JOB" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker
# Die Gruppen starten den Job MIT Args-Override; run.invoker trägt
# run.jobs.runWithOverrides nicht. Ohne diese Rolle antwortet die Run-API dem
# Scheduler mit 403, und es entsteht keine Execution (also auch kein Job-Log).
gcloud run jobs add-iam-policy-binding "$JOB" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.jobsExecutorWithOverrides

# Seit 2026-09-23 parallele Gruppen statt eines seriellen Laufs (seriell
# 2.895 von 3.000 s), seit 2026-10-01 vier (ALLRIS net als eigene Gruppe d). Die Gruppen stehen als EINE Tabelle in
# scrape_incremental.GRUPPEN; eine neue Kommune fällt über ihre Familie von
# selbst hinein. Die v2-URI, weil nur sie `overrides` kennt.
#
# Eingeplant werden nur Gruppen mit Kommunen: b (regisafe) und d (ALLRIS net)
# sind leer, seit ihre Portale wegen der robots.txt aus den Registries
# entfernt wurden (docs/robots-befund.md). Ein Lauf ohne Kommune täte nichts
# außer den Leerlauf-Wächter zu wecken. Bekommt eine Familie wieder Kommunen,
# kommt ihre Gruppe hier zurück in GRUPPEN_AKTIV; prüfen mit
#   python3 -c "import scrape_incremental as S; print({g: len(S.gruppen_slugs(g)) for g in S.GRUPPEN})"
GRUPPEN_AKTIV="a c"
GRUPPEN_LEER="b d"
echo "==> Cloud Scheduler: stündlich 8-18 Uhr Berlin, je Gruppe ein Eintrag"
RUN_URI="https://run.googleapis.com/v2/projects/${PROJECT}/locations/${REGION}/jobs/${JOB}:run"
for G in $GRUPPEN_AKTIV; do
  BODY="{\"overrides\":{\"containerOverrides\":[{\"args\":[\"scrape_incremental.py\",\"--gruppe\",\"${G}\"]}]}}"
  gcloud scheduler jobs create http "${JOB}-hourly-${G}" \
    --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
    --uri "$RUN_URI" --http-method POST --headers Content-Type=application/json \
    --message-body "$BODY" --oauth-service-account-email "$SCHED_SA_EMAIL" \
    --max-retry-attempts 3 --min-backoff 10s --max-backoff 120s \
  || gcloud scheduler jobs update http "${JOB}-hourly-${G}" \
       --location "$REGION" --schedule "$SCHEDULE" --time-zone "$TZ_NAME" \
       --uri "$RUN_URI" --http-method POST --update-headers Content-Type=application/json \
       --message-body "$BODY" --oauth-service-account-email "$SCHED_SA_EMAIL" \
       --max-retry-attempts 3 --min-backoff 10s --max-backoff 120s
done
# Scheduler leerer Gruppen aus früheren Läufen dieses Skripts abräumen.
for G in $GRUPPEN_LEER; do
  gcloud scheduler jobs delete "${JOB}-hourly-${G}" --location "$REGION" --quiet \
    || echo "   (Scheduler ${JOB}-hourly-${G} existiert nicht)"
done
# Der alte Einzel-Eintrag darf nicht neben den Gruppen weiterlaufen (sonst
# läuft jede Kommune doppelt).
gcloud scheduler jobs delete "${JOB}-hourly" --location "$REGION" --quiet \
  || echo "   (alter Scheduler ${JOB}-hourly existiert nicht mehr)"

echo
echo "=== FERTIG ==="
echo "Bucket:    gs://${BUCKET}  (public-read)"
echo "Job:       ${JOB} (${REGION})  ->  manuell testen: gcloud run jobs execute ${JOB} --region ${REGION}"
echo "Scheduler: ${JOB}-hourly-{${GRUPPEN_AKTIV// /,}}  (${SCHEDULE} ${TZ_NAME}, je eine Gruppe)"
echo "Naechster Schritt: bash scripts/migrate_s3_to_gcs.sh   (Daten von S3 nach GCS)"
