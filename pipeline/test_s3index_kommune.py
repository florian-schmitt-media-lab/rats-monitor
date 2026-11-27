"""Test: die kommune-Facette landet im Web-App-Index (Samtgemeinde-Aufsplittung)."""
import json

import s3index


# ---- Bestands-Heilung: `kommune: null` im Alt-Index ------------------------
# Ein Teil der Live-Einträge trug `kommune: null` — Alt-Einträge aus der Zeit
# vor dem Fallback in `to_index_record`, die der additive Merge nie wieder anfasst.
# Das Feld treibt den Samtgemeinde-Filter und die Kommunen-Kennzahl des Explorers;
# ein null mitten in einer Facette ist eine Falle.

def test_heilung_fuellt_leere_kommune_mit_der_portal_stadt():
    records = [{"id": "oparla:1", "slug": "oparla", "stadt": "Musterstadt",
                "kommune": None, "dienststelle": "Fachbereich Geodaten und Verkehrsanlagen"}]

    assert s3index.heal_kommune(records) == 1
    assert records[0]["kommune"] == "Musterstadt"


def test_heilung_erhaelt_die_samtgemeinde_trennung():
    # Bersenbrück ist EIN Portal-Slug; die Mitgliedsgemeinde steht im Mandanten-
    # Feld. Ein pauschaler Rückfall auf die Portal-Stadt machte aus einer Rieste-
    # Vorlage eine der Samtgemeinde und verfälschte die Kommunen-Zahl.
    records = [{"id": "bersenbrueck:1", "slug": "bersenbrueck", "stadt": "Bersenbrück",
                "kommune": None, "dienststelle": "Gemeinde Rieste"},
               {"id": "bersenbrueck:2", "slug": "bersenbrueck", "stadt": "Bersenbrück",
                "kommune": None, "dienststelle": "Stadt Bersenbrück"}]

    s3index.heal_kommune(records)

    assert [r["kommune"] for r in records] == ["Gemeinde Rieste", "Stadt Bersenbrück"]


def test_heilung_ist_additiv_und_ueberschreibt_nie():
    # Regel des Nacht-Rebuilds: additiv, nie ersetzend. Die Dienststelle nennt hier
    # eine FREMDE Kommune ("… und Stadt Osnabrück" an einer Kreis-Vorlage) — ein
    # Neuberechnen statt Auffüllen ordnete die Vorlage der falschen Kommune zu.
    records = [{"id": "lkos:1", "slug": "lkos", "stadt": "Landkreis Osnabrück",
                "kommune": "Landkreis Osnabrück",
                "dienststelle": "FD 8 Gesundheitsdienst für Landkreis und Stadt Osnabrück"}]

    assert s3index.heal_kommune(records) == 0
    assert records[0]["kommune"] == "Landkreis Osnabrück"


def test_audit_meldet_kommune_luecken_und_repair_schliesst_sie(monkeypatch):
    """Ohne diesen Auslöser bliebe die Lücke liegen: `repair` schreibt ohne Drift
    nicht, und `merge_new` läuft nur, wenn der Lauf überhaupt eine neue Vorlage
    findet. So schließt der Nacht-Rebuild sie in jedem Fall binnen 24 h."""
    sidecar = {"id": "melle:VL-1", "slug": "melle", "stadt": "Melle",
               "source_id": "VL-1", "kommune": "Stadt Melle",
               "dienststelle": "Stadt Melle", "dokumente": [], "beratungen": []}
    alt = dict(s3index.to_index_record(sidecar), kommune=None)   # Alt-Eintrag ohne kommune
    bucket = {"melle/meta/VL-1.json": sidecar, s3index.INDEX_KEY: [alt]}
    monkeypatch.setattr(s3index.s3util, "get_json",
                        lambda b, key, default=None: b.get(key, default))
    monkeypatch.setattr(s3index.s3util, "list_blobs", None, raising=False)
    geschrieben = []

    def fake_cas(s3, mutator, **kw):
        # Seit dem Lost-Update-Schutz läuft der Rebuild über `_cas`.
        neu = s3index._fertig(mutator(s3index.load_index(s3)))
        geschrieben.append(neu)
        return len(neu)

    monkeypatch.setattr(s3index, "_cas", fake_cas)

    class _B(dict):
        def list_blobs(self, prefix=""):
            return [type("X", (), {"name": k})() for k in sorted(self) if k.startswith(prefix)]

    report = s3index.repair(_B(bucket), ["melle"])

    assert report["kommune_luecken"] == 1
    assert report["drift"] is True
    assert report["repaired"] is True
    assert len(geschrieben) == 1


def test_write_index_schreibt_keine_leere_kommune(monkeypatch):
    """`write_index` ist der Chokepoint: was in den Bucket geht, trägt eine Kommune."""
    geschrieben = {}
    monkeypatch.setattr(s3index.s3util, "put_bytes",
                        lambda s3, key, body, **kw: geschrieben.update({key: body}))

    s3index.write_index(None, [{"id": "melle:1", "slug": "melle", "stadt": "Melle",
                                "kommune": None, "dienststelle": "Stadt Melle"}])

    raus = json.loads(geschrieben[s3index.INDEX_KEY].decode("utf-8"))
    assert [r["kommune"] for r in raus] == ["Stadt Melle"]


def test_index_record_traegt_kommune():
    rec = {"slug": "bersenbrueck", "stadt": "Bersenbrück", "source_id": "5039",
           "kommune": "Gemeinde Alfhausen", "betreff": "x"}
    ir = s3index.to_index_record(rec)
    assert ir["kommune"] == "Gemeinde Alfhausen"


def test_index_record_kommune_faellt_auf_stadt_zurueck():
    # Kommunen ohne Samtgemeinde-Split (Musterstadt/Melle/GMH) -> kommune = stadt
    rec = {"slug": "oparla", "stadt": "Musterstadt", "source_id": "1", "betreff": "x"}
    ir = s3index.to_index_record(rec)
    assert ir["kommune"] == "Musterstadt"


def test_index_record_leitet_aenderungsantrag_aus_dem_titel_ab():
    # 'Änderungsantrag' im Titel -> Vorlagenart im Index wird verfeinert
    # (RIS typisiert es als generischen 'Antrag').
    rec = {"slug": "oparla", "stadt": "Musterstadt", "source_id": "2",
           "vorlagenart": "Antrag",
           "betreff": "Marktstraße / Antrag der Gruppe A - Änderungsantrag der Gruppe B"}
    ir = s3index.to_index_record(rec)
    assert ir["vorlagenart"] == "Änderungsantrag"


def test_index_record_laesst_normale_vorlagenart_unangetastet():
    rec = {"slug": "melle", "stadt": "Melle", "source_id": "3",
           "vorlagenart": "Beschlussvorlage", "betreff": "Neubau Feuerwehrgerätehaus"}
    ir = s3index.to_index_record(rec)
    assert ir["vorlagenart"] == "Beschlussvorlage"
