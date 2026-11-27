"""Die Abo-Mail ist das einzige, was der Redakteur vom Feature je sieht.

Getestet wird deshalb nicht der Versand, sondern was in der Mail steht: dass
das Dokument erkennbar ist, dass alle getroffenen Themen genannt werden, dass
kein längst gelaufener Beratungstermin als "steht an" verkauft wird, und dass
jedes Thema seinen eigenen, fälschungssicheren Abbestell-Link bekommt.
"""

import re
import urllib.parse

import pytest

import abo_mail as m
import analytics_pseudonym

SECRET = "test-secret"


def _kandidat(**kw):
    return dict({
        "id": "bersenbrueck:6389",
        "betreff": "Ersatzneubau der Grundschule Bersenbrück",
        "kommune": "Samtgemeinde Bersenbrück",
        "stadt": "Bersenbrück",
        "datum": "2026-08-05",
        "vorlagenart": "Beschlussvorlage",
        "pdf_view_url": "https://storage.googleapis.com/bucket/bersenbrueck/vorlagen/6389/00_vorlage.pdf",
        "detail_url": "https://ris.bersenbrueck.de/bi/vo0050.asp?__kvonr=6389",
        "beratungen": [],
    }, **kw)


def _nachricht(abo_id="a1", themen=None, **kw):
    return {
        "abo_id": abo_id,
        "doc_id": "bersenbrueck:6389",
        "kandidat": _kandidat(**kw),
        "themen": themen or [{"abo_id": abo_id, "titel": "Grundschule Bersenbrück",
                              "begruendung": "Die Vorlage beschreibt den Ersatzneubau.",
                              "fundstelle": "Der Rat beschließt den Ersatzneubau der Grundschule."}],
        "still_markieren": [],
    }


def _link(abo_id):
    return f"https://ratsmonitor.example/abo/abbestellen?t={abo_id}-token"


def _render(nachrichten, **kw):
    return m.render(nachrichten, empfaenger="redakteur@redaktion.example",
                    unsubscribe_link=_link, **kw)


# --- Inhalt --------------------------------------------------------------

def test_ein_dokument_betreff_traegt_den_dokumenttitel():
    betreff, html, text = _render([_nachricht()])
    assert "Ersatzneubau der Grundschule Bersenbrück" in betreff
    assert len(betreff) <= 100
    for body in (html, text):
        assert "Samtgemeinde Bersenbrück" in body
        assert "Beschlussvorlage" in body
        assert "05.08.2026" in body


def test_langer_dokumenttitel_wird_gekuerzt():
    lang = ("9. Änderung der Satzung über die Reinigung öffentlicher Straßen in "
            "der Samtgemeinde Bersenbrück vom 03.12.2009")
    betreff, _, _ = _render([_nachricht(betreff=lang)])
    assert len(betreff) <= 100
    assert betreff.rstrip("…").strip() in f"Neu im Ratsmonitor: {lang}"
    assert betreff.endswith("…")


def test_mehrere_dokumente_werden_gezaehlt_und_alle_genannt():
    n = [_nachricht(), _nachricht(betreff="Windpark Ankum", id="ankum:1"),
         _nachricht(betreff="Sanierung Rathaus", id="ankum:2")]
    betreff, html, text = _render(n)
    assert betreff == "3 neue Dokumente zu deinen Themen"
    for body in (html, text):
        assert "Windpark Ankum" in body
        assert "Sanierung Rathaus" in body
        assert "Ersatzneubau der Grundschule Bersenbrück" in body


def test_mehrfachthema_nennt_beide_themen_mit_je_eigener_begruendung():
    themen = [
        {"abo_id": "a1", "titel": "Grundschule Bersenbrück",
         "begruendung": "Es geht um den Schulneubau.",
         "fundstelle": "Ersatzneubau der Grundschule"},
        {"abo_id": "a2", "titel": "Bauinvestitionen Samtgemeinde",
         "begruendung": "Die Vorlage nennt ein Bauvolumen von 12 Mio. Euro.",
         "fundstelle": "Gesamtkosten von 12,4 Mio. Euro"},
    ]
    _, html, text = _render([_nachricht(themen=themen)])
    for body in (html, text):
        assert "Grundschule Bersenbrück" in body
        assert "Bauinvestitionen Samtgemeinde" in body
        assert "Es geht um den Schulneubau." in body
        assert "Die Vorlage nennt ein Bauvolumen von 12 Mio. Euro." in body
        assert "Gesamtkosten von 12,4 Mio. Euro" in body


def test_beide_abbestell_links_stehen_in_der_fusszeile():
    themen = [{"abo_id": "a1", "titel": "Grundschule", "begruendung": "x", "fundstelle": "y"},
              {"abo_id": "a2", "titel": "Windkraft", "begruendung": "x", "fundstelle": "y"}]
    _, html, text = _render([_nachricht(themen=themen)])
    for body in (html, text):
        assert _link("a1") in body
        assert _link("a2") in body


# --- Beratungstermine ----------------------------------------------------

def test_vergangene_beratungen_werden_weggelassen():
    ber = [{"gremium": "Verwaltungsausschuss", "sitzungsdatum": "2026-07-01", "status": "Vorberatung"},
           {"gremium": "Ausschuss für Bauen und Umwelt", "sitzungsdatum": "2026-08-17",
            "status": "Vorberatung"}]
    _, html, text = _render([_nachricht(beratungen=ber)], heute="2026-08-06")
    for body in (html, text):
        assert "steht am 17.08.2026 im Ausschuss für Bauen und Umwelt" in body
        assert "Verwaltungsausschuss" not in body


def test_hoechstens_drei_termine():
    ber = [{"gremium": f"Gremium {i}", "sitzungsdatum": f"2026-09-0{i}", "status": ""}
           for i in range(1, 6)]
    _, html, text = _render([_nachricht(beratungen=ber)], heute="2026-08-06")
    for body in (html, text):
        assert body.count("steht am") == 3
        assert "Gremium 4" not in body


def test_termin_am_heutigen_tag_zaehlt_noch_als_anstehend():
    ber = [{"gremium": "Rat", "sitzungsdatum": "2026-08-06", "status": "Entscheidung"}]
    _, _, text = _render([_nachricht(beratungen=ber)], heute="2026-08-06")
    assert "steht am 06.08.2026 im Rat" in text


def test_kaputtes_sitzungsdatum_wirft_nicht():
    ber = [{"gremium": "Rat", "sitzungsdatum": "irgendwas", "status": ""}]
    _, _, text = _render([_nachricht(beratungen=ber)], heute="2026-08-06")
    assert "steht am" not in text


# --- Links / Textfassung -------------------------------------------------

VORLAGE_URL = f"{m.WEB_BASIS}/vorlage/bersenbrueck/6389"


def test_titel_verlinkt_auf_die_vorlage_im_ratsmonitor():
    # Vorher zeigte der Titel auf `pdf_view_url`, also auf die rohe PDF-Datei im
    # Bucket: der Klick lud herunter, statt in den Ratsmonitor zu führen, wo die
    # Kurzzusammenfassung und die Weiterrecherche stehen.
    _, html, text = _render([_nachricht()])
    assert f'href="{VORLAGE_URL}"' in html
    assert VORLAGE_URL in text
    assert _kandidat()["pdf_view_url"] not in html


def test_der_titel_ist_als_link_zu_erkennen():
    # In Textfarbe und ohne Unterstreichung sah der Titel wie eine Überschrift
    # aus; im Test hat niemand darauf geklickt.
    _, html, _ = _render([_nachricht()])
    kopf = html.split("<h2")[1].split("</h2>")[0]
    assert m._LINK in kopf
    assert "text-decoration:underline" in kopf


def test_kein_zweiter_link_neben_dem_ratsmonitor_link():
    # Ein Ziel, kein Abwägen: der Weg ins Ratsinformationssystem und zum PDF
    # steht auf der Zielseite.
    k = _kandidat()
    _, html, text = _render([_nachricht()])
    for body in (html, text):
        assert k["detail_url"] not in body
        assert k["pdf_view_url"] not in body
    assert "Im Ratsinformationssystem ansehen" not in html


def test_sitzungsdokument_landet_auf_der_sitzungsseite():
    # Sitzungs-Kandidaten tragen die Id `<sitzung-id>#<doktyp>`; eine Vorlagen-
    # Seite gibt es für sie nicht.
    _, html, _ = _render([_nachricht(id="melle:2026-06-30_rat#protokoll")])
    assert f'href="{m.WEB_BASIS}/sitzung/melle/2026-06-30_rat"' in html
    assert "/vorlage/" not in html


def test_ohne_verwertbare_id_bleibt_der_weg_ins_ris():
    # Lieber der Beleg an der Quelle als gar kein Link.
    k = _kandidat()
    _, html, text = _render([_nachricht(id="")])
    assert f'href="{k["detail_url"]}"' in html
    assert "Im Ratsinformationssystem ansehen" in html
    assert k["detail_url"] in text


def test_textfassung_enthaelt_die_links():
    _, _, text = _render([_nachricht()])
    assert VORLAGE_URL in text
    assert _link("a1") in text


def test_html_escaped_fremdtext():
    _, html, _ = _render([_nachricht(betreff='Bebauungsplan "Am <Wall>" & Umfeld')])
    assert "<Wall>" not in html
    assert "&lt;Wall&gt;" in html


def test_keine_externen_ressourcen_im_html():
    _, html, _ = _render([_nachricht()])
    assert "<img" not in html.lower()
    assert "<script" not in html.lower()


# --- Projektregel: keine Em-Dashes --------------------------------------

def test_keine_em_dashes_im_output():
    themen = [{"abo_id": "a1", "titel": "Schulbau — Bersenbrück",
               "begruendung": "Neubau — beschlossen.", "fundstelle": "Kosten — 12 Mio."}]
    betreff, html, text = _render(
        [_nachricht(themen=themen, betreff="Grundschule — Ersatzneubau")])
    for body in (betreff, html, text):
        assert "—" not in body


# --- Abbestell-Token -----------------------------------------------------

def test_token_laesst_sich_verifizieren():
    tok = m.unsubscribe_token("abo-42", SECRET)
    assert m.verify_unsubscribe_token(tok, SECRET) == "abo-42"


def test_manipuliertes_token_faellt_auf():
    # Fremde abo_id in ein gültig signiertes Token einsetzen: genau der
    # Versuch, ein Abo abzubestellen, für das man nie eine Mail bekommen hat.
    tok = m.unsubscribe_token("abo-42", SECRET)
    _, sig = tok.split(".", 1)
    fremde_nutzlast, _ = m.unsubscribe_token("abo-43", SECRET).split(".", 1)
    gefaelscht = f"{fremde_nutzlast}.{sig}"
    assert gefaelscht != tok
    assert m.verify_unsubscribe_token(gefaelscht, SECRET) is None
    # Auch eine gedrehte Signatur darf nicht durchgehen.
    assert m.verify_unsubscribe_token(tok[:-4] + "AAAA", SECRET) is None


def test_token_mit_falschem_secret_faellt_auf():
    tok = m.unsubscribe_token("abo-42", SECRET)
    assert m.verify_unsubscribe_token(tok, "anderes-secret") is None


def test_kaputtes_token_wirft_nicht():
    for muell in ("", None, "kein-token", "a.b.c.d", "!!!"):
        assert m.verify_unsubscribe_token(muell, SECRET) is None


def test_token_ist_url_sicher():
    tok = m.unsubscribe_token("abo/42+x", SECRET)
    assert all(c.isalnum() or c in "-_." for c in tok)
    assert m.verify_unsubscribe_token(tok, SECRET) == "abo/42+x"


# --- Versand -------------------------------------------------------------

def test_sende_ohne_key_ist_still_und_false(monkeypatch):
    monkeypatch.setattr(m, "RESEND_API_KEY", None)
    assert m.sende("r@redaktion.example", "Betreff", "<p>x</p>", "x") is False


def test_sende_wirft_nie(monkeypatch):
    monkeypatch.setattr(m, "RESEND_API_KEY", "re_test")

    def boom(*a, **kw):
        raise RuntimeError("Netz weg")
    monkeypatch.setattr(m.requests, "post", boom)
    assert m.sende("r@redaktion.example", "Betreff", "<p>x</p>", "x") is False


def test_sende_schickt_from_reply_to_und_beide_bodies(monkeypatch):
    monkeypatch.setattr(m, "RESEND_API_KEY", "re_test")
    gesehen = {}

    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"id": "abc"}

    def fake_post(url, headers=None, json=None, timeout=None):
        gesehen.update({"url": url, "headers": headers, "payload": json})
        return Resp()

    monkeypatch.setattr(m.requests, "post", fake_post)
    assert m.sende("r@redaktion.example", "Betreff", "<p>x</p>", "x") is True
    p = gesehen["payload"]
    assert p["to"] == "r@redaktion.example"
    assert p["from"] == m.ABO_FROM
    assert p["reply_to"] == m.ABO_REPLY_TO
    assert p["html"] and p["text"]


def test_sende_reicht_die_versandkennung_als_idempotency_key_weiter(monkeypatch):
    monkeypatch.setattr(m, "RESEND_API_KEY", "re_test")
    gesehen = []

    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"id": "abc"}

    def fake_post(url, headers=None, json=None, timeout=None):
        gesehen.append(headers)
        return Resp()

    monkeypatch.setattr(m.requests, "post", fake_post)
    assert m.sende("r@redaktion.example", "B", "<p>x</p>", "x", idempotenz="gremien-abc") is True
    assert m.sende("r@redaktion.example", "B", "<p>x</p>", "x") is True
    assert gesehen[0]["Idempotency-Key"] == "gremien-abc"
    assert "Idempotency-Key" not in gesehen[1]


# --- Personen-Abos -------------------------------------------------------
# Ein Personen-Abo meldet Fundstellen zu einem NAMEN, kein Thema. Die Mail
# muss das sagen; sonst steht über einem Protokoll-Fund „Passt zu deinem
# Thema: Monika Abendroth", und der Betreff verspricht Themen, die es nicht
# gibt.

def _person_nachricht(**kw):
    n = _nachricht(**kw)
    n["art"] = "person"
    n["themen"] = [{"abo_id": "a1", "titel": "Monika Abendroth",
                    "begruendung": "nennt Abendroth",
                    "fundstelle": "…KA Abendroth fragt, ob es …"}]
    return n


def test_personen_betreff_nennt_den_namen_statt_deiner_themen():
    betreff, _, _ = _render([_person_nachricht(), _person_nachricht(id="x2")])
    assert "Monika Abendroth" in betreff
    assert "Themen" not in betreff


def test_personen_block_sagt_nennt_statt_passt_zu_deinem_thema():
    _, html, text = _render([_person_nachricht()])
    for body in (html, text):
        assert "Passt zu deinem Thema" not in body
        assert "Monika Abendroth" in body


def test_themen_mail_bleibt_beim_alten_wortlaut():
    _, html, text = _render([_nachricht()])
    for body in (html, text):
        assert "Passt zu deinem Thema" in body


def test_suchmarker_um_den_namen_werden_fett_statt_kaestchen():
    # Das Zitat eines Personen-Funds ist das rohe FTS5-Snippet: der Name steht
    # zwischen \x01 und \x02 (search_query.py, snippet()). Ungefiltert zeigt
    # der Mail-Client an beiden Stellen ein Kästchen mit X.
    n = _person_nachricht()
    n["themen"][0]["fundstelle"] = "…mit der Bürgermeisterin Frau \x01Tiedemann\x02. Die…"
    _, html, text = _render([n])
    for body in (html, text):
        assert "\x01" not in body and "\x02" not in body
    assert "Frau <strong" in html and ">Tiedemann</strong>." in html
    assert "Frau Tiedemann. Die" in text


# --- Wortmeldungen im Personen-Abo --------------------------------------
# Hat das Modell ermittelt, was die Person gesagt hat (abo_wortmeldung), zeigt
# die Mail je Tagesordnungspunkt die Zusammenfassung mit wörtlichem Beleg statt
# des Suchausschnitts.

def _mit_wortmeldungen(*stellen):
    n = _person_nachricht(id="11351", snip="…KA \x01Abendroth\x02 fragt…")
    n["nachname"] = "Abendroth"
    n["themen"][0]["wortmeldungen"] = list(stellen) or [{
        "top": "TOP 5 Radweg Lindenstraße",
        "zusammenfassung": "Abendroth fragt nach den Kosten des Radwegs.",
        "zitat": "Frau Abendroth fragt nach den Kosten"}]
    return n


def test_wortmeldung_zeigt_top_zusammenfassung_und_beleg_statt_suchausschnitt():
    _, html, text = _render([_mit_wortmeldungen()])

    for body in (html, text):
        assert "TOP 5 Radweg Lindenstraße" in body
        assert "Abendroth fragt nach den Kosten des Radwegs." in body
        assert "fragt nach den Kosten" in body
        assert "KA Abendroth fragt" not in body      # der rohe Suchausschnitt


def test_die_zusammenfassung_ist_als_ki_text_gekennzeichnet():
    """Der Leser muss sehen, was eine Maschine formuliert hat und was
    wörtlich im Dokument steht."""
    _, html, text = _render([_mit_wortmeldungen()])

    for body in (html, text):
        assert "KI-generierte Kurzzusammenfassung" in body
        assert "wörtlich" in body


def test_mail_ohne_wortmeldung_traegt_keinen_ki_hinweis():
    _, html, text = _render([_person_nachricht()])

    for body in (html, text):
        assert "KI-generiert" not in body


def test_im_beleg_ist_der_name_fett():
    _, html, _ = _render([_mit_wortmeldungen()])

    assert "Frau <strong" in html and ">Abendroth</strong> fragt nach" in html


def test_wortmeldung_ohne_top_zeigt_keine_leere_zeile():
    _, html, text = _render([_mit_wortmeldungen(
        {"top": "", "zusammenfassung": "Abendroth beantragt eine Prüfung.",
         "zitat": "Frau Abendroth beantragt"})])

    assert "Abendroth beantragt eine Prüfung." in text
    assert "TOP" not in text


def test_mehrere_wortmeldungen_eines_dokuments_stehen_in_einem_block():
    _, html, _ = _render([_mit_wortmeldungen(
        {"top": "TOP 2 Haushalt", "zusammenfassung": "Abendroth lehnt ab.",
         "zitat": "Frau Abendroth lehnt"},
        {"top": "TOP 7 Kita", "zusammenfassung": "Abendroth fordert mehr Plätze.",
         "zitat": "Frau Abendroth fordert"})])

    assert html.count("<h2") == 1
    assert "TOP 2 Haushalt" in html and "TOP 7 Kita" in html


def test_top_zeile_entfaellt_wenn_der_titel_den_top_schon_nennt():
    """Ein Protokollauszug heißt wie sein TOP. Dreimal dieselbe Überschrift
    (Titel, Kopfzeile, Wortmeldung) ist Rauschen."""
    n = _mit_wortmeldungen()
    n["kandidat"]["betreff"] = "TOP 5 · Radweg Lindenstraße: Rat, 01.09.2026"

    _, html, text = _render([n])

    assert html.count("Radweg Lindenstraße") == 1
    assert "Abendroth fragt nach den Kosten des Radwegs." in text


def test_der_viewer_springt_zum_beleg_der_wortmeldung():
    _, html, _ = _render([_mit_wortmeldungen()])

    assert "stelle=Frau+Abendroth+fragt+nach+den+Kosten" in html


def test_steuerzeichen_im_fremdtext_fliegen_raus():
    # Auch Betreff und Begründung stammen aus Dokumenten; ein Steuerzeichen
    # dort ist in keinem Mail-Client lesbar.
    n = _nachricht(betreff="Protokoll\x01 Rat\x02")
    n["themen"][0]["begruendung"] = "Nennt\x0b den\x1f Neubau."
    betreff, html, text = _render([n])
    for s in (betreff, html, text):
        assert not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", s)
    assert "Protokoll Rat" in betreff


def test_marker_ohne_partner_bleibt_folgenlos():
    n = _person_nachricht()
    n["themen"][0]["fundstelle"] = "…Frau \x01Tiedemann und <b>mehr"
    _, html, _ = _render([n])
    assert "\x01" not in html
    assert "<b>mehr" not in html  # Fremdtext bleibt escaped


def test_link_aufs_ratsinformationssystem_heisst_auch_so():
    # `detail_url` zeigt IMMER auf das Ratsinformationssystem der Kommune,
    # nie auf den Ratsmonitor. „Im Ratsmonitor ansehen" führte den Leser an
    # der Nase herum: er landet im fremden RIS. Der Fall tritt nur noch als
    # Rückfall auf, wenn sich kein Ratsmonitor-Link bilden lässt.
    _, html, text = _render([_nachricht(id="")])
    for body in (html, text):
        assert "Im Ratsinformationssystem ansehen" in body
        assert "Im Ratsmonitor ansehen" not in body


def test_personen_fund_springt_im_viewer_zur_fundstelle():
    # Ein Personen-Fund hat keine Vorlagen-Id (er kommt aus der Volltextsuche).
    # Der Viewer ist hier ohnehin das bessere Ziel: mit `q` und `stelle` springt
    # er an das zitierte Wortumfeld statt auf die Anwesenheitsliste auf Seite 1.
    n = _person_nachricht(id="11351", snip="…KA Abendroth fragt nach dem Radweg…")
    n["nachname"] = "Abendroth"
    _, html, _ = _render([n])
    assert f'{m.WEB_BASIS}/pdf?src=' in html
    assert "q=Abendroth" in html
    assert "stelle=" in html


def test_personen_stammdaten_ereignis_fuehrt_ins_dossier():
    # Ein Stammdaten-Ereignis hat gar kein Dokument. Ohne person_id bleibt der
    # Block schlicht ohne Link, statt irgendwohin zu zeigen.
    n = _person_nachricht(id="ev:abc", pdf_view_url=None, detail_url=None)
    n["person_id"] = "p-4711"
    _, html, _ = _render([n])
    assert f'href="{m.WEB_BASIS}/person/p-4711"' in html


def test_personen_fusszeile_spricht_von_beobachten_statt_abonnieren():
    _, html, text = _render([_person_nachricht()])
    for body in (html, text):
        assert "beobachtest" in body
        assert "Themen im Ratsmonitor abonniert" not in body


# --- Klick-Zähler (SPEC §9.2) --------------------------------------------
#
# Der eine Dokument-Link je Block läuft über `/api/klick`, damit überhaupt eine
# belastbare Zahl entsteht: Öffnungsraten gibt es bewusst nicht (Pixel werden
# maschinell vorgeladen oder geblockt), Klicks sind eine Untergrenze mit klarer
# Bedeutung. Ohne Secret bleibt der Direktlink stehen — der Mailversand darf nie
# an der Statistik scheitern.

ANALYTICS_SECRET = "analytics-test-secret"
HEUTE = "2026-08-06"


@pytest.fixture
def mit_secret(monkeypatch):
    monkeypatch.setenv("ANALYTICS_PSEUDONYM_SECRET", ANALYTICS_SECRET)


@pytest.fixture(autouse=True)
def ohne_secret(monkeypatch):
    """Standard ist KEIN Secret: sonst hinge grün oder rot an einer .env.local
    auf der Maschine, die den Test gerade fährt."""
    monkeypatch.delenv("ANALYTICS_PSEUDONYM_SECRET", raising=False)


def _token_aus(html: str) -> dict:
    treffer = re.search(r'/api/klick\?t=([A-Za-z0-9_.\-]+)"', html)
    assert treffer, f"kein gewickelter Link in: {html[:400]}"
    return analytics_pseudonym.klick_pruefe(treffer.group(1), ANALYTICS_SECRET)


def test_dokument_link_laeuft_ueber_den_klick_zaehler(mit_secret):
    _, html, text = _render([_nachricht()], heute=HEUTE)

    assert f'href="{m.WEB_BASIS}/api/klick?t=' in html
    assert f'href="{VORLAGE_URL}"' not in html
    # Auch die Textfassung führt über den Zähler, sonst zählte nur, wer HTML liest.
    assert f"{m.WEB_BASIS}/api/klick?t=" in text


def test_das_ziel_im_token_ist_ein_relativer_pfad(mit_secret):
    """`/api/klick` prüft das Ziel zusätzlich mit `sicheresZiel`; ein absoluter
    Link im Token machte aus der Route einen offenen Redirect."""
    nutzlast = _token_aus(_render([_nachricht()], heute=HEUTE)[1])

    assert nutzlast["z"] == "/vorlage/bersenbrueck/6389"
    assert m.WEB_BASIS not in nutzlast["z"]


def test_token_traegt_empfaenger_pseudonym_und_mail_kennung(mit_secret):
    nutzlast = _token_aus(_render([_nachricht()], heute=HEUTE)[1])

    assert nutzlast["n"] == analytics_pseudonym.pseudonym("redakteur@redaktion.example",
                                                          ANALYTICS_SECRET)
    assert nutzlast["m"] == "20260806-a1"
    # Die Adresse selbst steht nirgends in der Mail.
    assert "redakteur@redaktion.example" not in _render([_nachricht()], heute=HEUTE)[1]


def test_token_eines_themen_abos_traegt_die_art_thema(mit_secret):
    """Ohne die Art im Token wüsste die Statistik nicht, ob ein Klick aus einer
    Themen- oder einer Mandatsträger-Mail kam."""
    assert _token_aus(_render([_nachricht()], heute=HEUTE)[1])["a"] == "thema"


def test_token_eines_personen_abos_traegt_die_art_person(mit_secret):
    n = {"art": "person", "abo_id": "p-abo-1234567", "nachname": "Abendroth",
         "themen": [{"abo_id": "p-abo-1234567", "titel": "Abendroth"}],
         "kandidat": {"id": "melle:1", "betreff": "Protokoll",
                      "pdf_view_url": "https://storage.googleapis.com/b/x.pdf",
                      "snip": "Herr Abendroth beantragt"}}

    assert _token_aus(_render([n], heute=HEUTE)[1])["a"] == "person"


def test_deep_link_des_personen_funds_ueberlebt_die_wicklung(mit_secret):
    """Der Personen-Fund führt in den PDF-Viewer, und erst `q` und `stelle`
    lassen ihn an die Nennung springen statt auf Seite 1."""
    n = {"art": "person", "abo_id": "p-abo-1234567", "nachname": "Abendroth",
         "themen": [{"abo_id": "p-abo-1234567", "titel": "Abendroth"}],
         "kandidat": {"id": "melle:1", "betreff": "Protokoll",
                      "pdf_view_url": "https://storage.googleapis.com/b/x.pdf",
                      "snip": "Herr Abendroth beantragt"}}

    nutzlast = _token_aus(_render([n], heute=HEUTE)[1])

    assert nutzlast["z"].startswith("/pdf?src=")
    assert "q=Abendroth" in nutzlast["z"]
    assert "stelle=" in nutzlast["z"]
    assert nutzlast["m"] == "20260806-p-abo-12"


# `sicheresZiel` (frontend/lib/login-ziel.ts) verwirft genau diese Zeichen und
# schickt den Klick dann auf die Startseite. Der Zwilling hier hält den Test
# ehrlich, ohne TypeScript zu importieren.
_VERWORFEN = re.compile(r"[\x00-\x1f\x7f\\]")


def test_stelle_wirft_backslashes_und_steuerzeichen_raus():
    """Ein `\\` im PDF-Snippet macht den Deep-Link still kaputt.

    `sicheresZiel` härtet in `/api/klick` jedes Ziel, das einen Backslash oder
    ein Steuerzeichen trägt, auf `/` — der Redakteur landet auf der Startseite
    statt an der Fundstelle, und gezählt wird `zielart: "start"`. Kein
    Sicherheitsproblem (das Gegenteil), aber ein stiller Linkverlust: in der
    Mail sieht der Link tadellos aus. `_stelle` räumt die Zeichen deshalb weg,
    bevor sie in den Parameter geraten."""
    assert m._stelle("Der Rat\\Ausschuss beschließt") == "Der Rat Ausschuss beschließt"
    assert m._stelle("eins\x00zwei\x1fdrei\x7fvier") == "eins zwei drei vier"
    # Ersetzt, nicht gelöscht: zwei zusammengeklebte Wörter wären als
    # Anker-Wörter schlechter als zwei getrennte.
    assert "RatAusschuss" not in m._stelle("Rat\\Ausschuss")


def test_deep_link_ueberlebt_einen_backslash_im_zitat(mit_secret):
    """Der Weg vom Snippet bis ins Token — hier greift der Fehler wirklich."""
    n = {"art": "person", "abo_id": "p-abo-1234567", "nachname": "Abendroth",
         "themen": [{"abo_id": "p-abo-1234567", "titel": "Abendroth"}],
         "kandidat": {"id": "melle:1", "betreff": "Protokoll",
                      "pdf_view_url": "https://storage.googleapis.com/b/x.pdf",
                      "snip": "Herr Abendroth\\Frau Meier\x1f beantragt"}}

    nutzlast = _token_aus(_render([n], heute=HEUTE)[1])

    assert "stelle=" in nutzlast["z"]
    assert not _VERWORFEN.search(urllib.parse.unquote(nutzlast["z"]))


def test_ris_fallback_bleibt_ungewickelt(mit_secret):
    """Der Rückfall zeigt auf eine FREMDE Seite. Ein Ziel ausserhalb des
    Ratsmonitors gehört nicht durch unseren Redirect, und `sicheresZiel` würde
    es ohnehin verwerfen."""
    k = _kandidat()
    _, html, text = _render([_nachricht(id="")], heute=HEUTE)

    assert f'href="{k["detail_url"]}"' in html
    assert k["detail_url"] in text
    # Gewickelt ist nur der Feedback-Knopf, der in den Ratsmonitor führt.
    assert html.count("/api/klick") == 1
    assert _feedback_ziel(html)


def test_ohne_secret_bleibt_der_direktlink_stehen():
    """Fail-open: eine fehlende Env-Var darf keine Mail kosten und erst recht
    keinen toten Link erzeugen."""
    _, html, text = _render([_nachricht()], heute=HEUTE)

    assert f'href="{VORLAGE_URL}"' in html
    assert VORLAGE_URL in text
    assert "/api/klick" not in html


def test_abbestell_link_bleibt_unangetastet(mit_secret):
    """Eigene `abo_auth`-Mechanik, eigener Zweck: ein Abbestell-Klick, der über
    den Zähler liefe, hinge an einem zweiten Secret."""
    _, html, text = _render([_nachricht()], heute=HEUTE)

    assert _link("a1") in html
    assert _link("a1") in text


def test_mail_kennung_ist_tag_plus_abo_stumpf_gekuerzt():
    assert m.mail_kennung("abcdefghijkl", "2026-08-06") == "20260806-abcdefgh"


def test_mail_links_zeigen_ohne_env_auf_die_neue_domain():
    """Seit 2026-10-12 ist ratsmonitor.example.org die Adresse der
    Web-App. Die alte Domain funktioniert weiter, neue Mails verlinken aber
    die neue, auch wenn am Job keine Env-Var gesetzt ist."""
    assert m.WEB_BASIS_STANDARD == "https://ratsmonitor.example.org"


# --- Themen-Abo: Inhaltsauszug und KI-Kennzeichnung ----------------------
# Alles, was ein Modell über einen Themen-Treffer formuliert hat (der
# Inhaltsauszug aus abo_inhalt oder, ohne ihn, die Begründung des Urteils),
# steht als KI-Text gekennzeichnet in der Mail. Das Zitat darunter genau
# einmal in Anführungszeichen.

def _mit_inhalt(*stellen, **thema):
    n = _nachricht()
    n["themen"][0].update(thema)
    n["themen"][0]["inhalt"] = {"version": 1, "stellen": list(stellen) or [{
        "top": "",
        "zusammenfassung": "Der Rat soll 4,2 Millionen Euro für den Ersatzneubau freigeben.",
        "zitat": "Der Rat beschließt den Ersatzneubau der Grundschule."}]}
    return n


def test_inhaltsauszug_ersetzt_die_begruendung_und_ist_gekennzeichnet():
    _, html, text = _render([_mit_inhalt()])

    for body in (html, text):
        assert "4,2 Millionen Euro" in body
        assert "Die Vorlage beschreibt den Ersatzneubau." not in body
        assert "KI-generierte Kurzzusammenfassung" in body
        assert "Passt zu deinem Thema" in body


def test_themen_begruendung_ohne_inhaltsauszug_ist_ebenfalls_ki_text():
    _, html, text = _render([_nachricht()])

    for body in (html, text):
        assert "Die Vorlage beschreibt den Ersatzneubau." in body
        assert "KI-generierte Kurzzusammenfassung" in body
        assert m.KI_HINWEIS.split(".")[0] in body


def test_fundstelle_steht_genau_einmal_in_anfuehrungszeichen():
    n = _nachricht()
    n["themen"][0]["fundstelle"] = "„„Der Rat beschließt den Ersatzneubau.““"

    _, html, text = _render([n])

    for body in (html, text):
        assert "„Der Rat beschließt den Ersatzneubau.“" in body
        assert "„„" not in body and "““" not in body


def test_nicht_woertliche_fundstelle_wird_nicht_zitiert():
    n = _nachricht()
    n["themen"][0]["fundstelle_geprueft"] = False

    _, html, text = _render([n])

    assert "Der Rat beschließt den Ersatzneubau der Grundschule." not in text
    assert "<blockquote" not in html


def test_sitzungsdokument_zeigt_titel_und_lesbare_dokumentart():
    n = _mit_inhalt({"top": "TOP 6 Windenergie Kalkriese",
                     "zusammenfassung": "Die Verwaltung berichtet zum Windpark.",
                     "zitat": "der aktuelle Stand zur Windenergie in Kalkriese"})
    n["kandidat"].update(id="bramsche:8262#protokoll", doktyp="protokoll",
                         vorlagenart=None, betreff="Protokoll öffentlich",
                         titel="Protokoll: Ortsrat Kalkriese, 14.07.2026",
                         doktyp_label="Protokoll")

    betreff, html, text = _render([n])

    assert "Protokoll: Ortsrat Kalkriese, 14.07.2026" in betreff
    for body in (html, text):
        assert "Protokoll öffentlich" not in body
        assert " · Protokoll · " in body
        assert "TOP 6 Windenergie Kalkriese" in body



def test_zitat_ist_als_woertlich_gekennzeichnet():
    """Florian (2026-09-25): neben „KI-generiert" muss klar sein, was direkt
    aus dem Dokument stammt."""
    _, html, text = _render([_mit_inhalt()])

    for body in (html, text):
        assert m.ZITAT_ETIKETT in body


def test_ohne_zitat_kein_zitat_etikett():
    n = _nachricht()
    n["themen"][0]["fundstelle_geprueft"] = False

    _, html, text = _render([n])

    for body in (html, text):
        assert m.ZITAT_ETIKETT not in body


def test_ungepruefte_fundstelle_heisst_nicht_woertlich():
    """Altbestand, Vorschau oder fehlender Volltext: die Fundstelle des Urteils
    ist nicht gegen das Dokument geprüft und darf nicht als wörtlich gelten."""
    _, html, text = _render([_nachricht()])          # fundstelle_geprueft fehlt

    for body in (html, text):
        assert m.ZITAT_ETIKETT not in body
        assert m.ZITAT_UNGEPRUEFT in body
        assert "Der Rat beschließt den Ersatzneubau der Grundschule." in body


def test_gepruefte_fundstelle_heisst_woertlich():
    n = _nachricht()
    n["themen"][0]["fundstelle_geprueft"] = True

    _, html, text = _render([n])

    for body in (html, text):
        assert m.ZITAT_ETIKETT in body and m.ZITAT_UNGEPRUEFT not in body


# --- Personen-Mail: dieselben Etiketten -----------------------------------
# Florian (2026-09-25): auch in der Mandatsträger-Mail muss klar sein, was
# KI-Text ist und was aus dem Dokument stammt.

def test_personen_mail_mit_wortmeldung_traegt_beide_etiketten():
    _, html, text = _render([_mit_wortmeldungen()])

    for body in (html, text):
        assert m.KI_ETIKETT in body and m.ZITAT_ETIKETT in body


def test_suchausschnitt_der_personen_mail_ist_als_dokumenttext_gekennzeichnet():
    """Ohne Wortmeldung zeigt die Mail den Suchausschnitt. Er stammt
    unverändert aus dem Dokumenttext, formuliert hat ihn niemand."""
    n = _person_nachricht()
    n["themen"][0]["begruendung"] = None          # wie abo_lauf._person_nachrichten

    _, html, text = _render([n])

    for body in (html, text):
        assert m.ZITAT_ETIKETT in body
        assert m.KI_ETIKETT not in body
        assert "KA Abendroth fragt" in body


def test_stammdaten_meldung_bleibt_ohne_etikett():
    """Der Satz einer Stammdaten-Änderung entsteht aus den Daten, nicht aus
    einem Modell und nicht aus einem Dokument."""
    n = _person_nachricht()
    n["themen"][0].update(begruendung="Wechselt von der SPD- zur Grünen-Fraktion.",
                          fundstelle=None)

    _, html, text = _render([n])

    for body in (html, text):
        assert m.ZITAT_ETIKETT not in body and m.KI_ETIKETT not in body


# --- Feedback-Knopf --------------------------------------------------------
# Jede Abo-Mail trägt unten einen Knopf, der den Feedback-Dialog des
# Ratsmonitors öffnet, mit dem Bezug auf genau diese Mail. Die Mail-Id steckt
# signiert im Link; was die Mail war, liegt als Abzug im privaten Bucket.

def _feedback_ziel(html: str) -> str:
    """Das Ziel des Feedback-Knopfs, durch den Klick-Zähler hindurch."""
    for t in re.findall(r'/api/klick\?t=([A-Za-z0-9_.\-]+)"', html):
        nutzlast = analytics_pseudonym.klick_pruefe(t, ANALYTICS_SECRET)
        if nutzlast and "feedback-mail=" in nutzlast["z"]:
            return nutzlast["z"]
    raise AssertionError("kein Feedback-Knopf im HTML")


def test_mail_traegt_den_feedback_knopf(mit_secret):
    g = _render([_nachricht()], heute=HEUTE)
    _, html, text = g
    ziel = _feedback_ziel(html)
    assert ziel.startswith("/?feedback-mail=")
    token = urllib.parse.parse_qs(urllib.parse.urlsplit(ziel).query)["feedback-mail"][0]
    assert analytics_pseudonym.mailfeedback_pruefe(token, ANALYTICS_SECRET) == g.archiv["mail_id"]
    assert "Feedback zu dieser Mail geben" in html
    assert "Feedback zu dieser Mail geben" in text


def test_feedback_knopf_ohne_secret_oeffnet_den_dialog_ohne_bezug():
    _, html, text = _render([_nachricht()], heute=HEUTE)
    assert f'href="{m.WEB_BASIS}/?feedback-mail="' in html
    assert f"{m.WEB_BASIS}/?feedback-mail=" in text


def test_render_nennt_den_abzug_der_mail():
    g = _render([_nachricht(abo_id="abc12345xyz")], heute=HEUTE)
    betreff, html, text = g
    assert g.archiv["mail_id"].startswith("20260806-abc12345-")
    assert g.archiv["art"] == "thema"
    assert g.archiv["abos"] == [{"abo_id": "abc12345xyz", "titel": "Grundschule Bersenbrück"}]


def _resend_ok(monkeypatch):
    monkeypatch.setattr(m, "RESEND_API_KEY", "re_test")

    class Resp:
        status_code = 200

        @staticmethod
        def json():
            return {"id": "resend-1"}

    monkeypatch.setattr(m.requests, "post", lambda *a, **kw: Resp())


def test_sende_legt_nach_dem_versand_den_abzug_ab(monkeypatch):
    _resend_ok(monkeypatch)
    abgelegt = []
    monkeypatch.setattr(m.mail_archiv, "archiviere", lambda a: abgelegt.append(a) or True)
    g = _render([_nachricht()], heute=HEUTE)
    assert m.sende("r@redaktion.example", *g, archiv=g.archiv) is True
    a = abgelegt[0]
    assert a["mail_id"] == g.archiv["mail_id"]
    assert a["empfaenger"] == "r@redaktion.example"
    assert (a["betreff"], a["html"], a["text"]) == tuple(g)
    assert a["resend_id"] == "resend-1"
    assert a["gesendet"].endswith("Z")


def test_sende_legt_keinen_abzug_ab_wenn_der_versand_scheitert(monkeypatch):
    monkeypatch.setattr(m, "RESEND_API_KEY", "re_test")

    class Resp:
        status_code = 500
        text = "kaputt"
    monkeypatch.setattr(m.requests, "post", lambda *a, **kw: Resp())
    abgelegt = []
    monkeypatch.setattr(m.mail_archiv, "archiviere", lambda a: abgelegt.append(a) or True)
    g = _render([_nachricht()], heute=HEUTE)
    assert m.sende("r@redaktion.example", *g, archiv=g.archiv) is False
    assert abgelegt == []


def test_sende_bleibt_erfolgreich_wenn_der_abzug_scheitert(monkeypatch):
    _resend_ok(monkeypatch)

    def boom(a):
        raise RuntimeError("GCS weg")
    monkeypatch.setattr(m.mail_archiv, "archiviere", boom)
    g = _render([_nachricht()], heute=HEUTE)
    assert m.sende("r@redaktion.example", *g, archiv=g.archiv) is True
