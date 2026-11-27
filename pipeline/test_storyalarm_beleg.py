"""Beleg-Parser des Storyalarms gegen Abstimmungssätze.

Die Fixture (tests/fixtures/storyalarm-belege.json) hat die Form des
Live-Artefakts `data/beschluss-status.json`. Die Zahlenform kommt als Auszug
erlaubter Portale (Melle, Amt Landschaft Sylt, Landkreis Osnabrück, Bad
Rothenfelde, Georgsmarienhütte, Amt Itzehoe-Land). Die Akteursform und die
Klammerform „Ja-Stimme(n)“ liefert die erfundene Kommune `musterstadt`: Sätze,
Personen, Fraktionen, Daten und Kennungen sind für diese Tests formuliert. Die
erwarteten Werte stehen hier von Hand, gelesen aus dem Beleg, nicht aus dem
Parser abgeleitet.
"""
import json
import pathlib

import storyalarm_beleg as sb

FIXTURE = json.loads((pathlib.Path(__file__).parent / "tests" / "fixtures"
                      / "storyalarm-belege.json").read_text(encoding="utf-8"))["status"]


def _beleg(vid):
    return FIXTURE[vid]["beleg"]


def _namen(akteure, art=None):
    return [a["name"] for a in akteure if art is None or a["art"] == art]


# --- Normalisierung: PDF-Artefakte, die sonst Namen zerreißen ----------------

def test_weicher_trennstrich_mit_umbruch_wird_zusammengezogen():
    # "Herrn Sonn\xad berg": ohne Normalisierung fehlt Sonnberg.
    assert "Herrn Sonnberg" in sb.normalisiere(_beleg("musterstadt:a04"))
    assert "Bürgermeister" in sb.normalisiere(_beleg("musterstadt:a05"))
    assert "angenommen" in sb.normalisiere(_beleg("musterstadt:a15"))


def test_seitenkopf_mitten_im_namen_wird_entfernt():
    # "Frau Hasel- Protokoll über die Sitzung … Seite: 11/27 hoff"
    text = sb.normalisiere(_beleg("musterstadt:a06"))
    assert "Frau Haselhoff" in text
    assert "Seite" not in text and "Protokoll über" not in text


def test_seitenkopf_vor_dem_ergebnis_wird_entfernt():
    # Die kurze Form „Sitzung des … vom 26.09.2023 4/15“.
    text = sb.normalisiere(_beleg("musterstadt:a07"))
    assert text.startswith("Abstimmungsergebnis: Einstimmig bei Enthaltung")


def test_zeilenumbruch_trennung_bleibt_bei_aufzaehlungen_stehen():
    assert sb.normalisiere("Planungs- und Baukosten") == "Planungs- und Baukosten"
    assert sb.normalisiere("Ent- haltung") == "Enthaltung"


def test_fehlender_bindestrich_vor_fraktion_wird_ergaenzt():
    assert "JL-Fraktion" in sb.normalisiere(_beleg("musterstadt:a03"))


# --- Akteursform (Musterstadt) -----------------------------------------------

def test_fraktion_und_vier_personen_im_gegenteil():
    p = sb.parse(_beleg("musterstadt:a01"))
    assert p["form"] == "akteure"
    (seg,) = p["segmente"]
    assert seg["ergebnis"] == "angenommen"
    assert _namen(seg["gegen"], "person") == [
        "Wiesenkamp", "Ulmenbrook", "Krähenfeld", "Erlenbach-Sturm"]
    assert [a["text"] for a in seg["gegen"] if a["art"] == "fraktion"] == ["Fraktion Stadtliste"]
    assert seg["enthaltung"] == []
    assert p["rest_unparsed"] is False


def test_ziffern_werden_getrennt_ausgewertet():
    p = sb.parse(_beleg("musterstadt:a02"))
    assert [s["ziffer"] for s in p["segmente"]] == ["2 und 4", "1 und 3"]
    z24, z13 = p["segmente"]
    assert _namen(z24["gegen"], "person") == ["Sonnberg", "Haselhoff"]
    assert [a["art"] for a in z24["gegen"]].count("amt") == 1
    assert z13["gegen"] == []
    assert _namen(z13["enthaltung"], "person") == ["Haselhoff"]
    assert [a["art"] for a in z13["enthaltung"]] == ["person", "amt"]


def test_plural_fraktionen_verteilen_sich_auf_die_folgenden_namen():
    p = sb.parse(_beleg("musterstadt:a08"))
    (seg,) = p["segmente"]
    assert [a["text"] for a in seg["gegen"]] == ["Birkholt", "Fraktion Liste Linde"]
    assert [a["text"] for a in seg["enthaltung"]] == [
        "Fraktion Stadtliste", "Fraktion Junge Liste", "Gruppe Ahorn/Birke"]


def test_ratsmitglieder_liste_ohne_anrede_sind_personen():
    p = sb.parse(_beleg("musterstadt:a09"))
    (seg,) = p["segmente"]
    assert seg["ziffer"] == "3"
    assert _namen(seg["gegen"], "person") == [
        "Tannhäuser", "Möwenfeld", "Krähenfeld", "Ulmenbrook"]
    assert _namen(seg["enthaltung"], "person") == ["Wiesenkamp"]


def test_name_ueber_den_seitenkopf_hinweg_gefunden():
    p = sb.parse(_beleg("musterstadt:a06"))
    assert "Haselhoff" in _namen(p["segmente"][0]["gegen"], "person")


def test_titel_wird_vom_namen_getrennt():
    p = sb.parse(_beleg("musterstadt:a10"))
    (seg,) = p["segmente"]
    assert _namen(seg["gegen"], "person") == ["Sonnberg", "Erlenbach-Sturm"]
    assert _namen(seg["enthaltung"], "person") == ["Möwenfeld"]


def test_buergermeister_mit_namen_ist_ein_amt():
    p = sb.parse(_beleg("musterstadt:a11"))
    arten = [a["art"] for a in p["segmente"][0]["gegen"]]
    assert arten.count("amt") == 1
    assert "Ellerbrock" not in _namen(p["segmente"][0]["gegen"], "person")


def test_abgelehnt_gegen_die_stimmen_ist_der_unterlegene_teil():
    p = sb.parse(_beleg("musterstadt:a12"))
    (seg,) = p["segmente"]
    assert seg["ergebnis"] == "abgelehnt"
    assert [a["text"] for a in seg["gegen"]] == [
        "Fraktion Liste Linde", "JL-Fraktion", "Fraktion Stadtliste"]


def test_ausschuss_formulierung_gegen_nach_dem_ergebnis():
    p = sb.parse(_beleg("musterstadt:a13"))
    (seg,) = p["segmente"]
    assert seg["ergebnis"] == "angenommen"
    assert [a["art"] for a in seg["gegen"]] == ["fraktion"]


def test_einstimmig_ohne_namen_ist_verstanden_aber_ohne_akteure():
    p = sb.parse(_beleg("musterstadt:a14"))
    assert p["form"] == "akteure"
    assert p["segmente"][0]["mehrheit"] == "einstimmig"
    assert p["segmente"][0]["gegen"] == [] and p["segmente"][0]["enthaltung"] == []


def test_beschlusstext_vor_dem_ergebnis_wird_nicht_als_akteur_gelesen():
    # a14 trägt einen Beschlusstext mit Großbuchstaben vor dem Ergebnis.
    assert sb.parse(_beleg("musterstadt:a14"))["rest_unparsed"] is False


def test_beleg_ohne_abstimmung_ist_form_keine():
    p = sb.parse("Der Vorsitzende dankt der Verwaltung für den Bericht; "
                 "Rückfragen aus dem Ausschuss gibt es keine.")
    assert p["form"] == "keine"
    assert p["segmente"] == []


def test_unbekanntes_wort_im_gegenteil_zaehlt_als_rest():
    p = sb.parse("Abstimmungsergebnis: Mehrheitlich gegen die Stimmen der "
                 "Bürgerinitiative Talaue angenommen")
    assert p["rest_unparsed"] is True



# --- Zahlenform ----------------------------------------------------------

def _zahlen(vid):
    p = sb.parse(_beleg(vid))
    assert p["form"] == "zahlen", (vid, p)
    s = p["segmente"][0]
    return s["ja"], s["nein"], s["enth"]


def test_zahlen_melle_mit_x():
    assert _zahlen("melle:15493") == (6, 5, None)


def test_zahlen_melle_mit_zahlwort():
    assert _zahlen("melle:14182") == (23, 13, 2)
    assert _zahlen("melle:13055") == (16, 15, 2)
    assert _zahlen("melle:11797") == (29, 2, 1)


def test_zahlen_melle_gegenstimme_und_jastimmen_ohne_bindestrich():
    assert _zahlen("melle:12049") == (12, 1, None)
    assert _zahlen("melle:11924") == (4, 9, None)


def test_zahlen_klammerform():
    assert _zahlen("musterstadt:k01") == (8, 3, 1)
    assert _zahlen("musterstadt:k02") == (0, 21, 4)


def test_zahlen_weitere_schreibweisen():
    assert _zahlen("badrothenfelde:1356") == (12, 5, 3)        # „Jastimmen“, „Neinstimmen“
    assert _zahlen("georgsmarienhuette:22056") == (30, 1, 5)   # „einer Nein-Stimme“
    assert _zahlen("itzehoeland:6485") == (20, 2, None)        # Klammer mit Strich, ohne Enthaltung


def test_zahlen_sylt_tabellen_varianten():
    assert _zahlen("amtsylt:2026031706100019") == (11, 2, 0)
    assert _zahlen("amtsylt:2026042905100008") == (8, 2, 0)
    assert _zahlen("amtsylt:2026141203100004") == (12, 2, 0)


def test_zahlen_landkreis_doppelpunkt_tabelle():
    assert _zahlen("lkos:3615") == (5, 8, 0)
    assert _zahlen("lkos:3596") == (3, 9, 3)
    assert _zahlen("lkos:4010") == (9, 5, 1)


def test_mehrheitlich_ohne_zahlen_ist_keine_zahlenform():
    p = sb.parse(_beleg("amtsylt:2026042104100005"))
    assert p["form"] != "zahlen"
