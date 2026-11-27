"""Tests für den Bürgerforen-Scraper (scrape_buergerforen.py).

Standalone-Sammler außerhalb des RIS-Adapter-Modells (TYPO3-CMS
demokratisch.osnabrueck.de). Reine Parser gegen echte Fixtures, kein Netz.
"""
import os
import scrape_buergerforen as BF

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
HOST = "https://demokratisch.osnabrueck.de"


def test_parse_forum_links_findet_alle_buergerforen():
    html = open(os.path.join(FIX, "bf_overview.html"), encoding="utf-8").read()
    urls = BF.parse_forum_links(html, HOST)
    assert len(urls) == 8
    assert all(u.startswith(HOST) for u in urls)                 # absolutiert
    assert all("buergerforum-" in u for u in urls)
    assert any("atter-eversburg-hafen-pye" in u for u in urls)


def test_parse_protokolle_extrahiert_pdf_titel_datum():
    html = open(os.path.join(FIX, "bf_forum.html"), encoding="utf-8").read()
    prot = BF.parse_protokolle(html, HOST)
    assert len(prot) == 5
    p = prot[0]
    assert p["pdf_url"].startswith(HOST) and p["pdf_url"].lower().endswith(".pdf")
    assert p["titel"] == "Protokoll vom 11. März 2026"
    assert p["datum"] == "2026-03-11"                            # ISO-Datum aus Dateiname
    assert p["dateiname"].endswith("2026-03-11_Protokoll.pdf")


def test_parse_protokolle_dedupt_nach_pdf_url():
    html = open(os.path.join(FIX, "bf_forum.html"), encoding="utf-8").read()
    prot = BF.parse_protokolle(html, HOST)
    assert len({p["pdf_url"] for p in prot}) == len(prot)        # keine Dubletten


def test_parse_datum_versteht_die_gaengigen_formate():
    assert BF.parse_datum("BF_..._2026-03-11_Protokoll.pdf", "") == "2026-03-11"
    assert BF.parse_datum("...21.05.2025...pdf", "") == "2025-05-21"
    assert BF.parse_datum("Protokoll_Dodesheide_41_14-12-2023.pdf", "") == "2023-12-14"
    # Fallback: deutsches Datum im Titel
    assert BF.parse_datum("ohne_datum.pdf", "Protokoll vom 28. Oktober 2025") == "2025-10-28"
    assert BF.parse_datum("nix.pdf", "kein datum") is None
