"""Tests für `analytics_pseudonym` — die Python-Hälfte der Zwillings-Implementierung.

Der Golden-Vektor in `test_pseudonym_golden` steht Zeichen für Zeichen genauso in
`frontend/lib/analytics/kennung.test.ts`. Wer eine Seite ändert, sieht die andere
rot werden — das ist der einzige Mechanismus, der die beiden Sprachen
deckungsgleich hält (Muster: Golden-Token-Test `abo-token`).
"""
import json
import hashlib
import base64

import analytics_pseudonym as ap


# Fixer Testvektor, identisch auf beiden Seiten.
SECRET = "testgeheimnis-0123456789abcdef"
EMAIL = "a.muster@redaktion.example"


def test_pseudonym_golden():
    """Secret + Adresse ergeben genau diesen Hash — auf beiden Seiten."""
    assert ap.pseudonym(EMAIL, SECRET) == "0cc7e39bd5398a93"


def test_kennung_hin_und_zurueck():
    """Eine frisch signierte Such-Kennung liefert ihr Pseudonym zurück."""
    p = ap.pseudonym(EMAIL, SECRET)
    k = ap.kennung_signiere(p, 2_000_000_000, SECRET)
    assert ap.kennung_pruefe(k, SECRET, jetzt=1_000_000_000) == p


def test_kennung_abgelaufen_gilt_nicht():
    k = ap.kennung_signiere("abc", 1_000, SECRET)
    assert ap.kennung_pruefe(k, SECRET, jetzt=1_001) is None


def test_kennung_manipuliert_gilt_nicht():
    """Ein verändertes Pseudonym in der Nutzlast bricht die Signatur."""
    k = ap.kennung_signiere("abc", 2_000_000_000, SECRET)
    nutzlast, sig = k.split(".")
    gefaelscht = ap._b64e(json.dumps({"p": "xyz", "exp": 2_000_000_000},
                                     separators=(",", ":")).encode())
    assert ap.kennung_pruefe(f"{gefaelscht}.{sig}", SECRET, jetzt=1) is None


def test_ohne_secret_gilt_nichts():
    """Fehlende Env-Var darf die Härtung nicht abschalten, sondern muss sie
    zuziehen — dieselbe Regel wie `abo_auth.pruefe`."""
    k = ap.kennung_signiere("abc", 2_000_000_000, SECRET)
    assert ap.kennung_pruefe(k, "", jetzt=1) is None
    assert ap.pseudonym(EMAIL, "") is None


def test_praefixe_trennen_die_verwendungen():
    """Eine Such-Kennung darf nicht als Klick-Token durchgehen (und umgekehrt).

    Das ist der Zweck der Domain-Präfixe: EIN Secret auf fünf Zielen ist
    betrieblich handhabbar, drei Secrets wären es nicht."""
    k = ap.kennung_signiere("abc", 2_000_000_000, SECRET)
    assert ap.klick_pruefe(k, SECRET) is None


# Golden-Vektor für die TS-Seite: `frontend/lib/analytics/klick-token.test.ts`
# prüft GENAU dieses Token. Python signiert (in `abo_mail`), TypeScript prüft
# (in `/api/klick`) — der Vektor ist die einzige Naht zwischen beiden.
KLICK_ZIEL = "/pdf?src=melle%2Fa.pdf&q=Windpark"
KLICK_MAIL = "20260824-a1b2c3d4"
KLICK_GOLDEN = (
    "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzli"
    "ZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQifQ"
    ".6YFbMbGvW2RIpzn4NQ9oXv9UC0eKbE6lnFWzQ5dGrC8"
)


# Dasselbe Token mit Abo-Art `person` — die Naht für `aboArt` in TS.
KLICK_GOLDEN_PERSON = (
    "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzli"
    "ZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQiLCJhIjoicGVyc29uIn0"
    ".vGJoZwbo1OJyiv24spKvlje21gPVhbU9UmapELWzqC8"
)


def test_klick_token_golden_mit_art():
    assert ap.klick_token(KLICK_ZIEL, ap.pseudonym(EMAIL, SECRET), KLICK_MAIL,
                          SECRET, art="person") == KLICK_GOLDEN_PERSON


def test_klick_token_golden():
    assert ap.klick_token(KLICK_ZIEL, ap.pseudonym(EMAIL, SECRET), KLICK_MAIL,
                          SECRET) == KLICK_GOLDEN


def test_klick_token_traegt_die_abo_art():
    """Die Art (`thema`/`person`) reist im Token mit, damit ein Klick der
    richtigen Abo-Sorte zugeordnet wird, ohne `abos.json` nachzuschlagen."""
    token = ap.klick_token(KLICK_ZIEL, "abc", KLICK_MAIL, SECRET, art="person")
    assert ap.klick_pruefe(token, SECRET)["a"] == "person"


def test_klick_token_ohne_art_hat_kein_art_feld():
    """Ohne Art bleibt die Nutzlast die alte: `a` fehlt, statt leer zu sein."""
    token = ap.klick_token(KLICK_ZIEL, "abc", KLICK_MAIL, SECRET)
    assert "a" not in ap.klick_pruefe(token, SECRET)


def test_klick_ohne_secret_kein_token():
    """Ohne Secret verschickt `abo_mail` den Direktlink statt eines kaputten."""
    assert ap.klick_token(KLICK_ZIEL, "abc", KLICK_MAIL, "") is None


# Golden-Vektor für den Feedback-Knopf der Abo-Mails: steht identisch in
# `frontend/lib/mail-feedback/token.test.ts`. Python signiert (`abo_mail`),
# TypeScript prüft (`/api/feedback`, `/api/mail-feedback`).
MAILFB_ID = "20261009-a1b2c3d4-0f1e2d3c"
MAILFB_GOLDEN = (
    "eyJtIjoiMjAyNjEwMDktYTFiMmMzZDQtMGYxZTJkM2MifQ"
    ".GdWk51jBNzSR9OmzV-Xi0NDe_GmR6iI2ITRUibuFHpg"
)


def test_mailfeedback_token_golden():
    assert ap.mailfeedback_token(MAILFB_ID, SECRET) == MAILFB_GOLDEN


def test_mailfeedback_token_gibt_die_mail_id_zurueck():
    assert ap.mailfeedback_pruefe(MAILFB_GOLDEN, SECRET) == MAILFB_ID


def test_mailfeedback_nimmt_kein_klick_token():
    """Die Präfixe trennen die Verwendungen: ein Klick-Token mit passender
    Nutzlast ist kein Feedback-Token."""
    assert ap.mailfeedback_pruefe(KLICK_GOLDEN, SECRET) is None


def test_mailfeedback_gefaelscht_oder_ohne_secret():
    nutzlast, sig = MAILFB_GOLDEN.split(".")
    assert ap.mailfeedback_pruefe(nutzlast + "." + sig[:-2] + "AA", SECRET) is None
    assert ap.mailfeedback_token(MAILFB_ID, "") is None
    assert ap.mailfeedback_pruefe(MAILFB_GOLDEN, "") is None


def test_normiere_wie_abo_auth():
    """Grossschreibung und Rand-Leerzeichen dürfen keinen zweiten Nutzer erzeugen."""
    assert ap.pseudonym("  A.Muster@redaktion.example ", SECRET) == ap.pseudonym(EMAIL, SECRET)


def test_tag_berlin_nutzt_die_lokale_zeitzone():
    """Der Tages-Schlüssel folgt Europe/Berlin, nicht UTC.

    Um 00:30 Berliner Zeit ist es UTC noch der Vortag. Ein UTC-Schlüssel
    schöbe die abendliche Arbeit einer Redakteurin in den Vortag."""
    from datetime import datetime, timezone
    assert ap.tag_berlin(datetime(2026, 8, 23, 22, 30, tzinfo=timezone.utc)) == "2026-08-24"
    assert ap.tag_berlin(datetime(2026, 8, 24, 21, 30, tzinfo=timezone.utc)) == "2026-08-24"


def test_ausschlussliste_enthaelt_das_abnahme_konto_auch_ohne_env():
    """Das Abnahme-Konto aus `frontend/scripts/abnahme-cookie.mjs` ist nie
    Nutzung. Es fällt auch dann heraus, wenn die Env-Liste leer ist."""
    assert ap.ausschluss_liste("") == ["abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example"]
    assert ap.ausschluss_liste(None) == ["abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example"]


def test_ausschlussliste_ergaenzt_die_env_ohne_dubletten():
    assert ap.ausschluss_liste(" Flo@redaktion.example , ") == ["flo@redaktion.example", "abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example"]
    assert ap.ausschluss_liste("flo@redaktion.example, ABNAHME-Claude@redaktion.example") == \
        ["flo@redaktion.example", "abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example"]


def test_ist_testkonto_erkennt_jede_abnahme_adresse():
    """Dasselbe Muster, das `frontend/scripts/abnahme-cookie.mjs` ausstellt."""
    assert ap.ist_testkonto("abnahme-claude@redaktion.example")
    assert ap.ist_testkonto(" Abnahme-Kalttest@redaktion.example ")
    assert not ap.ist_testkonto("flo@redaktion.example")
    assert not ap.ist_testkonto("x.abnahme-claude@redaktion.example")
    assert not ap.ist_testkonto("abnahme-claude")
    assert not ap.ist_testkonto(None)


# Golden-Vektor der Storyalarm-Rückmeldung: steht identisch in
# `frontend/lib/storyalarm-token.test.ts`. Python signiert (Storyalarm-Mail),
# TypeScript prüft (`/api/storyalarm/rueckmeldung`).
STORYALARM_FUND = "f-3a9c1e0b7d42"
STORYALARM_GOLDEN = (
    "eyJmIjoiZi0zYTljMWUwYjdkNDIiLCJ1Ijoia2Vpbl9mdW5kIiwiaCI6Ijk0M2E0YWNmODYyMzdm"
    "YjQ2OWYyOWJiM2FkNTFlMGE4ZmVlNjg5NmE3NmFiOWFlYmExYWVjNDEzODYxMTYxZDQiLCJuIjoi"
    "MGNjN2UzOWJkNTM5OGE5MyJ9"
    ".d78XKM4rD3thTq1SmgDfuHhWidGn_QXnuTldMkAeIvA"
)


# Dateischlüssel des Nutzerzustands: HMAC mit Domänenpräfix statt sha256, damit
# sich eine Adresse ohne Secret nicht per Wörterbuch zurückrechnen lässt.
# Erwartung unabhängig per openssl gerechnet:
#   printf '%s' "storyalarm-nutzer:a.muster@redaktion.example" | openssl dgst -sha256 -hmac "$SECRET"
# Steht identisch in `frontend/lib/storyalarm-nutzer-store.test.ts`.
STORYALARM_NUTZER_GOLDEN = "943a4acf86237fb469f29bb3ad51e0a8fee6896a76ab9aeba1aec413861161d4"


def test_storyalarm_nutzer_schluessel_ist_hmac_mit_praefix():
    assert ap.storyalarm_nutzer_schluessel(EMAIL, SECRET) == STORYALARM_NUTZER_GOLDEN
    assert ap.storyalarm_nutzer_schluessel(" A.Muster@redaktion.example ", SECRET) == STORYALARM_NUTZER_GOLDEN
    # Ohne Secret oder Adresse gibt es keinen Schlüssel, nie einen Rückfall auf sha256.
    assert ap.storyalarm_nutzer_schluessel(EMAIL, "") is None
    assert ap.storyalarm_nutzer_schluessel("", SECRET) is None


def test_storyalarm_token_golden():
    assert ap.storyalarm_token(STORYALARM_FUND, "kein_fund", EMAIL, SECRET) == STORYALARM_GOLDEN


def test_storyalarm_token_traegt_hmac_schluessel_und_pseudonym_nie_die_adresse():
    daten = ap.storyalarm_pruefe(STORYALARM_GOLDEN, SECRET)
    assert daten["h"] == STORYALARM_NUTZER_GOLDEN
    # Kein ungesalzener sha256 der Adresse mehr im Token.
    assert hashlib.sha256(EMAIL.encode()).hexdigest() not in json.dumps(daten)
    assert daten["n"] == ap.pseudonym(EMAIL, SECRET)
    assert EMAIL not in json.dumps(daten)
    # Groß- und Kleinschreibung der Adresse ändern nichts.
    assert ap.storyalarm_token(STORYALARM_FUND, "kein_fund", " A.Muster@redaktion.example ", SECRET) == STORYALARM_GOLDEN


def test_storyalarm_token_nur_mit_secret_urteil_und_gueltiger_id():
    assert ap.storyalarm_token(STORYALARM_FUND, "kein_fund", EMAIL, "") is None
    assert ap.storyalarm_token(STORYALARM_FUND, "vielleicht", EMAIL, SECRET) is None
    assert ap.storyalarm_token("../f", "kein_fund", EMAIL, SECRET) is None
    assert ap.storyalarm_token(STORYALARM_FUND, "kein_fund", "", SECRET) is None


def test_storyalarm_nimmt_kein_klick_token():
    assert ap.storyalarm_pruefe(KLICK_GOLDEN, SECRET) is None
