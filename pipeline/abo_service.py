"""Themen-Abo: Flask-Dienst mit eingebauter Oberfläche — lokaler Prototyp UND
Cloud-Run-Service (`ratsmonitor-abo`) hinter der Closed-Beta-Seite
`/themen-monitoring`.

Ein Redakteur soll seinen Satz eintippen, sehen was für eine Filterregel daraus
wird, an echten Dokumenten prüfen ob die Regel trifft, nachschärfen, und das
Ergebnis als Abo ablegen. Bewusst NICHT im Next.js-Frontend: eine Vorschau
dauert bis zu 90 Sekunden und würde in Vercels Funktions-Zeitlimit laufen —
deshalb ruft der Browser diesen Dienst DIREKT auf (und deshalb braucht er
CORS, s.u.).

Was der Cloud-Betrieb gegenüber dem Prototyp ändert (alles umschaltbar, der
lokale Weg bleibt der Default):

* **Speicher** — `ABO_STORE=gcs` legt Abos im privaten Bucket ab statt auf der
  Platte (Cloud Run vergisst sie sonst bei jedem Deploy, s. `abo_store`).
* **Modelle** — `ABO_LLM=openai`, Regel auf `gpt-6-luna`/medium, Urteil auf
  `gpt-6-luna`/medium (s. `llm.STELLEN`).
* **Kostendeckel** — der Dienst ist öffentlich und ohne Login; ohne Deckel
  wäre ein fremdes Skript eine unbegrenzte OpenAI-Rechnung (`abo_store`).

Drei Entscheidungen, die man dem Code sonst nicht ansieht:

1. **Der Korpus wird EINMAL beim ersten Request geladen und gehalten.** Er hat
   über 5000 Kandidaten; pro Request zu laden hieße, jeden Klick mit dem
   Download zu bezahlen. Geladen wird erst beim ersten Request, nicht beim
   Import, damit Tests und `--help` ohne Netz auskommen.

2. **Alles Teure liegt hinter einer Modul-Funktion** (`_regel_bauen`,
   `_kandidaten`, `_volltexte`, `_urteil`, `_katalog`, `_mail_modul`). Das ist
   der einzige Grund, warum `test_abo_service.py` die komplette Route ohne
   einen einzigen Netzaufruf durchspielen kann.

3. **Kein Endpunkt zeigt je einen Stacktrace.** Ein Redakteur, der einen
   Traceback sieht, meldet nichts Brauchbares zurück; er soll lesen können, was
   schiefging (LLM-Timeout, Suche nicht erreichbar) und es erneut versuchen.

Start lokal: `./.venv/bin/python abo_service.py` (Port 5055, `ABO_PORT`
überschreibt); das LLM läuft dabei über die Claude-Subscription
(`ABO_LLM=claude`), NIE über OpenAI. In der Cloud startet gunicorn
`abo_service:app` auf `$PORT` (s. `setup_abo_service.sh`).
"""

import datetime
import html
import inspect
import json
import os
import pathlib
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

from flask import Flask, Response, jsonify, request

import abo_kandidaten
import abo_korpus
import abo_auth
import abo_gremien
import abo_gremien_stand
import abo_person
import abo_protokoll
import abo_teilen
import abo_ranking
import abo_regel
import abo_store
import abo_storyalarm
import abo_thema
import abo_treffer
import abo_urteil
import abo_zustellung

DATEN_DATEI = pathlib.Path(os.environ.get("ABO_DATEN") or ".abo-daten/abos.json")
# `PORT` gibt Cloud Run vor (der Container MUSS darauf hören), `ABO_PORT` ist
# die lokale Stellschraube. Gebunden wird nur dann auf 0.0.0.0, wenn `PORT`
# gesetzt ist: lokal soll der Prototyp nicht ungefragt im WLAN stehen.
PORT = int(os.environ.get("PORT") or os.environ.get("ABO_PORT") or "5055")
HOST = "0.0.0.0" if os.environ.get("PORT") else "127.0.0.1"  # noqa: S104

# Wie viele Dokumente das Modell in der Vorschau beurteilt. Zwölf ist die
# Grenze, an der ein Durchgang noch unter einer Minute bleibt und der Redakteur
# trotzdem genug sieht, um die Regel zu beurteilen.
VORSCHAU_DECKEL = 20
RUECKBLICK_DECKEL = 60
RUECKBLICK_TAGE = 90
URTEIL_WORKERS = 6
# Obergrenze für den Volltext-Abruf. Breite Themen liefern mehrere hundert
# Kandidaten; die Vorschau soll die neuesten zeigen und nicht am Download
# hängen. Die ungedeckelte Kandidatenzahl wird trotzdem gemeldet, denn genau
# sie sagt dem Redakteur, ob sein Thema zu weit gefasst ist.
VOLLTEXT_DECKEL = 400
# Wie viele verworfene Dokumente die Antwort mitschickt. Sie sind die einzige
# Möglichkeit für den Redakteur zu sehen, WARUM sein Filter etwas aussortiert
# hat; ungedeckelt wären es bei breiten Themen zwölf Absagen statt Treffern.
DANEBEN_DECKEL = 5
# Wie lange ein einmal geladener Dokumentenbestand im Prozess gilt. In der
# Cloud läuft eine Instanz wegen min-instances=1 tage- bis wochenlang durch:
# ohne Frist sähe der Dienst neue Vorlagen und Protokolle erst nach dem
# nächsten Deploy, also ausgerechnet das nicht, wofür es ihn gibt. Eine Stunde
# passt zum stündlichen Scrape-Lauf.
KORPUS_TTL = int(os.environ.get("ABO_KORPUS_TTL") or "3600")

# Die Next.js-Seite /themen-monitoring ruft diesen Dienst direkt aus dem
# Browser. Bewusst eine Allowlist und kein "*": der Dienst legt Abos an und
# löscht sie, ein Sternchen ließe jede beliebige Seite das im Browser des
# Redakteurs auslösen. Überschreibbar per `ABO_CORS_ORIGINS` (kommagetrennt).
CORS_ORIGINS = tuple(
    o.strip() for o in (os.environ.get("ABO_CORS_ORIGINS") or
                        "http://localhost:3106,http://127.0.0.1:3106,"
                        "https://ratsmonitor.example.org"
                        ).split(",") if o.strip())


# --------------------------------------------------------------------------
# Austauschbare Außenkontakte (Injektionspunkte der Tests)
# --------------------------------------------------------------------------

def _katalog(index: list) -> list:
    """Portal-/Ortskatalog für den Regel-Prompt.

    Gebaut aus den Kandidaten selbst statt aus einem zweiten Download: die
    Felder (slug, kommune, stadt) sind dieselben.
    """
    return abo_thema.kommunen_katalog(index)


def _regel_bauen(satz: str, katalog: list, bisher: dict, hinweis: str) -> dict:
    return abo_thema.regel_aus_satz(satz, katalog, bisher=bisher, hinweis=hinweis)


def _kandidaten(regel: dict, alle: list) -> list:
    return abo_kandidaten.kandidaten(regel, alle)


def _volltexte(keys) -> dict:
    return abo_korpus.volltexte(keys)


def _urteil(kandidat: dict, themen: list, volltext: str) -> list:
    return abo_urteil.beurteile(kandidat, themen, volltext)


def _mail_modul():
    """`abo_mail` entsteht parallel. Fehlt es, ist das kein Absturz, sondern
    eine Zustandsmeldung an die Oberfläche."""
    try:
        import abo_mail
    except Exception:
        return None
    return abo_mail


# --------------------------------------------------------------------------
# Speicherung
# --------------------------------------------------------------------------

def lade_abos(datei) -> list:
    """Abos von der Platte. Eine kaputte Datei ergibt eine leere Liste: der
    Prototyp soll trotzdem starten, statt an einer halb geschriebenen JSON zu
    hängen.

    Bleibt als Datei-Kürzel neben dem Store (`abo_store.LokalerStore`) stehen:
    für Skripte und Tests, die einfach nur in eine bekannte Datei schauen
    wollen, ist ein Store-Objekt Zeremonie ohne Gewinn.
    """
    return abo_store.LokalerStore(datei).lade_abos()


def speichere_abos(datei, abos: list) -> None:
    """Atomar schreiben, damit ein Absturz mitten im Schreiben nicht genau die
    Datei zerstört, die gerade den einzigen Bestand hält."""
    abo_store.LokalerStore(datei)._schreibe(abo_store.ABOS_KEY, abos, None)


def neues_abo(regel: dict, email: str, rhythmus: str,
              geteilt: bool = False, gebiet=None) -> dict:
    satz = (regel.get("satz") or "").strip()
    titel = (regel.get("titel") or satz or "Ohne Titel").strip()[:80]
    return {
        "id": uuid.uuid4().hex[:12],
        "typ": "thema",
        "titel": titel,
        "satz": satz,
        "regel": regel,
        "email": email,
        "rhythmus": rhythmus,
        "aktiv": True,
        # Vorgabe „angehakt" steht in der OBERFLÄCHE, nicht hier: wer den
        # Dienst ohne das Feld ruft, hat sich nicht entschieden — und dann ist
        # privat die einzige vertretbare Annahme (s. abo_teilen.ist_geteilt).
        "geteilt": bool(geteilt),
        "gebiet": abo_teilen.normiere_gebiet(gebiet),
        "erstellt": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"),
        "rueckblick": None,
    }


def pruefe_regel(regel) -> str:
    """Rückgabe: Fehlertext oder leerer String.

    Herausgelöst, damit Anlegen und Bearbeiten dieselbe Schranke benutzen: ein
    Abo ohne Begriffsgruppe meldet entweder nichts oder alles, und das gilt
    für eine nachträglich geänderte Regel genauso wie für eine neue.
    """
    if not isinstance(regel, dict) or not (regel.get("any_of") or []):
        return "Es liegt noch keine geprüfte Regel vor. Zuerst ein Thema prüfen."
    return ""


# Welche Felder darüber entscheiden, WAS ein Thema findet und meldet. `titel`,
# `begruendung` und `rueckfrage` stehen bewusst nicht dabei: sie beschreiben die
# Regel, sie wirken nicht. Ein neuer Name darf keinen 5-Cent-Rückblick auslösen.
REGEL_WIRKFELDER = ("satz", "slugs", "orte", "any_of", "not")


def regel_gleich(a, b) -> bool:
    """Finden zwei Regeln nachweislich dasselbe?

    Der Vergleich entscheidet, ob der gespeicherte Rückblick noch zur Regel
    passt. Im Zweifel (fehlende Felder, None statt Liste) muss er „ungleich"
    sagen: ein überflüssig neu gerechneter Rückblick kostet Cent, ein
    fälschlich behaltener behauptet Treffer, die die neue Regel nie fände.
    """
    a, b = a or {}, b or {}
    return all(_wirkwert(a, f) == _wirkwert(b, f) for f in REGEL_WIRKFELDER)


def _wirkwert(regel: dict, feld: str):
    wert = regel.get(feld)
    if feld == "satz":
        return " ".join(str(wert or "").split())
    return wert or []


def pruefe_eingaben(regel, email: str, rhythmus: str) -> str:
    """Rückgabe: Fehlertext oder leerer String. Bewusst streng bei der Regel,
    denn ein Abo ohne Begriffsgruppe meldet entweder nichts oder alles."""
    problem = pruefe_regel(regel)
    if problem:
        return problem
    if "@" not in (email or "") or "." not in (email or "").split("@")[-1]:
        return "Bitte eine gültige E-Mail-Adresse angeben."
    # Der Rhythmus wird an den Endpunkten normiert (abo_zustellung.
    # normiere_rhythmus), nicht hier abgelehnt: "sofort" gibt es seit
    # 2026-08-11 nicht mehr, und ein alter Client soll deswegen kein 400
    # bekommen — sein Abo läuft dann eben täglich.
    return ""


# --------------------------------------------------------------------------
# Wer sieht welche Abos (der Dienst steht offen im Netz)
# --------------------------------------------------------------------------
#
# Es gibt bewusst KEINEN Login (Produktentscheidung: die Beta soll ohne
# Anmeldung benutzbar sein). Damit ist die Adresse selbst der Schlüssel: wer
# sie kennt, sieht die dazugehörigen Abos. Das ist kein starker Schutz, aber
# es verhindert, dass jeder, der die Cloud-Run-URL kennt, alle Adressen und
# Themen abrufen kann. Ein Thema verrät, woran jemand gerade arbeitet; das ist
# redaktionell heikler als die Adresse.

def _normiert(email) -> str:
    """Vergleichsform einer Adresse: getrimmt, kleingeschrieben."""
    return " ".join(str(email or "").split()).lower()


def abos_fuer(abos: list, email: str) -> list:
    """Beispiel-Abos für alle, eigene Abos nur mit passender Adresse.

    Ohne Adresse werden KEINE fremden Abos ausgeliefert. Der bequeme Weg
    ("kein Filter heißt kein Filter") wäre genau die Lücke, die hier
    geschlossen wird: ein Aufruf ohne Parameter ist der erste, den jemand
    macht, der die URL findet.

    Ausgenommen sind ausdrücklich als `beispiel` markierte Abos. Sie sind der
    Einstieg für neue Besucher: Wer die Seite zum ersten Mal öffnet, hat noch
    nichts abonniert und sähe sonst eine leere Liste, aus der nicht hervorgeht,
    was das Werkzeug eigentlich kann. Beispiel-Abos tragen keine echte Adresse
    nach außen (siehe `oeffentliches_abo`).
    """
    ziel = _normiert(email)
    beispiele = [a for a in abos if a.get("beispiel")]
    if not ziel:
        return beispiele
    eigene = [a for a in abos
              if _normiert(a.get("email")) == ziel and not a.get("beispiel")]
    return beispiele + eigene


def maskiere_email(email: str) -> str:
    """`schmitt@redaktion.example` -> `s***@redaktion.example`.

    Die Oberfläche kennt die Adresse ohnehin (der Nutzer hat sie eingetippt),
    braucht sie also nicht zurück. Ungekürzt wanderte sie durch Proxy-Logs,
    Browser-Caches und jede Fehlermeldung, die jemand in ein Ticket kopiert.
    Die Domäne bleibt stehen: sie macht die Antwort für den Nutzer noch
    wiedererkennbar, ohne die Adresse preiszugeben.
    """
    roh = str(email or "").strip()
    if not roh:
        return ""
    if "@" not in roh:
        return "***"
    lokal, _, domain = roh.partition("@")
    return f"{lokal[:1]}***@{domain}" if lokal else f"***@{domain}"


def oeffentliches_abo(abo: dict, geprueft: str = None) -> dict:
    """Ein Abo, wie es den Dienst verlassen darf (Adresse maskiert).

    Bei Beispiel-Abos entfällt die Adresse ganz: sie werden JEDEM ausgeliefert,
    also darf dort auch keine maskierte Adresse stehen, aus der sich mit der
    Domäne noch etwas ableiten ließe.

    `geprueft` ist die per Abo-Token nachgewiesene Adresse (Paket C3). Stimmt
    sie mit der des Abos überein, geht die Adresse UNMASKIERT zurück: die
    Maskierung war der Ersatz für eine fehlende Zugriffskontrolle, und wo es
    die jetzt gibt, ist sie nur noch im Weg (die Oberfläche zeigte
    `s***@redaktion.example` statt der eigenen Adresse). Für alle anderen bleibt sie.
    """
    abo = abo or {}
    if abo.get("beispiel"):
        return {**abo, "email": ""}
    roh = abo.get("email")
    if geprueft and _normiert(roh) == _normiert(geprueft):
        return {**abo, "email": roh}
    return {**abo, "email": maskiere_email(roh)}


STORYALARM_ABBESTELLT = ("Der Storyalarm ist abbestellt. Es kommen keine Mails mehr. "
                         "Im Ratsmonitor lässt er sich jederzeit wieder abonnieren.")


def storyalarm_ausgabe(abo: dict) -> dict:
    """Storyalarm-Abo, wie es den Dienst verlässt: statt der Liste des
    Gelieferten (wächst mit jedem Fund) nur ihre Länge. Die Oberfläche braucht
    sie nicht, der Lauf liest sie aus dem Speicher."""
    if not abo_storyalarm.ist_storyalarm_abo(abo):
        return abo
    z = abo.get("zustellung") or {}
    return {**abo, "zustellung": {"letzte_zustellung": z.get("letzte_zustellung"),
                                  "geliefert_n": len(z.get("geliefert") or {})}}


def ist_beispiel(abo) -> bool:
    """Ist das ein Beispiel-Abo, also gemeinsames Gut?

    Beispiel-Abos gehören keinem Besucher: sie stehen auf der öffentlichen
    Seite, tragen einen kuratierten, vorberechneten Rückblick und eine fremde
    Adresse. Ohne Login ist diese Markierung die einzige Grenze zwischen „mein
    Abo" und „das Schaufenster für alle", deshalb hängen alle Schreibsperren
    an dieser einen Frage.
    """
    return bool((abo or {}).get("beispiel"))


# --------------------------------------------------------------------------
# Pipeline
# --------------------------------------------------------------------------

def _im_fenster(kandidat: dict, tage: int) -> bool:
    """Liegt das Dokument im Rückblick-Zeitraum?

    Ein Dokument OHNE Datum bleibt drin. Der Rückblick soll zeigen, was ein Abo
    gefunden hätte; ein fehlendes Freigabedatum ist ein Datenloch der Quelle
    und kein Grund, das Dokument verschwinden zu lassen.
    """
    roh = str(kandidat.get("datum") or "")[:10]
    if len(roh) < 10:
        return True
    grenze = (datetime.date.today() - datetime.timedelta(days=int(tage))).isoformat()
    return roh >= grenze


def _texte_je_kandidat(kandidaten: list) -> dict:
    """id -> Volltext. Vorlage und Anlagen werden zusammengehängt: das Thema
    steht oft nur in einer Anlage."""
    keys = [k for kand in kandidaten for k in (kand.get("text_keys") or [])]
    texte = _volltexte(keys)
    out = {}
    for kand in kandidaten:
        teile = [texte.get(k) or "" for k in (kand.get("text_keys") or [])]
        out[kand["id"]] = "\n\n".join(t for t in teile if t).strip()
    return out


def _treffer(kandidat: dict, urteil: dict) -> dict:
    # Titel, lesbare Dokumentart und entzitierte Fundstelle entstehen hier
    # einmal für alle Ausgabewege (abo_treffer).
    return abo_treffer.aufbereitet(kandidat, {
        "id": kandidat.get("id"),
        "betreff": kandidat.get("betreff"),
        "kommune": kandidat.get("kommune") or kandidat.get("stadt"),
        "gremium": kandidat.get("gremium"),
        "doktyp": kandidat.get("doktyp"),
        "datum": kandidat.get("datum"),
        "pdf_view_url": kandidat.get("pdf_view_url"),
        "detail_url": kandidat.get("detail_url"),
        # Die Mail zeigt anstehende Beratungstermine (abo_mail._block); ohne
        # dieses Feld fiele in der Testmail genau der Teil weg, der aus einem
        # Fund einen Termin macht.
        "beratungen": kandidat.get("beratungen") or [],
        "begruendung": urteil.get("begruendung"),
        "fundstelle": urteil.get("fundstelle"),
        "konfidenz": urteil.get("konfidenz"),
    })


def _urteile(regel: dict, kandidaten: list, texte: dict) -> tuple:
    """Die Top-Kandidaten parallel beurteilen.

    Rückgabe: (treffer, knapp_daneben, gescheitert). `gescheitert` zählt die
    Urteile, die eine Ausnahme warfen: scheitern ALLE, sieht das Ergebnis sonst
    aus wie „nichts gefunden" (so lief der Zustell-Lauf wochenlang ohne
    Modell-Backend, und niemand merkte es).

    Ein einzelner Fehlschlag (CLI-Timeout, Rate-Limit) verwirft nur dieses
    Dokument. Den ganzen Durchgang wegzuwerfen, weil eins von zwanzig Urteilen
    scheiterte, wäre für einen Prototyp die schlechtere Wahl.

    Die Ablehnungen werden mitgeliefert, statt sie wegzuwerfen. Eine leere
    Vorschau ist sonst nicht interpretierbar: Der Redakteur weiß nicht, ob sein
    Thema im Bestand fehlt oder ob seine Formulierung danebengreift. "Neues
    Baugebiet in Belm" etwa liefert zu Recht nichts, weil dort nur Änderungen
    bestehender Gewerbepläne vorliegen; das zu SEHEN ist der Unterschied
    zwischen einem stummen Werkzeug und einem, mit dem man nachschärfen kann.
    """
    if not kandidaten:
        return [], [], 0
    themen = [{"satz": regel.get("satz") or regel.get("titel") or "",
               "korrekturen": []}]
    GESCHEITERT = object()

    def eins(kand):
        try:
            urteile = _urteil(kand, themen, texte.get(kand["id"], ""))
        except Exception as exc:  # noqa: BLE001 - pro Dokument isolieren
            print(f"[abo] Urteil fehlgeschlagen für {kand.get('id')}: {exc}")
            return GESCHEITERT
        u = (urteile or [None])[0]
        if not u:
            return None
        return _treffer(kand, u), bool(u.get("passt"))

    with ThreadPoolExecutor(max_workers=URTEIL_WORKERS) as ex:
        alle = list(ex.map(eins, kandidaten))
    gescheitert = sum(1 for b in alle if b is GESCHEITERT)
    bewertet = [b for b in alle if b and b is not GESCHEITERT]
    treffer = [t for t, passt in bewertet if passt]
    # Die knappsten Ablehnungen zuerst: geringe Konfidenz heißt, das Modell war
    # sich unsicher, und genau dort lohnt das Nachschärfen.
    daneben = sorted((t for t, passt in bewertet if not passt),
                     key=lambda t: t.get("konfidenz") or 0.0)[:3]
    return treffer, daneben, gescheitert


def durchlauf(regel: dict, alle: list, *, deckel: int, tage: int = None) -> dict:
    """Die echte Pipeline: Kandidatur, Volltext, Regel, Ranking, Urteil."""
    kandidaten = _kandidaten(regel, alle)
    if tage:
        kandidaten = [k for k in kandidaten if _im_fenster(k, tage)]
    gesamt = len(kandidaten)
    # Gedeckelt wird nach RELEVANZ, nicht nach Datum. Ein Datumsdeckel warf im
    # Praxislauf eine passende Vorlage zur Grundschule Glandorf weg, nur weil
    # 400 belanglosere Dokumente jünger waren. Ein Deckel darf das
    # Unwichtigste abschneiden, nie das Älteste.
    vorauswahl = abo_ranking.vorsortiere(regel, kandidaten)[:VOLLTEXT_DECKEL]
    texte = _texte_je_kandidat(vorauswahl)
    passend = [k for k in vorauswahl
               if abo_regel.matches(regel, k, texte.get(k["id"], ""))]
    top = abo_ranking.sortiere(regel, passend, texte)[:max(0, int(deckel))]
    treffer, daneben, gescheitert = _urteile(regel, top, texte)
    return {
        "kandidaten": gesamt,
        "gefiltert": len(passend),
        "geprueft": len(top),
        "gescheitert": gescheitert,
        "treffer": treffer,
        "knapp_daneben": daneben,
    }


# --------------------------------------------------------------------------
# Mailversand (Signatur von abo_mail steht noch nicht fest)
# --------------------------------------------------------------------------

MAIL_FUNKTIONEN = ("sende_testmail", "sende_zustellung", "sende_mail",
                   "sende_digest", "versende", "sende", "zustellen",
                   "verschicke")


def _abbestell_link(modul, abo_id: str) -> str:
    """Der Abbestell-Link der echten Mail, gezeigt auf diesen Dienst.

    Die Basis kommt aus `ABO_BASE_URL`, weil eine Mail aus der Cloud sonst
    einen Link auf `localhost` trüge — der Empfänger käme nie zum Abbestellen,
    und genau das ist die Stelle, an der ein Redakteur beim Ausprobieren
    aussteigt (und bei einer echten Mail ein Rechtsproblem beginnt).
    """
    token = modul.unsubscribe_token(abo_id) if hasattr(modul, "unsubscribe_token") else abo_id
    basis = (os.environ.get("ABO_BASE_URL") or f"http://localhost:{PORT}").rstrip("/")
    return f"{basis}/abbestellen?t={token}"


def _client_ip(anfrage) -> str:
    """Die IP des Aufrufers für den Kostendeckel.

    Auf Cloud Run steht die echte Client-IP im ERSTEN Eintrag von
    `X-Forwarded-For` (dahinter der Google-Load-Balancer); `remote_addr` wäre
    dort für alle Aufrufer identisch und der IP-Deckel damit ein zweiter
    Tagesdeckel. Ein gefälschter Header kann den Deckel umgehen, der
    Tagesdeckel dahinter aber nicht: er ist die Kostenbremse, die IP-Grenze
    verteilt nur fair.
    """
    roh = (anfrage.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return roh or (anfrage.remote_addr or "unbekannt")


def _versende(modul, abo: dict, nachrichten: list):
    """Rendern und verschicken. Rückgabe: (ok, meldung).

    Bevorzugt wird der reguläre Weg `render` + `sende`. Der Namensbinder
    darunter bleibt als Rückfallebene: der Prototyp soll nicht ausfallen, nur
    weil `abo_mail` seine Oberfläche umbaut.
    """
    render = getattr(modul, "render", None)
    sende = getattr(modul, "sende", None)
    if callable(render) and callable(sende):
        g = render(
            nachrichten, empfaenger=abo["email"],
            unsubscribe_link=lambda aid: _abbestell_link(modul, aid))
        # Der Abzug der Mail (abo_mail.Gerendert) für den Feedback-Knopf.
        abzug = getattr(g, "archiv", None)
        if not sende(abo["email"], *g, **({"archiv": abzug} if abzug else {})):
            return False, ("Der Versanddienst hat die Mail nicht angenommen "
                           "(fehlender RESEND_API_KEY oder Resend-Fehler, "
                           "Details im Log des Services).")
        return True, ""
    fn = _mail_funktion(modul)
    if fn is None:
        raise ValueError("in abo_mail.py ist keine Versandfunktion zu finden. "
                         "Gesucht wurde nach: render/sende, "
                         f"{', '.join(MAIL_FUNKTIONEN)}.")
    fn(**_mail_argumente(fn, abo, nachrichten))
    return True, ""


def _mail_funktion(modul):
    for name in MAIL_FUNKTIONEN:
        fn = getattr(modul, name, None)
        if callable(fn):
            return fn
    return None


def _mail_argumente(fn, abo: dict, nachrichten: list) -> dict:
    """Argumente über die PARAMETERNAMEN binden statt über die Position.

    `abo_mail` wird parallel gebaut, seine Signatur ist beim Schreiben dieses
    Prototyps unbekannt. Ein Positionsaufruf würde beim ersten Signaturwechsel
    still das Falsche übergeben; das Binden über Namen scheitert stattdessen
    laut und nennt den Parameter, den es nicht kennt.
    """
    email = abo.get("email")
    titel = abo.get("titel")
    werte = {
        "empfaenger": email, "email": email, "an": email, "to": email,
        "adresse": email, "recipient": email,
        "nachrichten": nachrichten, "meldungen": nachrichten,
        "treffer": nachrichten, "dokumente": nachrichten,
        "eintraege": nachrichten, "items": nachrichten,
        "abo": abo, "abos": {abo["id"]: abo}, "titel": titel, "thema": titel,
        "betreff": f"Ratsmonitor Themen-Abo: {titel}",
    }
    out = {}
    for name, param in inspect.signature(fn).parameters.items():
        if param.kind in (param.VAR_POSITIONAL, param.VAR_KEYWORD):
            continue
        if name in werte:
            out[name] = werte[name]
        elif param.default is param.empty:
            raise ValueError(
                f"{getattr(fn, '__name__', 'abo_mail-Funktion')} erwartet den "
                f"Parameter '{name}', den der Prototyp nicht kennt. "
                f"Bekannt sind: {', '.join(sorted(werte))}.")
    return out


def _nachrichten(abo: dict, treffer: list) -> list:
    """Treffer in die Struktur bringen, die `abo_zustellung.plane_nachrichten`
    erzeugt. So bekommt `abo_mail` im Prototyp exakt das, was es im Betrieb
    bekommt."""
    return [{
        "abo_id": abo["id"],
        "doc_id": t.get("id"),
        "kandidat": t,
        "themen": [{"abo_id": abo["id"], "titel": abo.get("titel"),
                    "begruendung": t.get("begruendung"),
                    "fundstelle": t.get("fundstelle"),
                    "fundstelle_geprueft": t.get("fundstelle_geprueft"),
                    "inhalt": t.get("inhalt")}],
        "still_markieren": [],
    } for t in treffer]


# --------------------------------------------------------------------------
# App
# --------------------------------------------------------------------------

def _gremien_quelle_laden():
    import abo_gremien_quelle
    return abo_gremien_quelle.lade()


def create_app(datei=None, korpus=None, store=None, protokoll=None,
               gremien_stand=None, gremien_quelle=None) -> Flask:
    """`datei`, `korpus`, `store` und `protokoll` sind die einzigen
    Konstruktionsparameter, damit Tests mit einem tmp_path und einer Handvoll
    Dokumenten auskommen.

    Ohne `store` entscheidet `ABO_STORE` (Default lokal auf `datei`); in der
    Cloud steht dort `gcs`, und `datei` bleibt ungenutzt. `protokoll` folgt
    derselben Env (s. `abo_protokoll.aus_env`). Dasselbe gilt für den Zustand
    der Gremien-Abos (`gremien_stand`, `abo_gremien_stand.aus_env`);
    `gremien_quelle` liefert die Sitzungen und Vorlagen für den stillen
    Erststand beim Anlegen.
    """
    app = Flask(__name__)
    speicher = store or abo_store.aus_env(datei=pathlib.Path(datei or DATEN_DATEI))
    buch = protokoll or abo_protokoll.aus_env()
    laden = korpus or (lambda: abo_korpus.alle_kandidaten())
    zustand = {"korpus": None, "stand": 0.0}
    korpus_lock = threading.Lock()
    gremien_zustand = gremien_stand or abo_gremien_stand.aus_env(
        datei=pathlib.Path(datei or DATEN_DATEI))
    quelle_laden = gremien_quelle or _gremien_quelle_laden
    quelle_cache = {"wert": None, "stand": 0.0}
    quelle_lock = threading.Lock()

    def gremien_quelle_jetzt():
        """Sitzungen und Vorlagen für den Erststand, im Prozess gehalten wie
        der Korpus (`KORPUS_TTL`). Ein injizierter Lader (Tests) wird nicht
        gehalten."""
        if gremien_quelle is not None:
            return quelle_laden()
        with quelle_lock:
            if (quelle_cache["wert"] is not None
                    and time.monotonic() - quelle_cache["stand"] < KORPUS_TTL):
                return quelle_cache["wert"]
            quelle_cache["wert"] = quelle_laden()
            quelle_cache["stand"] = time.monotonic()
            return quelle_cache["wert"]

    def alle():
        """Der Dokumentenbestand, im Prozess gehalten und nach `KORPUS_TTL`
        erneuert.

        Der Lock ist nicht Kosmetik: der Dienst fährt mehrere Threads, und ohne
        ihn laden bei abgelaufener Frist alle gleichzeitigen Anfragen denselben
        Bestand parallel herunter. Scheitert das Nachladen, bleibt der ALTE
        Stand stehen: ein paar Stunden alte Dokumente sind für ein
        Frühwarn-Werkzeug unendlich viel besser als eine Fehlermeldung. Nur
        beim allerersten Laden gibt es nichts zu retten, dann wirft es.
        """
        with korpus_lock:
            frisch = (zustand["korpus"] is not None
                      and (time.monotonic() - zustand["stand"]) < KORPUS_TTL)
            if frisch:
                return zustand["korpus"]
            try:
                zustand["korpus"] = laden()
                zustand["stand"] = time.monotonic()
            except Exception as exc:  # noqa: BLE001 - alter Stand schlägt Ausfall
                if zustand["korpus"] is None:
                    raise
                print(f"[abo] Korpus nicht erneuerbar, alter Stand bleibt: {exc}")
                # Nicht sofort erneut versuchen: sonst zahlt jeder Request den
                # Fehlschlag. Ein Fünftel der Frist ist der Kompromiss zwischen
                # "schnell wieder aktuell" und "nicht im Sekundentakt scheitern".
                zustand["stand"] = time.monotonic() - KORPUS_TTL * 0.8
            return zustand["korpus"]

    def fehler(text, code=400):
        return jsonify(fehler=str(text)), code

    def finde(abo_id):
        abos = speicher.lade_abos()
        for i, a in enumerate(abos):
            if a.get("id") == abo_id:
                return abos, i
        return abos, -1

    def kontingent():
        """Kostendeckel für einen teuren Durchlauf. Rückgabe: None = erlaubt,
        sonst die fertige Fehlerantwort.

        Fällt der Speicher aus, wird ABGELEHNT statt durchgewunken: ohne
        Zähler ist der Deckel wirkungslos, und ein Dienst ohne Deckel steht
        offen im Netz vor einem kostenpflichtigen Modell.
        """
        try:
            meldung = speicher.verbrauche_vorschau(_client_ip(request))
        except Exception as exc:  # noqa: BLE001 - nie ein Stacktrace in der UI
            print(f"[abo] Kontingent nicht prüfbar: {exc}")
            return fehler("Der Speicher ist gerade nicht erreichbar, deshalb "
                          "läuft keine Vorschau. Bitte später erneut versuchen.",
                          503)
        return fehler(meldung, 429) if meldung else None

    def schreibsperre(abo, text):
        """Gemeinsame Absage für Schreibzugriffe auf Beispiel-Abos.

        Rückgabe: None = erlaubt, sonst die fertige 403-Antwort. Der Aufruf
        gehört an den ANFANG des Endpunkts, vor Kontingent, Durchlauf und
        Versand: sonst kostet eine abgelehnte Anfrage trotzdem Modell-Geld
        oder verschickt schon eine Mail.
        """
        if not ist_beispiel(abo):
            return None
        return fehler(text, 403)

    def fremdes_abo(abo):
        """Absage, wenn ein Token vorliegt, das Abo aber jemand anderem gehört.

        Rückgabe: None = erlaubt. Ohne Token greift diese Prüfung NICHT — der
        Weg ohne Anmeldung (Alt-Abos, öffentliche Oberfläche) bleibt wie er war, und
        dort ist die Abo-Id ohnehin das einzige Geheimnis. Mit Token ist die
        Adresse aber nachgewiesen, und dann wäre es grob fahrlässig, ein
        fremdes Abo löschen zu lassen.
        """
        geprueft = abo_auth.adresse_aus_anfrage(request)
        if not geprueft:
            return None
        if _normiert((abo or {}).get("email")) == _normiert(geprueft):
            return None
        return fehler("Dieses Abo gehört zu einer anderen Adresse als der "
                      "angemeldeten.", 403)

    @app.get("/health")
    def health():
        """Startprobe von Cloud Run. BEWUSST ohne Korpus- und ohne
        Speicherzugriff: sie soll melden, dass der Prozess steht, und nicht
        beim ersten Aufruf einen 5000-Dokumente-Download oder einen
        GCS-Roundtrip auslösen (eine langsame oder scheiternde Startprobe
        killt den Container, bevor er je einen Request sieht)."""
        return jsonify(ok=True, speicher=speicher.art,
                       korpus_geladen=zustand["korpus"] is not None)

    @app.get("/")
    def index():
        return Response(OBERFLAECHE, mimetype="text/html; charset=utf-8")

    @app.post("/entwurf")
    def entwurf():
        daten = request.get_json(silent=True) or {}
        satz = (daten.get("satz") or "").strip()
        bisher = daten.get("entwurf") or None
        hinweis = (daten.get("hinweis") or "").strip()
        # Wer war das? Die Adresse geht als PSEUDONYM ins Protokoll
        # (`abo_protokoll.eintrag` rechnet sie um), sonst ließe sich "eine
        # Person, zehn Versuche" nicht von "zehn Personen, je ein Versuch"
        # unterscheiden. Die frühere Besucher-Kennung entfällt: seit dem
        # Login-Zwang liegt die Adresse in jedem Schritt vor.
        wer = {"email": (daten.get("email") or "").strip()}
        if not satz and not bisher:
            return fehler("Bitte zuerst ein Thema beschreiben.")
        abgelehnt = kontingent()
        if abgelehnt:
            return abgelehnt
        start = time.monotonic()
        try:
            bestand = alle()
            regel = _regel_bauen(satz, _katalog(bestand), bisher, hinweis)
            ergebnis = durchlauf(regel, bestand, deckel=VORSCHAU_DECKEL)
        except Exception as exc:  # noqa: BLE001 - nie ein Stacktrace in der UI
            # Auch der Fehlschlag gehört ins Protokoll: „Leute geben etwas ein
            # und bekommen nichts" ist die wichtigste Produkt-Beobachtung
            # überhaupt und wäre sonst nirgends sichtbar.
            buch.sicher_schreibe("vorschau_fehler", satz=satz, hinweis=hinweis,
                                 nachgeschaerft=bool(bisher),
                                 meldung=str(exc), **wer)
            return fehler(f"Der Durchlauf ist gescheitert: {exc}", 502)
        buch.sicher_schreibe(
            "vorschau", satz=satz, hinweis=hinweis,
            nachgeschaerft=bool(bisher), regel=regel,
            treffer=ergebnis["treffer"],
            knapp_daneben=ergebnis.get("knapp_daneben") or [],
            kandidaten=ergebnis["kandidaten"], gefiltert=ergebnis["gefiltert"],
            geprueft=ergebnis["geprueft"],
            dauer_ms=int((time.monotonic() - start) * 1000), **wer)
        return jsonify(regel=regel, vorschau=ergebnis["treffer"],
                       knapp_daneben=ergebnis.get("knapp_daneben") or [],
                       kandidaten=ergebnis["kandidaten"],
                       gefiltert=ergebnis["gefiltert"],
                       geprueft=ergebnis["geprueft"],
                       dauer_ms=int((time.monotonic() - start) * 1000))

    @app.get("/abos")
    def abos_liste():
        """Die Abos EINER Adresse.

        **Zwei Wege, und der Unterschied ist der Punkt (Paket C3):**
        - MIT gültigem Abo-Token (`Authorization: Bearer …`, ausgestellt von
          der angemeldeten Next-Route `/api/abo-token`) ist die Adresse
          NACHGEWIESEN. Der `?email=`-Parameter wird dann ignoriert — sonst
          hätte man mit einem eigenen Token fremde Listen abfragen können.
        - OHNE Token gilt das alte Verhalten für die Alt-Abos, die vor dem
          Login-Zwang angelegt wurden: die Adresse aus `?email=` ist der
          Schlüssel, und zurück geht sie nur maskiert. Das ist keine
          Zugriffskontrolle, war es nie, und läuft mit dem letzten Alt-Abo aus.
          Deshalb gehen dort nur Alt-Abo-Arten raus: ein Storyalarm-Abo gab es
          vor dem Login-Zwang nie, und seine Gebiete, Kategorien und sein Takt
          gingen sonst an jeden, der eine fremde Adresse einsetzt.
        """
        geprueft = abo_auth.adresse_aus_anfrage(request)
        ziel = geprueft or request.args.get("email")
        eigene = abos_fuer(speicher.lade_abos(), ziel)
        if not geprueft:
            eigene = [a for a in eigene if not abo_storyalarm.ist_storyalarm_abo(a)]
        staende = gremien_staende([a for a in eigene if abo_gremien.ist_gremien_abo(a)])
        return jsonify(abos=[storyalarm_ausgabe(gremien_ausgabe(
            oeffentliches_abo(a, geprueft), geprueft, staende)) for a in eigene])

    @app.post("/abo")
    def abo_anlegen():
        daten = request.get_json(silent=True) or {}
        regel = daten.get("regel")
        email = (daten.get("email") or "").strip()
        rhythmus = abo_zustellung.normiere_rhythmus(daten.get("rhythmus"))
        problem = pruefe_eingaben(regel, email, rhythmus)
        if problem:
            return fehler(problem)
        # Mit Token darf nur die NACHGEWIESENE Adresse abonnieren. Ohne Token
        # bleibt es beim alten Weg (jede Adresse) — sonst brächen die Alt-Abos
        # und der Weg über die öffentliche Oberfläche.
        geprueft = abo_auth.adresse_aus_anfrage(request)
        if geprueft and _normiert(email) != _normiert(geprueft):
            return fehler("Dieses Abo gehört zu einer anderen Adresse als der "
                          "angemeldeten.", 403)
        abo = neues_abo(regel, email, rhythmus,
                        geteilt=daten.get("geteilt"), gebiet=daten.get("gebiet"))
        # Über den Store statt „lesen, anhängen, schreiben": im Cloud-Betrieb
        # laufen zwei Instanzen, und ein zweiter Anlegevorgang in derselben
        # Sekunde würde das erste Abo sonst spurlos überschreiben.
        speicher.abo_anlegen(abo)
        # Das Pseudonym verkettet dieses Abo mit der Vorschau, aus der es
        # hervorging: beide Schritte laufen angemeldet, tragen also dieselbe
        # Adresse und damit dieselbe Kennung.
        buch.sicher_schreibe("abo_angelegt", abo_id=abo["id"],
                             titel=abo["titel"], satz=abo["satz"],
                             regel=regel, email=email, rhythmus=rhythmus)
        return jsonify(abo=oeffentliches_abo(abo, geprueft)), 201

    @app.post("/abo-person")
    def abo_person_anlegen():
        """„Person beobachten" — der zweite Abo-Typ (Paket C2).

        Bewusst ein EIGENER Endpunkt statt eines Typ-Schalters in `/abo`: die
        Pflichtfelder sind andere (Person statt Regel), und ein Endpunkt, der
        je nach Nutzlast zwei Dinge tut, verliert seine Fehlermeldungen.
        """
        daten = request.get_json(silent=True) or {}
        email = (daten.get("email") or "").strip()
        rhythmus = abo_zustellung.normiere_rhythmus(daten.get("rhythmus"))
        problem = abo_person.pruefe_person_eingaben(daten, email, rhythmus)
        if problem:
            return fehler(problem)
        geprueft = abo_auth.adresse_aus_anfrage(request)
        if geprueft and _normiert(email) != _normiert(geprueft):
            return fehler("Dieses Abo gehört zu einer anderen Adresse als der "
                          "angemeldeten.", 403)
        abo = abo_person.neues_person_abo(daten, email, rhythmus)
        speicher.abo_anlegen(abo)
        buch.sicher_schreibe("person_abo_angelegt", abo_id=abo["id"],
                             titel=abo["titel"], person_id=abo["person_id"],
                             kommunen=abo["kommunen"],
                             ausloeser=abo["ausloeser"], email=email,
                             rhythmus=rhythmus)
        return jsonify(abo=oeffentliches_abo(abo, geprueft)), 201

    def _eigenes(abo_id):
        """(abos, index, geprueft) — oder eine fertige Fehlerantwort.

        Alle Schreibzugriffe von Paket C4 verlangen ein Token: sie verändern
        die Sichtbarkeit fremder Augen bzw. das, was ein Abo meldet."""
        geprueft = abo_auth.adresse_aus_anfrage(request)
        if not geprueft:
            return None, fehler("Dafür ist eine Anmeldung nötig.", 401)
        abos, i = finde(abo_id)
        if i < 0:
            return None, fehler("Dieses Abo gibt es nicht (mehr).", 404)
        if _normiert(abos[i].get("email")) != _normiert(geprueft):
            return None, fehler("Dieses Abo gehört zu einer anderen Adresse als "
                                "der angemeldeten.", 403)
        return (abos, i, geprueft), None

    @app.get("/themen-geteilt")
    def themen_geteilt():
        """Die Themen der Redaktion — alle Abos mit `geteilt: true`.

        Token-pflichtig: geteilt heißt „für die Redaktion sichtbar", nicht
        „öffentlich". Ohne Besitzer-Adresse; die Trefferliste kommt aus dem
        letzten Lauf, nicht aus einer Live-Berechnung (die dauert 40 bis 90
        Sekunden)."""
        if not abo_auth.adresse_aus_anfrage(request):
            return fehler("Dafür ist eine Anmeldung nötig.", 401)
        alle_abos = speicher.lade_abos()
        geteilt = [a for a in alle_abos
                   if abo_teilen.ist_geteilt(a) and not abo_person.ist_person_abo(a)]
        return jsonify(themen=[abo_teilen.geteiltes_abo(a) for a in geteilt])

    @app.post("/abo/<abo_id>/teilen")
    def abo_teilen_umschalten(abo_id):
        treffer, abgelehnt = _eigenes(abo_id)
        if abgelehnt:
            return abgelehnt
        abos, i, _ = treffer
        gesperrt = schreibsperre(abos[i], "Beispiel-Abos lassen sich nicht teilen.")
        if gesperrt:
            return gesperrt
        wert = bool((request.get_json(silent=True) or {}).get("geteilt"))

        def setze(abo):
            abo["geteilt"] = wert
            return abo

        neu_abo = speicher.abo_aendern(abo_id, setze)
        if neu_abo is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        buch.sicher_schreibe("abo_geteilt", abo_id=abo_id, geteilt=wert,
                             titel=abos[i].get("titel"), email=abos[i].get("email"))
        return jsonify(abo=oeffentliches_abo(neu_abo, abos[i].get("email")))

    @app.post("/abo/<abo_id>/gebiet")
    def abo_gebiet_setzen(abo_id):
        treffer, abgelehnt = _eigenes(abo_id)
        if abgelehnt:
            return abgelehnt
        abos, i, _ = treffer
        gesperrt = schreibsperre(abos[i], "Beispiel-Abos haben ein festes Gebiet.")
        if gesperrt:
            return gesperrt
        wert = abo_teilen.normiere_gebiet(
            (request.get_json(silent=True) or {}).get("gebiet"))

        def setze(abo):
            abo["gebiet"] = wert
            return abo

        neu_abo = speicher.abo_aendern(abo_id, setze)
        if neu_abo is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        return jsonify(abo=oeffentliches_abo(neu_abo, abos[i].get("email")))

    @app.post("/abo/<abo_id>/ausloeser")
    def abo_ausloeser_setzen(abo_id):
        """Die zwei Auslöser eines Personen-Abos umstellen.

        Ohne diesen Weg blieb nur „löschen und neu anlegen" — und das kostet
        die Liste des bereits Gemeldeten, jedes alte Dokument käme danach
        erneut als neu.
        """
        treffer, abgelehnt = _eigenes(abo_id)
        if abgelehnt:
            return abgelehnt
        abos, i, _ = treffer
        if not abo_person.ist_person_abo(abos[i]):
            return fehler("Nur beobachtete Personen haben Auslöser.")
        wert = abo_person.normiere_ausloeser(
            (request.get_json(silent=True) or {}).get("ausloeser"))
        if not (wert["dokumente"] or wert["stammdaten"]):
            return fehler("Mindestens ein Auslöser muss an bleiben, sonst "
                          "meldet das Abo nie etwas.")

        def setze(abo):
            abo["ausloeser"] = wert
            return abo

        neu_abo = speicher.abo_aendern(abo_id, setze)
        if neu_abo is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        return jsonify(abo=oeffentliches_abo(neu_abo, abos[i].get("email")))

    @app.post("/abo/<abo_id>/aendern")
    def abo_bearbeiten(abo_id):
        """Ein bestehendes Thema nachträglich ändern: Regel, Satz, Titel,
        Rhythmus.

        Warum EIN Endpunkt für vier Felder und nicht vier kleine wie bei
        `teilen`/`gebiet`: Der Bearbeiten-Bildschirm hat einen Speichern-Knopf.
        Vier Schreibrunden hießen vier Teil-Fehlschläge, die diesem einen Knopf
        niemand erklären kann - und die Frage „ist der neue Satz jetzt drin,
        die Regel aber nicht?" ist genau die, die man nicht haben will.

        Der Satz reist IN der Regel (wie bei `neues_abo`), weil ihn genau dort
        das Nachschärfen von `/entwurf` zurückgibt. Beide Ablagen werden
        gesetzt: das Urteil liest `regel.satz`, die Anzeige `satz`.

        Nicht angefasst wird alles, was den BETRIEB beschreibt - `zustellung`
        (mit der Liste des bereits Gemeldeten), `gebiet`, `geteilt`, `aktiv`,
        `erstellt`, `email`. Löschen und Neuanlegen wäre genau deshalb keine
        Bearbeitung: es verlöre die Dedupe-Liste, und der halbe Altbestand käme
        am nächsten Morgen erneut per Mail.
        """
        treffer, abgelehnt = _eigenes(abo_id)
        if abgelehnt:
            return abgelehnt
        abos, i, geprueft = treffer
        alt = abos[i]
        gesperrt = schreibsperre(
            alt, "Das ist ein Beispiel-Abo. Es lässt sich nicht "
                 "bearbeiten. Übernimm es als eigene Kopie, dann gehört es dir.")
        if gesperrt:
            return gesperrt
        if abo_person.ist_person_abo(alt):
            return fehler("Beobachtete Personen haben keine Regel zum "
                          "Bearbeiten. Umstellen lassen sich dort die Auslöser.")
        if abo_storyalarm.ist_storyalarm_abo(alt) or abo_gremien.ist_gremien_abo(alt):
            return fehler("Dieses Abo hat keine Regel zum Bearbeiten. Seine "
                          "Einstellungen ändert der Abo-Dialog.")

        daten = request.get_json(silent=True) or {}
        # Fehlt ein Feld, bleibt der gespeicherte Wert stehen. Ein Bildschirm,
        # der nur den Titel ändert, soll die Regel nicht mitschicken müssen.
        roh_regel = daten.get("regel")
        # Die eingereichte Regel läuft durch DIESELBE Bändigung wie eine frisch
        # erzeugte (`abo_thema.normalisiere_regel`). Aus `/entwurf` kommt sie
        # bereits gebändigt, der Schritt ist dort also folgenlos — aber ein
        # selbstgebauter Aufruf ist daran nicht gebunden, und was hier
        # ankommt, wandert danach in JEDEN nächtlichen Urteils-Prompt. Der
        # Schritt wirft zugleich unbekannte Schlüssel weg: die Regel verlässt
        # ihn mit genau den Feldern, die der Betrieb liest.
        if isinstance(roh_regel, dict):
            regel = abo_thema.normalisiere_regel(roh_regel)
            roh_satz = roh_regel.get("satz")
        else:
            regel = alt.get("regel")
            roh_satz = None
        problem = pruefe_regel(regel)
        if problem:
            return fehler(problem)
        # Ein leerer Satz ist der einzige wirklich gefährliche Ausgang: dann
        # urteilt der Betrieb gegen nichts. Dann lieber der alte Satz. Der
        # Deckel ist derselbe wie bei der Fortschreibung durch das Modell.
        satz = abo_thema.fortgeschriebener_satz(
            (alt.get("satz") or "").strip(), roh_satz)
        regel = {**regel, "satz": satz}
        titel = (str(daten.get("titel") or "").strip()
                 or regel.get("titel") or satz or "Ohne Titel")[:80]
        rhythmus = abo_zustellung.normiere_rhythmus(
            daten.get("rhythmus") or alt.get("rhythmus"))
        geaendert = not regel_gleich(alt.get("regel"), regel)

        def setze(abo):
            abo["regel"] = regel
            abo["satz"] = satz
            abo["titel"] = titel
            abo["rhythmus"] = rhythmus
            if geaendert:
                # Der gespeicherte Rückblick gehört zur ALTEN Regel und ist bei
                # geteilten Themen auch für Kollegen sichtbar. Auf null gesetzt
                # rechnet ihn der nächste Tageslauf von selbst neu (die
                # Erst-Rückblick-Bedingung in abo_lauf greift bei leerem Feld),
                # auch wenn die sofortige Neuberechnung im Browser abbricht.
                abo["rueckblick"] = None
            return abo

        neu_abo = speicher.abo_aendern(abo_id, setze)
        if neu_abo is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        buch.sicher_schreibe("abo_geaendert", abo_id=abo_id, titel=titel,
                             satz=satz, satz_alt=alt.get("satz"), regel=regel,
                             regel_alt=alt.get("regel"), rhythmus=rhythmus,
                             regel_geaendert=geaendert,
                             email=alt.get("email"))
        return jsonify(abo=oeffentliches_abo(neu_abo, geprueft),
                       regel_geaendert=geaendert)

    @app.post("/abo/<abo_id>/uebernehmen")
    def abo_uebernehmen(abo_id):
        """Ein geteiltes Thema als EIGENSTÄNDIGE Kopie übernehmen.

        Kein Verweis auf das Original: der suggerierte eine Kopplung, die es
        nicht gibt. Wer das Original löscht, lässt die Kopie unberührt."""
        geprueft = abo_auth.adresse_aus_anfrage(request)
        if not geprueft:
            return fehler("Dafür ist eine Anmeldung nötig.", 401)
        abos, i = finde(abo_id)
        if i < 0:
            return fehler("Dieses Thema gibt es nicht (mehr).", 404)
        if not abo_teilen.ist_geteilt(abos[i]):
            return fehler("Dieses Thema ist nicht für die Redaktion freigegeben.",
                          403)
        daten = request.get_json(silent=True) or {}
        email = (daten.get("email") or geprueft).strip()
        if _normiert(email) != _normiert(geprueft):
            return fehler("Die Kopie gehört zu einer anderen Adresse als der "
                          "angemeldeten.", 403)
        rhythmus = abo_zustellung.normiere_rhythmus(daten.get("rhythmus"))
        kopie = abo_teilen.kopie_von(abos[i], email, rhythmus,
                                     gebiet=daten.get("gebiet"),
                                     geteilt=bool(daten.get("geteilt")))
        speicher.abo_anlegen(kopie)
        buch.sicher_schreibe("abo_uebernommen", abo_id=kopie["id"],
                             vorlage_id=abo_id, titel=kopie["titel"],
                             email=email, rhythmus=rhythmus)
        return jsonify(abo=oeffentliches_abo(kopie, geprueft)), 201

    # ----------------------------------------------------------------------
    # Gremien- und Sitzungs-Abos
    # ----------------------------------------------------------------------
    def gremien_staende(abos):
        """{abo_id: Zustand} für die Liste; fail-open (dann `stand: null`)."""
        if not abos:
            return {}
        try:
            return gremien_zustand.lese_viele([a.get("id") for a in abos])
        except Exception as exc:  # noqa: BLE001 - die Liste kommt trotzdem
            print(f"[abo] Gremien-Zustand nicht lesbar: {exc!r}")
            return {}

    def gremien_ausgabe(abo, geprueft, staende=None):
        """Gremien-Abo, wie es den Dienst verlässt: mit schlankem `stand`, die
        Zusatz-Adressen nur für die nachgewiesene Besitzerin."""
        if not abo_gremien.ist_gremien_abo(abo):
            return abo
        abo = dict(abo)
        besitzerin = bool(geprueft) and _normiert(abo.get("email")) == _normiert(geprueft)
        if not besitzerin:
            abo["empfaenger"] = [dict(e, email=maskiere_email(e.get("email")))
                                 for e in abo.get("empfaenger") or []]
        if staende is not None:
            jetzt = datetime.datetime.now(datetime.timezone.utc)
            try:
                abo["stand"] = abo_gremien.schlanker_stand(
                    abo, staende.get(abo.get("id")), jetzt.date(), jetzt)
            except Exception as exc:  # noqa: BLE001 - fail-open
                print(f"[abo] schlanker Zustand für {abo.get('id')} gescheitert: {exc!r}")
                abo["stand"] = None
        return abo

    def gremien_erststand(abo, jetzt):
        """Den stillen Erststand anlegen (create-only, fail-open). Ohne
        ladbare Quelle bleibt `erststand: null`, den holt der Lauf beim ersten
        Sehen still nach; ohne schreibbaren Zustand ebenso."""
        stand = abo_gremien.leerer_stand(abo["id"])
        stand["letzter_lauf"] = jetzt.isoformat(timespec="seconds")
        try:
            sitzungen, vorlagen = gremien_quelle_jetzt().fuer_abo(abo, jetzt.date())
            stand = abo_gremien.erststand(abo["id"], sitzungen, vorlagen, jetzt)
        except Exception as exc:  # noqa: BLE001 - das Abo entsteht trotzdem
            print(f"[abo] Erststand für {abo['id']} ohne Quelle: {exc!r}")
        try:
            gremien_zustand.anlegen(abo["id"], stand)
        except Exception as exc:  # noqa: BLE001
            print(f"[abo] Zustand für {abo['id']} nicht angelegt: {exc!r}")

    def empfaenger_kontingent(besitzer, anzahl):
        """None = erlaubt, sonst die fertige Antwort (429 bzw. 503)."""
        if anzahl <= 0:
            return None
        try:
            meldung = speicher.verbrauche_empfaenger(besitzer, anzahl)
        except Exception as exc:  # noqa: BLE001 - ohne Zähler kein Deckel
            print(f"[abo] Empfänger-Kontingent nicht prüfbar: {exc!r}")
            return fehler("Der Speicher ist gerade nicht erreichbar. Bitte später "
                          "erneut versuchen.", 503)
        return fehler(meldung, 429) if meldung else None

    @app.post("/abo-gremium")
    def abo_gremium_anlegen():
        """Gremien- oder Sitzungs-Abo anlegen. Besitzerin ist die angemeldete
        Adresse; ein `email`-Feld der Nutzlast zählt nicht.

        Ein eigener Endpunkt wie `/abo-person`: andere Pflichtfelder, andere
        Fehlermeldungen. Dieselbe Besitzerin mit demselben Gremium (bzw.
        derselben Sitzung) bekommt 409 mit dem vorhandenen Abo; die Oberfläche
        übernimmt es dann einfach."""
        geprueft = abo_auth.adresse_aus_anfrage(request)
        if not geprueft:
            return fehler("Dafür ist eine Anmeldung nötig.", 401)
        daten = request.get_json(silent=True) or {}
        normiert, problem = abo_gremien.pruefe_eingaben(daten)
        if problem:
            return fehler(problem)
        empfaenger, problem = abo_gremien.pruefe_empfaenger(daten.get("empfaenger"),
                                                            geprueft)
        if problem:
            return fehler(problem)
        jetzt = datetime.datetime.now(datetime.timezone.utc)
        abo = abo_gremien.neues_abo(normiert, geprueft, empfaenger, jetzt)

        def vorhanden(abos):
            return next((a for a in abos if a.get("aktiv", True)
                         and abo_gremien.ist_gremien_abo(a)
                         and abo_gremien.gleiches_abo(a, abo)), None)

        da = vorhanden(speicher.lade_abos())
        if da:
            return jsonify(abo=gremien_ausgabe(oeffentliches_abo(da, geprueft),
                                               geprueft)), 409
        abgelehnt = empfaenger_kontingent(geprueft, len(empfaenger))
        if abgelehnt:
            return abgelehnt

        def mutator(abos):
            # Zweite Prüfung im CAS: zwei Klicks in derselben Sekunde (oder zwei
            # Tabs) sollen nicht zwei Abos ergeben.
            da = vorhanden(abos)
            if da:
                return None, da
            return abos + [abo], None
        da = speicher.aendere_abos(mutator)
        if da:
            return jsonify(abo=gremien_ausgabe(oeffentliches_abo(da, geprueft),
                                               geprueft)), 409
        gremien_erststand(abo, jetzt)
        buch.sicher_schreibe("gremien_abo_angelegt", abo_id=abo["id"], typ=abo["typ"],
                             titel=abo["titel"], gremium=abo["gremium"],
                             sitzung=abo["sitzung"], takt=abo["takt"],
                             ausloeser=abo["ausloeser"],
                             zusatz_empfaenger=len(empfaenger), email=geprueft)
        return jsonify(abo=gremien_ausgabe(oeffentliches_abo(abo, geprueft),
                                           geprueft)), 201

    def eigenes_gremien_abo(abo_id):
        treffer, abgelehnt = _eigenes(abo_id)
        if abgelehnt:
            return None, abgelehnt
        abos, i, geprueft = treffer
        if not abo_gremien.ist_gremien_abo(abos[i]):
            return None, fehler("Das ist kein Gremien- oder Sitzungs-Abo.")
        return (abos[i], geprueft), None

    @app.post("/abo/<abo_id>/gremium")
    def abo_gremium_aendern(abo_id):
        """Takt, Auslöser und Zusatz-Empfänger ändern. `empfaenger` ist die
        Vollliste der gewünschten Zusatz-Adressen; bestehende behalten `seit`
        und `status`, eine abgemeldete bleibt abgemeldet (Antwort `gesperrt`)."""
        treffer, abgelehnt = eigenes_gremien_abo(abo_id)
        if abgelehnt:
            return abgelehnt
        alt, geprueft = treffer
        daten = request.get_json(silent=True) or {}
        takt = daten.get("takt")
        if takt is not None and takt not in abo_gremien.TAKTE:
            return fehler("Diesen Takt gibt es nicht. Möglich sind sofort, täglich "
                          "oder alle 1 bis 4 Wochen.")
        ausloeser = None
        if "ausloeser" in daten and not isinstance(daten.get("ausloeser"), dict):
            return fehler(abo_gremien.AUSLOESER_FORM_FEHLER)
        if "ausloeser" in daten:
            ausloeser = abo_gremien._normiere_ausloeser(
                {**(alt.get("ausloeser") or {}), **(daten.get("ausloeser") or {})},
                alt.get("typ"))
            if not any(ausloeser.values()):
                return fehler("Mindestens ein Auslöser muss an bleiben, sonst meldet "
                              "das Abo nie etwas.")
        wunsch = None
        if "empfaenger" in daten:
            wunsch, problem = abo_gremien.pruefe_empfaenger(daten.get("empfaenger"),
                                                            alt.get("email"))
            if problem:
                return fehler(problem)
            bekannt = {_normiert(e.get("email")) for e in alt.get("empfaenger") or []}
            abgelehnt = empfaenger_kontingent(
                geprueft, len([a for a in wunsch if a not in bekannt]))
            if abgelehnt:
                return abgelehnt
        jetzt = datetime.datetime.now(datetime.timezone.utc)
        ergebnis = {"gesperrt": []}

        def setze(abo):
            if takt is not None:
                abo["takt"] = takt
            if ausloeser is not None:
                abo["ausloeser"] = ausloeser
            if wunsch is not None:
                liste, _neue, gesperrt = abo_gremien.empfaenger_zusammenfuehren(
                    abo.get("empfaenger"), wunsch, jetzt)
                abo["empfaenger"] = liste
                ergebnis["gesperrt"] = gesperrt
            return abo

        neu_abo = speicher.abo_aendern(abo_id, setze)
        if neu_abo is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        buch.sicher_schreibe("gremien_abo_geaendert", abo_id=abo_id,
                             takt=neu_abo.get("takt"),
                             ausloeser=neu_abo.get("ausloeser"),
                             zusatz_empfaenger=len(neu_abo.get("empfaenger") or []),
                             email=alt.get("email"))
        staende = gremien_staende([neu_abo])
        return jsonify(abo=gremien_ausgabe(oeffentliches_abo(neu_abo, geprueft),
                                           geprueft, staende),
                       gesperrt=ergebnis["gesperrt"])

    @app.post("/abo/<abo_id>/quittieren")
    def abo_gremium_quittieren(abo_id):
        """Die Besitzerin hat gesehen, dass sich eine Zusatz-Adresse abgemeldet
        hat. Die Adresse bleibt gesperrt, nur der Hinweis verschwindet."""
        treffer, abgelehnt = eigenes_gremien_abo(abo_id)
        if abgelehnt:
            return abgelehnt
        _alt, geprueft = treffer
        email = (request.get_json(silent=True) or {}).get("email")
        ergebnis = {"ok": False}

        def setze(abo):
            ergebnis["ok"] = abo_gremien.quittieren(abo, email)
            return abo

        neu_abo = speicher.abo_aendern(abo_id, setze)
        if neu_abo is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        if not ergebnis["ok"]:
            return fehler("Diese Adresse hat sich von diesem Abo nicht abgemeldet.")
        return jsonify(abo=gremien_ausgabe(oeffentliches_abo(neu_abo, geprueft),
                                           geprueft, gremien_staende([neu_abo])))

    # ----------------------------------------------------------------------
    # Storyalarm-Abo (docs/storyalarm.md § Abo)
    # ----------------------------------------------------------------------
    def nur_storyalarm(abo_ids) -> bool:
        """Trägt ein Abmeldelink nur Storyalarm-Abos? Dann fragt die Seite
        nach dem Storyalarm statt nach „den Abos dieser Mail"."""
        ids = set(abo_ids or ())
        treffer = [a for a in speicher.lade_abos() if a.get("id") in ids]
        return bool(treffer) and all(abo_storyalarm.ist_storyalarm_abo(a) for a in treffer)

    @app.post("/abo-storyalarm")
    def abo_storyalarm_anlegen():
        """Den Storyalarm abonnieren. Besitzerin ist die angemeldete Adresse.

        Ein Abo je Adresse: ein laufendes kommt als 409 zurück (die Oberfläche
        übernimmt es); ein pausiertes (abbestellt über den Mail-Link oder
        „Abo beenden") wird mit den neuen Einstellungen wieder aktiv und
        behält die Liste des Gelieferten. Neu angelegt hieße, jeden schon
        gemailten Fund erneut zu schicken."""
        geprueft = abo_auth.adresse_aus_anfrage(request)
        if not geprueft:
            return fehler("Dafür ist eine Anmeldung nötig.", 401)
        normiert, problem = abo_storyalarm.pruefe_eingaben(request.get_json(silent=True))
        if problem:
            return fehler(problem)
        jetzt = datetime.datetime.now(datetime.timezone.utc)
        neu = abo_storyalarm.neues_abo(normiert, geprueft, jetzt)
        ergebnis = {}

        def mutator(abos):
            for i, a in enumerate(abos):
                if (abo_storyalarm.ist_storyalarm_abo(a)
                        and _normiert(a.get("email")) == _normiert(geprueft)):
                    if a.get("aktiv", True):
                        ergebnis.update(status=409, abo=a)
                        return None, None
                    wieder = abo_storyalarm.mit_starttag(
                        a, {**a, **normiert, "aktiv": True}, jetzt)
                    ergebnis.update(status=200, abo=wieder)
                    return abos[:i] + [wieder] + abos[i + 1:], None
            ergebnis.update(status=201, abo=neu)
            return abos + [neu], None

        speicher.aendere_abos(mutator)
        abo = ergebnis["abo"]
        if ergebnis["status"] != 409:
            buch.sicher_schreibe("storyalarm_abo_angelegt", abo_id=abo["id"],
                                 gebiete=abo["gebiete"], kategorien=abo["kategorien"],
                                 nur_stark=abo["nur_stark"], takt=abo["takt"],
                                 wieder=ergebnis["status"] == 200, email=geprueft)
        return (jsonify(abo=storyalarm_ausgabe(oeffentliches_abo(abo, geprueft))),
                ergebnis["status"])

    @app.post("/abo/<abo_id>/storyalarm")
    def abo_storyalarm_aendern(abo_id):
        """Teiländerung: `gebiete`, `kategorien`, `nur_stark`, `takt`, dazu
        `aktiv` für „Abo beenden" und sein Rückgängig. Was fehlt, bleibt."""
        treffer, abgelehnt = _eigenes(abo_id)
        if abgelehnt:
            return abgelehnt
        abos, i, geprueft = treffer
        if not abo_storyalarm.ist_storyalarm_abo(abos[i]):
            return fehler("Das ist kein Storyalarm-Abo.")
        daten = request.get_json(silent=True)
        daten = daten if isinstance(daten, dict) else {}
        normiert, problem = abo_storyalarm.pruefe_eingaben(daten, teil=True)
        if problem:
            return fehler(problem)
        if "aktiv" in daten:
            if not isinstance(daten["aktiv"], bool):
                return fehler("Das Abo ist entweder aktiv oder beendet.")
            normiert["aktiv"] = daten["aktiv"]

        jetzt = datetime.datetime.now(datetime.timezone.utc)

        def setze(abo):
            return abo_storyalarm.mit_starttag(abo, {**abo, **normiert}, jetzt)

        neu_abo = speicher.abo_aendern(abo_id, setze)
        if neu_abo is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        buch.sicher_schreibe("storyalarm_abo_geaendert", abo_id=abo_id,
                             felder=sorted(normiert), gebiete=neu_abo.get("gebiete"),
                             kategorien=neu_abo.get("kategorien"),
                             nur_stark=neu_abo.get("nur_stark"), takt=neu_abo.get("takt"),
                             aktiv=neu_abo.get("aktiv", True), email=abos[i].get("email"))
        return jsonify(abo=storyalarm_ausgabe(oeffentliches_abo(neu_abo, geprueft)))

    @app.delete("/abo/<abo_id>")
    def abo_loeschen(abo_id):
        abos, i = finde(abo_id)
        if i < 0:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        gesperrt = schreibsperre(
            abos[i], "Das ist ein Beispiel-Abo. Es lässt sich nicht "
                     "löschen. Für eigene Themen legen Sie sich bitte ein "
                     "eigenes Abo an.")
        if gesperrt:
            return gesperrt
        # Gremien-, Sitzungs- und Storyalarm-Abos nur mit Anmeldung: ihre Id
        # steht lesbar im Abmeldelink der Mail (v2-Token) und ist damit kein
        # Geheimnis mehr.
        if ((abo_gremien.ist_gremien_abo(abos[i])
             or abo_storyalarm.ist_storyalarm_abo(abos[i]))
                and not abo_auth.adresse_aus_anfrage(request)):
            return fehler("Zum Löschen bitte anmelden.", 401)
        fremd = fremdes_abo(abos[i])
        if fremd:
            return fremd
        # Zweite Prüfung im Store: zwischen Lesen und Löschen kann eine andere
        # Instanz dasselbe Abo entfernt haben.
        if not speicher.abo_loeschen(abo_id):
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        if abo_gremien.ist_gremien_abo(abos[i]):
            # Fail-open: ein verwaister Zustand stört niemanden (kein Abo liest
            # ihn mehr), ein 500 nach erfolgreichem Löschen schon.
            gremien_zustand.loesche(abo_id)
        buch.sicher_schreibe("abo_geloescht", abo_id=abo_id,
                             titel=abos[i].get("titel"),
                             email=abos[i].get("email"))
        return jsonify(ok=True)

    @app.post("/abo/<abo_id>/rueckblick")
    def abo_rueckblick(abo_id):
        abos, i = finde(abo_id)
        if i < 0:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        gesperrt = schreibsperre(
            abos[i], "Das ist ein Beispiel-Abo. Sein Rückblick ist "
                     "fest hinterlegt und wird nicht neu berechnet. Für eigene "
                     "Themen legen Sie sich bitte ein eigenes Abo an.")
        if gesperrt:
            return gesperrt
        # Ein Rückblick kostet Modellgeld und schreibt ans Abo. Bis hierher war
        # er nur durch die Abo-Id geschützt (Alt-Weg, s. `fremdes_abo`); wer ein
        # Token vorlegt, muss der Besitzer sein.
        fremd = fremdes_abo(abos[i])
        if fremd:
            return fremd
        if abo_gremien.ist_gremien_abo(abos[i]):
            return fehler("Gremien- und Sitzungs-Abos haben keinen Rückblick.")
        if abo_storyalarm.ist_storyalarm_abo(abos[i]):
            return fehler("Der Storyalarm hat keinen Rückblick. Alle Funde stehen im "
                          "Reiter Storyalarm.")
        abgelehnt = kontingent()
        if abgelehnt:
            return abgelehnt
        start = time.monotonic()
        try:
            ergebnis = durchlauf(abos[i]["regel"], alle(),
                                 deckel=RUECKBLICK_DECKEL, tage=RUECKBLICK_TAGE)
        except Exception as exc:  # noqa: BLE001
            return fehler(f"Der Rückblick ist gescheitert: {exc}", 502)
        rueckblick = {
            "status": "fertig",
            "tage": RUECKBLICK_TAGE,
            "kandidaten": ergebnis["kandidaten"],
            "geprueft": ergebnis["geprueft"],
            "treffer": ergebnis["treffer"],
            "dauer_ms": int((time.monotonic() - start) * 1000),
            "stand": datetime.datetime.now(datetime.timezone.utc).isoformat(
                timespec="seconds"),
        }
        # Frisch lesen und nur dieses Abo ersetzen: ein Rückblick dauert
        # Minuten, in denen nebenan ein Abo angelegt oder gelöscht worden sein
        # kann (der Store macht daraus ein Read-Modify-Write mit Precondition).
        def setze(abo):
            # Die Liste wird ersetzt (neue Rechnung), aber ein Dokument, das
            # schon drinstand, behält seinen Inhaltsauszug: den schreibt nur der
            # Zustell-Lauf, je Dokument einmal (abo_treffer.zusammengefuehrt).
            bisher = {t.get("id"): t for t in
                      ((abo.get("rueckblick") or {}).get("treffer") or [])}
            rueckblick["treffer"] = [
                abo_treffer.zusammengefuehrt(bisher[t.get("id")], t)
                if t.get("id") in bisher else t for t in ergebnis["treffer"]]
            abo["rueckblick"] = rueckblick
            return abo

        if speicher.abo_aendern(abo_id, setze) is None:
            return fehler("Das Abo wurde während des Rückblicks gelöscht.", 404)
        buch.sicher_schreibe(
            "rueckblick", abo_id=abo_id, titel=abos[i].get("titel"),
            satz=abos[i].get("satz"), email=abos[i].get("email"),
            regel=abos[i].get("regel"), treffer=rueckblick["treffer"],
            kandidaten=rueckblick["kandidaten"],
            geprueft=rueckblick["geprueft"], tage=RUECKBLICK_TAGE,
            dauer_ms=rueckblick["dauer_ms"])
        return jsonify(rueckblick=rueckblick)

    @app.post("/abo/<abo_id>/testmail")
    def abo_testmail(abo_id):
        abos, i = finde(abo_id)
        if i < 0:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        abo = abos[i]
        gesperrt = schreibsperre(
            abo, "Das ist ein Beispiel-Abo. Dazu geht keine Testmail "
                 "raus, die hinterlegte Adresse gehört jemand anderem. Für "
                 "eigene Themen legen Sie sich bitte ein eigenes Abo an.")
        if gesperrt:
            return gesperrt
        if abo_gremien.ist_gremien_abo(abo):
            return fehler("Für Gremien- und Sitzungs-Abos gibt es keine Testmail.")
        if abo_storyalarm.ist_storyalarm_abo(abo):
            return fehler("Für den Storyalarm gibt es keine Testmail.")
        modul = _mail_modul()
        if modul is None:
            return fehler("Der Mailversand (abo_mail.py) ist noch nicht "
                          "verfügbar. Solange geht keine Testmail raus.", 503)
        treffer = (abo.get("rueckblick") or {}).get("treffer")
        if not treffer:
            try:
                treffer = durchlauf(abo["regel"], alle(),
                                    deckel=VORSCHAU_DECKEL)["treffer"]
            except Exception as exc:  # noqa: BLE001
                return fehler(f"Keine Treffer ermittelbar: {exc}", 502)
        if not treffer:
            return fehler("Zu diesem Abo findet sich gerade kein Dokument, "
                          "deshalb geht keine Testmail raus.", 409)
        nachrichten = _nachrichten(abo, treffer)
        try:
            ok, meldung = _versende(modul, abo, nachrichten)
        except ValueError as exc:
            return fehler(f"Der Mailversand passt nicht zum Prototyp: {exc}", 501)
        except Exception as exc:  # noqa: BLE001
            return fehler(f"Der Versand ist gescheitert: {exc}", 502)
        if not ok:
            return fehler(meldung, 502)
        # Maskiert: die Antwort landet in einem alert() und in jedem Log-Eintrag
        # dazwischen. Wer die Testmail auslöst, kennt die Adresse ohnehin.
        return jsonify(ok=True, empfaenger=maskiere_email(abo.get("email")),
                       dokumente=len(nachrichten))

    def abbestellen_v2(token):
        """Abmeldelink der Gremien-Sammelmail: nur DIESE Adresse aus den Abos
        dieser Mail. Die Besitzerin pausiert ihre Abos (`aktiv: false`), eine
        Zusatz-Adresse wird `abgemeldet` (die Besitzerin sieht es in der
        Übersicht). EIN Schreibvorgang über alle Abos des Links."""
        ids, email = set(token["abo_ids"]), token["email"]
        jetzt = datetime.datetime.now(datetime.timezone.utc)

        def mutator(abos):
            rollen = []
            neu = []
            for a in abos:
                if a.get("id") in ids and abo_gremien.ist_gremien_abo(a):
                    a = json.loads(json.dumps(a))
                    rolle = abo_gremien.abmelden(a, email, jetzt)
                    if rolle:
                        rollen.append(rolle)
                elif (a.get("id") in ids and abo_storyalarm.ist_storyalarm_abo(a)
                      and _normiert(a.get("email")) == _normiert(email)):
                    # Der Storyalarm hat keine Zusatz-Adressen: abbestellen
                    # heißt pausieren, damit ein späteres Wieder-Abonnieren
                    # die Liste des Gelieferten behält.
                    a = dict(a, aktiv=False)
                    rollen.append("storyalarm")
                neu.append(a)
            return (neu if rollen else None), rollen

        rollen = speicher.aendere_abos(mutator)
        if not rollen:
            return fehler("Zu diesem Link gibt es kein Abo (mehr).", 404)
        if set(rollen) == {"storyalarm"}:
            return Response(f"<p>{STORYALARM_ABBESTELLT}</p>",
                            mimetype="text/html; charset=utf-8")
        text = ("Die Abos sind pausiert. Es kommen keine Mails mehr dazu. "
                "Im Ratsmonitor lassen sie sich unter Abos wieder einschalten."
                if "besitzerin" in rollen else
                "Diese Adresse ist abgemeldet. Aus diesen Abos kommen keine Mails "
                "mehr an sie. Alle anderen Empfänger bekommen sie weiter.")
        return Response(f"<p>{text}</p>", mimetype="text/html; charset=utf-8")

    def abbestell_token():
        """(roh, token, absage). `t` ist der Parameter der echten Mail;
        `token` bleibt als Schreibweise zulässig, damit ein von Hand gebauter
        Link nicht am Namen scheitert. Beim POST kommt er aus dem Formular."""
        modul = _mail_modul()
        if modul is None:
            return None, None, fehler("Der Mailversand (abo_mail.py) ist nicht verfügbar.", 503)
        roh = (request.form.get("t") or request.args.get("t")
               or request.args.get("token") or "")
        pruefe = getattr(modul, "pruefe_abbestell_token", None)
        if callable(pruefe):
            token = pruefe(roh)
        else:
            alt_id = modul.verify_unsubscribe_token(roh)
            token = {"v": 1, "abo_id": alt_id} if alt_id else None
        if not token:
            return roh, None, fehler("Dieser Abbestell-Link ist ungültig.", 400)
        return roh, token, None

    @app.get("/abbestellen")
    def abbestellen_rueckfrage():
        """Der Link aus der Mail fragt nur nach und ändert NICHTS.

        Link-Scanner (Microsoft Safe Links, Virenprüfer) rufen jeden Link einer
        Mail vorab per GET ab. Meldete schon dieser Aufruf ab, wären Abos und
        Zusatz-Adressen still ausgetragen, ohne dass jemand geklickt hat.
        Abgemeldet wird erst mit dem Knopf (POST)."""
        roh, token, absage = abbestell_token()
        if absage:
            return absage
        frage = ("Diese Adresse von den Abos dieser Mail abmelden?"
                 if token.get("v") == 2 else "Dieses Thema abbestellen?")
        if token.get("v") == 2 and nur_storyalarm(token["abo_ids"]):
            frage = "Den Storyalarm für diese Adresse abbestellen?"
        return Response(
            ABBESTELL_SEITE.format(
                frage=html.escape(frage),
                t=html.escape(roh, quote=True)),
            mimetype="text/html; charset=utf-8")

    @app.post("/abbestellen")
    def abbestellen():
        """Die eigentliche Abmeldung nach dem Klick auf der Rückfrage. Setzt
        das Abo auf inaktiv, statt es zu löschen: man soll sehen, dass die
        Abbestellung angekommen ist."""
        _roh, token, absage = abbestell_token()
        if absage:
            return absage
        if token.get("v") == 2:
            return abbestellen_v2(token)
        abo_id = token["abo_id"]

        def aus(abo):
            abo["aktiv"] = False
            return abo

        if speicher.abo_aendern(abo_id, aus) is None:
            return fehler("Dieses Abo gibt es nicht (mehr).", 404)
        return Response(
            "<p>Das Thema ist abbestellt. Es kommen keine Mails mehr dazu.</p>",
            mimetype="text/html; charset=utf-8")

    @app.after_request
    def cors(resp):
        """Freigabe für die Next.js-Seite, die den Dienst direkt aus dem
        Browser aufruft.

        Nur für Origins aus `CORS_ORIGINS` und mit `Vary: Origin`, damit ein
        Proxy die Freigabe nicht an eine fremde Herkunft weiterreicht. Die
        Preflight-Antwort (OPTIONS) bedient Flask selbst; ihr fehlen ohne
        diesen Hook nur die Header. Kein `Allow-Credentials`: der Prototyp
        kennt keine Sitzung, und mit Credentials wäre die Allowlist die
        einzige Hürde vor fremden Schreibzugriffen.
        """
        herkunft = request.headers.get("Origin")
        if herkunft and herkunft in CORS_ORIGINS:
            resp.headers["Access-Control-Allow-Origin"] = herkunft
            resp.headers["Access-Control-Allow-Methods"] = \
                "GET, POST, DELETE, OPTIONS"
            # `Authorization` ist Pflicht, seit der Browser das Abo-Token
            # mitschickt (Paket C3). Ohne den Header hier scheitert schon der
            # Preflight — und zwar für JEDEN token-authentifizierten Aufruf,
            # sichtbar nur als „Dienst nicht erreichbar".
            resp.headers["Access-Control-Allow-Headers"] = \
                "Content-Type, Authorization"
            resp.headers["Access-Control-Max-Age"] = "600"
        resp.headers.add("Vary", "Origin")
        return resp

    @app.errorhandler(Exception)
    def alles_andere(exc):
        return jsonify(fehler=f"Unerwarteter Fehler: {exc}"), 500

    return app


# Rückfrage vor dem Abmelden (GET /abbestellen). Bewusst ohne JavaScript:
# ein Formular mit einem Knopf, sonst nichts.
ABBESTELL_SEITE = """<!doctype html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Abmelden · Ratsmonitor</title>
<style>
body {{ font: 16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
  background: #F2F2F2; color: #0E1116; margin: 0; padding: 12vh 16px; }}
main {{ max-width: 460px; margin: 0 auto; background: #fff; border: 1px solid #DEDEDE;
  border-radius: 15px; padding: 26px 28px; }}
h1 {{ font-size: 19px; margin: 0 0 8px; }}
p {{ margin: 0 0 18px; color: #3A3F49; }}
button {{ font: inherit; font-weight: 600; background: #12343B; color: #fff; border: 0;
  border-radius: 9px; padding: 10px 18px; cursor: pointer; }}
</style></head><body><main>
<h1>{frage}</h1>
<p>Ein Klick genügt. Danach kommen an diese Adresse keine Mails mehr aus diesen Abos.</p>
<form method="post" action="abbestellen">
<input type="hidden" name="t" value="{t}">
<button type="submit">Abmelden</button>
</form>
</main></body></html>
"""

# --------------------------------------------------------------------------
# Oberfläche (eine Seite, eigenes CSS, kein CDN - der Prototyp läuft offline)
# --------------------------------------------------------------------------

OBERFLAECHE = """<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Themen-Abo (Prototyp)</title>
<style>
  :root { --rand:#d9dee5; --grau:#5b6672; --blau:#1f5fa9; --bg:#f6f7f9; }
  * { box-sizing:border-box; }
  body { margin:0; padding:24px; background:var(--bg); color:#1a1f26;
         font:16px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
  main { max-width:900px; margin:0 auto; }
  h1 { font-size:22px; margin:0 0 4px; }
  .unter { color:var(--grau); margin:0 0 24px; font-size:14px; }
  section { background:#fff; border:1px solid var(--rand); border-radius:10px;
            padding:18px; margin-bottom:18px; }
  h2 { font-size:15px; text-transform:uppercase; letter-spacing:.04em;
       color:var(--grau); margin:0 0 12px; }
  label { display:block; font-size:13px; color:var(--grau); margin-bottom:4px; }
  input, select, textarea { width:100%; padding:10px; font:inherit;
      border:1px solid var(--rand); border-radius:6px; background:#fff; }
  textarea { min-height:64px; resize:vertical; }
  button { padding:10px 16px; font:inherit; font-weight:600; color:#fff;
           background:var(--blau); border:0; border-radius:6px; cursor:pointer; }
  button:disabled { background:#9aa6b3; cursor:not-allowed; }
  button.leise { background:#fff; color:var(--blau); border:1px solid var(--rand);
                 font-weight:500; padding:6px 12px; font-size:14px; }
  button.warn { background:#fff; color:#a3282d; border:1px solid var(--rand);
                font-weight:500; padding:6px 12px; font-size:14px; }
  .reihe { display:flex; gap:10px; align-items:flex-end; flex-wrap:wrap; }
  .reihe > div { flex:1; min-width:180px; }
  .chip { display:inline-block; background:#eef3fa; color:#1c4b85;
          border-radius:999px; padding:3px 10px; margin:0 6px 6px 0; font-size:13px; }
  .chip.aus { background:#fbecec; color:#a3282d; }
  .chip.ort { background:#edf6ee; color:#245c30; }
  .treffer { border-top:1px solid var(--rand); padding:12px 0; }
  .treffer:first-child { border-top:0; }
  .treffer h3 { font-size:16px; margin:0 0 4px; }
  .meta { font-size:13px; color:var(--grau); margin-bottom:6px; }
  .zitat { border-left:3px solid var(--rand); padding-left:10px; color:#3d4650;
           font-size:14px; margin:6px 0; }
  a { color:var(--blau); }
  .hinweisbox { background:#fffbe8; border:1px solid #efe0a8; border-radius:6px;
                padding:10px; font-size:14px; margin-bottom:12px; }
  #fehler { display:none; background:#fbecec; border:1px solid #e3b9bb;
            color:#8f2226; border-radius:6px; padding:12px; margin-bottom:18px; }
  #laden { display:none; align-items:center; gap:10px; color:var(--grau);
           font-size:14px; margin-bottom:18px; }
  .spinner { width:16px; height:16px; border:2px solid var(--rand);
             border-top-color:var(--blau); border-radius:50%;
             animation:dreh .8s linear infinite; }
  @keyframes dreh { to { transform:rotate(360deg); } }
  .leer { color:var(--grau); font-size:14px; }
  .abo { border-top:1px solid var(--rand); padding:12px 0; }
  .abo:first-child { border-top:0; }
  .verborgen { display:none; }
</style>
</head>
<body>
<main>
  <h1>Themen-Abo, Prototyp</h1>
  <p class="unter">Thema in einem Satz beschreiben, an echten Dokumenten prüfen,
     nachschärfen, abonnieren. Die Prüfläufe dauern 10 bis 40 Sekunden.</p>

  <div id="fehler"></div>
  <div id="laden"><span class="spinner"></span><span id="ladetext">Bitte warten</span></div>

  <section>
    <h2>1. Thema beschreiben</h2>
    <label for="satz">Worüber möchten Sie auf dem Laufenden bleiben?</label>
    <textarea id="satz" placeholder="Beispiel: Was wird aus dem Freibad in Fürstenau?"></textarea>
    <p style="margin:12px 0 0"><button id="senden">Thema prüfen</button></p>
  </section>

  <section id="regelbox" class="verborgen">
    <h2>2. Daraus gebauter Filter</h2>
    <div id="regel"></div>
    <div style="margin-top:16px">
      <label for="hinweis">Etwas anpassen? Sagen Sie, was fehlt oder stört.</label>
      <div class="reihe">
        <div><input id="hinweis" placeholder="Beispiel: auch die Samtgemeinde, keine Kita-Vorlagen"></div>
        <button id="verfeinern" class="leise">Anpassen</button>
      </div>
    </div>
  </section>

  <section id="vorschaubox" class="verborgen">
    <h2>3. Was das Abo gefunden hätte</h2>
    <div id="vorschauinfo" class="unter" style="margin:0 0 12px"></div>
    <div id="vorschau"></div>
  </section>

  <section id="abobox" class="verborgen">
    <h2>4. Abonnieren</h2>
    <div class="reihe">
      <div>
        <label for="email">E-Mail-Adresse</label>
        <input id="email" type="email" placeholder="redaktion@redaktion.example">
      </div>
      <div>
        <label for="rhythmus">Wie oft?</label>
        <select id="rhythmus">
          <option value="taeglich" selected>einmal täglich</option>
          <option value="woechentlich">einmal wöchentlich</option>
        </select>
      </div>
      <button id="abonnieren">Abo anlegen</button>
    </div>
  </section>

  <section>
    <h2>Meine Abos</h2>
    <div id="abos"><p class="leer">Noch kein Abo angelegt.</p></div>
  </section>
</main>

<script>
var entwurf = null;

function el(id) { return document.getElementById(id); }

function zeigeFehler(text) {
  var box = el("fehler");
  if (!text) { box.style.display = "none"; box.textContent = ""; return; }
  box.textContent = text;
  box.style.display = "block";
}

function laden(text) {
  var box = el("laden");
  if (!text) { box.style.display = "none"; return; }
  el("ladetext").textContent = text;
  box.style.display = "flex";
}

function sperre(an) {
  ["senden", "verfeinern", "abonnieren"].forEach(function (id) {
    var b = el(id); if (b) { b.disabled = an; }
  });
}

async function ruf(pfad, methode, koerper, ladetext) {
  zeigeFehler("");
  laden(ladetext);
  sperre(true);
  try {
    var opt = { method: methode, headers: { "Content-Type": "application/json" } };
    if (koerper) { opt.body = JSON.stringify(koerper); }
    var antwort = await fetch(pfad, opt);
    var daten = null;
    try { daten = await antwort.json(); } catch (e) { daten = null; }
    if (!antwort.ok) {
      throw new Error((daten && daten.fehler) || ("Fehler " + antwort.status));
    }
    return daten;
  } catch (e) {
    zeigeFehler(e.message || String(e));
    return null;
  } finally {
    laden("");
    sperre(false);
  }
}

function chips(werte, klasse) {
  return (werte || []).map(function (w) {
    return '<span class="chip ' + (klasse || "") + '">' + esc(w) + "</span>";
  }).join(" ");
}

function esc(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function zeigeRegel(regel) {
  entwurf = regel;
  var teile = ['<p style="margin:0 0 10px"><strong>' + esc(regel.titel || "") + "</strong></p>"];
  (regel.any_of || []).forEach(function (gruppe, i) {
    teile.push('<p style="margin:0 0 6px"><span class="unter">Suchbegriffe ' +
      (i === 0 ? "(Thema)" : "(Eingrenzung)") + ":</span><br>" + chips(gruppe) + "</p>");
  });
  if ((regel.orte || []).length) {
    teile.push('<p style="margin:0 0 6px"><span class="unter">Orte im Text:</span><br>' +
      chips(regel.orte, "ort") + "</p>");
  }
  if ((regel.slugs || []).length) {
    teile.push('<p style="margin:0 0 6px"><span class="unter">Portale:</span><br>' +
      chips(regel.slugs) + "</p>");
  }
  if ((regel["not"] || []).length) {
    teile.push('<p style="margin:0 0 6px"><span class="unter">Ausgeschlossen:</span><br>' +
      chips(regel["not"], "aus") + "</p>");
  }
  if (regel.begruendung) {
    teile.push('<p class="unter" style="margin:10px 0 0">' + esc(regel.begruendung) + "</p>");
  }
  if (regel.rueckfrage) {
    teile.push('<div class="hinweisbox" style="margin-top:12px">Rückfrage: ' +
      esc(regel.rueckfrage) + "</div>");
  }
  el("regel").innerHTML = teile.join("");
  el("regelbox").classList.remove("verborgen");
}

function trefferHtml(t) {
  var meta = [t.kommune, t.datum, t.doktyp, t.gremium].filter(Boolean).map(esc).join(" &middot; ");
  var teile = ['<div class="treffer">',
    "<h3>" + esc(t.betreff || "Ohne Betreff") + "</h3>",
    '<div class="meta">' + meta + "</div>"];
  if (t.begruendung) { teile.push("<div>" + esc(t.begruendung) + "</div>"); }
  if (t.fundstelle) { teile.push('<div class="zitat">' + esc(t.fundstelle) + "</div>"); }
  if (t.pdf_view_url) {
    teile.push('<a href="' + esc(t.pdf_view_url) + '" target="_blank" rel="noopener">Dokument öffnen</a>');
  }
  teile.push("</div>");
  return teile.join("");
}

function zeigeVorschau(daten) {
  var box = el("vorschau");
  var liste = daten.vorschau || [];
  el("vorschauinfo").innerHTML =
    esc(daten.kandidaten) + " Dokumente kamen in die engere Wahl, " +
    esc(daten.geprueft) + " davon wurden einzeln geprüft, " +
    esc(liste.length) + " passen. Dauer: " + Math.round((daten.dauer_ms || 0) / 1000) + " Sekunden." +
    (daten.kandidaten > 400 ? " Das Thema ist sehr weit gefasst, eine Eingrenzung lohnt sich." : "");
  var daneben = daten.knapp_daneben || [];
  if (liste.length) {
    box.innerHTML = liste.map(trefferHtml).join("");
  } else if (daneben.length) {
    // Eine leere Vorschau ohne Erklärung ist nicht deutbar: fehlt das Thema im
    // Bestand, oder greift die Formulierung daneben? Die knappsten Ablehnungen
    // beantworten genau das.
    box.innerHTML = '<p class="leer">Kein Dokument passt genau. Diese kamen am ' +
      'ehesten in Frage, wurden aber abgelehnt. Wenn eines davon gemeint war, ' +
      'formulieren Sie das Thema entsprechend nach.</p>' +
      daneben.map(trefferHtml).join("");
  } else {
    box.innerHTML = '<p class="leer">Keine passenden Dokumente. Beschreiben Sie ' +
      'das Thema anders oder grenzen Sie es weniger ein.</p>';
  }
  el("vorschaubox").classList.remove("verborgen");
  el("abobox").classList.remove("verborgen");
}

async function pruefen(mitHinweis) {
  var satz = el("satz").value.trim();
  if (!satz) { zeigeFehler("Bitte zuerst ein Thema beschreiben."); return; }
  var koerper = { satz: satz };
  if (mitHinweis) {
    koerper.entwurf = entwurf;
    koerper.hinweis = el("hinweis").value.trim();
  }
  var daten = await ruf("/entwurf", "POST", koerper,
    mitHinweis ? "Filter wird angepasst und erneut geprüft" : "Filter wird gebaut und an echten Dokumenten geprüft");
  if (!daten) { return; }
  zeigeRegel(daten.regel);
  zeigeVorschau(daten);
}

function aboHtml(a) {
  var rb = a.rueckblick;
  var teile = ['<div class="abo" data-abo="' + esc(a.id) + '">',
    "<h3 style=\\"margin:0 0 4px;font-size:16px\\">" + esc(a.titel) + "</h3>",
    '<div class="meta">' + esc(a.email) + " &middot; " + esc(a.rhythmus) +
    " &middot; angelegt " + esc((a.erstellt || "").slice(0, 10)) +
    (a.aktiv === false ? " &middot; abbestellt" : "") + "</div>"];
  if (rb) {
    teile.push('<div class="unter" style="margin:6px 0">Rückblick über ' + esc(rb.tage) +
      " Tage: " + esc(rb.geprueft) + " Dokumente geprüft, " +
      esc((rb.treffer || []).length) + " Treffer.</div>");
    teile.push((rb.treffer || []).map(trefferHtml).join(""));
  }
  teile.push('<p style="margin:10px 0 0">' +
    '<button class="leise" data-tun="rueckblick" data-id="' + esc(a.id) + '">Rückblick über 90 Tage</button> ' +
    '<button class="leise" data-tun="testmail" data-id="' + esc(a.id) + '">Testmail schicken</button> ' +
    '<button class="warn" data-tun="loeschen" data-id="' + esc(a.id) + '">Löschen</button></p>');
  teile.push("</div>");
  return teile.join("");
}

// Der Dienst gibt Abos nur zu einer bekannten Adresse heraus (kein Login, die
// Adresse IST der Schlüssel). Die Seite merkt sie sich deshalb lokal, sonst
// wäre die eigene Abo-Liste nach jedem Neuladen verschwunden.
function meineAdresse(neue) {
  try {
    if (neue) { localStorage.setItem("abo-email", neue); return neue; }
    return el("email").value.trim() || localStorage.getItem("abo-email") || "";
  } catch (e) { return el("email").value.trim(); }
}

async function ladeAbos() {
  var adresse = meineAdresse();
  var box = el("abos");
  if (!adresse) {
    box.innerHTML = '<p class="leer">Tragen Sie oben Ihre E-Mail-Adresse ein, ' +
      'um Ihre Abos zu sehen.</p>';
    return;
  }
  var daten = await ruf("/abos?email=" + encodeURIComponent(adresse), "GET", null, "");
  if (!daten) { return; }
  box.innerHTML = (daten.abos || []).length
    ? daten.abos.map(aboHtml).join("")
    : '<p class="leer">Noch kein Abo angelegt.</p>';
}

document.addEventListener("click", async function (ereignis) {
  var knopf = ereignis.target.closest("button[data-tun]");
  if (!knopf) { return; }
  var id = knopf.getAttribute("data-id");
  var tun = knopf.getAttribute("data-tun");
  if (tun === "loeschen") {
    if (await ruf("/abo/" + id, "DELETE", null, "Abo wird gelöscht")) { ladeAbos(); }
  } else if (tun === "rueckblick") {
    if (await ruf("/abo/" + id + "/rueckblick", "POST", null,
      "Rückblick über 90 Tage läuft, das dauert eine Weile")) { ladeAbos(); }
  } else if (tun === "testmail") {
    var d = await ruf("/abo/" + id + "/testmail", "POST", null, "Testmail wird verschickt");
    if (d) { zeigeFehler(""); alert("Testmail an " + d.empfaenger + " verschickt."); }
  }
});

el("senden").addEventListener("click", function () { pruefen(false); });
el("verfeinern").addEventListener("click", function () { pruefen(true); });
el("abonnieren").addEventListener("click", async function () {
  if (!entwurf) { zeigeFehler("Bitte zuerst ein Thema prüfen."); return; }
  var adresse = el("email").value.trim();
  var daten = await ruf("/abo", "POST", {
    regel: entwurf,
    email: adresse,
    rhythmus: el("rhythmus").value
  }, "Abo wird angelegt");
  if (daten) { meineAdresse(adresse); ladeAbos(); }
});

el("email").addEventListener("change", function () { ladeAbos(); });

try {
  var gemerkt = localStorage.getItem("abo-email");
  if (gemerkt && !el("email").value) { el("email").value = gemerkt; }
} catch (e) { /* privater Modus: dann eben ohne Gedächtnis */ }

ladeAbos();
</script>
</body>
</html>
"""


# Entrypoint für gunicorn (`abo_service:app`, s. setup_abo_service.sh). Der
# Aufruf ist billig: Korpus und GCS-Handle entstehen erst beim ersten Request,
# damit ein Container-Start (und `/health`) nie am Netz hängt.
app = create_app()


if __name__ == "__main__":
    print(f"Themen-Abo: http://{HOST}:{PORT}/  "
          f"(Speicher: {os.environ.get('ABO_STORE') or 'lokal'}, {DATEN_DATEI})")
    app.run(host=HOST, port=PORT, threaded=True, debug=False)
