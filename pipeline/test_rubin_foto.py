"""more! rubin (Papenburg): Portraits über den Bild-Endpunkt in den Foto-Cache.

Schnitt: `scrape_gremien_rubin` gegen gestubbte Netz-Shells, Ergebnis in der DB.
"""
from types import SimpleNamespace
from unittest.mock import MagicMock

import adapter_gremieninfo as GI
import scrape_stammdaten as SS
import store


class _Bucket:
    """Nur was der Lauf braucht: Listing des Foto-Präfixes."""

    def __init__(self, keys=()):
        self.keys = set(keys)

    def list_blobs(self, prefix):
        return [SimpleNamespace(name=k) for k in sorted(self.keys)
                if k.startswith(prefix)]


def _lauf(monkeypatch, tmp_path, mitglieder, gecacht, bucket=None):
    db = str(tmp_path / "t.db")
    orig = store.connect
    monkeypatch.setattr(store, "connect", lambda *a, **k: orig(db))
    monkeypatch.setattr(SS, "make_session", lambda: MagicMock())
    bucket = bucket or _Bucket()
    monkeypatch.setattr(SS.s3util, "get_client", lambda *a, **k: bucket)
    monkeypatch.setattr(GI, "list_gremien", lambda s, cfg: [
        {"source_id": "Rat", "name": "Rat", "kommune": "Stadt Papenburg",
         "mitglieder": mitglieder}])

    def cache(session, bucket, slug, source_id, url, timeout=60):
        gecacht.append((slug, source_id, url))
        return f"personen/foto/{slug}__{source_id}.jpg"

    monkeypatch.setattr(SS, "cache_foto", cache)
    SS.scrape_gremien_rubin(GI.CITIES["papenburg"])
    conn = store.connect(db)
    out = {r["source_id"]: (r["foto_url"], r["foto_key"]) for r in conn.execute(
        "SELECT source_id, foto_url, foto_key FROM personen WHERE slug='papenburg'")}
    conn.close()
    return out


def _m(pid, hat_foto):
    return {"source_id": pid, "name": f"Person {pid}", "fraktion": "CDU",
            "rolle": "Mitglied", "hat_foto": hat_foto}


def test_person_mit_bild_bekommt_ihr_foto(monkeypatch, tmp_path):
    gecacht = []
    personen = _lauf(monkeypatch, tmp_path, [_m("200", True), _m("390", False)], gecacht)
    assert personen["200"] == (GI.foto_url(GI.CITIES["papenburg"], "200"),
                               "personen/foto/papenburg__200.jpg")
    assert personen["390"] == (None, None)
    # Ohne Flag kein Abruf: für 390 käme nur die XML-Fehlermeldung.
    assert [g[1] for g in gecacht] == ["200"]


def test_eine_person_in_zwei_gremien_wird_einmal_geladen(monkeypatch, tmp_path):
    gecacht = []
    _lauf(monkeypatch, tmp_path, [_m("200", True), _m("200", True)], gecacht)
    assert len(gecacht) == 1


def test_ein_zurueckgezogenes_portrait_verschwindet(monkeypatch, tmp_path):
    """Setzt das Portal `hasImage` wieder auf 0, hat die Person ihr Bild
    zurückgezogen. Das Profil verliert es von selbst (die Personen-DB entsteht
    je Lauf neu), die Kopie im öffentlichen Bucket aber nicht: sie bliebe unter
    ihrer ratbaren URL abrufbar."""
    geloescht = []
    monkeypatch.setattr(SS.s3util, "delete_object",
                        lambda bucket, key: geloescht.append(key))
    bucket = _Bucket({"personen/foto/papenburg__200.jpg",
                      "personen/foto/papenburg__2000.jpg"})
    personen = _lauf(monkeypatch, tmp_path, [_m("200", False), _m("2000", True)],
                     [], bucket)
    assert personen["200"] == (None, None)
    assert geloescht == ["personen/foto/papenburg__200.jpg"]


def test_ohne_gespeichertes_foto_wird_nichts_geloescht(monkeypatch, tmp_path):
    """Die Sylt-Portale stehen durchgehend auf 0: kein Löschaufruf je Person."""
    geloescht = []
    monkeypatch.setattr(SS.s3util, "delete_object",
                        lambda bucket, key: geloescht.append(key))
    _lauf(monkeypatch, tmp_path, [_m("390", False)], [])
    assert geloescht == []


def test_auch_eine_bestehende_db_verliert_den_foto_key(monkeypatch, tmp_path):
    """Lokal lebt die DB über Läufe hinweg; der COALESCE-Upsert hielte den
    alten Key dann fest, und das Profil zeigte auf ein gelöschtes Bild."""
    monkeypatch.setattr(SS.s3util, "delete_object", lambda bucket, key: None)
    _lauf(monkeypatch, tmp_path, [_m("200", True)], [])
    personen = _lauf(monkeypatch, tmp_path, [_m("200", False)], [])
    assert personen["200"] == (None, None)


def test_ohne_hasimage_bleibt_das_foto(monkeypatch, tmp_path):
    """Fehlt das Feld (Quelle umgebaut), ist das kein Beleg für einen Rückzug."""
    geloescht = []
    monkeypatch.setattr(SS.s3util, "delete_object",
                        lambda bucket, key: geloescht.append(key))
    bucket = _Bucket({"personen/foto/papenburg__200.jpg"})
    _lauf(monkeypatch, tmp_path, [_m("200", None)], [], bucket)
    assert geloescht == []
