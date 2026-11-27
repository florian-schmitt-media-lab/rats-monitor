"""Tests für die Reihenfolge der Beratungsfolge bei quellenlosen Ordnungen.

Kein Netz, kein GCS: reine Listen-Arithmetik über kleine Stationen-Dicts.
"""

import beratungsfolge


def st(gremium, datum=None, status="Vorberatung"):
    return {"gremium": gremium, "sitzungsdatum": datum, "status": status,
            "beschluss": None, "oeffentlich": None}


def c(gremium, datum, status, nr):
    """Station aus OParl: mit consultation-URL, deren Nummer die Regel liest."""
    s = st(gremium, datum, status)
    s["_consultation"] = f"https://ris/oparl/consultations/{nr}"
    return s


def namen(stationen):
    return [s["gremium"] for s in stationen]


class TestOrdneOhneQuellordnung:
    def test_datierte_stationen_stehen_chronologisch(self):
        aus = beratungsfolge.ordne_ohne_quellordnung([
            st("Rat", "2026-06-30", "Entscheidung"),
            st("Ausschuss", "2026-05-07"),
        ])
        assert namen(aus) == ["Ausschuss", "Rat"]

    def test_undatierte_vorberatung_steht_vor_der_ersten_entscheidung(self):
        # Ein Verwaltungsausschuss tagt
        # nichtöffentlich und bekommt strukturell nie einen Termin. Ans Ende
        # sortiert stand er hinter der Ratsentscheidung, im RIS steht er davor.
        aus = beratungsfolge.ordne_ohne_quellordnung([
            st("Betriebsausschuss", "2026-09-01", "Kenntnisnahme"),
            st("Rat", "2026-06-30", "Entscheidung"),
            st("Verwaltungsausschuss", None, "Vorberatung"),
            st("Ausschuss", "2026-05-07"),
            st("Ausschuss", "2026-06-11"),
        ])
        assert namen(aus) == ["Ausschuss", "Ausschuss", "Verwaltungsausschuss",
                              "Rat", "Betriebsausschuss"]

    def test_undatierte_entscheidung_steht_hinter_allen_vorberatungen(self):
        aus = beratungsfolge.ordne_ohne_quellordnung([
            st("Rat", None, "Entscheidung"),
            st("Finanzausschuss", "2026-09-15"),
            st("Verwaltungsausschuss", None, "Vorberatung"),
            st("Kulturausschuss", "2026-09-03"),
        ])
        assert namen(aus) == ["Kulturausschuss", "Finanzausschuss",
                              "Verwaltungsausschuss", "Rat"]

    def test_zwei_undatierte_gleichen_rangs_behalten_ihre_reihenfolge(self):
        aus = beratungsfolge.ordne_ohne_quellordnung([
            st("A", None, "Vorberatung"),
            st("B", None, "Vorberatung"),
            st("Rat", "2026-06-30", "Entscheidung"),
        ])
        assert namen(aus) == ["A", "B", "Rat"]

    def test_zwei_undatierte_gleichen_rangs_folgen_der_consultation_id(self):
        # VO/2022/8169 (9117661): OParl liefert die Stationen rückwärts, das RIS
        # nennt den Lenkungsausschuss vor dem Verwaltungsausschuss — und genau
        # so steigen die consultation-IDs (9125704, 9125705). Die Eingangs-
        # reihenfolge wäre hier die Reihenfolge des OParl-Arrays, also Zufall.
        aus = beratungsfolge.ordne_ohne_quellordnung([
            c("Kulturausschuss", "2022-10-05", "Kenntnisnahme", 9125707),
            c("Rat", "2022-09-27", "Entscheidung", 9125706),
            c("Verwaltungsausschuss", None, "Vorberatung", 9125705),
            c("Lenkungsausschuss", None, "Vorberatung", 9125704),
        ])
        assert namen(aus) == ["Lenkungsausschuss", "Verwaltungsausschuss",
                              "Rat", "Kulturausschuss"]

    # Die folgenden Fälle stehen je für eine Gruppe, die die Regel vorher
    # falsch einsortiert hat.

    def test_gleicher_termin_folgt_der_consultation_id(self):
        # VO/2024/8100 (9120353): Betriebsausschuss und Finanzausschuss tagten
        # am selben Tag; das RIS nennt den Betriebsausschuss zuerst (7303).
        aus = beratungsfolge.ordne_ohne_quellordnung([
            c("Finanzausschuss", "2024-04-09", "Vorberatung", 9121926),
            c("Betriebsausschuss", "2024-04-09", "Vorberatung", 9121925),
        ])
        assert namen(aus) == ["Betriebsausschuss", "Finanzausschuss"]

    def test_undatierte_vorberatung_wartet_auf_die_entscheidung(self):
        # VO/2026/8215 (9141686): eine Kenntnisnahme liegt zeitlich mitten
        # zwischen den Vorberatungen. Der Verwaltungsausschuss gehört trotzdem
        # direkt vor den Rat, nicht vor die erste Kenntnisnahme.
        aus = beratungsfolge.ordne_ohne_quellordnung([
            c("Jugendhilfeausschuss", "2026-05-06", "Vorberatung", 9152339),
            c("Sozialausschuss", "2026-06-03", "Kenntnisnahme", 9152341),
            c("Finanzausschuss", "2026-06-09", "Vorberatung", 9152343),
            c("Verwaltungsausschuss", None, "Vorberatung", 9152344),
            c("Rat", "2026-06-30", "Entscheidung", 9152345),
        ])
        assert namen(aus) == ["Jugendhilfeausschuss", "Sozialausschuss",
                              "Finanzausschuss", "Verwaltungsausschuss", "Rat"]

    def test_ohne_entscheidung_steht_die_vorberatung_vor_der_kenntnisnahme(self):
        # VO/2021/8100 (9114761): keine Entscheidung mit Platz in der Kette,
        # dann bleibt es bei der Rangregel.
        aus = beratungsfolge.ordne_ohne_quellordnung([
            c("Rat", "2022-02-08", "Kenntnisnahme", 9124385),
            c("Kulturausschuss", "2022-01-13", "Kenntnisnahme", 9124384),
            c("Verwaltungsausschuss", None, "Entscheidung", 9124383),
            c("Lenkungsausschuss", None, "Vorberatung", 9124382),
        ])
        assert namen(aus) == ["Lenkungsausschuss", "Verwaltungsausschuss",
                              "Kulturausschuss", "Rat"]

    def test_undatierte_kenntnisnahme_folgt_der_consultation_id(self):
        # VO/2021/8146-01 (9113647): Kenntnisnahme im Fachausschuss, im
        # Verwaltungsausschuss (nichtöffentlich, ohne Termin) und im Rat. Ans
        # Ende gehängt stand der Verwaltungsausschuss hinter dem Rat.
        aus = beratungsfolge.ordne_ohne_quellordnung([
            c("Rat", "2021-10-05", "Kenntnisnahme", 9123273),
            c("Verwaltungsausschuss", None, "Kenntnisnahme", 9123272),
            c("Ausschuss", "2021-09-09", "Kenntnisnahme", 9123271),
        ])
        assert namen(aus) == ["Ausschuss", "Verwaltungsausschuss", "Rat"]

    def test_unbekannte_beratungsart_wird_nicht_ans_ende_geschoben(self):
        # Manche Stationen tragen gar keine Rolle. Sie zählen wie eine
        # Entscheidung, statt hinter die Kenntnisnahmen zu rutschen.
        aus = beratungsfolge.ordne_ohne_quellordnung([
            st("Kenntnis", "2026-09-01", "Kenntnisnahme"),
            st("Ohne Rolle", None, None),
            st("Vorberatung", "2026-05-07"),
        ])
        assert namen(aus) == ["Vorberatung", "Ohne Rolle", "Kenntnis"]

    def test_leere_und_einelementige_listen_bleiben_wie_sie_sind(self):
        assert beratungsfolge.ordne_ohne_quellordnung([]) == []
        eine = [st("Rat", None, "Entscheidung")]
        assert beratungsfolge.ordne_ohne_quellordnung(eine) == eine

    def test_gibt_dieselben_objekte_zurueck_nicht_kopien(self):
        # Der Aufrufer schreibt danach weiter auf die Stationen (Ergebnis-
        # Nachtrag); eine stille Kopie ließe seine Änderungen ins Leere laufen.
        ein = [st("Rat", "2026-06-30", "Entscheidung"), st("A", "2026-05-07")]
        aus = beratungsfolge.ordne_ohne_quellordnung(ein)
        assert aus[0] is ein[1] and aus[1] is ein[0]


class TestIstOhneQuellordnung:
    def test_erkennt_eine_oparl_folge_am_join_schluessel(self):
        # Nur adapter_oparl.paper_to_record schreibt `_consultation`. Die
        # HTML-Quellen tragen ihn nicht — und bei ihnen IST die Tabellen-
        # reihenfolge die echte Beratungsfolge.
        assert beratungsfolge.ist_ohne_quellordnung(
            [dict(st("Rat"), _consultation="https://ris/oparl/consultations/1")])

    def test_eine_html_folge_bleibt_unberuehrt(self):
        assert not beratungsfolge.ist_ohne_quellordnung([st("Rat"), st("Ausschuss")])
        assert not beratungsfolge.ist_ohne_quellordnung([])


def test_die_ordnung_ist_ein_fixpunkt():
    """Frontend-Netz und Bestandsreparatur verlassen sich darauf: wer eine
    geordnete Kette noch einmal ordnet, bekommt sie unverändert zurück."""
    ketten = [
        [c("Kulturausschuss", "2022-10-05", "Kenntnisnahme", 4), c("Rat", "2022-09-27", "Entscheidung", 3),
         c("Verwaltungsausschuss", None, "Vorberatung", 2), c("Lenkungsausschuss", None, "Vorberatung", 1)],
        [c("Rat", "2021-10-05", "Kenntnisnahme", 3), c("VA", None, "Kenntnisnahme", 2),
         c("Ausschuss", "2021-09-09", "Kenntnisnahme", 1)],
        [c("Jugend", "2026-05-06", "Vorberatung", 1), c("Sozial", "2026-06-03", "Kenntnisnahme", 2),
         c("VA", None, "Vorberatung", 4), c("Rat", "2026-06-30", "Entscheidung", 5),
         c("Ohne Rolle", None, None, 3), c("Finanz", "2026-06-09", "Vorberatung", 6)],
    ]
    for kette in ketten:
        einmal = beratungsfolge.ordne_ohne_quellordnung(kette)
        assert beratungsfolge.ordne_ohne_quellordnung(list(einmal)) == einmal
