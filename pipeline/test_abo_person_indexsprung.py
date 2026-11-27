"""Tests für den Index-Sprung-Schutz der Personen-Abos.

Warum: `neue_funde` kennt kein Datum. Die Volltextsuche liefert für Vorlagen
gar keins (die FTS-Zeile trägt nur `sitzungsdatum`, und das ist bei Vorlagen
leer), ein Datumsfilter ist also nicht möglich. Alles, was neu in der
Suchmaschine auftaucht, gilt damit als „neu" — auch fünf Jahre altes Archiv.

Beim Archiv-Backfill eines Stadtportals (ab 2021-06-01) wären das für die vier
aktiven Personen-Abos dort je bis zu 500 Alt-Fundstellen in einer einzigen Mail.
Deshalb dieselbe Logik wie bei `pending_protocols.alerts_due`: ein Sprung, der
nach Bestandsänderung statt nach Nachrichtenlage aussieht, wird VERMERKT (steht
im Rückblick, gilt als gemeldet) — aber nicht gemailt.
"""
import abo_person as AP


def _abo(**over):
    a = {"id": "x", "typ": "person", "nachname": "Tiedemann",
         "kommunen": ["Musterstadt"], "ausloeser": {"dokumente": True},
         "gemeldet": [], "gemeldet_version": AP.GEMELDET_VERSION}
    a.update(over)
    return a


def _treffer(n, *, ab=0):
    """Inhaltliche Nennungen (keine Anwesenheitslisten)."""
    return [{"id": f"t{i}", "slug": "oparla", "doc_id": f"d{i}",
             "stadt": "Musterstadt", "label": "Vorlage",
             "snip": f"… Gesa Tiedemann beantragt … {i}"}
            for i in range(ab, ab + n)]


def test_normale_woche_mailt_wie_bisher():
    funde = AP.neue_funde(_abo(), _treffer(3))
    assert len(funde["mail"]) == 3
    assert len(funde["ids"]) == 3


def test_am_deckel_wird_noch_gemailt():
    funde = AP.neue_funde(_abo(), _treffer(AP.MAIL_DECKEL))
    assert len(funde["mail"]) == AP.MAIL_DECKEL


def test_ein_index_sprung_wird_vermerkt_aber_nicht_gemailt(capsys):
    treffer = _treffer(AP.MAIL_DECKEL + 1)
    funde = AP.neue_funde(_abo(), treffer)
    assert funde["mail"] == []                       # keine Mail
    assert len(funde["ids"]) == AP.MAIL_DECKEL + 1   # aber alles als gemeldet vermerkt
    assert len(funde["rueckblick"]) == AP.MAIL_DECKEL + 1   # und im Rückblick sichtbar
    assert "Index-Sprung" in capsys.readouterr().out


def test_nach_dem_sprung_meldet_der_naechste_lauf_nur_echte_neuzugaenge():
    """Der Kern: der Sprung darf sich nicht wiederholen. Weil alle Kennungen
    als gemeldet vermerkt sind, sieht der Folgelauf nur noch das Frische."""
    abo = _abo()
    sprung = AP.neue_funde(abo, _treffer(AP.MAIL_DECKEL + 1))
    abo["gemeldet"] = sprung["ids"]
    zweiter = AP.neue_funde(abo, _treffer(AP.MAIL_DECKEL + 1) + _treffer(2, ab=999))
    assert [t["id"] for t in zweiter["mail"]] == ["t999", "t1000"]


def test_der_deckel_zaehlt_die_gefilterten_treffer_nicht_die_rohen():
    """Ein Abo auf eine Kommune darf nicht am Rauschen einer anderen ersticken."""
    fremd = [{"id": f"f{i}", "slug": "melle", "doc_id": f"f{i}",
              "stadt": "Melle", "snip": "… Tiedemann …"}
             for i in range(200)]
    funde = AP.neue_funde(_abo(), fremd + _treffer(2))
    assert len(funde["mail"]) == 2
