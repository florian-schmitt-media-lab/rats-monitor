"""Das Amt einer Session-Kommune steckt an drei verschiedenen Stellen.

Nach dem Amts-Feature (`aemter.py`) führten viele Kommunen keinen
Bürgermeister, nicht weil die Quelle schweigt, sondern weil der Parser nur EINE
der Stellen las. In den SessionNet-Portalen trägt das Amt:

  1. die Spalte „Art der Mitarbeit" (Bohmte, Bad Essen),
  2. die Spalte „Funktion" (Fürstenau, Melles Fraktionsvorsitze),
  3. die Block-Überschrift über der Zeile (Melle, Bramsche, Glandorf, Bad Laer),
  4. das Namenspräfix im Link (Georgsmarienhütte — dort die EINZIGE Quelle).

Gelesen wurde bisher nur (1). Die übrigen kommen jetzt kommagetrennt dazu;
`aemter.amt` splittet an „," und nimmt das ranghöchste Teil.

Fixtures sind echtes RIS-HTML:
  session_kp0040_melle.html — session.melle.info/bi/kp0040.asp?__kgrnr=1
  session_kp0040_gmh.html   — gmh.ris.itebo.de/bi/kp0040.asp?__kgrnr=5
  session_kp0040_bohmte.html — bohmteris.itebo.de/bi/kp0040.asp?__kgrnr=5
"""
import os

import adapter_session as A
import aemter

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
MELLE = "https://session.melle.info/bi/"
GMH = "https://gmh.ris.itebo.de/bi/"
BOHMTE = "https://bohmteris.itebo.de/bi/"


def _fix(name):
    return open(os.path.join(FIX, name), encoding="utf-8").read()


def _by_name(mitglieder):
    return {m["name"]: m for m in mitglieder}


# --- (3) Block-Überschrift -------------------------------------------------

def test_melles_buergermeisterin_erbt_das_amt_aus_der_ueberschrift():
    """Ihre Spalte sagt nur „Ratsmitglied"; über ihr steht „Bürgermeisterin"."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))
    rolle = m["Bürgermeisterin Jutta Dettmann"]["rolle"]
    assert rolle == "Ratsmitglied, Bürgermeisterin"
    assert aemter.amt(rolle)["rang"] == aemter.RANG_SPITZE


def test_eine_fraktions_ueberschrift_ist_kein_amt():
    """„Mitglied CDU-Fraktion" steht über dem halben Rat."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))
    assert m["Lars Albertmelcher"]["rolle"] == "Ratsmitglied"


# --- (2) Spalte „Funktion" -------------------------------------------------

def test_der_fraktionsvorsitz_steht_in_der_spalte_funktion():
    """Melles sämtliche Fraktionsvorsitze standen nur dort und fielen weg."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))
    assert m["Karl-Heinz Gerling"]["rolle"] == "Ratsmitglied, Fraktionsvorsitzender"
    assert aemter.amt(m["Karl-Heinz Gerling"]["rolle"])["rang"] \
        == aemter.RANG_FRAKTIONSVORSITZ


def test_der_freitext_schwanz_der_funktionsspalte_faellt_weg():
    """Die Quelle schreibt dort ganze Sätze: „Fraktionsvorsitzende der Bündnis
    90/DIE GRÜNEN ab 01.10.2023". Als Chip neben einem Namen ist das unbrauchbar,
    und die Fraktion steht ohnehin als eigener Chip daneben."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))
    assert m["Silke Meier"]["rolle"] == "stellv. Bürgermeisterin, Fraktionsvorsitzende"


def test_stellvertretende_fraktionsvorsitze_bleiben_erkennbar():
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))
    assert m["Gerhard Boßmann"]["rolle"] == "Vorsitzender, stellv. Fraktionsvorsitzender"
    # aemter verwirft die Stellvertretung eines Vorsitzes -> es bleibt der
    # echte Ratsvorsitz übrig, nicht der halbe Fraktionsvorsitz.
    assert aemter.amt(m["Gerhard Boßmann"]["rolle"], "Rat")["rang"] \
        == aemter.RANG_RATSVORSITZ


# --- (4) Namenspräfix ------------------------------------------------------

def test_georgsmarienhuette_kennt_das_amt_nur_im_namen():
    """Über ihr steht „Mitglieder", ihre Spalte sagt „Ordentliches Mitglied" —
    das Amt trägt allein der Link-Text „Bürgermeisterin Dagmar Bahlo"."""
    mitglieder = A.parse_gremium_mitglieder(_fix("session_kp0040_gmh.html"), GMH)
    treffer = [x for x in mitglieder if x["name"].endswith("Dagmar Bahlo")]
    assert len(treffer) == 1
    assert treffer[0]["rolle"] == "Ordentliches Mitglied, Bürgermeisterin"


def test_das_namenspraefix_bleibt_dem_anzeigenamen_erspart():
    """Der Name wird weiterhin geputzt (clean_name des Aufrufers) — das Amt
    wandert in die Rolle, nicht in den Namen."""
    mitglieder = A.parse_gremium_mitglieder(
        _fix("session_kp0040_gmh.html"), GMH,
        clean_name=lambda n: n.replace("Bürgermeisterin ", ""))
    m = _by_name(mitglieder)
    assert "Dagmar Bahlo" in m
    assert m["Dagmar Bahlo"]["rolle"] == "Ordentliches Mitglied, Bürgermeisterin"


# --- (1) Regressionsschutz: die Spalte gewinnt weiterhin -------------------

def test_bohmte_doppelt_das_amt_nicht():
    """Dort steht „Bürgermeister" in der Spalte UND in der Überschrift."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_bohmte.html"), BOHMTE))
    assert m["Bürgermeister Markus Kleinkauertz"]["rolle"] == "Bürgermeister"
    assert m["Arnd Sehlmeyer"]["rolle"] == "Ratsvorsitzender"


def test_ohne_jede_angabe_bleibt_es_bei_mitglied():
    leer = """<table><tr><th>Name</th></tr>
      <tr><td colspan="4">Mitglieder</td></tr>
      <tr><td data-label="Name"><a href="pe0051.asp?__kpenr=1">Anna Weber</a></td><td></td>
          <td></td><td></td></tr></table>"""
    assert A.parse_gremium_mitglieder(leer, MELLE)[0]["rolle"] == "Mitglied"


# --- Der Schutzschalter für die Überschrift --------------------------------

def test_die_fraktion_faellt_auch_ohne_bindewort_weg():
    """Melle schreibt beides: „Fraktionsvorsitzender der CDU" und
    „Fraktionsvorsitzender UWG Melle e.V.". Übrig bleibt das Amt."""
    f = A.kurz_funktion
    assert f("Fraktionsvorsitzender der SPD") == "Fraktionsvorsitzender"
    assert f("Fraktionsvorsitzender UWG Melle e.V.") == "Fraktionsvorsitzender"
    assert f("stellv. Fraktionsvorsitzende der CDU") == "stellv. Fraktionsvorsitzende"
    assert f("Fraktionsvorsitzende der Bündnis 90/DIE GRÜNEN ab 01.10.2023") \
        == "Fraktionsvorsitzende"
    assert f("Gruppensprecher CDU/FDP-Ortsratsgruppe") == "Gruppensprecher"


def test_was_kein_vorsitz_ist_bleibt_unangetastet():
    """Ein Amt ohne Vorsitz-Wort trägt keinen Fraktionsnamen hinter sich her."""
    f = A.kurz_funktion
    assert f("Samtgemeindebürgermeister") == "Samtgemeindebürgermeister"
    assert f("1. Stellv. Bürgermeister") == "1. Stellv. Bürgermeister"
    assert f("Ratsherr") == "Ratsherr"
    assert f("") == ""


def test_ein_grosser_block_bekommt_gar_kein_amt():
    """Der Deckel darf nicht KAPPEN, sondern muss VERWERFEN.

    Kappen hiesse: die ersten drei Zeilen eines grossen Blocks tragen das Amt
    trotzdem — bis zu drei reale Personen waeren faelschlich Buergermeister.
    Gefunden im Security-Review."""
    zeilen = "".join(
        f'<tr><td data-label="Name"><a href="pe0051.asp?__kpenr={i}">Person {i}</a></td>'
        f'<td>CDU</td><td>x</td><td></td></tr>' for i in range(1, 8))
    html = f'<table><tr><th>Name</th></tr><tr><td colspan="4">Bürgermeister</td></tr>{zeilen}</table>'
    rollen = [x["rolle"] for x in A.parse_gremium_mitglieder(html, MELLE)]
    assert rollen == ["Mitglied"] * 7


def test_ein_kleiner_block_bekommt_das_amt_weiterhin():
    """Kornbach-Roggenfeld führt zwei stellvertretende Bürgermeister."""
    zeilen = "".join(
        f'<tr><td data-label="Name"><a href="pe0051.asp?__kpenr={i}">Person {i}</a></td>'
        f'<td>CDU</td><td>x</td><td></td></tr>' for i in range(1, 3))
    html = f'<table><tr><th>Name</th></tr><tr><td colspan="4">stellv. Bürgermeister</td></tr>{zeilen}</table>'
    rollen = [x["rolle"] for x in A.parse_gremium_mitglieder(html, MELLE)]
    assert rollen == ["stellv. Bürgermeister"] * 2


def test_der_gremiumsname_hinter_einem_vorsitz_bleibt_stehen():
    """„Vorsitzender des Seniorenbeirats" darf nicht zu „Vorsitzender" werden —
    sonst sieht er im Rats-Popover wie der Ratsvorsitz aus. Gekürzt wird nur,
    was einen FRAKTIONS- oder Gruppennamen hinter sich herträgt."""
    f = A.kurz_funktion
    assert f("Vorsitzender des Seniorenbeirats") == "Vorsitzender des Seniorenbeirats"
    assert f("Vorsitzende des Beirats für Menschen mit Behinderungen") \
        == "Vorsitzende des Beirats für Menschen mit Behinderungen"
    assert f("Fraktionsvorsitzender der SPD") == "Fraktionsvorsitzender"


def test_ein_absurd_langer_freitext_wird_gedeckelt():
    """Eine kaputte oder manipulierte Quelle darf die Artefakte nicht aufblähen —
    `gremien.json` und `personen-index.json` gehen komplett an jeden Client."""
    muell = "Bürgermeister " + "x" * 5000
    html = (f'<table><tr><th>Name</th></tr><tr><td colspan="4">{muell}</td></tr>'
            f'<tr><td data-label="Name"><a href="pe0051.asp?__kpenr=1">Anna Weber</a></td><td>CDU</td>'
            f'<td>y</td><td>{muell}</td></tr></table>')
    rolle = A.parse_gremium_mitglieder(html, MELLE)[0]["rolle"]
    assert len(rolle) <= 2 * A.ROLLE_TEIL_MAX + 2
