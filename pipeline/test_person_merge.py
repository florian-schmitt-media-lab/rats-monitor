"""Tests fuer person_merge.merge_persons — die transparente Cross-Kommune-
Zusammenfuehrung. Verifiziert Verhalten ueber die oeffentliche Schnittstelle:
Gruppen, Confidence, Grundlage (basis) und Soft-Hinweise (possible_matches)."""
from person_merge import merge_persons, assign_canonical_ids


def P(pid, name, fraktion=None, slug=None, **extra):
    slug = slug or pid.split(":")[0]
    return {"id": pid, "slug": slug, "stadt": slug.title(), "name": name,
            "fraktion": fraktion, "quelle": "session", "source_id": pid.split(":")[1],
            "detail_url": None, **extra}


def _group_of(groups, pid):
    for g in groups:
        if any(m["id"] == pid for m in g["members"]):
            return g
    raise AssertionError(f"{pid} in keiner Gruppe")


def test_same_name_same_fraktion_across_kommunen_merges_medium():
    persons = [
        P("lkos:1", "Anna Weber", "CDU"),
        P("melle:2", "Herr Anna Weber", "CDU"),
    ]
    groups = merge_persons(persons)
    assert len(groups) == 1
    g = groups[0]
    assert {m["id"] for m in g["members"]} == {"lkos:1", "melle:2"}
    assert g["confidence"] == "medium"
    assert "CDU" in g["basis"]


def test_same_name_different_fraktion_stays_split_with_softhint():
    persons = [
        P("lkos:1", "Anna Weber", "CDU"),
        P("melle:2", "Anna Weber", "SPD"),   # gleicher Name, andere Fraktion
    ]
    groups = merge_persons(persons)
    assert len(groups) == 2               # NICHT gemergt
    for g in groups:
        assert g["confidence"] is None
        assert len(g["possible_matches"]) == 1   # zeigt auf die andere Person


def test_same_name_missing_fraktion_stays_split():
    persons = [
        P("lkos:1", "Anna Weber", "CDU"),
        P("melle:2", "Anna Weber", None),   # keine Fraktion -> kein Auto-Merge
    ]
    groups = merge_persons(persons)
    assert len(groups) == 2
    assert all(g["possible_matches"] for g in groups)


def test_force_split_prevents_auto_merge():
    persons = [
        P("lkos:1", "Anna Weber", "CDU"),
        P("melle:2", "Anna Weber", "CDU"),   # wuerde sonst mergen
    ]
    groups = merge_persons(persons, overrides={"force_split": [["lkos:1", "melle:2"]]})
    assert len(groups) == 2


def test_force_same_merges_despite_different_name():
    persons = [
        P("lkos:1", "Anna Weber", "CDU"),
        P("melle:2", "Anna Weber-Schmidt", "CDU"),  # anderer Name -> kein Auto-Merge
    ]
    auto = merge_persons(persons)
    assert len(auto) == 2
    forced = merge_persons(persons, overrides={"force_same": [["lkos:1", "melle:2"]]})
    assert len(forced) == 1
    assert forced[0]["confidence"] == "manual"


def test_strong_signal_email_merges_high_even_across_fraktion():
    persons = [
        P("lkos:1", "Anna Weber", "CDU", email="a.weber@example.org"),
        P("melle:2", "Anna Weber", "SPD", email="A.Weber@example.org"),  # andere Fraktion
    ]
    groups = merge_persons(persons)
    assert len(groups) == 1
    assert groups[0]["confidence"] == "high"
    assert "E-Mail" in groups[0]["basis"]


def test_confidence_reports_weakest_link_not_strongest():
    # A(CDU) haengt nur per Name+Fraktion an B; B teilt E-Mail mit C(SPD). Die
    # Gruppe darf sich NICHT als "high/E-Mail" ausgeben, obwohl A nur medium
    # dranhaengt -> ehrliche Confidence = schwaechste (Bruecken-)Kante = medium.
    persons = [
        P("os:1", "Anna Weber", "CDU"),
        P("os:2", "Anna Weber", "CDU", email="x@e.de"),
        P("me:3", "Anna Weber", "SPD", email="x@e.de"),
    ]
    groups = merge_persons(persons)
    assert len(groups) == 1                     # alle drei in EINER Gruppe
    assert groups[0]["confidence"] == "medium"  # nicht "high"
    assert "Fraktion" in groups[0]["basis"] or "Name" in groups[0]["basis"]


def test_pure_strong_signal_group_stays_high():
    # Ohne schwache Kante bleibt eine reine E-Mail-Gruppe high.
    persons = [
        P("os:1", "Anna Weber", "CDU", email="x@e.de"),
        P("me:2", "Anna Weber", "SPD", email="x@e.de"),
    ]
    assert merge_persons(persons)[0]["confidence"] == "high"


def test_none_override_sections_do_not_crash():
    # Leere YAML-Sektionen (force_same:) laden als None -> darf nicht ueber None iterieren.
    groups = merge_persons([P("os:1", "Solo", "CDU")],
                           overrides={"force_same": None, "force_split": None})
    assert len(groups) == 1


def test_single_identity_is_its_own_group():
    groups = merge_persons([P("melle:2", "Solo Person", "FDP")])
    assert len(groups) == 1
    assert groups[0]["confidence"] is None
    assert groups[0]["basis"] == "Einzelquelle"
    assert groups[0]["possible_matches"] == []


def test_output_is_deterministic_regardless_of_input_order():
    a = P("lkos:1", "Anna Weber", "CDU")
    b = P("melle:2", "Bea Klar", "SPD")
    g1 = merge_persons([a, b])
    g2 = merge_persons([b, a])
    assert [g["anchor"] for g in g1] == [g["anchor"] for g in g2]


def test_registry_ids_are_deterministic_and_stable():
    persons = [P("lkos:1", "Anna Weber", "CDU"), P("melle:2", "Bea Klar", "SPD")]
    r1 = assign_canonical_ids(merge_persons(persons), {})
    r2 = assign_canonical_ids(merge_persons(persons), {})
    assert r1 == r2                                   # deterministisch
    r3 = assign_canonical_ids(merge_persons(persons), r1)
    assert r3 == r1                                   # stabil bei Re-Run
    assert all(v.startswith("p-") for v in r1.values())


def test_split_does_not_reuse_same_canonical_id():
    # Regression (Review Bug 1): war ein Merge erst zusammengefuehrt und wird
    # spaeter getrennt, duerfen die zwei Profile NICHT dieselbe canonical_id
    # (und damit dieselbe Datei) bekommen.
    a = P("lkos:1", "Anna Weber", "CDU")
    b = P("melle:2", "Anna Weber", "CDU")
    r0 = assign_canonical_ids(merge_persons([a, b]), {})   # gemergt -> eine id
    assert len(set(r0.values())) == 1
    cid1 = r0["lkos:1"]
    groups = merge_persons([a, b], overrides={"force_split": [["lkos:1", "melle:2"]]})
    assert len(groups) == 2
    r1 = assign_canonical_ids(groups, r0)
    assert len(set(r1.values())) == 2                      # keine Kollision
    assert r1["lkos:1"] != r1["melle:2"]
    assert cid1 in r1.values()                             # eine Seite behaelt die id


def test_force_split_not_defeated_by_transitive_union():
    # Regression (Review Bug 2): A und C sind per force_split getrennt; ein
    # Brueckenknoten B (gleiche E-Mail wie C, gleiche Fraktion wie A) darf A und
    # C NICHT transitiv wieder zusammenfuehren.
    a = P("lkos:1", "Anna Weber", "CDU")
    b = P("melle:2", "Anna Weber", "CDU", email="x@y.de")
    c = P("gmh:3", "Anna Weber", "CDU", email="x@y.de")
    groups = merge_persons([a, b, c], overrides={"force_split": [["lkos:1", "gmh:3"]]})

    def grp(pid):
        return next(g for g in groups if any(m["id"] == pid for m in g["members"]))

    assert grp("lkos:1") is not grp("gmh:3")


def test_registry_reuses_existing_id_when_group_grows():
    base = P("lkos:1", "Anna Weber", "CDU")
    r0 = assign_canonical_ids(merge_persons([base]), {})
    cid = r0["lkos:1"]
    persons = [base, P("melle:2", "Anna Weber", "CDU")]  # zweite Person mergt hinzu
    r1 = assign_canonical_ids(merge_persons(persons), r0)
    assert r1["lkos:1"] == cid                  # bestehende id bleibt
    assert r1["melle:2"] == cid                       # neue Person erbt sie


# --- Dieselbe Person über Portale (seit 2026-09-29) -----------------------
# Die Fraktionsangabe ist je Portal anders geschrieben: „FDP-Fraktion" im
# Kreistag, „FDP" im Gemeinderat. Der wörtliche Vergleich trennte deshalb Alois
# Diekamp in zwei Profile. Dieselbe Partei trägt aber nur, wo ein Mandat im
# anderen enthalten ist (Kreis und Gemeinde, Samtgemeinde und Mitgliedsgemeinde):
# gewählt wird man nur, wo man wohnt, zwei Gemeinderäte nebeneinander sind zwei
# Menschen. Bernd Norkamp (CDU) sitzt in Beekdorf und in Binsenstedt: zwei.

def test_gleiche_partei_in_kreis_und_gemeinde_fuehrt_zusammen():
    groups = merge_persons([
        P("lkos:3", "Alois Diekamp", "FDP-Fraktion", gebiet="Osnabrück"),
        P("badlaer:4", "Alois Diekamp", "FDP", gebiet="Osnabrück"),
        P("lkos:5", "Christoph Carstens", "CDU-Fraktion", gebiet="Osnabrück"),
        P("bersenbrueck:6", "Christoph Carstens", "CDU Fraktion", gebiet="Osnabrück"),
    ])
    assert len(groups) == 2
    assert all(g["confidence"] == "medium" for g in groups)


def test_fraktionslos_mit_partei_zaehlt_die_partei():
    """Ein Mitglied steht im Kreistag unter „Fraktionslos" mit Partei CDU, im
    Rat einer Gemeinde des Kreises in der „CDU Fraktion": derselbe Mensch."""
    groups = merge_persons([
        P("lkos:1", "Henrike Saathoff", "Fraktionslos", partei="CDU", gebiet="Osnabrück"),
        P("bersenbrueck:2", "Henrike Saathoff", "CDU Fraktion", gebiet="Osnabrück"),
    ])
    assert len(groups) == 1


def test_gleiche_partei_in_zwei_nachbargemeinden_bleibt_getrennt():
    groups = merge_persons([
        P("musterbeek:1", "Bernd Paulsen", "CDU Beekdorf", gebiet="Nordfriesland"),
        P("allrisneta:2", "Bernd Norkamp", "CDU", gebiet="Küstenkreis"),
    ])
    assert len(groups) == 2


def test_kreisfreie_stadt_liegt_nicht_im_landkreis():
    groups = merge_persons([
        P("oparla:1", "Anna Weber", "SPD", gebiet="Osnabrück"),
        P("lkos:2", "Anna Weber", "SPD-Fraktion", gebiet="Osnabrück"),
    ])
    assert len(groups) == 2


def test_eine_gruppe_ist_keine_partei():
    groups = merge_persons([
        P("allrisa:1", "Anna Weber", "Gruppe FDP/Bürgerliste", gebiet="Kreis Musterau"),
        P("mustergrund:2", "Anna Weber", "FDP", gebiet="Kreis Musterau"),
        P("lkmusterau:3", "Anna Weber", "Fraktionslos", gebiet="Kreis Musterau"),
        P("lkmusterau:4", "Anna Weber", None, gebiet="Kreis Musterau"),
    ])
    assert len(groups) == 4


def test_zwei_parteien_in_einer_angabe_zaehlen_nicht():
    groups = merge_persons([
        P("allrisnetb:1", "Anna Weber", "CDU/FDP", gebiet="Kreis Eschental"),
        P("allrisnetf:2", "Anna Weber", "CDU", gebiet="Kreis Eschental"),
    ])
    assert len(groups) == 2


# Ein Zweckverband listet die Bürgermeister seiner Mitgliedsgemeinden, auch
# fremder Ämter: die Bürgermeisterin einer Gemeinde steht in zwei Nachbarämtern
# NUR als Verbandsvertreterin.

# So ein Gast-Eintrag gehört zur einen Person gleichen Namens im Gebiet, die dort
# ein eigenes Mandat hat; gibt es zwei, bleibt er für sich.

def test_verbandsvertreterin_gehoert_zu_ihrem_heimatmandat():
    groups = merge_persons([
        P("allrisc:1", "Gerda Hollmann", "CDU-Fraktion", gebiet="Kreis Eschental"),
        P("moorwiesen:2", "Gerda Hollmann", "CDU", gebiet="Kreis Eschental", nur_verband=True),
        P("allrisnete:3", "Gerda Hollmann", None, gebiet="Kreis Eschental", nur_verband=True),
    ])
    assert len(groups) == 1
    assert groups[0]["confidence"] == "medium"


def test_verbandseintrag_bei_zwei_heimatmandaten_bleibt_fuer_sich():
    groups = merge_persons([
        P("allrisc:1", "Anna Weber", "CDU-Fraktion", gebiet="Kreis Eschental"),
        P("allrisnetb:2", "Anna Weber", "SPD", gebiet="Kreis Eschental"),
        P("moorwiesen:3", "Anna Weber", None, gebiet="Kreis Eschental", nur_verband=True),
    ])
    assert len(groups) == 3


def test_verbandseintrag_im_anderen_gebiet_bleibt_fuer_sich():
    groups = merge_persons([
        P("allrisc:1", "Anna Weber", "CDU-Fraktion", gebiet="Kreis Eschental"),
        P("musterbeek:2", "Anna Weber", None, gebiet="Nordfriesland", nur_verband=True),
    ])
    assert len(groups) == 2


def test_jede_verschachtelte_kommune_hat_ein_gebiet():
    """Die Verschachtelung ist von Hand gepflegt; ein Tippfehler im Slug
    schaltete den Merge still ab."""
    import person_merge, summary_prompt
    for kind, eltern in person_merge.LIEGT_IN.items():
        assert kind in summary_prompt.GEBIETE
        assert eltern in summary_prompt.GEBIETE
        assert summary_prompt.GEBIETE[kind] == summary_prompt.GEBIETE[eltern]


def test_jede_kommune_im_kreisgebiet_ist_verschachtelt_oder_kreisfrei():
    """Die Umkehrung: eine neue Kommune in einem Gebiet mit Kreistag muss in
    LIEGT_IN stehen, sonst merged sie nur über den wörtlichen Fraktionsstring."""
    import person_merge, summary_prompt
    import scrape_incremental as SI
    registriert = {s for reg in SI._REGISTRIES for s in reg}
    kreise = {"lkos", "lkaurich"}
    kreisfrei = {"wilhelmshaven"}
    gebiete = {summary_prompt.GEBIETE[k] for k in kreise}
    fehlt = [s for s, g in summary_prompt.GEBIETE.items()
             if s in registriert and g in gebiete
             and s not in kreise | kreisfrei and s not in person_merge.LIEGT_IN]
    assert fehlt == []


def test_verbandseintrag_mit_anderer_partei_bleibt_fuer_sich():
    """Review 2026-09-29: 2c prüfte die Partei des Gast-Eintrags nicht."""
    groups = merge_persons([
        P("allrisnetb:1", "Otto Quelert", "SPD", gebiet="Kreis Eschental"),
        P("moorwiesen:2", "Otto Quelert", "CDU", gebiet="Kreis Eschental", nur_verband=True),
    ])
    assert len(groups) == 2


def test_gleicher_fraktionsstring_in_zwei_nachbarkommunen_bleibt_getrennt():
    """Zwei gleichnamige CDU-Mitglieder, eines in einer Gemeindevertretung,
    das andere in der Stadtvertretung nebenan: gewählt wird man nur, wo man
    wohnt. Der wörtlich gleiche Fraktionsstring allein führte die beiden
    zusammen."""
    groups = merge_persons([
        P("musterland:1", "Kai Lorenzen", "CDU", gebiet="Nordfriesland"),
        P("musterhafen:2", "Kai Lorenzen", "CDU", gebiet="Nordfriesland"),
    ])
    assert len(groups) == 2


def test_jede_kommune_liegt_in_oder_ist_bewusst_ohne_kreis():
    # Ohne `LIEGT_IN`-Eintrag bleibt ein Kreistagsmitglied mit anders
    # geschriebener Fraktion ein zweites Profil, und kein Wächter sieht es
    # (docs/abdeckung-pruefen.md). Eine neue Kommune muss sich hier entscheiden.
    import person_merge
    from scrape_stammdaten import ALL_SLUGS
    eltern = set(person_merge.LIEGT_IN.values())
    offen = [s for s in ALL_SLUGS if s not in person_merge.LIEGT_IN
             and s not in eltern and s not in person_merge.OHNE_KREIS]
    assert offen == []
