"""Reine Regeln der Gremien- und Sitzungs-Abos (`abo_gremien`).

Was hier hängt, sieht die Redakteurin nur als Mail oder als deren Ausbleiben:
was gilt als neu, was ist still bekannt, wann ist ein Abo fällig, wer bekommt
die Mail. Daten sind reale Formen aus `data/sitzungen.json` und
`data/explorer.json`; alle Daten, die gegen „heute" laufen, kommen aus der
Laufzeit (kein ablaufendes Datum im Test).
"""
import datetime

import abo_gremien

JETZT = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
HEUTE = JETZT.date()
BASIS = "https://storage.googleapis.com/example-ratsmonitor-data"


def tag(delta: int) -> str:
    return (HEUTE + datetime.timedelta(days=delta)).isoformat()


def sitzung(sid="melle:4711", datum=None, dokumente=(), tops=None, **over):
    slug, source = sid.split(":", 1)
    rec = {"id": sid, "slug": slug, "stadt": "Melle", "kommune": "Melle",
           "source_id": source, "gremium": "Bau- und Umweltausschuss",
           "sitzungsdatum": datum or tag(10), "dokumente": list(dokumente)}
    if tops is not None:
        rec["tops"] = tops
    rec.update(over)
    return rec


def dok(doktyp, doc_id, sid="melle:4711", label=None):
    source = sid.split(":", 1)[1]
    return {"doktyp": doktyp, "label": label or doktyp.title(), "status": None,
            "freigabedatum": tag(0),
            "url": f"{BASIS}/melle/sitzungen/{source}/{doktyp}_{doc_id}.pdf"}


def top(nummer, betreff, reihenfolge, **over):
    t = {"nummer": nummer, "betreff": betreff, "oeffentlich": True,
         "reihenfolge": reihenfolge, "vorlage_source_id": None,
         "vorlagennummer": None, "vorlage_id": None, "beschlussart": None,
         "bemerkung": None}
    t.update(over)
    return t


def vorlage(vid="melle:v1", anlagen=(), **over):
    slug, source = vid.split(":", 1)
    rec = {"id": vid, "slug": slug, "stadt": "Melle", "kommune": "Melle",
           "betreff": "Bebauungsplan Gesmold-Nord", "vorlagenart": "Beschlussvorlage",
           "freigabedatum": tag(-2),
           "pdf_view_url": f"{BASIS}/melle/vorlagen/{source}/00_vorlage.pdf",
           "dokumente": [{"rolle": "vorlage", "label": "Vorlage",
                          "url": f"{BASIS}/melle/vorlagen/{source}/00_vorlage.pdf"}]
           + [{"rolle": "anlage", "label": a,
               "url": f"{BASIS}/melle/vorlagen/{source}/0{i + 1}_{a}.pdf"}
              for i, a in enumerate(anlagen)],
           "beratungen": [{"gremium": "Bau- und Umweltausschuss",
                           "sitzungsdatum": tag(10)}]}
    rec.update(over)
    return rec


def gremium_abo(**over):
    abo = {"id": "g1", "typ": "gremium", "titel": "Bau- und Umweltausschuss",
           "email": "t.beispiel@redaktion.example", "aktiv": True,
           "gremium": {"slug": "melle", "stadt": "Melle", "id": "melle:gr-12",
                       "name": "Bau- und Umweltausschuss", "kommune": None},
           "sitzung": None, "takt": "taeglich",
           "ausloeser": abo_gremien.standard_ausloeser("gremium"),
           "empfaenger": []}
    abo.update(over)
    return abo


def sitzungs_abo(**over):
    abo = gremium_abo(id="s1", typ="sitzung", takt="sofort",
                      ausloeser=abo_gremien.standard_ausloeser("sitzung"),
                      sitzung={"id": "melle:4711", "sitzungsdatum": tag(10),
                               "uhrzeit": "18:00", "ort": "Rathaus"})
    abo.update(over)
    return abo


def ids(ereignisse):
    return [e["id"] for e in ereignisse]


# ---------------------------------------------------------------------------
# Was ist neu
# ---------------------------------------------------------------------------
def test_erststand_meldet_nichts_was_schon_da_war():
    s = [sitzung(dokumente=[dok("einladung", "11")])]
    v = [vorlage()]
    stand = abo_gremien.erststand("g1", s, v, JETZT)

    assert abo_gremien.ereignisse(gremium_abo(), stand, s, v, HEUTE) == []


def test_neues_protokoll_einer_bekannten_sitzung_ist_ein_ereignis():
    alt = [sitzung(datum=tag(-20))]
    stand = abo_gremien.erststand("g1", alt, [], JETZT)
    neu = [sitzung(datum=tag(-20), dokumente=[dok("protokoll", "883")])]

    ev = abo_gremien.ereignisse(gremium_abo(), stand, neu, [], HEUTE)

    # Die Kennung trägt die doc_id aus dem Objektpfad, nicht die URL: die URL
    # wechselt mit einer neuen Basis-Domain, das Dokument nicht.
    assert ids(ev) == ["sitzdok:melle:4711#protokoll#883"]
    assert ev[0]["art"] == "protokoll"


def test_neue_kuenftige_sitzung_ist_eine_meldung_eine_vergangene_nicht():
    stand = abo_gremien.erststand("g1", [], [], JETZT)
    kuenftig = sitzung("melle:1", datum=tag(14))
    vergangen = sitzung("melle:2", datum=tag(-3),
                        dokumente=[dok("protokoll", "9", sid="melle:2")])

    ev = abo_gremien.ereignisse(gremium_abo(), stand, [kuenftig, vergangen], [], HEUTE)

    # Eine nachträglich erfasste vergangene Sitzung ist keine „neu angesetzte",
    # ihr Protokoll aber sehr wohl eine Nachricht.
    assert ids(ev) == ["sitzdok:melle:2#protokoll#9", "sitzung:melle:1"]


def test_sitzungs_abo_meldet_nie_eine_neue_sitzung():
    stand = abo_gremien.erststand("s1", [], [], JETZT)
    ev = abo_gremien.ereignisse(sitzungs_abo(), stand, [sitzung()], [], HEUTE)
    assert ev == []


def test_tagesordnung_erst_neu_dann_geaendert_aber_nicht_bei_blosser_verknuepfung():
    stand = abo_gremien.erststand("g1", [sitzung()], [], JETZT)
    tops = [top("Ö 1", "Eröffnung", 0), top("Ö 2", "Bebauungsplan Gesmold", 1)]

    erst = abo_gremien.ereignisse(gremium_abo(), stand, [sitzung(tops=tops)], [], HEUTE)
    assert [e["art"] for e in erst] == ["tagesordnung_neu"]

    stand = abo_gremien.fortgeschrieben(stand, [sitzung(tops=tops)], [], JETZT)
    verknuepft = [dict(t, vorlage_id="melle:v1", bemerkung="vertagt") for t in tops]
    assert abo_gremien.ereignisse(gremium_abo(), stand, [sitzung(tops=verknuepft)],
                                  [], HEUTE) == []

    geaendert = tops + [top("Ö 3", "Radweg Buer", 2)]
    ev = abo_gremien.ereignisse(gremium_abo(), stand, [sitzung(tops=geaendert)], [], HEUTE)
    assert [e["art"] for e in ev] == ["tagesordnung_geaendert"]


def test_tops_einer_vergangenen_sitzung_melden_nichts():
    alt = sitzung(datum=tag(-5))
    stand = abo_gremien.erststand("g1", [alt], [], JETZT)
    ev = abo_gremien.ereignisse(gremium_abo(), stand,
                                [sitzung(datum=tag(-5), tops=[top("Ö 1", "X", 0)])],
                                [], HEUTE)
    assert ev == []


def test_neue_vorlage_meldet_neue_anlage_nur_mit_eingeschaltetem_ausloeser():
    stand = abo_gremien.erststand("g1", [], [vorlage()], JETZT)
    mit_anlage = vorlage(anlagen=["Lageplan"])

    assert abo_gremien.ereignisse(gremium_abo(), stand, [], [mit_anlage], HEUTE) == []
    an = dict(abo_gremien.standard_ausloeser("gremium"), anlagen=True)
    ev = abo_gremien.ereignisse(gremium_abo(ausloeser=an), stand, [], [mit_anlage], HEUTE)
    assert ids(ev) == ["anlage:melle:v1#Lageplan"]

    ganz_neu = vorlage("melle:v2")
    ev = abo_gremien.ereignisse(gremium_abo(), stand, [], [ganz_neu], HEUTE)
    assert ids(ev) == ["vorlage:melle:v2"]


def test_nur_anlagen_an_meldet_die_anlagen_einer_neu_auftauchenden_vorlage():
    """Ohne Vorlagen-Auslöser geht eine neue Vorlage samt Anlage sonst ganz
    verloren: der Schnappschuss vermerkt die Anlage als bekannt."""
    stand = abo_gremien.erststand("g1", [], [], JETZT)
    nur_anlagen = dict(abo_gremien.standard_ausloeser("gremium"), vorlagen=False, anlagen=True)
    ev = abo_gremien.ereignisse(gremium_abo(ausloeser=nur_anlagen), stand, [],
                                [vorlage("melle:v3", anlagen=["Lageplan"])], HEUTE)
    assert ids(ev) == ["anlage:melle:v3#Lageplan"]


def test_unzugestellte_ereignisse_gehen_nie_verloren_auch_nicht_ueber_200():
    """Der Schnappschuss ist schon fortgeschrieben: was aus `offen` fällt,
    kommt nie wieder. Ein langer Versandausfall darf deshalb nichts kappen."""
    stand = abo_gremien.erststand("g1", [], [], JETZT)
    ev = [{"id": f"vorlage:melle:v{i}", "art": "vorlage_neu", "titel": f"V{i}"}
          for i in range(250)]
    neu = abo_gremien.vermerke(stand, ev, {}, ["a@redaktion.example"], JETZT)
    assert len(neu["offen"]) == 250


def test_ausgeschalteter_ausloeser_meldet_nicht_aber_der_zustand_vermerkt():
    stand = abo_gremien.erststand("g1", [sitzung(datum=tag(-2))], [], JETZT)
    neu = [sitzung(datum=tag(-2), dokumente=[dok("protokoll", "1")])]
    ohne = dict(abo_gremien.standard_ausloeser("gremium"), protokoll=False)

    assert abo_gremien.ereignisse(gremium_abo(ausloeser=ohne), stand, neu, [], HEUTE) == []
    # Wer den Auslöser später einschaltet, bekommt nicht den Altbestand.
    stand = abo_gremien.fortgeschrieben(stand, neu, [], JETZT)
    assert abo_gremien.ereignisse(gremium_abo(), stand, neu, [], HEUTE) == []


def test_ein_kurz_verschwundenes_dokument_kommt_nicht_als_neu_zurueck():
    mit = [sitzung(datum=tag(-2), dokumente=[dok("protokoll", "1")])]
    stand = abo_gremien.erststand("g1", mit, [], JETZT)
    stand = abo_gremien.fortgeschrieben(stand, [sitzung(datum=tag(-2))], [], JETZT)
    assert abo_gremien.ereignisse(gremium_abo(), stand, mit, [], HEUTE) == []


def test_sitzungen_ausserhalb_der_120_tage_fallen_aus_dem_zustand():
    stand = abo_gremien.erststand(
        "g1", [sitzung("melle:1", datum=tag(-119)), sitzung("melle:2", datum=tag(-121))],
        [], JETZT)
    assert set(stand["sitzungen"]) == {"melle:1"}


def test_sitzungs_abo_endet_120_tage_nach_dem_sitzungstag():
    abo = sitzungs_abo(sitzung={"id": "melle:4711", "sitzungsdatum": tag(-120)})
    assert abo_gremien.ende(abo) == HEUTE
    assert not abo_gremien.ist_abgeschlossen(abo, HEUTE)
    assert abo_gremien.ist_abgeschlossen(abo, HEUTE + datetime.timedelta(days=1))
    assert abo_gremien.ende(gremium_abo()) is None


def test_doc_id_kommt_aus_dem_objektpfad():
    url = f"{BASIS}/oparla/sitzungen/123/protokollauszug_4_5.pdf"
    assert abo_gremien.doc_id_aus_url(url, "protokollauszug") == "4_5"
    andere_basis = url.replace(BASIS, "https://daten.example")
    assert abo_gremien.doc_id_aus_url(andere_basis, "protokollauszug") == "4_5"


# ---------------------------------------------------------------------------
# Wann und an wen
# ---------------------------------------------------------------------------
def _vor(stunden):
    return (JETZT - datetime.timedelta(hours=stunden)).isoformat()


def test_stuendlicher_lauf_bedient_nur_sofort():
    stand = {"letzter_lauf": _vor(1)}
    assert abo_gremien.faellig(gremium_abo(takt="sofort"), stand, "stunde", JETZT)
    assert not abo_gremien.faellig(gremium_abo(takt="taeglich"), {"letzter_lauf": None},
                                   "stunde", JETZT)


def test_morgenlauf_bedient_jeden_takt_nach_seinem_abstand():
    assert abo_gremien.faellig(gremium_abo(takt="sofort"), {"letzter_lauf": _vor(1)},
                               "morgen", JETZT)
    assert abo_gremien.faellig(gremium_abo(takt="taeglich"), {"letzter_lauf": _vor(15)},
                               "morgen", JETZT)
    assert not abo_gremien.faellig(gremium_abo(takt="taeglich"),
                                   {"letzter_lauf": _vor(2)}, "morgen", JETZT)
    # Wöchentlich: der Morgenlauf eine Woche später, auch wenn er ein paar
    # Minuten früher startet als der letzte.
    assert abo_gremien.faellig(gremium_abo(takt="woechentlich"),
                               {"letzter_lauf": _vor(7 * 24 - 0.2)}, "morgen", JETZT)
    assert not abo_gremien.faellig(gremium_abo(takt="woechentlich"),
                                   {"letzter_lauf": _vor(6 * 24)}, "morgen", JETZT)
    assert abo_gremien.faellig(gremium_abo(takt="3wochen"),
                               {"letzter_lauf": _vor(21 * 24)}, "morgen", JETZT)
    assert not abo_gremien.faellig(gremium_abo(takt="3wochen"),
                                   {"letzter_lauf": _vor(14 * 24)}, "morgen", JETZT)


def test_pausiertes_oder_abgeschlossenes_abo_ist_nie_faellig():
    assert not abo_gremien.faellig(gremium_abo(aktiv=False), {}, "morgen", JETZT)
    fertig = sitzungs_abo(sitzung={"id": "melle:1", "sitzungsdatum": tag(-200)})
    assert not abo_gremien.faellig(fertig, {}, "morgen", JETZT)


def test_empfaenger_sind_besitzerin_und_aktive_zusatzadressen():
    abo = gremium_abo(email="T.Beispiel@redaktion.example", empfaenger=[
        {"email": "ressort@redaktion.example", "status": "aktiv"},
        {"email": "k.probe@redaktion.example", "status": "abgemeldet"},
        {"email": "t.beispiel@redaktion.example", "status": "aktiv"}])
    assert abo_gremien.empfaenger_adressen(abo) == [
        "t.beispiel@redaktion.example", "ressort@redaktion.example"]


def test_vermerk_haelt_je_adresse_fest_und_laesst_unzugestelltes_offen():
    stand = abo_gremien.erststand("g1", [], [], JETZT)
    ev = [{"id": "sitzdok:melle:1#protokoll#9", "art": "protokoll",
           "titel": "Protokoll", "sitzungsdatum": tag(-2)}]

    neu = abo_gremien.vermerke(stand, ev, {"sitzdok:melle:1#protokoll#9": ["a@redaktion.example"]},
                               ["a@redaktion.example", "b@redaktion.example"], JETZT, mails=1)

    assert neu["gemeldet"]["sitzdok:melle:1#protokoll#9"]["an"] == ["a@redaktion.example"]
    # b@ bekam die Mail nicht (Versandfehler): das Ereignis bleibt offen und
    # geht beim nächsten Lauf nur an b@.
    assert set(neu["offen"]) == {"sitzdok:melle:1#protokoll#9"}
    assert neu["letzte_meldung"]["art"] == "protokoll"
    assert neu["zustellungen"][-1]["mails"] == 1
    assert neu["letzte_zustellung"] == neu["letzter_lauf"]

    fertig = abo_gremien.vermerke(neu, ev, {"sitzdok:melle:1#protokoll#9": ["b@redaktion.example"]},
                                  ["a@redaktion.example", "b@redaktion.example"], JETZT, mails=1)
    assert fertig["offen"] == {}
    assert fertig["gemeldet"]["sitzdok:melle:1#protokoll#9"]["an"] == ["a@redaktion.example", "b@redaktion.example"]


def test_offen_fuer_adresse_beachtet_bereits_gemeldetes():
    stand = abo_gremien.leerer_stand("g1")
    stand["gemeldet"] = {"x": {"ts": "…", "an": ["a@redaktion.example"]}}
    ev = [{"id": "x"}, {"id": "y"}]
    assert ids(abo_gremien.offen_fuer(stand, ev, "a@redaktion.example")) == ["y"]
    assert ids(abo_gremien.offen_fuer(stand, ev, "b@redaktion.example")) == ["x", "y"]
