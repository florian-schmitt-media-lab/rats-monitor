"""Die Besetzung eines Gremiums zu einem Stichtag — aus dem Journal abgeleitet.

`gremien.json` führt den Amtsstand und geht komplett an jeden Client (1,6 MB).
Die Historie ist ein Vielfaches davon und bleibt deshalb ein eigenes,
serverseitig gelesenes Artefakt je Kommune (`data/gremien-historie/<slug>.json`,
Regel aus CLAUDE.md: neue Angaben als eigenes, schlankes Artefakt mit
Server-Join).

Der Kern ist das Feld `ab` je Gremium: der früheste Tag, für den die Liste
VOLLSTÄNDIG ist. Ohne das Feld zeigte ein gemischt datiertes Gremium (Landkreis
Musterstadt: 856 von 1.393 Mitgliedschaften datiert) für einen Stichtag von 2021
die datierte Teilmenge — eine zu kurze Liste, die richtig aussieht. Das Frontend
schweigt vor `ab` und zeigt den heutigen Stand samt Warnsatz
(`frontend/lib/gremien-stand.besetzungZumStand`).
"""
import gremien_besetzung as gb
import mitgliedschafts_historie as mh
import store


def _conn():
    conn = store.connect(":memory:")
    store.init_db(conn)
    return conn


def _zeile(conn, nr, name, rolle="Ratsmitglied", von=None, bis=None,
           fraktion="CDU", partei=None, slug="melle", gremium="g1", run_ts="2026-09-16"):
    store.upsert_gremium(conn, {"slug": slug, "stadt": "Melle", "quelle": "session",
                                "source_id": gremium, "name": "Rat der Stadt Melle",
                                "art": "Rat"})
    store.upsert_person(conn, {"slug": slug, "stadt": "Melle", "quelle": "session",
                               "source_id": nr, "name": name, "nachname": name.split()[-1],
                               "fraktion": fraktion, "partei": partei})
    store.upsert_mitgliedschaft(conn, slug, f"{slug}:{nr}", f"{slug}:{gremium}", rolle,
                                von=von, bis=bis, first_seen=run_ts, last_seen=run_ts)
    conn.commit()


def _stand(conn, run_ts="2026-09-16", alt=None, slugs=("melle",)):
    return mh.merge(alt or mh.leer(), mh.lauf_snapshot(conn, list(slugs), run_ts), run_ts)


def _rat(doc):
    return doc["melle:g1"]


def test_datierte_quelle_reicht_so_weit_zurueck_wie_die_quelle():
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2011-11-01", bis="2021-10-31")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert _rat(doc)["ab"] == "2011-11-01"
    assert _rat(doc)["quelle_datiert"] is True
    assert [(z["name"], z["von"], z["bis"]) for z in _rat(doc)["zeilen"]] == [
        ("Anna Alt", "2011-11-01", "2021-10-31"),
        ("Bernd Neu", "2021-11-01", None),
    ]


def test_ohne_quelldatum_beginnt_die_kenntnis_mit_der_ersten_beobachtung():
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert _rat(doc)["ab"] == "2026-09-16"
    assert _rat(doc).get("quelle_datiert") is not True
    assert [(z["name"], z["von"], z["bis"]) for z in _rat(doc)["zeilen"]] == [
        ("Anna Alt", "2026-09-16", None),
    ]


def test_ein_gemischt_datiertes_gremium_gilt_als_undatiert():
    # Der Landkreis-Fall. Eine Teilliste fuer 2021 waere eine falsche
    # Vollstaendigkeitsbehauptung — also faellt das ganze Gremium auf die
    # eigene Beobachtung zurueck.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2016-11-01")
    _zeile(conn, "2", "Bernd Neu")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert _rat(doc)["ab"] == "2026-09-16"
    assert _rat(doc).get("quelle_datiert") is not True


def test_eine_ausgeschiedene_zeile_traegt_ihr_beobachtetes_ende():
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    leer = _conn()
    store.upsert_gremium(leer, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                "source_id": "g1", "name": "Rat der Stadt Melle"})
    leer.commit()
    stand = _stand(leer, "2026-11-02", alt=_stand(conn))
    zeilen = _rat(gb.baue_slug(stand, "melle"))["zeilen"]
    assert [(z["name"], z["von"], z["bis"]) for z in zeilen] == [
        ("Anna Alt", "2026-09-16", "2026-09-16"),
    ]


def test_eine_zeile_je_person_die_rollen_zusammengefasst():
    # Dieselbe Faltung wie beim Amtsstand (s3gremien.build_for_slug): die
    # Tabelle haelt je (Person, Gremium, Rolle) eine Zeile.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", rolle="Ratsmitglied", von="2011-11-01")
    _zeile(conn, "1", "Anna Alt", rolle="Ratsvorsitzende", von="2021-11-01")
    zeilen = _rat(gb.baue_slug(_stand(conn), "melle"))["zeilen"]
    assert len(zeilen) == 1
    assert zeilen[0]["rolle"] == "Ratsmitglied, Ratsvorsitzende"
    # Frühester Eintritt, und laufend bleibt laufend.
    assert (zeilen[0]["von"], zeilen[0]["bis"]) == ("2011-11-01", None)


def test_die_partei_steht_nur_da_wo_die_fraktion_sie_verschweigt():
    # Zwilling von s3gremien._partei_zusatz — ein „(CDU)" neben „CDU" waere
    # Rauschen, gemeint ist der Fall „fraktionslos" + Partei.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", fraktion="CDU-Fraktion", partei="CDU")
    _zeile(conn, "2", "Bernd Neu", fraktion="fraktionslos", partei="Volt")
    zeilen = {z["name"]: z for z in _rat(gb.baue_slug(_stand(conn), "melle"))["zeilen"]}
    assert "partei" not in zeilen["Anna Alt"]
    assert zeilen["Bernd Neu"]["partei"] == "Volt"


def test_ein_gremium_ohne_zeilen_steht_nicht_in_der_datei():
    conn = _conn()
    store.upsert_gremium(conn, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                "source_id": "leer", "name": "Fachbereich Finanzen"})
    conn.commit()
    _zeile(conn, "1", "Anna Alt")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert list(doc) == ["melle:g1"]


def test_die_liste_stimmt_mit_dem_amtsstand_ueberein():
    # Paritaets-Test: „heute" aus der Historie und „heute" aus gremien.json
    # duerfen nicht auseinanderlaufen — es ist dieselbe Regel, zwei Speisewege.
    import s3gremien
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2011-11-01", fraktion="SPD")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01", fraktion="CDU")
    _zeile(conn, "3", "Carla Weg", von="2011-11-01", bis="2021-10-31", fraktion="CDU")
    doc = gb.baue_slug(_stand(conn), "melle")
    heute = gb.am_stichtag(_rat(doc), "2026-09-16")
    amtsstand = next(g for g in s3gremien.build_for_slug(conn, "melle")
                     if g["id"] == "melle:g1")["mitglieder"]
    assert [(m["name"], m["fraktion"], m["rolle"]) for m in heute] == \
           [(m["name"], m["fraktion"], m["rolle"]) for m in amtsstand]


def test_am_stichtag_schweigt_vor_beginn_der_kenntnis():
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert gb.am_stichtag(_rat(doc), "2021-06-15") is None


def test_eine_datierte_zeile_ohne_quell_ende_traegt_ihr_beobachtetes_ende():
    # Manche Quellen (lkos etwa) datieren den EINTRITT, schweigen
    # aber zum Austritt. Ohne diesen Rueckfall stuende die Person auch dann
    # noch als amtierend da, wenn sie im RIS laengst verschwunden ist — und
    # zwar dauerhaft, egal wie lange das Journal mitschreibt.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2021-11-01")
    leer = _conn()
    store.upsert_gremium(leer, {"slug": "melle", "stadt": "Melle", "quelle": "session",
                                "source_id": "g1", "name": "Rat der Stadt Melle"})
    leer.commit()
    stand = _stand(leer, "2026-11-02", alt=_stand(conn))
    rat = _rat(gb.baue_slug(stand, "melle"))
    assert [(z["name"], z["von"], z["bis"]) for z in rat["zeilen"]] == [
        ("Anna Alt", "2021-11-01", "2026-09-16"),
    ]
    # Das beobachtete Ende darf sich NICHT selbst als Austritts-Beleg zaehlen,
    # sonst schaltete die Regel von unten sich nach ein paar Wochen frei.
    assert rat["ab"] == "2026-09-16"
    assert rat.get("quelle_datiert") is not True


def test_ohne_belegten_austritt_reicht_die_liste_nicht_hinter_die_beobachtung():
    # Der lkos-Fall. Alle Eintritte sind datiert, aber die Quelle
    # haelt keinen einzigen Austritt fest — dann ist eine Liste fuer 2022
    # genau die Teilliste, vor der `ab` schuetzen soll: sie zeigt die heutigen
    # Mitglieder, die damals schon drin waren, und verschweigt alle, die
    # seither gegangen sind.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2016-11-01")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert _rat(doc)["ab"] == "2026-09-16"
    assert _rat(doc).get("quelle_datiert") is not True
    assert gb.am_stichtag(_rat(doc), "2022-06-01") is None


def test_ein_belegter_austritt_gibt_die_quelldatierung_frei():
    # Die Gegenprobe: sobald EINE Zeile an der Quelle
    # beendet ist, haelt dieses RIS Austritte fest — dann traegt `min(von)`.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2016-11-01", bis="2021-10-31")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert _rat(doc)["ab"] == "2016-11-01"
    assert _rat(doc)["quelle_datiert"] is True
    assert [z["name"] for z in gb.am_stichtag(_rat(doc), "2018-06-01")] == ["Anna Alt"]


def test_das_interne_datierungs_merkmal_steht_in_keiner_zeile():
    # `all()` bricht beim ersten False ab — die uebrigen Zeilen behielten ihr
    # internes Merkmal und trugen es bis in die ausgelieferte Datei.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01")
    _zeile(conn, "3", "Carla Weg", von="2011-11-01")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert _rat(doc).get("quelle_datiert") is not True
    assert [k for z in _rat(doc)["zeilen"] for k in z if k.startswith("_")] == []


def test_ein_periodenende_in_der_zukunft_ist_kein_beleg_fuer_austritte():
    # Stehen die einzigen Quell-`bis` eines Slugs alle auf dem 31.10.2026,
    # dem Ende der Wahlperiode, und alle im selben Gremium: ein
    # Termin, der fuer das GANZE Gremium gilt, belegt keinen einzigen Austritt.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2021-11-01", bis="2026-10-31")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01", bis="2026-10-31")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert _rat(doc)["ab"] == "2026-09-16"
    assert _rat(doc).get("quelle_datiert") is not True


def test_der_austritts_beleg_gilt_fuer_die_ganze_kommune():
    # Ob ein RIS Austritte festhaelt, ist eine Eigenschaft der QUELLE, nicht
    # eines einzelnen Gremiums. Sonst verloeren junge Gremien ihre Historie,
    # nur weil dort noch nie jemand ausschied, waehrend dasselbe RIS in
    # anderen Gremien Austritte belegt.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2011-11-01", bis="2021-10-31", gremium="g1")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01", gremium="g2")
    doc = gb.baue_slug(_stand(conn), "melle")
    assert doc["melle:g2"]["ab"] == "2021-11-01"
    assert doc["melle:g2"]["quelle_datiert"] is True


def test_ein_quell_ende_zaehlt_auch_ohne_eintrittsdatum():
    # SessionNet fuehrt eine Tabelle „Mitgliedschaft beendet:" mit Datum, aber
    # KEIN Eintrittsdatum — 0 von 2.097 Zeilen tragen `von`. Ohne diesen Zweig
    # sieht `_rolle_zeitraum` nur die Beobachtung, und seit `fehlt_seit` an der
    # Sichtung haengt (eine gesehene Zeile gilt nicht als vermisst) bliebe die
    # Person dauerhaft im Gremium stehen, obwohl die Quelle ihren Austritt
    # meldet. Das Quell-Ende hat Vorrang, auch ohne Eintritt.
    conn = _conn()
    _zeile(conn, "1", "Anna Alt")
    alt = _stand(conn)

    spaeter = _conn()
    _zeile(spaeter, "1", "Anna Alt", bis="2026-09-20", run_ts="2026-09-23")
    stand = _stand(spaeter, "2026-09-23", alt=alt)
    doc = _rat(gb.baue_slug(stand, "melle"))
    assert [(z["name"], z["bis"]) for z in doc["zeilen"]] == [("Anna Alt", "2026-09-20")]
    assert gb.am_stichtag(doc, "2026-10-01") == []


def test_am_austrittstag_sagen_beide_ansichten_dasselbe():
    # Der Paritaetstest oben trifft die Grenze nicht: er prueft einen Stichtag,
    # an dem niemand ausscheidet. Genau dort liefen die beiden Definitionen
    # auseinander — `store.laufend_am` war exklusiv (`bis > Stichtag`),
    # `am_stichtag` inklusiv (`bis < Stichtag` schliesst aus). Am Austrittstag
    # zeigte der Amtsstand die Person nicht, die Historie schon. Beide Raender
    # zaehlen mit, so steht es in docs/personen-gremien.md.
    import s3gremien
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2021-11-01", bis="2026-09-16")
    _zeile(conn, "2", "Bernd Neu", von="2021-11-01")
    doc = _rat(gb.baue_slug(_stand(conn), "melle"))
    heute = gb.am_stichtag(doc, "2026-09-16")
    amtsstand = next(g for g in s3gremien.build_for_slug(conn, "melle", stichtag="2026-09-16")
                     if g["id"] == "melle:g1")["mitglieder"]
    assert [m["name"] for m in heute] == [m["name"] for m in amtsstand]
    assert "Anna Alt" in [m["name"] for m in amtsstand]


def _gefaltet(conn, nr, name, bis=None, run_ts="2026-09-28"):
    """Eine Zeile, die die Quelle in mehreren Perioden führt."""
    store.upsert_gremium(conn, {"slug": "melle", "stadt": "Melle", "quelle": "allris",
                                "source_id": "g1", "name": "Rat der Stadt Melle",
                                "art": "Rat"})
    store.upsert_person(conn, {"slug": "melle", "stadt": "Melle", "quelle": "allris",
                               "source_id": nr, "name": name, "nachname": name.split()[-1],
                               "fraktion": "CDU"})
    store.upsert_mitgliedschaft(conn, "melle", f"melle:{nr}", "melle:g1", "Ratsmitglied",
                                von=None, bis=bis, perioden=2,
                                first_seen=run_ts, last_seen=run_ts)
    conn.commit()


def test_mehrere_perioden_raeumen_den_frueheren_beginn_aus_journal_und_db():
    """Liest ein Parser nur den ersten Beginn, halten Journal wie lokale DB
    ihn
 (`von` wird nie geleert). Meldet die Quelle
    jetzt mehrere Perioden, ist der alte Beginn keine Quellangabe mehr: er
    überbrückte die Lücken. Sonst schaltete er neben den neuen Quell-Enden die
    Rekonstruktion alter Stichtage frei."""
    conn = _conn()
    _zeile(conn, "1", "Anna Alt", von="2006-11-01", run_ts="2026-09-16")
    _zeile(conn, "2", "Bernd Neu", von="2011-11-01", bis="2016-10-31", run_ts="2026-09-16")
    alt = _stand(conn, "2026-09-16")

    # Derselbe Datensatz im Folgelauf, lokal fortgeführt: die DB vergisst den Beginn.
    _gefaltet(conn, "1", "Anna Alt")
    zeile = conn.execute("SELECT von, perioden FROM mitgliedschaften "
                         "WHERE person_id='melle:1'").fetchone()
    assert (zeile["von"], zeile["perioden"]) == (None, 2)
    _zeile(conn, "2", "Bernd Neu", von="2011-11-01", bis="2016-10-31", run_ts="2026-09-28")

    stand = _stand(conn, "2026-09-28", alt=alt)
    rolle = stand["slugs"]["melle"]["mitgliedschaften"]["melle:g1"]["melle:1"]["rollen"]["Ratsmitglied"]
    assert "von" not in rolle and rolle["mehrere_perioden"] is True
    doc = gb.baue_slug(stand, "melle")
    assert "quelle_datiert" not in _rat(doc)
    assert _rat(doc)["ab"] == "2026-09-16"


def test_das_perioden_merkmal_gilt_nur_solange_die_quelle_es_meldet():
    """Weder DB noch Journal halten `perioden` fest, wenn die Quelle wieder
    eine einzige Periode führt; sonst bliebe die Zeile für immer undatiert."""
    conn = _conn()
    _gefaltet(conn, "1", "Anna Alt", run_ts="2026-09-28")
    stand = _stand(conn, "2026-09-28")
    store.upsert_mitgliedschaft(conn, "melle", "melle:1", "melle:g1", "Ratsmitglied",
                                von="2026-11-01", first_seen="2026-11-02",
                                last_seen="2026-11-02")
    conn.commit()
    assert conn.execute("SELECT perioden FROM mitgliedschaften").fetchone()["perioden"] is None
    stand = _stand(conn, "2026-11-02", alt=stand)
    rolle = stand["slugs"]["melle"]["mitgliedschaften"]["melle:g1"]["melle:1"]["rollen"]["Ratsmitglied"]
    assert "mehrere_perioden" not in rolle and rolle["von"] == "2026-11-01"
