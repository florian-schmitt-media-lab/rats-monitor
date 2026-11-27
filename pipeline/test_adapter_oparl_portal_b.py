"""Tests für den OParl-Dialekt RIM (Testportal Beispielhausen).

Die Testdaten belegen den Dialekt. RIM weicht von Musterstadt (cc-eGov) ab: Singular-Endpoints (paper/meeting/…), KEIN
size-Query-Param (elementsPerPage fix 25), und die web-URLs tragen KEIN VOLFDNR/
SILFDNR/KPLFDNR -> source_id kommt über den OParl-id-Tail. Reine Mapper/Helper gegen
gekürzte Testdaten. Kein Netz.
"""
import adapter_oparl as O
from tests import portal_cfgs as PC
import pytest


@pytest.fixture(autouse=True)
def _oparl_test_portal(monkeypatch):
    """Ohne cfg gilt im Test das cc-eGov-Portal aus tests/portal_cfgs.py."""
    PC.oparl_ohne_cfg_wie(monkeypatch)

PORTAL_B = PC.cfg("oparlb")


# ---- Registry + Rückwärtskompatibilität ------------------------------------
def test_test_cfgs_tragen_beide_dialekte():
    portal_b = PC.cfg("oparlb")
    assert portal_b["slug"] == "oparlb" and portal_b["stadt"] == "Beispielhausen"
    assert portal_b["body"] == "https://oparl-b.example.org/webservice/oparl/v1.1/body/1/"
    assert portal_b["quelle"] == "oparl"
    assert PC.cfg("oparla")["page_size"] and not portal_b.get("page_size")


def test_ohne_cfg_kein_stiller_default(monkeypatch):
    """Es gibt kein Standard-Portal: ohne cfg bricht der Adapter ab."""
    monkeypatch.undo()          # die Test-Vorgabe aus der Fixture aufheben
    with pytest.raises(ValueError):
        O._pflicht(None)


# ---- Endpoint-/Pagination-Schema (RIM vs. cc-eGov) --------------------------
def test_list_endpoint_singular_vs_plural():
    assert O._list_endpoint(PC.cfg("oparla"), "papers").endswith("/bodies/1000001/papers")
    assert O._list_endpoint(PORTAL_B, "papers").endswith("/body/1/paper")          # Singular!
    assert O._list_endpoint(PORTAL_B, "meetings").endswith("/body/1/meeting")
    assert O._list_endpoint(PORTAL_B, "organizations").endswith("/body/1/organization")


def test_page_url_size_param_nur_wenn_unterstuetzt():
    # RIM liefert bei &size= eine leere Liste -> size darf NICHT angehängt werden.
    portal_a = O._page_url(PC.cfg("oparla"), "http://x/papers", 3)
    assert "size=100" in portal_a and "page=3" in portal_a
    portal_b = O._page_url(PORTAL_B, "http://x/paper", 3)
    assert portal_b == "http://x/paper?page=3" and "size" not in portal_b


# ---- paper_to_record (Beispielhausen) -----------------------------------------


# ---- meeting_to_sitzung (Beispielhausen) --------------------------------------


# ---- person_to_records (Beispielhausen) — nur Basisdaten (keine Anreicherung) --


# ---- get_meeting nutzt die cfg-spezifische Detail-URL -----------------------
def test_get_meeting_detail_url_pro_cfg(monkeypatch):
    seen = {}

    def fake_get(session, url):
        seen["url"] = url
        return {"id": "x", "start": "2025-03-11T00:00:00+01:00", "web": ""}

    monkeypatch.setattr(O, "_get_json", fake_get)
    O.get_meeting(None, "4711", cfg=PORTAL_B)
    assert seen["url"] == (
        "https://oparl-b.example.org/webservice/oparl/v1.1/body/1/meeting/4711")
