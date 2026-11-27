#!/usr/bin/env bash
# Dreht USER_SESSION_SECRET: erzeugt einen neuen Wert und setzt ihn in einem Zug
# an allen Orten, die ihn tragen müssen.
#
#   1. Vercel, alle drei Umgebungen (Production, Preview, Development)
#   2. frontend/.env.local (lokal, scripts/abnahme-cookie.mjs)
#   3. Secret Manager `user-session-secret` (täglicher Kalttest, kalttest.py)
#   4. Production-Redeploy, denn eine geänderte Env greift erst im nächsten Deploy
#   5. Probe: ein mit dem NEUEN Wert signiertes Cookie der Test-Identität muss
#      auf der Live-Seite durchkommen
#
# WARUM EIN SKRIPT: Production und Preview sind auf Vercel „sensitive", der Wert
# lässt sich dort nie wieder lesen. Wer ihn nur auf Vercel ändert, kann die
# anderen Orte nicht mehr nachziehen, und der Kalttest meldet am nächsten
# Morgen „nicht messbar" (401).
#
# FOLGE: jedes bestehende Login-Cookie wird ungültig, alle Nutzer müssen sich
# neu anmelden. Deshalb nur mit --ja.
#
# WIEDERANLAUF: der neue Wert steht ZUERST in frontend/.env.local, erst danach
# wird irgendwo anders geschrieben. Bricht ein Schritt ab (Netz, Vercel-API,
# Deploy), trägt .env.local also schon den Wert, den Vercel womöglich halb hat;
# `--fortsetzen` setzt genau diesen Wert erneut überall (idempotent, kein neuer
# Wert, keine zweite Abmeldung) und macht Deploy und Probe.
#
#   bash scripts/session_secret_drehen.sh --trocken     # zeigt, was passieren würde
#   bash scripts/session_secret_drehen.sh --ja          # dreht wirklich
#   bash scripts/session_secret_drehen.sh --fortsetzen  # nach Abbruch: Wert aus .env.local überall setzen
set -euo pipefail
cd "$(dirname "$0")/.."

PROJEKT_ID="${VERCEL_PROJECT_ID:?VERCEL_PROJECT_ID setzen (prj_..., Vercel-Projekt der Web-App)}"
TEAM_ID="${VERCEL_TEAM_ID:?VERCEL_TEAM_ID setzen (team_...)}"
PROJEKT_NAME="${VERCEL_PROJECT_NAME:-rats-monitor-web}"
LIVE="${RATSMONITOR_BASE_URL:-https://ratsmonitor.example.org}"
API="https://api.vercel.com"
PY="./.venv/bin/python"

FORTSETZEN=0
case "${1:-}" in
  --ja) TROCKEN=0 ;;
  --trocken) TROCKEN=1 ;;
  --fortsetzen) TROCKEN=0; FORTSETZEN=1 ;;
  *) echo "Aufruf: bash scripts/session_secret_drehen.sh --trocken | --ja | --fortsetzen   (--ja meldet alle Nutzer ab)" >&2; exit 2 ;;
esac

# Vercel-Token der CLI (auth.json), nie als Argument sichtbar: curl bekommt den
# Header über eine Konfigurationsdatei auf stdin.
TOKEN="$(python3 -c "import json,os;print(json.load(open(os.path.expanduser('~/Library/Application Support/com.vercel.cli/auth.json'))).get('token',''))")"
if [[ -z "$TOKEN" ]]; then
  echo "FEHLER: kein Vercel-CLI-Token in auth.json (vercel login)." >&2
  exit 1
fi
vercel_api() {   # vercel_api METHODE PFAD [BODY]
  local methode="$1" pfad="$2" body="${3:-}"
  local trenner='?'; [[ "$pfad" == *\?* ]] && trenner='&'
  if [[ -n "$body" ]]; then
    printf 'header = "Authorization: Bearer %s"\nheader = "Content-Type: application/json"\ndata = %s\n' \
      "$TOKEN" "$(printf '%s' "$body" | python3 -c 'import json,sys;print(json.dumps(sys.stdin.read()))')" \
      | curl -sS -X "$methode" "${API}${pfad}${trenner}teamId=${TEAM_ID}" -K -
  else
    printf 'header = "Authorization: Bearer %s"\n' "$TOKEN" \
      | curl -sS -X "$methode" "${API}${pfad}${trenner}teamId=${TEAM_ID}" -K -
  fi
}

echo "==> Vercel: Einträge von USER_SESSION_SECRET"
EINTRAEGE="$(vercel_api GET "/v9/projects/${PROJEKT_ID}/env" | python3 -c '
import json, sys
envs = [e for e in json.load(sys.stdin)["envs"] if e["key"] == "USER_SESSION_SECRET"]
for e in envs:
    print(e["id"], e["type"], ",".join(e["target"]))
')"
if [[ -z "$EINTRAEGE" ]]; then
  echo "FEHLER: USER_SESSION_SECRET auf Vercel nicht gefunden." >&2
  exit 1
fi
sed 's/^/    /' <<<"$EINTRAEGE"
for UMG in production preview development; do
  grep -q "$UMG" <<<"$EINTRAEGE" || { echo "FEHLER: kein Eintrag für ${UMG}." >&2; exit 1; }
done

LIVE_DPL="$(vercel_api GET "/v9/projects/${PROJEKT_ID}" | python3 -c '
import json, sys
print(json.load(sys.stdin)["targets"]["production"]["id"])')"
echo "==> Live-Deployment: ${LIVE_DPL}"

if [[ "$TROCKEN" -eq 1 ]]; then
  echo
  echo "Trocken: nichts geändert. Mit --ja würden die $(wc -l <<<"$EINTRAEGE" | tr -d ' ') Einträge oben,"
  echo "frontend/.env.local und der Secret Manager einen neuen Wert bekommen, ${LIVE_DPL}"
  echo "neu deployt und alle Nutzer abgemeldet."
  exit 0
fi

if [[ "$FORTSETZEN" -eq 1 ]]; then
  NEU="$(grep '^USER_SESSION_SECRET=' frontend/.env.local | cut -d= -f2- | tr -d '"')"
  [[ -n "$NEU" ]] || { echo "FEHLER: kein USER_SESSION_SECRET in frontend/.env.local." >&2; exit 1; }
  echo "==> Fortsetzen mit dem Wert aus frontend/.env.local"
else
  NEU="$(python3 -c 'import secrets;print(secrets.token_urlsafe(48))')"
  # Zuerst lokal festhalten: ab hier kennt ein Wiederanlauf den Wert.
  echo "==> frontend/.env.local"
  NEU="$NEU" python3 - <<'PYEOF'
import os, pathlib
p = pathlib.Path("frontend/.env.local")
zeilen = p.read_text().splitlines(keepends=True)
neu = f'USER_SESSION_SECRET={os.environ["NEU"]}\n'
treffer = [i for i, z in enumerate(zeilen) if z.startswith("USER_SESSION_SECRET=")]
if treffer:
    for i in treffer:
        zeilen[i] = neu
else:
    zeilen.append(neu)
p.write_text("".join(zeilen))
PYEOF
fi

# Jeder Abbruch ab hier nennt den Wiederanlauf.
# EXIT statt ERR: auch die ausdrücklichen `exit 1` (Deploy ERROR, Probe
# abgewiesen) sollen den Weg nennen.
trap 'rc=$?; if [[ $rc -ne 0 ]]; then echo "ABBRUCH. Der Wert steht in frontend/.env.local; weiter mit: bash scripts/session_secret_drehen.sh --fortsetzen" >&2; fi' EXIT

echo "==> Vercel: Wert setzen (Typ und Umgebungen bleiben)"
BODY="$(NEU="$NEU" python3 -c 'import json,os;print(json.dumps({"value": os.environ["NEU"]}))')"
while read -r ID _; do
  # Die Antwort geht per stdin in die Prüfung, nie als Argument: bei einem
  # „encrypted"-Eintrag (Development) kann sie den Wert im Klartext tragen,
  # und Argumente stehen für jeden Prozess lesbar in `ps`.
  vercel_api PATCH "/v9/projects/${PROJEKT_ID}/env/${ID}" "$BODY" | ID="$ID" python3 -c 'import json,os,sys
d = json.load(sys.stdin)
if "error" in d or "id" not in d:
    sys.exit("FEHLER beim Setzen von %s: %s" % (os.environ["ID"], (d.get("error") or {}).get("code")))
print("    gesetzt:", d["id"], ",".join(d["target"]))'
done <<<"$EINTRAEGE"

echo "==> Secret Manager"
bash scripts/session_secret_sync.sh

echo "==> Production-Redeploy von ${LIVE_DPL}"
NEU_DPL="$(vercel_api POST "/v13/deployments?forceNew=1" \
  "{\"name\":\"${PROJEKT_NAME}\",\"deploymentId\":\"${LIVE_DPL}\",\"target\":\"production\"}" \
  | python3 -c 'import json,sys
d = json.load(sys.stdin)
if "id" not in d:
    sys.exit("FEHLER beim Redeploy: %s" % d.get("error"))
print(d["id"])')"
echo "    ${NEU_DPL}, warte auf READY"
for _ in $(seq 1 90); do
  STAND="$(vercel_api GET "/v13/deployments/${NEU_DPL}" | python3 -c 'import json,sys;print(json.load(sys.stdin).get("readyState",""))')"
  case "$STAND" in
    READY) break ;;
    ERROR|CANCELED) echo "FEHLER: Deployment ${NEU_DPL} ist ${STAND}." >&2; exit 1 ;;
  esac
  sleep 10
done
[[ "$STAND" == READY ]] || { echo "FEHLER: ${NEU_DPL} nach 15 min nicht READY." >&2; exit 1; }

echo "==> Probe gegen ${LIVE}"
# Ein ISR-Treffer aus dem CDN prüft kein Cookie; /api/auth/me fragt die Sitzung
# bei jedem Aufruf ab.
NEU="$NEU" LIVE="$LIVE" PYTHONPATH=pipeline "$PY" - <<'PYEOF'
import os, sys, time, requests
import kalttest
token = kalttest.cookie_token(kalttest.EMAIL_DEFAULT, os.environ["NEU"], int(time.time() * 1000))
for versuch in range(6):
    r = requests.get(os.environ["LIVE"] + "/api/auth/me", cookies={"rm_user": token},
                     allow_redirects=False, timeout=30)
    if r.status_code == 200 and kalttest.EMAIL_DEFAULT in r.text:
        print("    Cookie mit neuem Wert: angemeldet")
        sys.exit(0)
    time.sleep(10)
sys.exit(f"FEHLER: Probe-Cookie abgewiesen (HTTP {r.status_code}). Vercel trägt den neuen Wert noch nicht?")
PYEOF

echo
if [[ "$FORTSETZEN" -eq 1 ]]; then
  echo "=== FERTIG: alle Orte tragen den Wert aus frontend/.env.local, Live-Seite nimmt ihn an ==="
else
  echo "=== FERTIG: USER_SESSION_SECRET gedreht, alle Orte gleich, Nutzer abgemeldet ==="
fi
