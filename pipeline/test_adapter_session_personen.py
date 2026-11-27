"""Tests für den SOMACOS-Personen-Detailparser (pe0051) — reine Funktion gegen ein
echtes Melle-Fixture. Foto + Kontakt kommen aus HTML (NICHT aus OParl); die E-Mail
ist per CSS-rtl-Trick (::before/::after + Umkehr) verschleiert und wird entschlüsselt.
Kein Netz."""
import os
import adapter_session as S

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")
BASE = "https://session.melle.info/bi/"


def _p():
    with open(os.path.join(FIX, "session_pe0051.html"), encoding="utf-8") as f:
        return S.parse_person_detail(f.read(), BASE)


def test_extracts_photo_as_absolute_url():
    assert _p()["foto_url"] == "https://session.melle.info/bi/im/pe1599.jpg"


def test_deobfuscates_email():
    # CSS: before="ed.kooltuo@", span="48tsnre.", after="einafets" -> rtl-umgekehrt
    assert _p()["email"] == "stefanie.ernst@example.org"


def test_extracts_anschrift():
    assert _p()["anschrift"] == "49326 Melle"


def test_extracts_name_from_title():
    assert _p()["name"] == "Stefanie Ernst"


def test_absent_fields_are_none():
    p = _p()
    assert p["telefon"] is None and p["mobil"] is None


def test_plain_smce_span_without_css_is_not_reversed():
    # Ein smce-d-r-Span OHNE zugehoerige ::before/::after-CSS ist NICHT verschleiert
    # (der Browser zeigt den Text direkt) -> er darf NICHT umgekehrt werden.
    html = (
        '<html><head><title>SessionNet | X</title></head><body>'
        '<div class="smc-table-row">'
        '<div class="smc-table-cell smc-cell-head smcadtel_title">Telefon</div>'
        '<div class="smc-table-cell smcadtel"><span class="smce-d-r y">05401 1234</span></div>'
        '</div></body></html>')
    assert S.parse_person_detail(html, "https://x/bi/")["telefon"] == "05401 1234"
