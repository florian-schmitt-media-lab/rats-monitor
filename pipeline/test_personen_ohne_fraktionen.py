"""Das Dossier sagt, wenn eine Quelle ueberhaupt keine Fraktionen fuehrt.

Gleicher Anlass wie in test_s3gremien_fraktionen.py, andere Ansicht: Das
Personendossier laedt `gremien.json` nicht, es kennt also nur sein eigenes
Profil. Ohne ein eigenes Feld fehlte bei den 27 Hilteranern der Fraktions-Chip
kommentarlos, und ein Leser haelt die Luecke fuer einen Fehler des Ratsmonitors.

Das Feld ist eine LISTE von Kommunennamen, kein Boolean: ein zusammengefuehrtes
Profil kann Quellen in Hilter UND in einer Fraktions-Kommune haben. Dann ist der
Hinweis nur fuer Hilter wahr, und die Oberflaeche kann ihn benennen.
"""
import store
import s3personen


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _person(conn, slug, stadt, source_id, name, nachname, fraktion=None):
    store.upsert_person(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                               "source_id": source_id, "name": name, "nachname": nachname,
                               "fraktion": fraktion})


def _profil(ergebnis, name):
    return next(p for p in ergebnis["profiles"] if p["name"] == name)


def test_profil_nennt_die_kommune_ohne_fraktionen():
    conn = _conn()
    _person(conn, "hilter", "Hilter a.T.W.", "1", "Anna Alt", "Alt")
    conn.commit()
    erg = s3personen.build_from_db(conn, weist_fraktionen_aus=lambda s: s != "hilter")
    assert _profil(erg, "Anna Alt")["kommunen_ohne_fraktionen"] == ["Hilter a.T.W."]


def test_profil_einer_fraktions_kommune_traegt_das_feld_nicht():
    conn = _conn()
    _person(conn, "melle", "Melle", "1", "Bea Bruns", "Bruns", fraktion="CDU-Fraktion")
    conn.commit()
    erg = s3personen.build_from_db(conn, weist_fraktionen_aus=lambda s: True)
    assert "kommunen_ohne_fraktionen" not in _profil(erg, "Bea Bruns")


def test_ohne_resolver_bleibt_alles_wie_bisher():
    # Rueckwaertskompatibel: der Aufrufer, der den Resolver nicht kennt, baut
    # denselben Index wie vor der Aenderung.
    conn = _conn()
    _person(conn, "hilter", "Hilter a.T.W.", "1", "Anna Alt", "Alt")
    conn.commit()
    erg = s3personen.build_from_db(conn)
    assert "kommunen_ohne_fraktionen" not in _profil(erg, "Anna Alt")
