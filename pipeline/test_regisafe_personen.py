"""regisafe-Personen: die Liste ist geblättert, und die Fraktion stand woanders.

Zwei Befunde:

1. **`list_personen` las nur die erste Seite.** Ein kleines Portal passt
   fast darauf, bei den Amtsportalen fehlte der Großteil: ihre Personen
   verteilen sich über mehrere Seiten zu je 100 Einträgen
   (`_RisPerson_delta`/`_RisPerson_cur`).
2. **Die Fraktion war die falsche Überschrift.** Der Abschnitt „Fraktionen"
   trägt den Namen in einem `<p class="h3">`, nicht in einem Überschriften-Tag.
   `find_next(h3..h6)` lief deshalb aus dem Abschnitt heraus und griff die
   nächste Überschrift der Seite: bei regisafeb „Anschrift", bei Musterstadt
   „Partei". Der Bestand ist also mitbetroffen.

Die Testseiten sind synthetisch und reduziert. Kein Netz.
"""

import adapter_regisafe as R


# ---------------------------------------------------------------------------
# 1. Blättern
# ---------------------------------------------------------------------------


def test_deckel_und_seitengroesse_sind_gesetzt():
    # Ein großes Amt führt einige hundert Personen -> der Deckel muss deutlich
    # darüber liegen, ohne unbegrenzt zu sein.
    assert R.PERSONEN_DELTA == 100
    assert 10 <= R.PERSONEN_MAX_SEITEN <= 100


# ---------------------------------------------------------------------------
# 2. Fraktion
# ---------------------------------------------------------------------------


def test_leerer_fraktionsabschnitt_erfindet_nichts():
    html = ('<html><body>'
            '<div class="rp-results-detail"><h3>Fraktionen</h3></div>'
            '<div class="rp-results-detail"><h3>Anschrift</h3>'
            '<div class="rp-result"><p class="h3">Musterweg 1</p></div></div>'
            '</body></html>')
    assert R.parse_person_detail(html, "https://x/")["fraktion"] is None
