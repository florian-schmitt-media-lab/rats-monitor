"""Nachjustierungen finden: welcher fix-Commit korrigiert welchen Bau-Commit.

Maßstab sind die Paare vom 2026-09-29 (4b7329a → 704fbda, 19679d3 → b26a53d,
f86cc43 → 90a2ceb): ein Fix ändert Zeilen, die ein jüngerer Commit gebaut hat.
"""
import subprocess

import pytest

import nachjustierungen as nj


def _git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], check=True,
                          capture_output=True, text=True).stdout


def _commit(repo, datei, inhalt, msg, datum):
    (repo / datei).parent.mkdir(parents=True, exist_ok=True)
    (repo / datei).write_text(inhalt)
    _git(repo, "add", datei)
    subprocess.run(["git", "-C", str(repo), "commit", "-q", "-m", msg],
                   check=True, env={"GIT_AUTHOR_DATE": datum, "GIT_COMMITTER_DATE": datum,
                                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t",
                                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t",
                                    "PATH": "/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin"})
    return _git(repo, "rev-parse", "--short=7", "HEAD").strip()


@pytest.fixture
def repo(tmp_path):
    _git(tmp_path, "init", "-q")
    return tmp_path


def test_ein_fix_an_frisch_gebauten_zeilen_nennt_den_bau(repo):
    alt = _commit(repo, "a.py", "x = 1\ny = 2\n", "feat: alt", "2026-09-01T10:00:00")
    bau = _commit(repo, "a.py", "x = 1\ny = 3\nz = 4\n", "feat(a): baut z", "2026-09-29T09:00:00")
    fix = _commit(repo, "a.py", "x = 1\ny = 3\nz = 5\n", "fix(a): z stimmt nicht",
                  "2026-09-29T10:00:00")
    funde = nj.analysiere(repo, seit="2026-09-29")     # auch vor der aktuellen Uhrzeit
    assert [f["fix"] for f in funde] == [fix]
    assert [u["commit"] for u in funde[0]["ursprung"]] == [bau]
    assert funde[0]["ursprung"][0]["stunden"] == pytest.approx(1.0)
    assert alt not in {u["commit"] for u in funde[0]["ursprung"]}


def test_ein_feat_ist_keine_nachjustierung(repo):
    _commit(repo, "a.py", "x = 1\n", "feat: a", "2026-09-29T09:00:00")
    _commit(repo, "a.py", "x = 2\n", "feat: b", "2026-09-29T10:00:00")
    assert nj.analysiere(repo, seit="2026-09-28") == []


def test_tests_und_doku_zaehlen_nicht_als_ursprung(repo):
    _commit(repo, "docs/x.md", "a\n", "docs: x", "2026-09-29T09:00:00")
    _commit(repo, "test_a.py", "a\n", "test: a", "2026-09-29T09:00:00")
    _commit(repo, "docs/x.md", "b\n", "fix: doku", "2026-09-29T10:00:00")
    _commit(repo, "test_a.py", "b\n", "fix: test", "2026-09-29T10:00:00")
    assert nj.analysiere(repo, seit="2026-09-28") == []


def test_ein_ausgewerteter_fix_ist_nicht_mehr_offen(repo):
    _commit(repo, "a.py", "x = 1\n", "feat: a", "2026-09-29T09:00:00")
    fix = _commit(repo, "a.py", "x = 2\n", "fix: a", "2026-09-29T10:00:00")
    funde = nj.analysiere(repo, seit="2026-09-28")
    assert nj.offen(funde, f"| {fix} | abdeckung.befunde |") == []
    assert nj.offen(funde, "") == funde
