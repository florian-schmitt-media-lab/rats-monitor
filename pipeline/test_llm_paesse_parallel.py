"""Die drei LLM-Pässe laufen parallel und schreiben dasselbe wie seriell.

Kurzzusammenfassungen, Beschluss-Status und Sitzungsvorschau rufen das Modell
seit 2026-09-28 über `llm_pool.geordnet` (Pool, Reihenfolge erhalten). Hier
läuft jeder Pass zweimal über dieselben N Items, einmal mit einem Worker und
einmal mit sechs, gegen einen Fake-Bucket mit echter Generation-Precondition
und einen Fake-Client, der die späten Items zuerst fertig werden lässt. Verlangt
wird: gleiche Artefakte, gleiche Zähler, gleiche Log-Zeilen in gleicher Folge.

Die Zuordnungsprüfung (`_zuordnung_*`) hat eine Kontrolle: mit einem Pool, der
die Ergebnisse um eine Stelle verschiebt, MUSS sie anschlagen. Sonst bewiese
ein grüner Lauf nichts, denn bei einem Fake, der für alle Items dasselbe
liefert, wären serieller und paralleler Lauf auch bei vertauschter Zuordnung
gleich.
"""
import contextlib
import re
import threading
import time

import pytest

import build_beschluss_status as bbs
import build_sitzungs_summaries as bss
import build_summaries as bsum
import llm
import llm_pool
import openai_summary
from fake_gcs import FakeBucket

N = 8
NOW = "2026-09-28T10:00:00+00:00"
BASE = "https://storage.googleapis.com/example-ratsmonitor-data"


_GLEICHZEITIG = {"jetzt": 0, "max": 0}
_SPERRE = threading.Lock()


def _jitter(nr: int):
    # Das erste Item braucht am längsten: im Pool werden die Items rückwärts
    # fertig. Eine Reihenfolge-Annahme im Code fällt so sicher auf. Nebenbei
    # wird mitgezählt, wie viele Aufrufe gleichzeitig liefen.
    with _SPERRE:
        _GLEICHZEITIG["jetzt"] += 1
        _GLEICHZEITIG["max"] = max(_GLEICHZEITIG["max"], _GLEICHZEITIG["jetzt"])
    time.sleep(0.004 * (N - nr))
    with _SPERRE:
        _GLEICHZEITIG["jetzt"] -= 1


def _hoechstens_gleichzeitig(lauf, monkeypatch, workers):
    _GLEICHZEITIG.update(jetzt=0, max=0)
    lauf(monkeypatch, workers)
    return _GLEICHZEITIG["max"]


def _mit_workers(monkeypatch, n):
    monkeypatch.setattr(llm_pool, "WORKERS", n)


@contextlib.contextmanager
def _vertauschter_pool(fn, items, *, workers=None):
    """Kontrolle: ein Pool, der jedes Modell-Ergebnis dem nächsten Item mit
    Modellaufruf zuordnet. Items ohne Aufruf (Sitzungsvorschau: kein Text, zu
    kurz) liefern None und bleiben stehen, sonst stürzte der Lauf ab, statt
    falsch zu schreiben, und die Kontrolle prüfte das Falsche."""
    with _ECHT(fn, items, workers=workers) as paare:
        paare = list(paare)
    mit = [n for n, (_, e) in enumerate(paare) if e is not None]
    ergebnisse = [e for _, e in paare]
    for von, nach in zip(mit, mit[1:] + mit[:1]):
        ergebnisse[nach] = paare[von][1]
    yield zip([i for i, _ in paare], ergebnisse)


_ECHT = llm_pool.geordnet


# --- Kurzzusammenfassungen (build_summaries.run) ----------------------------

def _vorlage(nr):
    url = f"{BASE}/melle/vorlagen/V{nr}/00_vorlage.pdf"
    return {"id": f"melle:{nr}", "slug": "melle", "vorlagenart": "Antrag",
            "betreff": f"Antrag {nr}", "pdf_view_url": url,
            "dokumente": [{"rolle": "vorlage", "label": "Vorlage", "url": url,
                           "reihenfolge": 0}]}


def _summaries_lauf(monkeypatch, workers, *, kaputt=None, ohne_text=()):
    _mit_workers(monkeypatch, workers)
    records = [_vorlage(nr) for nr in range(N)]
    s3 = FakeBucket({f"melle/text/V{nr}__00_vorlage.txt":
                     f"Antragstext der Vorlage melle:{nr}.".encode()
                     for nr in range(N) if nr not in ohne_text})

    def generate(text, prompt=None, kontext=None, **_):
        nr = int(re.search(r"melle:(\d+)", text).group(1))
        _jitter(nr)
        if nr == kaputt:
            raise openai_summary.OpenAIError("HTTP 429")
        return f"**Zusammenfassung** für melle:{nr}"

    zeilen = []
    stats = bsum.run(s3=s3, records=records, sitzungen=[], generate=generate,
                     now=NOW, log=zeilen.append)
    return stats, zeilen, s3.json(bsum.SUMMARIES_KEY, default={})


def _zuordnung_summaries(artefakt):
    for vid, eintrag in artefakt.items():
        assert eintrag["text"] == f"**Zusammenfassung** für {vid}", vid


def test_summaries_parallel_schreibt_dasselbe_wie_seriell(monkeypatch):
    seriell = _summaries_lauf(monkeypatch, 1, ohne_text={2})
    parallel = _summaries_lauf(monkeypatch, 6, ohne_text={2})
    assert parallel == seriell
    stats, _, artefakt = parallel
    assert stats["generated"] == N - 1 and stats["skipped_no_text"] == 1
    assert len(artefakt) == N - 1
    _zuordnung_summaries(artefakt)


def test_summaries_ein_fehler_kippt_die_nachbarn_nicht(monkeypatch):
    stats, zeilen, artefakt = _summaries_lauf(monkeypatch, 6, kaputt=3)
    assert stats["errors"] == 1 and stats["generated"] == N - 1
    assert "melle:3" not in artefakt and len(artefakt) == N - 1
    # Die Fehlerzeile steht an der Stelle ihres Items, nicht wo sie fertig wurde.
    assert [z.split()[1] for z in zeilen if "melle:" in z] == \
        ["ok"] * 3 + ["ERROR"] + ["ok"] * (N - 4)
    _zuordnung_summaries(artefakt)


def test_summaries_kontrolle_vertauschte_zuordnung_faellt_auf(monkeypatch):
    monkeypatch.setattr(llm_pool, "geordnet", _vertauschter_pool)
    _, _, artefakt = _summaries_lauf(monkeypatch, 6)
    with pytest.raises(AssertionError):
        _zuordnung_summaries(artefakt)


# --- Erneuern (build_summaries.erneuern) -------------------------------------

def _erneuern_lauf(monkeypatch, workers):
    _mit_workers(monkeypatch, workers)
    records = [_vorlage(nr) for nr in range(N)]
    objekte = {bsum.SUMMARIES_KEY:
               ("{" + ",".join(f'"melle:{nr}": {{"text": "alt"}}'
                               for nr in range(N)) + "}").encode()}
    for rec in records:
        nr = rec["id"].split(":")[1]
        key = bsum.build_markup.markup_key_for(rec)
        objekte[key] = f"[fett]Neu[/fett] Vorlage melle:{nr}".encode()
    s3 = FakeBucket(objekte)

    def generate(text, prompt=None, **_):
        nr = int(re.search(r"melle:(\d+)", text).group(1))
        _jitter(nr)
        return f"**Zusammenfassung** für melle:{nr}"

    zeilen = []
    stats = bsum.erneuern(s3=s3, records=records, art="Antrag",
                          generate=generate, now=NOW, log=zeilen.append)
    return stats, zeilen, s3.json(bsum.SUMMARIES_KEY)


def test_erneuern_parallel_schreibt_dasselbe_wie_seriell(monkeypatch):
    seriell = _erneuern_lauf(monkeypatch, 1)
    parallel = _erneuern_lauf(monkeypatch, 6)
    assert parallel == seriell
    assert parallel[0]["erneuert"] == N
    _zuordnung_summaries(parallel[2])


# --- Beschluss-Status (build_beschluss_status.run) ---------------------------

def _beschluss_records():
    records, fundstellen = [], {}
    for nr in range(N):
        vid = f"melle:{nr}"
        records.append({"id": vid, "slug": "melle",
                        "vorlagenart": "Beschlussvorlage",
                        "vorlagennummer": f"VO/2026/{nr}",
                        "betreff": f"Vorlage {nr}", "beratungen": []})
        fundstellen[vid] = [{
            "sitzung_id": f"s{nr}", "gremium": "Rat",
            "sitzungsdatum": "2026-06-17", "pdf_url": f"https://example/s{nr}.pdf",
            "auszug": f"TOP {nr} Beschluss: Vorlage Nummer {nr} ist "
                      f"einstimmig angenommen",
            "ergebnis": True}]
    return records, {"gescannt": {}, "fundstellen": fundstellen}


def _beschluss_lauf(monkeypatch, workers, *, kaputt=None):
    _mit_workers(monkeypatch, workers)
    records, index = _beschluss_records()
    s3 = FakeBucket()

    def llm_aufruf(system, user, **_):
        nr = int(re.search(r"Vorlage Nummer (\d+)", user).group(1))
        _jitter(nr)
        if nr == kaputt:
            raise llm.LLMError("HTTP 500")
        return {"ergebnis": "angenommen" if nr % 2 else "abgelehnt",
                "mehrheit": "einstimmig",
                "beleg": f"Vorlage Nummer {nr} ist einstimmig angenommen"}

    zeilen = []
    stats = bbs.run(s3=s3, records=records, index=index, llm_aufruf=llm_aufruf,
                    now=NOW, log=zeilen.append)
    return stats, zeilen, s3.json(bbs.STATUS_KEY, default={})


def _zuordnung_beschluss(artefakt):
    for vid, eintrag in artefakt["status"].items():
        nr = int(vid.split(":")[1])
        assert f"Nummer {nr} " in eintrag["beleg"], vid
        assert eintrag["pdf_url"] == f"https://example/s{nr}.pdf", vid
        assert eintrag["ergebnis"] == ("angenommen" if nr % 2 else "abgelehnt"), vid


def test_beschluss_parallel_schreibt_dasselbe_wie_seriell(monkeypatch):
    seriell = _beschluss_lauf(monkeypatch, 1)
    parallel = _beschluss_lauf(monkeypatch, 6)
    assert parallel == seriell
    assert parallel[0]["klassifiziert"] == N
    _zuordnung_beschluss(parallel[2])


def test_beschluss_ein_fehler_kippt_die_nachbarn_nicht(monkeypatch):
    stats, zeilen, artefakt = _beschluss_lauf(monkeypatch, 6, kaputt=5)
    assert stats["errors"] == 1 and stats["klassifiziert"] == N - 1
    assert "melle:5" not in artefakt["status"]
    assert [z.split()[1] for z in zeilen if "melle:" in z] == \
        ["ok"] * 5 + ["ERROR"] + ["ok"] * (N - 6)
    _zuordnung_beschluss(artefakt)


def test_beschluss_kontrolle_vertauschte_zuordnung_faellt_auf(monkeypatch):
    monkeypatch.setattr(llm_pool, "geordnet", _vertauschter_pool)
    _, _, artefakt = _beschluss_lauf(monkeypatch, 6)
    with pytest.raises(AssertionError):
        _zuordnung_beschluss(artefakt)


# --- Sitzungsvorschau (build_sitzungs_summaries.run) -------------------------

LANG = "Tagesordnung mit echtem Inhalt. " * 30


def _sitzung(nr):
    return {"id": f"amt:{nr}", "slug": "amt", "stadt": "Amt", "kommune": "Amt",
            "gremium": "Rat", "sitzungsdatum": f"2026-10-{10 + nr:02d}",
            "oeffentlich": None,
            "dokumente": [{"doktyp": "einladung", "label": "Einladung",
                           "url": f"{BASE}/amt/sitzungen/S{nr}/einladung.pdf"}]}


def _sitzungs_lauf(monkeypatch, workers, *, kaputt=None, limit=None):
    _mit_workers(monkeypatch, workers)
    monkeypatch.setattr(bss, "FENSTER_TAGE", 90)
    # Dieser Stand liefert keinen Einladungs-Prompt mit; ohne ihn bliebe der
    # Pass aus. Für die Pool-Mechanik reicht ein Test-Rollentext.
    monkeypatch.setattr(bss.summary_prompt, "EINLADUNG_PROMPT",
                        "Testrolle in {GEBIET}.")
    sitzungen = [_sitzung(nr) for nr in range(N)]
    objekte = {}
    for nr in range(N):
        key = bss._sidecar(sitzungen[nr]["dokumente"][0]["url"], "amt")
        if nr == 1:
            continue                                   # kein Sidecar
        # Sitzung 4 trägt nur ein Anschreiben: zu kurz, ohne Modellaufruf.
        objekte[key] = (f"Sitzung amt:{nr}. " + ("" if nr == 4 else LANG)).encode()
    s3 = FakeBucket(objekte)

    def generate(modell_input):
        nr = int(re.search(r"Sitzung amt:(\d+)", modell_input).group(1))
        _jitter(nr)
        if nr == kaputt:
            raise openai_summary.OpenAIError("HTTP 500")
        return "KEINE VORSCHAU" if nr == 6 else f"Vorschau für amt:{nr}"

    zeilen = []
    stats = bss.run(s3=s3, sitzungen=sitzungen, heute="2026-09-28", now=NOW,
                    generate=generate, limit=limit, log=zeilen.append)
    return stats, zeilen, s3.json(bss.ARTEFAKT_KEY, default={})


def _zuordnung_sitzungen(artefakt):
    for sid, eintrag in artefakt.items():
        if "text" in eintrag:
            assert eintrag["text"] == f"Vorschau für {sid}", sid
            nr = sid.split(":")[1]
            assert eintrag["quellen"][0]["url"].endswith(f"/S{nr}/einladung.pdf"), sid


def test_sitzungen_parallel_schreibt_dasselbe_wie_seriell(monkeypatch):
    seriell = _sitzungs_lauf(monkeypatch, 1)
    parallel = _sitzungs_lauf(monkeypatch, 6)
    assert parallel == seriell
    stats, zeilen, artefakt = parallel
    assert (stats["generated"], stats["zu_kurz"], stats["kein_thema"],
            stats["skipped_no_text"], stats["versucht"]) == (N - 3, 1, 1, 1, N - 2)
    assert artefakt["amt:4"]["uebersprungen"] == "zu_kurz"
    assert artefakt["amt:6"]["uebersprungen"] == "kein_thema"
    _zuordnung_sitzungen(artefakt)


def test_sitzungen_deckel_zaehlt_weiter_modellaufrufe(monkeypatch):
    # limit=3: amt:0, amt:2, amt:3 bekommen einen Aufruf; amt:1 (kein Text)
    # und alles ab amt:4 bleiben unangetastet, parallel wie seriell.
    seriell = _sitzungs_lauf(monkeypatch, 1, limit=3)
    parallel = _sitzungs_lauf(monkeypatch, 6, limit=3)
    assert parallel == seriell
    assert sorted(parallel[2]) == ["amt:0", "amt:2", "amt:3"]


def test_sitzungen_ein_fehler_kippt_die_nachbarn_nicht(monkeypatch):
    stats, zeilen, artefakt = _sitzungs_lauf(monkeypatch, 6, kaputt=2)
    assert stats["errors"] == 1 and stats["generated"] == N - 4
    assert "amt:2" not in artefakt
    assert any("ERROR  amt:2" in z for z in zeilen)
    _zuordnung_sitzungen(artefakt)


def test_sitzungen_kontrolle_vertauschte_zuordnung_faellt_auf(monkeypatch):
    monkeypatch.setattr(llm_pool, "geordnet", _vertauschter_pool)
    _, _, artefakt = _sitzungs_lauf(monkeypatch, 6)
    with pytest.raises(AssertionError):
        _zuordnung_sitzungen(artefakt)


# --- wirklich parallel, und mit einem Worker wirklich seriell ----------------

@pytest.mark.parametrize("lauf", [_summaries_lauf, _erneuern_lauf,
                                  _beschluss_lauf, _sitzungs_lauf])
def test_pass_ruft_das_modell_gleichzeitig_und_seriell_nie(monkeypatch, lauf):
    # Ohne diese Probe blieben alle Gleichheitstests grün, wenn ein Pass den
    # Pool umginge oder ihn fest mit einem Worker riefe.
    assert _hoechstens_gleichzeitig(lauf, monkeypatch, 6) > 1
    assert _hoechstens_gleichzeitig(lauf, monkeypatch, 1) == 1
