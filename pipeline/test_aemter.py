"""Aus einer RIS-Rolle wird ein Amt — oder eben keins.

Die Funktion einer Person steht im RIS längst da: als `rolle` an der
Mitgliedschaft ("Bürgermeisterin" an Gesa Tiedemanns Rats-Mitgliedschaft).
Sichtbar war sie bisher nur tief unten in der Gremien-Tabelle des Dossiers,
zwischen 30 Zeilen "Ausschussmitglied". Dieses Modul entscheidet, welche Rollen
ein AMT sind (etwas, das oben neben den Namen gehört) und welche der ganz
normale Sitz im Gremium sind.
"""
import aemter


def _amt(rolle, art=None, gender=None):
    return aemter.amt(rolle, art, gender)


# --- Spitzenämter ---------------------------------------------------------

def test_oberbuergermeisterin_ist_das_hoechste_amt():
    a = _amt("Bürgermeisterin")
    assert a["rang"] == aemter.RANG_SPITZE
    assert a["amt"] == "Bürgermeisterin"


def test_landraetin_und_buergermeister_sind_spitzenaemter():
    for rolle in ("Landrätin", "Bürgermeister", "Samtgemeindebürgermeister",
                  "Ortsbürgermeister", "Ortsvorsteher/in"):
        assert _amt(rolle)["rang"] == aemter.RANG_SPITZE, rolle


def test_stellvertretung_eines_spitzenamts_zaehlt_eine_stufe_tiefer():
    """Ein stellv. Bürgermeister ist ein Amt, aber nicht das Amt."""
    for rolle in ("stellv. Bürgermeister", "1. stellv. Bürgermeister",
                  "stv. Ortsbürgermeister", "stellvertretender Bürgermeister",
                  "2. Stellvertretender Bürgermeister", "Stellvertretende Landrätin"):
        assert _amt(rolle)["rang"] == aemter.RANG_SPITZE_STV, rolle


# --- Vorsitze -------------------------------------------------------------

def test_ratsvorsitz_steht_ueber_dem_fraktionsvorsitz():
    assert _amt("Ratsvorsitzender")["rang"] == aemter.RANG_RATSVORSITZ
    assert _amt("Vorsitzender des Kreistages")["rang"] == aemter.RANG_RATSVORSITZ
    assert _amt("Fraktionsvorsitzender")["rang"] == aemter.RANG_FRAKTIONSVORSITZ
    assert _amt("Gruppenvorsitzende/r")["rang"] == aemter.RANG_FRAKTIONSVORSITZ
    assert _amt("Fraktionssprecher")["rang"] == aemter.RANG_FRAKTIONSVORSITZ
    assert _amt("Ausschussvorsitzende")["rang"] == aemter.RANG_AUSSCHUSSVORSITZ


def test_kreispraesident_ist_der_kreistagsvorsitz():
    """Schleswig-Holstein: der Kreispräsident leitet den Kreistag, wie der
    Bürgervorsteher die Stadtvertretung. Seine Vertretung ist wie dort kein
    Amt."""
    for rolle in ("Kreispräsident", "Kreispräsidentin"):
        assert _amt(rolle, "Rat") == {"rang": aemter.RANG_RATSVORSITZ, "amt": rolle,
                                      "generisch": False}, rolle
    assert _amt("Kreispräsident", "Sonstige")["rang"] == aemter.RANG_RATSVORSITZ
    for rolle in ("1. stellv. Kreispräsident/in", "2. Stellv. Kreispräsidentin"):
        assert _amt(rolle, "Rat") is None, rolle


def test_blosses_vorsitz_wird_ueber_die_gremienart_eingeordnet():
    """Die Hälfte der RIS schreibt nur "Vorsitz" in die Spalte.

    Das ist im Rat der Ratsvorsitz und im Ausschuss der Ausschussvorsitz —
    ohne die Gremienart wäre beides nicht zu unterscheiden."""
    assert _amt("Vorsitz", "Rat")["rang"] == aemter.RANG_RATSVORSITZ
    assert _amt("Vorsitz", "Ortsrat")["rang"] == aemter.RANG_RATSVORSITZ
    assert _amt("Vorsitzende/r", "Fraktion/Gruppe")["rang"] == aemter.RANG_FRAKTIONSVORSITZ
    assert _amt("Vorsitzender", "Ausschuss")["rang"] == aemter.RANG_AUSSCHUSSVORSITZ
    assert _amt("Vorsitzende/r", "Sonstige")["rang"] == aemter.RANG_AUSSCHUSSVORSITZ
    assert _amt("Vorsitz", None)["rang"] == aemter.RANG_AUSSCHUSSVORSITZ


def test_stellvertretender_vorsitz_ist_kein_amt():
    """Nur bei den Spitzenämtern zählt die Vertretung mit; ein stellv.
    Ausschussvorsitz ist der Normalfall und stünde 38-mal im Bestand."""
    for rolle in ("stellv. Ausschussvorsitzender", "Stellvertretender Vorsitzender",
                  "stellv. Fraktionsvorsitzende/r", "2. Stellv. Ratsvorsitzender",
                  "Stellvertretende/r Ausschussvo",
                  # Manche Portale schreiben die Ordnungszahl ohne Leerzeichen an
                  # „stellv." — so stand je Fraktion ein zweiter Vorsitzender da.
                  "1.stellv. Fraktionsvorsitzender", "2.Stv. Ausschussvorsitzende",
                  # Weitere Schreibweisen aus dem Bestand: die
                  # Stellvertretung steht nicht immer am Anfang und nicht
                  # immer als „stellv.".
                  "stell. Ausschussvorsitzender", "stellvertr. Vorsitzende",
                  "Gremienmitglied (Stellv. Vorsitz)", "II. stellv. Ratsvorsitzende",
                  "Stadtverordnete/r / 2. stellv. Vorsitzende/r",
                  "Bürgerverteter/1. stellv. Aufsichtsratsvorsitzender"):
        assert _amt(rolle) is None, rolle


# --- Kein Amt -------------------------------------------------------------

def test_der_normale_sitz_im_gremium_ist_kein_amt():
    for rolle in ("Mitglied", "Ausschussmitglied", "Ratsmitglied", "Fraktionsmitglied",
                  "Ordentliches Mitglied", "Kreistagsmitglied", "beratendes Mitglied",
                  "Aufsichtsratsmitglied", "Beigeordneter", "Grundmandat",
                  "Ausschussmitglied ohne Stimmrecht", "Verwaltung", "Ratsherr",
                  "Gemeindebrandmeister", "Schriftführer", "Sachverständige",
                  "Elternvertreter/in", "", None):
        assert _amt(rolle) is None, rolle


# --- Mehrteilige Rollen ---------------------------------------------------

def test_bei_mehreren_rollen_in_einer_zelle_gewinnt_die_hoechste():
    """s3gremien fasst Rollen kommagetrennt zusammen, und einzelne RIS liefern
    sie schon so ("Mitglied, Ortsbürgermeister")."""
    a = _amt("Mitglied, Ortsbürgermeister")
    assert a["rang"] == aemter.RANG_SPITZE and a["amt"] == "Ortsbürgermeister"
    b = _amt("Ausschussmitglied, Ausschussvorsitzender")
    assert b["amt"] == "Ausschussvorsitzender"


# --- Beschriftung ---------------------------------------------------------

def test_schraegstrichform_wird_nach_geschlecht_aufgeloest():
    """"Vorsitzende/r" als Chip neben einem Namen sieht unfertig aus. Das
    Geschlecht steht im Profil (OParl `gender`), also wird die Form aufgelöst —
    aber nur dann; ohne Angabe bleibt die Schreibweise der Quelle stehen."""
    assert _amt("Vorsitzende/r", "Rat", "female")["amt"] == "Vorsitzende"
    assert _amt("Vorsitzende/r", "Rat", "male")["amt"] == "Vorsitzender"
    assert _amt("Bürgermeister/in", None, "female")["amt"] == "Bürgermeisterin"
    assert _amt("Bürgermeister/in", None, "male")["amt"] == "Bürgermeister"
    assert _amt("Ratsvorsitzende*r", None, "female")["amt"] == "Ratsvorsitzende"
    assert _amt("Vorsitzende/r", "Rat", None)["amt"] == "Vorsitzende/r"


def test_sitzkategorie_faellt_aus_der_beschriftung():
    """Bad Essen schreibt die Einwohnerklasse des Ortsteils in die Rolle."""
    assert _amt("Ortsbürgermeister/in bis 2500", None, "male")["amt"] == "Ortsbürgermeister"
    assert _amt("Ortsbürgermeister/in ab 2500")["amt"] == "Ortsbürgermeister/in"


# --- Ableitung aus den Mitgliedschaften -----------------------------------

def _m(rolle, gremium="Rat der Stadt Musterstadt", art="Rat", aktuell=True,
       stadt="Musterstadt", slug="oparla"):
    return {"rolle": rolle, "gremium_name": gremium, "gremium_art": art,
            "aktuell": aktuell, "stadt": stadt, "slug": slug}


def test_nur_laufende_mitgliedschaften_zaehlen():
    """Musterstadt liefert die Historie bis 1996 zurück — ein 2019 beendetes
    Amt gehört nicht neben den heutigen Namen."""
    assert aemter.aus_mitgliedschaften([_m("Bürgermeisterin", aktuell=False)]) == []


def test_dasselbe_amt_in_mehreren_gremien_steht_nur_einmal():
    """Gesa Tiedemann ist in drei Gremien als "Bürgermeisterin" geführt."""
    res = aemter.aus_mitgliedschaften([
        _m("Bürgermeisterin", "Rat der Stadt Musterstadt"),
        _m("Bürgermeisterin", "Zweckverbandsversammlung Sparkasse", "Sonstige"),
        _m("Bürgermeisterin", "ohne Fraktion", "Fraktion/Gruppe"),
    ])
    assert [e["amt"] for e in res] == ["Bürgermeisterin"]
    # Und ohne Gremium: „Bürgermeisterin" sagt für sich, was es ist —
    # „… · Rat der Stadt Musterstadt" wäre nur Beiwerk.
    assert res[0]["gremium"] is None


def test_aemter_kommen_nach_rang_sortiert():
    res = aemter.aus_mitgliedschaften([
        _m("Ausschussvorsitzende", "Verwaltungsausschuss", "Verwaltungsausschuss"),
        _m("Ausschussmitglied", "Finanzausschuss", "Ausschuss"),
        _m("Bürgermeisterin", "Rat der Stadt Musterstadt"),
    ])
    assert [e["amt"] for e in res] == ["Bürgermeisterin", "Ausschussvorsitzende"]
    assert res[0]["rang"] < res[1]["rang"]
    assert res[1]["gremium"] == "Verwaltungsausschuss"


def test_jede_kommune_bekommt_ihr_eigenes_amt():
    """Ein zusammengeführtes Profil kann in zwei Kommunen sitzen."""
    res = aemter.aus_mitgliedschaften([
        _m("Ausschussvorsitzender", "Kreisausschuss", "Ausschuss",
           stadt="Landkreis Osnabrück", slug="lkos"),
        _m("Bürgermeister", "Gemeinderat", "Rat", stadt="Beispielwald", slug="beispielwald"),
    ])
    assert {e["stadt"]: e["amt"] for e in res} == {
        "Beispielwald": "Bürgermeister", "Landkreis Osnabrück": "Ausschussvorsitzender"}


def test_je_kommune_bleibt_das_hoechste_amt_uebrig():
    res = aemter.je_kommune([
        {"amt": "Ausschussvorsitzende", "rang": aemter.RANG_AUSSCHUSSVORSITZ,
         "stadt": "Musterstadt", "gremium": "Verwaltungsausschuss"},
        {"amt": "Bürgermeisterin", "rang": aemter.RANG_SPITZE,
         "stadt": "Musterstadt", "gremium": "Rat der Stadt Musterstadt"},
    ])
    assert res == {"Musterstadt": {"amt": "Bürgermeisterin", "rang": aemter.RANG_SPITZE}}


def test_die_stellvertretung_ueberlebt_die_kommaliste():
    """`s3gremien` fügt Rollen mit ", " zusammen — das führende Leerzeichen
    darf die Stellvertretung nicht verschlucken, sonst wird aus einem stellv.
    Bürgermeister der Bürgermeister."""
    assert _amt("Mitglied, stv. Bürgermeister")["rang"] == aemter.RANG_SPITZE_STV
    assert _amt("Ausschussmitglied, stellv. Ausschussvorsitzender") is None


def test_die_aufzaehlung_der_ortsteile_bleibt_ganz():
    """Aurich (SessionNet) nennt den Bezirk im Amt, kommagetrennt: am Komma
    zerlegt hieße der Ortsbürgermeister dreier Ortsteile nur noch der von
    Dietrichsfeld."""
    a = _amt("Ordentliches Mitglied, Ortsbürgermeister der Ortsteile "
             "Dietrichsfeld, Pfalzdorf und Plaggenburg")
    assert a["amt"] == "Ortsbürgermeister der Ortsteile Dietrichsfeld, Pfalzdorf und Plaggenburg"
    b = _amt("Ordentliches Mitglied, stv. Ortsbürgermeisterin der Ortsteile "
             "Langefeld, Middels und Spekendorf")
    assert b["amt"] == "stv. Ortsbürgermeisterin der Ortsteile Langefeld, Middels und Spekendorf"
    assert b["rang"] == aemter.RANG_SPITZE_STV
    # Die Kommaliste der Rollen trennt weiter: dahinter eine eigene Rolle.
    c = _amt("Ortsbürgermeister der Ortsteile Brockzetel und Wiesens, Mitglied")
    assert c["amt"] == "Ortsbürgermeister der Ortsteile Brockzetel und Wiesens"
    # Endet die Rolle auf dem Plural, ist nichts offen: die nächste Rolle
    # bleibt eine eigene.
    assert aemter.rollen("Vertreter der Städte und Gemeinden, Vorsitzender") == [
        "Vertreter der Städte und Gemeinden", " Vorsitzender"]


# --- Wann der Gremiumsname mitmuss --------------------------------------

def test_ein_generischer_vorsitz_nimmt_das_gremium_mit():
    """„Vorsitz" allein sagt nichts — Glandorf hat sieben Ortsräte."""
    res = aemter.aus_mitgliedschaften([_m("Vorsitz", "Ortsrat Sudendorf", "Ortsrat")])
    assert res[0]["gremium"] == "Ortsrat Sudendorf"


def test_ein_ausschussvorsitz_nimmt_das_gremium_mit():
    res = aemter.aus_mitgliedschaften([
        _m("Ausschussvorsitzender", "Ausschuss für Bauen", "Ausschuss")])
    assert res[0]["gremium"] == "Ausschuss für Bauen"


def test_ein_sprechendes_amt_braucht_kein_gremium():
    """Die Kommune steht ohnehin als eigener Chip daneben."""
    for rolle, gremium, art in [("Bürgermeisterin", "Rat der Stadt Musterstadt", "Rat"),
                                ("Ratsvorsitzender", "Stadtrat", "Rat"),
                                ("Fraktionsvorsitzender", "CDU-Fraktion", "Fraktion/Gruppe")]:
        res = aemter.aus_mitgliedschaften([_m(rolle, gremium, art)])
        assert res[0]["gremium"] is None, rolle


def test_derselbe_generische_vorsitz_in_zwei_gremien_bleibt_zweimal_stehen():
    """Sonst verschwände einer der beiden Ortsratsvorsitze spurlos."""
    res = aemter.aus_mitgliedschaften([
        _m("Vorsitz", "Ortsrat Sudendorf", "Ortsrat"),
        _m("Vorsitz", "Ortsrat Schwege", "Ortsrat"),
    ])
    assert sorted(e["gremium"] for e in res) == ["Ortsrat Schwege", "Ortsrat Sudendorf"]


def test_ein_ehemaliges_amt_ist_kein_amt():
    """„Bürgermeister a. D. Hans Meyer" trüge sonst den Chip „Bürgermeister a."
    — eine Falschbehauptung über eine reale Person, und dazu verstümmelt.
    `_SPITZE` matcht als Substring, deshalb schlägt auch „Altbürgermeister" an."""
    for rolle in ("Bürgermeister a. D.", "Bürgermeister a.D.", "Altbürgermeister",
                  "Altortsbürgermeisterin", "ehem. Bürgermeister"):
        assert aemter.amt(rolle) is None, rolle
    assert aemter.amt_aus_name("Bürgermeister a. D. Hans Meyer") is None
    assert aemter.amt_aus_name("Altbürgermeister Hans Meyer") is None
    # Der amtierende bleibt selbstverständlich
    assert aemter.amt_aus_name("Bürgermeisterin Dagmar Bahlo") == "Bürgermeisterin"


def test_der_alterspraesident_bleibt_unangetastet():
    """Nicht jedes Wort mit „alt" am Anfang ist ein Ehemaligen-Hinweis."""
    assert aemter.amt("Altersvorsitzender", "Rat")["rang"] == aemter.RANG_RATSVORSITZ


def test_ein_abgegebener_vorsitz_ist_kein_amt():
    """Kreistag eines Landkreises (session-m.example.org/kp0040.asp?__kgrnr=1): der
    Vorgänger trägt „Ordentliches Mitglied, Vorsitz abgegeben am 14.05.2025",
    der Nachfolger „Vorsitzender, Vorsitz übernommen am 14.05.2025". Ohne ein
    ranghöheres Amt stünde „Vorsitz abgegeben am …" als Chip am Namen."""
    assert _amt("Ordentliches Mitglied, Vorsitz abgegeben am 14.05.2025", "Rat") is None
    assert not aemter.ist_vorsitz("Ordentliches Mitglied, Vorsitz abgegeben am 14.05.2025",
                                  "Rat")
    assert _amt("Vorsitzender, Vorsitz übernommen am 14.05.2025", "Rat")["rang"] \
        == aemter.RANG_RATSVORSITZ


def test_ein_gast_fuehrt_nicht_den_vorsitz_des_gremiums():
    """Ein Amtsportal: Vereins- und
    Elternbeiratsvorsitzende sitzen als Gast oder beratendes Mitglied im
    Ausschuss. „Vorsitzender TSV" nennt ihren Verein, nicht den Ausschuss;
    als Amt darf es nicht am Namen stehen. Ein Spitzenamt bleibt:
    ein Bürgermeister als Gast ist Bürgermeister."""
    for rolle in ("Gast, Vorsitzender TSV", "Gast, Elternbeiratsvorsitzende",
                  "Beratendes Mitglied, Vorsitzende Elternbeirat Grundschule Lindendorf",
                  "Museumsverein, Vorsitzender des Museumsvereins"):
        assert _amt(rolle, "Ausschuss") is None, rolle
        assert not aemter.ist_vorsitz(rolle, "Ausschuss"), rolle
    assert _amt("Gast, Bürgermeister", "Ausschuss")["rang"] == aemter.RANG_SPITZE
    # Für den Verein im Gremium, aber ohne Zusatz: der Vorsitz DES Gremiums.
    assert _amt("Museumsverein, Vorsitzender", "Ausschuss")["rang"] \
        == aemter.RANG_AUSSCHUSSVORSITZ
    assert _amt("Fraktionsvorsitzender Vereinigte Liste", "Fraktion/Gruppe")["rang"] \
        == aemter.RANG_FRAKTIONSVORSITZ
    assert _amt("Mitglied, Vorsitzende", "Ausschuss")["rang"] == aemter.RANG_AUSSCHUSSVORSITZ


def _mit(gremium, rolle, stadt="Verwaltungsgemeinschaft Tulpenau-Nelkenfeld"):
    return {"aktuell": True, "rolle": rolle, "gremium_art": "Sonstige",
            "gremium_name": gremium, "stadt": stadt, "slug": "allrisnete"}


def test_ein_verband_belegt_kein_spitzenamt_in_der_kommune_des_portals():
    """Die „Verbandsversammlung des Wegeunterhaltungsverbandes Musterkreis" liegt
    auf dem Portal der VG Tulpenau-Nelkenfeld, versammelt aber die
    Bürgermeister des ganzen Kreises. Ohne die Regel stünde jeder von ihnen als
    Bürgermeister der VG da."""
    mits = [_mit("Verbandsversammlung des Wegeunterhaltungsverbandes Musterkreis",
                 "Bürgermeister")]
    assert aemter.aus_mitgliedschaften(mits) == []


def test_ein_verband_neben_eigenem_beleg_bleibt_beim_amt():
    """Tiedemann steht auch in einer Zweckverbandsversammlung als Bürgermeisterin;
    belegt der Rat dasselbe Amt, bleibt es (einmal)."""
    mits = [_mit("Zweckverbandsversammlung", "Bürgermeisterin", "Musterstadt"),
            _mit("Rat der Stadt Musterstadt", "Bürgermeisterin", "Musterstadt")]
    assert [e["amt"] for e in aemter.aus_mitgliedschaften(mits)] == ["Bürgermeisterin"]


def test_der_erste_vorsitzende_ist_der_vorsitz_der_zweite_vertritt():
    """„1. Vorsitzender" ist der Vorsitz selbst (Vereinsrecht, einmal im
    Bestand); die Ordnungszahl allein galt als Stellvertretung, und der Chip
    fehlte. „2. Vorsitzender" bleibt die Vertretung."""
    assert _amt("1. Vorsitzender", "Ausschuss")["rang"] == aemter.RANG_AUSSCHUSSVORSITZ
    assert _amt("2. Vorsitzender", "Ausschuss") is None
    assert _amt("II. Vorsitzende", "Ausschuss") is None
    assert _amt("1. stellv. Bürgermeister")["rang"] == aemter.RANG_SPITZE_STV


def test_amt_aus_name_nimmt_nur_das_amt_nicht_den_vornamen():
    """Der Zwei-Wort-Kandidat prüfte per Teilstring: „Bürgermeisterin Dagmar
    Maria Bahlo" ergab das Amt „Bürgermeisterin Dagmar" (Review 2026-09-29)."""
    assert aemter.amt_aus_name("Bürgermeisterin Dagmar Maria Bahlo") == "Bürgermeisterin"
    assert aemter.amt_aus_name("Bürgermeister Dr. Hans Meyer") == "Bürgermeister"
    assert aemter.amt_aus_name("stellv. Bürgermeister Hans Meyer") == "stellv. Bürgermeister"
    assert aemter.amt_aus_name("1. stellv. Bürgermeister Hans Meyer") == "1. stellv. Bürgermeister"
    assert aemter.amt_aus_name("Oberbürgermeister Arne Kettler") == "Oberbürgermeister"
    assert aemter.amt_aus_name("Bürgermeister a. D. Hans Meyer") is None
    assert aemter.amt_aus_name("Bürgermeister Meyer") is None
    assert aemter.amt_aus_name("Hans Bürgermeister-Meyer Schulz") is None


def test_amt_aus_name_kennt_zusammensetzungen_und_langformen():
    """Codex-Review 2026-09-29: das Amtswort als ganzes Token verlor
    „Samtgemeindebürgermeister", „Bürgermeister/in" und die Langform
    „stellvertretende Bürgermeisterin"."""
    assert aemter.amt_aus_name("Samtgemeindebürgermeister Claus Peter Lindner") == "Samtgemeindebürgermeister"
    assert aemter.amt_aus_name("Bürgermeister/in Anna Meyer") == "Bürgermeister/in"
    assert aemter.amt_aus_name("stellvertretende Bürgermeisterin Anna Meyer") == "stellvertretende Bürgermeisterin"
    assert aemter.amt_aus_name("1.stellv. Bürgermeister Hans Meyer") == "1.stellv. Bürgermeister"
    assert aemter.amt_aus_name("Landrätin Anna Kebschull") == "Landrätin"
