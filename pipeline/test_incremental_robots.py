"""Stundenlauf und robots.txt (robots_txt.py).

Verbietet die robots.txt eines Portals einen Abruf, scheitert die Kommune: kein
zweiter Pass, kein Retry am Laufende, kein Deadman-Ping. Auch dann, wenn ein
Pool-Pass die Ausnahme je Abruf geschluckt hat.
"""
import robots_txt
import scrape_incremental as SI


def test_verbot_bricht_die_kommune_ab_ohne_retry():
    zweiter = []

    def verboten():
        raise robots_txt.RobotsVerboten("[portal.example] robots.txt verbietet /a")

    failed = []
    ok, _, errors, _ = SI._run_passes(
        [("Musterstadt", verboten),
         ("Musterstadt", lambda: zweiter.append(1) or (0, []))],
        failed_out=failed, slug="musterstadt")

    assert ok is False
    assert zweiter == [] and failed == []
    assert "robots.txt" in errors[0][1]


def test_geschluckter_verbot_im_pool_pass_wird_eingeholt():
    robots_txt._merken("alt.example", "/x", "von der vorigen Kommune")

    def pool_pass():
        robots_txt._merken("portal.example", "/documents.php", "Disallow: /documents.php")
        return (3, [("doc", "RobotsVerboten geschluckt")], [])

    failed = []
    ok, _, errors, _ = SI._run_passes([("Musterstadt", pool_pass)],
                                      failed_out=failed, slug="musterstadt")
    assert ok is False and failed == []
    assert "/documents.php" in errors[-1][1]
    assert "vorigen Kommune" not in errors[-1][1]


def test_ohne_verbot_laufen_alle_paesse():
    robots_txt._merken("alt.example", "/x", "von der vorigen Kommune")
    ok, _, errors, _ = SI._run_passes([("A", lambda: (1, [])), ("A", lambda: (1, []))])
    assert ok is True and errors == []
