"""Tests für das Laden/Zusammenführen der Merge-Overrides in build_personen_index:
Repo-YAML (redaktionell im Repo gepflegt) + Bucket-JSON (aus der Frontend-
Kuratierung, overrides/person-merge.json im privaten Feedback-Bucket) werden zu
EINEM {"force_same": [[id,id],...], "force_split": ...} für person_merge gemergt.
Kein Netz — der Bucket-Reader wird gemockt."""
import pytest

import build_personen_index as BPI


def test_merge_override_sources_concats_and_dedupes():
    repo = {"force_same": [["a:1", "b:2"]], "force_split": [["c:3", "d:4"]]}
    bucket = {"force_same": [{"pair": ["b:2", "a:1"], "von": "x@y.de", "am": "2026-07-09"},
                             {"pair": ["e:5", "f:6"]}],
              "force_split": []}
    out = BPI.merge_override_sources(repo, bucket)
    # ["b:2","a:1"] ist dasselbe ungeordnete Paar wie ["a:1","b:2"] -> dedupe
    assert sorted(map(sorted, out["force_same"])) == [["a:1", "b:2"], ["e:5", "f:6"]]
    assert out["force_split"] == [["c:3", "d:4"]]


def test_merge_override_sources_skips_malformed_bucket_entries():
    bucket = {"force_same": [{"pair": ["nur-eins"]}, {"kein": "pair"}, "quatsch",
                             {"pair": ["a:1", "b:2", "c:3"]}],
              "force_split": [{"pair": ["x:1", "y:2"]}]}
    out = BPI.merge_override_sources({}, bucket)
    assert out["force_same"] == []
    assert out["force_split"] == [["x:1", "y:2"]]


def test_merge_override_sources_handles_empty_sources():
    assert BPI.merge_override_sources({}, {}) == {"force_same": [], "force_split": []}
    assert BPI.merge_override_sources(None, None) == {"force_same": [], "force_split": []}


def test_load_overrides_merges_yaml_and_bucket(monkeypatch, tmp_path):
    yaml_path = tmp_path / "ov.yaml"
    yaml_path.write_text('force_same:\n  - ["melle:1", "oparla:2"]\n', encoding="utf-8")
    monkeypatch.setattr(BPI, "_load_bucket_overrides",
                        lambda: {"force_split": [{"pair": ["a:1", "b:2"],
                                                  "von": "r@redaktion.example", "am": "2026-07-09"}]})
    out = BPI._load_overrides(str(yaml_path))
    assert out["force_same"] == [["melle:1", "oparla:2"]]
    assert out["force_split"] == [["a:1", "b:2"]]


def test_load_overrides_without_any_source(monkeypatch, tmp_path):
    monkeypatch.setattr(BPI, "_load_bucket_overrides", lambda: {})
    out = BPI._load_overrides(str(tmp_path / "gibtsnicht.yaml"))
    assert out == {"force_same": [], "force_split": []}


def test_load_bucket_overrides_raises_on_read_error(monkeypatch):
    # Redaktionelle Entscheidungen dürfen NIE still verloren gehen: ein Lauf, der
    # das Overrides-Dokument nicht lesen kann (403/Netz), muss sterben (kein Ping
    # -> Deadman-Alarm) statt ohne Overrides zu mergen und vorgemerkte
    # Zusammenführungen wieder aufzutrennen.
    monkeypatch.setattr(BPI, "_bucket_overrides_env", lambda: "irgendein-bucket")

    class Boom:
        def get_blob(self, key):
            raise RuntimeError("403 verboten")
    monkeypatch.setattr(BPI, "_overrides_bucket", lambda name: Boom())
    with pytest.raises(RuntimeError):
        BPI._load_bucket_overrides()


def test_load_bucket_overrides_missing_file_is_empty(monkeypatch):
    monkeypatch.setattr(BPI, "_bucket_overrides_env", lambda: "irgendein-bucket")

    class Leer:
        def get_blob(self, key):
            return None
    monkeypatch.setattr(BPI, "_overrides_bucket", lambda name: Leer())
    assert BPI._load_bucket_overrides() == {}


def test_load_bucket_overrides_without_env_is_empty(monkeypatch):
    monkeypatch.setattr(BPI, "_bucket_overrides_env", lambda: None)
    assert BPI._load_bucket_overrides() == {}
