"""Eine Runde aus Bürgermeistern belegt kein Spitzenamt (Gemeinde Sylt, 2026-09-29).

Die Bürgermeister von List, Kampen, Hörnum und Wenningstedt sitzen als Gäste in
Gremien der Gemeinde Sylt (Schulverband, Landschaftszweckverband, Lenkungsgruppe
insulares Amt). Ohne Regel hatte die Gemeinde Sylt fünf Bürgermeister. Dieselbe
Mechanik wie beim Verband: ein Bürgermeister-Eintrag in einer solchen Runde
zählt nur, wenn dieselbe Kommune das Amt auch anderswo belegt.
"""
import aemter


def _mit(gremium_id, rolle, art="Ausschuss", stadt="Gemeinde Sylt"):
    return {"gremium_id": gremium_id, "gremium_name": f"Gremium {gremium_id}",
            "gremium_art": art, "rolle": rolle, "stadt": stadt, "slug": "gemeindesylt",
            "aktuell": True}


def test_eine_runde_hat_mindestens_zwei_buergermeister_und_ist_kein_rat():
    je_person = {
        "benck": [_mit("svs", "Bürgermeister"), _mit("rat", "Bürgermeister", "Rat")],
        "boehm": [_mit("svs", "Bürgermeisterin"), _mit("rat", "Bürgermeisterin", "Rat")],
        "haltermann": [_mit("ha", "Bürgermeisterin")],
    }
    assert aemter.buergermeister_runden(je_person) == {"svs"}


def test_der_amtsausschuss_mit_amtsdirektorin_ist_keine_runde():
    # Amtsportal: Amtsdirektorin und Amtsvorsteher im selben Ausschuss — beides
    # Spitzenämter, aber keine zwei Bürgermeister.
    je_person = {"lind": [_mit("haf", "Amtsdirektorin")], "vorst": [_mit("haf", "Amtsvorsteher")]}
    assert aemter.buergermeister_runden(je_person) == set()


def test_nur_in_der_runde_ist_kein_amt():
    assert aemter.aus_mitgliedschaften([_mit("svs", "Bürgermeister")], runden={"svs"}) == []


def test_mit_eigenem_beleg_bleibt_das_amt():
    mits = [_mit("svs", "Bürgermeisterin"), _mit("ha", "Bürgermeisterin")]
    assert [a["amt"] for a in aemter.aus_mitgliedschaften(mits, runden={"svs"})] == ["Bürgermeisterin"]


def test_der_profilbau_kennt_die_runden():
    import inspect
    import s3personen
    assert "aemter.buergermeister_runden(" in inspect.getsource(s3personen)


def test_die_amtsdirektorin_in_einer_runde_behaelt_ihr_amt():
    # Amtsportal: die Amtsdirektorin sitzt nur im Haupt- und Finanzausschuss, neben
    # den Bürgermeistern der Amtsgemeinden. Die Runde fängt nur Bürgermeister.
    mits = [_mit("haf", "Amtsdirektorin", stadt="Amt Lindenmark")]
    assert [a["amt"] for a in aemter.aus_mitgliedschaften(mits, runden={"haf"})] == ["Amtsdirektorin"]
