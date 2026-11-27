#!/usr/bin/env bash
# Haelt die Artifact Registry und den Deploy-Quell-Bucket klein.
#
# Warum es das braucht: bis zum CI-Umbau (2026-08-13) baute jedes
# `gcloud run deploy --source .` ein eigenes Image PRO ZIEL. Am 2026-08-20
# lagen dadurch 73 Images in 11 Paketen im Repo, ohne jede Aufraeum-Regel.
# Seither zeigen alle acht Workloads (6 Jobs + -search + -abo) auf das EINE
# Image `ratsmonitor-pipeline`; die zehn alten Pakete waren tot und sind
# geloescht.
#
# Zwei Regeln, und tagState=ANY ist Absicht: die CI taggt JEDES Image mit dem
# Commit-SHA, ungetaggte Pipeline-Images entstehen also nie. Eine Delete-Regel
# auf UNTAGGED liefe damit komplett leer. Eine Keep-Regel loescht ihrerseits
# nichts, sie schuetzt nur — ohne die Delete-Regel waechst das Repo endlos.
# Keep schlaegt Delete: das aktiv laufende Image ist immer das neueste und
# damit immer geschuetzt, auch wenn die Entwicklung wochenlang ruht.
#
# Schwelle 7 Tage (Florian, 2026-08-20; vorher 30). Grund: jeder CI-Build legt
# ~75 MB DAUERHAFT ab, weil der Runner ohne Layer-Cache baut und gleicher
# Inhalt einen neuen Digest bekommt. Bei ~1,7 Builds/Tag deckelt 7d das Repo
# bei ~0,9 GB statt bei ~3,8 GB. Rollback bleibt ueber keepCount=5 moeglich.
#
# Der Quell-Bucket folgt derselben 7-Tage-Frist (Florian, 2026-08-20; vorher
# 30). Er sammelt die Archive von `gcloud run deploy --source .`, und die
# braucht nur der Build-Schritt — danach liest sie niemand mehr. Die CI
# schreibt gar nicht hinein, sie baut mit `docker build` in der Action; nur
# setup_abo_service.sh und setup_search_service.sh legen dort etwas ab.
# Gleiche Frist fuer Images und Archive, damit man sich EINE Zahl merkt.
#
# Idempotent: beide Aufrufe setzen den Zielzustand, sie haengen nichts an.
set -euo pipefail

PROJECT="${GCP_PROJECT:-example-gcp-project}"
REGION="${GCP_REGION:-europe-west3}"
REPO="cloud-run-source-deploy"
SOURCE_BUCKET="gs://run-sources-${PROJECT}-${REGION}"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

cat > "$TMP/cleanup-policy.json" <<'JSON'
[
  {
    "name": "keep-neueste-pipeline",
    "action": {"type": "Keep"},
    "mostRecentVersions": {
      "packageNamePrefixes": ["ratsmonitor-pipeline"],
      "keepCount": 5
    }
  },
  {
    "name": "loesche-alles-nach-7-tagen",
    "action": {"type": "Delete"},
    "condition": {
      "tagState": "ANY",
      "olderThan": "7d"
    }
  }
]
JSON

cat > "$TMP/lifecycle.json" <<'JSON'
{
  "rule": [
    {
      "action": {"type": "Delete"},
      "condition": {"age": 7}
    }
  ]
}
JSON

# Erst im Dry-Run setzen, wenn DRY_RUN=1 uebergeben wird. Achtung: der
# Dry-Run-Modus der Registry protokolliert nur, und zwar asynchron (bis zu
# einem Tag). Als Freigabe taugt er allein NICHT — vor dem Scharfschalten
# zusaetzlich die Image-Liste gegenrechnen (s. docs/infra.md).
DRY_FLAG="--no-dry-run"
[ "${DRY_RUN:-0}" = "1" ] && DRY_FLAG="--dry-run"

gcloud artifacts repositories set-cleanup-policies "$REPO" \
  --location="$REGION" \
  --project="$PROJECT" \
  --policy="$TMP/cleanup-policy.json" \
  "$DRY_FLAG"

gcloud storage buckets update "$SOURCE_BUCKET" \
  --lifecycle-file="$TMP/lifecycle.json" \
  --project="$PROJECT"

echo
echo "Gesetzt. Kontrolle:"
gcloud artifacts repositories describe "$REPO" --location="$REGION" --project="$PROJECT" \
  --format="value(cleanupPolicyDryRun)" | sed 's/^$/  Policy scharf (kein Dry-Run)/'
gcloud storage buckets describe "$SOURCE_BUCKET" --project="$PROJECT" \
  --format="value(lifecycle_config)"
