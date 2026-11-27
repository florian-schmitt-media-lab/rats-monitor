#!/usr/bin/env bash
# Einmalige Datenmigration: kopiert den kompletten S3-Bucket-Inhalt nach GCS und
# schreibt in den JSON-Indexen die CloudFront-URLs auf GCS-URLs um.
# Voraussetzung: setup_gcp.sh ist gelaufen (Bucket existiert, public-read).
#
#   bash scripts/migrate_s3_to_gcs.sh
#
set -euo pipefail

AWS_PROFILE_NAME="${AWS_PROFILE_NAME:-rats-monitor}"
S3_BUCKET="${S3_BUCKET:-rats-monitor-data}"
GCS_BUCKET="${GCS_BUCKET:-example-ratsmonitor-data}"
OLD_BASE="${OLD_BASE:?OLD_BASE setzen (alte CloudFront-Basis, https://<id>.cloudfront.net)}"
NEW_BASE="https://storage.googleapis.com/${GCS_BUCKET}"
TMP="_migrate_tmp"

echo "==> 1/4  S3 -> lokal ($TMP) spiegeln"
mkdir -p "$TMP"
aws --profile "$AWS_PROFILE_NAME" s3 sync "s3://${S3_BUCKET}" "$TMP" --no-progress

echo "==> 2/4  CloudFront-URLs in den JSON-Indexen umschreiben"
for f in "$TMP/data/explorer.json" "$TMP/data/gremien.json"; do
  if [ -f "$f" ]; then
    # In-Place: alte CDN-Basis -> GCS-Basis (Key-Pfade bleiben identisch).
    python3 - "$f" "$OLD_BASE" "$NEW_BASE" <<'PY'
import sys
path, old, new = sys.argv[1], sys.argv[2], sys.argv[3]
with open(path, encoding="utf-8") as fh:
    s = fh.read()
n = s.count(old)
s = s.replace(old, new)
with open(path, "w", encoding="utf-8") as fh:
    fh.write(s)
print(f"   {path}: {n} URLs umgeschrieben")
PY
  fi
done

echo "==> 3/4  lokal -> GCS hochladen (Content-Type per Endung)"
gcloud storage rsync -r "$TMP" "gs://${GCS_BUCKET}"

echo "==> 4/4  Stichproben-Check"
echo "--- data/ in GCS ---"
gcloud storage ls "gs://${GCS_BUCKET}/data/"
echo "--- Kommunen-Praefixe ---"
gcloud storage ls "gs://${GCS_BUCKET}/" | head
SAMPLE_PDF="$(grep -oE "${NEW_BASE}/[^\"]*\\.pdf" "$TMP/data/explorer.json" | head -1 || true)"
if [ -n "$SAMPLE_PDF" ]; then
  echo "--- Beispiel-PDF: $SAMPLE_PDF ---"
  curl -sI "$SAMPLE_PDF" | grep -iE "HTTP/|content-type"
fi

echo
echo "=== Migration fertig === (Aufraeumen: rm -rf $TMP)"
