#!/usr/bin/env bash
# Einmaliges GCP-Setup fuer die Zusammenfassungs-Regenerierung der Web-App
# (frontend/, "Erneut erstellen"-Button).
#
# Legt einen DEDIZIERTEN Service-Account mit least-privilege an: objectAdmin
# NUR auf dem public-read Daten-Bucket (Bucket-Level-Binding, kein
# Projekt-Recht). So kann die Web-App data/summaries.json ueberschreiben, ohne
# den maechtigen Pipeline-SA-Key (ratsmonitor-app) auf Vercel zu legen und
# ohne Zugriff auf den privaten Feedback-Bucket. Der SA-Key landet
# base64-kodiert als SUMMARIES_GCP_SA_KEY in frontend/.env.local (gitignored)
# und muss zusaetzlich als Vercel-Env-Var gesetzt werden.
#
#   bash scripts/setup_summaries_gcp.sh
#
# Idempotent gehalten (Re-Run ueberspringt vorhandene Ressourcen, wo moeglich;
# erzeugt aber jedes Mal einen NEUEN SA-Key).
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"          # dediziertes, isoliertes Projekt (hat Billing)
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"      # public-read Daten-Bucket
SUM_SA="ratsmonitor-summaries"        # dedizierte Frontend-Schreib-Identitaet
SUM_SA_EMAIL="${SUM_SA}@${PROJECT}.iam.gserviceaccount.com"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/frontend/.env.local"

echo "==> Projekt setzen"
gcloud config set project "$PROJECT"

echo "==> Dedizierter Summaries-Service-Account (least privilege)"
gcloud iam service-accounts create "$SUM_SA" \
  --project="$PROJECT" \
  --display-name="Ratsmonitor Summaries-Regenerierung (frontend W)" \
  || echo "   (SA existiert bereits)"

echo "==> objectAdmin NUR auf dem Daten-Bucket (Bucket-Level-Binding)"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member="serviceAccount:${SUM_SA_EMAIL}" --role=roles/storage.objectAdmin

echo "==> SA-Key erzeugen -> frontend/.env.local (SUMMARIES_GCP_SA_KEY, base64)"
KEY_FILE="$(mktemp)"
gcloud iam service-accounts keys create "$KEY_FILE" --iam-account="$SUM_SA_EMAIL" --project="$PROJECT"
SA_KEY_B64="$(base64 -i "$KEY_FILE" | tr -d '\n')"
rm -f "$KEY_FILE"

# Env-Zeile in frontend/.env.local setzen/ersetzen.
set_env() {  # key value
  local key="$1" val="$2"
  if grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
    tmp="$(mktemp)"; grep -v "^${key}=" "$ENV_FILE" > "$tmp"; mv "$tmp" "$ENV_FILE"
  fi
  printf '%s=%s\n' "$key" "$val" >> "$ENV_FILE"
}
set_env SUMMARIES_GCP_SA_KEY "$SA_KEY_B64"
echo "   SUMMARIES_GCP_SA_KEY in frontend/.env.local gesetzt."

echo
echo "==> FERTIG. Naechste Schritte (manuell):"
echo "    - SUMMARIES_GCP_SA_KEY + OPENAI_API_KEY in Vercel setzen."
echo "    - Prompt-Artefakt publizieren: ./.venv/bin/python build_summaries.py --publish-prompt"
