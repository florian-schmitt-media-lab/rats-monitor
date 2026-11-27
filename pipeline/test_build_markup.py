"""Verhalten des Markup-Passes: wer bekommt ein Markup-Sidecar, und wann nicht.

Geprüft wird über die öffentliche Schnittstelle (`hole`, `run`, `kandidaten`)
gegen einen Fake-Bucket — nie gegen GCS und nie gegen die Geometrie-Interna von
pdfmarkup (die hat test_pdfmarkup.py).
"""
import build_markup as bm
import fake_gcs
import summary_prompt


_Bucket = fake_gcs.FakeBucket


def _rec(slug="oparla", id_="oparla:1", art="Änderungsantrag",
         url=None):
    url = url or f"https://x/{slug}/vorlagen/VO_2026_1/00_vorlage.pdf"
    return {"id": id_, "slug": slug, "vorlagenart": art,
            "dokumente": [{"rolle": "vorlage", "url": url, "reihenfolge": 0}]}


# --- Key-Ableitung ---------------------------------------------------------

def test_markup_key_liegt_neben_dem_klartext_sidecar():
    # Beide Artefakte desselben Dokuments müssen über DIESELBE docid laufen,
    # sonst findet das Frontend zu einem Klartext-Sidecar kein Markup.
    rec = _rec()
    import build_fulltext_db as ftidx
    doc = rec["dokumente"][0]
    docid = ftidx._docid_from_url(rec, doc)
    assert bm.markup_key_for(rec) == f"oparla/markup/{docid}.txt"
    assert ftidx._text_key("oparla", docid) == f"oparla/text/{docid}.txt"


# --- Kandidatenauswahl -----------------------------------------------------

def test_kandidaten_nur_vorlagenarten_mit_registriertem_prompt():
    # Markup kostet Download und Extraktion. Eine Mitteilungsvorlage wird nie
    # zusammengefasst, sie braucht es also nicht.
    # Bewusst gegen die LEBENDE Registry geprüft, nicht gegen eine Kopie der
    # Vorlagenarten: kommt eine Art dazu, soll sie hier automatisch mitlaufen.
    registriert = sorted(summary_prompt.PROMPTS)
    records = ([_rec(id_=a, art=a) for a in registriert]
               + [_rec(id_="ohne-prompt", art="Personalvorlage"),
                  _rec(id_="leer", art="")])
    ids = [r["id"] for r, _ in bm.kandidaten(records)]
    assert ids == registriert


def test_kandidaten_ueberspringt_vorhandene_markup_sidecars():
    records = [_rec(id_="a"), _rec(id_="b", url="https://x/os/vorlagen/VO_2/00_vorlage.pdf")]
    vorhanden = {bm.markup_key_for(records[0])}
    ids = [r["id"] for r, _ in bm.kandidaten(records, vorhanden=vorhanden)]
    assert ids == ["b"]


# --- hole(): lesen, bauen, zurückfallen ------------------------------------

def test_hole_liefert_das_vorhandene_sidecar_ohne_neuen_download(monkeypatch):
    rec = _rec()
    s3 = _Bucket({bm.markup_key_for(rec): "[fett]Beschluss:[/fett]"})

    def _nie(url):
        raise AssertionError("Das PDF darf nicht erneut geladen werden")
    monkeypatch.setattr(bm, "_download", _nie)

    assert bm.hole(s3, rec) == "[fett]Beschluss:[/fett]"


def test_hole_extrahiert_und_schreibt_wenn_noch_keins_da_ist(monkeypatch):
    rec = _rec()
    s3 = _Bucket()
    monkeypatch.setattr(bm, "_download", lambda url: b"%PDF-fake")
    monkeypatch.setattr(bm.pdfmarkup, "markup_aus_pdf",
                        lambda pdf, **kw: "[gestrichen]alt[/gestrichen] neu")

    assert bm.hole(s3, rec) == "[gestrichen]alt[/gestrichen] neu"
    assert (s3.objects[bm.markup_key_for(rec)].decode("utf-8")
            == "[gestrichen]alt[/gestrichen] neu")


def test_hole_ohne_extraktion_laesst_das_pdf_in_ruhe(monkeypatch):
    # Der Leseweg des Frontends bzw. ein --dry-run darf nie extrahieren.
    rec = _rec()
    s3 = _Bucket()
    monkeypatch.setattr(bm, "_download",
                        lambda url: (_ for _ in ()).throw(AssertionError("kein Download")))
    assert bm.hole(s3, rec, extrahieren=False) == ""


def test_bildscan_hinterlaesst_einen_datierten_leer_marker(monkeypatch):
    """Eine gescheiterte Extraktion muss eine Spur hinterlassen.

    Ohne Marker fehlt der Key im Listing, das Dokument ist im nächsten
    Stundenlauf wieder Kandidat — und weil explorer.json neueste zuerst
    sortiert, mahlt ein Bild-Scan oder ein pathologisches PDF monatelang jede
    Stunde Download und Extraktion durch, ohne dass irgendwo ein Fehler steht.
    Der Marker ist 0 Byte (der Leseweg fällt also weiter auf den Klartext
    zurück) und DATIERT, damit ein bloß heute kaputtes PDF nicht für immer
    aussortiert ist.
    """
    rec = _rec()
    s3 = _Bucket()
    monkeypatch.setattr(bm, "_download", lambda url: b"%PDF-scan")
    monkeypatch.setattr(bm.pdfmarkup, "markup_aus_pdf", lambda pdf, **kw: "")

    assert bm.hole(s3, rec) == ""
    key = bm.markup_key_for(rec)
    assert s3.objects[key] == b""
    assert s3.get_blob(key).metadata[bm.META_LEER]


def test_frischer_leer_marker_haelt_das_dokument_aus_dem_topf():
    rec = _rec()
    key = bm.markup_key_for(rec)
    frisch = {key: {bm.META_VERSION: str(bm.pdfmarkup.FORMAT_VERSION),
                    bm.META_LEER: "2026-09-16"}}
    assert bm.kandidaten([rec], vorhanden=frisch, heute="2026-09-20") == []


def test_alter_leer_marker_wird_erneut_versucht():
    # Ein transient kaputtes PDF (Timeout, halber Upload) darf nicht für immer
    # ohne Markup bleiben.
    rec = _rec()
    key = bm.markup_key_for(rec)
    alt = {key: {bm.META_VERSION: str(bm.pdfmarkup.FORMAT_VERSION),
                 bm.META_LEER: "2026-09-01"}}
    ids = [r["id"] for r, _ in bm.kandidaten([rec], vorhanden=alt, heute="2026-09-20")]
    assert ids == [rec["id"]]


def test_hole_ueberschreibt_ein_gefuelltes_sidecar_nie_mit_leerem(monkeypatch):
    # Additiv, nie ersetzend: schlägt die Extraktion heute fehl (Timeout,
    # kaputtes PDF), bleibt der gute Bestand stehen.
    rec = _rec()
    s3 = _Bucket({bm.markup_key_for(rec): "[fett]guter Bestand[/fett]"})
    monkeypatch.setattr(bm, "_download", lambda url: b"%PDF-kaputt")
    monkeypatch.setattr(bm.pdfmarkup, "markup_aus_pdf", lambda pdf, **kw: "")

    assert bm.hole(s3, rec, force=True) == "[fett]guter Bestand[/fett]"


# --- run(): Deckel und Statistik -------------------------------------------

def test_run_deckelt_die_zahl_neuer_extraktionen(monkeypatch):
    records = [_rec(id_=str(i), url=f"https://x/os/vorlagen/VO_{i}/00_vorlage.pdf")
               for i in range(10)]
    s3 = _Bucket()
    monkeypatch.setattr(bm, "_download", lambda url: b"%PDF-fake")
    monkeypatch.setattr(bm.pdfmarkup, "markup_aus_pdf", lambda pdf, **kw: "[fett]x[/fett]")

    stats = bm.run(s3, records=records, max_neu=3, log=lambda *a: None)
    assert stats["geschrieben"] == 3
    assert stats["offen"] == 7


# --- Formatversion ---------------------------------------------------------

def test_sidecar_traegt_die_extraktor_version_als_objekt_metadatum(monkeypatch):
    # Ohne Kennung am Objekt wäre ein Wechsel der Erkennungsregeln nur über
    # 41.118 Einzel-Reads oder einen blinden Komplett-Neulauf zu erkennen.
    rec = _rec()
    s3 = _Bucket()
    monkeypatch.setattr(bm, "_download", lambda url: b"%PDF")
    monkeypatch.setattr(bm.pdfmarkup, "markup_aus_pdf", lambda pdf, **kw: "[fett]x[/fett]")
    bm.hole(s3, rec)
    assert s3.get_blob(bm.markup_key_for(rec)).metadata == {
        bm.META_VERSION: str(bm.pdfmarkup.FORMAT_VERSION)}


def test_kandidaten_ziehen_ein_sidecar_alter_version_nach():
    # Ein Bump von pdfmarkup.FORMAT_VERSION heilt sich über den Stundenlauf
    # selbst — sonst hinge die Heilung an einem gemerkten --force-Lauf.
    rec = _rec()
    key = bm.markup_key_for(rec)
    alt = {key: {bm.META_VERSION: str(bm.pdfmarkup.FORMAT_VERSION - 1)}}
    aktuell = {key: {bm.META_VERSION: str(bm.pdfmarkup.FORMAT_VERSION)}}
    assert [r["id"] for r, _ in bm.kandidaten([rec], vorhanden=alt)] == [rec["id"]]
    assert bm.kandidaten([rec], vorhanden=aktuell) == []


# --- Leer-Signal -----------------------------------------------------------

def test_lauf_ohne_eine_einzige_auszeichnung_gilt_als_defekt():
    # Ein stiller Ausfall wirft nichts: liefert PyMuPDF nach einem Update zwar
    # Text, aber nie mehr das Fett-Flag, sieht der Lauf gesund aus und die
    # Zusammenfassungen werden still schlechter. Fettung ist in Ratsvorlagen
    # allgegenwärtig (gemessen: 99 % der Dokumente), viele Extraktionen ohne
    # eine einzige Marke sind deshalb ein Defekt und kein Zufall.
    assert bm.lauf_gesund({"geschrieben": 30, "mit_marken": 0}) is False
    assert bm.lauf_gesund({"geschrieben": 30, "mit_marken": 1}) is True


def test_kleiner_lauf_ohne_auszeichnung_ist_kein_alarm():
    # Drei Bild-Scans hintereinander sind Alltag, kein Defekt.
    assert bm.lauf_gesund({"geschrieben": 3, "mit_marken": 0}) is True


def test_lauf_ohne_kandidaten_ist_gesund():
    assert bm.lauf_gesund({"geschrieben": 0, "mit_marken": 0}) is True


def test_dry_run_schreibt_nichts_und_liefert_trotzdem_ein_urteil(monkeypatch):
    # `gesund` fehlt sonst genau dann im Ergebnis, wenn jemand den Lauf erst
    # einmal zählen lassen wollte — und der Aufrufer stirbt am KeyError.
    rec = _rec()
    s3 = _Bucket()
    monkeypatch.setattr(bm, "_download",
                        lambda url: (_ for _ in ()).throw(AssertionError("kein Download")))
    stats = bm.run(s3, records=[rec], dry_run=True, log=lambda *a: None)
    assert stats["gesund"] is True
    assert stats["kandidaten"] == 1
    assert s3.objects == {}


def test_vorlage_ohne_eintrag_in_dokumenten_bekommt_trotzdem_ein_markup_sidecar():
    """Manche Vorlagen führen ihr Haupt-PDF nur in `pdf_view_url`.

    `build_summaries.text_key_for` und `build_fulltext_db._iter_docs` schieben
    es dann vorn in die Dokumentenliste — die Markup-Seite tat das nicht. Folge
    war ein stiller Ausfall der übelsten Sorte: `text_key_for` lieferte einen
    Key, `markup_key_for` aber None, `kandidaten` übersprang die Vorlage, und
    der Leseweg fiel wortlos auf den Klartext zurück. Am Live-Bestand gemessen
    50 Vorlagen, darunter 6 Änderungsanträge, die damit weiter mit dem
    durchgestrichenen Wortlaut zusammengefasst wurden — genau das, wogegen
    dieses Feature gebaut ist.
    """
    rec = {"id": "oparla:1", "slug": "oparla",
           "vorlagenart": "Änderungsantrag", "dokumente": [],
           "pdf_view_url": "https://x/oparla/vorlagen/VO_9/00_vorlage.pdf"}
    assert bm.markup_key_for(rec) is not None
    assert [r["id"] for r, _ in bm.kandidaten([rec])] == ["oparla:1"]


def test_markup_und_klartext_teilen_sich_die_docid_auch_ueber_pdf_view_url():
    # Die beiden Artefakte desselben Dokuments müssen denselben Stamm tragen,
    # sonst findet der Leseweg zum Klartext kein Markup.
    import build_summaries as bs
    rec = {"id": "oparla:1", "slug": "oparla",
           "vorlagenart": "Antrag", "dokumente": [],
           "pdf_view_url": "https://x/oparla/vorlagen/VO_9/00_vorlage.pdf"}
    assert (bm.markup_key_for(rec).replace("/markup/", "/text/")
            == bs.text_key_for(rec))
