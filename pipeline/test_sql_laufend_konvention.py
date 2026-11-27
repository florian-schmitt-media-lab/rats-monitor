"""Laufend ist `store.sql_laufend` bzw. `store.laufend_am`, nie `bis IS NULL`
und nie `date('now')`.

Die Regel steht in docs/abdeckung-pruefen.md und brach trotzdem dreimal:
`bis IS NULL` leerte am 2026-09-17 die Gremien nach der Kommunalwahl
(s3gremien), las die Historie eines Portals falsch (2026-09-28), und
`fraktionen_aus_rollen` filterte noch am 2026-09-29 mit `date('now')` (704fbda):
eine Mitgliedschaft mit Ende der Wahlperiode 31.10.2026 galt je nach Stelle
als laufend oder beendet. Der Test liest den Quelltext, damit die nächste
Stelle schon beim Schreiben rot wird.
"""
import os
import re
import subprocess

# Die Spalte selbst, egal was davor steht: „AND (bis IS NULL OR …)" ist die
# natürliche Handschrift von `sql_laufend`, „bis IS NOT NULL" das beendete
# Gegenstück desselben Fehlers.
_VERBOTEN = re.compile(
    r"date(time)?\(\s*['\"]now['\"]"
    r"|\b(\w+\.)?bis\s+is\s+(not\s+)?null\b", re.I)

# Stellen, an denen `bis IS NULL` NICHT „laufend" meint. Nur mit Begründung.
_ERLAUBT = {
    # Upsert: ein neu gelesenes offenes Ende überschreibt ein altes Ende.
    ("store.py", "WHEN excluded.von IS NOT NULL AND excluded.bis IS NULL"),
    # Ablauf-Erkennung: nur ein offenes Ende wird beim Verschwinden gesetzt;
    # ein bekanntes Ende (auch in der Zukunft) bleibt, wie die Quelle es sagt.
    ("store.py", "WHERE slug=? AND bis IS NULL AND (last_seen IS NULL OR last_seen < ?)"),
    ("store.py", "Eine Mitgliedschaft mit bis IS NULL, deren last_seen aelter als der aktuelle"),
    # Sortierung im Dossier: offene Mitgliedschaften zuerst, kein Filter.
    ("s3personen.py", "ORDER BY (CASE WHEN m.bis IS NULL THEN 0 ELSE 1 END), g.stadt, g.name, m.rolle"),
}


def verstoesse(datei, text):
    out = []
    for nr, zeile in enumerate(text.splitlines(), 1):
        z = zeile.strip()
        # Kommentare und Doku-Verweise in Backticks erzählen von der Regel.
        if z.startswith("#") or "`" in z:
            continue
        if _VERBOTEN.search(z) and (os.path.basename(datei), z) not in _ERLAUBT:
            out.append(f"{datei}:{nr}: {z}")
    return out


def test_die_pruefung_erkennt_beide_formen():
    assert verstoesse("x.py", "    WHERE slug = ? AND (bis IS NULL OR bis >= date('now'))")
    assert verstoesse("x.py", "        AND m.bis IS NULL")
    assert verstoesse("x.py", "    WHERE slug = ? AND (bis IS NULL OR bis > ?)")
    assert verstoesse("x.py", "        bis IS NULL")
    assert verstoesse("x.py", "    WHERE m.bis IS NOT NULL")
    assert not verstoesse("x.py", "    WHERE bisher IS NULL")
    assert not verstoesse("x.py", "    # früher: WHERE bis IS NULL")
    assert not verstoesse("x.py", f"    WHERE slug = ? AND {{sql_laufend()}}")


def test_kein_produktionscode_filtert_laufend_von_hand():
    root = os.path.dirname(os.path.abspath(__file__))
    dateien = subprocess.run(["git", "ls-files", "*.py"], cwd=root, capture_output=True,
                             text=True, check=True).stdout.split()
    funde = []
    for d in dateien:
        name = os.path.basename(d)
        if name.startswith("test_") or name == "conftest.py" or d.startswith("tests/"):
            continue
        if not os.path.exists(os.path.join(root, d)):  # im Arbeitsbaum gelöscht
            continue
        with open(os.path.join(root, d), encoding="utf-8") as f:
            funde += verstoesse(d, f.read())
    assert not funde, ("Laufend heißt store.sql_laufend(spalte) im SQL bzw. "
                       "store.laufend_am(bis, stichtag) in Python:\n" + "\n".join(funde))
