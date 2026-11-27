"""Test: Mitgliederliste eines Session-Gremiums (kp0040) — inkl. Fraktion.

Hintergrund (an der Quelle nachgesehen, 2026-08-13): Die Fraktion steht in der
Spalte „Mitgliedschaft". **Bohmte füllt diese Spalte in KEINEM seiner zehn
Gremien** — im Personen-Index standen deshalb 39 von 39 Mandatsträgern ohne
Fraktion, was für einen Gemeinderat keine glaubhafte Datenlage ist. Die Fraktion
steht dort stattdessen in der Gruppen-Überschriftszeile über dem jeweiligen
Mitglieder-Block („Mitglieder der CDU-Fraktion"). Melle (Spalte gefüllt) ist der
Regressionsschutz: die Überschrifts-Regel darf dort nichts verändern.

Fixtures sind echtes RIS-HTML:
  session_kp0040_bohmte.html — bohmteris.itebo.de/bi/kp0040.asp?__kgrnr=5
  session_kp0040_melle.html  — session.melle.info/bi/kp0040.asp?__kgrnr=1
"""
import os

import adapter_session as A

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
BOHMTE = "https://bohmteris.itebo.de/bi/"
MELLE = "https://session.melle.info/bi/"


def _fix(name):
    return open(os.path.join(FIX, name), encoding="utf-8").read()


def _by_name(mitglieder):
    return {m["name"]: m for m in mitglieder}


# ---- Bohmte: Fraktion nur in der Gruppen-Überschrift ----------------------
def test_bohmte_liest_die_fraktion_aus_der_gruppenueberschrift():
    mitglieder = A.parse_gremium_mitglieder(_fix("session_kp0040_bohmte.html"), BOHMTE)

    m = _by_name(mitglieder)
    assert m["Elisabeth Düvel"]["fraktion"] == "CDU"        # "Mitglieder der CDU-Fraktion"
    assert m["Dieter Klenke"]["fraktion"] == "SPD"          # "Mitglieder der SPD-Fraktion"
    assert m["Heinrich Ahlbrink"]["fraktion"] == "Grüne/UWG"  # "… der Gruppe Grüne/UWG"
    # 28 der 31 Ratsmitglieder bekommen so eine Fraktion; die drei übrigen stehen
    # unter Rollen-Blöcken (Ratsvorsitzender, Einzelratsmitglied, Bürgermeister).
    assert sum(1 for x in mitglieder if x["fraktion"]) == 28


def test_bohmte_vergibt_keine_fraktion_an_rollen_ueberschriften():
    """Der Ratsvorsitzende und der Bürgermeister stehen unter EIGENEN Blöcken
    ('Ratsvorsitzender', 'Bürgermeister'). Ohne Reset erbten sie die Fraktion des
    vorherigen Blocks — eine erfundene Parteizugehörigkeit."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_bohmte.html"), BOHMTE))

    assert m["Arnd Sehlmeyer"]["fraktion"] is None                   # "Ratsvorsitzender"
    assert m["Bürgermeister Markus Kleinkauertz"]["fraktion"] is None  # "Bürgermeister"
    assert m["Frank Mosel"]["fraktion"] is None                      # "Einzelratsmitglied"


def test_bohmte_liefert_weiterhin_alle_mitglieder_mit_rolle_und_kpenr():
    mitglieder = A.parse_gremium_mitglieder(_fix("session_kp0040_bohmte.html"), BOHMTE)

    assert len(mitglieder) == 31
    erste = _by_name(mitglieder)["Arnd Sehlmeyer"]
    assert erste["kpenr"] == "26"
    assert erste["rolle"] == "Ratsvorsitzender"
    assert erste["detail_url"] == BOHMTE + "pe0051.asp?__kpenr=26"


# ---- Melle: Spalte gefüllt -> Regel darf nichts ändern --------------------
def test_melle_bleibt_unveraendert_die_spalte_gewinnt():
    """Melle hat BEIDES: gefüllte Spalte UND Fraktions-Überschriften
    ('Mitglied CDU-Fraktion'). Die Spalte ist die explizite Angabe am Menschen,
    die Überschrift nur der Rückfall — sie darf sie nie überschreiben."""
    mitglieder = A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE)

    m = _by_name(mitglieder)
    # 41 laufende + 4 beendete Mitgliedschaften. Vor 2026-08-24 waren es 42: die
    # drei beendeten Zeilen OHNE Personenlink fielen ganz weg, und die vierte
    # (Zofia Heitmann, `__chist=1`) zählte als laufend mit — s. test_session_ohne_link.py.
    assert len(mitglieder) == 45
    assert sum(1 for x in mitglieder if not x["beendet"]) == 41
    assert m["Bürgermeisterin Jutta Dettmann"]["fraktion"] == "SPD"   # Block "Bürgermeisterin"!
    assert m["Gerhard Boßmann"]["fraktion"] == "SPD"                  # Block "Vorsitzender"
    assert m["Harald Kruse"]["fraktion"] == "CDU"
    # Der Block heißt "Mitglied UWG e. V. Fraktion", die Spalte sagt "UWG-Melle" —
    # genau der Fall, an dem sich Vorrang entscheidet.
    assert m["Falk Landmeyer"]["fraktion"] == "UWG-Melle"
    assert all(x["fraktion"] for x in mitglieder)       # alle 42 tragen eine Fraktion


def test_melle_rollen_bleiben_erhalten():
    """Die Spalte „Art der Mitarbeit" steht weiterhin VORN in der Rolle.

    Seit dem Amts-Feature (2026-08-24) kommen die übrigen Träger kommagetrennt
    dahinter — bei Boßmann der Fraktionsvorsitz aus der Spalte „Funktion", die
    vorher niemand las (s. test_session_amt.py). Wer nichts weiter mitbringt,
    behält seine Rolle unverändert."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_melle.html"), MELLE))

    assert m["Gerhard Boßmann"]["rolle"] == "Vorsitzender, stellv. Fraktionsvorsitzender"
    assert m["Harald Kruse"]["rolle"] == "stellv. Vorsitzender"


# ---- Die reine Überschrifts-Regel ----------------------------------------
def test_fraktion_aus_gruppenzeile_erkennt_die_echten_schreibweisen():
    # Alle Muster aus den 15 Session-Portalen (live erhoben 2026-08-13)
    f = A.fraktion_aus_gruppenzeile
    assert f("Mitglieder der CDU-Fraktion") == "CDU"
    assert f("Mitglieder SPD-Fraktion") == "SPD"                       # Bramsche
    assert f("Mitglied B90/DIE GRÜNEN-Fraktion") == "B90/DIE GRÜNEN"   # Melle
    assert f("Mitglieder Fraktion B 90/Die Grünen") == "B 90/Die Grünen"  # Bramsche
    assert f("Mitglieder der Gruppe Grüne/UWG") == "Grüne/UWG"         # Bohmte
    assert f("Mitglieder der CDU-Fraktion (12)") == "CDU"              # Zähler-Suffix


def test_fraktion_aus_gruppenzeile_verwirft_rollen_ueberschriften():
    f = A.fraktion_aus_gruppenzeile
    for zeile in ("Ratsvorsitzender", "Ratsmitglied", "Ratsmitglieder", "Mitglieder",
                  "Ausschussmitglieder", "Vorsitzende/r", "Bürgermeister",
                  "Ortsbürgermeister", "Stellv. Ortsbürgermeister/in",
                  "beratende Mitglieder", "Elternvertreter", "Einzelratsmitglied",
                  "Samtgemeindebürgermeister", "I. stellvertretender Vorsitzender",
                  "Hinzugewählte Mitglieder mit beratender Stimme",
                  "Fraktionsvorsitzender", "Mitglieder der Fraktion", "", None):
        assert f(zeile) is None, zeile


# ---- Registry: „unbekannt" ist nicht dasselbe wie „ohne Fraktion" ---------
def test_hilter_ist_als_kommune_ohne_fraktionen_gekennzeichnet():
    """Hilter weist in KEINEM seiner sechs Gremien eine Fraktion aus (0 von 66
    Zeilen, live geprüft) — auch die Überschriften tragen nur Rollen. 27 von 27
    Mandatsträgern ohne Fraktion ist dort also die Wahrheit der Quelle und kein
    Datenverlust; die Oberfläche soll das sagen können, statt Leere zu zeigen."""
    assert A.weist_fraktionen_aus("hilter") is False
    assert A.CITIES["hilter"]["fraktionen_im_ris"] is False


def test_die_uebrigen_session_kommunen_weisen_fraktionen_aus():
    # Default: ja. Bohmte gehört ausdrücklich dazu — nach dem Fix trägt es
    # Fraktionen (nur eben aus der Gruppen-Überschrift).
    assert A.weist_fraktionen_aus("bohmte") is True
    assert A.weist_fraktionen_aus("melle") is True
    assert A.weist_fraktionen_aus("unbekannter-slug") is True


def test_clean_name_wird_durchgereicht():
    """Der Aufrufer (scrape_stammdaten) putzt Anreden aus dem Namen; die reine
    Parse-Funktion kennt diese Regel nicht und bekommt sie hereingereicht."""
    m = _by_name(A.parse_gremium_mitglieder(_fix("session_kp0040_bohmte.html"), BOHMTE,
                                            clean_name=lambda n: n.replace("Bürgermeister ", "")))

    assert "Markus Kleinkauertz" in m
    assert "Bürgermeister Markus Kleinkauertz" not in m


# ---------------------------------------------------------------------------
# Kommunalwahl 2026: ein künftiges Periodenende ist kein Austritt.
#
# Fixture: ris.bersenbrueck.de/bi/kp0040.asp?__kgrnr=1 (Samtgemeinderat,
# abgerufen 2026-09-17, während die Kommune die neue Wahlperiode einpflegte).
# Die Seite führt 39 Zeilen. 18 davon tragen einen `__chist=1`-Link, weil das
# RIS ihnen seit der Wahl ein Enddatum 31.10.2026 gibt — sie sind AMTIEREND.
# Genau eine Zeile ist ein echter Austritt (01.04.2023), und die trägt gar
# keinen `__chist`-Link.
# ---------------------------------------------------------------------------
BERSENBRUECK = "https://ris.bersenbrueck.de/bi/"


def test_ein_chist_link_allein_beendet_keine_mitgliedschaft():
    m = A.parse_gremium_mitglieder(_fix("session_kp0040_bersenbrueck_wahlperiode.html"),
                                   BERSENBRUECK)
    beendet = [x for x in m if x["beendet"]]
    # Nur der eine echte Austritt bleibt — mit Datum aus der Quelle.
    assert [(x["name"], x["bis"]) for x in beendet] == [("Clara Schmidt-Ankum", "2023-04-01")]
    # Und die 38 amtierenden Mandatsträger stehen wieder als laufend da.
    assert sum(1 for x in m if not x["beendet"]) == 38



# ---- Wilhelmshaven: „Historisch" in der Spalte „Art der Mitarbeit" ---------
def test_historische_zeile_ist_keine_laufende_mitgliedschaft():
    """ratsinformation.wilhelmshaven.de/bi/kp0040.asp?__kgrnr=10313 (2026-09-28):
    die aufgelöste Fraktion WIN@WBV führt ihre beiden Mitglieder unter
    „Mandatsträger:", ohne Ende-Spalte, aber mit „Historisch" als Art der
    Mitarbeit. Gelesen wurde daraus „Historisch, Fraktionsvorsitzender" als
    laufende Rolle, im Index stand Markus Bulla als Fraktionsvorsitzender.
    Ein Datum gibt die Quelle nicht her; die Zeile entfällt, statt ein Ende zu
    erfinden."""
    mitglieder = A.parse_gremium_mitglieder(
        _fix("session_kp0040_wilhelmshaven_historisch.html"),
        "https://ratsinformation.wilhelmshaven.de/bi/")
    assert mitglieder == []
