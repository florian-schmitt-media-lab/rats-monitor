"""Claude-Code-Laufzeit (Rückblick): Aufträge schreiben, Antworten prüfen und einlesen."""
import json

import pytest

import build_fulltext_db as bfd
import storyalarm_laufzeit_claude as lc
import storyalarm_recherche as rc
import storyalarm_werkzeug as wz
from test_storyalarm_recherche import HEUTE, KANDIDAT, KONTEXT, dossier
from test_storyalarm_werkzeug import EXPLORER, PERSONEN, STATUS, ZEILEN


@pytest.fixture
def db(tmp_path):
    pfad = str(tmp_path / "mini.db")
    bfd._build_db(ZEILEN, pfad)
    daten = tmp_path / "daten"
    daten.mkdir()
    (daten / "explorer.json").write_text(json.dumps(EXPLORER), encoding="utf-8")
    (daten / "beschluss-status.json").write_text(json.dumps(STATUS), encoding="utf-8")
    (daten / "personen-index.json").write_text(json.dumps(PERSONEN), encoding="utf-8")
    return pfad, str(daten)


def test_auftraege_anleitung_und_itemliste(tmp_path, db):
    out = tmp_path / "auftraege"
    k2 = {**KANDIDAT, "id": "k-bbbbbbbbbbbb", "signal": "eilentscheidung"}
    lc.auftraege_schreiben([KANDIDAT, k2], out, "neu", kontext=KONTEXT, db_path=db[0], daten_dir=db[1])
    a = json.loads((out / f"auftrag-{KANDIDAT['id']}.json").read_text(encoding="utf-8"))
    assert a["modus"] == "neu" and a["prompt_version"] == rc.PROMPT_VERSION
    assert a["eingabe"] == KANDIDAT and "REGELN" in a["system"] and a["schema"]["type"] == "object"
    assert a["kontext"]["heute"] == HEUTE and a["kontext"]["herkunft"] == "rueckblick"
    items = json.loads((out / "items.json").read_text(encoding="utf-8"))
    assert items == [[KANDIDAT["id"], "kostensprung"], ["k-bbbbbbbbbbbb", "eilentscheidung"]]
    anleitung = (out / "anleitung.md").read_text(encoding="utf-8")
    for teil in ("storyalarm_werkzeug.py", db[0], db[1], "antwort-<id>.json", "protokoll-<id>.jsonl",
                 "auftrag-<id>.json"):
        assert teil in anleitung, teil


def test_antworten_werden_geprueft_und_mit_protokoll_abgeglichen(tmp_path, db):
    out = tmp_path / "auftraege"
    lc.auftraege_schreiben([KANDIDAT], out, "neu", kontext=KONTEXT, db_path=db[0], daten_dir=db[1])
    kid = KANDIDAT["id"]
    # So arbeitet der Subagent: Werkzeuge über die CLI, Protokoll in die Datei, Antwort als JSON.
    wz.main([db[0], "--daten", db[1], "--protokoll", str(out / f"protokoll-{kid}.jsonl"),
             "--slug", "musterstadt", "suche", "Folgevorlage"])
    (out / f"antwort-{kid}.json").write_text("```json\n" + json.dumps(dossier()) + "\n```", encoding="utf-8")
    w = wz.aus_verzeichnis(db[0], db[1], slug="musterstadt", lies_sidecar=lambda s, d: None)
    r = lc.antworten_einlesen(out, w.volltext, werkzeuge=w)
    assert len(r["funde"]) == 1 and r["verworfen"] == [] and r["fehlend"] == []
    f = r["funde"][0]
    assert f["herkunft"] == "rueckblick" and f["bestand"] is True
    assert f["erzeugt"]["laufzeit"] == "claude"
    assert f["offen"][1]["abwesenheit_geprueft"]["treffer"] == 0
    assert f["offen"][2]["abwesenheit_geprueft"] is None
    assert r["bericht"]["belege_verworfen"] == 0 and r["bericht"]["funde"] == 1


def test_fehlende_und_kaputte_antworten_stehen_im_bericht(tmp_path, db):
    out = tmp_path / "auftraege"
    k2 = {**KANDIDAT, "id": "k-bbbbbbbbbbbb"}
    lc.auftraege_schreiben([KANDIDAT, k2], out, "neu", kontext=KONTEXT, db_path=db[0], daten_dir=db[1])
    (out / f"antwort-{KANDIDAT['id']}.json").write_text("kein JSON", encoding="utf-8")
    w = wz.aus_verzeichnis(db[0], db[1], slug="musterstadt", lies_sidecar=lambda s, d: None)
    r = lc.antworten_einlesen(out, w.volltext, werkzeuge=w)
    assert r["funde"] == [] and r["fehlend"] == ["k-bbbbbbbbbbbb"]
    assert r["verworfen"][0]["grund"].startswith("Antwort unlesbar")


# --- Rückblick: Kandidaten bündeln, Ergebnis ins Journal --------------------------------------

def _k(kid, signal, vid):
    return {"id": kid, "signal": signal, "slug": "musterstadt", "vorlage_id": vid,
            "fundstelle": "x" * 600, "ausloeser": "a", "details": {"rolle": "vorlage"}}


def test_buendeln_ordnet_zu_und_bildet_einen_vertreter_je_vorlage():
    fund = {"id": "f-aaaaaaaaaaaa", "anker": {"vorlage_ids": ["musterstadt:1"]}, "akten": []}
    ks = [_k("k-1", "kostensprung", "musterstadt:1"),
          _k("k-2", "mitwirkungsverbot", "musterstadt:2"),
          _k("k-3", "kostensprung", "musterstadt:2"),
          _k("k-4", "abweichler", "musterstadt:3")]
    vertreter, buendel, zuordnung = lc.buendeln(ks, [fund])
    assert zuordnung == {"k-1": "f-aaaaaaaaaaaa"}
    # Vertreter ist das Signal, das im Katalog vorn steht; die anderen reisen als Hinweis mit.
    v2 = next(v for v in vertreter if v["vorlage_id"] == "musterstadt:2")
    assert v2["id"] == "k-3"
    weitere = v2["details"]["weitere_hinweise_derselben_vorlage"]
    assert [w["signal"] for w in weitere] == ["mitwirkungsverbot"]
    assert len(weitere[0]["fundstelle"]) <= 400
    assert buendel == {"k-3": ["k-3", "k-2"], "k-4": ["k-4"]}
    assert "weitere_hinweise_derselben_vorlage" not in next(v for v in vertreter if v["id"] == "k-4")["details"]


def test_rueckblick_ergebnis_doppelte_funde_werden_zugeordnet():
    reps = {"k-3": _k("k-3", "kostensprung", "musterstadt:2"),
            "k-4": _k("k-4", "abweichler", "musterstadt:2"),
            "k-5": _k("k-5", "abweichler", "musterstadt:5")}
    f3 = {"id": "f-333333333333", "staerke": "mittel", "anker": {"vorlage_ids": ["musterstadt:2"]}, "akten": [],
          "zuordnung": {"bestaetigt_durch": ["k-3"]}}
    f4 = {"id": "f-444444444444", "staerke": "stark", "anker": {"vorlage_ids": ["musterstadt:2", "musterstadt:9"]},
          "akten": [], "zuordnung": {"bestaetigt_durch": ["k-4"]}}
    eingelesen = {"funde": [f3, f4],
                  "verworfen": [{"kandidat_id": "k-5", "grund": "Agent: Routine"}],
                  "fehlend": []}
    buendel = {"k-3": ["k-3", "k-2"], "k-4": ["k-4"], "k-5": ["k-5", "k-6"]}
    neu, updates = lc.rueckblick_ergebnis(eingelesen, buendel, reps, heute="2026-10-12")
    # Der starke Fund gewinnt, der doppelte geht als Bestätigung an ihn.
    assert [f["id"] for f in neu] == ["f-444444444444"]
    assert neu[0]["zuordnung"]["bestaetigt_durch"] == ["k-4", "k-3", "k-2"]
    assert updates["k-2"] == ("fund", {"fund_id": "f-444444444444", "zugeordnet": True, "am": "2026-10-12",
                                       "rueckblick": True})
    assert updates["k-4"][1]["zugeordnet"] is False
    assert updates["k-6"] == ("verworfen", {"grund": "Agent: Routine", "am": "2026-10-12", "rueckblick": True})


def test_rueckblick_ergebnis_fehlende_antwort_bleibt_offen():
    neu, updates = lc.rueckblick_ergebnis({"funde": [], "verworfen": [], "fehlend": ["k-7"]},
                                          {"k-7": ["k-7", "k-8"]}, {}, heute="2026-10-12")
    assert neu == [] and updates == {}


def test_rueckblick_ergebnis_gleiche_fund_id_wird_ein_fund():
    # Zwei Vertreter verschiedener Vorlagen, dasselbe Hauptsignal und derselbe Anker:
    # storyalarm_fund.fund_id gibt beiden dieselbe Id.
    reps = {"k-1": _k("k-1", "aufsichts_konflikt", "musterstadt:1"),
            "k-2": _k("k-2", "aufsichts_konflikt", "musterstadt:2")}
    f1 = {"id": "f-111111111111", "staerke": "mittel", "anker": {"vorlage_ids": ["musterstadt:9"]},
          "akten": [], "zuordnung": {"bestaetigt_durch": ["k-1"]}}
    f2 = {**f1, "zuordnung": {"bestaetigt_durch": ["k-2"]}}
    neu, updates = lc.rueckblick_ergebnis({"funde": [f1, f2], "verworfen": [], "fehlend": []},
                                          {"k-1": ["k-1"], "k-2": ["k-2"]}, reps, heute="2026-10-12")
    assert [f["id"] for f in neu] == ["f-111111111111"]
    assert neu[0]["zuordnung"]["bestaetigt_durch"] == ["k-1", "k-2"]
    assert updates["k-2"][1]["zugeordnet"] is True


def test_rueckblick_ergebnis_inhaltliche_doppel_gehen_an_das_ziel():
    # Das Urteil „derselbe Vorgang“ kommt von außen (Abgleich der Titel durch einen
    # Agenten); Ziel ist ein neuer oder ein schon veröffentlichter Fund.
    reps = {"k-1": _k("k-1", "kostensprung", "musterstadt:1"),
            "k-2": _k("k-2", "kostensprung", "musterstadt:2"),
            "k-3": _k("k-3", "aufsichts_konflikt", "musterstadt:3")}
    f1 = {"id": "f-111111111111", "staerke": "stark", "anker": {"vorlage_ids": ["musterstadt:1"]}, "akten": [],
          "zuordnung": {"bestaetigt_durch": ["k-1"]}}
    f2 = {"id": "f-222222222222", "staerke": "stark", "anker": {"vorlage_ids": ["musterstadt:2"]}, "akten": [],
          "zuordnung": {"bestaetigt_durch": ["k-2"]}}
    f3 = {"id": "f-333333333333", "staerke": "mittel", "anker": {"vorlage_ids": ["musterstadt:3"]}, "akten": [],
          "zuordnung": {"bestaetigt_durch": ["k-3"]}}
    neu, updates = lc.rueckblick_ergebnis(
        {"funde": [f1, f2, f3], "verworfen": [], "fehlend": []},
        {"k-1": ["k-1"], "k-2": ["k-2"], "k-3": ["k-3"]}, reps, heute="2026-10-12",
        doppelt={"f-222222222222": "f-111111111111", "f-333333333333": "f-0d9183b61dcb"})
    assert [f["id"] for f in neu] == ["f-111111111111"]
    assert neu[0]["zuordnung"]["bestaetigt_durch"] == ["k-1", "k-2"]
    assert updates["k-3"][1] == {"fund_id": "f-0d9183b61dcb", "zugeordnet": True, "am": "2026-10-12",
                                 "rueckblick": True}


def test_rueckblick_ergebnis_nimmt_die_vertreterliste_aus_buendeln():
    # Runbook: buendeln() → Aufträge → antworten_einlesen() → rueckblick_ergebnis(…, vertreter, …)
    ks = [_k("k-1", "kostensprung", "musterstadt:1"), _k("k-2", "abweichler", "musterstadt:1")]
    vertreter, buendel, _ = lc.buendeln(ks, [])
    f = {"id": "f-111111111111", "staerke": "stark", "anker": {"vorlage_ids": ["musterstadt:1"]},
         "akten": [], "zuordnung": {"bestaetigt_durch": ["k-1"]}}
    neu, updates = lc.rueckblick_ergebnis({"funde": [f], "verworfen": [], "fehlend": []},
                                          buendel, vertreter, heute="2026-10-12")
    assert [x["id"] for x in neu] == ["f-111111111111"]
    assert set(updates) == {"k-1", "k-2"}
