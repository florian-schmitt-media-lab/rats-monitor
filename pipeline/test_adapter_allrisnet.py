import pytest
"""Tests für adapter_allrisnet (ALLRIS net 4.1.7 / Wicket).

Die Tests arbeiten mit kurzen, synthetischen HTML-Schnipseln; Hosts, Orte und
Personen sind erfunden. Getestet werden die reinen Parser und die Bisektion
gegen einen Stub; die Netz-Shells (list_*/fetch*) rufen kein Portal ab.
"""
import re
from datetime import date, timedelta

import adapter_allrisnet as AN
from tests import portal_cfgs as PC

BASE = "https://allrisnet-a.example.org/public/"
CFG = PC.cfg("allrisneta")


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------
def test_registry_traegt_ahornstedt():
    assert CFG["slug"] == "allrisneta"
    assert CFG["stadt"] == "Amt Ahornbach"
    assert CFG["base"] == BASE


def test_sitzungsdokumente_tragen_kein_freigabedatum():
    # to010 nennt zu seinen PDFs kein Freigabedatum -> die Alarm-Recency muss
    # auf das Sitzungsdatum zurückfallen, sonst kann die Kommune strukturell
    # nie einen Protokoll-Alarm feuern.
    assert AN.SITZUNGSDOK_HAT_FREIGABEDATUM is False


# ---------------------------------------------------------------------------
# Wicket-AJAX: die Übersichten liegen nicht im HTML, sondern hinter einem Timer
# ---------------------------------------------------------------------------


def test_ajax_url_ohne_timer_ist_none():
    assert AN.ajax_url("<html><body>nichts</body></html>", "vo040") is None


def test_cdata_nimmt_die_tabelle_auch_wenn_ein_skript_laenger_ist():
    """Deshalb entscheidet zuerst „enthaelt eine Tabelle", dann erst die Laenge.
    Alle drei Uebersichten (vo040/si010/gr010) liefern eine Tabelle."""
    xml = ('<ajax-response><component id="a"><![CDATA[<table id="t">'
           '<tbody><tr><td>Zeile</td></tr></tbody></table>]]></component>'
           '<evaluate><![CDATA[' + "x" * 5000 + ']]></evaluate></ajax-response>')
    assert AN.biggest_cdata(xml).startswith("<table")


def test_cdata_ohne_tabelle_faellt_auf_die_laenge_zurueck():
    """Ohne jede Tabelle bleibt es beim alten Verhalten — ein leerer Rueckgabewert
    waere hier schlechter, weil der Parser darueber selbst entscheiden soll."""
    xml = ('<ajax-response><component id="a"><![CDATA[kurz]]></component>'
           '<component id="b"><![CDATA[etwas laenger]]></component></ajax-response>')
    assert AN.biggest_cdata(xml) == "etwas laenger"
    assert AN.biggest_cdata("<ajax-response/>") == ""


def test_ajax_url_ohne_parameter():
    # gr010 rendert den Timer ohne Query-Parameter ("./gr010?3-1.0-").
    huelle = ('<script>Wicket.Timer.set(\'idbf.0\', '
              'function(){Wicket.Ajax.ajax({"u":"./gr010?3-1.0-"})});</script>')
    assert AN.ajax_url(huelle, "gr010") == "gr010?3-1.0-"


# ---------------------------------------------------------------------------
# vo040: Trefferliste (4 Spalten, KEIN Freigabedatum)
# ---------------------------------------------------------------------------


def test_vorlagen_zeile_findet_die_art_ueber_den_tabellenkopf():
    # Die Art-Spalte trägt als einzige keine CSS-Klasse. Ein anderes Portal rendert an
    # derselben Software FÜNF Spalten (mit Freigabedatum vor der Art) - über den
    # Kopf adressiert sitzt die Art auch dann richtig.
    html = """<table><thead><tr class="headers">
      <th class="vonr"><span>Nummer</span></th><th class="betreff"><span>Betreff</span></th>
      <th class="filterSelectAT"><span>Amt</span></th><th><span>Vorlage freigegeben</span></th>
      <th><span>Art</span></th></tr></thead><tbody>
      <tr><td class="vonr"><div>2026/X/1</div></td>
      <td class="betreff"><div><a href="./vo020?VOLFDNR=9">Titel</a></div></td>
      <td class="filterSelectAT"><div>FB I</div></td><td><div>01.08.2026</div></td>
      <td><div>Antrag öffentlich</div></td></tr>
      </tbody></table>"""
    _, rows = AN.parse_vorlagen_tabelle(html, CFG)
    assert rows[0]["_art_raw"] == "Antrag öffentlich"
    assert rows[0]["vorlagenart"] == "Antrag"


# ---------------------------------------------------------------------------
# Datums-Bisektion: das Ein-Tages-Fenster IST das Freigabedatum
# ---------------------------------------------------------------------------
def _vo040_tabelle(zeilen, total=None, mit_info=True):
    """Minimale vo040-Tabelle im Format der echten AJAX-Antwort.

    `zeilen` sind (source_id, vorlagennummer)-Paare, `total` die Zahl aus
    „Zeige 1 bis N von TOTAL". `total` darf groesser sein als die Zeilenzahl —
    genau so meldet das Portal eine geblaetterte Trefferliste.
    """
    total = len(zeilen) if total is None else total
    tr = "".join(
        f'<tr><td class="vonr"><div>{vonr}</div></td>'
        f'<td class="betreff"><div><a href="./vo020?VOLFDNR={sid}">Titel {sid}</a></div></td>'
        f'<td class="filterSelectAT"><div>Fachbereich I</div></td>'
        f'<td><div>Beschlussvorlage öffentlich</div></td></tr>'
        for sid, vonr in zeilen)
    info = f'<div class="info">Zeige 1 bis {len(zeilen)} von {total}</div>' if mit_info else ""
    return (info + '<table><thead><tr class="headers">'
            '<th class="vonr"><span>Nummer</span></th>'
            '<th class="betreff"><span>Betreff</span></th>'
            '<th class="filterSelectAT"><span>Amt</span></th>'
            '<th><span>Art</span></th></tr></thead>'
            f'<tbody>{tr}</tbody></table>')


class _Portal:
    """Stub fuer `_uebersicht`: kennt je Tag seine Vorlagen und filtert
    BEGINN/ENDE **inklusiv**, so wie ALLRIS net es tut. Merkt sich jedes gefragte Fenster, damit die Tests
    Terminierung, Partition und Kosten pruefen koennen.
    """

    def __init__(self, tage, seitengroesse=None, mit_info=True, zusatz_wurzel=0):
        self.tage = {date.fromisoformat(k): list(v) for k, v in tage.items()}
        self.seitengroesse = seitengroesse or AN.PAGE_SIZE
        self.mit_info = mit_info
        # Mehrtaegige Fenster melden so viele Treffer MEHR, als es gibt — so
        # wie es manche Portale tatsächlich tun.
        self.zusatz_wurzel = zusatz_wurzel
        self.fenster = []

    def __call__(self, session, cfg, seite, query="", alle_seiten=False):
        assert seite == "vo040"
        m = re.fullmatch(r"BEGINN=(\d{8})&ENDE=(\d{8})", query)
        assert m, query
        b, e = (date(int(g[:4]), int(g[4:6]), int(g[6:])) for g in m.groups())
        assert b <= e, (b, e)          # ein verdrehtes Fenster waere ein Bug
        self.fenster.append((b, e))
        treffer = [v for tag in sorted(self.tage) if b <= tag <= e
                   for v in self.tage[tag]]
        zusatz = self.zusatz_wurzel if b < e else 0
        # `alle_seiten` blaettert durch: dann kommen alle Zeilen.
        zeilen = treffer if alle_seiten else treffer[:self.seitengroesse]
        return _vo040_tabelle(zeilen, total=len(treffer) + zusatz,
                              mit_info=self.mit_info)


def _lauf(monkeypatch, tage, seit_tage=30, **kw):
    """`list_vorlagen` gegen den Stub — ohne Netz, ohne Pausen."""
    portal = _Portal(tage, kw.pop("seitengroesse", None), kw.pop("mit_info", True),
                     kw.pop("zusatz_wurzel", 0))
    monkeypatch.setattr(AN, "_uebersicht", portal)
    monkeypatch.setattr(AN.time, "sleep", lambda *a, **k: None)
    seit = date.today() - timedelta(days=seit_tage)
    return portal, AN.list_vorlagen(None, CFG, seit, **kw)


def _wurzel(seit_tage=30):
    return (date.today() - timedelta(days=seit_tage), date.today() + timedelta(days=30))


def _blaetter(fenster):
    """Aus den gefragten Fenstern die BLAETTER der Rekursion herausschaelen.

    Ein Fenster ist ein Blatt, wenn seine beiden Haelften nicht ebenfalls
    gefragt wurden — genau dort hat die Rekursion aufgehoert.
    """
    gefragt = set(fenster)
    out = []
    for b, e in gefragt:
        if b < e:
            mitte = b + timedelta(days=(e - b).days // 2)
            if (b, mitte) in gefragt and (mitte + timedelta(days=1), e) in gefragt:
                continue
        out.append((b, e))
    return sorted(out)


def test_bisektion_leeres_fenster_wird_abgeschnitten(monkeypatch):
    """Die Bezahlbarkeit des ganzen Verfahrens haengt an dieser einen Regel:
    `total == 0` beendet die Rekursion SOFORT. Sonst wuechsen die Kosten mit
    der Fensterlaenge statt mit der Zahl der Tage mit Vorlagen."""
    portal, recs = _lauf(monkeypatch, {})
    assert recs == {}
    assert portal.fenster == [_wurzel()]


def test_bisektion_leitet_das_freigabedatum_aus_dem_eintagesfenster_ab(monkeypatch):
    """Der Kern von Befund 1: das Portal veroeffentlicht das Freigabedatum
    nirgends, aber BEGINN/ENDE filtern exakt danach. Ein Ein-Tages-Fenster
    beantwortet die Frage also selbst — geraten wird nichts."""
    tag = (date.today() - timedelta(days=5)).isoformat()
    _, recs = _lauf(monkeypatch, {tag: [("9576", "2026/ABC/0369")]})
    (rec,) = recs.values()
    assert rec["source_id"] == "9576"
    assert rec["freigabedatum"] == tag


def test_bisektion_juengste_freigabe_gewinnt(monkeypatch):
    """Eine Vorlage kann MEHRERE Freigabe-Ereignisse tragen und taucht dann in
    mehreren Ein-Tages-Fenstern auf. Beispiel: VOLFDNR 9576
    (2026/ABC/0369) liegt sowohl im Fenster [2026-07-09, 2026-07-09] als auch in
    [2026-08-20, 2026-08-20]; das Portal zaehlt sie ueber beide Tage hinweg
    trotzdem nur einmal (Fenster 07-09..08-20: „von 23", 23 verschiedene Ids).

    Im Index steht ein Feld, also muss eines gewinnen — und das ist das
    JUENGSTE. „Zuletzt neu herausgegeben" ist genau die Frage, die der
    Heute-Feed und die Standardsortierung `date_desc` stellen. Die Regel steht
    ausdruecklich im Code und haengt NICHT an der Reihenfolge der Rekursion.
    """
    heute = date.today()
    alt_tag = (heute - timedelta(days=25)).isoformat()
    neu_tag = (heute - timedelta(days=2)).isoformat()
    _, recs = _lauf(monkeypatch, {alt_tag: [("9576", "2026/ABC/0369")],
                                  neu_tag: [("9576", "2026/ABC/0369")]})
    (rec,) = recs.values()
    assert rec["freigabedatum"] == neu_tag


def test_bisektion_findet_jede_vorlage_genau_einmal(monkeypatch):
    """Terminierung UND Vollstaendigkeit: kein Tag faellt zwischen die
    Haelften `[b,mitte]` / `[mitte+1,e]`, keiner wird doppelt gezaehlt."""
    heute = date.today()
    tage = {(heute - timedelta(days=n)).isoformat():
            [(str(100 + n), f"2026/X/{n:03d}")] for n in (0, 1, 3, 7, 11, 19, 28)}
    portal, recs = _lauf(monkeypatch, tage)
    assert len(recs) == 7
    for n in (0, 1, 3, 7, 11, 19, 28):
        rec = recs[AN.store.make_id("allrisneta", str(100 + n))]
        assert rec["freigabedatum"] == (heute - timedelta(days=n)).isoformat()
    # Ohne Terminierung liefe der Test nicht bis hierher; die Schranke haelt
    # zusaetzlich fest, dass die Rekursion nicht entartet.
    assert len(portal.fenster) < 60


def test_bisektion_blaetter_partitionieren_das_fenster_lueckenlos(monkeypatch):
    """Die Blaetter muessen das Wurzelfenster restlos und ueberschneidungsfrei
    kacheln. Ein Loch verlore Vorlagen still, eine Ueberlappung kostete Abrufe
    und (bei geblaetterten Tagen) doppelte Zeilen."""
    heute = date.today()
    tage = {(heute - timedelta(days=n)).isoformat(): [(str(200 + n), f"2026/Y/{n}")]
            for n in (2, 5, 6, 17, 30)}
    portal, _ = _lauf(monkeypatch, tage)
    blaetter = _blaetter(portal.fenster)
    b0, e0 = _wurzel()
    assert blaetter[0][0] == b0 and blaetter[-1][1] == e0
    for (_, e), (b, _) in zip(blaetter, blaetter[1:]):
        assert b == e + timedelta(days=1), (e, b)   # kein Loch, keine Ueberlappung


def test_bisektion_genau_eine_volle_seite_an_einem_tag(monkeypatch):
    """Randfall der Abbruchbedingung: PAGE_SIZE Zeilen und `total` gleich —
    die Seite ist vollstaendig, es fehlt nichts."""
    tag = (date.today() - timedelta(days=4)).isoformat()
    zeilen = [(str(300 + i), f"2026/Z/{i}") for i in range(AN.PAGE_SIZE)]
    _, recs = _lauf(monkeypatch, {tag: zeilen})
    assert len(recs) == AN.PAGE_SIZE
    assert {r["freigabedatum"] for r in recs.values()} == {tag}


def test_bisektion_ein_tag_traegt_mehr_als_eine_seite(monkeypatch, capsys):
    """Traegt EIN Tag mehr Vorlagen als eine Seite fasst, wird dieser Tag
    durchgeblaettert (`alle_seiten`) statt still gekappt — das Datum ist fuer
    alle der Tag selbst. Frueher gingen die Zeilen der zweiten Seite
    verloren, und jeder Stundenlauf verlor dieselben."""
    tag = (date.today() - timedelta(days=3)).isoformat()
    zeilen = [(str(400 + i), f"2026/W/{i}") for i in range(5)]
    _, recs = _lauf(monkeypatch, {tag: zeilen}, seitengroesse=2)
    assert len(recs) == 5
    assert {r["freigabedatum"] for r in recs.values()} == {tag}
    assert "WARN" not in capsys.readouterr().out


def test_bisektion_ohne_lesbares_total_verliert_keine_zeile(monkeypatch):
    """Faellt der `total`-Parse aus (andere Formulierung, fehlendes
    Info-Element), duerfen die bereits geparsten Zeilen nicht verlorengehen:
    `total` faellt auf die Zeilenzahl zurueck, die Rekursion laeuft weiter."""
    heute = date.today()
    tage = {(heute - timedelta(days=n)).isoformat(): [(str(500 + n), f"2026/V/{n}")]
            for n in (4, 12)}
    _, recs = _lauf(monkeypatch, tage, mit_info=False)
    assert len(recs) == 2
    assert {r["freigabedatum"] for r in recs.values()} == {
        (heute - timedelta(days=4)).isoformat(),
        (heute - timedelta(days=12)).isoformat()}


def test_bisektion_volle_seite_ohne_lesbares_total_wirft(monkeypatch):
    """Ohne lesbare Trefferzahl wäre eine volle Seite (25 Zeilen) scheinbar
    vollständig: die Rekursion bräche ab, und jeder Stundenlauf sähe höchstens
    25 Vorlagen, ohne dass etwas wirft. Eine volle Seite ohne Zahl ist deshalb
    ein Fehler, keine Antwort."""
    heute = date.today()
    tage = {(heute - timedelta(days=3)).isoformat():
            [(str(900 + i), f"2026/V/{i}") for i in range(AN.PAGE_SIZE + 5)]}
    with pytest.raises(RuntimeError, match="Trefferzahl"):
        _lauf(monkeypatch, tage, mit_info=False)


def test_bisektion_grob_spart_abrufe_und_laesst_das_datum_leer(monkeypatch):
    """`genau=False` ist der Sparmodus: er bricht ab, sobald eine Antwort auf
    eine Listenseite passt. Er liefert denselben Bestand, aber kein Datum —
    und muss deshalb spuerbar weniger Abrufe brauchen, sonst haette er keinen
    Grund zu existieren."""
    heute = date.today()
    tage = {(heute - timedelta(days=n)).isoformat(): [(str(600 + n), f"2026/U/{n}")]
            for n in range(0, 30, 3)}
    grob_portal, grob = _lauf(monkeypatch, tage, genau=False)
    genau_portal, genau = _lauf(monkeypatch, tage)
    assert set(grob) == set(genau)
    assert all(r["freigabedatum"] is None for r in grob.values())
    assert all(r["freigabedatum"] for r in genau.values())
    assert len(grob_portal.fenster) < len(genau_portal.fenster)


def test_bisektion_meldet_abweichung_von_der_gesamtzahl(monkeypatch, capsys):
    """Befund 7: die Invariante am Laufende. Meldet die Wurzel mehr Vorlagen,
    als die Blaetter zusammen liefern, muss das auffallen, statt als kleinerer
    Bestand durchzurutschen."""
    tag = (date.today() - timedelta(days=8)).isoformat()
    zeilen = [(str(700 + i), f"2026/T/{i}") for i in range(4)]
    _, recs = _lauf(monkeypatch, {tag: zeilen}, zusatz_wurzel=1)
    assert len(recs) == 4
    assert "WARN" in capsys.readouterr().out


def test_bisektion_ohne_abweichung_schweigt(monkeypatch, capsys):
    """Die Gegenprobe: der Normalfall darf keine Warnung erzeugen, sonst
    verliert sie ihren Wert."""
    heute = date.today()
    tage = {(heute - timedelta(days=n)).isoformat(): [(str(800 + n), f"2026/S/{n}")]
            for n in (1, 9)}
    _lauf(monkeypatch, tage)
    assert "WARN" not in capsys.readouterr().out


# ---------------------------------------------------------------------------
# Kommune-Split: das Gremium trägt die Mitgliedsgemeinde, nicht die Dienststelle
# ---------------------------------------------------------------------------
def test_kommune_aus_gremiumsnamen():
    fall = [
        (["Gemeindevertretung der Gemeinde Weizenkoog"], "Gemeinde Weizenkoog"),
        (["Stadtvertretung der Stadt Binsenstedt"], "Stadt Binsenstedt"),
        (["Gemeindevertretung Gemeinde Wickenwisch"], "Gemeinde Wickenwisch"),
        (["Gemeindeversammlung der Gemeinde Heidebüll"], "Gemeinde Heidebüll"),
        (["Bauausschuss der Gemeinde Groß Malvenbek"], "Gemeinde Groß Malvenbek"),
        # Amt und Verbände gehören zum Amt, nicht zu einer Mitgliedsgemeinde.
        (["Amtsausschuss des Amtes Ahornbach"], "Amt Ahornbach"),
        (["Hauptausschuss des Schulverbandes Ahornbach"], "Amt Ahornbach"),
        (["Verbandsversammlung des Breitband-Zweckverbandes Musterfurt-Süd"],
         "Amt Ahornbach"),
        (["Brandschutzausschuss des Feuerlöschverbandes Wegerichloh/Beifußmoor"],
         "Amt Ahornbach"),
        # Vorberatung im Amtsgremium, Entscheidung in der Gemeinde -> Gemeinde.
        (["Hauptausschuss des Amtes Ahornbach",
          "Gemeindevertretung der Gemeinde Haferbek"], "Gemeinde Haferbek"),
        ([], "Amt Ahornbach"),
    ]
    for namen, erwartet in fall:
        assert AN.kommune_aus_gremien(namen, "Amt Ahornbach") == erwartet, namen


def test_kommune_bei_zwei_gemeinden_faellt_auf_das_amt_zurueck():
    """Projektregel „bei Mehrdeutigkeit kein Treffer" — woertlich in
    `doktypen.py`: „eine falsche Kommune ist schlimmer als keine".

    Beraten zwei VERSCHIEDENE Mitgliedsgemeinden dieselbe Vorlage (eine
    interkommunale Vereinbarung), gibt es keinen Grund, der zuerst genannten zu
    glauben. Eine Vorlage traegt im Index nur EINE Kommune; sie dem Amt
    zuzuschlagen ist die wahre Aussage („gehoert keiner einzelnen Gemeinde"),
    die erste zu nehmen eine geratene.
    """
    assert AN.kommune_aus_gremien(
        ["Gemeindevertretung der Gemeinde Weizenkoog",
         "Gemeindevertretung der Gemeinde Haferbek"], "Amt Ahornbach") == "Amt Ahornbach"


def test_kommune_dieselbe_gemeinde_zweimal_bleibt_eindeutig():
    """Mehrdeutig ist die MENGE, nicht die Zahl der Zeilen. Eine Vorlage laeuft
    regelmaessig durch mehrere Gremien DERSELBEN Gemeinde (Bauausschuss, dann
    Gemeindevertretung) — das ist der Normalfall und kein Konflikt.
    """
    assert AN.kommune_aus_gremien(
        ["Bauausschuss der Gemeinde Groß Malvenbek",
         "Gemeindevertretung der Gemeinde Groß Malvenbek"],
        "Amt Ahornbach") == "Gemeinde Groß Malvenbek"


def test_kommune_amtsgremium_neben_einer_gemeinde_bleibt_die_gemeinde():
    """Das Ueberspringen der Amtsgremien ist der eigentliche Zweck der Funktion
    und bleibt von der Mehrdeutigkeitsregel unberuehrt: ein Amtsgremium nennt
    gar keine Gemeinde, es steht also nie in der Menge.
    """
    assert AN.kommune_aus_gremien(
        ["Hauptausschuss des Amtes Ahornbach",
         "Gemeindevertretung der Gemeinde Haferbek",
         "Amtsausschuss des Amtes Ahornbach"], "Amt Ahornbach") == "Gemeinde Haferbek"


# ---------------------------------------------------------------------------
# to010: Sitzungsdetail
# ---------------------------------------------------------------------------


def test_sitzung_detail_gremium_faellt_auf_die_ueberschrift_zurueck():
    # Ohne #sigremium bleibt nur die Überschrift "<Gremium> - <DD.MM.YYYY>".
    html = ('<h1 class="title">Gemeindevertretung der Gemeinde Weizenkoog - 03.03.2026</h1>'
            '<div id="sizeit">19:30</div>')
    d = AN.parse_sitzung_detail(html, BASE)
    assert d["gremium"] == "Gemeindevertretung der Gemeinde Weizenkoog"
    assert d["gremium_source_id"] is None
    assert d["sitzungsdatum"] == "2026-03-03"


# ---------------------------------------------------------------------------
# to010: Tagesordnung (B1-Schema)
# ---------------------------------------------------------------------------


def test_tops_nichtoeffentlich():
    html = """<table class="toTable"><tbody>
    <tr class="beratung"><td class="tonr"></td>
      <td class="tobetreff"><div><p>Nichtöffentlicher Teil</p></div></td></tr>
    <tr class="numodd"><td class="tonr"><div><a href="#">N 1</a></div></td>
      <td class="tobetreff"><div><a href="./to020?TOLFDNR=9">Grundstück</a></div></td>
      <td class="tovonr"><div></div></td><td class="tobanr"><div></div></td></tr>
    </tbody></table>"""
    tops = AN.parse_tops(html)
    assert len(tops) == 1
    assert tops[0]["nummer"] == "N 1"
    assert tops[0]["oeffentlich"] is False


# ---------------------------------------------------------------------------
# gr010 / gr020: Gremien und Mitglieder
# ---------------------------------------------------------------------------


def test_gremium_mitglieder_spalten_kommen_aus_dem_tabellenkopf():
    # gr020 rendert eine Auswahl-Spalte VOR dem Namen, kp020 nicht. Feste
    # Zell-Indizes lägen deshalb auf einer der beiden Seiten daneben.
    html = """<table class="mgTable"><thead><tr class="headers">
      <th><span>Name</span></th><th><span>Art der Mitarbeit</span></th>
      <th><span>Herkunft</span></th><th><span>seit</span></th>
      <th><span>bis</span></th></tr></thead><tbody>
      <tr><td><div><a href="./kp020?KPLFDNR=7">Ada Meier</a></div></td>
      <td><div>Mitglied</div></td><td><div>SPD</div></td>
      <td><div>01.06.2023</div></td><td><div></div></td></tr>
      </tbody></table>"""
    m = AN.parse_gremium_mitglieder(html, BASE)
    assert m == [{"person_id": "7", "name": "Ada Meier", "rolle": "Mitglied",
                  "fraktion": "SPD", "von": "2023-06-01", "bis": None,
                  "detail_url": BASE + "kp020?KPLFDNR=7"}]


def test_gremium_beendete_mitgliedschaft_traegt_bis():
    # Ausgeschiedene stehen mit gefüllter Spalte "bis" in derselben Tabelle.
    # Sie werden erfasst (Historie), aber als beendet gekennzeichnet - wer sie
    # wegwirft, kann sie später nicht als ehemalig ausweisen.
    html = """<table class="mgTable"><thead><tr class="headers">
      <th><span>Name</span></th><th><span>Art der Mitarbeit</span></th>
      <th><span>Herkunft</span></th><th><span>seit</span></th>
      <th><span>bis</span></th></tr></thead><tbody>
      <tr><td><div><a href="./kp020?KPLFDNR=7">Ada Meier</a></div></td>
      <td><div>Mitglied</div></td><td><div>SPD</div></td>
      <td><div>01.06.2023</div></td><td><div>13.06.2025</div></td></tr>
      </tbody></table>"""
    m = AN.parse_gremium_mitglieder(html, BASE)
    assert m[0]["bis"] == "2025-06-13"


def test_gremium_rueckkehrer_gilt_als_amtierend():
    # Wer nach einer Unterbrechung in DIESELBE Rolle zurückkehrt, steht zweimal
    # in der Tabelle - beendet UND laufend. In der DB ist (person, gremium,
    # rolle) eindeutig, es kann also nur eine geben, und das muss die laufende
    # sein. Die beendete Zeile steht hier ABSICHTLICH zuerst: die HTML-
    # Reihenfolge darf nicht entscheiden.
    html = """<table class="mgTable"><thead><tr class="headers">
      <th><span>Name</span></th><th><span>Art der Mitarbeit</span></th>
      <th><span>Herkunft</span></th><th><span>seit</span></th>
      <th><span>bis</span></th></tr></thead><tbody>
      <tr><td><div><a href="./kp020?KPLFDNR=7">Ada Meier</a></div></td>
      <td><div>Mitglied</div></td><td><div>SPD</div></td>
      <td><div>01.06.2018</div></td><td><div>13.06.2023</div></td></tr>
      <tr><td><div><a href="./kp020?KPLFDNR=7">Ada Meier</a></div></td>
      <td><div>Mitglied</div></td><td><div>SPD</div></td>
      <td><div>01.06.2026</div></td><td><div></div></td></tr>
      </tbody></table>"""
    m = AN.parse_gremium_mitglieder(html, BASE)
    assert len(m) == 1
    assert m[0]["bis"] is None
    assert m[0]["von"] == "2026-06-01"


def test_gremium_andere_rolle_bleibt_als_historie_erhalten():
    # Eine ANDERE Rolle derselben Person ist eine eigene Mitgliedschaft und
    # verschwindet nicht, nur weil sie beendet ist.
    html = """<table class="mgTable"><thead><tr class="headers">
      <th><span>Name</span></th><th><span>Art der Mitarbeit</span></th>
      <th><span>Herkunft</span></th><th><span>seit</span></th>
      <th><span>bis</span></th></tr></thead><tbody>
      <tr><td><div><a href="./kp020?KPLFDNR=7">Ada Meier</a></div></td>
      <td><div>Mitglied</div></td><td><div>SPD</div></td>
      <td><div>01.06.2018</div></td><td><div>13.06.2023</div></td></tr>
      <tr><td><div><a href="./kp020?KPLFDNR=7">Ada Meier</a></div></td>
      <td><div>1. stellv. Bürgermeisterin</div></td><td><div>SPD</div></td>
      <td><div>13.06.2023</div></td><td><div></div></td></tr>
      </tbody></table>"""
    m = AN.parse_gremium_mitglieder(html, BASE)
    assert {(x["rolle"], x["bis"]) for x in m} == {
        ("Mitglied", "2023-06-13"), ("1. stellv. Bürgermeisterin", None)}


def test_person_fraktion_bei_gleichstand_ist_die_erste():
    # Zwei Fraktionen gleich oft -> die zuerst vorkommende gewinnt. Über ein
    # set gerechnet wäre das Ergebnis hash-abhängig, also nicht reproduzierbar.
    html = """<h1 class="title">Ada Meier</h1>
    <table class="mgTable"><thead><tr class="headers">
      <th><span>Name</span></th><th><span>Art der Mitarbeit</span></th>
      <th><span>Herkunft</span></th><th><span>seit</span></th>
      <th><span>bis</span></th></tr></thead><tbody>
      <tr><td><div><a href="./gr020?GRLFDNR=1">Rat</a></div></td>
      <td><div>Mitglied</div></td><td><div>AWG</div></td>
      <td><div>01.06.2023</div></td><td><div></div></td></tr>
      <tr><td><div><a href="./gr020?GRLFDNR=2">Bauausschuss</a></div></td>
      <td><div>Mitglied</div></td><td><div>SPD</div></td>
      <td><div>01.06.2023</div></td><td><div></div></td></tr>
      </tbody></table>"""
    for _ in range(5):
        assert AN.parse_person_detail(html, BASE + "kp020?KPLFDNR=7")["fraktion"] == "AWG"


def test_person_fraktion_ignoriert_beendete_mitgliedschaften():
    # Eine beendete Zeile nennt womöglich eine längst verlassene Fraktion.
    html = """<h1 class="title">Ada Meier</h1>
    <table class="mgTable"><thead><tr class="headers">
      <th><span>Name</span></th><th><span>Art der Mitarbeit</span></th>
      <th><span>Herkunft</span></th><th><span>seit</span></th>
      <th><span>bis</span></th></tr></thead><tbody>
      <tr><td><div><a href="./gr020?GRLFDNR=1">Rat</a></div></td>
      <td><div>Mitglied</div></td><td><div>AWG</div></td>
      <td><div>01.06.2018</div></td><td><div>13.06.2023</div></td></tr>
      <tr><td><div><a href="./gr020?GRLFDNR=2">Bauausschuss</a></div></td>
      <td><div>Mitglied</div></td><td><div>SPD</div></td>
      <td><div>13.06.2023</div></td><td><div></div></td></tr>
      </tbody></table>"""
    assert AN.parse_person_detail(html, BASE + "kp020?KPLFDNR=7")["fraktion"] == "SPD"


# ---------------------------------------------------------------------------
# kp020: Personendetail
# ---------------------------------------------------------------------------


def test_person_detail_liest_kontaktdaten_wenn_vorhanden():
    html = """<h1 class="title">Ada Meier</h1>
    <div id="adinfos"><div class="text4">Frau</div>
      <div class="text4">Ada Meier</div>
      <div class="text4">Musterstr. 1</div>
      <div class="text4">00000 Weizenkoog</div>
      <dl class="text4 personDetails"><dt><span>Tel. privat</span></dt>
        <dd><span>04862 1234</span></dd></dl>
      <dl class="text4 personDetails"><dt><span>E-Mail</span></dt>
        <dd><a href="mailto:p.muster@example.org">p.muster@example.org</a></dd></dl>
    </div>"""
    d = AN.parse_person_detail(html, BASE + "kp020?KPLFDNR=7")
    assert d["telefon"] == "04862 1234"
    assert d["email"] == "p.muster@example.org"
    assert d["anschrift"] == "Musterstr. 1, 00000 Weizenkoog"


# ---------------------------------------------------------------------------
# Late Publication: der Kalender ist nach SITZUNGSTERMIN sortiert
# ---------------------------------------------------------------------------
def test_protokoll_pass_weitet_das_fenster_auf_den_eigenen_horizont(monkeypatch):
    """Der si010-Kalender sortiert nach Sitzungstermin, nicht nach Freigabe —
    eine Niederschrift, die Monate nach der Sitzung erscheint, kommt darin nie
    wieder nach vorne. Ein 60-Tage-Fenster verloere sie endgueltig, weil der
    Pass per Design nicht zurueckschaut.

    Niederschriften erscheinen oft erst Wochen nach der Sitzung; ein
    erheblicher Teil kommt NACH Tag 60.
    """
    gefragt = {}

    def falscher_kalender(session, cfg, von, bis=None):
        gefragt["von"] = von
        return []

    monkeypatch.setattr(AN, "list_sitzungen", falscher_kalender)
    AN.list_sitzungsdokumente(None, CFG, date.today() - timedelta(days=60))
    assert gefragt["von"] <= date.today() - timedelta(days=AN.PROTO_HORIZON_DAYS)


def test_protokoll_pass_verengt_ein_breiteres_fenster_nie(monkeypatch):
    """Der Horizont WEITET nur. Ein Backfill-Lauf, der ausdruecklich zwei Jahre
    zurueckgreift, darf nicht auf den Horizont zurueckgestutzt werden."""
    gefragt = {}
    monkeypatch.setattr(AN, "list_sitzungen",
                        lambda s, c, von, bis=None: gefragt.setdefault("von", von) and [])
    weit = date.today() - timedelta(days=730)
    AN.list_sitzungsdokumente(None, CFG, weit)
    assert gefragt["von"] == weit


# ---------------------------------------------------------------------------
# Fenster-Helfer
# ---------------------------------------------------------------------------
def test_ymd():
    assert AN.ymd(date(2026, 7, 1)) == "20260701"


def test_iso_datum():
    assert AN.iso_datum("03.09.2026") == "2026-09-03"
    assert AN.iso_datum("Di., 03.09.2026") == "2026-09-03"
    assert AN.iso_datum("") is None
    assert AN.iso_datum("keine Angabe") is None


# ---------------------------------------------------------------------------
# Robustheit: ein Parser darf an einer unerwarteten Antwort nicht werfen
# ---------------------------------------------------------------------------
def test_reine_parser_werfen_nie():
    # Liefert das Portal eine Fehler-, Wartungs- oder Gate-Seite, bekommt der
    # Parser HTML, das er nicht kennt. Ein Wurf hier kippte den ganzen Pass der
    # Kommune - die Netz-Shells sollen die Fehlerdomäne bestimmen, nicht ein
    # fehlendes <td>.
    muell = ["", None, "<html>", "kein html ueberhaupt",
             "<table><tbody><tr><td></td></tr></tbody></table>",
             "<table><thead><tr class='headers'><th>Name</th></tr></thead>"
             "<tbody><tr><td>x</td></tr></tbody></table>"]
    parser = [
        lambda h: AN.parse_vorlagen_tabelle(h, CFG),
        lambda h: AN.parse_vorlage_detail(h, BASE, CFG),
        lambda h: AN.parse_kalender(h, BASE, CFG),
        lambda h: AN.parse_sitzung_detail(h, BASE),
        lambda h: AN.parse_tops(h),
        lambda h: AN.parse_gremien_tabelle(h, BASE),
        lambda h: AN.parse_gremium_mitglieder(h, BASE),
        lambda h: AN.parse_person_detail(h, BASE + "kp020?KPLFDNR=1"),
        lambda h: AN.ajax_url(h, "vo040"),
        lambda h: AN.biggest_cdata(h),
        lambda h: AN.iso_datum(h),
    ]
    for fn in parser:
        for h in muell:
            fn(h)          # wirft der Parser, schlägt der Test hier fehl


# ---------------------------------------------------------------------------
# Die Sitzungsbekanntmachung IST die Einladung dieses Portals
# ---------------------------------------------------------------------------
def test_bekanntmachung_zaehlt_als_einladung():
    """ALLRIS-net nennt die Ladung „Bekanntmachung"; `doktypen.classify_doktyp`
    kennt das Wort nicht und wuerde sie als „sonstige" verwerfen.

    Global umbiegen waere falsch — eine „Oeffentliche Bekanntmachung" ist
    anderswo die Auslegung eines Bebauungsplans, keine Ladung. HIER ist der
    Fall eindeutig: das Dokument haengt an der Sitzungsseite und kuendigt genau
    diese Sitzung an. Ohne die Regel waere die Niederschrift das EINZIGE
    erfasste Sitzungsdokument des Portals, waehrend regisafe und more! rubin
    dieselbe Gattung als Einladung fuehren."""
    html = '''<h1>Gemeindevertretung der Gemeinde Weizenkoog - 03.03.2026</h1>
      <span id="sigremium">Gemeindevertretung der Gemeinde Weizenkoog</span>
      <span id="sidatum">03.03.2026</span>
      <a href="./doc11.pdf">Bekanntmachung</a>
      <a href="./doc12.pdf">Niederschrift öffentlich</a>'''
    docs = AN.parse_sitzung_detail(html, "https://x/public/")["dokumente"]
    nach_typ = {d["doktyp"]: d for d in docs}
    assert set(nach_typ) == {"einladung", "protokoll"}
    assert nach_typ["einladung"]["quelle_doc_id"] == "doc11"


def test_bekanntmachung_ausserhalb_bleibt_unberuehrt():
    """Die Regel gilt nur an der Sitzungsseite (`classify_sitzungsdoktyp`):
    `doktypen.classify_doktyp` selbst wird NICHT umgebogen, damit keine andere
    Kommune still andere Dokumente einsammelt."""
    import doktypen
    assert doktypen.classify_doktyp("Bekanntmachung") == "sonstige"


def test_amtseigen_gilt_auch_fuer_allris_net():
    cfg = {"stadt": "Verwaltungsgemeinschaft X", "kommune_default": "Amt Nelkenfeld",
           "kommune_namen": ["Gemeinde Salbeikamp"], "amtseigen": ["Schulverband Salbeikamp"]}
    assert AN.kommune_aus_gremien(["Schulverband Salbeikamp"], AN.kommune_default(cfg),
                                  AN._namen(cfg), AN._amtseigen(cfg)) == "Amt Nelkenfeld"
    assert AN.kommune_aus_gremien(["Gemeindevertretung Salbeikamp"], AN.kommune_default(cfg),
                                  AN._namen(cfg), AN._amtseigen(cfg)) == "Gemeinde Salbeikamp"
