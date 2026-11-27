"""Der Volltext-Bau darf keine Kommune uebersehen, nur weil sie keine Vorlagen hat.

Ein Amt, das keine Sitzungsvorlagen einstellt, hat 0 Einträge in
`explorer.json`, aber Sitzungen und Dokumente im Bucket. Wird die Slug-Liste
allein aus den Vorlagen abgeleitet, enumeriert der Rebuild seinen Ordner nie:
0 Text-Sidecars, 0 Treffer in der Volltextsuche, und kein Fehler im Log.
"""
import build_fulltext_db as B


def test_kommune_ohne_vorlagen_kommt_aus_dem_sitzungs_index():
    records = [{"slug": "melle", "stadt": "Melle"}]
    sitzungen = [{"slug": "probemark", "stadt": "Amt Probemark"},
                 {"slug": "melle", "stadt": "Melle"}]
    assert B._alle_slugs(records, sitzungen) == ["melle", "probemark"]


def test_ohne_sitzungen_bleibt_es_bei_den_vorlagen():
    assert B._alle_slugs([{"slug": "melle"}], []) == ["melle"]


def test_leere_slugs_fallen_raus():
    assert B._alle_slugs([{"slug": None}, {}], [{"slug": ""}]) == []
