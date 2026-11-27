"""Tests für das Personen-Abo (Paket C2, abo_person.py).

Zwei Auslöser, zwei verschiedene Quellen:
- „ein neues Dokument nennt den Namen" kommt aus der Volltextsuche und wird mit
  derselben Heuristik wie im Dossier in Inhalt und Anwesenheit getrennt
  (`fundstellen.py`).
- „die Stammdaten haben sich geändert" kommt aus `data/personen-aenderungen.json`,
  das der wöchentliche Personen-Lauf schreibt (`person_changes.py`).
"""
import pytest

import abo_person as AP

# `id` ist die FTS-Rowid (wechselt mit jedem Neuaufbau des Index), die
# Identität eines Treffers ist `slug` + `doc_id` (s. AP.fund_kennung).
TREFFER = [
    {"id": 101, "slug": "melle", "doc_id": "sitzung__1__protokoll_1",
     "stadt": "Melle", "titel": "Sanierung Freibad",
     "snip": "Frau Probst weist darauf hin, dass die Sanierung teurer wird."},
    {"id": 102, "slug": "melle", "doc_id": "sitzung__2__protokoll_2",
     "stadt": "Melle", "titel": "Niederschrift",
     "snip": "Anwesend: Meyer, Probst, Schulze, Wilkens, Rethmann, Kramer"},
    {"id": 109, "slug": "oparla", "doc_id": "VO_9__00_vorlage",
     "stadt": "Musterstadt", "titel": "Fremde Kommune",
     "snip": "Herr Probst beantragt eine Anhörung."},
]
K1 = "melle/text/sitzung__1__protokoll_1.txt"
K2 = "melle/text/sitzung__2__protokoll_2.txt"
K9 = "oparla/text/VO_9__00_vorlage.txt"


def _abo(**over):
    daten = {"person_id": "p-123", "nachname": "Probst",
             "kommunen": ["Melle"], "ausloeser": {"dokumente": True,
                                                  "stammdaten": True}}
    daten.update(over)
    return AP.neues_person_abo(daten, "a.muster@redaktion.example", "sofort")


# ---------------------------------------------------------------------------
# Anlegen
# ---------------------------------------------------------------------------
def test_neues_abo_traegt_den_typ_und_die_pflichtfelder():
    abo = _abo()

    assert abo["typ"] == "person"
    assert abo["person_id"] == "p-123"
    assert abo["nachname"] == "Probst"
    assert abo["titel"] == "Probst"
    assert abo["aktiv"] is True
    assert abo["gemeldet"] == []
    assert abo["gemeldet_version"] == AP.GEMELDET_VERSION
    assert abo["id"]


def test_ohne_auslöser_ist_das_abo_sinnlos():
    problem = AP.pruefe_person_eingaben(
        {"person_id": "p-1", "nachname": "X",
         "ausloeser": {"dokumente": False, "stammdaten": False}},
        "a@redaktion.example", "sofort")

    assert "Auslöser" in problem


@pytest.mark.parametrize("daten,stueck", [
    ({"nachname": "X"}, "Person"),
    ({"person_id": "p-1"}, "Nachname"),
])
def test_fehlende_pflichtfelder(daten, stueck):
    voll = dict({"ausloeser": {"dokumente": True}}, **daten)

    assert stueck in AP.pruefe_person_eingaben(voll, "a@redaktion.example", "sofort")


def test_ungueltige_adresse_und_rhythmus():
    d = {"person_id": "p-1", "nachname": "X", "ausloeser": {"dokumente": True}}

    assert "Adresse" in AP.pruefe_person_eingaben(d, "keine-adresse", "taeglich")


def test_gueltiges_abo_hat_kein_problem():
    d = {"person_id": "p-1", "nachname": "X", "ausloeser": {"stammdaten": True}}

    assert AP.pruefe_person_eingaben(d, "a@redaktion.example", "taeglich") == ""


# ---------------------------------------------------------------------------
# Auslöser 1: neue Dokumente
# ---------------------------------------------------------------------------
def test_anwesenheit_mailt_nicht_steht_aber_im_rueckblick():
    """Der Kern der Sache: eine Nennung in der Anwesenheitsliste ist keine
    Nachricht. Wer sie trotzdem sucht, findet sie im Rückblick."""
    abo = _abo()

    e = AP.neue_funde(abo, TREFFER)

    assert [t["id"] for t in e["mail"]] == [101]
    assert [t["id"] for t in e["rueckblick"]] == [101, 102]
    assert set(e["ids"]) == {K1, K2}


def test_treffer_ausserhalb_der_kommunen_der_person_fallen_raus():
    """Nachnamen sind nicht eindeutig. Ohne die Begrenzung meldete das Abo
    jeden gleichnamigen Menschen im ganzen Landkreis."""
    abo = _abo()

    e = AP.neue_funde(abo, TREFFER)

    assert K9 not in e["ids"]


def test_ohne_kommunen_wird_nicht_gefiltert():
    """Ein Profil ohne erfasste Kommune soll nicht stumm bleiben."""
    abo = _abo(kommunen=[])

    e = AP.neue_funde(abo, TREFFER)

    assert K9 in e["ids"]


def test_bereits_gemeldete_dokumente_kommen_nicht_erneut():
    abo = _abo()
    abo["gemeldet"] = [K1]

    e = AP.neue_funde(abo, TREFFER)

    assert [t["id"] for t in e["mail"]] == []
    assert [t["id"] for t in e["rueckblick"]] == [102]


def test_neuaufbau_des_suchindex_meldet_dasselbe_dokument_nicht_erneut():
    """Der nächtliche Neuaufbau (build_fulltext_db --rebuild) vergibt jede
    Rowid neu. Als Kennung meldete sie dieselbe Vorlage zehn Tage in Folge."""
    abo = _abo()
    AP.merke_gemeldet(abo, AP.neue_funde(abo, TREFFER)["ids"])
    nach_rebuild = [dict(t, id=t["id"] + 5000) for t in TREFFER]

    e = AP.neue_funde(abo, nach_rebuild)

    assert e["mail"] == [] and e["rueckblick"] == [] and e["ids"] == []


def test_mehrere_treffer_desselben_dokuments_sind_ein_fund():
    """Ein Protokoll, das den Namen dreimal nennt, liefert drei Suchtreffer."""
    abo = _abo()
    doppelt = [TREFFER[0], dict(TREFFER[0], id=777, snip="Probst fragt nach.")]

    e = AP.neue_funde(abo, doppelt)

    assert e["ids"] == [K1]
    assert len(e["mail"]) == 1


def test_treffer_ohne_dokument_kennung_wird_uebersprungen():
    abo = _abo()

    e = AP.neue_funde(abo, [{"id": 5, "stadt": "Melle",
                             "snip": "Frau Probst beantragt etwas."}])

    assert e["ids"] == [] and e["mail"] == []


def test_alt_abo_steigt_einmal_still_auf_stabile_kennungen_um():
    """Alt-Abos tragen Rowids in `gemeldet`, die sich keinem Dokument mehr
    zuordnen lassen. Der erste Lauf vermerkt still, was heute gefunden wird;
    sonst käme alles noch einmal als „neu"."""
    abo = _abo()
    del abo["gemeldet_version"]
    abo["gemeldet"] = ["11351", "22196"]

    e = AP.neue_funde(abo, TREFFER)

    assert e["umstieg"] is True
    assert e["mail"] == [] and e["rueckblick"] == []
    assert set(e["ids"]) == {K1, K2}
    AP.merke_gemeldet(abo, e["ids"])
    neu = dict(TREFFER[0], doc_id="sitzung__3__protokoll_3")
    danach = AP.neue_funde(abo, TREFFER + [neu])
    assert danach["umstieg"] is False
    assert [t["doc_id"] for t in danach["mail"]] == ["sitzung__3__protokoll_3"]


def test_umstieg_wird_auch_ohne_treffer_vermerkt():
    abo = _abo()
    del abo["gemeldet_version"]

    AP.merke_gemeldet(abo, [])

    assert abo["gemeldet_version"] == AP.GEMELDET_VERSION


def test_abgeschalteter_dokument_ausloeser_liefert_nichts():
    abo = _abo(ausloeser={"dokumente": False, "stammdaten": True})

    e = AP.neue_funde(abo, TREFFER)

    assert e["mail"] == [] and e["rueckblick"] == [] and e["ids"] == []


def test_merke_gemeldet_deckelt_die_liste():
    """Die Liste wächst sonst über Jahre mit jedem Dokument mit — sie steht in
    jedem Abo-Objekt und wird bei jedem Lauf gelesen und geschrieben."""
    abo = _abo()
    viele = [f"melle:{i}" for i in range(AP.GEMELDET_MAX + 50)]

    AP.merke_gemeldet(abo, viele)

    assert len(abo["gemeldet"]) == AP.GEMELDET_MAX
    # Die JÜNGSTEN bleiben stehen: ein altes Dokument taucht nicht wieder auf.
    assert abo["gemeldet"][-1] == viele[-1]


# ---------------------------------------------------------------------------
# Auslöser 2: Stammdaten-Änderungen
# ---------------------------------------------------------------------------
EVENTS = [
    {"typ": "fraktionswechsel", "person_id": "p-123", "name": "Probst",
     "kommune": "Melle", "gremium": None, "alt": "CDU", "neu": "SPD",
     "text": "Fraktionswechsel in Melle: von CDU zu SPD"},
    {"typ": "gremium_neu", "person_id": "p-999", "name": "Meyer",
     "kommune": "Melle", "gremium": "Bauausschuss", "alt": None,
     "neu": "Bauausschuss", "text": "Neu im Bauausschuss"},
]


def test_nur_die_ereignisse_der_beobachteten_person():
    assert [e["typ"] for e in AP.neue_ereignisse(_abo(), EVENTS)] == ["fraktionswechsel"]


def test_abgeschalteter_stammdaten_ausloeser_liefert_nichts():
    abo = _abo(ausloeser={"dokumente": True, "stammdaten": False})

    assert AP.neue_ereignisse(abo, EVENTS) == []


def test_bereits_gemeldete_ereignisse_kommen_nicht_erneut():
    """Der Wochenlauf ersetzt die Datei; ein Abo-Lauf, der öfter läuft, sähe
    dieselbe Änderung sonst mehrfach."""
    abo = _abo()
    AP.merke_gemeldet(abo, [AP.ereignis_id(EVENTS[0])])

    assert AP.neue_ereignisse(abo, EVENTS) == []


def test_ereignis_id_ist_stabil_und_unterscheidet():
    a = AP.ereignis_id(EVENTS[0])

    assert a == AP.ereignis_id(dict(EVENTS[0]))
    assert a != AP.ereignis_id(EVENTS[1])


def test_leere_ereignisdatei_ist_kein_fehler():
    assert AP.neue_ereignisse(_abo(), []) == []
    assert AP.neue_ereignisse(_abo(), None) == []


# ---------------------------------------------------------------------------
# Trennung von den Themen-Abos
# ---------------------------------------------------------------------------
def test_ist_person_abo():
    assert AP.ist_person_abo(_abo()) is True
    assert AP.ist_person_abo({"typ": "thema"}) is False
    # Alt-Abos aus der Zeit vor dem Typ-Feld sind Themen-Abos.
    assert AP.ist_person_abo({"titel": "Freibad"}) is False


# ---------------------------------------------------------------------------
# Meldungen: die lesbare Kurzfassung für die Übersicht
# ---------------------------------------------------------------------------
def test_meldungen_werden_gedeckelt():
    """Das Abo-Objekt wird bei jedem Lauf ganz gelesen und geschrieben. Ohne
    Deckel wüchse es über Jahre mit jeder Meldung mit."""
    abo = _abo()

    AP.merke_meldungen(abo, [{"id": f"d{i}", "titel": f"Doc {i}"}
                             for i in range(AP.MELDUNGEN_MAX + 5)])

    assert len(abo["meldungen"]) == AP.MELDUNGEN_MAX
    # Die JÜNGSTEN bleiben — die Übersicht zeigt, was zuletzt kam.
    assert abo["meldungen"][-1]["id"] == f"d{AP.MELDUNGEN_MAX + 4}"


def test_normiere_ausloeser_macht_echte_booleans():
    """Ein nicht angekreuztes Kästchen schickt der Browser gar nicht mit —
    fehlend heißt deshalb aus, nicht „unverändert"."""
    assert AP.normiere_ausloeser({"dokumente": True}) == {
        "dokumente": True, "stammdaten": False}
    assert AP.normiere_ausloeser(None) == {"dokumente": False, "stammdaten": False}
    assert AP.normiere_ausloeser({"dokumente": "ja", "stammdaten": 1}) == {
        "dokumente": True, "stammdaten": True}
