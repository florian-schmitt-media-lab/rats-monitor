"""Abdeckung je Kommune gegen Invarianten (docs/abdeckung-pruefen.md).

Die typische Lücke wirft nichts: der Personen-Lauf endet grün, und erst eine
Quote je Kommune verrät sie („0 von 24 Bürgermeistern" in einem Amtsportal,
„33 von 46 ohne Fraktion" in einer Gemeinde). Gemessen wird deshalb je
Kommune, und gemeldet wird nur der ÜBERGANG: was beim letzten Lauf galt und
jetzt bricht.
"""
import abdeckung as ab


def _mitglied(name, fraktion="CDU", rolle="Ratsmitglied"):
    return {"name": name, "fraktion": fraktion, "rolle": rolle, "person_ref": None}


def _rat(n, mit_fraktion=None, name="Rat der Gemeinde Melle", **extra):
    mit_fraktion = n if mit_fraktion is None else mit_fraktion
    return {"id": "x:rat", "name": name, "art": "Rat", **extra,
            "mitglieder": [_mitglied(f"Person {i} Muster",
                                     "CDU" if i < mit_fraktion else None)
                           for i in range(n)]}


def _bm(slug, name="Hans Meyer", amt="Bürgermeister"):
    return {"canonical_id": f"p-{name}", "name": name, "quellen": [{"slug": slug}],
            "aemter": [{"amt": amt, "rang": 1, "slug": slug}]}


def _befunde(slug, gremien, profile=(), grenzen=()):
    m = ab.messe([slug], {slug: gremien}, list(profile))[slug]
    return ab.befunde(slug, m, set(grenzen))


# --- Rat -------------------------------------------------------------------

def test_ohne_rat_fehlt_der_rat():
    # Ein nummerierter Name wie „02 - Gemeindevertretung Weidenhof" war „Sonstige": kein Rat,
    # und damit kein einziges Amt, das amt_zu_gremium an ihn hängt.
    gremien = [{"id": "x:1", "name": "Hauptausschuss", "art": "Ausschuss", "mitglieder": []}]
    assert "rat_fehlt" in _befunde("melle", gremien, [_bm("melle")])


def test_ein_aufgeloester_rat_zaehlt_nicht():
    assert "rat_fehlt" in _befunde("melle", [_rat(40, aufgeloest=True)], [_bm("melle")])


def test_ein_gesunder_rat_ist_ohne_befund():
    assert _befunde("melle", [_rat(40)], [_bm("melle")]) == []


# --- Spitzenamt ------------------------------------------------------------

def test_ohne_buergermeister_fehlt_das_spitzenamt():
    assert _befunde("melle", [_rat(40)]) == ["spitzenamt_fehlt"]


def test_belegte_quellengrenze_ist_kein_befund():
    # Schleswig-Holstein: der hauptamtliche Bürgermeister sitzt in keinem
    # Gremium.
    assert _befunde("allrisneti", [_rat(48)], grenzen={"spitzenamt"}) == []


def test_ortsbuergermeister_ist_kein_spitzenamt_der_kommune():
    assert _befunde("melle", [_rat(40)], [_bm("melle", amt="Ortsbürgermeisterin")]) \
        == ["spitzenamt_fehlt"]


def test_das_amt_einer_anderen_kommune_zaehlt_nicht():
    assert _befunde("melle", [_rat(40)], [_bm("bramsche")]) == ["spitzenamt_fehlt"]


def test_oberbuergermeisterin_und_ehrenamtliche_buergermeister_sind_ein_spitzenamt():
    # Eine größere Stadt führt den OB neben ehrenamtlichen Bürgermeistern
    # (Rang 1) oder neben dem „Ersten Bürgermeister". Gezählt wird die höchste Ebene.
    profile = [_bm("oparla", "Tobias Rehbein", "Oberbürgermeister"),
               _bm("oparla", "Anna Eins"), _bm("oparla", "Bernd Zwei"),
               _bm("oparla", "Carla Drei", "Bürgermeisterin")]
    assert _befunde("oparla", [_rat(51)], profile) == []


def test_zwei_buergermeister_einer_gemeinde_sind_ein_befund():
    # Die gelesene Historie macht alte Amtsinhaber zu laufenden (ein
    # Stadtportal). Neben einem Oberbürgermeister fängt das nur `rat_sprung`,
    # denn gezählt wird allein die höchste Ebene.
    profile = [_bm("melle", "Anna Eins"), _bm("melle", "Bernd Zwei")]
    assert _befunde("melle", [_rat(40)], profile) == ["spitzenamt_mehrfach"]


def test_ein_amtsportal_fuehrt_viele_buergermeister():
    # Ein Amt listet die Bürgermeister seiner Mitgliedsgemeinden; erkennbar
    # daran, dass seine Gremien mehr als eine `kommune` nennen. Eine einzige
    # tragen auch Einzelgemeinden.
    profile = [_bm("musterland", "Anna Eins"), _bm("musterland", "Bernd Zwei")]
    gremien = [_rat(9, kommune="Gemeinde Wiesenhof"), _rat(9, kommune="Gemeinde Moorhof")]
    assert _befunde("musterland", gremien, profile) == []
    profile = [_bm("allrisneti", "Anna Eins"), _bm("allrisneti", "Bernd Zwei")]
    assert _befunde("allrisneti", [_rat(48, kommune="Stadt Eschental")], profile) \
        == ["spitzenamt_mehrfach"]


# --- Fraktion je Ratsmitglied ----------------------------------------------

def test_ein_rat_fast_ohne_fraktionen_ist_ein_befund():
    # Ein Fraktions-Parser, der kaum etwas findet: 11 von 46 mit Fraktion.
    assert _befunde("melle", [_rat(46, mit_fraktion=11)], [_bm("melle")]) == ["fraktion_quote"]


def test_einzelne_fraktionslose_sind_normal():
    assert _befunde("melle", [_rat(50, mit_fraktion=42)], [_bm("melle")]) == []


def test_die_quote_gilt_ueber_alle_raete_eines_amts():
    gremien = [_rat(9, 0, kommune="Gemeinde A"), _rat(20, 20, kommune="Gemeinde B")]
    m = ab.messe(["amt"], {"amt": gremien}, [])["amt"]
    assert (m["rat_mitglieder"], m["rat_mit_fraktion"]) == (29, 20)


def test_ein_kleiner_rat_sagt_nichts_ueber_die_quote():
    assert _befunde("melle", [_rat(6, mit_fraktion=0)], [_bm("melle")]) == []


def test_ohne_fraktionen_an_der_quelle_kein_befund():
    # Hilter führt keine Fraktionen (paritaet.QUELLENGRENZEN).
    assert _befunde("hilter", [_rat(26, 0)], [_bm("hilter")], grenzen={"fraktionen"}) == []


# --- Namen -----------------------------------------------------------------

def test_amt_im_namen_und_vertauschte_namen_sind_befunde():
    # Amt im Namen: „Oberbürgermeister Arne Kettler"; rubin Uetersen: „Woschei, Dirk".
    rat = _rat(40)
    rat["mitglieder"] += [_mitglied("Oberbürgermeister Arne Kettler"), _mitglied("Woschei, Dirk")]
    assert _befunde("melle", [rat], [_bm("melle")]) == [
        "name:Oberbürgermeister Arne Kettler", "name:Woschei, Dirk"]


def test_organisation_oder_funktion_im_namen_sind_befunde():
    # Etwa „Jens Harms Heimatverein e.V.": der Verein bzw. die
    # Funktion hängt am Personennamen, oder eine Einrichtung sitzt als Person
    # im Ausschuss.
    rat = _rat(40)
    rat["mitglieder"] += [_mitglied("Henning Lüders Schützenverein"),
                          _mitglied("Oberschule am Markt"),
                          _mitglied("1. Vorsitzender SVM Tom Hagedorn"),
                          _mitglied("Uwe Hartmann Heimatverein e. V.")]
    assert _befunde("melle", [rat], [_bm("melle")]) == [
        "name:1. Vorsitzender SVM Tom Hagedorn",
        "name:Henning Lüders Schützenverein",
        "name:Oberschule am Markt",
        "name:Uwe Hartmann Heimatverein e. V."]


def test_namen_mit_verwechselbaren_endungen_sind_keine_befunde():
    rat = _rat(40)
    rat["mitglieder"] += [_mitglied("Anke Schuler"), _mitglied("Tim Verbandt"),
                          _mitglied("Dr. Hans-Peter von der Schulenburg"),
                          _mitglied("Maria Vereinshof")]
    assert _befunde("melle", [rat], [_bm("melle")]) == []


def test_namenszusaetze_sind_keine_befunde():
    rat = _rat(40)
    rat["mitglieder"] += [_mitglied("Wilhelm Kramer, jun."), _mitglied("Christian Feldmann, MdL")]
    assert _befunde("melle", [rat], [_bm("melle")]) == []


# --- Fraktionsvorsitz ------------------------------------------------------

def _fraktion(name, rollen):
    return {"id": f"x:{name}", "name": name, "art": "Fraktion/Gruppe",
            "mitglieder": [_mitglied(f"Person {i} Muster", rolle=r) for i, r in enumerate(rollen)]}


def test_zwei_fraktionsvorsitzende_sind_ein_befund():
    # Liest der Parser die Historie als laufend, hat eine Fraktion zwei Vorsitze.
    gremien = [_rat(40), _fraktion("SPD-Fraktion", ["Fraktionsvorsitzender", "Fraktionsvorsitzende"])]
    assert _befunde("melle", gremien, [_bm("melle")]) == ["doppelspitze:SPD-Fraktion"]


def test_die_stellvertretung_ist_kein_zweiter_vorsitz():
    gremien = [_rat(40), _fraktion("SPD-Fraktion", ["Fraktionsvorsitzender",
                                                    "stellv. Fraktionsvorsitzende"])]
    assert _befunde("melle", gremien, [_bm("melle")]) == []


def test_eine_belegte_doppelspitze_ist_kein_befund():
    gremien = [_rat(69), _fraktion("CDU-Fraktion", ["Fraktionsvorsitzende/r"] * 2)]
    assert _befunde("lkos", gremien, [_bm("lkos", amt="Landrätin")]) == []


# --- Dubletten -------------------------------------------------------------

def _person(cid, name, slug, fraktion):
    return {"canonical_id": cid, "name": name, "quellen": [{"slug": slug}],
            "fraktionen": [fraktion], "parteien": []}


def test_dieselbe_person_in_kreis_und_gemeinde_ist_ein_befund_der_gemeinde():
    # Ein Name, zweimal im Index.
    profile = [_person("p-1", "Gerda Hollmann", "lkos", "CDU-Fraktion"),
               _person("p-2", "Gerda Hollmann", "badlaer", "CDU")]
    m = ab.messe(["lkos", "badlaer"], {}, profile)
    assert m["badlaer"]["dubletten"] == ["Gerda Hollmann"]
    assert m["lkos"]["dubletten"] == []


def test_gleichnamige_in_nachbargemeinden_sind_zwei_menschen():
    # Zwei gleichnamige Ratsmitglieder in Nachbarkommunen.
    profile = [_person("p-1", "Kai Lorenzen", "musterland", "CDU"),
               _person("p-2", "Kai Lorenzen", "musterhafen", "CDU")]
    m = ab.messe(["musterland", "musterhafen"], {}, profile)
    assert m["musterland"]["dubletten"] == m["musterhafen"]["dubletten"] == []


def _ratsmitglied(cid, name, *sitze):
    """Profil mit laufenden Ratsmandaten, je Sitz (slug, kommune)."""
    return {"canonical_id": cid, "name": name,
            "quellen": [{"slug": s} for s, _ in sitze],
            "mitgliedschaften": [{"slug": s, "kommune": k, "gremium_art": "Rat",
                                  "aktuell": True} for s, k in sitze]}


def test_ratsmandat_in_zwei_nachbarkommunen_ist_ein_befund_beider():
    # Gewählt wird man nur, wo man wohnt. Zwei Räte nebeneinander heißen: der
    # Merge hat zwei Menschen zu einem gemacht, oder der Kommune-Split hängt
    # Amtspersonal an jede Gemeindevertretung.
    profile = [_ratsmitglied("p-1", "Kai Lorenzen", ("musterland", "Gemeinde Ahornwiese"),
                             ("musterhafen", "Stadt Musterhafen")),
               _ratsmitglied("p-2", "Britta Roth", ("amtportal", "Gemeinde Erlenhof"),
                             ("amtportal", "Gemeinde Birkenried"))]
    m = ab.messe(["musterland", "musterhafen", "amtportal"], {}, profile)
    assert m["musterland"]["rat_doppelt"] == m["musterhafen"]["rat_doppelt"] == ["Kai Lorenzen"]
    assert m["amtportal"]["rat_doppelt"] == ["Britta Roth"]
    assert "rat_doppelt:Kai Lorenzen" in ab.befunde("musterhafen", m["musterhafen"], set())


def test_kreistag_und_gemeinderat_sind_ein_mensch():
    profile = [_ratsmitglied("p-1", "Gerda Hollmann", ("lkos", "Landkreis Osnabrück"),
                             ("badlaer", "Gemeinde Bad Laer")),
               _ratsmitglied("p-2", "Anna Amt", ("lindental", "Samtgemeinde Lindental"),
                             ("lindental", "Gemeinde Probeflur"))]
    m = ab.messe(["lkos", "badlaer", "lindental"], {}, profile)
    assert m["lkos"]["rat_doppelt"] == m["badlaer"]["rat_doppelt"] == []
    assert m["lindental"]["rat_doppelt"] == []


def test_ein_beendetes_mandat_zaehlt_nicht():
    p = _ratsmitglied("p-1", "Kai Lorenzen", ("musterland", "Gemeinde Ahornwiese"),
                      ("musterhafen", "Stadt Musterhafen"))
    p["mitgliedschaften"][0]["aktuell"] = False
    assert ab.messe(["musterhafen"], {}, [p])["musterhafen"]["rat_doppelt"] == []


def test_verwaltung_und_gaeste_sind_keine_ratsmitglieder():
    # Manche Portale führen in jeder Gemeindevertretung einen Block „von der
    # Verwaltung", Wangerland „Teilnehmer der Verwaltung", andere Gäste und
    # Protokollführung. Der hauptamtliche
    # Samtgemeindebürgermeister sitzt dagegen kraft Amtes im Rat.
    rat = _rat(10)
    rat["mitglieder"] += [_mitglied(f"Amt Person{i}", None, r) for i, r in enumerate(
        ("Verwaltung", "Teilnehmer der Verwaltung", "Gast, Vertreter Seniorenbeirat",
         "Protokollführer/in", "Schriftführer", "Beratendes Mitglied",
         "Gleichstellungsbeauftragte im", "Kreisseniorenbeirat"))]
    rat["mitglieder"].append(_mitglied("Sabine Spitze", None, "Verwaltung, Samtgemeindebürgermeister"))
    rat["mitglieder"].append(_mitglied("Gerd Beirat", None, "Ratsmitglied"))
    m = ab.messe(["melle"], {"melle": [rat]}, [])["melle"]
    assert (m["rat_mitglieder"], m["rat_mit_fraktion"]) == (12, 10)


def test_verwaltung_in_zwei_gemeindevertretungen_ist_kein_doppeltes_mandat():
    p = _ratsmitglied("p-1", "Britta Roth", ("amtportal", "Gemeinde Erlenhof"),
                      ("amtportal", "Gemeinde Birkenried"))
    for mit in p["mitgliedschaften"]:
        mit["rolle"] = "Verwaltung"
    assert ab.messe(["amtportal"], {}, [p])["amtportal"]["rat_doppelt"] == []


def test_amtsdirektor_in_den_gemeindevertretungen_hat_kein_mandat():
    """Ein Amtsportal führt den hauptamtlichen Amtsdirektor ohne Personenlink in
    jedem seiner Gremien (gr020), auch in allen
    Gemeindevertretungen. Er ist Verwaltung des Amtes, kein Gemeindevertreter."""
    p = _ratsmitglied("p-1", "Stefan Eibenholz", ("allrisneto", "Gemeinde Haferkamp"),
                      ("allrisneto", "Gemeinde Lupinenbüll"))
    for mit in p["mitgliedschaften"]:
        mit["rolle"] = "Amtsdirektor"
    assert ab.messe(["allrisneto"], {}, [p])["allrisneto"]["rat_doppelt"] == []
    rat = _rat(10)
    rat["mitglieder"].append(_mitglied("Stefan Lärchenfeld", None, "Amtsdirektor"))
    m = ab.messe(["melle"], {"melle": [rat]}, [])["melle"]
    assert m["rat_mitglieder"] == 10


def test_ein_belegter_rat_ohne_fraktionen_zaehlt_nicht_zur_quote(monkeypatch):
    # Ein Stadtportal führt für zwei Gemeinden keine Fraktionen; die Stadt
    # selbst bleibt bewacht.

    monkeypatch.setattr(ab, "RAETE_OHNE_FRAKTION", {
        "allrisnetd": {"Gemeindevertretung Mohnhude", "Gemeindevertretung Hafermoor"}})
    gremien = [_rat(20, 0, name="Gemeindevertretung Mohnhude"),
               _rat(20, 0, name="Gemeindevertretung Hafermoor"),
               _rat(30, 30, name="Rat der Stadt Fliederstedt")]
    assert _befunde("allrisnetd", gremien, [_bm("allrisnetd")]) == []
    gremien[2] = _rat(30, 5, name="Rat der Stadt Fliederstedt")
    assert _befunde("allrisnetd", gremien, [_bm("allrisnetd")]) == ["fraktion_quote"]


def test_der_rat_ohne_fraktionen_wird_auch_ueber_die_kommune_erkannt(monkeypatch):
    monkeypatch.setattr(ab, "RAETE_OHNE_FRAKTION", {
        "amtportal": {"Gemeinde Moorkate", "Gemeinde Birkenried"}})
    gremien = [_rat(9, 0, name="Gemeindevertretung", kommune="Gemeinde Birkenried"),
               _rat(9, 9, name="Gemeindevertretung", kommune="Gemeinde Erlenhof")]
    m = ab.messe(["amtportal"], {"amtportal": gremien}, [])["amtportal"]
    assert (m["rat_mitglieder"], m["rat_mit_fraktion"]) == (18, 9)
    assert (m["quote_mitglieder"], m["quote_mit_fraktion"]) == (9, 9)


def test_eine_gemeindeversammlung_zaehlt_nicht_zur_quote():
    # In Gemeinden bis 70 Einwohner ist die Gemeindeversammlung der Rat: alle
    # Wahlberechtigten, keine Fraktionen. Die Gemeindevertretungen daneben bleiben bewacht.
    gremien = [_rat(61, 0, name="Gemeindeversammlung", kommune="Gemeinde Dünenhof"),
               _rat(40, 2, name="Gemeindeversammlung Nesselbüll"),
               _rat(30, 30, name="Gemeindevertretung Mustersiel")]
    m = ab.messe(["sessiong"], {"sessiong": gremien}, [])["sessiong"]
    assert m["rat_mitglieder"] == 131
    assert (m["quote_mitglieder"], m["quote_mit_fraktion"]) == (30, 30)


def test_wilhelmshavens_gruppe_bunt_hat_zwei_sprecher():
    # kp0040?__kgrnr=10335: zweimal „Gruppensprecher", live 2026-09-29.
    assert 'Gruppe "Gemeinsam BUNT"' in ab.DOPPELSPITZEN["wilhelmshaven"]


# --- Vergleich mit dem letzten Lauf ----------------------------------------

def _eintrag(gremien, profile=(), slug="melle"):
    m = ab.messe([slug], {slug: gremien}, list(profile))[slug]
    return {"messung": m, "befunde": ab.befunde(slug, m, set())}


def _neu(alt, gremien, profile=(), slug="melle"):
    e = _eintrag(gremien, profile, slug)
    return ab.vergleiche(alt, e["messung"], e["befunde"])


def test_der_erste_lauf_meldet_nichts():
    # Die bekannten Brüche gehen in den Ausgangsstand, nicht in eine Mail.
    assert _neu(None, [], []) == []


def test_ein_bekannter_bruch_meldet_sich_nicht_erneut():
    alt = _eintrag([_rat(40)])                      # schon letzte Woche ohne Bürgermeister
    assert _neu(alt, [_rat(40)]) == []


def test_ein_neuer_bruch_meldet_sich():
    alt = _eintrag([_rat(40)], [_bm("melle")])
    assert _neu(alt, [_rat(40)]) == ["spitzenamt_fehlt"]


def test_ein_neuer_name_meldet_sich_ein_alter_nicht():
    rat_alt = _rat(40)
    rat_alt["mitglieder"].append(_mitglied("Jens Harms Heimatverein e.V."))
    alt = _eintrag([rat_alt], [_bm("melle")])
    rat_neu = _rat(40)
    rat_neu["mitglieder"] += [_mitglied("Jens Harms Heimatverein e.V."),
                              _mitglied("Woschei, Dirk")]
    assert _neu(alt, [rat_neu], [_bm("melle")]) == ["name:Woschei, Dirk"]


def test_ein_einbruch_der_fraktionsquote_meldet_sich_auch_ueber_der_schwelle():
    alt = _eintrag([_rat(50, 47)], [_bm("melle")])
    assert _neu(alt, [_rat(50, 30)], [_bm("melle")]) == ["fraktion_einbruch"]
    assert _neu(alt, [_rat(50, 40)], [_bm("melle")]) == []


def test_eine_geaenderte_zaehlweise_meldet_keinen_sprung():
    # Zählen Verwaltung und Gäste nicht mehr mit, fällt ein Rat um etliche
    # Köpfe, ohne dass sich an der Quelle etwas tat.
    alt = _eintrag([_rat(38)], [_bm("melle")])
    del alt["messung"]["zaehlung"]
    assert _neu(alt, [_rat(27)], [_bm("melle")]) == []


def test_ein_sprung_der_ratsgroesse_meldet_sich():
    # Beendete Mitgliedschaften als laufend gelesen: der Rat wächst sprunghaft.
    alt = _eintrag([_rat(36)], [_bm("melle")])
    assert _neu(alt, [_rat(44)], [_bm("melle")]) == ["rat_sprung"]
    assert _neu(alt, [_rat(37)], [_bm("melle")]) == []


# --- Wächter nach dem Personen-Lauf ----------------------------------------

import pytest  # noqa: E402
from fake_gcs import FakeBucket  # noqa: E402


@pytest.fixture
def mails(monkeypatch):
    gesendet = []
    monkeypatch.setattr(ab, "_send", lambda to, betreff, html, text:
                        (gesendet.append((betreff, text)), True)[1])
    return gesendet


def _bucket(gremien_json):
    b = FakeBucket()
    b.setze("data/gremien.json", gremien_json)
    return b


def _bm_mit_stadt(slug, stadt):
    p = _bm(slug)
    p["quellen"][0]["stadt"] = stadt
    return p


def test_der_erste_lauf_legt_den_stand_an_und_mailt_nicht(mails):
    b = _bucket({"melle": [_rat(40)]})
    assert ab.waechter(b, [], ["melle"], "2026-10-05", alle=["melle"]) == 0
    assert mails == []
    assert b.json(ab.STAND_KEY)["slugs"]["melle"]["befunde"] == ["spitzenamt_fehlt"]


def test_ein_neuer_bruch_kommt_als_eine_mail_mit_der_kommune(mails):
    b = _bucket({"melle": [_rat(40)], "bramsche": [_rat(39)]})
    profile = [_bm_mit_stadt("melle", "Stadt Melle"), _bm_mit_stadt("bramsche", "Stadt Bramsche")]
    ab.waechter(b, profile, ["melle", "bramsche"], "2026-10-05", alle=["melle", "bramsche"])
    b.setze("data/gremien.json", {"melle": [_rat(40, 10)], "bramsche": [_rat(39, 5)]})
    assert ab.waechter(b, profile, ["melle", "bramsche"], "2026-10-12", alle=["melle", "bramsche"]) == 2
    assert len(mails) == 1
    betreff, text = mails[0]
    assert "Stadt Melle" in betreff and "Stadt Bramsche" in betreff
    assert "10 von 40" in text
    # Gemeldet ist gemeldet: die Folgewoche schweigt.
    assert ab.waechter(b, profile, ["melle", "bramsche"], "2026-10-19", alle=["melle", "bramsche"]) == 0
    assert len(mails) == 1


def test_eine_nicht_zugestellte_mail_kommt_naechste_woche_wieder(monkeypatch):
    b = _bucket({"melle": [_rat(40)]})
    profile = [_bm("melle")]
    ab.waechter(b, profile, ["melle"], "2026-10-05", alle=["melle"])
    b.setze("data/gremien.json", {"melle": [_rat(40, 10)]})
    monkeypatch.setattr(ab, "_send", lambda *a: False)
    assert ab.waechter(b, profile, ["melle"], "2026-10-12", alle=["melle"]) == 1
    monkeypatch.setattr(ab, "_send", lambda *a: True)
    assert ab.waechter(b, profile, ["melle"], "2026-10-19", alle=["melle"]) == 1


def test_eine_nicht_gemessene_kommune_behaelt_ihren_stand(mails):
    b = _bucket({"melle": [_rat(40)]})
    b.setze(ab.STAND_KEY, {"v": 1, "slugs": {"allrisnetj": {"run_ts": "2026-09-01"}}})
    ab.waechter(b, [], ["melle"], "2026-10-05", alle=["melle"])
    assert b.json(ab.STAND_KEY)["slugs"]["allrisnetj"] == {"run_ts": "2026-09-01"}


def test_ein_gesperrtes_portal_wird_nicht_gemessen(mails):
    # Ein gesperrtes Portal (data/portal-sperre.json): kein Rat, weil gesperrt, nicht weil

    # der Parser bricht. Der alte Stand bleibt, bis die Sperre fällt.
    b = _bucket({"melle": [_rat(40)], "allrisnetj": []})
    b.setze("data/portal-sperre.json", {"allrisnetj": {"seit": "2026-09-14T10:00:00+00:00"}})
    b.setze(ab.STAND_KEY, {"v": 1, "slugs": {"allrisnetj": {"run_ts": "2026-09-01"}}})
    ab.waechter(b, [], ["melle", "allrisnetj"], "2026-10-05", alle=["melle", "allrisnetj"])
    assert b.json(ab.STAND_KEY)["slugs"]["allrisnetj"] == {"run_ts": "2026-09-01"}
    assert mails == []


def test_der_waechter_wirft_nie(monkeypatch, mails):
    def kaputt(*a, **kw):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(ab.s3util, "get_json", kaputt)
    assert ab.waechter(FakeBucket(), [], ["melle"], "2026-10-05", alle=["melle"]) == 0


def test_die_quellengrenzen_kommen_aus_paritaet(monkeypatch):
    # Eine Registry für belegte Grenzen, nicht zwei. Das Testportal steht nicht
    # in `paritaet.QUELLENGRENZEN`; sein Eintrag kommt für die Dauer des Tests.
    import paritaet
    monkeypatch.setitem(paritaet.QUELLENGRENZEN, "allrisneti", {"spitzenamt"})
    assert "spitzenamt" in ab._grenzen("allrisneti")
    assert "fraktionen" in ab._grenzen("hilter")
    assert ab._grenzen("melle") == set()


def test_der_personen_lauf_ruft_den_waechter():
    # Wächter über den Wächter: die Verdrahtung darf nicht still verlorengehen.
    import inspect
    import build_personen_all
    assert "abdeckung.waechter(" in inspect.getsource(build_personen_all.run)


def test_ein_teillauf_misst_nicht(mails):
    # `--slug badlaer` sähe nur einen Teil der Profile: Dubletten verschwänden
    # aus dem Stand und kämen im nächsten Voll-Lauf als „neu" zurück.
    b = _bucket({"melle": [_rat(40)]})
    assert ab.waechter(b, [], ["melle"], "2026-10-05", alle=("melle", "bramsche")) == 0
    assert b.json(ab.STAND_KEY) is None


def test_ausgelassene_kommunen_machen_keinen_teillauf(mails):
    # PERSONEN_OHNE=allrisnetj: der Wochenlauf ist trotzdem ein Voll-Lauf.
    b = _bucket({"melle": [_rat(40)]})
    ab.waechter(b, [], ["melle"], "2026-10-05", ausgelassen=("allrisnetj",),
                alle=("melle", "allrisnetj"))
    assert "melle" in b.json(ab.STAND_KEY)["slugs"]


def test_gescrapte_namen_landen_escaped_im_html(monkeypatch):
    # Namen kommen ungefiltert aus fremden RIS; im HTML-Teil der Mail dürfen
    # sie kein Markup werden.
    gesendet = []
    monkeypatch.setattr(ab, "_send", lambda to, betreff, html, text:
                        (gesendet.append(html), True)[1])
    b = _bucket({"melle": [_rat(40)]})
    ab.waechter(b, [_bm("melle")], ["melle"], "2026-10-05", alle=["melle"])
    rat = _rat(40)
    rat["mitglieder"].append(_mitglied('<a href="x">Meyer</a>, Hans'))
    b.setze("data/gremien.json", {"melle": [rat]})
    ab.waechter(b, [_bm("melle")], ["melle"], "2026-10-12", alle=["melle"])
    assert "<a href" not in gesendet[0] and "&lt;a href" in gesendet[0]


# --- Abdeckungs-Halt vor dem Write -----------------------------------------
# Florians Entscheidung 2026-09-29: fällt einer Kommune Rat oder Spitzenamt NEU
# weg, behält sie ihren alten Stand, und es kommt eine Mail.

def test_ein_neu_fehlender_rat_wird_gehalten():
    alt = _eintrag([_rat(40)], [_bm("melle")])
    neu = _eintrag([], [_bm("melle")])
    assert ab.zurueckzuhalten(alt, neu["befunde"]) == ["rat_fehlt"]


def test_ein_neu_fehlendes_spitzenamt_wird_gehalten():
    alt = _eintrag([_rat(40)], [_bm("melle")])
    assert ab.zurueckzuhalten(alt, _eintrag([_rat(40)])["befunde"]) == ["spitzenamt_fehlt"]


def test_ein_bekannter_bruch_wird_nicht_gehalten():
    alt = _eintrag([], [_bm("melle")])
    assert ab.zurueckzuhalten(alt, _eintrag([], [_bm("melle")])["befunde"]) == []


def test_ohne_letzten_stand_wird_nichts_gehalten():
    assert ab.zurueckzuhalten(None, ["rat_fehlt"]) == []
    assert ab.zurueckzuhalten({"run_ts": "2026-09-01"}, ["rat_fehlt"]) == []


def test_andere_brueche_gehen_live_und_meldet_der_waechter():
    alt = _eintrag([_rat(40)], [_bm("melle")])
    assert ab.zurueckzuhalten(alt, _eintrag([_rat(40, 5)], [_bm("melle")])["befunde"]) == []


def test_freigabe_am_job_laesst_eine_kommune_durch():
    # Ein legitimer Wegfall (Bürgermeisteramt nach der Wahl unbesetzt): ein
    # Lauf mit ABDECKUNG_FREIGABE schreibt den frischen Stand.
    assert ab.freigegeben("melle", "bramsche, melle")
    assert ab.freigegeben("melle", "alle")
    assert not ab.freigegeben("melle", "bramsche")
    assert not ab.freigegeben("melle", "")


def test_voll_lauf():
    assert ab.ist_voll_lauf(["melle"], ("allrisnetj",), alle=("melle", "allrisnetj"))
    assert not ab.ist_voll_lauf(["melle"], (), alle=("melle", "bramsche"))


def _gesunder_stand(b, slug="melle"):
    e = _eintrag([_rat(40)], [_bm(slug)], slug)
    b.setze(ab.STAND_KEY, {"v": 1, "slugs": {slug: {"run_ts": "2026-09-28", **e}}})


def test_halte_pruefen_findet_die_kommune_ohne_rat():
    b = FakeBucket()
    _gesunder_stand(b)
    gehalten = ab.halte_pruefen(b, ["melle"], {"melle": []}, [_bm("melle")], env="")
    assert gehalten["melle"]["befunde"] == ["rat_fehlt"]
    assert ab.halte_pruefen(b, ["melle"], {"melle": [_rat(40)]}, [_bm("melle")], env="") == {}


def test_halte_pruefen_ohne_stand_oder_mit_fehler_haelt_nichts(monkeypatch):
    assert ab.halte_pruefen(FakeBucket(), ["melle"], {"melle": []}, [], env="") == {}

    def kaputt(*a, **kw):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(ab.s3util, "get_json", kaputt)
    assert ab.halte_pruefen(FakeBucket(), ["melle"], {"melle": []}, [], env="") == {}


def test_halte_pruefen_respektiert_die_freigabe():
    b = FakeBucket()
    _gesunder_stand(b)
    assert ab.halte_pruefen(b, ["melle"], {"melle": []}, [_bm("melle")], env="melle") == {}


def _gehalten(keys=("rat_fehlt",)):
    return {"melle": {"befunde": list(keys),
                      "messung": ab.messe(["melle"], {"melle": []}, [])["melle"]}}


def test_ein_neuer_halt_kommt_als_mail_und_setzt_den_marker(mails):
    b = FakeBucket()
    _gesunder_stand(b)
    assert ab.halte_melden(b, _gehalten(), {"melle": {"run_ts": "2026-09-21"}},
                           {"melle": "Stadt Melle"}, "2026-10-05")
    betreff, text = mails[0]
    assert "Stadt Melle" in betreff
    assert "2026-09-21" in text and "2026-11-16" in text     # Stand und Frist (56 Tage)
    marker = b.json(ab.STAND_KEY)["slugs"]["melle"]["zurueckgehalten"]
    assert marker == {"seit": "2026-10-05", "run_ts": "2026-10-05", "befunde": ["rat_fehlt"]}
    # Die gesunde Messung bleibt der Ausgangsstand.
    assert b.json(ab.STAND_KEY)["slugs"]["melle"]["befunde"] == []


def test_ein_bekannter_halt_mailt_nicht_erneut_ein_verschaerfter_schon(mails):
    b = FakeBucket()
    _gesunder_stand(b)
    staende = {"melle": {"run_ts": "2026-09-21"}}
    ab.halte_melden(b, _gehalten(), staende, {}, "2026-10-05")
    ab.halte_melden(b, _gehalten(), staende, {}, "2026-10-12")
    assert len(mails) == 1
    marker = b.json(ab.STAND_KEY)["slugs"]["melle"]["zurueckgehalten"]
    assert (marker["seit"], marker["run_ts"]) == ("2026-10-05", "2026-10-12")
    ab.halte_melden(b, _gehalten(("rat_fehlt", "spitzenamt_fehlt")), staende, {}, "2026-10-19")
    assert len(mails) == 2


def test_ein_nicht_zugestellter_halt_setzt_keinen_marker(monkeypatch):
    b = FakeBucket()
    _gesunder_stand(b)
    monkeypatch.setattr(ab, "_send", lambda *a: False)
    assert not ab.halte_melden(b, _gehalten(), {"melle": {"run_ts": "2026-09-21"}}, {}, "2026-10-05")
    assert "zurueckgehalten" not in b.json(ab.STAND_KEY)["slugs"]["melle"]


def test_halte_melden_wirft_nie(monkeypatch, mails):
    def kaputt(*a, **kw):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(ab.s3util, "get_json", kaputt)
    assert ab.halte_melden(FakeBucket(), _gehalten(), {}, {}, "2026-10-05") is False


def test_der_waechter_misst_eine_gehaltene_kommune_nicht(mails):
    b = _bucket({"melle": [_rat(40)]})
    _gesunder_stand(b)
    stand = b.json(ab.STAND_KEY)
    stand["slugs"]["melle"]["zurueckgehalten"] = {"seit": "2026-10-05"}
    b.setze(ab.STAND_KEY, stand)
    ab.waechter(b, [], ["melle"], "2026-10-05", alle=["melle"], zurueckgehalten=["melle"])
    assert b.json(ab.STAND_KEY)["slugs"]["melle"]["zurueckgehalten"] == {"seit": "2026-10-05"}
    # Schreibt die Kommune wieder gesund, ersetzt die Messung den Eintrag samt Marker.
    ab.waechter(b, [_bm("melle")], ["melle"], "2026-10-12", alle=["melle"])
    assert "zurueckgehalten" not in b.json(ab.STAND_KEY)["slugs"]["melle"]
