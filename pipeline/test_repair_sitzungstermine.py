"""Einmal-Reparatur der Sitzungs-Anfangszeiten — die reine Aufbereitung.

Die Netz-Shells der Adapter bleiben ungetestet (Repo-Konvention); geprüft wird,
was aus einem Listing an `patch_termin` weitergereicht wird.
"""
import repair_sitzungstermine as REP
import scrape_stammdaten as SS


CFG = {"slug": "melle", "stadt": "Melle"}


def test_listing_wird_zur_fix_karte():
    fixes = REP.fixes_aus_listing(CFG, [
        {"source_id": "9404", "uhrzeit": "16:30 Uhr", "ort": "Gemeindehaus, Kohlbrink 2"},
    ])

    assert fixes == {"melle:9404": {"uhrzeit": "16:30 Uhr",
                                    "ort": "Gemeindehaus, Kohlbrink 2"}}


def test_sitzung_ohne_jede_angabe_faellt_raus():
    """Eine OParl-Meeting-Liste trägt keinen Ort, manche Termine gar keine Zeit.
    Ein Eintrag ohne beides hat nichts zu patchen."""
    fixes = REP.fixes_aus_listing(CFG, [
        {"source_id": "1", "uhrzeit": None, "ort": None},
        {"source_id": "2", "uhrzeit": "2026-10-28T19:30:00+01:00", "ort": None},
        {"uhrzeit": "18:00"},                      # ohne source_id -> nicht zuordenbar
    ])

    assert list(fixes) == ["melle:2"]


def test_jede_kommune_hat_einen_kalenderweg():
    """Sonst liefe die Reparatur für eine Kommune still ins Leere."""
    assert all(REP._weg(cfg) is not None for cfg in REP.alle_kommunen())
    # Die Zahl kommt aus den Registries, nicht aus einer Konstante: sonst ist
    # der Test nach jeder neuen Kommune rot, ohne dass etwas kaputt waere.
    # Er soll pruefen, dass KEINE Kommune fehlt — nicht, wie viele es gerade sind.
    assert len(REP.alle_kommunen()) == len(SS.ALL_SLUGS)


def test_listing_reicht_die_plan_markierung_an_patch_termin(monkeypatch):
    """Ein Termine-Listing, das den Plan auch nach der Sitzung führt
    (`uhrzeit_quelle`): mit der Markierung füllt `patch_termin` die Lücken auf
    der Viertelstunde, verwirft die Ist-Zeit und lässt jeden Bestand stehen."""
    from datetime import date

    import s3sitzungen
    from fake_gcs import FakeBucket

    cfg = {"slug": "musterstadt", "stadt": "Musterstadt"}
    listing = [
        {"source_id": "a", "gremium": "Rat", "sitzungsdatum": "2026-08-20",
         "uhrzeit": "2026-08-20T19:00:00", "uhrzeit_quelle": "plan_viertel"},
        {"source_id": "b", "gremium": "Bauausschuss", "sitzungsdatum": "2026-08-21",
         "uhrzeit": "2026-08-21T16:05:00", "uhrzeit_quelle": "plan_viertel"},
        {"source_id": "c", "gremium": "Schulausschuss", "sitzungsdatum": "2026-08-22",
         "uhrzeit": "2026-08-22T19:00:00", "uhrzeit_quelle": "plan_viertel"},
    ]
    ids = list(REP.fixes_aus_listing(cfg, listing))
    # Der Bestand entstand vor den Sitzungen (Plan 18:30 aus dem Kalender-Lauf).
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 8, 11))
    fake = FakeBucket()
    s3sitzungen.merge_new(fake, [
        {"id": ids[0], "slug": "musterstadt", "sitzungsdatum": "2026-08-20", "dokumente": []},
        {"id": ids[1], "slug": "musterstadt", "sitzungsdatum": "2026-08-21", "dokumente": []},
        {"id": ids[2], "slug": "musterstadt", "sitzungsdatum": "2026-08-22", "dokumente": [],
         "uhrzeit": "18:30"}])
    monkeypatch.setattr(s3sitzungen, "_heute", lambda: date(2026, 10, 6))

    n = s3sitzungen.patch_termin(fake, REP.fixes_aus_listing(cfg, listing))

    idx = {e["id"]: e.get("uhrzeit") for e in s3sitzungen.load_index(fake)}
    assert n == 1
    assert idx == {ids[0]: "19:00", ids[1]: None, ids[2]: "18:30"}
