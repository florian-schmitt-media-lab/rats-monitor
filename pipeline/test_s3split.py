"""Tests für den Zeit-Split der Frontend-Indexe (`s3split.py`).

`data/explorer.json` geht komplett als RSC-Payload an jeden Explorer-Besucher.
Bei 7.105 Vorlagen sind das 10,2 MB; der Archiv-Backfill einer Stadt (ab
2021-06-01, +3.274 Vorlagen) machte daraus ~14 MB. Deshalb liefert die
Pipeline zusätzlich eine geteilte Fassung: die letzten `AKTUELL_MONATE`
Monate als Standard-Ladung, den Rest als Archiv-Datei, die das Frontend nur
nachlädt, wenn jemand sucht oder den Zeitraum aufzieht. Seit dem 2026-09-16
sind es 6 Monate statt 12 — die Begründung steht am Fenster-Test.

**Der Split ist eine ABLEITUNG, kein Umzug.** `explorer.json` und
`sitzungen.json` bleiben die eine, volle Wahrheit — rund zwei Dutzend Leser
hängen daran (Volltext-Bau, Index-Heilung, Abo-Korpus, Detailseiten,
Gebiets-Aggregation, Analytics). Wer eine Ableitung nicht kennt, liest weiter
die volle Datei und kann deshalb nicht still blind werden.
"""
import json
from datetime import date

import fake_gcs
import s3split as S


def _v(nr, datum):
    return {"id": f"oparla:{nr}", "slug": "oparla",
            "vorlagennummer": nr, "freigabedatum": datum}


# ---- Schnittdatum -----------------------------------------------------------
def test_das_fenster_ist_sechs_monate_breit():
    """Die Fensterbreite ist eine Kostengrenze, keine Geschmacksfrage.

    Vercel weist eine ISR-vorgerenderte Seite ab 19,07 MB Antwortkörper ab
    (FALLBACK_BODY_TOO_LARGE). Am 2026-09-16 scheiterte das Deployment daran:
    /explorer wog 20,32 MB. Gemessen am selben Stand trägt die Aktuell-Ladung
    bei 12 Monaten 15,3 MB (7.210 Vorlagen + 3.225 Sitzungen), bei 6 Monaten
    7,5 MB (3.215 + 1.876) — daraus wurde ein Payload von ~12,5 MB. Wer die
    Zahl wieder hochdreht, deployt die Seite zurück gegen die Wand; das
    Wachstum liegt bei ~0,5 MB je Monat.

    Die Suche bleibt davon unberührt: sie läuft gegen die FTS-DB über den
    GANZEN Bestand, und ein Suchbegriff lädt das Archiv ohnehin nach
    (`brauchtArchiv`, lib/explorer-archiv.ts)."""
    assert S.AKTUELL_MONATE == 6


def test_der_schnitt_ist_der_monatsanfang_vor_sechs_monaten():
    assert S.schnitt_datum(date(2026, 8, 26)) == "2026-02-01"


def test_der_schnitt_ist_monatsgenau_nicht_taggenau():
    """Die Zeitraum-Auswahl des Explorers arbeitet monatsweise; eine
    taggenaue Grenze wanderte täglich und machte jeden ausgelieferten Stand
    eine Stunde später inkonsistent."""
    assert S.schnitt_datum(date(2026, 8, 1)) == S.schnitt_datum(date(2026, 8, 31))


def test_der_schnitt_ueberlebt_den_jahreswechsel():
    assert S.schnitt_datum(date(2026, 1, 5)) == "2025-07-01"


def test_schnitt_plus_ist_der_folgemonat():
    assert S.naechster_monat("2025-08-01") == "2025-09-01"
    assert S.naechster_monat("2025-12-01") == "2026-01-01"


# ---- Aufteilung -------------------------------------------------------------
def test_juenger_als_der_schnitt_ist_aktuell():
    aktuell, archiv = S.teile([_v("A", "2026-05-01")], "freigabedatum", "2025-08-01")
    assert [r["vorlagennummer"] for r in aktuell] == ["A"]
    assert archiv == []


def test_aelter_als_der_schnitt_ist_archiv():
    aktuell, archiv = S.teile([_v("A", "2022-03-04")], "freigabedatum", "2025-08-01")
    assert aktuell == []
    assert [r["vorlagennummer"] for r in archiv] == ["A"]


def test_der_grenzmonat_steht_in_BEIDEN_dateien():
    """Die Lückenfreiheits-Garantie beim Monatswechsel. Rückt der Schnitt einen
    Monat vor, hat ein Client womöglich schon die neue Aktuell-Datei (ohne den
    alten Grenzmonat), aber noch die alte Archiv-Datei. Nur weil der Grenzmonat
    doppelt liegt, fehlt er in keiner Kombination. Doppelte werden im Frontend
    per id entfernt."""
    aktuell, archiv = S.teile([_v("A", "2025-08-15")], "freigabedatum", "2025-08-01")
    assert len(aktuell) == 1 and len(archiv) == 1


def test_ohne_datum_gilt_ein_eintrag_als_aktuell():
    """Ein Eintrag ohne Freigabedatum darf nie unsichtbar werden — und im
    Archiv wäre er es, solange niemand den Zeitraum aufzieht."""
    aktuell, archiv = S.teile([_v("A", None)], "freigabedatum", "2025-08-01")
    assert len(aktuell) == 1 and archiv == []


def test_sitzungen_werden_ueber_ihr_sitzungsdatum_geteilt():
    s = [{"id": "oparla:1", "sitzungsdatum": "2022-05-05"},
         {"id": "oparla:2", "sitzungsdatum": "2026-05-05"}]
    aktuell, archiv = S.teile(s, "sitzungsdatum", "2025-08-01")
    assert [r["id"] for r in aktuell] == ["oparla:2"]
    assert [r["id"] for r in archiv] == ["oparla:1"]


# ---- Schreiben --------------------------------------------------------------
def _lies(bucket, key):
    return json.loads(bucket.objects[key].decode("utf-8"))


def test_schreibe_explorer_legt_beide_dateien_an():
    b = fake_gcs.FakeBucket()
    S.schreibe_explorer(b, [_v("A", "2026-05-01"), _v("B", "2022-03-04")],
                        heute=date(2026, 8, 26))
    aktuell = _lies(b, S.EXPLORER_AKTUELL_KEY)
    archiv = _lies(b, S.EXPLORER_ARCHIV_KEY)
    assert aktuell["schnitt"] == "2026-02-01"
    assert [r["vorlagennummer"] for r in aktuell["records"]] == ["A"]
    assert [r["vorlagennummer"] for r in archiv["records"]] == ["B"]


def test_das_manifest_nennt_die_archiv_datei_und_ihre_spanne():
    """Ohne die Spanne kann das Frontend die Archiv-Monate gar nicht zur
    Auswahl stellen — und ohne Auswahl löst niemand das Nachladen aus."""
    b = fake_gcs.FakeBucket()
    S.schreibe_explorer(b, [_v("A", "2026-05-01"), _v("B", "2022-03-04"),
                            _v("C", "2023-07-09")], heute=date(2026, 8, 26))
    (eintrag,) = _lies(b, S.EXPLORER_AKTUELL_KEY)["archiv"]
    assert eintrag["key"] == S.EXPLORER_ARCHIV_KEY
    assert eintrag["von"] == "2022-03" and eintrag["bis"] == "2023-07"
    assert eintrag["anzahl"] == 2


def test_ohne_archiv_eintraege_bleibt_das_manifest_leer():
    """Bei einem Bestand ganz innerhalb des Fensters der Normalfall: das Frontend
    darf daraus ablesen, dass es nichts nachzuladen gibt."""
    b = fake_gcs.FakeBucket()
    S.schreibe_explorer(b, [_v("A", "2026-05-01")], heute=date(2026, 8, 26))
    assert _lies(b, S.EXPLORER_AKTUELL_KEY)["archiv"] == []


def test_das_archiv_wird_vor_der_aktuell_datei_geschrieben():
    """Reihenfolge mit Absicht: wandert der Schnitt gerade, ist der Grenzmonat
    nie in keiner der beiden Dateien — höchstens kurz in beiden."""
    b = fake_gcs.FakeBucket()
    S.schreibe_explorer(b, [_v("A", "2026-05-01"), _v("B", "2022-03-04")],
                        heute=date(2026, 8, 26))
    keys = [k for k, *_ in b.puts]
    assert keys.index(S.EXPLORER_ARCHIV_KEY) < keys.index(S.EXPLORER_AKTUELL_KEY)


def test_schreibe_sitzungen_nutzt_das_sitzungsdatum():
    b = fake_gcs.FakeBucket()
    S.schreibe_sitzungen(b, [{"id": "x:1", "sitzungsdatum": "2022-05-05"},
                             {"id": "x:2", "sitzungsdatum": "2026-05-05"}],
                         heute=date(2026, 8, 26))
    assert [r["id"] for r in _lies(b, S.SITZUNGEN_AKTUELL_KEY)["records"]] == ["x:2"]
    assert [r["id"] for r in _lies(b, S.SITZUNGEN_ARCHIV_KEY)["records"]] == ["x:1"]
