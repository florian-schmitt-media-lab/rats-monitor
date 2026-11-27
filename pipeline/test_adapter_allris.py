"""Tests für den ALLRIS-classic-Adapter (adapter_allris, Landkreis Osnabrück).

ALLRIS 3.9.5 (CC e-gov), classic ASP (`*_r.asp`), ISO-8859-1. Alle Parser sind
reine Funktionen gegen echte (gekürzte) HTML-Fixtures aus kis.lkos.de — kein Netz.
"""
import os
from datetime import date, timedelta

import adapter_allris as AL


def test_betreff_ohne_leerzeichen_vor_der_klammer():
    """ALLRIS verlinkt Datumsangaben IM Betreff — der Link darf keine Lücke reißen.

    `<a>`-Kinder im #vobetreff (Sitzungskalender-Links auf jedes Datum) trennt
    get_text mit einem Leerzeichen ab; ohne Nachbehandlung stünde im Explorer
    'Budgetbericht … (Stand: 30.11.2025 )' statt '… 30.11.2025)'.
    """
    html = """<html><body>
      <h1 class="title">VO/2026/023 - Vorlage</h1>
      <span id="vobetreff">Budgetbericht des Fachdienstes 3 Jugend (Stand:
        <a href="si010_r.asp?YY=2025&amp;MM=11&amp;DD=30">30.11.2025</a>)</span>
      <div id="dokumenteHeaderPanel"><a href="do027.asp?DOLFDNR=1">Vorlage</a></div>
    </body></html>"""

    d = AL.parse_vorlage_detail(html, "https://kis.lkos.de/bi/")

    assert d["betreff"] == "Budgetbericht des Fachdienstes 3 Jugend (Stand: 30.11.2025)"

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


def _fx(name):
    with open(os.path.join(FIX, name), encoding="utf-8") as f:
        return f.read()


CFG = AL.CITIES["lkos"]


# ---------------------------------------------------------------------------
# Slice A: Sitzungskalender-Übersicht (si018_r) -> Sitzungen im Fenster
# ---------------------------------------------------------------------------
def _sitzungen(start="2025-07-01", end="2026-07-31"):
    return AL.parse_sitzungen(_fx("allris_lkos_si018.html"), CFG,
                              date.fromisoformat(start), date.fromisoformat(end))


def test_sitzungen_nur_zeilen_mit_tagesordnung():
    # 49 Sitzungen mit to010-Detaillink (GmbH-/Aufsichtsrats-Zeilen ohne Link fallen raus)
    s = _sitzungen()
    assert len(s) == 49
    assert all(str(x["source_id"]).isdigit() for x in s)
    assert all(x["detail_url"].endswith("to010_r.asp?SILFDNR=" + str(x["source_id"])) for x in s)


def test_sitzung_felder_und_iso_datum():
    s = _sitzungen()
    kt = next(x for x in s if x["source_id"] == "1540")
    assert kt["sitzungsdatum"] == "2026-06-29"
    assert "Kreistag" in kt["gremium"]
    assert kt["kommune"] == "Landkreis Osnabrück"


def test_sitzungen_fenster_grenzt_ein():
    # enges Fenster -> nur die eine Sitzung vom 19.08.2025 (SILFDNR=1405)
    s = _sitzungen("2025-08-19", "2025-08-19")
    ids = {x["source_id"] for x in s}
    assert "1405" in ids
    assert all(x["sitzungsdatum"] == "2025-08-19" for x in s)


# ---------------------------------------------------------------------------
# Slice B: Tagesordnung (to010_r) -> Kopf + Sitzungsdokumente + Vorlagen-Basis
# ---------------------------------------------------------------------------
def _to():
    return AL.parse_tagesordnung(_fx("allris_lkos_to010.html"), CFG["base"])


def test_to_kopf_gremium_datum_oeffentlich():
    t = _to()
    assert t["gremium"] == "Ausschuss für Bildung, Kultur und Sport"
    assert t["sitzungsdatum"] == "2025-08-19"
    assert t["oeffentlich"] == 1


def test_to_sitzungsdokumente_klassifiziert():
    t = _to()
    by = {d["quelle_doc_id"]: d for d in t["dokumente"]}
    # Protokoll gesamt -> protokoll, stabile DOLFDNR, do027-Download-URL
    prot = by["150742"]
    assert prot["doktyp"] == "protokoll"
    assert prot["pdf_url"] == CFG["base"] + "do027.asp?DOLFDNR=150742&options=64"
    assert by["150450"]["doktyp"] == "einladung"
    assert by["150449"]["doktyp"] == "tagesordnung"


def test_to_vorlagen_basis_mit_nummer_und_betreff():
    t = _to()
    assert len(t["vorlagen"]) == 3
    v = next(x for x in t["vorlagen"] if x["volfdnr"] == "3602")
    assert v["vorlagennummer"] == "VO/2025/505-1"
    assert v["betreff"].startswith("Änderung der Satzung über die Schülerbeförderung")
    assert v["detail_url"] == CFG["base"] + "vo020_r.asp?VOLFDNR=3602"


# ---------------------------------------------------------------------------
# Slice C: Vorlagen-Detail (vo020_r) -> Metadaten + Dokumente + Beratungsfolge
# ---------------------------------------------------------------------------
def _vo():
    return AL.parse_vorlage_detail(_fx("allris_lkos_vo020.html"), CFG["base"])


def test_vo_metadaten():
    v = _vo()
    assert v["vorlagennummer"] == "VO/2025/505-1"
    assert v["betreff"].startswith("Änderung der Satzung über die Schülerbeförderung")
    assert v["vorlagenart"] == "Beschlussvorlage"   # aus "öffentliche Beschlussvorlage"
    assert v["dienststelle"].startswith("FD 4.1")
    assert v["status"] == "öffentlich"


def test_vo_dokumente_vorlage_zuerst_sammeldokument_uebersprungen():
    v = _vo()
    docs = v["dokumente"]
    # Vorlage zuerst (stabile DOLFDNR), dann 3 Anlagen; Sammeldokument bewusst NICHT
    assert docs[0]["rolle"] == "vorlage"
    assert docs[0]["quelle_doc_id"] == "150438"
    assert docs[0]["url"] == CFG["base"] + "do027.asp?DOLFDNR=150438&options=64"
    assert not any("Sammeldokument" in (d["label"] or "") for d in docs)
    anlagen = [d for d in docs if d["rolle"] == "anlage"]
    assert len(anlagen) == 3
    # Anlagen tragen keine stabile DOLFDNR (nur ___tmp-Token-Links -> absolute URL)
    assert anlagen[0]["quelle_doc_id"] is None
    assert anlagen[0]["url"].startswith("https://kis.lkos.de/bi/___tmp/")
    assert anlagen[0]["label"].startswith("Anlage 1")


def test_vo_beratungsfolge_verschmilzt_gremium_und_sitzungszeile():
    """ALLRIS rendert je Station ZWEI Zeilen: Gremium + Beratungsabsicht (ohne
    Datum) und darunter 'Sitzung des <Gremium>' mit Datum und Beschluss. Beide
    gehoeren zu EINER Beratung — sonst steht die Folge doppelt im Explorer, das
    Datum losgeloest vom Gremium und der Name im Genitiv."""
    b = _vo()["beratungen"]
    assert len(b) == 3
    assert [x["gremium"] for x in b] == [
        "Ausschuss für Bildung, Kultur und Sport",
        "Kreisausschuss",
        "Kreistag des Landkreises Osnabrück",
    ]
    assert [x["sitzungsdatum"] for x in b] == ["2025-08-19", "2025-09-22", "2025-09-29"]
    # Beratungsabsicht -> status (wie bei OParl/Session), Ergebnis -> beschluss.
    assert [x["status"] for x in b] == ["Beratung", "Beratung", "Entscheidung"]
    assert [x["beschluss"] for x in b] == ["ungeändert beschlossen", None,
                                           "ungeändert beschlossen"]


# ---------------------------------------------------------------------------
# Slice D: Personen (kp041-Liste + kp020_r-Detail)
# ---------------------------------------------------------------------------
def test_personen_liste():
    ps = AL.parse_personen_liste(_fx("allris_lkos_kp041.html"), CFG["base"])
    assert len(ps) == 129
    p = next(x for x in ps if x["kplfdnr"] == "31")
    assert p["name"] == "Abendroth, Monika"
    assert p["detail_url"] == CFG["base"] + "kp020_r.asp?KPLFDNR=31"
    assert p["source_id"] == "31"


def test_person_detail_kontakt_und_foto():
    d = AL.parse_person_detail(_fx("allris_lkos_kp020.html"), CFG["base"])
    assert d["name"] == "Monika Abendroth"
    assert d["foto_url"] == CFG["base"] + "images/kp/kp31.jpg"
    assert d["gender"] == "female"
    # E-Mail ist per HTML-Entities verschleiert -> entschlüsselt
    assert d["email"] == "m.muster@example.org"
    assert d["telefon"] == "0000 000000"
    assert d["mobil"] is None
    assert "Musterstr. 1" in d["anschrift"]
    assert "00000 Musterort" in d["anschrift"]
    assert d["beruf"] == "Musterberuf"
    assert d["fraktion"] == "SPD-Fraktion"


_KP020_HERRN = """
<html><body>
<h1 class="title">Markus Steinkamp</h1>
<div id="adinfos">
  <div class="text4">Herrn</div>
  <div class="text4">Markus Steinkamp</div>
  <div class="text4">Musterstr. 1</div>
  <div class="text4">00000 Musterort</div>
</div>
</body></html>
"""

_KP020_NUR_ANREDE = """
<html><body>
<h1 class="title">Tobias Probebrink</h1>
<div id="adinfos">
  <div class="text4">Herrn</div>
  <div class="text4">Tobias Probebrink</div>
  <div class="text4"></div>
  <div class="text4"></div>
</div>
</body></html>
"""


def test_person_detail_briefanrede_herrn_nicht_in_anschrift():
    """lkos rendert die Anrede im Adressblock als Briefform 'Herrn' (nicht
    'Herr') -> darf nicht als erste Adresszeile durchrutschen."""
    d = AL.parse_person_detail(_KP020_HERRN, CFG["base"])
    assert d["gender"] == "male"
    assert d["anschrift"] == "Musterstr. 1, 00000 Musterort"


def test_person_detail_leere_adresszeilen_ergeben_keine_anschrift():
    """Personen ohne hinterlegte Adresse haben leere text4-Divs -> Anschrift
    muss None sein, nicht 'Herrn, , '."""
    d = AL.parse_person_detail(_KP020_NUR_ANREDE, CFG["base"])
    assert d["anschrift"] is None


def test_person_detail_mitgliedschaften_mit_seit_datum():
    d = AL.parse_person_detail(_fx("allris_lkos_kp020.html"), CFG["base"])
    ms = d["mitgliedschaften"]
    assert len(ms) == 13
    kt = ms[0]
    assert kt["gremium"] == "Kreistag des Landkreises Osnabrück"
    assert kt["rolle"] == "Kreistagsmitglied"
    assert kt["von"] == "2011-11-01"   # "seit 01.11.2011"
    assert kt["bis"] is None


def test_fetch_reicht_vorlagenart_und_dienststelle_durch(monkeypatch):
    """Das to010-Listing kennt weder Vorlagenart noch Federführung (Platzhalter).
    Beides steht erst auf vo020_r -> fetch() muss es im Ergebnis exponieren,
    sonst landen alle lkos-Vorlagen im Explorer als 'Sonstige'."""
    class _Resp:
        text = _fx("allris_lkos_vo020.html")
        url = CFG["base"] + "vo020_r.asp?VOLFDNR=1"

    monkeypatch.setattr(AL, "_get", lambda *a, **k: (_Resp(), None))
    monkeypatch.setattr(AL.s3util, "object_exists", lambda *a, **k: 1)  # alles da -> skipped

    rec = {"source_id": "1", "vorlagennummer": None, "detail_url": _Resp.url,
           "vorlagenart": "Sonstige", "dienststelle": "Kreistag"}
    res = AL.fetch(None, object(), CFG, rec)

    detail = AL.parse_vorlage_detail(_Resp.text, CFG["base"])
    assert detail["vorlagenart"] and detail["vorlagenart"] != "Sonstige"   # Fixture taugt
    assert res["vorlagenart"] == detail["vorlagenart"]
    assert res["dienststelle"] == detail["dienststelle"]
    assert res["_art_raw"] == detail["_art_raw"]


# ---------------------------------------------------------------------------
# Slice B3: Sitzungsdokumente KÜNFTIGER Sitzungen (Abnahme-Befund 4, 2026-08-14)
# ---------------------------------------------------------------------------
def _to_kuenftig():
    return AL.parse_tagesordnung(_fx("allris_lkos_to010_kuenftig_mit_dokumenten.html"),
                                 CFG["base"])


def test_kuenftige_sitzung_bietet_to_und_einladung_schon_an():
    """Beleg für den Befund: ALLRIS veröffentlicht Tagesordnung und Einladung
    VOR der Sitzung. Fixture = kis.lkos.de/bi/to010_r.asp?SILFDNR=1727,
    eingefroren am 14.08.2026, Sitzungstermin 27.08.2026."""
    t = _to_kuenftig()

    assert t["sitzungsdatum"] == "2026-08-27"
    by = {d["quelle_doc_id"]: d for d in t["dokumente"]}
    assert by["168225"]["doktyp"] == "tagesordnung"
    assert by["168222"]["doktyp"] == "einladung"
    assert all(d["doktyp"] in AL.RELEVANT_SITZUNGSDOKTYPEN for d in t["dokumente"])


def test_sitzungsdok_fenster_reicht_ueber_heute_hinaus(monkeypatch):
    """Das Fenster endete hart bei heute -> die beiden PDFs oben liefen erst NACH
    der Sitzung ein, also nach dem journalistisch nützlichen Zeitpunkt. Die
    Vorlagen-Seite derselben Sitzung wird im selben Lauf ohnehin geladen
    (list_vorlagen, heute+VORLAGE_HORIZON_DAYS) — beide Pässe teilen sich das
    Fenster jetzt."""
    gesehen = {}

    def _fake_list_sitzungen(session, cfg, start_date, end_date):
        gesehen["start"], gesehen["end"] = start_date, end_date
        return []

    monkeypatch.setattr(AL, "list_sitzungen", _fake_list_sitzungen)
    AL.list_sitzungsdokumente(None, CFG, date(2026, 1, 1))

    assert gesehen["start"] == date(2026, 1, 1)
    assert gesehen["end"] > date.today(), "Fenster endet bei heute — künftige TOs fehlen"
    assert gesehen["end"] == date.today() + timedelta(days=AL.VORLAGE_HORIZON_DAYS)


def test_sitzungsdokumente_holt_kuenftige_sitzung_durch_den_echten_filter(monkeypatch):
    """Ganzer Pass mit ECHTEM Fensterfilter — nur die Netz-Schicht ist ersetzt.

    Ein gemocktes `list_sitzungen` würde die Sitzung fensterunabhängig liefern
    und der Test bliebe auch nach einem Rückbau grün. Hier läuft `parse_sitzungen`
    wirklich: mit dem alten Fenster (bis heute) fiele die künftige Zeile dort
    heraus und der Pass gäbe eine leere Liste zurück."""
    kuenftig = date.today() + timedelta(days=13)
    si018 = ("<html><body><table><tr>"
             f"<td>{kuenftig.strftime('%d.%m.%Y')}</td>"
             '<td><a href="to010_r.asp?SILFDNR=1727">Ausschuss für Bildung, '
             "Kultur und Sport</a></td></tr></table></body></html>")

    def _fake_get(session, url, *a, **k):
        class _R:
            text = si018 if "si018_r" in url else _fx(
                "allris_lkos_to010_kuenftig_mit_dokumenten.html")

        return _R(), None

    monkeypatch.setattr(AL, "_get", _fake_get)
    monkeypatch.setattr(AL.time, "sleep", lambda *a, **k: None)

    out = AL.list_sitzungsdokumente(None, CFG, date.today() - timedelta(days=60))

    assert [s["source_id"] for s in out] == ["1727"]
    assert {d["doktyp"] for d in out[0]["dokumente"]} == {"tagesordnung", "einladung"}


# ---------------------------------------------------------------------------
# Vorlauf über den vCalendar-Export (2026-08-14, Entscheidung: 30 Tage)
# ---------------------------------------------------------------------------
def _fake_to010(monkeypatch, zaehler=None):
    """Ersetzt die Netz-Schicht: si018 leer, jede to010-Seite = die echte TO."""
    def _get(session, url, *a, **k):
        if zaehler is not None and "to010_r" in url:
            zaehler.append(url)

        class _R:
            text = ("<html><body><table></table></body></html>" if "si018_r" in url
                    else _fx("allris_lkos_to010_kuenftig_mit_dokumenten.html"))

        return _R(), None

    monkeypatch.setattr(AL, "_get", _get)
    monkeypatch.setattr(AL.time, "sleep", lambda *a, **k: None)


def _ics_sitzung(sil="1801", tage=25):
    return {"source_id": sil, "silfdnr": sil, "gremium": "Sitzung des Kreistages",
            "sitzungsdatum": (date.today() + timedelta(days=tage)).isoformat(),
            "kommune": None, "oeffentlich": None, "ort": None, "dokumente": [],
            "detail_url": CFG["base"] + f"to010_r.asp?SILFDNR={sil}"}


def test_sitzungsdok_vorlauf_nimmt_den_kalender_export_dazu(monkeypatch):
    """`si018_r` reicht nach vorn nur bis Monatsende (am 14.08.2026 nachgezählt:
    140 Zeilen, jüngstes Datum 27.08.2026, keine September-Zeile). Eine Sitzung
    am 05.09. mit Ladung vom 18.08. käme darüber erst am 01.09. herein. Der
    vCalendar-Export kennt sie sofort — er ist die einzige Quelle für die
    SILFDNRs künftiger Sitzungen jenseits des Monatsendes."""
    gesehen = {}

    def _kuenftig(session, cfg, von, bis):
        gesehen["von"], gesehen["bis"] = von, bis
        return [_ics_sitzung()]

    _fake_to010(monkeypatch)
    monkeypatch.setattr(AL, "list_sitzungen_kuenftig", _kuenftig)

    out = AL.list_sitzungsdokumente(None, CFG, date.today() - timedelta(days=60))

    assert gesehen["von"] == date.today()
    assert gesehen["bis"] == date.today() + timedelta(days=AL.SITZUNGSDOK_VORLAUF_TAGE)
    assert AL.SITZUNGSDOK_VORLAUF_TAGE == 30
    assert [s["source_id"] for s in out] == ["1801"]
    assert {d["doktyp"] for d in out[0]["dokumente"]} == {"tagesordnung", "einladung"}


def test_sitzungsdok_holt_dieselbe_sitzung_nicht_zweimal(monkeypatch):
    """Innerhalb des laufenden Monats liefern BEIDE Quellen dieselbe Sitzung.
    Ohne Dedup zahlte der Lauf jede davon doppelt — und der Index bekäme sie
    zweimal."""
    treffer = []
    _fake_to010(monkeypatch, zaehler=treffer)
    monkeypatch.setattr(AL, "list_sitzungen",
                        lambda *a, **k: [_ics_sitzung(sil="1727", tage=13)])
    monkeypatch.setattr(AL, "list_sitzungen_kuenftig",
                        lambda *a, **k: [_ics_sitzung(sil="1727", tage=13)])

    out = AL.list_sitzungsdokumente(None, CFG, date.today() - timedelta(days=60))

    assert len(treffer) == 1                      # eine to010-Seite, nicht zwei
    assert [s["source_id"] for s in out] == ["1727"]


def test_sitzungsdok_ueberlebt_einen_kaputten_kalender_export(monkeypatch):
    """Der Vorlauf ist eine Zugabe, kein Fundament: fällt der Export aus, muss
    der Pass die Protokolle des Rückblick-Fensters trotzdem einsammeln. Still
    ist das nicht — der Kalender-Job zieht denselben Export dreimal täglich und
    hat einen eigenen Deadman, ein echter Ausfall alarmiert also dort."""
    _fake_to010(monkeypatch)
    monkeypatch.setattr(AL, "list_sitzungen", lambda *a, **k: [_ics_sitzung(sil="1568", tage=-30)])

    def _kaputt(*a, **k):
        raise RuntimeError("si010_r Timeout")

    monkeypatch.setattr(AL, "list_sitzungen_kuenftig", _kaputt)

    out = AL.list_sitzungsdokumente(None, CFG, date.today() - timedelta(days=60))

    assert [s["source_id"] for s in out] == ["1568"]
