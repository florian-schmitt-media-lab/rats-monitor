"""Das Archiv bekommt keine Kurzzusammenfassungen — auch nicht auf Umwegen.

Florians Entscheidung zum Archiv-Backfill eines Stadtportals (2026-08-27): die
~1.900 Alt-Vorlagen mit registriertem Prompt bekommen KEINE Zusammenfassung
(~8 EUR, für Recherche-Material nicht nötig). Den Einmal-Lauf einfach
wegzulassen genuegt dafür NICHT — genau derselbe Denkfehler wie bei der
OCR-Bremse, nur eine Pipeline weiter:

`pending()` reiht FEHLENDE Zusammenfassungen vor veralteten, und der
stündliche Lauf arbeitet 25 pro Durchgang ab (`scrape_incremental`:
`summarize.run(s3=s3, limit=25)`). Die Archiv-Vorlagen wären also nicht
waehrend des Backfills bezahlt worden, sondern **danach, still, über gut drei
Tage verteilt** — zum selben Preis.

Die Bremse hängt deshalb dauerhaft am Job, nicht am Einmal-Lauf. Drei
Eigenschaften teilt sie bewusst mit `ocr_backfill.MAX_ALTER_TAGE`:

- **rollierend statt Stichdatum** (ein Datum müsste jemand pflegen und
  veraltet still),
- **ohne bekanntes Datum wird zusammengefasst** — ein fehlendes
  Freigabedatum ist kein Beleg für „alt", und ALLRIS classic wie regisafe
  führen gar keins; andersherum entschieden fielen zwei ganze RIS-Familien
  aus dem Feature,
- **Default 0 = aus**: ohne ausdrueckliche Setzung ändert sich nichts.

Was die Bremse NICHT anfasst: den Fundstellen-Index und das Kontext-Artefakt.
Beide entstehen in `run()` aus `alle_records`, also aus dem ungefilterten
Bestand — sonst verlöre `build_beschluss_status` seine Grundlage (der
Beschluss-Status ist mit `gpt-5.4-nano` billig und bleibt gewollt) und die
Kontexte aller uebrigen Kommunen würden gelöscht.
"""
import build_summaries as bs


def _rec(id_, datum, art="Beschlussvorlage"):
    return {"id": id_, "slug": "oparla", "vorlagenart": art,
            "freigabedatum": datum, "betreff": "x", "dokumente": []}


HEUTE = "2026-08-27"


def test_ohne_bremse_bleibt_alles_drin():
    recs = [_rec("a", "2021-06-15"), _rec("b", "2026-08-01")]
    assert bs.juenger_als(recs, 0, heute=HEUTE) == recs
    assert bs.juenger_als(recs, None, heute=HEUTE) == recs


def test_die_bremse_haelt_die_archiv_vorlage_zurueck():
    alt, neu = _rec("a", "2021-06-15"), _rec("b", "2026-08-01")
    assert bs.juenger_als([alt, neu], 500, heute=HEUTE) == [neu]


def test_der_laufende_bestand_bleibt_unberuehrt():
    # Aeltestes Freigabedatum im laufenden 12-Monats-Bestand am 2026-08-26:
    # 433 Tage alt. 500 Tage trennen Betrieb und Archiv sauber.
    vor_433 = "2025-06-20"
    recs = [_rec("a", vor_433)]
    assert bs.juenger_als(recs, 500, heute=HEUTE) == recs


def test_ohne_freigabedatum_wird_zusammengefasst():
    ohne = _rec("a", None)
    leer = _rec("b", "")
    assert bs.juenger_als([ohne, leer], 500, heute=HEUTE) == [ohne, leer]


def test_ein_unlesbares_datum_gilt_nicht_als_alt():
    kaputt = _rec("a", "irgendwann")
    assert bs.juenger_als([kaputt], 500, heute=HEUTE) == [kaputt]


def test_die_grenze_selbst_bleibt_drin():
    # 2026-08-27 minus 500 Tage = 2025-04-14.
    assert bs.juenger_als([_rec("a", "2025-04-14")], 500, heute=HEUTE)
    assert bs.juenger_als([_rec("a", "2025-04-13")], 500, heute=HEUTE) == []


def test_run_faellt_nicht_ueber_das_archiv_her(monkeypatch):
    """Der Ende-zu-Ende-Beleg: mit gesetzter Bremse ist `pending` 0."""
    import s3util
    from test_build_summaries import _FakeS3

    monkeypatch.setattr(bs, "MAX_ALTER_TAGE", 500)
    s3 = _FakeS3()
    archiv = [_rec(f"oparla:{i}", "2021-06-15") for i in range(5)]
    frisch = [_rec("oparla:neu", "2026-08-01")]
    gerufen = []

    def _gen(*a, **kw):
        gerufen.append(a)
        return {"summary": "x", "model": "m", "usage": {}}

    monkeypatch.setattr(s3util, "get_client", lambda: s3)
    stats = bs.run(s3=s3, records=archiv + frisch, sitzungen=[],
                   generate=_gen, log=lambda *a, **k: None)
    # Nur die frische Vorlage wird überhaupt betrachtet, keine einzige
    # Archiv-Vorlage. (Sie scheitert dann am fehlenden Text-Sidecar — das ist
    # der Punkt: mehr als EIN Kandidat kommt gar nicht erst an die Reihe.)
    assert stats["pending"] == 1
    assert stats["skipped_no_text"] == 1
    assert gerufen == []
