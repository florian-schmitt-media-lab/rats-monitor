"""Die zwei Deploy-Schritte in `.github/workflows/pipeline-deploy.yml`.

Seit 2026-09-28 setzen sie die Cloud-Run-Ziele (seit 2026-10-07 vierzehn) parallel um und prüfen
sie parallel gegen. Hier laufen die beiden `run:`-Blöcke wörtlich aus der YAML
gegen ein Fake-`gcloud` im PATH, nie gegen das echte: der PATH besteht nur aus
dem Fake-Verzeichnis und einem Verzeichnis mit Links auf die paar Werkzeuge,
die die Schritte brauchen. /usr/bin kommt nicht hinein, denn auf den
GitHub-Runnern liegt dort ein echtes gcloud.

Die Zusage, um die es geht: ein teilweise durchgelaufener Deploy ist NIE grün.
Jeder Rot-Test hat seinen Gegenlauf mit lauter gesunden Zielen, der grün sein
muss; sonst bewiese das Rot nur, dass der Schritt immer scheitert.
"""
import os
import pathlib
import shutil
import subprocess
import time

import pytest
import yaml

WURZEL = pathlib.Path(__file__).resolve().parent.parent
WORKFLOW = WURZEL / ".github" / "workflows" / "pipeline-deploy.yml"
SCHRITT_UPDATE = "Jobs und Dienste auf das neue Image zeigen lassen"
SCHRITT_GEGENPROBE = "Gegenprobe — trägt wirklich jedes Ziel den neuen Stand?"

# Hier aufgeschrieben, nicht aus der YAML gelesen: sonst prüfte der Test die
# Liste gegen sich selbst.
JOBS = ["ratsmonitor-incremental", "ratsmonitor-nachlauf",
        "ratsmonitor-ocr", "ratsmonitor-fulltext-rebuild",
        "ratsmonitor-personen", "ratsmonitor-sitzungen",
        "ratsmonitor-abo-lauf", "ratsmonitor-analytics",
        "ratsmonitor-posthog", "ratsmonitor-nutzungsmail",
        "ratsmonitor-kalttest", "ratsmonitor-gremien-abo-lauf",
        "ratsmonitor-storyalarm-lauf"]
DIENSTE = ["ratsmonitor-search", "ratsmonitor-abo"]
ALLE = JOBS + DIENSTE
N = len(ALLE)
# Die Feldpfade, unter denen Cloud Run das Image eines Jobs bzw. Dienstes
# meldet. Fragt die Gegenprobe das falsche Feld, bekommt sie "" und hielte
# jedes Ziel für alt; das Fake antwortet deshalb nur auf das richtige.
FELD_JOB = "spec.template.spec.template.spec.containers[0].image"
FELD_DIENST = "spec.template.spec.containers[0].image"

SHA = "0123456789abcdef0123456789abcdef01234567"
PAUSE = 0.2        # so lange braucht ein Fake-Aufruf in den Zeitmessungen
KURZ = 0.01        # und in allen übrigen Tests

# Was die Schritte und das Fake außer Bash-Builtins aufrufen.
WERKZEUGE = ("bash", "cat", "mktemp", "sleep", "touch")

FAKE_GCLOUD = r"""#!/usr/bin/env bash
# Fake-gcloud: protokolliert jeden Aufruf, braucht $FAKE_PAUSE Sekunden und
# scheitert für die Ziele, die die FAKE_*-Variablen nennen.
echo "$*" >> "$FAKE_STATE/aufrufe"
if [ "$1 $2" = "auth print-access-token" ]; then echo token; exit 0; fi
ART="$2"; VERB="$3"; NAME="$4"
enthalten() { case " $1 " in *" $2 "*) return 0;; esac; return 1; }
sleep "$FAKE_PAUSE"
if [ "$VERB" = update ]; then
  if enthalten "${FAKE_UPDATE_KAPUTT:-}" "$NAME"; then
    echo "ERROR: $NAME lässt sich nicht umsetzen" >&2; exit 1
  fi
  if enthalten "${FAKE_UPDATE_EINMAL:-}" "$NAME" && [ ! -e "$FAKE_STATE/$NAME.einmal" ]; then
    touch "$FAKE_STATE/$NAME.einmal"
    echo "ERROR: database is locked" >&2; exit 1
  fi
  echo "Job [$NAME] has successfully been updated."
  exit 0
fi
if [ "$VERB" = describe ]; then
  if enthalten "${FAKE_DESCRIBE_KAPUTT:-}" "$NAME"; then
    echo "ERROR: describe $NAME" >&2; exit 1
  fi
  if [ "$ART" = jobs ]; then FELD="$FAKE_FELD_JOB"; else FELD="$FAKE_FELD_DIENST"; fi
  case "$*" in *"--format=value($FELD)"*) ;; *) exit 0;; esac
  if enthalten "${FAKE_ALT:-}" "$NAME"; then echo "$IMAGE:alt"; else echo "$IMAGE:$GITHUB_SHA"; fi
  exit 0
fi
echo "unbekannter Aufruf: $*" >&2; exit 97
"""


def _workflow():
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))


def _schritt(name):
    deploy = _workflow()["jobs"]["deploy"]
    for schritt in deploy["steps"]:
        if schritt.get("name") == name:
            return schritt
    raise AssertionError(f"Schritt fehlt: {name}")


@pytest.fixture
def lauf(tmp_path):
    """Führt einen Schritt wie GitHub aus (`bash -e`), mit Fake-gcloud."""
    if shutil.which("bash") is None:                    # pragma: no cover
        pytest.skip("kein bash")
    fake = tmp_path / "bin"
    fake.mkdir()
    (fake / "gcloud").write_text(FAKE_GCLOUD)
    (fake / "gcloud").chmod(0o755)
    werkzeuge = tmp_path / "werkzeuge"
    werkzeuge.mkdir()
    for name in WERKZEUGE:
        (werkzeuge / name).symlink_to(shutil.which(name))
    pfad = f"{fake}:{werkzeuge}"
    # Das echte gcloud darf auf diesem PATH nicht erreichbar sein.
    assert shutil.which("gcloud", path=pfad) == str(fake / "gcloud")
    state = tmp_path / "state"
    state.mkdir()

    def ausfuehren(name, **extra):
        wf = _workflow()
        schritt = _schritt(name)
        skript = tmp_path / "schritt.sh"
        skript.write_text(schritt["run"])
        env = {"PATH": pfad, "HOME": str(tmp_path),
               "TMPDIR": str(tmp_path), "GITHUB_SHA": SHA,
               "FAKE_STATE": str(state), "FAKE_PAUSE": str(KURZ),
               "FAKE_FELD_JOB": FELD_JOB, "FAKE_FELD_DIENST": FELD_DIENST}
        env.update({k: str(v) for k, v in wf["env"].items()})
        env.update({k: str(v) for k, v in wf["jobs"]["deploy"]["env"].items()})
        env.update({k: str(v) for k, v in (schritt.get("env") or {}).items()})
        env.update(extra)
        t0 = time.monotonic()
        erg = subprocess.run(["bash", "-e", str(skript)], env=env,
                             capture_output=True, text=True, timeout=60)
        erg.dauer = time.monotonic() - t0
        erg.aufrufe = (state / "aufrufe").read_text().splitlines() \
            if (state / "aufrufe").exists() else []
        return erg

    return ausfuehren


def test_beide_schritte_sind_gueltiges_bash():
    for name in (SCHRITT_UPDATE, SCHRITT_GEGENPROBE):
        erg = subprocess.run(["bash", "-n"], input=_schritt(name)["run"],
                             capture_output=True, text=True)
        assert erg.returncode == 0, erg.stderr


def test_die_liste_traegt_genau_die_vierzehn_ziele():
    env = _workflow()["jobs"]["deploy"]["env"]
    assert env["ZIEL_JOBS"].split() == JOBS
    assert env["ZIEL_DIENSTE"].split() == DIENSTE


def test_umsetzen_ohne_fehler_ist_gruen_und_gruppiert_in_listenfolge(lauf):
    erg = lauf(SCHRITT_UPDATE)
    assert erg.returncode == 0, erg.stdout + erg.stderr
    gruppen = [z[len("::group::"):] for z in erg.stdout.splitlines()
               if z.startswith("::group::")]
    assert gruppen == ALLE
    # Jede Gruppe trägt das Log IHRES Ziels, nicht das eines Nachbarn.
    zeilen = erg.stdout.splitlines()
    for name in ALLE:
        i = zeilen.index(f"::group::{name}")
        assert zeilen[i + 1] == f"Job [{name}] has successfully been updated."
    updates = [a for a in erg.aufrufe if " update " in a]
    assert len(updates) == N
    assert all(f"--image europe-west3-docker.pkg.dev/example-gcp-project/"
               f"cloud-run-source-deploy/ratsmonitor-pipeline:{SHA}" in a
               for a in updates)
    assert sum(a.startswith("run services update") for a in updates) == 2


def test_umsetzen_laeuft_parallel(lauf):
    erg = lauf(SCHRITT_UPDATE, FAKE_PAUSE=str(PAUSE))
    assert erg.returncode == 0
    assert erg.dauer < N * PAUSE * 0.75, erg.dauer  # seriell braucht >= N * PAUSE; Luft für langsame Runner


def test_notschalter_setzt_nacheinander_um(lauf):
    erg = lauf(SCHRITT_UPDATE, DEPLOY_PARALLEL="0", FAKE_PAUSE=str(PAUSE))
    assert erg.returncode == 0, erg.stdout + erg.stderr
    assert erg.dauer >= N * PAUSE, erg.dauer
    assert [z[9:] for z in erg.stdout.splitlines()
            if z.startswith("::group::")] == ALLE


@pytest.mark.parametrize("parallel", ["1", "0"])
def test_ein_dauerhaft_scheiterndes_ziel_macht_den_schritt_rot(lauf, parallel):
    erg = lauf(SCHRITT_UPDATE, DEPLOY_PARALLEL=parallel,
               FAKE_UPDATE_KAPUTT="ratsmonitor-sitzungen")
    assert erg.returncode != 0
    assert "::error::ratsmonitor-sitzungen" in erg.stdout
    assert "lässt sich nicht umsetzen" in erg.stdout
    # Die übrigen sind trotzdem umgesetzt, und der Fehler hat die
    # Gruppierung nicht zerrissen.
    ok = [n for n in ALLE if f"Job [{n}] has successfully been updated." in erg.stdout]
    assert ok == [n for n in ALLE if n != "ratsmonitor-sitzungen"]
    assert [z[9:] for z in erg.stdout.splitlines()
            if z.startswith("::group::")] == ALLE


def test_der_letzte_dienst_scheitert_auch_rot(lauf):
    # Das letzte Ziel der Liste: ein `exit` mit dem Code des LETZTEN `wait`
    # sähe hier richtig aus und beim ersten Ziel falsch; umgekehrt genauso.
    for name in ("ratsmonitor-incremental", "ratsmonitor-abo"):
        erg = lauf(SCHRITT_UPDATE, FAKE_UPDATE_KAPUTT=name)
        assert erg.returncode != 0, name


def test_ein_einmaliger_fehler_wird_seriell_nachgeholt(lauf):
    erg = lauf(SCHRITT_UPDATE, FAKE_UPDATE_EINMAL="ratsmonitor-ocr")
    assert erg.returncode == 0, erg.stdout + erg.stderr
    assert "zweiter Versuch nach Exit 1" in erg.stdout
    assert sum(" update ratsmonitor-ocr " in f" {a} " for a in erg.aufrufe) == 2


def test_gegenprobe_alles_neu_ist_gruen(lauf):
    erg = lauf(SCHRITT_GEGENPROBE)
    assert erg.returncode == 0, erg.stdout + erg.stderr
    assert erg.stdout.splitlines() == [f"ok   {n}" for n in ALLE]


def test_gegenprobe_laeuft_parallel(lauf):
    erg = lauf(SCHRITT_GEGENPROBE, FAKE_PAUSE=str(PAUSE))
    assert erg.returncode == 0
    assert erg.dauer < N * PAUSE * 0.75, erg.dauer  # seriell braucht >= N * PAUSE; Luft für langsame Runner


@pytest.mark.parametrize("parallel", ["1", "0"])
@pytest.mark.parametrize("name", ["ratsmonitor-incremental",
                                  "ratsmonitor-kalttest",
                                  "ratsmonitor-abo"])
def test_gegenprobe_ein_altes_ziel_ist_rot(lauf, name, parallel):
    erg = lauf(SCHRITT_GEGENPROBE, FAKE_ALT=name, DEPLOY_PARALLEL=parallel)
    assert erg.returncode != 0
    assert f"ALT  {name} -> " in erg.stdout
    assert sum(z.startswith("ok   ") for z in erg.stdout.splitlines()) == N - 1


def test_gegenprobe_ohne_antwort_ist_rot(lauf):
    # Ein `describe`, das auch im zweiten Versuch scheitert, ist kein Beleg.
    erg = lauf(SCHRITT_GEGENPROBE, FAKE_DESCRIBE_KAPUTT="ratsmonitor-search")
    assert erg.returncode != 0
    assert "FEHLER ratsmonitor-search" in erg.stdout


def test_gegenprobe_fragt_je_zielart_das_richtige_feld(lauf):
    # Vertauschte Felder: das Fake liefert dann "" und die Gegenprobe muss
    # jedes Ziel als alt melden, statt grün zu werden.
    erg = lauf(SCHRITT_GEGENPROBE, FAKE_FELD_JOB=FELD_DIENST,
               FAKE_FELD_DIENST=FELD_JOB)
    assert erg.returncode != 0
    assert sum(z.startswith("ALT  ") for z in erg.stdout.splitlines()) == N
