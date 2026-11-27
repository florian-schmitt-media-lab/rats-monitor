"""Belm und der Landkreis Beispielkreis schreiben das Spitzenamt in die Spalte
„Mitgliedschaft" (kp0040): „Viktor Hermeler | Bürgermeister |
Mitglied" (Belm, Gemeinderat), „Udo Brensen | Landrat | Ordentliches Mitglied"
(Beispielkreis, Kreistag). `_fraktion_spalte` hielt das Amt richtig aus der
Fraktion heraus, reichte es aber nirgends weiter: in gremien.json stand nur
„Mitglied", und beide Kommunen hatten im Index keinen Bürgermeister/Landrat.
"""
import os

import adapter_session as A
from tests import portal_cfgs as PC

FIX = os.path.join(os.path.dirname(__file__), "tests", "fixtures")


def _mitglieder(datei, slug):
    html = open(os.path.join(FIX, datei), encoding="utf-8", errors="replace").read()
    cfg = A.CITIES.get(slug) or PC.cfg(slug)    # sessionm: nur noch Test-cfg
    return {m["name"]: m for m in A.parse_gremium_mitglieder(html, cfg["base"])}


def test_belm_buergermeister_aus_der_mitgliedschaftsspalte():
    m = _mitglieder("session_belm_kp0040_rat.html", "belm")["Viktor Hermeler"]
    assert "Bürgermeister" in m["rolle"]
    assert m["fraktion"] is None
