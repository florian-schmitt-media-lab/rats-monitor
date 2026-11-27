"""Kommunen, deren RIS ueberhaupt keine Fraktionen fuehrt, sagen das im Index.

Hilter a.T.W. traegt in KEINEM Gremium eine Fraktion — weder in der Spalte
„Mitgliedschaft" noch in den Gruppen-Ueberschriften (0 von 66 Zeilen, live
geprueft 2026-08-13). Ohne Kennzeichnung behauptet das Gremien-Popover fuer alle
27 Mandatstraeger „Ohne Fraktion". Das ist eine FALSCHE positive Aussage: es
klingt nach „diese Leute gehoeren keiner Fraktion an", tatsaechlich fuehrt die
Quelle die Angabe schlicht nicht.

Das Flag kommt aus der Adapter-Registry (`adapter_session.weist_fraktionen_aus`)
und wird als Parameter hereingereicht, nicht importiert: `s3gremien` gehoert zum
Core und kennt bewusst keinen Adapter (Muster `SITZUNGSDOK_HAT_FREIGABEDATUM`).

Das Feld ist ADDITIV und nur bei `False` gesetzt. Ein alter Index-Stand traegt es
nicht, und „Feld fehlt" heisst „die Kommune fuehrt Fraktionen" — so bleibt die
App ueber beide Datenstaende rueckwaertskompatibel.
"""
import store
import s3gremien


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _gremium_mit_mitglied(conn, slug, stadt, fraktion):
    store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                "source_id": "g1", "name": "Rat"})
    store.upsert_person(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                               "source_id": "1", "name": "Anna Alt", "nachname": "Alt",
                               "fraktion": fraktion})
    store.upsert_mitgliedschaft(conn, slug, f"{slug}:1", f"{slug}:g1", "Ratsmitglied")
    conn.commit()


def test_kommune_ohne_fraktionen_im_ris_wird_gekennzeichnet():
    conn = _conn()
    _gremium_mit_mitglied(conn, "hilter", "Hilter a.T.W.", fraktion=None)
    g = s3gremien.build_for_slug(conn, "hilter", fraktionen_im_ris=False)[0]
    assert g["fraktionen_im_ris"] is False


def test_normale_kommune_traegt_das_feld_nicht():
    # Additiv: wer Fraktionen fuehrt, bekommt kein Feld. Sonst stuende es an
    # jedem der ~180 Gremien und blaehte den Index ohne Aussage auf.
    conn = _conn()
    _gremium_mit_mitglied(conn, "melle", "Melle", fraktion="CDU-Fraktion")
    g = s3gremien.build_for_slug(conn, "melle")[0]
    assert "fraktionen_im_ris" not in g


def test_index_reicht_das_flag_je_kommune_durch():
    # build_from_db baut alle Kommunen auf einmal. Der Resolver entscheidet je
    # Slug — sonst traefe das Flag entweder alle oder keine.
    conn = _conn()
    _gremium_mit_mitglied(conn, "hilter", "Hilter a.T.W.", fraktion=None)
    _gremium_mit_mitglied(conn, "melle", "Melle", fraktion="CDU-Fraktion")
    index = s3gremien.build_from_db(conn, weist_fraktionen_aus=lambda s: s != "hilter")
    assert index["hilter"][0]["fraktionen_im_ris"] is False
    assert "fraktionen_im_ris" not in index["melle"][0]


def test_index_ohne_resolver_kennzeichnet_niemanden():
    # Rueckwaertskompatibel: wer build_from_db wie bisher ruft, bekommt den
    # alten Index. Kein Aufrufer wird dadurch stillschweigend anders.
    conn = _conn()
    _gremium_mit_mitglied(conn, "hilter", "Hilter a.T.W.", fraktion=None)
    index = s3gremien.build_from_db(conn)
    assert "fraktionen_im_ris" not in index["hilter"][0]


def test_einzelne_person_ohne_fraktion_kennzeichnet_die_kommune_nicht():
    # Der Grenzfall, der den Hinweis sonst falsch ausloesen wuerde: Buergermeister,
    # beratende Mitglieder und Ortsratsmitglieder haben in einer normalen Kommune
    # ZU RECHT keine Fraktion. Der Hinweis haengt am Registry-Flag, NIE an der
    # Beobachtung „hier steht nichts".
    conn = _conn()
    _gremium_mit_mitglied(conn, "melle", "Melle", fraktion=None)
    g = s3gremien.build_for_slug(conn, "melle")[0]
    assert g["fraktionen"] == {}
    assert "fraktionen_im_ris" not in g
