"""Eine Dublette entsteht nur durch ein Leerzeichen.

Gemeldet (Bad Rothenfelde): "Thomas Eickhorst" steht zweimal in der
Mandatstraegerliste — einmal mit `Bündnis 90 / Die Grünen`, einmal mit
`Bündnis 90/ Die Grünen`. Beide Schreibweisen meinen dieselbe Fraktion, aber
`_norm_frak` kollabierte nur Mehrfach-Leerzeichen und verglich danach immer noch
"buendnis 90 / die gruenen" mit "buendnis 90/ die gruenen".

Normalisiert wird ausschliesslich der VERGLEICHSSCHLUESSEL; der angezeigte Name
bleibt der Originalwert aus dem RIS.
"""
import person_merge


def _p(pid, name, fraktion):
    return {"id": pid, "slug": pid.split(":")[0], "name": name, "fraktion": fraktion}


def test_leerzeichen_um_den_schraegstrich_trennt_nicht_mehr():
    groups = person_merge.merge_persons([
        _p("badrothenfelde:1", "Thomas Eickhorst", "Bündnis 90 / Die Grünen"),
        _p("badrothenfelde:2", "Thomas Eickhorst", "Bündnis 90/ Die Grünen"),
    ])
    assert len(groups) == 1
    assert {m["id"] for m in groups[0]["members"]} == {
        "badrothenfelde:1", "badrothenfelde:2"}


def test_angezeigte_fraktion_bleibt_der_originalwert():
    groups = person_merge.merge_persons([
        _p("badrothenfelde:1", "Thomas Eickhorst", "Bündnis 90 / Die Grünen"),
        _p("badrothenfelde:2", "Thomas Eickhorst", "Bündnis 90/ Die Grünen"),
    ])
    assert {m["fraktion"] for m in groups[0]["members"]} == {
        "Bündnis 90 / Die Grünen", "Bündnis 90/ Die Grünen"}


def test_bindestrich_und_mehrfach_leerzeichen_ebenso():
    assert person_merge._norm_frak("CDU - Fraktion") == person_merge._norm_frak("CDU-Fraktion")
    assert person_merge._norm_frak("SPD  Fraktion") == person_merge._norm_frak("SPD Fraktion")


def test_profil_zeigt_die_fraktion_nur_einmal():
    """Sonst waere der Fix nur halb: Person zusammengefuehrt, aber zwei
    Fraktions-Chips, die dasselbe sagen ("Bündnis 90 / Die Grünen" und
    "Bündnis 90/ Die Grünen"). Angezeigt wird eine der Originalschreibweisen —
    hier wird kein Name erfunden."""
    import s3personen
    import store
    conn = store.connect(":memory:")
    store.init_db(conn)
    for sid, frak in (("1", "Bündnis 90 / Die Grünen"), ("2", "Bündnis 90/ Die Grünen")):
        store.upsert_person(conn, {"slug": "badrothenfelde", "stadt": "Bad Rothenfelde",
                                   "quelle": "session", "source_id": sid,
                                   "name": "Thomas Eickhorst", "fraktion": frak})
    conn.commit()
    res = s3personen.build_from_db(conn)
    assert len(res["index"]) == 1
    assert res["index"][0]["fraktionen"] == ["Bündnis 90 / Die Grünen"]
    assert res["profiles"][0]["fraktionen"] == ["Bündnis 90 / Die Grünen"]


def test_verschiedene_fraktionen_bleiben_verschieden():
    """Die Normalisierung darf nicht alles zusammenwerfen."""
    assert person_merge._norm_frak("CDU") != person_merge._norm_frak("SPD")
    groups = person_merge.merge_persons([
        _p("melle:1", "Anna Weber", "CDU"),
        _p("melle:2", "Anna Weber", "SPD"),
    ])
    assert len(groups) == 2
