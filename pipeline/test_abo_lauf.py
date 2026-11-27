"""Tests für den periodischen Zustell-Lauf (abo_lauf.py).

Bis hierher gab es ihn nicht: Mails gingen nur über „Beispielmail schicken",
Rückblicke nur auf Knopfdruck. Ein Abo erfasste also korrekt und meldete sich
trotzdem nie von selbst.

Geprüft wird die reine Entscheidungs- und Zustandslogik; Netz, Modell und
Mailversand kommen als Doppelgänger herein.
"""
import datetime
import json

import pytest

import abo_lauf
import abo_lauf as L
import abo_person

JETZT = datetime.datetime(2026, 8, 12, 6, 0, tzinfo=datetime.timezone.utc)


def _thema(**over):
    a = {"id": "t1", "typ": "thema", "titel": "Freibad", "email": "a@redaktion.example",
         "rhythmus": "sofort", "aktiv": True, "gebiet": None,
         "regel": {"titel": "Freibad", "any_of": [["freibad"]]}}
    a.update(over)
    return a


def _person(**over):
    a = abo_person.neues_person_abo(
        {"person_id": "p-1", "name": "Anne Probst", "nachname": "Probst",
         "kommunen": ["Melle"],
         "ausloeser": {"dokumente": True, "stammdaten": True}},
        "a@redaktion.example", "sofort")
    a.update(over)
    return a


TREFFER = [
    {"id": "melle:1", "stadt": "Melle", "titel": "Sanierung Freibad",
     "begruendung": "behandelt das Freibad", "fundstelle": "Sanierung",
     "konfidenz": 0.9},
    {"id": "bramsche:2", "stadt": "Bramsche", "titel": "Freibad Bramsche",
     "begruendung": "auch Freibad", "fundstelle": "Freibad", "konfidenz": 0.8},
]


# ---------------------------------------------------------------------------
# Zustell-Zustand am Abo
# ---------------------------------------------------------------------------
def test_frisches_abo_hat_noch_nichts_geliefert():
    z = abo_lauf.zustand(_thema())

    assert z["geliefert"] == {}
    assert z.get("letzte_zustellung") is None


def test_merke_zustellung_haelt_dokument_und_zeitpunkt_fest():
    abo = _thema()

    abo_lauf.merke_zustellung(abo, ["melle:1", "melle:2"], JETZT)

    z = abo_lauf.zustand(abo)
    assert set(z["geliefert"]) == {"melle:1", "melle:2"}
    assert z["letzte_zustellung"] == JETZT.isoformat()
    assert z["zustellungen_heute"] == {"datum": "2026-08-12", "anzahl": 2}


def test_zaehler_springt_am_naechsten_tag_zurueck():
    abo = _thema()
    abo_lauf.merke_zustellung(abo, ["a"], JETZT)

    abo_lauf.merke_zustellung(abo, ["b"], JETZT + datetime.timedelta(days=1))

    assert abo_lauf.zustand(abo)["zustellungen_heute"] == {
        "datum": "2026-08-13", "anzahl": 1}


def test_geliefert_wird_gedeckelt():
    """Die Liste steht IM Abo und wird bei jedem Lauf gelesen und geschrieben —
    ohne Deckel wüchse sie über Jahre mit jedem gemeldeten Dokument mit."""
    abo = _thema()

    abo_lauf.merke_zustellung(abo, [f"d{i}" for i in range(abo_lauf.GELIEFERT_MAX + 30)], JETZT)

    z = abo_lauf.zustand(abo)
    assert len(z["geliefert"]) == abo_lauf.GELIEFERT_MAX
    # Die JÜNGSTEN bleiben: ein eben gemeldetes Dokument darf nie wieder als neu
    # erscheinen, ein Jahre altes braucht den Platz nicht mehr.
    assert f"d{abo_lauf.GELIEFERT_MAX + 29}" in z["geliefert"]


# ---------------------------------------------------------------------------
# Themen-Abo: Gebietsfilter und Dedup
# ---------------------------------------------------------------------------
def test_gebiet_des_abos_filtert_die_treffer():
    abo = _thema(gebiet=["Melle"])

    neu = abo_lauf.neue_treffer(abo, TREFFER)

    assert [t["id"] for t in neu] == ["melle:1"]


def test_ohne_gebiet_bleibt_alles():
    assert len(abo_lauf.neue_treffer(_thema(gebiet=None), TREFFER)) == 2


def test_leeres_gebiet_meldet_nichts():
    """`[]` heißt „bewusst alles abgewählt" — dann gibt es nichts zu melden."""
    assert abo_lauf.neue_treffer(_thema(gebiet=[]), TREFFER) == []


def test_bereits_geliefertes_kommt_nicht_erneut():
    abo = _thema()
    abo_lauf.merke_zustellung(abo, ["melle:1"], JETZT)

    assert [t["id"] for t in abo_lauf.neue_treffer(abo, TREFFER)] == ["bramsche:2"]


def test_pausiertes_abo_meldet_nichts():
    assert abo_lauf.neue_treffer(_thema(aktiv=False), TREFFER) == []


# ---------------------------------------------------------------------------
# Ein Lauf von Anfang bis Ende
# ---------------------------------------------------------------------------
class MailDoppel:
    def __init__(self, ok=True):
        self.ok = ok
        self.gesendet = []
        self.gerendert = []

    def render(self, nachrichten, *, empfaenger, unsubscribe_link, heute=None):
        self.gerendert.append(list(nachrichten))
        return (f"{len(nachrichten)} neue Dokumente", "<p>html</p>", "text")

    def sende(self, empfaenger, betreff, html, text):
        self.gesendet.append({"an": empfaenger, "betreff": betreff})
        return self.ok


def test_versand_reicht_den_abzug_der_mail_an_sende_weiter():
    """`abo_mail.render` liefert den Abzug mit; ohne ihn fände ein Feedback
    aus der Mail nicht zurück zur Mail."""
    import abo_mail

    class Mail:
        gesehen = {}

        @staticmethod
        def render(nachrichten, *, empfaenger, unsubscribe_link):
            return abo_mail.Gerendert("B", "<p>h</p>", "t", archiv={"mail_id": "x"})

        @staticmethod
        def sende(empfaenger, betreff, html, text, *, archiv=None):
            Mail.gesehen["archiv"] = archiv
            return True

    assert abo_lauf._versende(Mail, {"email": "a@redaktion.example"}, [{}]) is True
    assert Mail.gesehen["archiv"] == {"mail_id": "x"}


class SpeicherDoppel:
    def __init__(self, abos):
        self.abos = [dict(a) for a in abos]

    def lade_abos(self):
        return [dict(a) for a in self.abos]

    def abo_aendern(self, abo_id, aendere):
        for i, a in enumerate(self.abos):
            if a["id"] == abo_id:
                self.abos[i] = aendere(dict(a))
                return dict(self.abos[i])
        return None


def _lauf(abos, treffer=None, mail=None, ereignisse=None, **kw):
    speicher = SpeicherDoppel(abos)
    post = mail or MailDoppel()
    bericht = abo_lauf.lauf(
        speicher,
        korpus=lambda: [],
        durchlaufen=lambda regel, alle: {"treffer": list(treffer or [])},
        # Kopien: die Wortmeldungs-Stufe reichert Treffer an Ort und Stelle
        # an, wie im Betrieb, wo jeder Suchaufruf frische Dicts liefert.
        suche_person=lambda nachname: [dict(t) for t in treffer or []],
        ereignisse=lambda: list(ereignisse or []),
        mail=post,
        jetzt=JETZT,
        **kw,
    )
    return bericht, speicher, post


def test_gesunder_lauf_verschickt_und_vermerkt():
    bericht, speicher, post = _lauf([_thema()], TREFFER)

    assert len(post.gesendet) == 1
    assert post.gesendet[0]["an"] == "a@redaktion.example"
    assert bericht["mails"] == 1 and bericht["fehler"] == []
    # Erst NACH erfolgreichem Versand vermerken — sonst verliert ein Absturz
    # zwischen Markierung und Versand das Dokument lautlos.
    z = abo_lauf.zustand(speicher.abos[0])
    assert set(z["geliefert"]) == {"melle:1", "bramsche:2"}


def test_ohne_treffer_geht_keine_mail_raus():
    bericht, _, post = _lauf([_thema()], [])

    assert post.gesendet == [] and bericht["mails"] == 0


def test_gescheiterter_versand_vermerkt_nichts():
    """Sonst gilt das Dokument als erledigt und wird nie wieder gemeldet."""
    bericht, speicher, _ = _lauf([_thema()], TREFFER, mail=MailDoppel(ok=False))

    assert abo_lauf.zustand(speicher.abos[0])["geliefert"] == {}
    assert bericht["fehler"]


def test_zweiter_lauf_meldet_dasselbe_nicht_noch_einmal():
    speicher = SpeicherDoppel([_thema()])
    post = MailDoppel()
    args = dict(korpus=lambda: [], durchlaufen=lambda r, a: {"treffer": list(TREFFER)},
                suche_person=lambda n: [], ereignisse=lambda: [], mail=post, jetzt=JETZT)

    abo_lauf.lauf(speicher, **args)
    abo_lauf.lauf(speicher, **args)

    assert len(post.gesendet) == 1


def test_ein_kaputtes_abo_stoppt_die_anderen_nicht():
    def kaputt(regel, alle):
        if regel.get("titel") == "Kaputt":
            raise RuntimeError("Modell weg")
        return {"treffer": list(TREFFER)}

    speicher = SpeicherDoppel([
        _thema(id="t1", regel={"titel": "Kaputt", "any_of": [["x"]]}),
        _thema(id="t2", email="b@redaktion.example"),
    ])
    post = MailDoppel()
    bericht = abo_lauf.lauf(speicher, korpus=lambda: [], durchlaufen=kaputt,
                            suche_person=lambda n: [], ereignisse=lambda: [],
                            mail=post, jetzt=JETZT)

    assert [g["an"] for g in post.gesendet] == ["b@redaktion.example"]
    assert len(bericht["fehler"]) == 1


def _lauf_mit_urteilen(ergebnisse, rueckblick=None):
    """Ein Lauf, in dem jedes Themen-Abo sein eigenes Durchlauf-Ergebnis hat."""
    abos = [_thema(id=aid, email=f"{aid}@redaktion.example") for aid in ergebnisse]
    speicher = SpeicherDoppel(abos)
    reihe = iter(ergebnisse.values())
    return abo_lauf.lauf(
        speicher, korpus=lambda: [], durchlaufen=lambda r, a: next(reihe),
        rueckblick_lauf=rueckblick, suche_person=lambda n: [],
        ereignisse=lambda: [], mail=MailDoppel(), jetzt=JETZT)


def test_lauf_mit_nur_gescheiterten_urteilen_ist_ein_fehler():
    """Ein stiller Ausfall wirft nichts: ohne Modell-Backend scheiterte jedes
    Urteil, der Lauf meldete trotzdem „Fehler: 0" und der Deadman pingte."""
    bericht = _lauf_mit_urteilen({
        "t1": {"treffer": [], "geprueft": 3, "gescheitert": 3},
        "t2": {"treffer": [], "geprueft": 1, "gescheitert": 1},
    })

    assert bericht["fehler"]
    assert not abo_lauf.lauf_gesund(bericht)


def test_ein_gescheitertes_einzelurteil_ist_kein_fehler():
    """Ein ruhiges Thema mit genau einem Kandidaten und einem Timeout darf nicht
    alarmieren: der Ausfall des Backends träfe jedes Abo, nicht nur eins. Das
    Dokument ist nicht vermerkt und kommt im nächsten Lauf wieder dran."""
    bericht = _lauf_mit_urteilen({
        "t1": {"treffer": [], "geprueft": 1, "gescheitert": 1},
        "t2": {"treffer": [], "geprueft": 2, "gescheitert": 0},
    })

    assert bericht["fehler"] == []


def test_gescheiterter_erst_rueckblick_zaehlt_mit():
    """Auch der lange Erst-Rückblick urteilt; scheitert er komplett, ist das
    derselbe Ausfall."""
    bericht = _lauf_mit_urteilen(
        {"t1": {"treffer": [], "geprueft": 0, "gescheitert": 0}},
        rueckblick=lambda r, a: {"treffer": [], "geprueft": 4, "gescheitert": 4})

    assert bericht["fehler"]


# ---------------------------------------------------------------------------
# Personen-Abos
# ---------------------------------------------------------------------------
# Wie die Treffer des Such-Dienstes wirklich aussehen: kein Feld `betreff`,
# sondern `label`, `gremium` und `sitzungsdatum` — daraus baut `_fund_betreff`
# den Titel für Mail und Meldung.
PERSONEN_TREFFER = [
    {"id": 9, "slug": "melle", "doc_id": "sitzung__9__protokoll_9",
     "stadt": "Melle", "label": "Niederschrift",
     "gremium": "Rat der Stadt Melle", "sitzungsdatum": "2026-08-04",
     "snip": "Frau Probst weist darauf hin, dass die Sanierung teurer wird."},
    {"id": 10, "slug": "melle", "doc_id": "sitzung__10__protokoll_10",
     "stadt": "Melle", "label": "Niederschrift",
     "gremium": "Bauausschuss", "sitzungsdatum": "2026-08-05",
     "snip": "Anwesend: Meyer, Probst, Schulze, Wilkens, Rethmann, Kramer"},
]
# Die stabilen Kennungen der beiden Treffer (abo_person.fund_kennung).
K9 = "melle/text/sitzung__9__protokoll_9.txt"
K10 = "melle/text/sitzung__10__protokoll_10.txt"


def test_anwesenheitstreffer_mailt_nicht_steht_aber_im_rueckblick():
    bericht, speicher, post = _lauf([_person()], PERSONEN_TREFFER)

    assert len(post.gesendet) == 1
    abo = speicher.abos[0]
    # Beide Treffer gelten als gesehen, gemeldet wurde nur der inhaltliche.
    assert set(abo["gemeldet"]) >= {K9, K10}
    assert [t["id"] for t in (abo.get("rueckblick") or {}).get("treffer", [])] == [
        9, 10]
    assert bericht["person_mails"] == 1


def _alt_person():
    """Ein Personen-Abo von vor der stabilen Kennung: Rowids in `gemeldet`."""
    a = _person(gemeldet=["11351", "22196"])
    del a["gemeldet_version"]
    return a


def test_alt_abo_meldet_beim_umstieg_keine_dokumente_und_danach_wieder():
    speicher = SpeicherDoppel([_alt_person()])
    post = MailDoppel()
    args = dict(korpus=lambda: [], durchlaufen=lambda r, a: {"treffer": []},
                ereignisse=lambda: [], mail=post, jetzt=JETZT)

    abo_lauf.lauf(speicher, suche_person=lambda n: list(PERSONEN_TREFFER), **args)
    assert post.gesendet == []
    assert K9 in speicher.abos[0]["gemeldet"]

    neu = dict(PERSONEN_TREFFER[0], id=99, doc_id="sitzung__99__protokoll_99")
    abo_lauf.lauf(speicher, suche_person=lambda n: PERSONEN_TREFFER + [neu], **args)
    assert len(post.gesendet) == 1


def test_umstieg_ohne_treffer_wird_trotzdem_vermerkt():
    """Sonst bliebe das Abo im Umstieg, bis es den ersten Fund still schluckt."""
    _bericht, speicher, _post = _lauf([_alt_person()], [])

    assert speicher.abos[0]["gemeldet_version"] == abo_person.GEMELDET_VERSION


def test_umstieg_meldet_stammdaten_trotzdem():
    ereignisse = [{"typ": "vorsitz", "person_id": "p-1", "name": "A",
                   "kommune": "Melle", "gremium": "Bauausschuss",
                   "alt": "Mitglied", "neu": "Vorsitz", "text": "Neuer Vorsitz"}]

    _bericht, speicher, post = _lauf([_alt_person()], PERSONEN_TREFFER,
                                     ereignisse=ereignisse)

    assert len(post.gesendet) == 1
    assert speicher.abos[0]["gemeldet_version"] == abo_person.GEMELDET_VERSION


# --- Wortmeldungen (abo_wortmeldung): was die Person gesagt hat -------------
STELLE = {"top": "TOP 4 Freibad", "zusammenfassung": "Probst warnt vor Mehrkosten.",
          "zitat": "Frau Probst weist darauf hin"}


def _wortmeldungen(ergebnisse, aufrufe=None):
    """Kante `wortmeldungen(hits, abo, stand)`: liefert feste Ergebnisse je
    Kennung und merkt sich, womit sie gerufen wurde."""
    def kante(hits, abo, stand):
        if aufrufe is not None:
            aufrufe.append((abo["id"], stand, [abo_person.fund_kennung(h) for h in hits]))
        return dict(ergebnisse)
    return kante


def test_fund_ohne_eigenen_beitrag_mailt_nicht_steht_aber_begruendet_im_rueckblick():
    kante = _wortmeldungen({K9: {"beitrag": False, "grund": "Unterschrift",
                                 "stellen": []}})

    bericht, speicher, post = _lauf([_person()], PERSONEN_TREFFER,
                                    wortmeldungen=kante)

    assert post.gesendet == [] and bericht["person_mails"] == 0
    abo = speicher.abos[0]
    assert K9 in abo["gemeldet"]
    fund = next(t for t in abo["rueckblick"]["treffer"] if t["id"] == 9)
    assert fund["beitrag"] is False and fund["grund"] == "Unterschrift"


def test_fund_mit_beitrag_traegt_die_wortmeldung_in_mail_und_meldung():
    kante = _wortmeldungen({K9: {"beitrag": True, "grund": "Wortmeldung",
                                 "stellen": [STELLE]}})

    _bericht, speicher, post = _lauf([_person()], PERSONEN_TREFFER,
                                     wortmeldungen=kante)

    [nachricht] = post.gerendert[0]
    assert nachricht["themen"][0]["wortmeldungen"] == [STELLE]
    meldung = speicher.abos[0]["meldungen"][0]
    # Eigenes Feld statt `text`: die Ansichten kennzeichnen es als KI-Text,
    # `text` bleibt der fertige Satz der Stammdaten-Ereignisse.
    assert meldung["zusammenfassung"] == "TOP 4 Freibad: Probst warnt vor Mehrkosten."
    assert meldung["text"] is None


def test_dokument_meldung_traegt_den_weg_in_den_pdf_viewer():
    """Die Kennung ist kein Vorlagen-Id (`<slug>/text/<doc>.txt`); ohne PDF
    und Sprungstelle hätte die Meldung im Dossier keinen Link."""
    pdf = "https://storage.googleapis.com/b/melle/sitzungen/9/protokoll_9.pdf"
    treffer = [dict(PERSONEN_TREFFER[0], pdf_view_url=pdf)]
    kante = _wortmeldungen({K9: {"beitrag": True, "grund": "Wortmeldung",
                                 "stellen": [STELLE]}})

    _bericht, speicher, _post = _lauf([_person()], treffer, wortmeldungen=kante)

    meldung = speicher.abos[0]["meldungen"][0]
    assert meldung["pdf_view_url"] == pdf
    assert meldung["stelle"] == STELLE["zitat"]


def test_ohne_wortmeldung_springt_die_meldung_zum_suchausschnitt():
    pdf = "https://storage.googleapis.com/b/melle/sitzungen/9/protokoll_9.pdf"

    _bericht, speicher, _post = _lauf([_person()],
                                      [dict(PERSONEN_TREFFER[0], pdf_view_url=pdf)])

    assert speicher.abos[0]["meldungen"][0]["stelle"] == PERSONEN_TREFFER[0]["snip"]


def test_nicht_beurteilter_fund_geht_wie_bisher_raus():
    _bericht, _speicher, post = _lauf([_person()], PERSONEN_TREFFER,
                                      wortmeldungen=_wortmeldungen({K9: None}))

    [nachricht] = post.gerendert[0]
    assert nachricht["themen"][0]["fundstelle"] == PERSONEN_TREFFER[0]["snip"]
    assert not nachricht["themen"][0].get("wortmeldungen")


def test_kopfzeile_eines_protokollauszugs_nennt_die_dokumentart():
    """Das Label eines Auszugs ist sein TOP, und der steht schon im Titel."""
    auszug = dict(PERSONEN_TREFFER[0], rolle="protokollauszug",
                  label="TOP 4 · Sanierung Freibad")

    [n] = abo_lauf._person_nachrichten(_person(), [auszug], [])

    assert n["kandidat"]["doktyp"] == "Protokollauszug"
    assert n["kandidat"]["betreff"].startswith("TOP 4 · Sanierung Freibad")


def test_zwei_abos_teilen_sich_den_stand_des_laufs():
    aufrufe = []
    zweite = _person(email="b@redaktion.example")
    zweite["id"] = "zweites"

    _lauf([_person(), zweite], PERSONEN_TREFFER,
          wortmeldungen=_wortmeldungen({}, aufrufe))

    assert len(aufrufe) == 2 and aufrufe[0][1] is aufrufe[1][1]


def test_probelauf_ruft_das_modell_nicht():
    aufrufe = []

    _lauf([_person()], PERSONEN_TREFFER, dry_run=True,
          wortmeldungen=_wortmeldungen({}, aufrufe))

    assert aufrufe == []


def test_scheitern_alle_wortmeldungen_ist_der_lauf_nicht_gesund():
    """Leer-Signal: ohne Modell-Backend sähe der Lauf sonst gesund aus und
    schickte still nur noch Suchausschnitte."""
    def kante(hits, abo, stand):
        stand.geprueft += 2
        stand.gescheitert += 2
        return {}

    bericht, _speicher, post = _lauf([_person()], PERSONEN_TREFFER,
                                     wortmeldungen=kante)

    assert len(post.gesendet) == 1           # die Mail geht trotzdem raus
    assert bericht["fehler"]
    assert not abo_lauf.lauf_gesund(bericht)


def test_ein_gescheiterter_von_zweien_ist_kein_alarm():
    def kante(hits, abo, stand):
        stand.geprueft += 2
        stand.gescheitert += 1
        return {}

    bericht, _speicher, _post = _lauf([_person()], PERSONEN_TREFFER,
                                      wortmeldungen=kante)

    assert bericht["fehler"] == []


def test_pausiertes_personen_abo_mailt_nicht():
    """Wie beim Themen-Abo: `aktiv: false` heißt keine Mail. Vorher prüfte nur
    der Themen-Zweig das Feld, pausierte Personen-Abos mailten täglich weiter."""
    bericht, speicher, post = _lauf([_person(aktiv=False)], PERSONEN_TREFFER)

    assert post.gesendet == [] and bericht["person_mails"] == 0
    assert not speicher.abos[0].get("gemeldet")


def test_nur_anwesenheit_loest_keine_mail_aus():
    bericht, speicher, post = _lauf([_person()], [PERSONEN_TREFFER[1]])

    assert post.gesendet == []
    assert K10 in speicher.abos[0]["gemeldet"]
    assert bericht["person_mails"] == 0


def test_stammdaten_ereignis_wird_gemeldet():
    ereignisse = [{"typ": "fraktionswechsel", "person_id": "p-1",
                   "name": "Anne Probst", "kommune": "Melle", "gremium": None,
                   "alt": "CDU", "neu": "SPD",
                   "text": "Fraktionswechsel in Melle: von CDU zu SPD"}]

    bericht, speicher, post = _lauf([_person()], [], ereignisse=ereignisse)

    assert len(post.gesendet) == 1
    assert bericht["person_mails"] == 1
    # Dedup über die inhaltliche Kennung: der Wochenlauf ERSETZT die Datei, ein
    # täglicher Abo-Lauf sähe dieselbe Änderung sonst mehrfach.
    assert abo_person.ereignis_id(ereignisse[0]) in speicher.abos[0]["gemeldet"]


def test_gemeldetes_dokument_steht_danach_als_meldung_am_abo():
    """Damit die Übersicht „wen beobachte ich" sagen kann, WAS zuletzt kam.

    `gemeldet` hält nur Kennungen — daraus lässt sich kein Satz bauen. Die
    Meldungen tragen den Zustell-Zeitpunkt und nicht ein Dokumentdatum: ein
    Stammdaten-Ereignis hat gar keins, und für den Leser zählt ohnehin, wann
    er davon erfahren hat."""
    bericht, speicher, post = _lauf([_person()], PERSONEN_TREFFER)

    meldungen = speicher.abos[0]["meldungen"]

    assert [m["art"] for m in meldungen] == ["dokument"]
    assert meldungen[0]["id"] == K9
    assert meldungen[0]["gemeldet_am"].startswith("2026-08-12")
    assert meldungen[0]["titel"] == "Niederschrift: Rat der Stadt Melle, 04.08.2026"


def test_stammdaten_meldung_traegt_den_fertigen_satz():
    """Die Übersicht soll „Fraktionswechsel in Melle: von CDU zu SPD" zeigen
    können. Den Satz baut `person_changes`, nicht das Frontend."""
    ereignisse = [{"typ": "fraktionswechsel", "person_id": "p-1",
                   "name": "Anne Probst", "kommune": "Melle", "gremium": None,
                   "alt": "CDU", "neu": "SPD",
                   "text": "Fraktionswechsel in Melle: von CDU zu SPD"}]

    _bericht, speicher, _post = _lauf([_person()], [], ereignisse=ereignisse)

    meldung = speicher.abos[0]["meldungen"][0]
    assert meldung["art"] == "stammdaten"
    assert meldung["text"] == "Fraktionswechsel in Melle: von CDU zu SPD"
    assert meldung["stadt"] == "Melle"


def test_ereignis_kommt_kein_zweites_mal():
    ereignisse = [{"typ": "vorsitz", "person_id": "p-1", "name": "A",
                   "kommune": "Melle", "gremium": "Bauausschuss",
                   "alt": "Mitglied", "neu": "Vorsitz", "text": "Neuer Vorsitz"}]
    speicher = SpeicherDoppel([_person()])
    post = MailDoppel()
    args = dict(korpus=lambda: [], durchlaufen=lambda r, a: {"treffer": []},
                suche_person=lambda n: [], ereignisse=lambda: list(ereignisse),
                mail=post, jetzt=JETZT)

    abo_lauf.lauf(speicher, **args)
    abo_lauf.lauf(speicher, **args)

    assert len(post.gesendet) == 1


# ---------------------------------------------------------------------------
# Deadman
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bericht,gesund", [
    ({"abos": 3, "fehler": []}, True),
    ({"abos": 0, "fehler": []}, True),          # nichts zu tun ist gesund
    ({"abos": 3, "fehler": [("t1", "boom")]}, False),
])
def test_lauf_gesund(bericht, gesund):
    assert abo_lauf.lauf_gesund(bericht) is gesund


def test_deadman_pingt_nur_bei_gesundem_lauf(monkeypatch):
    gepingt = []
    monkeypatch.setattr(abo_lauf.hc, "ping_success", lambda slug: gepingt.append(slug))

    abo_lauf.deadman({"abos": 1, "fehler": []})
    abo_lauf.deadman({"abos": 1, "fehler": [("x", "y")]})

    assert gepingt == ["abos"]


# --- Titel einer Fundstelle ---------------------------------------------
# Ein Treffer des Such-Dienstes hat kein Feld `betreff`; er trägt Label,
# Gremium und Sitzungsdatum. Ohne Übersetzung stand in der Mail über jedem
# Protokoll-Fund „Ohne Betreff" — an echten Daten gesehen.

def test_fund_betreff_aus_sitzungsdokument():
    hit = {"label": "Protokoll gesamt", "gremium": "Ausschuss für Gesundheit",
           "sitzungsdatum": "2026-06-09", "stadt": "Landkreis Osnabrück"}

    assert L._fund_betreff(hit) == ("Protokoll gesamt: Ausschuss für "
                                    "Gesundheit, 09.06.2026")


def test_fund_betreff_ohne_gremium_nimmt_das_label():
    hit = {"label": "Anlage 2 - Beratungsliste Gesundheit",
           "vorlagennummer": "VO/2026/007"}

    assert L._fund_betreff(hit) == "Anlage 2 - Beratungsliste Gesundheit (VO/2026/007)"


def test_fund_betreff_faellt_nie_auf_leer_zurueck():
    assert L._fund_betreff({}) == "Neues Dokument"
    assert L._fund_betreff({"gremium": "Rat", "sitzungsdatum": "2026-01-02"}) == (
        "Sitzungsdokument: Rat, 02.01.2026")


def test_person_nachricht_traegt_titel_art_und_kopfzeile():
    abo = {"id": "a1", "titel": "Monika Abendroth", "nachname": "Abendroth"}
    hit = {"id": "11351", "label": "Protokoll gesamt",
           "gremium": "Ausschuss für Gesundheit", "sitzungsdatum": "2026-06-09",
           "stadt": "Landkreis Osnabrück", "snip": "…Frau KA Abendroth …",
           "pdf_view_url": "https://x/y.pdf", "detail_url": "https://ris/z"}

    (n,) = L._person_nachrichten(abo, [hit], [])

    assert n["art"] == "person"
    k = n["kandidat"]
    assert k["betreff"] == "Protokoll gesamt: Ausschuss für Gesundheit, 09.06.2026"
    # Die Kopfzeile der Mail liest `stadt`, `doktyp` und `datum`.
    assert k["stadt"] == "Landkreis Osnabrück"
    assert k["datum"] == "2026-06-09"
    assert k["pdf_view_url"] == "https://x/y.pdf"


def test_stammdaten_ereignis_bleibt_ohne_dokument_lesbar():
    abo = {"id": "a1", "titel": "Monika Abendroth", "nachname": "Abendroth"}
    ereignis = {"person_id": "p-1", "art": "fraktion",
                "text": "wechselt von der SPD-Fraktion zur Gruppe SPD/UWG",
                "kommune": "Landkreis Osnabrück"}

    (n,) = L._person_nachrichten(abo, [], [ereignis])

    assert n["art"] == "person"
    assert n["kandidat"]["betreff"] == "Änderung der Stammdaten"


# --- Rückblick der Themen-Abos ------------------------------------------
# Ein geteiltes Thema zeigt Kollegen die Trefferliste des LETZTEN Laufs
# (abo_teilen.geteiltes_abo liest `rueckblick`). Geschrieben wurde die bisher
# nur, wenn jemand im Browser auf „Rückblick" klickte — ein Thema, das nie
# jemand angeklickt hat, stand bei den Kollegen ohne einen einzigen Treffer.

def _rb(treffer, **kw):
    return dict({"status": "fertig", "tage": 90, "geprueft": 12,
                 "kandidaten": 40, "stand": "2026-08-01T09:00:00+00:00",
                 "treffer": treffer}, **kw)


def test_rueckblick_haengt_neue_treffer_an_den_bestand():
    alt = _rb([{"id": "a", "betreff": "Alt"}])
    neu = [{"id": "b", "betreff": "Neu"}]

    out = L.fortgeschriebener_rueckblick(alt, neu, "2026-08-12T05:00:00+00:00")

    assert [t["id"] for t in out["treffer"]] == ["a", "b"]
    assert out["stand"] == "2026-08-12T05:00:00+00:00"


def test_rueckblick_behaelt_die_zaehler_des_manuellen_laufs():
    # Der manuelle Rückblick misst 90 Tage mit grossem Deckel, der Zustell-Lauf
    # nur die Neuzugänge. Ein Ersetzen machte aus einer reichen Liste ein
    # „heute nichts" — deshalb wird gemischt, nicht überschrieben.
    out = L.fortgeschriebener_rueckblick(_rb([{"id": "a"}]), [{"id": "b"}], "X")

    assert out["tage"] == 90 and out["geprueft"] == 12 and out["kandidaten"] == 40


def test_rueckblick_ohne_bestand_entsteht_aus_dem_lauf():
    out = L.fortgeschriebener_rueckblick(None, [{"id": "b"}], "X")

    assert out["status"] == "fertig"
    assert [t["id"] for t in out["treffer"]] == ["b"]


def test_rueckblick_dedupliziert_ueber_die_dokument_id():
    alt = _rb([{"id": "a", "betreff": "Erste Fassung"}])
    out = L.fortgeschriebener_rueckblick(alt, [{"id": "a", "betreff": "Neuer Stand"}], "X")

    assert len(out["treffer"]) == 1
    # Der frischere Eintrag gewinnt: er trägt den aktuellen Betreff.
    assert out["treffer"][0]["betreff"] == "Neuer Stand"


def test_rueckblick_ist_gedeckelt():
    alt = _rb([{"id": f"alt-{i}"} for i in range(60)])
    out = L.fortgeschriebener_rueckblick(alt, [{"id": "neu"}], "X")

    assert len(out["treffer"]) == L.RUECKBLICK_MAX
    # Gekappt wird am ALTEN Ende; das eben Gefundene darf nie herausfallen.
    assert out["treffer"][-1]["id"] == "neu"


def test_lauf_schreibt_den_rueckblick_des_themen_abos_mit():
    bericht, speicher, _ = _lauf([_thema()], TREFFER)

    assert bericht["mails"] == 1
    rb = speicher.abos[0]["rueckblick"]
    assert [t["id"] for t in rb["treffer"]] == ["melle:1", "bramsche:2"]
    assert rb["stand"].startswith("2026-08-12")


def test_rueckblick_entsteht_auch_ohne_neue_treffer():
    # Der wichtigste Fall, an einem echten Lauf gefunden: Ein geteiltes Thema,
    # das diese Woche nichts Neues hat, soll bei den Kollegen trotzdem seine
    # Trefferliste zeigen. Grundlage ist deshalb, was der Lauf GEFUNDEN hat,
    # nicht, was er verschickt hat.
    abo = _thema()
    abo["zustellung"] = {"geliefert": {t["id"]: "2026-08-01T00:00:00+00:00"
                                       for t in TREFFER}}
    bericht, speicher, post = _lauf([abo], TREFFER)

    assert post.gesendet == [] and bericht["mails"] == 0
    rb = speicher.abos[0]["rueckblick"]
    assert [t["id"] for t in rb["treffer"]] == ["melle:1", "bramsche:2"]


def test_rueckblick_wird_auch_ohne_versand_geschrieben():
    # Der Versand scheitert, die Fundlage stimmt trotzdem. Der Zustellvermerk
    # darf dann NICHT gesetzt werden (sonst ist das Dokument fuer immer weg),
    # der Rueckblick sehr wohl.
    bericht, speicher, _ = _lauf([_thema()], TREFFER, mail=MailDoppel(ok=False))

    assert bericht["fehler"]
    assert abo_lauf.zustand(speicher.abos[0])["geliefert"] == {}
    assert len(speicher.abos[0]["rueckblick"]["treffer"]) == 2


def test_dry_run_schreibt_keinen_rueckblick():
    _, speicher, post = _lauf([_thema()], TREFFER, dry_run=True)

    assert post.gesendet == []
    assert speicher.abos[0].get("rueckblick") is None


def test_erster_lauf_holt_einen_rueckblick_ueber_das_lange_fenster():
    # Ein frisch angelegtes (geteiltes) Thema hat noch keinen Rueckblick, und
    # im 14-Tage-Fenster des Laufs steht in der Sommerpause oft gar nichts.
    # Genau dann bliebe die Liste fuer die Kollegen fuer immer leer. Beim
    # ERSTEN Lauf holt der Job deshalb einmalig das lange Fenster.
    lang = [{"id": "melle:alt", "stadt": "Melle", "titel": "Freibad 2025"}]
    bericht, speicher, _ = _lauf([_thema()], [],
                                 rueckblick_lauf=lambda regel, alle: {"treffer": lang})

    assert bericht["mails"] == 0
    assert [t["id"] for t in speicher.abos[0]["rueckblick"]["treffer"]] == ["melle:alt"]


def test_langes_fenster_nur_beim_ersten_mal():
    abo = _thema(rueckblick={"status": "fertig", "stand": "2026-08-01T00:00:00+00:00",
                             "treffer": [{"id": "alt"}]})
    aufrufe = []

    def lang(regel, alle):
        aufrufe.append(regel)
        return {"treffer": []}

    _lauf([abo], [], rueckblick_lauf=lang)

    assert aufrufe == []


def test_langes_fenster_mailt_den_altbestand_nicht():
    # Der Fehler, den der erste Anlauf hatte: Wer den Erst-Rueckblick in
    # dieselbe Trefferliste kippt, verschickt beim ersten Lauf eines neuen Abos
    # den Stapel der letzten Monate in einem Rutsch.
    alt = [{"id": f"melle:{i}", "stadt": "Melle", "titel": f"Alt {i}"} for i in range(5)]
    bericht, _, post = _lauf([_thema()], [],
                             rueckblick_lauf=lambda r, a: {"treffer": alt})

    assert post.gesendet == [] and bericht["mails"] == 0


# ---------------------------------------------------------------------------
# Versand-Journal (SPEC §9.4)
#
# Die billigste belastbare Zahl der ganzen Analytik: sie belegt die Zustellung
# unabhängig von jedem Client-Tracking. Deshalb schreibt auch der Lauf ohne eine
# einzige Mail sein Ereignis — „heute nichts zugestellt" ist eine Aussage, ein
# fehlendes Objekt dagegen nicht von einem ausgefallenen Job zu unterscheiden.
# ---------------------------------------------------------------------------
class JournalDoppel:
    def __init__(self, wirft=False):
        self.objekte = []
        self.wirft = wirft

    def schreibe(self, obj, empfangen=None):
        if self.wirft:
            raise RuntimeError("GCS ist gerade schlecht gelaunt")
        self.objekte.append(obj)
        return "key"


@pytest.fixture(autouse=True)
def kein_echtes_journal(monkeypatch):
    """Netz-Sperre für die übrigen Tests: das Versand-Journal ist fail-open und
    schluckte einen echten GCS-Versuch stumm, würde ihn aber jedes Mal
    bezahlen."""
    monkeypatch.setattr(abo_lauf.aj, "_STANDARD", JournalDoppel())


def _versand_ereignis(journal):
    (obj,) = journal.objekte
    assert obj["quelle"] == "abo-lauf"
    # Der Lauf gehört keinem Nutzer: er zählt Zustellungen, nicht Verhalten.
    assert obj["nutzer"] is None
    (ereignis,) = obj["events"]
    assert ereignis["art"] == "versand"
    return ereignis["detail"]


def test_lauf_schreibt_ein_versand_ereignis():
    journal = JournalDoppel()

    _lauf([_thema()], TREFFER, journal=journal)

    assert _versand_ereignis(journal) == {"mails": 1, "empfaenger": 1, "dokumente": 2,
                                          "mails_thema": 1, "mails_person": 0,
                                          "empfaenger_thema": 1, "empfaenger_person": 0,
                                          "dokumente_thema": 2, "dokumente_person": 0}


def test_auch_ein_lauf_ohne_zustellung_meldet_sich():
    journal = JournalDoppel()

    _lauf([], journal=journal)

    assert _versand_ereignis(journal) == {"mails": 0, "empfaenger": 0, "dokumente": 0,
                                          "mails_thema": 0, "mails_person": 0,
                                          "empfaenger_thema": 0, "empfaenger_person": 0,
                                          "dokumente_thema": 0, "dokumente_person": 0}


def test_empfaenger_zaehlt_adressen_nicht_mails():
    """Zwei Themen-Abos derselben Person sind zwei Mails, aber ein Empfänger.
    Sonst läse sich ein Nutzer mit fünf Abos wie fünf Redakteure."""
    journal = JournalDoppel()

    _lauf([_thema(id="t1"), _thema(id="t2", titel="Zweites")], TREFFER,
          journal=journal)

    detail = _versand_ereignis(journal)
    assert detail["mails"] == 2 and detail["empfaenger"] == 1


def test_gescheiterter_versand_zaehlt_nicht_mit():
    journal = JournalDoppel()

    _lauf([_thema()], TREFFER, mail=MailDoppel(ok=False), journal=journal)

    assert _versand_ereignis(journal)["mails"] == 0


def test_dry_run_schreibt_nichts():
    """Ein Probelauf verschickt nichts und darf deshalb auch keine Zustellung
    behaupten."""
    journal = JournalDoppel()

    _lauf([_thema()], TREFFER, journal=journal, dry_run=True)

    assert journal.objekte == []


def test_journal_fehler_kippt_den_lauf_nicht():
    """Fail-open: die Mails sind längst raus, wenn das Journal scheitert."""
    bericht, _, post = _lauf([_thema()], TREFFER,
                             journal=JournalDoppel(wirft=True))

    assert len(post.gesendet) == 1
    assert bericht["fehler"] == []


def test_eigen_traffic_zaehlt_im_versand_ereignis_nicht_mit():
    """Der Nenner von „X Klicks auf Y versandte Mails": Florians Klicks fliegen
    beim Lesen raus, also duerfen seine Mails nicht im Nenner stehen (SPEC 5.5).
    Der BERICHT bleibt dagegen wahr — er protokolliert echten Versand."""
    journal = JournalDoppel()

    bericht, _, post = _lauf(
        [_thema(id="t1"), _thema(id="t2", titel="Zweites", email="flo@redaktion.example")],
        TREFFER, journal=journal, ausschluss=[" FLO@redaktion.example "])

    assert len(post.gesendet) == 2, "die Mail geht raus, nur gezaehlt wird sie nicht"
    assert bericht["mails"] == 2
    assert _versand_ereignis(journal) == {"mails": 1, "empfaenger": 1, "dokumente": 2,
                                          "mails_thema": 1, "mails_person": 0,
                                          "empfaenger_thema": 1, "empfaenger_person": 0,
                                          "dokumente_thema": 2, "dokumente_person": 0}


def test_eigen_traffic_wirkt_auch_beim_personen_abo():
    """Beide Sendestellen buchen ueber `_vermerke` — die Personen-Zustellung ist
    die zweite und wurde beim Umbau der Zaehler verschoben."""
    journal = JournalDoppel()

    bericht, _, post = _lauf([_person(email="flo@redaktion.example")], PERSONEN_TREFFER,
                             journal=journal, ausschluss=["flo@redaktion.example"])

    assert len(post.gesendet) == 1 and bericht["person_mails"] == 1
    assert _versand_ereignis(journal) == {"mails": 0, "empfaenger": 0, "dokumente": 0,
                                          "mails_thema": 0, "mails_person": 0,
                                          "empfaenger_thema": 0, "empfaenger_person": 0,
                                          "dokumente_thema": 0, "dokumente_person": 0}


def test_abnahme_identitaeten_zaehlen_nie_als_versand():
    """Test-Identitäten (`abnahme-…@`, `frontend/scripts/abnahme-cookie.mjs`)
    sind nie Nutzung — auch ohne Ausschlussliste und für jede Adresse des
    Musters, nicht nur das eingebaute Abnahme-Konto. Die Mail geht trotzdem raus."""
    journal = JournalDoppel()

    bericht, _, post = _lauf(
        [_thema(id="t1"), _thema(id="t2", titel="Zweites", email="Abnahme-X@redaktion.example")],
        TREFFER, journal=journal)

    assert len(post.gesendet) == 2 and bericht["mails"] == 2
    assert _versand_ereignis(journal) == {"mails": 1, "empfaenger": 1, "dokumente": 2,
                                          "mails_thema": 1, "mails_person": 0,
                                          "empfaenger_thema": 1, "empfaenger_person": 0,
                                          "dokumente_thema": 2, "dokumente_person": 0}


def test_versand_trennt_themen_und_personen_mails():
    """Für die Frage „wie viele Mails je Abo-Art" braucht der Versand beide
    Zahlen einzeln; `mails` bleibt die Summe (additiv, nie ersetzend)."""
    journal = JournalDoppel()

    _lauf([_thema(id="t1", email="a@redaktion.example"), _person(email="b@redaktion.example")],
          TREFFER + PERSONEN_TREFFER, journal=journal)

    detail = _versand_ereignis(journal)
    assert detail["mails"] == 2
    assert (detail["mails_thema"], detail["mails_person"]) == (1, 1)
    assert (detail["empfaenger_thema"], detail["empfaenger_person"]) == (1, 1)


def test_eine_adresse_mit_beiden_arten_ist_ein_empfaenger():
    """Je Art zählt sie einmal, gesamt auch nur einmal: `empfaenger` ist keine
    Summe der Arten."""
    journal = JournalDoppel()

    _lauf([_thema(id="t1"), _person()], TREFFER + PERSONEN_TREFFER,
          journal=journal)

    detail = _versand_ereignis(journal)
    assert detail["empfaenger"] == 1
    assert (detail["empfaenger_thema"], detail["empfaenger_person"]) == (1, 1)


def test_eigen_abzug_trifft_nur_die_eigene_art():
    """Florians Personen-Mail darf keine Themen-Mail der Kollegin wegzählen."""
    journal = JournalDoppel()

    _lauf([_thema(id="t1", email="kollegin@redaktion.example"), _person(email="flo@redaktion.example")],
          TREFFER + PERSONEN_TREFFER, journal=journal, ausschluss=["flo@redaktion.example"])

    detail = _versand_ereignis(journal)
    assert (detail["mails_thema"], detail["mails_person"]) == (1, 0)
    assert (detail["empfaenger_thema"], detail["empfaenger_person"]) == (1, 0)
    assert detail["dokumente_person"] == 0 and detail["dokumente_thema"] > 0


def test_keine_adresse_steht_im_journal():
    """Gezählt wird die ANZAHL der Empfänger; wer sie sind, gehört nicht in die
    Statistik (SPEC §4.2: nirgends eine Adresse neben einer Nutzungszahl)."""
    journal = JournalDoppel()

    _lauf([_thema()], TREFFER, journal=journal)

    assert "redaktion.example" not in json.dumps(journal.objekte)


# --- Inhaltsauszug (abo_inhalt): was das Dokument zum Thema enthält ---------
AUSZUG = {"version": 1, "stellen": [{"top": "", "zusammenfassung":
          "Das Freibad Melle wird für 3,1 Mio. Euro saniert.", "zitat": "Sanierung"}]}


def _inhalte(ergebnisse, aufrufe=None):
    """Kante `inhalte(treffer, abo, stand, bestand)`: feste Ergebnisse je
    Treffer-Id; merkt sich, womit sie gerufen wurde."""
    def kante(treffer, abo, stand, bestand):
        if aufrufe is not None:
            aufrufe.append((abo["id"], stand, [t["id"] for t in treffer]))
        return dict(ergebnisse)
    return kante


def _frische_treffer():
    return [dict(t) for t in TREFFER]


def test_inhaltsauszug_steht_in_mail_und_rueckblick():
    _bericht, speicher, post = _lauf([_thema()], _frische_treffer(),
                                     inhalte=_inhalte({"melle:1": AUSZUG}))

    themen = {n["doc_id"]: n["themen"][0] for n in post.gerendert[0]}
    assert themen["melle:1"]["inhalt"] == AUSZUG
    assert not themen["bramsche:2"].get("inhalt")
    rb = {t["id"]: t for t in speicher.abos[0]["rueckblick"]["treffer"]}
    assert rb["melle:1"]["inhalt"] == AUSZUG


def test_nur_neue_treffer_gehen_ans_modell_und_zwei_abos_teilen_den_stand():
    aufrufe = []
    schon = _thema(id="t2", email="b@redaktion.example")
    abo_lauf.merke_zustellung(schon, ["melle:1"], JETZT - datetime.timedelta(days=1))

    _lauf([_thema(), schon], _frische_treffer(), inhalte=_inhalte({}, aufrufe))

    assert [a[2] for a in aufrufe] == [["melle:1", "bramsche:2"], ["bramsche:2"]]
    assert aufrufe[0][1] is aufrufe[1][1]


def test_probelauf_ruft_das_inhaltsmodell_nicht():
    aufrufe = []

    _lauf([_thema()], _frische_treffer(), dry_run=True, inhalte=_inhalte({}, aufrufe))

    assert aufrufe == []


def test_scheitern_alle_inhaltsauszuege_ist_der_lauf_nicht_gesund():
    def kante(treffer, abo, stand, bestand):
        stand.geprueft += 2
        stand.gescheitert += 2
        return {}

    bericht, _speicher, post = _lauf([_thema()], _frische_treffer(), inhalte=kante)

    assert len(post.gesendet) == 1           # die Mail geht trotzdem raus
    assert not abo_lauf.lauf_gesund(bericht)


def test_nackter_folgefund_loescht_den_inhaltsauszug_im_rueckblick_nicht():
    """Ein schon gemeldetes Dokument kommt im 14-Tage-Fenster täglich wieder,
    dann ohne Auszug (nur neue Treffer gehen ans Modell). Ein leerer Wert
    ersetzt nie einen gefüllten."""
    alt = _rb([{"id": "a", "betreff": "Alt", "inhalt": AUSZUG}])

    out = L.fortgeschriebener_rueckblick(alt, [{"id": "a", "betreff": "Neu",
                                                "inhalt": None}], "X")

    assert out["treffer"][0]["inhalt"] == AUSZUG
    assert out["treffer"][0]["betreff"] == "Neu"



def test_absturz_der_inhalts_kante_verhindert_die_mail_nicht():
    """Ein Ausfall des Modells verhindert nie eine Mail, auch nicht, wenn die
    Kante selbst wirft (kaputter Volltext, unerwartete Daten)."""
    def kante(treffer, abo, stand, bestand):
        raise RuntimeError("Sidecar kaputt")

    bericht, _speicher, post = _lauf([_thema()], _frische_treffer(), inhalte=kante)

    assert len(post.gesendet) == 1
    assert bericht["fehler"]              # aber gemeldet, nicht verschluckt
