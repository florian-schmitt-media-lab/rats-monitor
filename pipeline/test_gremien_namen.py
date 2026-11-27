"""Python-Port der Gremien-Namensregeln gegen die Golden-Fixture.

Die erwarteten Werte stammen NICHT aus dem Port, sondern aus
`frontend/lib/gremien.ts` selbst (erzeugt, nicht abgeschrieben). Weicht der
Port ab, ordnete der Gremien-Abo-Lauf eine Sitzung einem anderen Gremium zu
als die Gremiumseite im Browser: die Redakteurin abonniert dort, was sie
sieht, und bekäme Mails zu etwas anderem.
"""
import json
import pathlib

import pytest

import gremien_namen

FIXTURE = json.loads((pathlib.Path(__file__).parent / "tests" / "fixtures"
                      / "gremien-namen.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("fall", FIXTURE["normalize"], ids=lambda f: f["ein"][:40])
def test_normalform_wie_im_frontend(fall):
    assert gremien_namen.normalize(fall["ein"]) == fall["aus"]


@pytest.mark.parametrize("fall", FIXTURE["kandidaten"], ids=lambda f: f["ein"][:40])
def test_schreibweisen_in_derselben_reihenfolge_wie_im_frontend(fall):
    assert gremien_namen.kandidaten(fall["ein"]) == fall["aus"]


def _gremien(gruppe):
    return [{"id": g["id"], "name": g["name"], "kommune": g["kommune"],
             "mitglieder": [{"name": "X"}] * g["mitglieder"]}
            for g in gruppe["gremien"]]


@pytest.mark.parametrize(
    "gruppe,fall",
    [(g, f) for g in FIXTURE["match"] for f in g["faelle"]],
    ids=lambda x: (x.get("titel") or x.get("name") or "")[:40] if isinstance(x, dict) else "")
def test_zuordnung_wie_im_frontend(gruppe, fall):
    lookup = gremien_namen.baue_lookup(_gremien(gruppe))
    treffer = gremien_namen.match(lookup, fall["name"], fall["kommune"])
    assert (treffer or {}).get("id") == fall["erwartet"]
