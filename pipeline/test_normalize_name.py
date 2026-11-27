"""Tests fuer person_merge.normalize_name — der Match-Schluessel fuer das
Cross-Kommune-Personen-Merging. Verhalten, nicht Implementierung."""
from person_merge import normalize_name


def test_strips_anrede_and_casefolds():
    # Anrede + Mehrfach-Whitespace + Gross/Klein duerfen den Schluessel nicht aendern
    assert normalize_name("Herr Gerd Hoffmann") == normalize_name("gerd  hoffmann")
    assert normalize_name("Herr Gerd Hoffmann") == "gerd hoffmann"


def test_accents_and_umlauts_fold_together():
    # Muelller/Müller, Umlaut vs ae — gleiche Person, gleicher Schluessel
    assert normalize_name("Jürgen Groß") == normalize_name("Juergen Gross")
    assert normalize_name("Renée Ahé") == normalize_name("Renee Ahe")


def test_comma_order_is_swapped():
    # "Nachname, Vorname" == "Vorname Nachname"
    assert normalize_name("Hoffmann, Gerd") == normalize_name("Gerd Hoffmann")


def test_academic_title_with_dots_dropped():
    assert normalize_name("Dr. Sabine Brehmer") == "sabine brehmer"
    assert normalize_name("Prof. Dr. Anna Weber") == "anna weber"


def test_empty_is_empty():
    assert normalize_name("") == ""
    assert normalize_name(None) == ""
