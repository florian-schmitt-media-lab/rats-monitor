"""Wortmeldungen einer beobachteten Person (abo_wortmeldung.py).

Der Redakteur will aus der Personen-Mail erfahren, was die Person in welcher
Sitzung zu welchem Punkt gesagt hat, nicht nur, dass ihr Name irgendwo steht.
Getestet wird, was beim Modell ankommt (nur die Stellen mit dem Namen), was von
seiner Antwort übrig bleibt (nur wörtlich belegte Aussagen) und dass je
Dokument und Person genau ein Aufruf entsteht.
"""
import abo_wortmeldung as W

PROTOKOLL = (
    "Niederschrift über die Sitzung des Rates Anwesend: Meyer, Brenner, Schulze "
    "TOP 1 Eröffnung der Sitzung Der Vorsitzende eröffnet die Sitzung. "
    "TOP 2 Kita-Ausbau Vorlage VO/2026/1 Herr Brenner (Gruppe Grüne/FDP) vertritt "
    "die Ansicht, eine Kindesbetreuung dürfe nicht vom Einkommen abhängen. Der "
    "Rat beschließt einstimmig. "
    "TOP 3 Verschiedenes Keine Wortmeldungen. "
    "TOP 4 Radweg Lindenstraße Herr Brenner fragt nach den Kosten. Die "
    "Verwaltung sagt eine Antwort zu."
)


# --- kontext: was das Modell zu lesen bekommt ------------------------------

def test_kontext_enthaelt_nur_die_tops_mit_dem_namen():
    k = W.kontext(PROTOKOLL, "Brenner")

    assert "TOP 2 Kita-Ausbau" in k and "TOP 4 Radweg" in k
    assert "TOP 1 Eröffnung" not in k and "TOP 3 Verschiedenes" not in k


def test_kontext_ohne_tagesordnung_nimmt_das_umfeld_der_nennung():
    vorlage = ("Antrag der SPD-Fraktion Betreff: Sanierung der Sporthalle "
               + "Fülltext " * 2000
               + "Die Halle ist marode. Hauke Ostermeyer SPD-Fraktion "
               + "Rest " * 2000)

    k = W.kontext(vorlage, "Ostermeyer")

    assert "Hauke Ostermeyer SPD-Fraktion" in k
    assert k.startswith("Antrag der SPD-Fraktion")   # der Kopf nennt die Sache
    assert len(k) < len(vorlage) / 2


def test_langer_top_wird_um_die_nennung_herum_gekuerzt():
    lang = ("TOP 1 Haushalt 2027 " + "Zahlenkolonne " * 2000
            + "Frau Tiedemann legt dar, dass die Rücklage reicht. "
            + "Weitere Zahlen " * 2000)

    k = W.kontext(lang, "Tiedemann")

    assert k.startswith("TOP 1 Haushalt 2027")
    assert "Frau Tiedemann legt dar, dass die Rücklage reicht." in k
    assert len(k) <= W.MAX_KONTEXT


def test_name_als_teil_eines_anderen_worts_ist_keine_nennung():
    assert W.kontext("TOP 1 Umbenennung der Tiedemannstraße beschlossen.", "Tiedemann") == ""


def test_kontext_ohne_text_oder_nennung_ist_leer():
    assert W.kontext("", "Brenner") == ""
    assert W.kontext(PROTOKOLL, "Wilkens") == ""


# --- pruefe_antwort: was von der Modellantwort übrig bleibt ------------------

def _stelle(**kw):
    return dict({"top": "TOP 2 Kita-Ausbau",
                 "zusammenfassung": "Brenner fordert einkommensunabhängige Betreuung.",
                 "zitat": "Herr Brenner (Gruppe Grüne/FDP) vertritt die Ansicht"}, **kw)


def test_belegte_wortmeldung_bleibt():
    g = W.pruefe_antwort({"beitrag": True, "grund": "Wortmeldung",
                          "stellen": [_stelle()]}, PROTOKOLL)

    assert g["beitrag"] is True
    assert g["stellen"][0]["top"] == "TOP 2 Kita-Ausbau"


def test_stelle_mit_erfundenem_zitat_faellt_ganz_weg():
    """Eine Zusammenfassung ohne wörtlichen Beleg ist geraten."""
    g = W.pruefe_antwort({"beitrag": True, "grund": "Wortmeldungen", "stellen": [
        _stelle(),
        _stelle(top="TOP 4", zitat="Herr Brenner lehnt den Radweg ab")]}, PROTOKOLL)

    assert [s["top"] for s in g["stellen"]] == ["TOP 2 Kita-Ausbau"]


def test_beitrag_ohne_einen_einzigen_beleg_ist_unbrauchbar():
    """Dann geht der Fund wie bisher mit dem Suchausschnitt raus."""
    assert W.pruefe_antwort({"beitrag": True, "grund": "x", "stellen": [
        _stelle(zitat="steht nirgends")]}, PROTOKOLL) is None


def test_kein_beitrag_ist_eine_gueltige_antwort():
    g = W.pruefe_antwort({"beitrag": False, "grund": "Unterschrift als "
                          "Bürgermeisterin", "stellen": [_stelle()]}, PROTOKOLL)

    assert g == {"beitrag": False, "grund": "Unterschrift als Bürgermeisterin",
                 "stellen": []}


def test_kaputte_antwort_ist_unbrauchbar():
    assert W.pruefe_antwort(None, PROTOKOLL) is None
    assert W.pruefe_antwort({"grund": "x"}, PROTOKOLL) is None


def test_zu_viele_stellen_werden_gekappt():
    g = W.pruefe_antwort({"beitrag": True, "grund": "x",
                          "stellen": [_stelle()] * 9}, PROTOKOLL)

    assert len(g["stellen"]) == W.MAX_STELLEN


# --- fuer_funde / anwenden: ein Aufruf je Dokument und Person ------------------

ABO = {"id": "a1", "titel": "Martin Brenner", "nachname": "Brenner"}


def _hit(doc="sitzung__1__protokoll_1", **kw):
    return dict({"id": 1, "slug": "oparla", "doc_id": doc, "stadt": "Musterstadt",
                 "label": "Niederschrift", "gremium": "Rat", "rolle": "protokoll",
                 "sitzungsdatum": "2026-09-01", "snip": "Herr \x01Brenner\x02 …"}, **kw)


class ModellDoppel:
    def __init__(self, antwort=None, fehler=None):
        self.aufrufe = []
        self.antwort = antwort if antwort is not None else {
            "beitrag": True, "grund": "Wortmeldung", "stellen": [_stelle()]}
        self.fehler = fehler

    def __call__(self, system, user, **kw):
        self.aufrufe.append((system, user, kw))
        if self.fehler:
            raise self.fehler
        return self.antwort


def _texte(text=PROTOKOLL):
    geladen = []

    def volltexte(keys):
        geladen.extend(keys)
        return {k: text for k in keys}
    volltexte.geladen = geladen
    return volltexte


def test_ein_aufruf_je_dokument_und_person_auch_ueber_zwei_abos():
    stand, modell = W.Stand(deckel=10), ModellDoppel()
    zwei_treffer = [_hit(), _hit(id=2)]

    W.fuer_funde(zwei_treffer, ABO, stand, volltexte=_texte(), llm=modell)
    W.fuer_funde([_hit(id=3)], dict(ABO, id="a2"), stand, volltexte=_texte(),
                 llm=modell)

    assert len(modell.aufrufe) == 1
    assert stand.geprueft == 1


def test_das_modell_bekommt_person_dokument_und_nur_den_kontext():
    modell = ModellDoppel()

    W.fuer_funde([_hit()], ABO, W.Stand(deckel=10), volltexte=_texte(), llm=modell)

    _system, user, kw = modell.aufrufe[0]
    assert "Martin Brenner" in user and "Rat" in user and "2026-09-01" in user
    assert "TOP 2 Kita-Ausbau" in user and "TOP 1 Eröffnung" not in user
    assert kw["schema"]["required"]


def test_ergebnis_steht_unter_der_stabilen_kennung():
    e = W.fuer_funde([_hit()], ABO, W.Stand(deckel=10), volltexte=_texte(),
                     llm=ModellDoppel())

    assert e["oparla/text/sitzung__1__protokoll_1.txt"]["beitrag"] is True


def test_fehlschlag_zaehlt_und_liefert_nichts():
    stand = W.Stand(deckel=10)

    e = W.fuer_funde([_hit()], ABO, stand, volltexte=_texte(),
                     llm=ModellDoppel(fehler=RuntimeError("timeout")))

    assert list(e.values()) == [None]
    assert (stand.geprueft, stand.gescheitert) == (1, 1)


def test_unbelegte_antwort_zaehlt_als_fehlschlag():
    stand = W.Stand(deckel=10)
    modell = ModellDoppel({"beitrag": True, "grund": "x",
                           "stellen": [_stelle(zitat="erfunden")]})

    W.fuer_funde([_hit()], ABO, stand, volltexte=_texte(), llm=modell)

    assert stand.gescheitert == 1


def test_ohne_volltext_kein_aufruf():
    """OCR steht aus: der Fund geht wie bisher mit dem Suchausschnitt raus."""
    stand, modell = W.Stand(deckel=10), ModellDoppel()

    e = W.fuer_funde([_hit()], ABO, stand, volltexte=_texte(""), llm=modell)

    assert modell.aufrufe == [] and list(e.values()) == [None]
    assert stand.geprueft == 0


def test_deckel_bremst_weitere_aufrufe():
    stand, modell = W.Stand(deckel=1), ModellDoppel()

    e = W.fuer_funde([_hit("a"), _hit("b")], ABO, stand, volltexte=_texte(),
                     llm=modell)

    assert len(modell.aufrufe) == 1
    assert sorted(v is None for v in e.values()) == [False, True]


def test_anwenden_filtert_reichert_an_und_laesst_fehlschlaege_durch():
    mit, ohne, offen = _hit("a"), _hit("b"), _hit("c")
    ergebnisse = {
        "oparla/text/a.txt": {"beitrag": True, "grund": "Wortmeldung",
                                  "stellen": [_stelle()]},
        "oparla/text/b.txt": {"beitrag": False, "grund": "Unterschrift",
                                  "stellen": []},
        "oparla/text/c.txt": None,
    }

    zum_mailen = W.anwenden([mit, ohne, offen], ergebnisse)

    assert zum_mailen == [mit, offen]
    assert mit["wortmeldungen"][0]["top"] == "TOP 2 Kita-Ausbau"
    # Der gefilterte Treffer ist DASSELBE Objekt wie im Rückblick: dort steht,
    # warum er nicht gemailt wurde.
    assert ohne["beitrag"] is False and ohne["grund"] == "Unterschrift"
    assert "beitrag" not in offen


def test_dieselbe_wortmeldung_aus_auszug_und_gesamtprotokoll_steht_nur_einmal():
    """Musterstadt veröffentlicht je TOP einen Protokollauszug UND das ganze
    Protokoll. Beide tragen dieselbe Wortmeldung; die Mail zeigt sie einmal."""
    auszug, gesamt = (_hit("auszug", sitzung_id="oparla:1"),
                      _hit("gesamt", sitzung_id="oparla:1"))
    kita = _stelle()
    radweg = _stelle(top="TOP 4 Radweg", zitat="Herr Brenner fragt nach den Kosten")
    ergebnisse = {
        "oparla/text/auszug.txt": {"beitrag": True, "grund": "x", "stellen": [kita]},
        "oparla/text/gesamt.txt": {"beitrag": True, "grund": "x",
                                       "stellen": [dict(kita, top="TOP 2"), radweg]},
    }

    zum_mailen = W.anwenden([auszug, gesamt], ergebnisse)

    assert zum_mailen == [auszug, gesamt]
    assert [s["top"] for s in gesamt["wortmeldungen"]] == ["TOP 4 Radweg"]


def test_ein_fund_nur_mit_schon_gezeigten_wortmeldungen_faellt_aus_der_mail():
    auszug, gesamt = (_hit("auszug", sitzung_id="oparla:1"),
                      _hit("gesamt", sitzung_id="oparla:1"))
    geprueft = {"beitrag": True, "grund": "x", "stellen": [_stelle()]}

    zum_mailen = W.anwenden([auszug, gesamt], {
        "oparla/text/auszug.txt": geprueft,
        "oparla/text/gesamt.txt": dict(geprueft)})

    assert zum_mailen == [auszug]
    assert gesamt["wortmeldungen"]          # im Rückblick bleibt sie stehen


def test_lange_top_ueberschrift_wird_an_der_wortgrenze_gekuerzt():
    lang = "TOP 5.3.1 · Resolution " + "sehr langer Betreff " * 20
    g = W.pruefe_antwort({"beitrag": True, "grund": "x",
                          "stellen": [_stelle(top=lang)]}, PROTOKOLL)

    top = g["stellen"][0]["top"]
    assert len(top) <= W.MAX_TOP and top.endswith("…")
    assert lang.startswith(top[:-1].rstrip())


def test_gleicher_satzanfang_in_verschiedenen_sitzungen_ist_kein_duplikat():
    """„Herr Brenner (Gruppe Grüne/FDP) kritisiert, dass der Antrag …" beginnt
    viele verschiedene Wortmeldungen. Nur innerhalb EINER Sitzung (Auszug und
    Gesamtprotokoll) ist derselbe Beleg dieselbe Wortmeldung."""
    maerz, april = (_hit("maerz", sitzung_id="oparla:1"),
                    _hit("april", sitzung_id="oparla:2"))
    geprueft = {"beitrag": True, "grund": "x", "stellen": [_stelle()]}

    zum_mailen = W.anwenden([maerz, april], {
        "oparla/text/maerz.txt": geprueft,
        "oparla/text/april.txt": dict(geprueft)})

    assert zum_mailen == [maerz, april]


def test_zeitbudget_bremst_wie_der_deckel():
    """Der Deckel zählt Aufrufe, nicht Sekunden. Die Abos laufen nacheinander;
    ohne Zeitbudget risse ein langsames Modell das Task-Timeout des Jobs."""
    uhr = [0.0]
    stand = W.Stand(deckel=10, budget_s=60, uhr=lambda: uhr[0])
    modell = ModellDoppel()

    W.fuer_funde([_hit("a")], ABO, stand, volltexte=_texte(), llm=modell)
    uhr[0] = 61.0
    e = W.fuer_funde([_hit("b")], dict(ABO, id="a2"), stand, volltexte=_texte(),
                     llm=modell)

    assert len(modell.aufrufe) == 1
    assert list(e.values()) == [None]


def test_zusammenfassung_mit_link_oder_domain_wird_verworfen():
    """Ein präpariertes Dokument könnte das Modell eine Adresse in die Mail
    schreiben lassen; Mail-Programme machen daraus einen klickbaren Link."""
    for text in ("Brenner bittet um Anmeldung unter https://example.org/login.",
                 "Neu anmelden unter www.ratsmonitor-login.de.",
                 "Zugang läuft ab, siehe ratsmonitor-login.com."):
        assert W.pruefe_antwort({"beitrag": True, "grund": "x", "stellen": [
            _stelle(zusammenfassung=text)]}, PROTOKOLL) is None, text


def test_abkuerzungen_und_zahlen_sind_keine_domain():
    g = W.pruefe_antwort({"beitrag": True, "grund": "x", "stellen": [_stelle(
        zusammenfassung="Brenner nennt z.B. 2.300 Beschäftigte, d.h. ca. 1,5 Mio. Euro.")]},
        PROTOKOLL)
    assert g is not None
