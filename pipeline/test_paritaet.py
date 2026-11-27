"""Tests fuer die Paritaetspruefung (paritaet.py).

Getestet wird die reine Aggregation ueber bereits geladene Artefakte — kein
Netz, kein GCS. Der Abruf selbst ist eine duenne Schale darum.
"""
import paritaet as P


def _artefakte(**kw):
    leer = {"vorlagen": [], "sitzungen": [], "summaries": {}, "beschluss": {},
            "personen": [], "gremien": {}, "sidecars": {}}
    leer.update(kw)
    return leer


# ---------------------------------------------------------------------------
# 1) Eine Kommune ohne jede Zeile taucht trotzdem auf
# ---------------------------------------------------------------------------
def test_jede_registrierte_kommune_steht_in_der_tabelle():
    """Eine Kommune, die gar nichts geliefert hat, ist der WICHTIGSTE Fall —
    sie darf nicht fehlen, nur weil kein Datensatz sie erwaehnt."""
    zeilen = P.messe(["melle", "amtsylt"], _artefakte(
        vorlagen=[{"slug": "melle", "id": "melle:1"}]))
    assert [z["slug"] for z in zeilen] == ["melle", "amtsylt"]
    assert zeilen[1]["vorlagen"] == 0


# ---------------------------------------------------------------------------
# 2) Vorlagen-Merkmale
# ---------------------------------------------------------------------------
def test_vorlagen_merkmale_werden_einzeln_gezaehlt():
    v = [
        {"slug": "a", "id": "a:1", "freigabedatum": "2026-08-01",
         "dokumente": [{"rolle": "vorlage"}, {"rolle": "anlage"}],
         "beratungen": [{"gremium": "Rat", "sitzungsdatum": "2026-08-10"}]},
        {"slug": "a", "id": "a:2", "freigabedatum": None,
         "dokumente": [{"rolle": "vorlage"}],
         "beratungen": [{"gremium": "Rat", "sitzungsdatum": None}]},
        {"slug": "a", "id": "a:3", "dokumente": [], "beratungen": []},
    ]
    z = P.messe(["a"], _artefakte(vorlagen=v))[0]
    assert z["vorlagen"] == 3
    assert z["mit_anlagen"] == 1
    assert z["mit_freigabedatum"] == 1
    assert z["beratungsschritte"] == 2
    assert z["schritte_mit_termin"] == 1


# ---------------------------------------------------------------------------
# 3) Sitzungen und ihre Doktypen
# ---------------------------------------------------------------------------
def test_sitzungsdokumente_werden_je_doktyp_gezaehlt():
    s = [
        {"slug": "a", "uhrzeit": "18:00", "ort": "Rathaus", "tops": [{"nummer": "1"}],
         "dokumente": [{"doktyp": "protokoll"}, {"doktyp": "einladung"}]},
        {"slug": "a", "uhrzeit": None, "ort": None,
         "dokumente": [{"doktyp": "protokollauszug"}, {"doktyp": "protokollauszug"}]},
    ]
    z = P.messe(["a"], _artefakte(sitzungen=s))[0]
    assert z["sitzungen"] == 2
    assert z["mit_uhrzeit"] == 1 and z["mit_ort"] == 1 and z["mit_tops"] == 1
    assert z["doktypen"]["protokoll"] == 1
    assert z["doktypen"]["protokollauszug"] == 2
    assert z["doktypen"]["einladung"] == 1


# ---------------------------------------------------------------------------
# 4) Personen: Foto, Kontakt und Amt sind EINZELN zu zaehlen
# ---------------------------------------------------------------------------
def test_personen_merkmale_einzeln():
    """Foto, E-Mail, Telefon und Amt haben je Quelle eine eigene Lage — eine
    Sammelzahl „Personen mit Anreicherung" verwischte genau das."""
    # `_slugs`/`_kontakt`/`_aemter` reichert `lade` aus dem PROFIL nach — der
    # Index selbst kennt weder Slug noch Kontakt (s. `_reichere_personen_an`).
    p = [
        {"kommunen": ["A-Stadt"], "_slugs": ["a"], "foto": "u",
         "_kontakt": {"email": "x@y.de"}, "_aemter": [{"amt": "Buergermeister"}]},
        {"kommunen": ["A-Stadt"], "_slugs": ["a"], "_kontakt": {"telefon": "0123"}},
        {"kommunen": ["B"], "_slugs": ["b"]},
    ]
    z = P.messe(["a"], _artefakte(personen=p))[0]
    assert z["personen"] == 2
    assert z["mit_foto"] == 1 and z["mit_email"] == 1 and z["mit_telefon"] == 1
    assert z["mit_amt"] == 1


# ---------------------------------------------------------------------------
# 5) Der Bericht trennt „nicht erfasst" von „gibt die Quelle nicht her"
# ---------------------------------------------------------------------------
def test_bekannte_quellengrenze_wird_als_solche_ausgewiesen():
    """Der ganze Sinn der Tabelle: eine Null, die an der Quelle liegt, darf
    nicht aussehen wie eine Erfassungsluecke."""
    z = P.messe(["amtsylt"], _artefakte())[0]
    assert "foto" in z["quellengrenzen"]
    assert P.bewerte(z, "mit_foto") == "quelle"
    assert P.bewerte(z, "vorlagen") == "leer"


def test_ohne_bekannte_grenze_ist_eine_null_eine_luecke():
    z = P.messe(["melle"], _artefakte())[0]
    assert z["quellengrenzen"] == []
    assert P.bewerte(z, "mit_foto") == "leer"


def test_ein_gefuellter_wert_ist_immer_in_ordnung():
    z = P.messe(["amtsylt"], _artefakte(
        personen=[{"_slugs": ["amtsylt"], "kommunen": ["X"], "foto": "u"}]))[0]
    assert P.bewerte(z, "mit_foto") == "ok"
