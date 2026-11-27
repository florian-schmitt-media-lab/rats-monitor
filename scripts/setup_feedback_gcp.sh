#!/usr/bin/env bash
# Einmaliges GCP-Setup fuer den Feedback-Store der Web-App (frontend/).
#
# Legt einen PRIVATEN Bucket (getrennt vom public-read Daten-Bucket) und einen
# DEDIZIERTEN Service-Account mit least-privilege an: objectAdmin NUR auf dem
# Feedback-Bucket (Bucket-Level-Binding, kein Projekt-Recht). So kann die
# oeffentliche Web-App Feedback lesen/schreiben/loeschen, ohne Zugriff auf den
# Haupt-Daten-Bucket zu bekommen. Der SA-Key landet base64-kodiert als
# FEEDBACK_GCP_SA_KEY in frontend/.env.local (gitignored) und muss zusaetzlich
# als Vercel-Env-Var (production + preview) gesetzt werden.
#
#   bash scripts/setup_feedback_gcp.sh
#
# Idempotent gehalten (Re-Run ueberspringt vorhandene Ressourcen, wo moeglich).
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"          # dediziertes, isoliertes Projekt (hat Billing)
REGION="${GCP_REGION:-europe-west3}"                        # Frankfurt
BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"            # PRIVAT (kein allUsers!)
FB_SA="ratsmonitor-feedback"             # dedizierte Frontend-Identitaet (SA-Name ohne Projekt-Suffix)
FB_SA_EMAIL="${FB_SA}@${PROJECT}.iam.gserviceaccount.com"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
ENV_FILE="$ROOT/frontend/.env.local"

echo "==> Projekt setzen"
gcloud config set project "$PROJECT"

echo "==> Privaten Bucket anlegen (uniform access, KEIN public-read)"
gcloud storage buckets create "gs://${BUCKET}" \
  --project="$PROJECT" --location="$REGION" \
  --uniform-bucket-level-access \
  --public-access-prevention \
  || echo "   (Bucket existiert bereits)"

echo "==> Dedizierter Feedback-Service-Account (least privilege)"
gcloud iam service-accounts create "$FB_SA" \
  --project="$PROJECT" \
  --display-name="Ratsmonitor Feedback (frontend R/W/D)" \
  || echo "   (SA existiert bereits)"

echo "==> objectAdmin NUR auf dem Feedback-Bucket (Bucket-Level-Binding)"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member="serviceAccount:${FB_SA_EMAIL}" --role=roles/storage.objectAdmin

echo "==> Aufbewahrung: Abzuege der Abo-Mails (abos/mails/) nach 180 Tagen loeschen"
# Der Feedback-Knopf jeder Abo-Mail verweist auf ihren Abzug (mail_archiv.py).
# Ein halbes Jahr deckt jede Rueckmeldung zu einer Mail; danach ist er nur
# noch Adresse plus Inhalt ohne Zweck. Setzt die GANZE Lifecycle-Konfiguration:
# eine weitere Regel gehoert in diese Datei, nicht von Hand an den Bucket.
LIFECYCLE="$(mktemp)"
cat > "$LIFECYCLE" <<'JSON'
{"rule": [{"action": {"type": "Delete"},
           "condition": {"age": 180, "matchesPrefix": ["abos/mails/"]}}]}
JSON
gcloud storage buckets update "gs://${BUCKET}" --lifecycle-file="$LIFECYCLE"
rm -f "$LIFECYCLE"

echo "==> SA-Key erzeugen -> frontend/.env.local (FEEDBACK_GCP_SA_KEY, base64)"
KEY_FILE="$(mktemp)"
gcloud iam service-accounts keys create "$KEY_FILE" --iam-account="$FB_SA_EMAIL" --project="$PROJECT"
SA_KEY_B64="$(base64 -i "$KEY_FILE" | tr -d '\n')"
rm -f "$KEY_FILE"

# Env-Zeilen in frontend/.env.local setzen/ersetzen.
set_env() {  # key value
  local key="$1" val="$2"
  if grep -q "^${key}=" "$ENV_FILE" 2>/dev/null; then
    tmp="$(mktemp)"; grep -v "^${key}=" "$ENV_FILE" > "$tmp"; mv "$tmp" "$ENV_FILE"
  fi
  printf '%s=%s\n' "$key" "$val" >> "$ENV_FILE"
}
set_env FEEDBACK_GCS_BUCKET "$BUCKET"
set_env GCP_PROJECT "$PROJECT"
set_env FEEDBACK_GCP_SA_KEY "$SA_KEY_B64"
echo "   FEEDBACK_GCS_BUCKET, GCP_PROJECT, FEEDBACK_GCP_SA_KEY in frontend/.env.local gesetzt."

echo
echo "==> FERTIG. Naechste Schritte (manuell):"
echo "    - Dieselben drei Env-Vars in Vercel (production + preview) setzen."
echo "    - AUTH_PASSWORD setzen (.env.local + Vercel)."
