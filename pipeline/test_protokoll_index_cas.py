"""Der Protokoll-Index verliert die Aenderung eines parallelen Laufes nicht mehr.

Gefunden am 16.09.2026 beim Aufteilen des Stundenlaufs: `schreibe_index` schrieb
das ganze Objekt unbedingt, waehrend `build_summaries` den Index zu Lauf-BEGINN
laedt und am ENDE zurueckschreibt. Zwei ueberlappende Laeufe machten sich damit
spurlos rueckgaengig — letzter Schreiber gewinnt, ohne Fehler, ohne Log. Genau
der Fall, den die Projektregel „Sidecars sind die Wahrheit" verbietet.

Mit dem Split ist das keine Theorie mehr: der Nachlauf-Job schreibt den Index,
und ein Hand-Lauf von `build_summaries` daneben ist Alltag (Backfill, Rebuild).
"""
import json

import protokollauszug as PA
from fake_gcs import FakeBucket

KEY = PA.INDEX_KEY


def _index(gescannt=None, fundstellen=None):
    return {"gescannt": gescannt or {}, "fundstellen": fundstellen or {}}


def test_der_parallele_lauf_ueberlebt_den_konflikt():
    """Der Kern: A und B lesen denselben Stand, B schreibt zuerst, A danach.

    Vor dem Fix waere Bs Beitrag nach As Upload spurlos weg gewesen.
    """
    bucket = FakeBucket({KEY: json.dumps(_index({"p1": "a"}, {"v1": ["s1"]}))})
    einmal = [True]

    def stoere():
        if einmal and einmal.pop():
            bucket.setze(KEY, _index({"p1": "a", "p2": "b"}, {"v1": ["s1"], "v2": ["s2"]}))

    bucket.vor_put = stoere
    # Unser Lauf hat p3 dazugelernt.
    PA.schreibe_index(bucket, _index({"p1": "a", "p3": "c"}, {"v1": ["s1"], "v3": ["s3"]}),
                      ersetzend=False)

    stand = bucket.json(KEY)
    assert set(stand["gescannt"]) == {"p1", "p2", "p3"}, "fremder Beitrag verloren"
    assert set(stand["fundstellen"]) == {"v1", "v2", "v3"}


def test_der_eigene_stand_gewinnt_je_schluessel():
    # Beide kennen v1, unserer ist der frischere Scan -> unserer zaehlt.
    bucket = FakeBucket({KEY: json.dumps(_index({"p1": "alt"}, {"v1": ["alt"]}))})
    PA.schreibe_index(bucket, _index({"p1": "neu"}, {"v1": ["neu"]}), ersetzend=False)
    stand = bucket.json(KEY)
    assert stand["gescannt"]["p1"] == "neu"
    assert stand["fundstellen"]["v1"] == ["neu"]


def test_ein_rebuild_raeumt_veraltete_fundstellen_wirklich_weg():
    """Der Rebuild ist ersetzend, nicht additiv — sonst kaeme der Muell zurueck.

    `build_summaries --rebuild-protokolle` entfernt veraltete Fundstellen. Ein
    additiver Merge holte sie aus dem alten Stand zurueck: der Rebuild liefe
    durch, meldete Erfolg, und die Geister-Segmente stuenden wieder da.
    """
    bucket = FakeBucket({KEY: json.dumps(_index({"p1": "a"}, {"v1": ["geist"], "v2": ["x"]}))})
    PA.schreibe_index(bucket, _index({"p1": "a"}, {"v2": ["x"]}), ersetzend=True)
    assert bucket.json(KEY)["fundstellen"] == {"v2": ["x"]}


def test_auch_der_rebuild_schreibt_mit_precondition():
    # Ersetzend heisst NICHT bedingungslos: auch hier laeuft der Schreibvorgang
    # ueber cas_update, damit er nie in einen halben fremden Schreibvorgang faellt.
    import inspect
    quelle = inspect.getsource(PA.schreibe_index)
    assert "cas_update" in quelle
    assert "put_bytes" not in quelle


def test_build_summaries_schreibt_den_rebuild_ersetzend():
    import inspect
    import build_summaries
    quelle = inspect.getsource(build_summaries.run)
    assert "schreibe_index(s3, index, ersetzend=rebuild_protokolle)" in quelle


def test_das_reparatur_werkzeug_entfernt_wirklich(monkeypatch):
    """Zweiter entfernender Aufrufer: `repair_protokollauszuege.reklassifizieren`.

    `index_bereinigen` streicht Fundstellen mit toter Alt-URL und loescht die
    Vorlage ganz aus `fundstellen`, wenn nichts uebrig bleibt. Additiv gemerged
    kam genau dieser Schluessel aus dem fremden Stand zurueck — das Werkzeug
    meldete "1 Eintrag gestrichen" und die tote Fundstelle stand wieder da.
    """
    import repair_protokollauszuege as RP
    bucket = FakeBucket({KEY: json.dumps(
        _index({"alt://weg.pdf": "x"},
               {"v1": [{"pdf_url": "alt://weg.pdf"}], "v2": [{"pdf_url": "gut://bleibt.pdf"}]}))})
    pindex = PA.lade_index(bucket)
    weg = RP.index_bereinigen(pindex, {"alt://weg.pdf": {"url": "neu://da.pdf"}})
    assert weg, "Vorbedingung: das Werkzeug hat etwas zu streichen"

    PA.schreibe_index(bucket, pindex, ersetzend=True)

    assert sorted(bucket.json(KEY)["fundstellen"]) == ["v2"], "tote Fundstelle zurueckgekehrt"


def test_der_aufraeumer_schreibt_ersetzend():
    import inspect
    import repair_protokollauszuege as RP
    quelle = inspect.getsource(RP.reklassifizieren)
    assert "schreibe_index(bucket, pindex, ersetzend=True)" in quelle


def test_wer_schreibt_muss_sich_entscheiden():
    """`ersetzend` hat bewusst KEINEN Default — der waere ein Datenverlust-Fallstrick.

    Ein additiver Merge kann ein vollstaendiges Loeschen prinzipiell nie
    abbilden: er kennt nur "vorhanden" und "nicht erwaehnt", und beides liest er
    als "behalten". Ein Default hiesse also, dass jeder neue Aufrufer, der
    entfernt statt ergaenzt, den Fehler stillschweigend erbt — genau so ist er
    am 16.09.2026 zweimal entstanden, beim Rebuild und beim Reparatur-Werkzeug.
    Wer schreibt, soll die Frage beantworten muessen.
    """
    bucket = FakeBucket({KEY: json.dumps(_index())})
    with __import__("pytest").raises(TypeError):
        PA.schreibe_index(bucket, _index())
