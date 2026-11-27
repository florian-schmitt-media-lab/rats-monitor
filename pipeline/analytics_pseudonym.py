#!/usr/bin/env python3
"""Pseudonyme und signierte Artefakte der Nutzungs-Analyse (SPEC §4.2, §7, §9.2).

**Warum es das gibt:** Die Statistik soll beantworten „wie viele Redakteure, wie
oft, wie lange" — ohne dass irgendwo eine Adresse neben einer Nutzungszahl steht.
Also wandert überall dort, wo bisher die E-Mail hinginge, ein Pseudonym hin:

    pseudonym = hex(HMAC-SHA256(SECRET, "pseudonym:" + normiere(email)))[:16]

Es gibt bewusst **keine gespeicherte Zuordnungstabelle**. Wer das Secret nicht
hat, kann ein Pseudonym nicht auflösen; wer es hat, tut das ausschließlich lokal
über `analytics_aufloesung.py`. Das ist der Kern der Position, die im
Zweifel gegenüber einem Betriebsrat vertreten werden muss (SPEC §15).

**Ein Secret, vier Verwendungen — getrennt durch Domain-Präfixe.**
`ANALYTICS_PSEUDONYM_SECRET` signiert das Pseudonym (`"pseudonym:"`), die
Such-Kennung (`"kennung:"`), das Mail-Klick-Token (`"klick:"`), das Token
des Feedback-Knopfs in den Abo-Mails (`"mailfb:"`) und die Rückmeldeknöpfe der
Storyalarm-Mail (`"storyalarm:"`) samt dem Dateischlüssel des Storyalarm-
Nutzerzustands (`"storyalarm-nutzer:"`). Vier Secrets
wären betrieblich nicht handhabbar; die Präfixe verhindern, dass ein Artefakt der
einen Verwendung in der anderen gültig ist.

**Zwillings-Implementierung.** `frontend/lib/analytics/kennung.ts` und
`frontend/lib/analytics/klick-token.ts` rechnen dasselbe in TypeScript. Ein
Golden-Vektor steht identisch in `test_analytics_pseudonym.py` und
`frontend/lib/analytics/kennung.test.ts`; wer eine Seite ändert, sieht die andere
rot werden. Format der signierten Artefakte ist bewusst dasselbe wie beim
Session-Cookie und beim Abo-Token: `base64url(JSON).base64url(HMAC-SHA256)`.

**Ein Secret-Wechsel wechselt ALLE Identitäten.** Kohorten, Erstlogin-Kurve und
Wiederkehr-Rhythmus brechen dabei ab; das Secret ist so dauerhaft wie die Daten.
Deshalb ist eine Rotation bewusst nicht vorgebaut (SPEC §13.3, §17).
"""
import os
import json
import time
import base64
import hashlib
import hmac
import re

#: Länge des Pseudonyms in Hex-Zeichen. 16 = 64 Bit: für eine Redaktion um
#: Größenordnungen kollisionsfrei und in der Protokoll-Ansicht noch lesbar.
PSEUDONYM_LEN = 16

#: Gültigkeit der Such-Kennung. Sie schaltet nichts frei, sie beglaubigt nur eine
#: Zählung — deshalb großzügiger als das 15-Minuten-Abo-Token.
KENNUNG_GUELTIG_SEK = 24 * 3600


def _b64e(roh: bytes) -> str:
    return base64.urlsafe_b64encode(roh).decode().rstrip("=")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _hmac(nachricht: str, secret: str) -> bytes:
    return hmac.new(secret.encode(), nachricht.encode(), hashlib.sha256).digest()


def normiere(email) -> str:
    """Adressen vergleichen sich klein und ohne Rand-Leerzeichen.

    Wortgleich zu `abo_auth.normiere` und `lib/abo-token.ts normiereEmail`.
    Ohne diese Regel wäre `A.Muster@redaktion.example` ein anderer Nutzer als
    `a.muster@redaktion.example` — zwei Zeilen in jeder Kohorte, für dieselbe Person."""
    return (email or "").strip().lower()


#: Test-Identitäten, die nie Nutzung sind — fest im Code, unabhängig von der
#: Env. `frontend/scripts/abnahme-cookie.mjs` stellt für Browser-Abnahmen ein
#: Cookie auf `abnahme-claude@redaktion.example` aus; ohne diese Regel zählte jede Abnahme
#: als Redakteurin in Statistik, PostHog-Export und Abo-Versand-Ereignis.
#: Wortgleich zu `TESTKONTEN` in `frontend/lib/analytics/ausschluss.ts`.
TESTKONTEN = ("abnahme-claude@redaktion.example", "abnahme-kalttest@redaktion.example")


def ausschluss_liste(text) -> list:
    """`ANALYTICS_AUSSCHLUSS_EMAILS` zerlegen: Komma-Liste, normiert, ohne Leere
    — und immer ergänzt um die festen `TESTKONTEN`, ohne Dubletten.

    Die reine Zerlegung steht hier und nicht bei einem der Aufrufer, weil sie
    inzwischen an vier Stellen gebraucht wird (Rollup, Abo-Lauf, PostHog-Export,
    Frontend-Port in `frontend/lib/analytics/ausschluss.ts`) und jeder Aufrufer
    seine Env aus einer anderen Quelle liest. Weil alle hierüber gehen, wirkt
    der Ausschluss der Testkonten auch dort, wo nur Pseudonyme verglichen
    werden. Wer hier etwas ändert, zieht den TS-Zwilling nach."""
    out = []
    for a in (normiere(t) for t in [*str(text or "").split(","), *TESTKONTEN]):
        if a and a not in out:
            out.append(a)
    return out


#: Das Muster aller Test-Identitäten — dasselbe, mit dem
#: `frontend/scripts/abnahme-cookie.mjs` nur `abnahme-…@`-Adressen ausstellt.
TESTKONTO_MUSTER = re.compile(r"^abnahme-[^@]*@")


def ist_testkonto(email) -> bool:
    """Ob eine Adresse eine Test-Identität (`abnahme-…@`) ist.

    Für Aufrufer, die ADRESSEN vergleichen (Abo-Lauf): dort greift das Muster
    für jede Abnahme-Identität. Wo nur Pseudonyme vorliegen (Rollup,
    PostHog-Export), lässt sich ein Muster nicht anwenden — dort wirken allein
    die aufgezählten `TESTKONTEN` aus `ausschluss_liste`. TS-Zwilling:
    `frontend/lib/analytics/ausschluss.ts`."""
    return bool(TESTKONTO_MUSTER.match(normiere(email)))

def secret_aus_env() -> str:
    return os.environ.get("ANALYTICS_PSEUDONYM_SECRET", "").strip()


def pseudonym(email, secret: str = None):
    """Das Pseudonym zu einer Adresse — oder None ohne Adresse oder ohne Secret.

    Ohne Secret gibt es KEINEN Rückfall auf die Klartext-Adresse. Läge die
    Env-Var nicht an, würde ein solcher Rückfall genau dann Klartext schreiben,
    wenn die Konfiguration schiefliegt (SPEC §6.3)."""
    s = secret if secret is not None else secret_aus_env()
    adr = normiere(email)
    if not s or not adr:
        return None
    return _hmac("pseudonym:" + adr, s).hex()[:PSEUDONYM_LEN]


def kennung_signiere(pseudo: str, ablauf_ts: float, secret: str) -> str:
    """Signierte Such-Kennung `base64url({p,exp}).base64url(HMAC)`.

    In Produktion signiert die TS-Seite (`/api/nutzung/kennung`); hier steht die
    Funktion für Tests und als Erzeuger des Golden-Vektors. Der Suchdienst prüft
    nur — deshalb ist die Schlüsselreihenfolge im JSON ohne Belang."""
    nutzlast = _b64e(json.dumps(
        {"p": pseudo, "exp": int(ablauf_ts)},
        separators=(",", ":")).encode())
    return f"{nutzlast}.{_b64e(_hmac('kennung:' + nutzlast, secret))}"


def _pruefe_signiert(artefakt, secret: str, praefix: str):
    """Gemeinsamer Kern von `kennung_pruefe` und der Klick-Token-Prüfung.

    Gibt die entpackte Nutzlast zurück oder None. Wirft nie: eine kaputte
    Eingabe von außen ist kein Serverfehler. Ohne Secret gilt NICHTS — dieselbe
    fail-closed-Regel wie `abo_auth.pruefe`, damit eine fehlende Env-Var die
    Härtung nicht ausgerechnet dann abschaltet, wenn die Konfiguration
    schiefliegt."""
    if not secret or not artefakt or not isinstance(artefakt, str):
        return None
    if artefakt.count(".") != 1:
        return None
    nutzlast_b64, sig = artefakt.split(".", 1)
    if not nutzlast_b64 or not sig:
        return None
    try:
        erwartet = _b64e(_hmac(praefix + nutzlast_b64, secret))
    except Exception:  # noqa: BLE001 — kaputte Eingabe ist kein Serverfehler
        return None
    if not hmac.compare_digest(sig, erwartet):
        return None
    try:
        return json.loads(_b64d(nutzlast_b64))
    except Exception:  # noqa: BLE001
        return None


def kennung_pruefe(kennung, secret: str = None, jetzt: float = None):
    """Das Pseudonym aus einer Such-Kennung — oder None.

    None bei kaputt, gefälscht, abgelaufen oder ohne Secret. Der Suchdienst
    zählt dann anonym weiter (`nutzer: null`); eine Suche darf an der Telemetrie
    nie scheitern."""
    s = secret if secret is not None else secret_aus_env()
    daten = _pruefe_signiert(kennung, s, "kennung:")
    if not isinstance(daten, dict):
        return None
    try:
        pseudo, exp = str(daten["p"]), float(daten["exp"])
    except Exception:  # noqa: BLE001
        return None
    if (jetzt if jetzt is not None else time.time()) > exp:
        return None
    return pseudo or None


def klick_token(ziel: str, pseudo, mail_id: str, secret: str = None, art: str = None):
    """Signiertes Token für den Klick-Zähler in einer Alert-Mail (SPEC §9.2).

    `ziel` ist IMMER ein relativer Pfad samt Query; `/api/klick` prüft ihn
    zusätzlich mit `sicheresZiel`, doppelter Boden gegen Open Redirect.

    **Kein Ablauf-Feld, mit Absicht.** Redakteure klicken eine Alert-Mail auch
    Wochen später an; ein verfallenes Token wäre ein toter Link in der Mail. Das
    Token schaltet nichts frei (das Ziel liegt hinter dem Login), es beglaubigt
    nur eine Zählung; Replay erzeugt höchstens Doppelklicks desselben
    Empfängers.

    Ohne Secret gibt es None — `abo_mail` verschickt dann den ungewickelten
    Direktlink. Der Mail-Versand darf nie an der Statistik scheitern.

    `art` (`thema`/`person`) ordnet den Klick einer Abo-Sorte zu. Ohne Art
    fehlt das Feld `a` ganz, dann bleibt das Token bytegleich zu denen, die
    vor der Aufteilung verschickt wurden (Golden-Vektor)."""
    s = secret if secret is not None else secret_aus_env()
    if not s or not ziel:
        return None
    daten = {"z": ziel, "n": pseudo or None, "m": mail_id or ""}
    if art:
        daten["a"] = art
    nutzlast = _b64e(json.dumps(daten, separators=(",", ":")).encode())
    return f"{nutzlast}.{_b64e(_hmac('klick:' + nutzlast, s))}"


def klick_pruefe(token, secret: str = None):
    """Die Nutzlast eines Klick-Tokens — oder None.

    Steht hier nur, damit die Python-Seite ihr eigenes Token gegenprüfen kann;
    in Produktion prüft `frontend/lib/analytics/klick-token.ts`."""
    s = secret if secret is not None else secret_aus_env()
    daten = _pruefe_signiert(token, s, "klick:")
    if not isinstance(daten, dict) or not isinstance(daten.get("z"), str):
        return None
    return daten


def mailfeedback_token(mail_id: str, secret: str = None):
    """Signiertes Token für den Knopf „Feedback zu dieser Mail" (`abo_mail`).

    Es trägt nur die Mail-Id, nie eine Adresse: die URL landet in Verläufen und
    Logs. Was die Mail war und an wen sie ging, schlägt der Server im
    Mail-Archiv nach (`mail_archiv`). Signiert, damit niemand per erfundener Id
    fremde Archiv-Einträge an sein Feedback hängt. Kein Ablauf, wie beim
    Klick-Token: eine Mail wird auch Wochen später noch beanstandet.

    Ohne Secret gibt es None; die Mail bekommt dann einen Knopf ohne Bezug."""
    s = secret if secret is not None else secret_aus_env()
    if not s or not mail_id:
        return None
    nutzlast = _b64e(json.dumps({"m": str(mail_id)}, separators=(",", ":")).encode())
    return f"{nutzlast}.{_b64e(_hmac('mailfb:' + nutzlast, s))}"


def mailfeedback_pruefe(token, secret: str = None):
    """Die Mail-Id aus einem Feedback-Token, oder None. Prüft in Produktion
    `frontend/lib/mail-feedback/bezug.ts`; hier für die Gegenprobe."""
    s = secret if secret is not None else secret_aus_env()
    daten = _pruefe_signiert(token, s, "mailfb:")
    if not isinstance(daten, dict) or not isinstance(daten.get("m"), str):
        return None
    return daten["m"] or None


#: Die drei Rückmeldungen auf einen Storyalarm-Fund (docs/storyalarm.md
#: § Nutzerzustand). Wortgleich zu `UrteilWert` in `frontend/lib/storyalarm.ts`.
STORYALARM_URTEILE = ("trifft_zu", "kein_fund", "bekannt")


def storyalarm_nutzer_schluessel(email, secret: str = None):
    """Dateischlüssel des persönlichen Storyalarm-Zustands
    (`storyalarm/nutzer/<schlüssel>.json`, privater Bucket).

    `hex(HMAC-SHA256(SECRET, "storyalarm-nutzer:" + normiere(email)))`, volle
    Länge. Bewusst kein bloßer SHA-256 der Adresse: Redaktionsadressen folgen einem
    Muster und ließen sich per Wörterbuch zurückrechnen, und der Schlüssel steht
    im Rückmelde-Token, also in jeder geloggten Mail-URL. Eigenes Präfix, damit
    er nie mit dem Pseudonym (`"pseudonym:"`) zusammenfällt.

    Wortgleich zu `nutzerSchluessel` in `frontend/lib/storyalarm-nutzer-store.ts`
    (Golden-Vektor in beiden Tests). None ohne Secret oder Adresse: kein
    Rückfall auf einen ungesalzenen Hash."""
    s = secret if secret is not None else secret_aus_env()
    adr = normiere(email)
    if not s or not adr:
        return None
    return hmac.new(s.encode(), ("storyalarm-nutzer:" + adr).encode(), hashlib.sha256).hexdigest()


def storyalarm_token(fund_id: str, urteil: str, email, secret: str = None):
    """Signiertes Token für die Rückmeldeknöpfe der Storyalarm-Mail.

    Ein Klick auf „trifft zu“, „kein Fund“ oder „schon bekannt“ speichert das
    Urteil ohne Login (`/api/storyalarm/rueckmeldung`). Das Token trägt deshalb,
    WESSEN Zustand sich ändert: `h` ist der Dateischlüssel
    `storyalarm_nutzer_schluessel` (HMAC mit Secret) und damit der Dateiname
    `storyalarm/nutzer/<h>.json`, nie die Adresse und kein ohne Secret
    umkehrbarer Hash (die URL landet in Verläufen und Logs). `n` ist das Pseudonym fürs Zählwerk,
    fehlt ohne Secret nie, weil es dann gar kein Token gibt.

    Kein Ablauf, wie beim Klick-Token: eine Mail wird auch Wochen später noch
    beantwortet, und das Token kann nur dieses eine Urteil dieser einen Person
    zu diesem einen Fund setzen. Geprüft wird in
    `frontend/lib/storyalarm-token.ts` (Golden-Vektor in beiden Tests).

    None ohne Secret, ohne Adresse, bei unbekanntem Urteil oder kaputter Fund-Id;
    die Mail zeigt dann keine Rückmeldeknöpfe."""
    s = secret if secret is not None else secret_aus_env()
    adr = normiere(email)
    if not s or not adr or urteil not in STORYALARM_URTEILE:
        return None
    if not isinstance(fund_id, str) or not re.fullmatch(r"f-[0-9a-f]{12}", fund_id):
        return None
    daten = {
        "f": fund_id,
        "u": urteil,
        "h": storyalarm_nutzer_schluessel(adr, s),
        "n": pseudonym(adr, s),
    }
    nutzlast = _b64e(json.dumps(daten, separators=(",", ":")).encode())
    return f"{nutzlast}.{_b64e(_hmac('storyalarm:' + nutzlast, s))}"


def storyalarm_pruefe(token, secret: str = None):
    """Die Nutzlast eines Storyalarm-Tokens, oder None. In Produktion prüft
    `frontend/lib/storyalarm-token.ts`; hier für die Gegenprobe."""
    s = secret if secret is not None else secret_aus_env()
    daten = _pruefe_signiert(token, s, "storyalarm:")
    if not isinstance(daten, dict) or daten.get("u") not in STORYALARM_URTEILE:
        return None
    return daten


def tag_berlin(jetzt=None) -> str:
    """Der Tages-Schlüssel `YYYY-MM-DD` in Europe/Berlin.

    Pendant zu `frontend/lib/analytics/day-key.ts dayKeyBerlin`. Bewusst NICHT
    UTC (anders als `abo_store.zeitschluessel`, wo es um ein Kontingent geht):
    hier ist der Tag eine redaktionelle Aussage. Um 23:30 Berliner Zeit ist es
    UTC schon der Folgetag; ein UTC-Schlüssel schöbe den Feierabend einer
    Redakteurin in den nächsten Tag und zerschnitte jede Tagesauswertung.

    Das Image bringt `tzdata` ausdrücklich mit (s. Dockerfile) — ohne das wüsste
    `zoneinfo` in einem slim-Image nichts von Europe/Berlin."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    j = jetzt if jetzt is not None else datetime.now(ZoneInfo("Europe/Berlin"))
    return j.astimezone(ZoneInfo("Europe/Berlin")).date().isoformat()
