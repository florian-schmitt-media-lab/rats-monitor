"""Der Gate-Alarm muss die richtige Kommune benennen.

Die Host→Kommune-Zuordnung war eine handgepflegte Liste und blieb beim Ausbau
stehen: eine Gate-Mail für einen neuen Host hätte "Unbekannte Kommune" gemeldet.
Darum wird die Zuordnung aus den Adapter-Registries abgeleitet und hier gegen
ALLE Registry-Hosts geprüft. Kein Netz.
"""
from urllib.parse import urlparse

import scrape_vorlagen as SV
import adapter_session as A
import adapter_oparl as OP
import adapter_allris as AL
import adapter_regisafe as RG
import adapter_gremieninfo as GI
import adapter_allrisnet as AN


def test_hosts_werden_ihrer_kommune_zugeordnet():
    assert SV._city_for_url("https://kis.lkos.de/bi/si018_r.asp")[0] == "lkos"
    assert SV._city_for_url("https://session.melle.info/bi/vo0050.asp?__kvonr=1")[0] == "melle"
    assert SV._city_for_url("https://papenburg.gremien.info/api.php")[0] == "papenburg"


def test_geteilter_host_gehoert_dem_ersten_mandanten(monkeypatch):
    """Teilen sich Mandanten einen Host, darf er nicht zufällig einem späteren
    Mandanten zugeordnet werden; der zuerst registrierte (+ 'u.a.') ist die Antwort."""
    monkeypatch.setattr(A, "CITIES", {
        "sg": {"slug": "sg", "stadt": "Samtgemeinde", "base": "https://ris.example/bi/"},
        "mitglied": {"slug": "mitglied", "stadt": "Mitglied", "base": "https://ris.example/m/bi/"},
    })
    monkeypatch.setattr(SV, "_HOST_TO_CITY_CACHE", None)
    slug, stadt = SV._city_for_url("https://ris.example/m/bi/vo0050.asp")
    assert slug == "sg"
    assert "u.a." in stadt
    monkeypatch.setattr(SV, "_HOST_TO_CITY_CACHE", None)


def test_unbekannter_host_faellt_sauber_zurueck():
    assert SV._city_for_url("https://example.invalid/foo") == ("unbekannt", "Unbekannte Kommune")


def test_kein_registry_host_bleibt_unbekannt():
    """Regressionsschutz: JEDER Host aus JEDER Adapter-Registry muss eine Kommune
    liefern. Ein neuer Adapter/Host, der hier durchfällt, würde im Alarm-Fall eine
    Mail ohne Absender-Kommune erzeugen."""
    unbekannt = []
    for reg in (OP.CITIES, A.CITIES, AL.CITIES, RG.CITIES, GI.CITIES, AN.CITIES):
        for slug, cfg in reg.items():
            base = cfg.get("base") or ""
            host = urlparse(base).netloc
            if not host:
                continue
            if SV._city_for_url(base)[0] == "unbekannt":
                unbekannt.append((slug, host))
    assert not unbekannt, f"Hosts ohne Kommune-Zuordnung: {unbekannt}"
