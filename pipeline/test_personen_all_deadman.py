"""Tests für die Schreib- und Deadman-Entscheidung des wöchentlichen
Personen-Builds (build_personen_all.entscheide).

Seit 2026-09-28: eine ausgefallene Kommune behält ihren letzten Stand
(`stammdaten_stand`), der Lauf schreibt trotzdem und meldet sie per /fail-Ping
sofort. Die folgenden Sätze beschreiben den Stand davor:

Analog zum OCR-Deadman: EIN Erfolgs-Ping am Ende eines GESUNDEN Laufs, kein
/fail-Ping (die Grace-Semantik ergibt sich aus dem ausbleibenden Ping). Kern:
Der Lauf faengt einzelne Kommunen-Scrape-Fehler ab und laeuft durch -> ein
naiver Ping am Ende wuerde einen Teil- oder Total-Ausfall gruen maskieren.
Weil der Personen-Index ein VOLL-REBUILD ist, wuerde schon EIN ausgefallener
Slug beim GCS-Write dessen Personen aus dem Live-Index loeschen -> gesund nur,
wenn ALLE Slugs fehlerfrei durchliefen UND Profile entstanden sind."""
import build_personen_all as PA


def _e(**kw):
    basis = dict(slugs=["melle", "bramsche"], ok=["melle", "bramsche"], rehydriert=[],
                 ohne_bestand=[], blockiert=[], n_profiles=500)
    basis.update(kw)
    return PA.entscheide(**basis)


def test_voller_erfolg_schreibt_und_pingt_erfolg():
    e = _e()
    assert (e["schreiben"], e["ping"]) == (True, "success")


def test_eine_ausgefallene_kommune_mit_altem_stand_schreibt_und_meldet_sofort():
    # Florians Entscheidung 2026-09-28: „letzten Stand halten", und eine
    # blockende Kommune löst schon im ersten betroffenen Wochenlauf die Mail aus.
    e = _e(ok=["melle"], rehydriert=["bramsche"])
    assert (e["schreiben"], e["ping"]) == (True, "fail")
    assert "bramsche" in e["text"]


def test_eine_gehaltene_kommune_ist_nicht_ausgefallen():
    # Abdeckungs-Halt (2026-09-29): der Scrape lief, nur fehlt neu der Rat.
    # Datenqualität meldet die eigene Mail, nicht der Deadman.
    e = _e(ok=["melle"], zurueckgehalten={"bramsche": {"befunde": ["rat_fehlt"]}})
    assert (e["schreiben"], e["ping"]) == (True, "success")
    assert "bramsche" in e["text"] and "rat_fehlt" in e["text"]


def test_gehalten_und_ausgefallen_zusammen_meldet_der_deadman():
    e = _e(slugs=["melle", "bramsche", "belm"], ok=["melle"], rehydriert=["belm"],
           zurueckgehalten={"bramsche": {"befunde": ["rat_fehlt"]}})
    assert e["ping"] == "fail"


def test_eine_kommune_ohne_bestand_darf_fehlen_meldet_aber():
    # Ein Portal, das seit dem Einbau sperrt, hat nie einen Stand und keine Personen.
    e = _e(ok=["melle"], ohne_bestand=["bramsche"])
    assert (e["schreiben"], e["ping"]) == (True, "fail")
    assert "bramsche" in e["text"]


def test_ein_gesperrtes_portal_mit_gehaltenem_stand_bleibt_gruen():
    # Florians Entscheidung 2026-10-08: die Sperre meldet schon der rote
    # Scraper-Check der Kommune; zwei rote Checks für dieselbe Ursache sind
    # Rauschen. Der Ping-Text nennt die Sperre trotzdem.
    e = _e(slugs=["melle", "allrisnetj"], ok=["melle"], rehydriert=["allrisnetj"],
           gesperrt=["allrisnetj"])
    assert (e["schreiben"], e["ping"]) == (True, "success")
    assert "allrisnetj" in e["text"] and "gesperrt" in e["text"]


def test_ein_gesperrtes_portal_ohne_bestand_bleibt_gruen():
    e = _e(slugs=["melle", "allrisnetj"], ok=["melle"], ohne_bestand=["allrisnetj"],
           gesperrt=["allrisnetj"])
    assert e["ping"] == "success"


def test_ein_gesperrtes_portal_ohne_frischen_stand_meldet_weiter():
    # Blockiert = kein Write: das ist mehr als die Sperre, der Deadman meldet.
    e = _e(slugs=["melle", "allrisnetj"], ok=["melle"], blockiert=["allrisnetj"],
           gesperrt=["allrisnetj"])
    assert (e["schreiben"], e["ping"]) == (False, "fail")


def test_neben_einer_sperre_meldet_ein_echter_ausfall_weiter():
    e = _e(slugs=["melle", "bramsche", "allrisnetj"], ok=["melle"],
           rehydriert=["bramsche", "allrisnetj"], gesperrt=["allrisnetj"])
    assert e["ping"] == "fail"


def test_bestand_ohne_schnappschuss_blockiert_wie_bisher():
    # Prod-Vorfall 2026-07-09: 4/9 ok, der Lauf schrieb, 859 -> 756 Profile.
    # Wer live Personen hat und keinen Stand, fiele aus dem Voll-Rebuild.
    e = _e(ok=["melle"], blockiert=["bramsche"])
    assert (e["schreiben"], e["ping"]) == (False, "fail")
    assert "bramsche" in e["text"]


def test_total_ausfall_schreibt_nicht():
    # Alles rehydriert ergäbe dieselben Artefakte, und ein Lauf ohne einen
    # einzigen erfolgreichen Scrape ist kaputt, kein Stand.
    e = _e(ok=[], rehydriert=["melle", "bramsche"])
    assert (e["schreiben"], e["ping"]) == (False, "fail")


def test_null_profile_schreibt_nicht():
    # Alle Scrapes liefen, der Build erzeugte nichts: systematischer Fehler.
    e = _e(n_profiles=0)
    assert (e["schreiben"], e["ping"]) == (False, "fail")


def test_ohne_nimmt_eine_gesperrte_kommune_aus_dem_lauf():
    # Sperrt ein Portal jede Anfrage („Zu viele Zugriffe"), ist JEDER Wochenlauf
    # ungesund und schreibt nichts, auch keinen Fix. `--ohne` fährt einen
    # Einmal-Lauf ohne die Kommune; der Plan bleibt strikt.
    import scrape_stammdaten
    slugs = PA.slugs_fuer(alle=True, slug=None, ohne=["aurich"])
    assert "aurich" not in slugs
    assert len(slugs) == len(scrape_stammdaten.ALL_SLUGS) - 1
    assert PA.slugs_fuer(alle=False, slug="melle", ohne=[]) == ["melle"]
    assert PA.slugs_fuer(alle=False, slug=None, ohne=[]) == []


def test_ein_zucken_des_portals_bekommt_einen_zweiten_versuch(monkeypatch):
    # 2026-09-28, zwei Läufe hintereinander: je eine Kommune warf ein 502,
    # der Rest lief, und 75 Minuten Lauf schrieben nichts. Ein zweiter Versuch
    # am Laufende genügt.
    import scrape_stammdaten
    versuche = []

    def scrape(slug):
        versuche.append(slug)
        if slug == "lindental" and versuche.count("lindental") == 1:
            raise RuntimeError("502 NO_HOST_CONNECTION")
        if slug == "tot":
            raise RuntimeError("bleibt tot")

    monkeypatch.setattr(scrape_stammdaten, "scrape_slug", scrape)
    ok, gescheitert, gesperrt = PA.scrape_alle(["lindental", "melle", "tot"], pause=0)
    assert (ok, gescheitert, gesperrt) == (["melle", "lindental"], ["tot"], [])
    assert versuche == ["lindental", "melle", "tot", "lindental", "tot"]


def test_personen_ohne_am_job_nimmt_kommunen_heraus(monkeypatch):
    monkeypatch.setenv("PERSONEN_OHNE", "birkenhain, melle")
    slugs = PA.slugs_fuer(alle=True, slug=None, ohne=[])
    assert "allrisnetj" not in slugs and "melle" not in slugs


def test_ausgelassene_kommunen_heissen_wie_im_personen_stand():
    # person_changes kennt Kommunen beim Namen (`stadt`), der Lauf beim Slug.
    assert PA.kommunen_von(["aurich", "melle"]) == {"Stadt Aurich", "Melle"}


def test_ein_gesperrtes_portal_bekommt_keinen_zweiten_versuch(monkeypatch):
    # Sperrt ein Portal („Zu viele Zugriffe"), ist ein zweiter Versuch nur eine
    # weitere Anfrage, die die Sperre verlängern kann.
    import scrape_stammdaten
    import adapter_allrisnet as AN
    versuche, vermerkt = [], []

    def scrape(slug):
        versuche.append(slug)
        if slug == "allrisnetj":
            raise AN.PortalGesperrt("[Stadt Birkenhain] Portal sperrt: Zu viele Zugriffe")

    monkeypatch.setattr(scrape_stammdaten, "scrape_slug", scrape)
    monkeypatch.setattr(PA.portal_sperre, "vermerken",
                        lambda s3, slug, grund, jetzt=None: vermerkt.append(slug))
    ok, gescheitert, gesperrt = PA.scrape_alle(["allrisnetj", "melle"], pause=0, s3=object())
    assert (ok, gescheitert, gesperrt) == (["melle"], ["allrisnetj"], ["allrisnetj"])
    assert versuche == ["allrisnetj", "melle"]
    assert vermerkt == ["allrisnetj"]


def test_ein_pausiertes_portal_wird_nicht_angefragt(monkeypatch):
    import scrape_stammdaten
    versuche = []
    monkeypatch.setattr(scrape_stammdaten, "scrape_slug", versuche.append)
    stand = PA.portal_sperre.vermerke({}, "allrisnetj", "x")
    ok, gescheitert, gesperrt = PA.scrape_alle(["allrisnetj", "melle"], pause=0,
                                               sperr_stand=stand)
    assert (ok, gescheitert, gesperrt) == (["melle"], ["allrisnetj"], ["allrisnetj"])
    assert versuche == ["melle"]


def test_eine_geschluckte_sperre_bekommt_keinen_zweiten_versuch(monkeypatch):
    # Der Stammdaten-Scrape fängt Fehler je Gremium; die Sperre geht dabei
    # unter. Der Befund aus `portal_block` holt sie nach dem Slug ein.
    import scrape_stammdaten
    import portal_block
    versuche, vermerkt = [], []
    portal_block.merken("alt.example", "von der vorigen Kommune")

    def scrape(slug):
        versuche.append(slug)
        if slug == "allrisnetj":
            portal_block.merken("allrisnet-j.example.org", "Zu viele Zugriffe")

    monkeypatch.setattr(scrape_stammdaten, "scrape_slug", scrape)
    monkeypatch.setattr(PA.portal_sperre, "vermerken",
                        lambda s3, slug, grund, jetzt=None: vermerkt.append(slug))
    ok, gescheitert, gesperrt = PA.scrape_alle(["melle", "allrisnetj"], pause=0, s3=object())
    assert (ok, gescheitert, gesperrt) == (["melle"], ["allrisnetj"], ["allrisnetj"])
    assert versuche == ["melle", "allrisnetj"]
    assert vermerkt == ["allrisnetj"]
    portal_block.vergessen()
