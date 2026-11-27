"""Test: einzelne Beratungsfolgen gezielt in data/explorer.json patchen.

Der Index-Merge ist additiv (`_merged_index`): ein Bestandseintrag wird beim
Nacht-Rebuild NICHT angefasst. Ein Termin, der nur ins Sidecar geschrieben wird,
erreicht den Explorer deshalb nie von selbst. `patch_beratungen` ist der gezielte
Gegenpfad — dasselbe Muster wie repair_beratung_status.py, nur als Kern-Funktion,
damit Nachtlauf und Backfill denselben Code benutzen.
"""
import json

import s3index
from fake_gcs import FakeBucket
from test_s3index_audit import _rec


def _bucket_mit(index):
    """Echter Fake-Bucket (mit Generationen) — `patch_beratungen` läuft über
    `_cas`, ein Mock auf get_json/put_bytes ginge daran vorbei."""
    return FakeBucket({s3index.INDEX_KEY: json.dumps(index)})


def test_patch_beratungen_trifft_nur_die_genannten_eintraege():
    a, b = _rec("melle", "VL-1"), _rec("melle", "VL-2")
    b["beratungen"] = [{"gremium": "Rat", "sitzungsdatum": None, "status": None,
                        "beschluss": None, "oeffentlich": None}]
    index = [s3index.to_index_record(a), s3index.to_index_record(b)]
    bucket = _bucket_mit(index)

    n = s3index.patch_beratungen(bucket, {"melle:VL-2": [
        {"gremium": "Rat", "sitzungsdatum": "2026-08-27", "status": None,
         "beschluss": None, "oeffentlich": None}]})

    assert n == 1
    neu = {r["id"]: r for r in bucket.json(s3index.INDEX_KEY)}
    assert neu["melle:VL-2"]["beratungen"][0]["sitzungsdatum"] == "2026-08-27"
    assert neu["melle:VL-1"]["beratungen"] == []


def test_patch_beratungen_streift_die_internen_join_schluessel():
    """`_consultation`/`_meeting` sind Pipeline-Internas. Sie gehören ins Sidecar,
    aber nicht in den Index — der geht komplett an jeden Client."""
    index = [s3index.to_index_record(_rec("oparla", "1"))]
    bucket = _bucket_mit(index)

    s3index.patch_beratungen(bucket, {"oparla:1": [
        {"gremium": "Rat", "sitzungsdatum": "2026-02-26", "status": "Entscheidung",
         "beschluss": None, "oeffentlich": None,
         "_consultation": "https://…/consultations/1", "_meeting": None}]})

    eintrag = bucket.json(s3index.INDEX_KEY)[0]
    assert set(eintrag["beratungen"][0]) == {"gremium", "sitzungsdatum", "status",
                                             "beschluss", "oeffentlich"}


def test_patch_beratungen_ohne_treffer_schreibt_nicht():
    """Kein Treffer heißt kein Schreiben: der Index behält seine Generation und
    das Frontend seinen Cache."""
    index = [s3index.to_index_record(_rec("melle", "VL-1"))]
    bucket = _bucket_mit(index)

    assert s3index.patch_beratungen(bucket, {"melle:GIBTS-NICHT": []}) == 0
    assert bucket.puts == [], "kein Upload"
    assert bucket.generations[s3index.INDEX_KEY] == 1, "Generation unverändert"


# --- Reihenfolge: OParl liefert keine ------------------------------------------

def _oparl_station(gremium, datum, status, nr):
    return {"gremium": gremium, "sitzungsdatum": datum, "status": status,
            "beschluss": None, "oeffentlich": None,
            "_consultation": f"https://ris/oparl/consultations/{nr}", "_meeting": None}


UNGEORDNET = [
    _oparl_station("Betriebsausschuss", "2026-09-01", "Kenntnisnahme", 1),
    _oparl_station("Rat der Stadt", "2026-06-30", "Entscheidung", 2),
    _oparl_station("Verwaltungsausschuss", None, "Vorberatung", 3),
    _oparl_station("Ausschuss für Stadtentwicklung", "2026-05-07", "Vorberatung", 4),
]
ERWARTET = ["Ausschuss für Stadtentwicklung", "Verwaltungsausschuss",
            "Rat der Stadt", "Betriebsausschuss"]


def test_to_index_record_ordnet_eine_oparl_beratungsfolge():
    """OParls `consultation[]` kennt kein Reihenfolge-Feld, und cc-eGov liefert
    die Stationen tatsächlich ungeordnet. Die Ordnung entsteht deshalb am
    Index-Choke-Point — vor allen Ausgabewegen, und bei jedem Rebuild neu."""
    rec = _rec("oparla", "1")
    rec["beratungen"] = list(UNGEORDNET)
    eintrag = s3index.to_index_record(rec)
    assert [b["gremium"] for b in eintrag["beratungen"]] == ERWARTET


def test_to_index_record_laesst_eine_html_beratungsfolge_wie_sie_ist():
    """Bei SessionNet, ALLRIS und regisafe IST die Tabellenreihenfolge
    die echte Beratungsfolge — dort wäre Sortieren eine Verschlechterung."""
    rec = _rec("melle", "VL-9")
    rec["beratungen"] = [
        {"gremium": "Rat", "sitzungsdatum": "2026-06-30", "status": "Entscheidung",
         "beschluss": None, "oeffentlich": None},
        {"gremium": "Ausschuss", "sitzungsdatum": "2026-05-07", "status": "Vorberatung",
         "beschluss": None, "oeffentlich": None},
    ]
    eintrag = s3index.to_index_record(rec)
    assert [b["gremium"] for b in eintrag["beratungen"]] == ["Rat", "Ausschuss"]


def test_patch_beratungen_schreibt_die_geordnete_folge():
    """Der zweite Speiseweg: der Nachtlauf trägt Termine und Ergebnisse ins
    Sidecar nach und patcht damit den Index. Die Ordnung muss auch hier fallen,
    sonst erbt sie nur der Rebuild."""
    index = [s3index.to_index_record(_rec("oparla", "1"))]
    bucket = _bucket_mit(index)

    s3index.patch_beratungen(bucket, {"oparla:1": list(UNGEORDNET)})

    eintrag = bucket.json(s3index.INDEX_KEY)[0]
    assert [b["gremium"] for b in eintrag["beratungen"]] == ERWARTET


# --- Altbestand: die Ordnung erreicht Einträge, die kein Speiseweg mehr anfasst -

def _index_sicht(stationen):
    """Wie der Eintrag heute im Index steht: projiziert, aber ungeordnet."""
    keep = ("gremium", "sitzungsdatum", "status", "beschluss", "oeffentlich")
    return [{k: s.get(k) for k in keep} for s in stationen]


def test_ordne_bestand_ordnet_die_genannten_eintraege():
    """1.655 Musterstädter Vorlagen standen am 23.09.2026 noch in OParl-Reihenfolge
    im Index: die Regel am Choke-Point greift nur, wenn ein Speiseweg den
    Eintrag anfasst, und der Altbestand wird nie wieder angefasst."""
    alt = s3index.to_index_record(_rec("oparla", "1"))
    alt["beratungen"] = _index_sicht(UNGEORDNET)
    bucket = _bucket_mit([alt])

    assert s3index.ordne_bestand(bucket, {"oparla:1": list(UNGEORDNET)}) == 1

    eintrag = bucket.json(s3index.INDEX_KEY)[0]
    assert [b["gremium"] for b in eintrag["beratungen"]] == ERWARTET


def test_ordne_bestand_fasst_einen_abweichenden_inhalt_nicht_an():
    """Reine Umordnung: steht im Index etwas anderes als im Sidecar (ein
    Termin mehr, ein Ergebnis weniger), ist das kein Fall für diese Reparatur.
    Ein Ersetzen könnte sonst still Bestand kaputt machen."""
    alt = s3index.to_index_record(_rec("oparla", "1"))
    alt["beratungen"] = _index_sicht(UNGEORDNET)
    alt["beratungen"][2]["sitzungsdatum"] = "2026-06-20"   # nur der Index kennt ihn
    bucket = _bucket_mit([alt])

    assert s3index.ordne_bestand(bucket, {"oparla:1": list(UNGEORDNET)}) == 0
    assert bucket.puts == []


def test_ordne_bestand_laesst_nicht_genannte_eintraege_stehen():
    """Wer nicht genannt ist, hat eine Quelle MIT Reihenfolge (HTML-Tabelle) —
    dort ist die Tabellenreihenfolge die Wahrheit, auch wenn sie ungewohnt
    aussieht."""
    html = s3index.to_index_record(_rec("melle", "VL-1"))
    html["beratungen"] = _index_sicht([
        {"gremium": "Rat", "sitzungsdatum": "2026-06-30", "status": "Entscheidung"},
        {"gremium": "Ausschuss", "sitzungsdatum": None, "status": "Vorberatung"},
    ])
    oparl = s3index.to_index_record(_rec("oparla", "1"))
    oparl["beratungen"] = _index_sicht(UNGEORDNET)
    bucket = _bucket_mit([html, oparl])

    s3index.ordne_bestand(bucket, {"oparla:1": list(UNGEORDNET)})

    neu = {r["id"]: r for r in bucket.json(s3index.INDEX_KEY)}
    assert [b["gremium"] for b in neu["melle:VL-1"]["beratungen"]] == ["Rat", "Ausschuss"]


def test_ordne_bestand_schreibt_nicht_wenn_alles_schon_steht():
    """Ein zweiter Lauf ist ein No-Op: kein Upload, der Index behält seine
    Generation und das Frontend seinen Cache."""
    rec = _rec("oparla", "1")
    rec["beratungen"] = list(UNGEORDNET)
    bucket = _bucket_mit([s3index.to_index_record(rec)])

    assert s3index.ordne_bestand(bucket, {"oparla:1": list(UNGEORDNET)}) == 0
    assert bucket.puts == []
    assert bucket.generations[s3index.INDEX_KEY] == 1
