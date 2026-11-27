"""Der Wochenjob schreibt die Mitgliedschafts-Historie — und nur, wo er gescrapt hat.

Die Historie ist ADDITIV und nicht zurückzunehmen: ein einmal eingetragenes
„vermisst seit" bleibt stehen. Ein Lauf, in dem eine Kommune leer geliefert hat,
schriebe deshalb eine Massen-Abwahl, die kein späterer Lauf mehr heilt. Es gibt
also zwei Bremsen davor, und beide müssen VOR dem Schreiben greifen:

1. `entscheide`: eine ausgefallene Kommune mit live Bestand und ohne frischen
   Stand -> nichts (seit 2026-09-28 hält eine mit Stand ihren letzten Stand).
2. `mitgliedschafts_historie.pruefe_leerlauf`: ein Slug, dessen Bestand
   verdächtig geschrumpft ist, gilt als ausgefallen. Das ist das eigene Leer-Signal dieser
   Pipeline (CLAUDE.md: „ein stiller Ausfall wirft nichts"); der Deadman kennt
   nur „geworfen oder nicht", und ein umgebautes RIS liefert Status 200 mit null
   Zeilen.

Und die Reihenfolge zählt: der Schnappschuss muss gezogen werden, SOLANGE die
Datenbankverbindung offen ist und NACHDEM die canonical_ids geschrieben sind,
sonst wäre `person_ref` einen Lauf alt.
"""
import build_personen_all as PA
import mitgliedschafts_historie as mh


class _Spion:
    """Merkt sich, was der Lauf in welcher Reihenfolge angefasst hat."""

    def __init__(self):
        self.schritte = []

    def haenge(self, name):
        def f(*a, **kw):
            self.schritte.append(name)
            return {} if name == "merge_nach_gcs" else None
        return f


def _praepariere(monkeypatch, spion, *, healthy=True, verdaechtig=(), staende=None,
                 gremien_live=None):
    monkeypatch.setattr(PA.scrape_stammdaten, "scrape_slug", lambda s: None)
    monkeypatch.setattr(PA, "WIEDERHOLUNG_PAUSE", 0)
    # Nie die lokale ratsmonitor.db: der Lauf löscht dort Zeilen ausgefallener Kommunen.
    _orig = PA.store.connect
    monkeypatch.setattr(PA.store, "connect", lambda *a, **k: _orig(":memory:"))
    monkeypatch.setattr(PA, "baue_profile",
                        lambda *a, **kw: {"profiles": [{"canonical_id": "p1"}] if healthy else [],
                                          "registry": {}, "index": []})
    monkeypatch.setattr(PA.BPI, "_load_overrides", lambda: {})
    monkeypatch.setattr(PA.BPI, "_write_local", lambda *a, **kw: None)
    monkeypatch.setattr(PA.BPI, "_write_s3", spion.haenge("profile"))
    monkeypatch.setattr(PA.person_changes, "publiziere", spion.haenge("aenderungen"))
    monkeypatch.setattr(PA.scrape_stammdaten, "refresh_index_to_s3", spion.haenge("gremien"))
    monkeypatch.setattr(PA.healthcheck, "ping_success", spion.haenge("ping"))
    monkeypatch.setattr(PA.healthcheck, "ping_fail", spion.haenge("ping_fail"))
    monkeypatch.setattr(PA.s3util, "get_client", lambda: object())
    monkeypatch.setattr(PA.s3util, "get_json", lambda s3, key, default=None: gremien_live or {})
    monkeypatch.setattr(PA.mh, "lade", lambda s3: mh.leer())
    monkeypatch.setattr(PA.mh, "pruefe_leerlauf", lambda alt, snap: list(verdaechtig))
    monkeypatch.setattr(PA.mh, "merge_nach_gcs", spion.haenge("merge_nach_gcs"))
    monkeypatch.setattr(PA.gremien_besetzung, "schreibe", spion.haenge("besetzung"))
    monkeypatch.setattr(PA.stand, "lade", lambda s3, slug: (staende or {}).get(slug))
    monkeypatch.setattr(PA.stand, "schreibe", spion.haenge("stand"))
    monkeypatch.setattr(PA.abdeckung, "waechter", spion.haenge("abdeckung"))
    monkeypatch.setattr(PA.abdeckung, "halte_melden", spion.haenge("halte_mail"))
    monkeypatch.setattr(PA.raete, "schreibe", spion.haenge("raete"))


def test_der_gesunde_lauf_schreibt_erst_die_historie_dann_ihre_ableitung(monkeypatch):
    spion = _Spion()
    _praepariere(monkeypatch, spion)
    PA.run(["melle"], to_s3=True, run_ts="2026-09-28")
    # Die Historie ist die Wahrheit, die Besetzung nur ihre Ableitung — also in
    # dieser Reihenfolge. Der Stand für den nächsten Lauf nach allen Artefakten,
    # der Ping am Ende, damit ein Wurf davor den Deadman auslöst.
    assert spion.schritte.index("merge_nach_gcs") < spion.schritte.index("besetzung")
    assert spion.schritte.index("profile") < spion.schritte.index("stand")
    # Gemessen wird, was veröffentlicht ist: nach gremien.json und den Profilen.
    assert spion.schritte.index("gremien") < spion.schritte.index("abdeckung")
    assert spion.schritte.index("profile") < spion.schritte.index("abdeckung")
    # raete.json nach dem Index (Mandatsträger-Seite).
    assert spion.schritte.index("profile") < spion.schritte.index("raete")
    assert spion.schritte[-1] == "ping"


def test_ein_lauf_ohne_profile_schreibt_nichts_und_meldet_sofort(monkeypatch):
    spion = _Spion()
    _praepariere(monkeypatch, spion, healthy=False)
    PA.run(["melle"], to_s3=True, run_ts="2026-09-28")
    # Der Scrape war gut, nur der Build nicht: sein Stand bleibt als Rückfall.
    assert spion.schritte == ["stand", "ping_fail"]


def test_eine_leerlieferung_ohne_frischen_stand_haelt_den_lauf_an(monkeypatch):
    # Nicht nur die Historie: dieselbe Leerlieferung riss bisher auch
    # gremien.json und den Personen-Index mit, nur eben ohne Spur, weil beide
    # überschreibbar sind. Ohne Stand zum Zurückfallen hält der Wächter alles an.
    spion = _Spion()
    _praepariere(monkeypatch, spion, verdaechtig=("melle",),
                 gremien_live={"melle": [{"name": "Rat"}]})
    PA.run(["melle"], to_s3=True, run_ts="2026-09-28")
    assert spion.schritte == ["ping_fail"]


def test_ohne_gcs_bleibt_es_beim_lokalen_schreiben(monkeypatch):
    spion = _Spion()
    _praepariere(monkeypatch, spion)
    PA.run(["melle"], to_s3=False, run_ts="2026-09-28")
    assert spion.schritte == []


# --- Letzten Stand halten, an einer echten DB -----------------------------

def test_eine_gesperrte_kommune_behaelt_ihren_stand_und_der_rest_wird_neu(monkeypatch):
    """Florians Entscheidung 2026-09-28: Bramsche sperrt, Melle läuft. Bramsches
    Mandatsträger stehen weiter im Index (aus dem Stand der Vorwoche), Melle
    kommt frisch; Journal, Besetzung, gremien.json und der neue Stand sehen
    nur Melle, und die Mail kommt sofort (/fail)."""
    import store
    import stammdaten_stand as ST

    def _kommune(conn, slug, stadt, name, run_ts):
        store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                    "source_id": "g1", "name": "Rat", "art": "Rat"})
        store.upsert_person(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                   "source_id": "1", "name": name,
                                   "nachname": name.split()[-1], "fraktion": "CDU",
                                   "first_seen": run_ts, "last_seen": run_ts})
        store.upsert_mitgliedschaft(conn, slug, f"{slug}:1", f"{slug}:g1", "Ratsmitglied",
                                    first_seen=run_ts, last_seen=run_ts)
        conn.commit()

    vorwoche = store.connect(":memory:")
    store.init_db(vorwoche)
    _kommune(vorwoche, "bramsche", "Bramsche", "Berta Brams", "2026-09-21")
    stand_bramsche = ST.exportiere(vorwoche, "bramsche", "2026-09-21")

    db = store.connect(":memory:")
    store.init_db(db)

    class _Conn:   # run() schließt die Verbindung, der Test liest danach noch
        def __getattr__(self, name):
            return getattr(db, name)

        def close(self):
            pass

    def scrape(slug):
        if slug == "bramsche":
            raise RuntimeError("Zu viele Zugriffe aus Ihrem Netzwerk")
        _kommune(db, "melle", "Melle", "Anna Melle", "2026-09-28")

    spion = _Spion()
    _praepariere(monkeypatch, spion, staende={"bramsche": stand_bramsche})
    monkeypatch.setattr(PA.scrape_stammdaten, "scrape_slug", scrape)
    monkeypatch.setattr(PA.store, "connect", lambda *a, **k: _Conn())
    monkeypatch.setattr(PA, "baue_profile", _echter_bau)
    gesehen = {}
    monkeypatch.setattr(PA.mh, "lauf_snapshot",
                        lambda conn, slugs, run_ts: gesehen.setdefault("journal", list(slugs))
                        and {"run_ts": run_ts, "slugs": {}})
    monkeypatch.setattr(PA.scrape_stammdaten, "refresh_index_to_s3",
                        lambda ok: gesehen.setdefault("gremien", list(ok)))
    monkeypatch.setattr(PA.stand, "schreibe", lambda s3, doc: gesehen.setdefault(
        "stand", []).append(doc["slug"]))
    monkeypatch.setattr(PA.healthcheck, "ping_fail",
                        lambda name, text: gesehen.setdefault("fail", text))

    res = PA.run(["melle", "bramsche"], to_s3=True, run_ts="2026-09-28")

    assert sorted(e["name"] for e in res["index"]) == ["Anna Melle", "Berta Brams"]
    assert gesehen["journal"] == ["melle"]
    assert gesehen["gremien"] == ["melle"]
    assert gesehen["stand"] == ["melle"]
    assert "bramsche" in gesehen["fail"]
    assert "profile" in spion.schritte


def _echter_bau(conn, existing_registry=None, overrides=None):
    import build_personen_index as BPI
    return BPI.baue(conn, existing_registry=existing_registry, overrides={})


def test_ein_blockierter_lauf_legt_trotzdem_die_staende_der_gesunden_ab(monkeypatch):
    # Sonst entstünde im ersten Lauf nach dem Deploy nie ein Stand, sobald eine
    # Kommune mit Bestand blockiert, und der Mechanismus käme nie in Gang.
    spion = _Spion()
    _praepariere(monkeypatch, spion, gremien_live={"bramsche": [{"name": "Rat"}]})

    def scrape(slug):
        if slug == "bramsche":
            raise RuntimeError("502 NO_HOST_CONNECTION")
    monkeypatch.setattr(PA.scrape_stammdaten, "scrape_slug", scrape)
    exportiert = []
    monkeypatch.setattr(PA.stand, "exportiere",
                        lambda conn, slug, run_ts: exportiert.append(slug) or {"slug": slug})
    PA.run(["melle", "bramsche"], to_s3=True, run_ts="2026-09-28")
    assert exportiert == ["melle"]
    assert spion.schritte == ["stand", "ping_fail"]


def test_eine_verdaechtige_kommune_mit_frischem_stand_faellt_auf_ihn_zurueck(monkeypatch):
    spion = _Spion()
    _praepariere(monkeypatch, spion, verdaechtig=("bramsche",),
                 staende={"bramsche": {"slug": "bramsche", "run_ts": "2026-09-21"}},
                 gremien_live={"bramsche": [{"name": "Rat"}]})
    geladen, ok_gesehen = [], {}
    monkeypatch.setattr(PA.stand, "rehydriere", lambda conn, doc: geladen.append(doc["slug"]) or 3)
    monkeypatch.setattr(PA.stand, "exportiere", lambda conn, slug, run_ts: {"slug": slug})
    monkeypatch.setattr(PA.gremien_besetzung, "schreibe",
                        lambda s3, stand, slugs: ok_gesehen.setdefault("besetzung", list(slugs)))
    PA.run(["melle", "bramsche"], to_s3=True, run_ts="2026-09-28")
    assert geladen == ["bramsche"]
    assert ok_gesehen["besetzung"] == ["melle"]
    assert "profile" in spion.schritte and spion.schritte[-1] == "ping_fail"


def test_ein_veralteter_stand_haelt_den_lauf_an(monkeypatch):
    # Acht Wochen Ausfall: ein immer älterer Stand ist keine Auskunft mehr.
    spion = _Spion()
    _praepariere(monkeypatch, spion,
                 staende={"bramsche": {"slug": "bramsche", "run_ts": "2026-07-01"}})

    def scrape(slug):
        if slug == "bramsche":
            raise RuntimeError("gesperrt")
    monkeypatch.setattr(PA.scrape_stammdaten, "scrape_slug", scrape)
    monkeypatch.setattr(PA.stand, "exportiere", lambda conn, slug, run_ts: {"slug": slug})
    PA.run(["melle", "bramsche"], to_s3=True, run_ts="2026-09-28")
    assert "profile" not in spion.schritte and spion.schritte[-1] == "ping_fail"


# --- Abdeckungs-Halt: Rat oder Spitzenamt fällt neu weg -------------------

def _halte_szenario(monkeypatch, *, stand_frisch=True, voll=True, subset_kaputt=False,
                    mit_kreis=False, stand_befunde=(), alle_gehalten=False):
    """Bramsche hatte letzte Woche einen Rat; dieser Scrape liefert nur noch
    einen Ausschuss (umgebautes RIS). Melle läuft normal."""
    import abdeckung
    import store
    import stammdaten_stand as ST

    def _kommune(conn, slug, stadt, name, run_ts, gremium="Rat", art="Rat", pid="1"):
        store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                    "source_id": "g1", "name": gremium, "art": art})
        store.upsert_person(conn, {"slug": slug, "stadt": stadt, "quelle": "session",
                                   "source_id": pid, "name": name,
                                   "nachname": name.split()[-1], "fraktion": "CDU",
                                   "first_seen": run_ts, "last_seen": run_ts})
        store.upsert_mitgliedschaft(conn, slug, f"{slug}:{pid}", f"{slug}:g1", "Ratsmitglied",
                                    first_seen=run_ts, last_seen=run_ts)
        conn.commit()

    vorwoche = store.connect(":memory:")
    store.init_db(vorwoche)
    _kommune(vorwoche, "bramsche", "Bramsche", "Berta Brams", "2026-09-21")
    stand_bramsche = ST.exportiere(vorwoche, "bramsche",
                                   "2026-09-21" if stand_frisch else "2026-07-01")
    if stand_befunde is not None:
        stand_bramsche["befunde"] = list(stand_befunde)
    staende = {"bramsche": stand_bramsche}
    if alle_gehalten:
        _kommune(vorwoche, "melle", "Melle", "Anna Melle", "2026-09-21")
        staende["melle"] = {**ST.exportiere(vorwoche, "melle", "2026-09-21"), "befunde": []}
    if mit_kreis:
        # Berta sitzt auch im Kreistag: EIN Profil über beide Portale, dessen
        # canonical_id am kleinsten Mitglied hängt (bramsche:1).
        _kommune(vorwoche, "lkos", "Landkreis Osnabrück", "Berta Brams", "2026-09-21")
        erwartet = {p["name"]: p["canonical_id"]
                    for p in _echter_bau(vorwoche)["profiles"]}["Berta Brams"]

    db = store.connect(":memory:")
    store.init_db(db)

    class _Conn:
        def __getattr__(self, name):
            return getattr(db, name)

        def close(self):
            pass

    def scrape(slug):
        if slug == "bramsche":
            # Der umgebaute Rat fehlt, und mit ihm Berta.
            _kommune(db, "bramsche", "Bramsche",
                     "Bernd Anders" if mit_kreis else "Berta Brams", "2026-09-28",
                     gremium="Hauptausschuss", art="Ausschuss", pid="2" if mit_kreis else "1")
        elif slug == "lkos":
            _kommune(db, "lkos", "Landkreis Osnabrück", "Berta Brams", "2026-09-28")
        elif alle_gehalten:
            _kommune(db, "melle", "Melle", "Anna Melle", "2026-09-28",
                     gremium="Hauptausschuss", art="Ausschuss")
        else:
            _kommune(db, "melle", "Melle", "Anna Melle", "2026-09-28")

    gesund = {s: {"run_ts": "2026-09-21", "messung": {"raete": 1}, "befunde": ["spitzenamt_fehlt"]}
              for s in ("melle", "bramsche", "lkos")}
    abdeckung_stand = {"v": 1, "slugs": gesund}

    spion = _Spion()
    _praepariere(monkeypatch, spion, staende=staende)
    monkeypatch.setattr(PA.s3util, "get_json", lambda s3, key, default=None:
                        abdeckung_stand if key == abdeckung.STAND_KEY else (default or {}))
    monkeypatch.setattr(PA.scrape_stammdaten, "scrape_slug", scrape)
    monkeypatch.setattr(PA.store, "connect", lambda *a, **k: _Conn())
    monkeypatch.setattr(PA, "baue_profile", _echter_bau)
    monkeypatch.setattr(PA.abdeckung, "ist_voll_lauf", lambda *a, **kw: voll)
    monkeypatch.setenv("ABDECKUNG_FREIGABE", "")
    if subset_kaputt:
        def kaputt(conn, slugs):
            raise RuntimeError("Bau kaputt")
        monkeypatch.setattr(PA.scrape_stammdaten, "baue_gremien_subset", kaputt)
    gesehen = {"waechter": {}}
    # Der LETZTE Schnappschuss geht ins Journal; der erste dient nur der
    # Leerlauf-Prüfung vor dem Halt.
    monkeypatch.setattr(PA.mh, "lauf_snapshot",
                        lambda conn, slugs, run_ts: gesehen.update(journal=list(slugs))
                        or {"run_ts": run_ts, "slugs": {}})
    monkeypatch.setattr(PA.scrape_stammdaten, "refresh_index_to_s3",
                        lambda ok: gesehen.setdefault("gremien", list(ok)))
    monkeypatch.setattr(PA.stand, "schreibe", lambda s3, doc: (gesehen.setdefault(
        "stand", []).append(doc["slug"]), gesehen.setdefault("stand_docs", {}).update(
            {doc["slug"]: doc})))
    monkeypatch.setattr(PA.healthcheck, "ping_success",
                        lambda name, text=None: gesehen.setdefault("success", text))
    monkeypatch.setattr(PA.healthcheck, "ping_fail",
                        lambda name, text: gesehen.setdefault("fail", text))
    monkeypatch.setattr(PA.abdeckung, "waechter", lambda *a, **kw: gesehen["waechter"].update(kw))
    monkeypatch.setattr(PA.abdeckung, "halte_melden",
                        lambda s3, gehalten, staende, namen, run_ts: gesehen.setdefault(
                            "halte_mail", (sorted(gehalten), sorted(staende))))
    slugs = ["melle", "bramsche"] + (["lkos"] if mit_kreis else [])
    res = PA.run(slugs, to_s3=True, run_ts="2026-09-28")
    arten = dict(db.execute("SELECT slug, art FROM gremien WHERE slug='bramsche'").fetchall())
    if mit_kreis:
        gesehen["erwartet"] = erwartet
    return res, gesehen, spion, arten


def test_eine_kommune_ohne_rat_behaelt_ihren_stand_und_mailt(monkeypatch):
    res, gesehen, spion, arten = _halte_szenario(monkeypatch)
    # Live bleibt Bramsches Rat aus der Vorwoche; nichts aus dem kaputten Scrape
    # erreicht Journal, gremien.json oder den Stand für den nächsten Rückfall.
    assert arten == {"bramsche": "Rat"}
    assert sorted(e["name"] for e in res["index"]) == ["Anna Melle", "Berta Brams"]
    assert gesehen["journal"] == ["melle"]
    assert gesehen["gremien"] == ["melle"]
    assert gesehen["stand"] == ["melle"]
    assert gesehen["halte_mail"] == (["bramsche"], ["bramsche"])
    assert list(gesehen["waechter"]["zurueckgehalten"]) == ["bramsche"]
    # Der Scrape lief: der Deadman bleibt grün, trägt den Halt aber im Text.
    assert "bramsche" in gesehen["success"] and "rat_fehlt" in gesehen["success"]


def test_ohne_frischen_stand_geht_der_bruch_live_und_der_waechter_meldet(monkeypatch):
    res, gesehen, spion, arten = _halte_szenario(monkeypatch, stand_frisch=False)
    assert arten == {"bramsche": "Ausschuss"}
    assert gesehen["gremien"] == ["melle", "bramsche"]
    assert "halte_mail" not in gesehen


def test_ein_teillauf_haelt_nicht(monkeypatch):
    res, gesehen, spion, arten = _halte_szenario(monkeypatch, voll=False)
    assert arten == {"bramsche": "Ausschuss"}
    assert "halte_mail" not in gesehen


def test_ein_fehler_im_halt_laesst_den_lauf_wie_bisher_schreiben(monkeypatch):
    res, gesehen, spion, arten = _halte_szenario(monkeypatch, subset_kaputt=True)
    assert gesehen["gremien"] == ["melle", "bramsche"]
    assert "halte_mail" not in gesehen and "success" in gesehen


def test_der_lauf_ruft_den_halt_mit_mail():
    import inspect
    quelle = inspect.getsource(PA.run)
    assert "abdeckung.halte_melden(" in quelle and "zurueckgehalten=" in quelle


def test_der_halt_laesst_die_canonical_id_einer_kreisperson_stehen(monkeypatch):
    # Review 2026-09-29: lief der Halt nach save_canonical_ids, pinnte der
    # kaputte Bau Berta auf ihre lkos-ID, und Abos auf ihre alte ID liefen leer.
    res, gesehen, spion, arten = _halte_szenario(monkeypatch, mit_kreis=True)
    assert arten == {"bramsche": "Rat"}
    ids = {e["name"]: e["canonical_id"] for e in res["index"]}
    assert ids["Berta Brams"] == gesehen["erwartet"]


def test_der_neue_stand_traegt_seine_befunde(monkeypatch):
    res, gesehen, spion, arten = _halte_szenario(monkeypatch)
    assert gesehen["stand_docs"]["melle"]["befunde"] == ["spitzenamt_fehlt"]


def test_ein_stand_ohne_rat_ist_kein_guter_stand_zum_halten(monkeypatch):
    # Review: ein Stand aus einem blockierten Lauf kann selbst kaputt sein.
    res, gesehen, spion, arten = _halte_szenario(monkeypatch, stand_befunde=["rat_fehlt"])
    assert arten == {"bramsche": "Ausschuss"}
    assert "halte_mail" not in gesehen


def test_ein_stand_ohne_befunde_ist_ungeprueft_und_wird_nicht_gehalten(monkeypatch):
    # Stände von vor dem Halt tragen keine Befunde: lieber live und der
    # Wächter meldet, als auf einen ungeprüften Stand zurückfallen.
    res, gesehen, spion, arten = _halte_szenario(monkeypatch, stand_befunde=None)
    assert arten == {"bramsche": "Ausschuss"}


def test_sind_alle_gehalten_kommt_trotzdem_die_mail(monkeypatch):
    res, gesehen, spion, arten = _halte_szenario(monkeypatch, alle_gehalten=True)
    assert gesehen["halte_mail"][0] == ["bramsche", "melle"]
    assert "gehalten" in gesehen["fail"] and "keine Kommune gescrapt" not in gesehen["fail"]
