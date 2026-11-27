#!/usr/bin/env bash
# Themen-Abo als Cloud Run SERVICE (`ratsmonitor-abo`) — Grundlage der
# Closed-Beta-Seite https://ratsmonitor.example.org/themen-monitoring.
#
# Wie beim Such-Service: KEIN eigenes Dockerfile, sondern `--source .` mit dem
# gemeinsamen Image der Jobs; ueberschrieben wird nur das Startkommando auf
# gunicorn (`abo_service:app`).
#
# Die Groessen sind nicht generisch, sondern folgen dem Verhalten des Dienstes:
#   --timeout 300 / gunicorn --timeout 300  Eine Vorschau ruft das Modell fuer bis
#       zu 20 Dokumente einzeln auf und dauert real 40-90 s; der Rueckblick noch
#       laenger. Bei 60 s (Default) bricht Cloud Run mitten im Lauf ab, und der
#       Redakteur sieht einen Fehler, obwohl die Vorschau schon bezahlt ist.
#   --threads=8 / --concurrency=4  Die Routen blockieren auf Netz-I/O und fahren
#       INTERN einen ThreadPool ueber die Urteile. Ein Sync-Worker ohne Threads
#       koennte genau einen Nutzer bedienen; mehr als 4 gleichzeitige Vorschauen
#       je Instanz waeren dagegen Modell-Aufrufe im Dutzend.
#   --workers=1  Der Korpus (~5200 Kandidaten) liegt pro PROZESS im Speicher.
#       Zwei Worker hiessen zwei Kopien und den Download zweimal.
#   2 GiB       Korpus + Volltexte der geprueften Dokumente gleichzeitig im RAM.
#   --min-instances=0  scale-to-zero, seit 2026-08-20 (vorher 1). Die alte
#       Begründung lautete: ein Kaltstart ziehe erst den Korpus, also ~30 s vor
#       einer ohnehin langen Vorschau. Sie hat die Kosten nicht getragen, denn
#       sie ordnet die 30 s der falschen Ursache zu. Gemessen zerfallen sie in
#       zwei Teile, und nur der erste hängt an dieser Einstellung:
#         * Instanzstart + Import: ~2,5 s, am 2026-08-20 an einem echten
#           Kaltstart gemessen (Log: "Starting new instance. Reason:
#           AUTOSCALING", serverseitig 2,65 s). Davon 0,79 s bis gunicorn
#           hört, der Rest ist der Python-Import auf der langsameren
#           Cloud-Run-CPU. Warm sind es 0,002 s serverseitig.
#         * Korpus laden: ~19 s (Prod: /entwurf 34,4 s kalt vs. 15,3 s warm).
#       Der Korpus verfällt nach KORPUS_TTL=3600 s, unabhängig von der Instanz.
#       Der Dienst bekommt seltener als stündlich eine Anfrage, also lädt er den
#       Korpus ohnehin fast jedes Mal neu. Die warme Instanz kaufte damit ~1 s,
#       nicht 30. Preis dafür waren 86.400 vCPU-s pro Tag und ~13 EUR/Monat.
#       Zwei Messungen dazu, beide über 8 Tage aus den Request-Logs:
#         * 400 Anfragen in 19 Sitzungen -> etwa 2,4 Kaltstarts pro Tag.
#         * Nur 4 echte Vorschauen; 2 von 3 Vorschau-Sitzungen begannen mit dem
#           Seitenaufruf (/abos, braucht den Korpus NICHT) und fingen den
#           Kaltstart dort ab, bevor die Vorschau kam.
#       Zurückdrehen: --min-instances=1. Wer die 19 s loswerden will, braucht
#       einen Warmhalte-Aufruf auf /entwurf innerhalb der TTL — das ist eine
#       andere Baustelle als diese Einstellung.
#   --max-instances=2  Deckel gegen eine Kostenspirale; der Abo-Store ist
#       CAS-sicher (abo_store), zwei Instanzen sind also unproblematisch.
#
# Pflicht-Env kommt aus .env.local (gitignored, NIE ins Repo):
#   OPENAI_API_KEY, OPENAI_API_KEY_BACKUP, RESEND_API_KEY
#
#   bash scripts/setup_abo_service.sh
#
# Idempotent: `gcloud run deploy` legt an oder aktualisiert.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
SERVICE="ratsmonitor-abo"
BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
FEEDBACK_BUCKET="${FEEDBACK_GCS_BUCKET:-example-ratsmonitor-private}"   # PRIVAT: hier liegen die Abos (PII)
SA="ratsmonitor-app@${PROJECT}.iam.gserviceaccount.com"
SEARCH_URL="${SEARCH_URL:-https://ratsmonitor-search-000000000000.europe-west3.run.app}"
ROOT="$(cd "$(dirname "$0")/.." && pwd)"

# Modelle und Denk-Tiefe stehen bewusst NICHT hier, sondern nur in
# `llm.STELLEN` (dort auch die Messung). Bis 2026-09-24 setzte dieses Skript
# OPENAI_MODEL_REGEL/-URTEIL am Dienst; die Env schlug die Code-Defaults, und
# ein Modellwechsel im Code kam am Dienst nie an. Wer ein Paar gezielt
# ueberschreiben will: OPENAI_MODEL_<STELLE> / OPENAI_EFFORT_<STELLE> per
# `gcloud run services update --update-env-vars`.

# Secrets aus .env.local lesen (nicht aus dem Skript!). Der Wert kann in
# Quotes stehen — die muessen weg, sonst landet ein Key mit Anfuehrungszeichen
# im Header und OpenAI antwortet 401.
lies_env() {
  local name="$1" wert
  wert="$(grep -E "^${name}=" "${ROOT}/.env.local" | head -1 | cut -d= -f2- || true)"
  wert="${wert%\'}"; wert="${wert#\'}"
  wert="${wert%\"}"; wert="${wert#\"}"
  printf '%s' "$wert"
}

OPENAI_API_KEY="${OPENAI_API_KEY:-$(lies_env OPENAI_API_KEY)}"
OPENAI_API_KEY_BACKUP="${OPENAI_API_KEY_BACKUP:-$(lies_env OPENAI_API_KEY_BACKUP)}"
RESEND_API_KEY="${RESEND_API_KEY:-$(lies_env RESEND_API_KEY)}"

if [[ -z "$OPENAI_API_KEY" ]]; then
  echo "FEHLER: OPENAI_API_KEY weder in der Umgebung noch in .env.local gefunden." >&2
  echo "        Ohne Key beantwortet der Dienst jede Vorschau mit einem Fehler." >&2
  exit 1
fi

echo "==> Schreibrecht auf dem privaten Bucket, begrenzt auf das Prefix abos/"
# Der App-SA hat auf dem Feedback-Bucket bisher nur objectViewer. Er soll dort
# NICHT alles schreiben duerfen (dort liegt auch das Redakteur-Feedback), also
# eine BEDINGTE Bindung auf Objekte unterhalb von abos/. Bedingte Bindungen
# lassen sich nicht mit `add-iam-policy-binding --condition` an einen Bucket
# haengen, wenn schon eine unbedingte Bindung derselben Rolle existiert —
# scheitert das hier, siehe Hinweis am Ende.
if gcloud storage buckets add-iam-policy-binding "gs://${FEEDBACK_BUCKET}" \
     --project "$PROJECT" \
     --member="serviceAccount:${SA}" \
     --role=roles/storage.objectAdmin \
     --condition='title=nur-abos,description=Nur Objekte unterhalb von abos/,expression=resource.name.startsWith("projects/_/buckets/'"${FEEDBACK_BUCKET}"'/objects/abos/")' \
     >/dev/null 2>&1; then
  echo "    bedingte Bindung gesetzt (objectAdmin nur auf abos/)"
else
  echo "    WARNUNG: bedingte Bindung nicht moeglich — pruefe die Bucket-Policy von Hand." >&2
fi

if [[ -z "${ABO_AUTH_SECRET:-}" ]]; then
  echo "FEHLER: ABO_AUTH_SECRET nicht gesetzt - ohne ihn gilt KEIN Anmelde-Token und der Dienst gibt Abo-Listen wieder nur nach Adresse heraus." >&2
  exit 1
fi
if [[ -z "${ABO_TOKEN_SECRET:-}" ]]; then
  echo "FEHLER: ABO_TOKEN_SECRET nicht gesetzt - die Abbestell-Links waeren dann mit leerem Schluessel signiert und faelschbar." >&2
  exit 1
fi

echo "==> Cloud Run Service bauen & deployen (gunicorn abo_service:app)"
# ^|^-Delimiter: die Keys duerfen Kommas enthalten.
ENV_VARS="^|^ABO_LLM=openai|ABO_STORE=gcs"
ENV_VARS="${ENV_VARS}|OPENAI_API_KEY=${OPENAI_API_KEY}"
[[ -n "$OPENAI_API_KEY_BACKUP" ]] && ENV_VARS="${ENV_VARS}|OPENAI_API_KEY_BACKUP=${OPENAI_API_KEY_BACKUP}"
[[ -n "$RESEND_API_KEY" ]] && ENV_VARS="${ENV_VARS}|RESEND_API_KEY=${RESEND_API_KEY}"
ENV_VARS="${ENV_VARS}|GCS_BUCKET=${BUCKET}|GCP_PROJECT=${PROJECT}"
ENV_VARS="${ENV_VARS}|FEEDBACK_GCS_BUCKET=${FEEDBACK_BUCKET}|SEARCH_URL=${SEARCH_URL}"
ENV_VARS="${ENV_VARS}|ABO_BASE_URL=https://${SERVICE}-000000000000.${REGION}.run.app"
# Zwei verschiedene Adressen, leicht zu verwechseln: ABO_BASE_URL zeigt auf
# diesen Dienst (er prueft die Abbestell-Links), RATSMONITOR_BASE_URL auf die
# Web-App, in die die Dokument-Links der Testmail fuehren.
ENV_VARS="${ENV_VARS}|RATSMONITOR_BASE_URL=https://ratsmonitor.example.org"
# Die beiden Secrets MUESSEN hier stehen, obwohl sie „nur" von Hand gesetzt
# waren: `--set-env-vars` ERSETZT die Env-Liste des Dienstes. Ein erneuter Lauf
# dieses Skripts hat sie damit stillschweigend geloescht — und ohne
# ABO_AUTH_SECRET verwirft `abo_auth.pruefe` JEDES Token, der Dienst faellt auf
# den ungehaerteten Alt-Pfad zurueck, ohne dass irgendetwas Alarm schlaegt.
# ABO_TOKEN_SECRET signiert die Abbestell-Links; es muss am Dienst und am
# Zustell-Job DERSELBE Wert sein, sonst prueft der Dienst die Links des Jobs
# gegen einen anderen Schluessel und weist sie ab.
ENV_VARS="${ENV_VARS}|ABO_AUTH_SECRET=${ABO_AUTH_SECRET}"
ENV_VARS="${ENV_VARS}|ABO_TOKEN_SECRET=${ABO_TOKEN_SECRET}"
# Gremien-Abos: Zusatz-Empfaenger brauchen keine Bestaetigung. Optional
# begrenzbar auf Domains (kommagetrennt, leer = alle) und im Tageskontingent
# je Besitzerin (Default 30, s. abo_gremien). Hier mitgefuehrt, weil
# --set-env-vars die Env-Liste ERSETZT: von Hand gesetzt, waeren sie beim
# naechsten Lauf dieses Skripts weg.
[[ -n "${ABO_EMPFAENGER_DOMAINS:-}" ]] && ENV_VARS="${ENV_VARS}|ABO_EMPFAENGER_DOMAINS=${ABO_EMPFAENGER_DOMAINS}"
[[ -n "${ABO_MAX_NEUE_EMPFAENGER_TAG:-}" ]] && ENV_VARS="${ENV_VARS}|ABO_MAX_NEUE_EMPFAENGER_TAG=${ABO_MAX_NEUE_EMPFAENGER_TAG}"
# Pseudonyme im Protokoll, Klick-Links und Feedback-Knopf der Testmail. Am
# Dienst seit 2026-08-24 von Hand gesetzt; hier mitgefuehrt, damit ein
# erneuter Lauf es nicht loescht.
[[ -n "${ANALYTICS_PSEUDONYM_SECRET:-}" ]] && ENV_VARS="${ENV_VARS}|ANALYTICS_PSEUDONYM_SECRET=${ANALYTICS_PSEUDONYM_SECRET}"

gcloud run deploy "$SERVICE" \
  --source "$ROOT" \
  --project "$PROJECT" \
  --region "$REGION" \
  --service-account "$SA" \
  --command gunicorn \
  --args="--bind=0.0.0.0:8080,--workers=1,--threads=8,--timeout=300,abo_service:app" \
  --min-instances 0 \
  --max-instances 2 \
  --concurrency 4 \
  --memory 2Gi \
  --cpu 1 \
  --timeout 300 \
  --allow-unauthenticated \
  --set-env-vars "$ENV_VARS"

echo
echo "Service-URL:"
gcloud run services describe "$SERVICE" --project "$PROJECT" --region "$REGION" \
  --format="value(status.url)"
