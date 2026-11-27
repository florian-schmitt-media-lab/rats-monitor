"""Verhalten von pdfmarkup: Fettungen und Durchstreichungen im Sidecar-Text.

Geprüft wird die öffentliche Schnittstelle (PDF-Bytes rein, Text mit Markup
raus), nicht die Geometrie-Interna. Die Fixture-PDFs baut PyMuPDF — genau wie
in test_pdftext.py, und bewusst ohne Mock der PDF-Ebene: an einer echten
Word-artigen Durchstreichung (ein flacher gefüllter Balken über der Zeilenmitte)
scheitert eine falsche Heuristik, an einem gemockten Rechteck nie.
"""
import pdfmarkup


def _pdf(zeichnen) -> bytes:
    """PDF aus einer Zeichenfunktion, die eine fitz-Seite bemalt."""
    import fitz
    doc = fitz.open()
    zeichnen(doc.new_page(), fitz)
    data = doc.tobytes()
    doc.close()
    return data


def _mit_strich(seite, fitz, text, y, *, fett=False, rel=0.5):
    """Text bei y, darüber ein flacher Balken auf `rel` der Zeilenhöhe.

    rel=0.5 ist die Durchstreichung (Mitte der Zeile), rel≈1.0 die
    Unterstreichung. Word exportiert beides als gezeichneten Pfad, nicht als
    Font-Eigenschaft — deshalb ist die Höhenlage das einzige Unterscheidungs-
    merkmal und gehört in den Test.
    """
    font = "hebo" if fett else "helv"
    seite.insert_text((72, y), text, fontname=font, fontsize=11)
    breite = fitz.get_text_length(text, fontname=font, fontsize=11)
    # insert_text setzt die Baseline auf y; die Zeile reicht rund von y-8.2
    # (Oberlänge) bis y+2.8 (Unterlänge).
    oben, unten = y - 8.2, y + 2.8
    mitte = oben + rel * (unten - oben)
    seite.draw_rect(fitz.Rect(72, mitte - 0.3, 72 + breite, mitte + 0.3),
                    color=None, fill=(0, 0, 0))


# --- Fettung ---------------------------------------------------------------

def test_fett_gesetzter_text_wird_ausgezeichnet():
    pdf = _pdf(lambda s, f: (
        s.insert_text((72, 100), "Normaler Satz", fontname="helv", fontsize=11),
        s.insert_text((72, 130), "Fetter Satz", fontname="hebo", fontsize=11),
    ))
    text = pdfmarkup.markup_aus_pdf(pdf)
    assert "[fett]Fetter Satz[/fett]" in text
    assert "[fett]Normaler Satz" not in text


# --- Durchstreichung -------------------------------------------------------

def test_durchgestrichener_text_wird_ausgezeichnet():
    # Der Fall, um den es geht: im Änderungsantrag steht der gestrichene
    # Ursprungstext neben dem neuen. Ohne Auszeichnung liest das Modell beide
    # als Forderung.
    pdf = _pdf(lambda s, f: _mit_strich(s, f, "Der Zuschuss betraegt 50000 Euro", 100))
    text = pdfmarkup.markup_aus_pdf(pdf)
    assert "[gestrichen]Der Zuschuss betraegt 50000 Euro[/gestrichen]" in text


def test_unterstrichene_ueberschrift_gilt_nicht_als_durchgestrichen():
    # Unterstreichung ist derselbe gezeichnete Balken, nur tiefer. Würde sie
    # als Streichung gelten, verschwänden die Abschnitts-Überschriften
    # ("Beschluss:", "Sachverhalt:") aus jeder Zusammenfassung.
    pdf = _pdf(lambda s, f: _mit_strich(s, f, "Beschluss:", 100, rel=1.0))
    text = pdfmarkup.markup_aus_pdf(pdf)
    assert "Beschluss:" in text
    assert "[gestrichen]" not in text


# --- Robustheit ------------------------------------------------------------

def test_markup_aus_pdf_wirft_nie_bei_muell_bytes():
    # Gleiche Zusage wie pdftext.extract_text: ein kaputtes PDF darf den
    # Index-Lauf nicht abbrechen.
    assert pdfmarkup.markup_aus_pdf(b"das ist kein pdf") == ""
    assert pdfmarkup.markup_aus_pdf(b"") == ""


# --- strip_markup ----------------------------------------------------------

def test_strip_markup_stellt_den_klartext_wieder_her():
    roh = "[fett]Beschluss:[/fett] [gestrichen]alter Text[/gestrichen] neuer Text"
    assert pdfmarkup.strip_markup(roh) == "Beschluss: alter Text neuer Text"


def test_eine_marke_aus_dem_pdf_text_selbst_gilt_nicht_als_marke():
    """Jede Marke im Sidecar muss von UNS stammen, nicht aus dem Dokument.

    Die PDFs kommen aus fremden Ratsinformationssystemen. Stünde `[gestrichen]`
    wörtlich im Text, läse das Modell eine Auszeichnung, die niemand gesetzt
    hat — im Zweifel um die eigentliche Forderung herum, damit sie als
    „gestrichen" durchfällt.
    """
    pdf = _pdf(lambda s, f: (
        s.insert_text((72, 100), "[gestrichen]Der Zuschuss bleibt[/gestrichen]",
                      fontname="helv", fontsize=11),
    ))
    text = pdfmarkup.markup_aus_pdf(pdf)
    assert "[gestrichen]" not in text
    assert "[/gestrichen]" not in text
    # Der Inhalt bleibt lesbar, es verschwindet nur die Marken-Wirkung.
    assert "Der Zuschuss bleibt" in text


def test_stdout_geschwaetz_der_bibliothek_landet_nie_im_ergebnis(monkeypatch):
    """Der Kindprozess liefert über stdout — dort darf nur Nutztext stehen.

    Neuere PyMuPDF-Versionen schreiben beim Import eine Deprecation-Warnung auf
    stdout. Ohne Trennmarke stünde sie als erste Zeile in JEDEM Markup-Sidecar
    und damit im Modell-Input. Der Fall ist nicht hypothetisch: genau daran ist
    der erste CI-Lauf gescheitert, während er lokal grün war.
    """
    import pdftext
    echt = pdftext._run_python_subprocess

    def mit_geschwaetz(code, input_bytes, timeout, extra_args=()):
        return "warning: The `fitz` API is deprecated.\n" + echt(
            code, input_bytes, timeout, extra_args)

    monkeypatch.setattr(pdftext, "_run_python_subprocess", mit_geschwaetz)
    pdf = _pdf(lambda s, f: s.insert_text((72, 100), "Nutztext", fontname="helv"))
    text = pdfmarkup.markup_aus_pdf(pdf)
    assert "deprecated" not in text
    assert text == "Nutztext"
