"""Unbesetzte Sitze und Rollenplatzhalter sind keine Mandatstraeger.

Platzhalter wie `N.N.`, `Oberbürgermeister/in N.N.`, `Gemeindebrandmeister`,
`Schülervertreter/in`, `Lehrervertreter/innen` oder `Elternvertreter/innen`
stehen in manchen RIS als Mitglied im Gremium. Ohne Filter waeren sie in der
Mandatstraegerliste klickbar, suchbar und mitgezaehlt.

Dasselbe gilt fuer einen blossen Nachnamen: veroeffentlicht ein Portal nur
"Frau Kruse", laesst sich der Eintrag weder verlaesslich einer Person zuordnen
noch mit anderen Kommunen zusammenfuehren; er wird deshalb wie ein Platzhalter
behandelt.

Gefiltert wird an der Quelle des Index (`s3personen.load_persons`), damit die
Eintraege aus Liste, Suche UND Zaehler verschwinden.
"""
import person_merge
import s3personen
import store


def test_unbesetzter_sitz():
    assert person_merge.ist_platzhalter("N.N.")
    assert person_merge.ist_platzhalter("N. N.")
    assert person_merge.ist_platzhalter("Oberbürgermeister/in N.N.")


def test_rollen_ohne_person():
    for name in ("Gemeindebrandmeister", "Schülervertreter/in",
                 "Lehrervertreter/innen", "Elternvertreter/innen"):
        assert person_merge.ist_platzhalter(name), name


def test_nachname_ohne_vornamen():
    assert person_merge.ist_platzhalter("Kruse")
    assert person_merge.ist_platzhalter("Brandes")


def test_echte_mandatstraeger_bleiben():
    for name in ("Gesa Tiedemann", "Prof. Dr. h. c. mult. Ilse Kranich",
                 "Dipl.Ing. (FH) Torsten Hilgemann", "Jana K. Albers",
                 "Ortsbrandmeister Ralf Ebeling",
                 "Ottilie Freifrau v. Rabenau",
                 "Petra Beispiel (geb. Muster)"):
        assert not person_merge.ist_platzhalter(name), name


def test_platzhalter_stehen_nicht_im_index():
    conn = store.connect(":memory:")
    store.init_db(conn)
    for sid, name in (("1", "N.N."), ("2", "Gemeindebrandmeister"),
                      ("3", "Gesa Tiedemann")):
        store.upsert_person(conn, {"slug": "oparla", "stadt": "Musterstadt",
                                   "quelle": "oparl", "source_id": sid, "name": name})
    conn.commit()
    res = s3personen.build_from_db(conn)
    assert [e["name"] for e in res["index"]] == ["Gesa Tiedemann"]
    assert [p["name"] for p in res["profiles"]] == ["Gesa Tiedemann"]
    # Auch die Registry fuehrt sie nicht — sie bekommen keine /person/<id>-URL.
    assert list(res["registry"]) == ["oparla:3"]


def test_eine_ziffer_am_wort_ist_kein_mensch():
    """Ein Amtsportal führt „Vertreter Fachbereich1" bis „…5", Gemeinde Sylt
    „N.N.2 Nachwahl 2 muss noch erfolgen".
    Ein Personenname trägt keine Ziffer am Wort; ein vorangestelltes „1." wie in
    „1. Vorsitzende Emilia Kranz" steht dagegen frei und bleibt."""
    assert person_merge.ist_platzhalter("Vertreter Fachbereich2")
    assert person_merge.ist_platzhalter("N.N.2 Nachwahl 2 muss noch erfolgen")
    assert not person_merge.ist_platzhalter("1. Vorsitzende Emilia Kranz")
    assert not person_merge.ist_platzhalter("Anna Weber")


def test_mehrere_kommas_werden_nicht_getauscht():
    """Ein Amtsportal (Verbandsversammlung eines Zweckverbandes) schreibt „Ole Sievers Fauna, Flora, Wild
    Musterwerder e.V." in die Namensspalte. Der Tausch „Nachname, Vorname" am
    ersten Komma machte daraus „Flora, Wild Musterwerder e.V. Ole Sievers
    Fauna". Getauscht wird nur die eindeutige Form mit genau einem Komma."""
    assert person_merge.display_name("Ole Sievers Fauna, Flora, Wild Musterwerder e.V.") == \
        "Ole Sievers Fauna, Flora, Wild Musterwerder e.V."
    assert person_merge.display_name("Meyer, Anna") == "Anna Meyer"
    assert person_merge.display_name("von Eichen und Linden, Eckhard") == "Eckhard von Eichen und Linden"


def test_ein_datum_im_namen_ist_kein_platzhalter():
    assert not person_merge.ist_platzhalter("Anna Weber (bis 31.10.2026)")
