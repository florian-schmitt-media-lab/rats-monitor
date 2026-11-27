"""Tests für den robots.txt-Befund (robots_befund.py), ohne Netz."""
import robots_befund as RB
import robots_txt


def _holen_mit(antworten):
    def holen(url):
        host = url.split("/")[2]
        return antworten.get(host, (404, ""))
    return holen


def test_jede_familie_mit_kommunen_hat_ihre_pfade():
    import importlib
    for familie in RB.PFADE:
        mod = importlib.import_module(familie)
        for slug, cfg in mod.CITIES.items():
            pfade = RB.pfade_fuer(familie, cfg)
            assert len(pfade) > 1, slug          # mehr als nur die Basis-URL
            assert all(p.startswith(cfg["base"]) for p in pfade), slug


def test_jede_registrierte_kommune_steht_im_befund():
    import scrape_incremental as SI
    befund = {slug for _, slug, _ in RB.eintraege()}
    for reg in SI._REGISTRIES:
        assert set(reg) <= befund


def test_teilsperre_trifft_nur_den_gesperrten_pfad(monkeypatch):
    monkeypatch.setattr(robots_txt, "_holen", _holen_mit({
        "teil.example": (200, "User-agent: *\nDisallow: /documents.php\n")}))
    liste = [("adapter_gremieninfo", "teil", {"base": "https://teil.example/"})]
    ergebnisse, roh = RB.pruefen(liste)
    assert ergebnisse[0]["erlaubt"] is True          # api.php ist frei
    monkeypatch.setattr(robots_txt, "_holen", _holen_mit({
        "teil.example": (200, "User-agent: *\nDisallow: /api.php\n")}))
    ergebnisse, _ = RB.pruefen(liste)
    assert ergebnisse[0]["erlaubt"] is False and ergebnisse[0]["teilweise"] is True


def test_pruefen_stellt_die_netzstelle_wieder_her(monkeypatch):
    holen = _holen_mit({})
    monkeypatch.setattr(robots_txt, "_holen", holen)
    RB.pruefen([("neu", "x", {"base": "https://x.example/"})])
    assert robots_txt._holen is holen


def test_main_exit_code_und_bericht(monkeypatch, tmp_path):
    monkeypatch.setattr(RB, "BERICHT", str(tmp_path / "befund.md"))
    monkeypatch.setattr(RB, "eintraege",
                        lambda: [("neu", "frei", {"base": "https://frei.example/"})])
    monkeypatch.setattr(robots_txt, "_holen", _holen_mit({}))
    assert RB.main([]) == 0
    text = (tmp_path / "befund.md").read_text(encoding="utf-8")
    assert "`frei.example`" in text and "## Rohtexte" in text
    assert "Entfernte Portale" not in text
    # Ein verbotenes eingetragenes Portal ändert den Exit-Code.
    monkeypatch.setattr(robots_txt, "_holen", _holen_mit({
        "frei.example": (403, "")}))
    assert RB.main(["--kein-bericht"]) == 1


def test_url_modus_prueft_ein_neues_portal(monkeypatch):
    monkeypatch.setattr(robots_txt, "_holen", _holen_mit({}))
    assert RB.main(["--url", "https://neu.example/bi/"]) == 0


def test_bericht_schreibt_den_rohtext_vollstaendig(monkeypatch):
    """Eine Regel in Zeile 41 gehört genauso in den Befund wie die in Zeile 1."""
    zeilen = ["User-agent: *"] + [f"Disallow: /pfad{i}/" for i in range(60)]
    monkeypatch.setattr(robots_txt, "_holen", _holen_mit({
        "lang.example": (200, "\n".join(zeilen) + "\n")}))
    liste = [("neu", "lang", {"base": "https://lang.example/"})]
    ergebnisse, roh = RB.pruefen(liste)
    text = RB.bericht(ergebnisse, roh, "2026-11-25")
    assert "Disallow: /pfad59/" in text
    assert "gekürzt" not in text


def test_bericht_nennt_408_und_429_als_verboten():
    text = RB.bericht([], {}, "2026-11-25")
    assert "408" in text and "429" in text


def test_bericht_schreibt_html_antwort_nicht_als_rohtext(monkeypatch):
    """Liefert ein Portal HTML statt einer robots.txt, gehört die Seite nicht in
    den Befund: sie enthält keine Regeln, dafür Session-IDs und Markup."""
    seite = ("<!DOCTYPE html>\n<html lang=\"de\"><head><title>Ratsinfo</title>"
             "<script>var smcid='abc123';</script></head><body></body></html>\n")
    monkeypatch.setattr(robots_txt, "_holen", _holen_mit({
        "html.example": (200, seite),
        "echt.example": (200, "User-agent: *\nDisallow: /intern/\n")}))
    liste = [("neu", "html", {"base": "https://html.example/"}),
             ("neu", "echt", {"base": "https://echt.example/"})]
    ergebnisse, roh = RB.pruefen(liste)
    text = RB.bericht(ergebnisse, roh, "2026-11-27")
    rohtexte = text.split("## Rohtexte", 1)[1]
    abschnitt = rohtexte.split("### html.example", 1)[1].split("###", 1)[0]
    assert "smcid" not in text and "<html" not in text
    assert "HTML statt robots.txt (keine Regeln)" in abschnitt
    assert "```" not in abschnitt
    assert "Disallow: /intern/" in rohtexte          # echte robots.txt bleibt
