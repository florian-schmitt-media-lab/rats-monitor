"""Musterstadts Bürgermeister stand nur in der Überschrift — und wurde gestrippt.

regisafe führt an der Mitgliedschaft KEINE Funktion (die Gremienliste der
Personendetailseite trägt nur Namen), aber die Personen-Überschrift lautet
„Herr Bürgermeister Bernd Beispiel", und die Listenseite markiert ihn sogar mit
eigenen CSS-Klassen (`has-mayor`, `is-mayor-data`). `_clean_person_name` schnitt
das Amt korrekt aus dem NAMEN heraus und warf es weg, statt es zurückzugeben.

In regisafe ist Bürgermeister/Ortsbürgermeister der einzige Amtsfall — Vorsitze veröffentlicht dieses RIS nirgends.
"""

import adapter_regisafe as R
import scrape_stammdaten as S

BASE = "https://regisafe-a.example.org/"


def test_ohne_amt_steht_none():
    ohne = '<html><body><h2 class="h1">Frau Anna Weber</h2></body></html>'
    det = R.parse_person_detail(ohne, BASE)
    assert det["funktion"] is None
    assert det["name"] == "Anna Weber"


def test_ein_akademischer_grad_ist_kein_amt():
    """`_AMT_RE` strippt auch „Dr."/„Prof." — die sind aber kein Amt."""
    mit_titel = '<html><body><h2 class="h1">Herr Dr. Klaus Meyer</h2></body></html>'
    assert R.parse_person_detail(mit_titel, BASE)["funktion"] is None


def test_amt_zu_gremium_ordnet_das_amt_dem_passenden_gremium_zu():
    """Die Detailseite sagt nicht, WO jemand Bürgermeister ist. Der Gemeinderat
    ist es, nicht der Bauausschuss — und ein Ortsbürgermeister gehört an seinen
    Ortsrat."""
    gremien = ["Gemeinderat", "Ausschuss für Bauen und Umwelt", "Ortsrat Beispielfeld"]
    assert S.amt_zu_gremium("Bürgermeister", gremien) == "Gemeinderat"
    assert S.amt_zu_gremium("Ortsbürgermeisterin", gremien) == "Ortsrat Beispielfeld"
    assert S.amt_zu_gremium("Bürgermeister", ["Ausschuss für Bauen"]) is None
    assert S.amt_zu_gremium(None, gremien) is None


# --- Verdrahtung: das Amt landet an der richtigen Mitgliedschaft -----------

def test_die_rolle_der_rats_mitgliedschaft_traegt_das_amt():
    import store
    conn = store.connect(":memory:")
    store.init_db(conn)
    gcache = {}
    det = {"gremien": [{"gremium": "Ausschuss für Bauen", "rolle": None},
                       {"gremium": "Gemeinderat", "rolle": None}],
           "funktion": "Bürgermeister"}
    rollen = {}
    for m in det["gremien"]:
        gid = S._derive_gremium(conn, gcache, "regisafea", "Musterstadt",
                                "regisafe", m["gremium"])
        rollen[m["gremium"]] = S._regisafe_rolle(m, det)
    assert rollen == {"Gemeinderat": "Bürgermeister", "Ausschuss für Bauen": "Mitglied"}
    conn.close()


def test_ohne_amt_bleibt_alles_wie_bisher():
    det = {"gremien": [{"gremium": "Gemeinderat", "rolle": None}], "funktion": None}
    assert S._regisafe_rolle(det["gremien"][0], det) == "Mitglied"


# --- Amtsportale: das Amt steht nur in der Personenliste ----------------------
# regisafe-b.example.org/web/ratsinformation/personen: die Bürgermeister-Einträge
# tragen <h3 class="has-mayor"> und darunter <p class="is-mayor-data">
# „Bürgermeisterin"; die Überschrift der Detailseite lautet nur „Frau Sabine
# Muster". Beispielmarsch markiert seine Bürgermeister ebenso, Probeland keinen einzigen (dort steht die
# Funktion auch auf Detail- und Gremienseite nirgends).

_LISTE = """<div class="list-group-item rp-result"><div class="meta-info">
<h3 class="has-mayor">Frau
    Sabine Muster</h3><p class="is-mayor-data">Bürgermeisterin</p></div>
<a href="https://regisafe-b.example.org:443/web/ratsinformation/personen?_RisPerson_personId=52814">x</a></div>
<div class="list-group-item rp-result"><div class="meta-info"><h3 class="">Herr
    Hans Beispiel</h3></div>
<a href="https://regisafe-b.example.org:443/web/ratsinformation/personen?_RisPerson_personId=7">x</a></div>"""


def test_die_personenliste_liefert_das_amt():
    nach_id = {p["person_id"]: p for p in R.parse_personen_liste(_LISTE)}
    assert nach_id["52814"]["name"] == "Sabine Muster"
    assert nach_id["52814"]["funktion"] == "Bürgermeisterin"
    assert nach_id["7"]["funktion"] is None


def test_das_amt_aus_der_liste_landet_an_der_gemeindevertretung():
    """In Schleswig-Holstein heißt der Gemeinderat Gemeindevertretung."""
    det = {"gremien": [{"gremium": "Amtsausschuss", "rolle": None},
                       {"gremium": "Gemeindevertretung Musterwatt", "rolle": None}],
           "funktion": None}
    rollen = {m["gremium"]: S._regisafe_rolle(m, det, "Bürgermeisterin") for m in det["gremien"]}
    assert rollen == {"Gemeindevertretung Musterwatt": "Bürgermeisterin",
                      "Amtsausschuss": "Mitglied"}


def test_schleswig_holsteins_vertretungen_sind_der_rat():
    """Gemeindevertretung, Stadtvertretung, Stadtverordnetenversammlung,
    Ratsversammlung und Kreistag standen als „Sonstige" in gremien.json: ein
    „Vorsitzender" der Stadtvertretung galt dadurch als Ausschussvorsitz."""
    for name in ("Gemeindevertretung Beispieldorf", "Gemeindevertretung der Gemeinde Probefeld",
                 "Stadtvertretung Musterstadt", "Stadtverordnetenversammlung der Stadt Probestadt",
                 "Ratsversammlung", "Kreistag", "Kreistag des Kreises Beispielkreis"):
        assert S.classify_art(name) == "Rat", name
    for name in ("Hauptausschuss der Stadtvertretung", "Amtsausschuss",
                 "Einwohnerversammlung Beispieldorf", "Kreisausschuss",
                 "Verbandsversammlung des Schulverbandes"):
        assert S.classify_art(name) != "Rat", name


# --- Musterstadt: ein Amt aus zwei Teilen vor dem Namen --------------------
# regisafe-a.example.org/web/ratsinformation/personen:
# <h3>Herr<br>Ratsvorsitzender und Ortsbürgermeister<br>Rolf Beispielmann</h3>.
# Das Profil hieß „Ratsvorsitzender und Ortsbürgermeister Rolf Beispielmann"
# und trug kein Amt.

_LISTE_OC = """<div class="list-group-item rp-result"><div class="meta-info">
<h3>Herr
    Ratsvorsitzender und Ortsbürgermeister
    Rolf Beispielmann</h3></div>
<a href="https://regisafe-a.example.org/personen?_RisPerson_personId=2311">x</a></div>
<div class="list-group-item rp-result"><div class="meta-info"><h3>Frau
    1.  Vorsitzende
    Emilia Beispiel</h3></div>
<a href="https://x/personen?_RisPerson_personId=8">x</a></div>
<div class="list-group-item rp-result"><div class="meta-info"><h3>Frau
    Gleichstellungsbeauftragte
    Julia Muster</h3></div>
<a href="https://x/personen?_RisPerson_personId=9">x</a></div>"""


def test_ein_amt_vor_dem_namen_in_der_liste():
    nach_id = {p["person_id"]: p for p in R.parse_personen_liste(_LISTE_OC)}
    assert nach_id["2311"]["name"] == "Rolf Beispielmann"
    assert nach_id["2311"]["funktion"] == "Ratsvorsitzender, Ortsbürgermeister"
    # Ein Vorsitz ohne Gremium und eine Beauftragte sind kein Amt, das sich
    # verorten ließe: lieber keins als ein falsches.
    assert nach_id["8"]["funktion"] is None
    assert nach_id["9"]["funktion"] is None


def test_zwei_aemter_landen_je_an_ihrem_gremium():
    det = {"gremien": [{"gremium": "Gemeinderat"}, {"gremium": "Ortsrat Musterstadt"},
                       {"gremium": "Ausschuss für Bildung - Jugend - Sport"}],
           "funktion": None}
    rollen = {m["gremium"]: S._regisafe_rolle(m, det, "Ratsvorsitzender, Ortsbürgermeister")
              for m in det["gremien"]}
    assert rollen == {"Gemeinderat": "Ratsvorsitzender",
                      "Ortsrat Musterstadt": "Ortsbürgermeister",
                      "Ausschuss für Bildung - Jugend - Sport": "Mitglied"}


def test_der_listenname_gewinnt_vor_der_ueberschrift():
    """Die Detail-Überschrift trägt das Amt vor dem Namen, der Listenname nicht."""
    p = {"name": "Rolf Beispielmann"}
    det = {"name": "Ratsvorsitzender und Ortsbürgermeister Rolf Beispielmann"}
    assert S._regisafe_name(p, det) == "Rolf Beispielmann"
    assert S._regisafe_name({"name": None}, det) == det["name"]


def test_regisafec_nummeriert_seine_gremien():
    """Amt Beispielmarsch: „41 - Gemeindevertretung Musterbüll". Die Nummer vorn
    verdeckte den Rat, die Bürgermeister fanden kein Gremium."""
    assert S.classify_art("41 - Gemeindevertretung Musterbüll") == "Rat"
    assert S.amt_zu_gremium("Bürgermeister", ["01 - Amtsausschuss", "41 - Gemeindevertretung Musterbüll"]) \
        == "41 - Gemeindevertretung Musterbüll"
