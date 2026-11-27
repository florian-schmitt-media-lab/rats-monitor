"""Inhaltsauszug eines Themen-Treffers (abo_inhalt.py).

Die Themen-Mail sagte bisher nur, WARUM ein Dokument zum Thema passt („Die
Vorlage behandelt damit den Vorgang"). Der Redakteur will wissen, WAS drinsteht:
Betrag, Beschluss, Stand, bei Protokollen je Tagesordnungspunkt. Getestet wird,
was beim Modell ankommt (bei Sitzungsdokumenten nur die TOPs zum Thema), was
von seiner Antwort übrig bleibt (nur wörtlich belegte Stellen) und dass je
Dokument und Thema genau ein Aufruf entsteht.
"""
import abo_inhalt as I

PROTOKOLL = (
    "Niederschrift über die Sitzung des Ortsrates Kalkriese Anwesend: Meyer, Schulze "
    "TOP 1 Eröffnung der Sitzung Der Vorsitzende eröffnet die Sitzung. "
    "TOP 2 Moorvernässung Die Verwaltung berichtet über die geplante Moorvernässung. "
    "TOP 3 Windpark Kalkriese Die Verwaltung berichtet, der Windpark soll sieben "
    "Anlagen umfassen. Der Ortsrat nimmt den Bericht zur Kenntnis. "
    "TOP 4 Verschiedenes Keine Wortmeldungen."
)

REGEL = {"any_of": [["windrad", "windpark", "windenergie"]], "orte": [], "not": [],
         "satz": "Wo sollen im Osnabrücker Land neue Windräder gebaut werden?"}
ABO = {"id": "a1", "titel": "Neue Windräder", "satz": REGEL["satz"], "regel": REGEL}


# --- kontext: was das Modell zu lesen bekommt ------------------------------

def test_sitzungsdokument_bekommt_nur_die_tops_zum_thema():
    k = I.kontext(PROTOKOLL, REGEL, sitzungsdokument=True)

    assert "TOP 3 Windpark Kalkriese" in k
    assert "TOP 1 Eröffnung" not in k and "TOP 2 Moorvernässung" not in k


def test_vorlage_bekommt_den_ganzen_text_wenn_er_passt():
    vorlage = "Beschlussvorlage Windpark Engter. Der Rat beschließt den Bebauungsplan."

    assert I.kontext(vorlage, REGEL, sitzungsdokument=False) == vorlage


def test_lange_vorlage_behaelt_kopf_und_umfeld_des_themas():
    vorlage = ("Investitionsprogramm 2027-2031 "
               + "Zahlenkolonne " * 3000
               + "Zuschuss Windpark Bürgerwind 2,5 Mio. Euro "
               + "Rest " * 3000)

    k = I.kontext(vorlage, REGEL, sitzungsdokument=False)

    assert k.startswith("Investitionsprogramm 2027-2031")
    assert "Zuschuss Windpark Bürgerwind 2,5 Mio. Euro" in k
    assert len(k) <= I.MAX_KONTEXT


def test_haeufiger_ortsname_verdraengt_den_seltenen_themenbegriff_nicht():
    """Fall eines Investitionsprogramms: der Ortsname steht auf jeder
    Seite, der Sportpark-Posten einmal weit hinten. Die Fenster gehören an die
    seltenen Themenbegriffe."""
    regel = {"any_of": [["sportpark", "am mühlenteich"], ["sanier", "umbau"]],
             "orte": ["musterstadt"]}
    vorlage = ("Stadt Musterstadt Investitionsprogramm "
               + "Musterstadt Zahlen Musterstadt " * 1500
               + "Zuschuss Sportpark Am Mühlenteich - Bau 3.400.000 "
               + "Rest " * 3000)

    k = I.kontext(vorlage, regel, sitzungsdokument=False)

    assert "Zuschuss Sportpark Am Mühlenteich - Bau 3.400.000" in k


def test_ohne_text_kein_kontext():
    assert I.kontext("", REGEL, sitzungsdokument=True) == ""


# --- pruefe_antwort: was von der Modellantwort übrig bleibt ------------------

def _stelle(**kw):
    return dict({"top": "TOP 3 Windpark Kalkriese",
                 "zusammenfassung": "Der Windpark Kalkriese soll sieben Anlagen umfassen.",
                 "zitat": "der Windpark soll sieben Anlagen umfassen"}, **kw)


def test_belegte_stelle_bleibt_mit_version():
    g = I.pruefe_antwort({"stellen": [_stelle()]}, PROTOKOLL)

    assert g["version"] == I.abo_prompts.INHALT_VERSION
    assert g["stellen"] == [_stelle()]


def test_stelle_mit_erfundenem_zitat_faellt_weg():
    g = I.pruefe_antwort({"stellen": [
        _stelle(), _stelle(top="TOP 2", zitat="Der Ortsrat lehnt den Windpark ab")]},
        PROTOKOLL)

    assert [s["top"] for s in g["stellen"]] == ["TOP 3 Windpark Kalkriese"]


def test_zitat_in_eigenen_anfuehrungszeichen_besteht_die_pruefung():
    g = I.pruefe_antwort({"stellen": [
        _stelle(zitat="„der Windpark soll sieben Anlagen umfassen“")]}, PROTOKOLL)

    assert g["stellen"][0]["zitat"] == "der Windpark soll sieben Anlagen umfassen"


def test_leere_oder_unbelegte_antwort_ist_gueltig_aber_ohne_stellen():
    """Der Prompt erlaubt „nichts Belastbares"; das ist kein Ausfall."""
    assert I.pruefe_antwort({"stellen": []}, PROTOKOLL)["stellen"] == []
    assert I.pruefe_antwort({"stellen": [_stelle(zitat="erfunden")]}, PROTOKOLL)["stellen"] == []


def test_kaputte_antwort_ist_unbrauchbar():
    assert I.pruefe_antwort(None, PROTOKOLL) is None
    assert I.pruefe_antwort({"urteil": "passt"}, PROTOKOLL) is None


def test_zusammenfassung_mit_adresse_wird_verworfen():
    g = I.pruefe_antwort({"stellen": [
        _stelle(zusammenfassung="Anmeldung unter www.windpark-login.de.")]}, PROTOKOLL)

    assert g["stellen"] == []


def test_langes_zitat_wird_erst_geprueft_und_dann_an_der_wortgrenze_gekuerzt():
    satz = ("Die Verwaltung berichtet, der Windpark soll sieben Anlagen umfassen "
            + "und " + "weitere Einzelheiten zur Erschließung " * 12 + "folgen.")
    g = I.pruefe_antwort({"stellen": [_stelle(zitat=satz)]}, PROTOKOLL + " " + satz)

    zitat = g["stellen"][0]["zitat"]
    assert len(zitat) <= I.MAX_ZITAT and zitat.endswith("…")
    assert satz.startswith(zitat[:-1])
    assert zitat[-2] != " " and satz[len(zitat) - 1] == " "


def test_zu_viele_stellen_werden_gekappt():
    g = I.pruefe_antwort({"stellen": [_stelle()] * 9}, PROTOKOLL)

    assert len(g["stellen"]) == I.MAX_STELLEN


# --- fuer_treffer / anwenden: ein Aufruf je Dokument und Thema --------------

def _treffer(tid="bramsche:8262#protokoll", **kw):
    return dict({"id": tid, "betreff": "Protokoll öffentlich", "doktyp": "protokoll",
                 "titel": "Protokoll: Ortsrat Kalkriese, 14.07.2026",
                 "doktyp_label": "Protokoll", "kommune": "Stadt Bramsche",
                 "gremium": "Ortsrat Kalkriese", "sitzungsdatum": "2026-07-14",
                 "begruendung": "behandelt den Windpark",
                 "fundstelle": "der Windpark soll sieben Anlagen umfassen"}, **kw)


class ModellDoppel:
    def __init__(self, antwort=None, fehler=None):
        self.aufrufe = []
        self.antwort = antwort if antwort is not None else {"stellen": [_stelle()]}
        self.fehler = fehler

    def __call__(self, system, user, **kw):
        self.aufrufe.append((system, user, kw))
        if self.fehler:
            raise self.fehler
        return self.antwort


def _texte(text=PROTOKOLL):
    def volltexte(ids):
        return {i: text for i in ids}
    return volltexte


def test_ein_aufruf_je_dokument_und_thema_auch_ueber_zwei_abos():
    """Ein übernommenes Thema (gleicher Satz) kostet keinen zweiten Aufruf."""
    stand, modell = I.Stand(deckel=10), ModellDoppel()

    I.fuer_treffer([_treffer()], ABO, stand, volltexte=_texte(), llm=modell)
    I.fuer_treffer([_treffer()], dict(ABO, id="a2"), stand, volltexte=_texte(), llm=modell)
    I.fuer_treffer([_treffer()], dict(ABO, id="a3", satz="Windräder in Bramsche?"),
                   stand, volltexte=_texte(), llm=modell)

    assert len(modell.aufrufe) == 2


def test_das_modell_bekommt_thema_dokument_und_nur_den_kontext():
    modell = ModellDoppel()

    I.fuer_treffer([_treffer()], ABO, I.Stand(deckel=10), volltexte=_texte(), llm=modell)

    _system, user, kw = modell.aufrufe[0]
    assert REGEL["satz"] in user
    assert "Protokoll" in user and "Ortsrat Kalkriese" in user
    assert "TOP 3 Windpark Kalkriese" in user and "TOP 1 Eröffnung" not in user
    assert kw["schema"]["required"]


def test_fundstelle_des_urteils_wird_nebenbei_geprueft():
    echt, erfunden = _treffer("a#protokoll"), _treffer("b#protokoll", fundstelle="erfunden")

    I.fuer_treffer([echt, erfunden], ABO, I.Stand(deckel=10), volltexte=_texte(),
                   llm=ModellDoppel())

    assert echt["fundstelle_geprueft"] is True
    assert erfunden["fundstelle_geprueft"] is False


def test_ohne_volltext_kein_aufruf_und_kein_urteil_ueber_die_fundstelle():
    stand, modell, t = I.Stand(deckel=10), ModellDoppel(), _treffer()

    e = I.fuer_treffer([t], ABO, stand, volltexte=_texte(""), llm=modell)

    assert modell.aufrufe == [] and e == {t["id"]: None}
    assert stand.geprueft == 0 and "fundstelle_geprueft" not in t


def test_fehlschlag_und_kaputte_antwort_zaehlen_als_gescheitert():
    stand = I.Stand(deckel=10)

    I.fuer_treffer([_treffer("a#protokoll")], ABO, stand, volltexte=_texte(),
                   llm=ModellDoppel(fehler=RuntimeError("timeout")))
    I.fuer_treffer([_treffer("b#protokoll")], ABO, stand, volltexte=_texte(),
                   llm=ModellDoppel({"urteil": "kaputt"}))

    assert (stand.geprueft, stand.gescheitert) == (2, 2)


def test_leere_antwort_zaehlt_nicht_als_gescheitert():
    """Ein ruhiger Tag mit einem einzigen neuen Treffer darf den Deadman
    nicht stumm schalten, nur weil das Modell nichts Belastbares fand."""
    stand = I.Stand(deckel=10)

    I.fuer_treffer([_treffer()], ABO, stand, volltexte=_texte(),
                   llm=ModellDoppel({"stellen": [_stelle(zitat="erfunden")]}))

    assert (stand.geprueft, stand.gescheitert) == (1, 0)


def test_deckel_null_laedt_keine_volltexte():
    geladen = []

    def volltexte(ids):
        geladen.extend(ids)
        return {i: PROTOKOLL for i in ids}

    I.fuer_treffer([_treffer()], ABO, I.Stand(deckel=0), volltexte=volltexte,
                   llm=ModellDoppel())

    assert geladen == []


def test_deckel_bremst_weitere_aufrufe():
    stand, modell = I.Stand(deckel=1), ModellDoppel()

    e = I.fuer_treffer([_treffer("a#protokoll"), _treffer("b#protokoll")], ABO, stand,
                       volltexte=_texte(), llm=modell)

    assert len(modell.aufrufe) == 1
    assert sorted(v is None for v in e.values()) == [False, True]


def test_anwenden_reichert_in_place_an_und_laesst_offene_unveraendert():
    mit, offen = _treffer("a#protokoll"), _treffer("b#protokoll")
    geprueft = {"version": 1, "stellen": [_stelle()]}

    leer = _treffer("c#protokoll")

    liste = I.anwenden([mit, offen, leer], {"a#protokoll": geprueft, "b#protokoll": None,
                                            "c#protokoll": {"version": 1, "stellen": []}})

    assert liste == [mit, offen, leer]
    assert mit["inhalt"] == geprueft
    assert "inhalt" not in offen and "inhalt" not in leer
