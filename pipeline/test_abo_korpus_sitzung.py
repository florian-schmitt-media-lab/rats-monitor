"""Tests für die Sitzungs-Kandidaten des Themen-Abos (abo_korpus).

Ein Kandidat je Sitzungsdokument — mit einer Ausnahme, die dieser Test
festhält: der Protokollauszug. Kein Netz.
"""
import abo_korpus as K


def _sitzung(*dokumente):
    return {
        "id": "oparla:9137963", "slug": "oparla", "stadt": "Musterstadt",
        "kommune": "Musterstadt", "gremium": "Rat der Stadt Musterstadt",
        "sitzungsdatum": "2026-05-05",
        "detail_url": "https://oparl-a.example.org/public/to010?SILFDNR=9137963",
        "dokumente": list(dokumente),
    }


def _doc(doktyp, name, label=None):
    return {"doktyp": doktyp, "label": label or doktyp, "freigabedatum": None,
            "url": f"https://storage.googleapis.com/bucket/oparla/sitzungen/9137963/{name}"}


def test_je_sitzungsdokument_ein_kandidat():
    k = K.kandidaten_aus_sitzung(_sitzung(
        _doc("protokoll", "protokoll_1.pdf"),
        _doc("beschlussuebersicht", "beschlussuebersicht_2.pdf")))
    assert [x["id"] for x in k] == ["oparla:9137963#protokoll",
                                    "oparla:9137963#beschlussuebersicht"]
    assert all(x["typ"] == "sitzung" and x["text_keys"] for x in k)


def test_protokollauszuege_kommen_nicht_in_den_abo_korpus():
    # Zwei Gründe, beide gemessen. (1) Die Kandidaten-Id ist
    # `<sitzung>#<doktyp>` — eine große Ratssitzung bringt Dutzende
    # Auszüge mit, die alle dieselbe Id trügen; `zustellung.geliefert` merkt
    # sich dann einen davon und verschluckt die anderen. (2) Inhaltlich ist der
    # Auszug die Vorlage plus Ergebnis — und die Vorlage steht ohnehin im
    # Korpus. Das Ergebnis erreicht das Abo über ihre neu erzeugte
    # Kurzzusammenfassung (build_beschluss_status/build_summaries), nicht über
    # eine zweite Meldung zum selben Vorgang.
    k = K.kandidaten_aus_sitzung(_sitzung(
        _doc("protokoll", "protokoll_1.pdf"),
        _doc("protokollauszug", "protokollauszug_a.pdf", "TOP 1 · Haushalt"),
        _doc("protokollauszug", "protokollauszug_b.pdf", "TOP 2 · Windpark")))
    assert [x["id"] for x in k] == ["oparla:9137963#protokoll"]
