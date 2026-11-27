"""Zustell-Entscheidungen: keine Doppelmeldung, vor allem keine Nicht-Meldung."""

import abo_zustellung as z

JETZT = "2026-08-06T10:00:00+00:00"


def _abo(aid, **kw):
    return dict({"id": aid, "email": "r@redaktion.example", "titel": aid,
                 "rhythmus": "taeglich", "aktiv": True}, **kw)


def _treffer(aid, doc_id="bersenbrueck:1822", konfidenz=0.9):
    return {"abo_id": aid, "doc_id": doc_id,
            "kandidat": {"id": doc_id, "betreff": "Ersatzneubau Grundschule"},
            "urteil": {"passt": True, "konfidenz": konfidenz,
                       "begruendung": "…", "fundstelle": "…"}}


def test_doppeltreffer_wird_eine_nachricht_mit_beiden_themen():
    abos = {"a": _abo("a"), "b": _abo("b")}
    n = z.plane_nachrichten([_treffer("a"), _treffer("b")], abos, {}, JETZT)
    assert len(n) == 1
    assert {t["abo_id"] for t in n[0]["themen"]} == {"a", "b"}
    assert n[0]["still_markieren"] == [x for x in ("a", "b")
                                       if x != n[0]["abo_id"]]


def test_pausiertes_abo_gewinnt_nicht_und_verschluckt_das_dokument_nicht():
    # Das schnellste Abo ist pausiert. Ohne Aktiv-Prüfung würde es "gewinnen",
    # nichts senden - und das langsamere Abo hätte still markiert.
    abos = {"schnell": _abo("schnell", aktiv=False),
            "langsam": _abo("langsam", rhythmus="taeglich")}
    n = z.plane_nachrichten([_treffer("schnell"), _treffer("langsam")],
                            abos, {}, JETZT)
    assert len(n) == 1
    assert n[0]["abo_id"] == "langsam"


def test_am_tagesdeckel_angekommenes_abo_gewinnt_nicht():
    abos = {"voll": _abo("voll"), "frei": _abo("frei", rhythmus="taeglich")}
    states = {"voll": {"zustellungen_heute": {"datum": "2026-08-06",
                                              "anzahl": 10}}}
    n = z.plane_nachrichten([_treffer("voll"), _treffer("frei")],
                            abos, states, JETZT)
    assert len(n) == 1 and n[0]["abo_id"] == "frei"


def test_bereits_geliefertes_dokument_kommt_nicht_erneut():
    abos = {"a": _abo("a")}
    states = {"a": {"geliefert": {"bersenbrueck:1822": "2026-08-05T09:00:00+00:00"}}}
    assert z.plane_nachrichten([_treffer("a")], abos, states, JETZT) == []


def test_taegliches_abo_wartet_24_stunden():
    abo = _abo("a", rhythmus="taeglich")
    frisch = {"letzte_zustellung": "2026-08-06T08:00:00+00:00"}
    alt = {"letzte_zustellung": "2026-08-05T08:00:00+00:00"}
    assert z.faellig(abo, frisch, JETZT) is False
    assert z.faellig(abo, alt, JETZT) is True


def test_es_gibt_nur_noch_taeglich_und_woechentlich():
    assert z.RHYTHMEN == ("taeglich", "woechentlich")


def test_alt_abo_mit_sofort_wird_wie_taeglich_behandelt():
    # Seit 2026-08-11 gibt es "sofort" nicht mehr zur Auswahl. Alt-Abos tragen
    # den Wert weiter im Speicher; sie sollen deshalb NICHT mehr bei jedem Lauf
    # feuern, sondern im Tagesrhythmus laufen.
    frisch = {"letzte_zustellung": "2026-08-06T08:00:00+00:00"}
    alt = {"letzte_zustellung": "2026-08-05T08:00:00+00:00"}
    assert z.faellig(_abo("a", rhythmus="sofort"), frisch, JETZT) is False
    assert z.faellig(_abo("a", rhythmus="sofort"), alt, JETZT) is True


def test_normiere_rhythmus():
    assert z.normiere_rhythmus("sofort") == "taeglich"
    assert z.normiere_rhythmus("taeglich") == "taeglich"
    assert z.normiere_rhythmus("woechentlich") == "woechentlich"
    # Unbekanntes und Leeres fallen auf den ruhigsten sinnvollen Wert.
    assert z.normiere_rhythmus("") == "taeglich"
    assert z.normiere_rhythmus(None) == "taeglich"
    assert z.normiere_rhythmus("stuendlich") == "taeglich"


def test_fehlender_rhythmus_ist_taeglich_nicht_sofort():
    ohne = {"id": "a", "email": "r@redaktion.example", "titel": "a", "aktiv": True}
    frisch = {"letzte_zustellung": "2026-08-06T08:00:00+00:00"}
    assert z.faellig(ohne, frisch, JETZT) is False


def test_tageskontingent_setzt_sich_am_neuen_tag_zurueck():
    gestern = {"zustellungen_heute": {"datum": "2026-08-05", "anzahl": 10}}
    assert z.rest_kontingent(gestern, JETZT) == 10
    heute = {"zustellungen_heute": {"datum": "2026-08-06", "anzahl": 7}}
    assert z.rest_kontingent(heute, JETZT) == 3


def test_kontingent_gilt_ueber_mehrere_dokumente_eines_laufs():
    # Ein Lauf darf den Tagesdeckel nicht in einem Rutsch überrennen.
    abos = {"a": _abo("a")}
    states = {"a": {"zustellungen_heute": {"datum": "2026-08-06", "anzahl": 8}}}
    treffer = [_treffer("a", f"slug:{i}") for i in range(5)]
    n = z.plane_nachrichten(treffer, abos, states, JETZT)
    assert len(n) == 2


def test_buendelt_je_nutzer():
    abos = {"a": _abo("a", email="x@redaktion.example"), "b": _abo("b", email="y@redaktion.example")}
    n = z.plane_nachrichten([_treffer("a", "d1"), _treffer("b", "d2")],
                            abos, {}, JETZT)
    gebuendelt = z.buendle_je_nutzer(n, abos)
    assert sorted(gebuendelt) == ["x@redaktion.example", "y@redaktion.example"]
