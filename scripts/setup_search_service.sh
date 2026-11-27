#!/usr/bin/env bash
# Legt den Volltext-Such-Service als scale-to-zero Cloud Run SERVICE an
# (getrennt von den Cloud Run JOBS). Haelt die FTS5-DB im RAM und beantwortet
# GET /search?q=… server-seitig (~0,2 s warm) statt des bisherigen
# clientseitigen sql.js-httpvfs (35-51 s Kaltstart).
#
# Teilt sich das Image mit den Jobs (dasselbe Dockerfile/requirements.txt);
# der Service ueberschreibt nur das Startkommando auf gunicorn.
#
# Idempotent: `gcloud run deploy` legt an oder aktualisiert.
#
# ACHTUNG `--set-env-vars` ERSETZT die komplette Env-Liste des Dienstes. Alles,
# was der Service braucht, muss deshalb hier stehen — auch was einmal von Hand
# gesetzt wurde. Fehlt ANALYTICS_PSEUDONYM_SECRET, verwirft der Dienst jede
# Such-Kennung — und da er seit dem Analytics-Umbau OHNE gültige Kennung gar
# nichts mehr ins Journal schreibt (maschinelle Suchen des Abo-Dienstes laufen
# über denselben Endpunkt), zählt dann keine einzige Suche mehr. Dieselbe Falle
# wie beim Abo-Dienst mit ABO_AUTH_SECRET, s. setup_abo_service.sh.
#
# Der ^|^-Delimiter steht, weil ein Secret ein Komma enthalten darf.
#
# gen2 statt des Default-gen1 (gVisor), gemessen 2026-09-24 mit der 980-MiB-DB,
# identischer Code, kalte Instanz per COLDBUST: DB-Download gen2 13,3 s / 13,3 s,
# gen1 14,6–20,2 s (Warmup gesamt gen2 14,8–15,3 s, gen1 17,2–22,9 s). Gleicher
# Preis. Der Rest der Kaltstart-Zeit ist die Netz-Decke GCS→Cloud Run von
# ~60–70 MiB/s je Instanz, die weder mehr vCPU noch paralleler Download hebt
# (s. DOWNLOAD_WORKERS in search_service.py).
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
SERVICE="ratsmonitor-search"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"   # PRIVAT: hier liegt das Journal
# Laufzeit-Identitaet: derselbe App-SA wie die Jobs (hat storage.objectAdmin auf
# dem öffentlichen Daten-Bucket; auf dem PRIVATEN Feedback-Bucket braucht er
# die bedingte Schreib-Bindung auf `analytics/` — die setzt der Analytics-Job,
# nicht dieses Skript, s. SPEC §13.4).
SA="ratsmonitor-app@${PROJECT}.iam.gserviceaccount.com"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Secret aus .env.local lesen (NIE ins Skript schreiben). Quotes müssen weg,
# sonst signiert der Dienst mit Anführungszeichen und verwirft jede Kennung,
# die die Web-App ausgestellt hat.
lies_env() {
  local name="$1" wert
  wert="$(grep -E "^${name}=" "${ROOT}/.env.local" | head -1 | cut -d= -f2- || true)"
  wert="${wert%\'}"; wert="${wert#\'}"
  wert="${wert%\"}"; wert="${wert#\"}"
  printf '%s' "$wert"
}

ANALYTICS_PSEUDONYM_SECRET="${ANALYTICS_PSEUDONYM_SECRET:-$(lies_env ANALYTICS_PSEUDONYM_SECRET)}"
if [[ -z "$ANALYTICS_PSEUDONYM_SECRET" ]]; then
  echo "FEHLER: ANALYTICS_PSEUDONYM_SECRET weder in der Umgebung noch in .env.local." >&2
  echo "        Ohne das Secret gilt KEINE Such-Kennung, und ohne Kennung" >&2
  echo "        wird gar nicht gezählt: die Nutzungs-Statistik sähe dann so" >&2
  echo "        aus, als benutze niemand die Volltextsuche. Es muss DERSELBE" >&2
  echo "        Wert sein wie in Vercel und am Abo-Zustell-Job." >&2
  exit 1
fi

gcloud run deploy "$SERVICE" \
  --source "$ROOT" \
  --project "$PROJECT" \
  --region "$REGION" \
  --service-account "$SA" \
  --command gunicorn \
  --args="--bind=:8080,--workers=1,--threads=8,--timeout=120,search_service:app" \
  --min-instances 0 \
  --max-instances 4 \
  --concurrency 8 \
  --memory 4Gi \
  --cpu 1 \
  --execution-environment gen2 \
  --timeout 120 \
  --allow-unauthenticated \
  --set-env-vars "^|^GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}|ANALYTICS_PSEUDONYM_SECRET=${ANALYTICS_PSEUDONYM_SECRET}"

echo
echo "Service-URL:"
gcloud run services describe "$SERVICE" --project "$PROJECT" --region "$REGION" \
  --format="value(status.url)"
