#!/usr/bin/env bash
# Periodischer Abo-Zustell-Lauf (abo_lauf.py).
#
# WARUM ueberhaupt: Bis 2026-08-11 gab es diesen Lauf NICHT. Der Abo-Dienst
# konnte eine Vorschau rechnen, einen Rueckblick berechnen und eine
# Beispielmail verschicken - aber immer nur, wenn jemand im Browser darauf
# klickte. Ein Abo erfasste damit korrekt und meldete sich trotzdem nie von
# selbst. Fuer ein Fruehwarn-Werkzeug ist genau das der eine Zweck.
#
# WARUM EINMAL TAEGLICH und nicht stuendlich:
#   - Der Lauf ruft je Abo das Modell (abo_service.durchlauf -> _urteil).
#     Stuendlich waere das 24x die Kosten fuer Dokumente, die ohnehin nur
#     ein paar Mal am Tag neu erscheinen.
#   - Der Rhythmus steht am ABO (sofort/taeglich/woechentlich) und wird von
#     abo_zustellung.faellig geprueft. Ein taeglicher Lauf bedient alle drei;
#     'sofort' heisst in der Praxis 'am naechsten Morgen'.
#   - 6:30 Uhr liegt vor dem Redaktionsmorgen und vor dem Scraper (0 8-18),
#     der Lauf sieht also den Stand des Vortages vollstaendig.
#
# Pflicht-Env vor dem Aufruf (alle gitignored in .env.local):
#   export RESEND_API_KEY=...        # Mailversand
#   export OPENAI_API_KEY=...        # Urteil je Kandidat
#   export HC_PING_ABOS="https://healthchecks.example.org/ping/<uuid>"
#   export ANALYTICS_AUSSCHLUSS_EMAILS="flo@..,test@.."   # Eigen-Traffic (optional)
#
#   bash scripts/setup_abo_lauf_job.sh
#
# Idempotent: Re-Run aktualisiert Job + Scheduler.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"
APP_SA="ratsmonitor-app"
SCHED_SA="ratsmonitor-scheduler"
JOB="ratsmonitor-abo-lauf"
SCHEDULE="30 6 * * *"
TZ_NAME="Europe/Berlin"
SERVICE_URL="${ABO_SERVICE_URL:-https://ratsmonitor-abo-000000000000.europe-west3.run.app}"
SEARCH="${SEARCH_URL:-https://ratsmonitor-search-000000000000.europe-west3.run.app}"
WEB_URL="https://ratsmonitor.example.org"

APP_SA_EMAIL="${APP_SA}@${PROJECT}.iam.gserviceaccount.com"
SCHED_SA_EMAIL="${SCHED_SA}@${PROJECT}.iam.gserviceaccount.com"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

if [[ -z "${RESEND_API_KEY:-}" ]]; then
  echo "FEHLER: RESEND_API_KEY nicht gesetzt - ohne ihn verschickt der Lauf nichts und vermerkt (richtigerweise) auch nichts." >&2
  exit 1
fi
if [[ -z "${OPENAI_API_KEY:-}" ]]; then
  echo "FEHLER: OPENAI_API_KEY nicht gesetzt - ohne Urteil gibt es keine Treffer." >&2
  exit 1
fi

# ^|^-Delimiter: die Schluessel enthalten Sonderzeichen, Kommas wuerden splitten.
ENV_VARS="^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}"
ENV_VARS="${ENV_VARS}|ABO_STORE=gcs|ABO_BASE_URL=${SERVICE_URL}|SEARCH_URL=${SEARCH}"
# Zwei verschiedene Adressen, leicht zu verwechseln: ABO_BASE_URL zeigt auf den
# Abo-DIENST (er prueft die Abbestell-Links), RATSMONITOR_BASE_URL auf die
# Web-App, in die die Dokument-Links der Benachrichtigung fuehren.
ENV_VARS="${ENV_VARS}|RATSMONITOR_BASE_URL=${WEB_URL}"
ENV_VARS="${ENV_VARS}|RESEND_API_KEY=${RESEND_API_KEY}|OPENAI_API_KEY=${OPENAI_API_KEY}"
# Pflicht: ohne ABO_LLM faellt llm.resolve_backend auf die Claude-CLI zurueck,
# die es im Container nicht gibt. Dann scheitert jedes Urteil und kein
# Themen-Abo meldet je etwas (so geschehen bis 2026-09-25).
ENV_VARS="${ENV_VARS}|ABO_LLM=openai"
[[ -n "${OPENAI_API_KEY_BACKUP:-}" ]] && ENV_VARS="${ENV_VARS}|OPENAI_API_KEY_BACKUP=${OPENAI_API_KEY_BACKUP}"
# Klick-Links und Feedback-Knopf der Mail. Am Job seit 2026-08-24 von Hand
# gesetzt; hier mitgefuehrt, damit ein erneuter Lauf es nicht loescht.
[[ -n "${ANALYTICS_PSEUDONYM_SECRET:-}" ]] && ENV_VARS="${ENV_VARS}|ANALYTICS_PSEUDONYM_SECRET=${ANALYTICS_PSEUDONYM_SECRET}"
# Pflicht, nicht optional: Der Job SIGNIERT die Abbestell-Links, der Dienst
# PRUEFT sie. Steht der Schluessel nur auf einer Seite, fuehrt jeder
# Abbestell-Link aus einer echten Zustellmail ins Leere.
if [[ -z "${ABO_TOKEN_SECRET:-}" ]]; then
  echo "FEHLER: ABO_TOKEN_SECRET nicht gesetzt - die Abbestell-Links der Zustellmails waeren nicht pruefbar." >&2
  exit 1
fi
ENV_VARS="${ENV_VARS}|ABO_TOKEN_SECRET=${ABO_TOKEN_SECRET}"
[[ -n "${HC_PING_ABOS:-}" ]] && ENV_VARS="${ENV_VARS}|HC_PING_ABOS=${HC_PING_ABOS}"
# Wortmeldungen der Personen-Abos (abo_wortmeldung): Aufrufe je Lauf und
# Zeitbudget ab Laufbeginn. Optional, die Defaults stehen im Code (24 / 900 s);
# ABO_WORTMELDUNG_DECKEL=0 schaltet die Stufe ab (Suchausschnitt wie bisher).
[[ -n "${ABO_WORTMELDUNG_DECKEL:-}" ]] && ENV_VARS="${ENV_VARS}|ABO_WORTMELDUNG_DECKEL=${ABO_WORTMELDUNG_DECKEL}"
[[ -n "${ABO_WORTMELDUNG_BUDGET_S:-}" ]] && ENV_VARS="${ENV_VARS}|ABO_WORTMELDUNG_BUDGET_S=${ABO_WORTMELDUNG_BUDGET_S}"
# Inhaltsauszug der Themen-Abos (abo_inhalt), gleich gebremst. Defaults im
# Code (40 / 900 s); ABO_INHALT_DECKEL=0 schaltet die Stufe ab (Begruendung wie bisher).
[[ -n "${ABO_INHALT_DECKEL:-}" ]] && ENV_VARS="${ENV_VARS}|ABO_INHALT_DECKEL=${ABO_INHALT_DECKEL}"
[[ -n "${ABO_INHALT_BUDGET_S:-}" ]] && ENV_VARS="${ENV_VARS}|ABO_INHALT_BUDGET_S=${ABO_INHALT_BUDGET_S}"
# Eigen-Traffic (SPEC 5.5). Optional, und der Job verschickt so oder so: die
# Liste unterdrueckt KEINE Mail, sie haelt die eigenen nur aus dem
# Versand-Ereignis im Journal heraus - dem Nenner von "X Klicks auf Y
# versandte Mails", dessen Zaehler den Eigen-Traffic schon herausfiltert.
[[ -n "${ANALYTICS_AUSSCHLUSS_EMAILS:-}" ]] && ENV_VARS="${ENV_VARS}|ANALYTICS_AUSSCHLUSS_EMAILS=${ANALYTICS_AUSSCHLUSS_EMAILS}"

echo "==> Cloud Run Job bauen & deployen (abo_lauf.py)"
# 1800s: je Abo ein Volltext-Durchgang plus Modell-Urteile; der Bestand liegt
# im Speicher (2 GiB wie beim Dienst selbst).
gcloud run jobs deploy "$JOB" \
  --project "$PROJECT" --source "$ROOT" --region "$REGION" \
  --service-account "$APP_SA_EMAIL" \
  --command python --args "abo_lauf.py" \
  --memory 2Gi --cpu 1 --task-timeout 1800s --max-retries 0 \
  --set-env-vars "$ENV_VARS"

echo "==> Scheduler darf den Job triggern (run.invoker)"
gcloud run jobs add-iam-policy-binding "$JOB" --project "$PROJECT" --region "$REGION" \
  --member="serviceAccount:${SCHED_SA_EMAIL}" --role=roles/run.invoker >/dev/null

echo "==> Cloud Scheduler: taeglich 6:30 Berlin -> Run Jobs API"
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
echo "Deadman:   ratsmonitor - Abo-Zustellung (Grace 6h)"
echo
echo "MAX-RETRIES 0 ist Absicht: ein zweiter Anlauf verschickte die schon"
echo "zugestellten Dokumente NICHT erneut (Dedup steht am Abo), koennte aber"
echo "eine halb geschriebene Zustellung doppelt vermerken."
