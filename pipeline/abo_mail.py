"""Die Abo-Benachrichtigung: rendern und verschicken.

Diese Mail ist das einzige, was ein Redakteur vom Themen-Abo je zu sehen
bekommt. Sie muss in drei Sekunden beantworten: Was ist das für ein Dokument,
warum bekomme ich es, und was mache ich jetzt damit? Deshalb steht in jedem
Block der Dokumenttitel als Link auf das PDF, darunter die abonnierten Themen
mit Begründung und wörtlicher Fundstelle, und darunter die anstehenden
Beratungstermine. Ein Dokument, das nächste Woche im Bauausschuss liegt, ist
für die Redaktion etwas anderes als eines, dessen Sitzung vorbei ist.

Aufteilung: `render` ist rein und ohne Netz (und damit einzeln testbar),
`sende` macht nur noch den Resend-Aufruf. Beide Teile scheitern
unterschiedlich: ein Renderfehler ist ein Bug, ein Versandfehler ist Alltag.
Deshalb wirft `sende` nie, sondern meldet False zurück, damit der Aufrufer das
Dokument NICHT als zugestellt markiert (siehe abo_zustellung: markiert wird
erst nach erfolgreichem Versand).

Der Versand geht bewusst NICHT über `notify_captcha._send`: dort ist der
Absender der Betriebsalarm-Absender. Eine Mail an einen Redakteur braucht
einen eigenen Absender und ein Reply-To, das bei einem Menschen landet.

Em-Dashes sind in dieser Datei tabu (Projektregel für Texte an Dritte). Auch
Fremdtext aus den Dokumenten wird entschärft, sonst schleppt ein Betreff sie
wieder in die Mail (`_ohne_gedankenstrich`).

Der Dokumenttitel führt in den RATSMONITOR, nicht auf die PDF-Datei. Vorher
hing er an `pdf_view_url`, also an der rohen Kopie im GCS-Bucket: ein Klick lud
das PDF herunter und ließ den Leser genau das liegen, wofür es den Ratsmonitor
gibt — Kurzzusammenfassung, Beratungsfolge, Anlagen, Volltextsuche. Deshalb
zeigt der Titel jetzt auf die Detailseite (`ratsmonitor_link`), und er sieht
auch wie ein Link aus: Linkfarbe und Unterstreichung. Ein Titel in Textfarbe
ohne Unterstreichung ist eine Überschrift, kein Angebot.

Es gibt bewusst NUR diesen einen Link je Dokument. Der Weg ins
Ratsinformationssystem und zum PDF steht auf der Zielseite; zwei zusätzliche
Links in der Mail hießen für den Leser, zwischen drei Zielen zu wählen, bevor er
weiß, worum es geht. Der RIS-Link bleibt einzig als Rückfall, wenn sich kein
Ratsmonitor-Link bilden lässt.

Dieser eine Link läuft über den Klick-Zähler `/api/klick` (SPEC §9.2). Gemessen
werden Klicks und keine Öffnungen: Apple Mail und der Gmail-Bildproxy laden
Zählpixel maschinell vor, Outlook blockt Bilder, eine Öffnungsrate wäre also
eine Mischung aus Phantomzahlen und Untererfassung. Ein Klick ist eine
Untergrenze mit klarer Bedeutung. Drei Regeln dazu, die man dem Code nicht
ansieht: das Ziel im Token ist IMMER ein relativer Pfad (die Route prüft ihn
zusätzlich mit `sicheresZiel`, sonst wäre sie ein offener Redirect), der
RIS-Rückfall bleibt ungewickelt (fremde Seite, gehört nicht durch unseren
Redirect), und ohne `ANALYTICS_PSEUDONYM_SECRET` steht der ungewickelte
Direktlink in der Mail. Der Versand darf nie an der Statistik scheitern, und
ein Token ohne Signatur wäre ein toter Link in einer Mail, die Wochen später
noch angeklickt wird.

Env:
- RESEND_API_KEY       Pflicht für den Versand. Ohne Key: still übersprungen.
- ABO_MAIL_FROM        Absender (Default Ratsmonitor <...>)
- ABO_MAIL_REPLY_TO    Reply-To (Default absender@example.org)
- ABO_TOKEN_SECRET     HMAC-Secret für die Abbestell-Links.
- RATSMONITOR_BASE_URL Basis der Web-App für die Dokument-Links.
- ANALYTICS_PSEUDONYM_SECRET  Signiert die Klick-Token. Fehlt es: Direktlink.
"""

import base64
import datetime
import hashlib
import hmac
import html as _html
import json
import os
import re
import urllib.parse

import requests

import abo_treffer
import analytics_pseudonym
import mail_archiv
import s3util

_ENV = {**s3util.load_env(), **{k: v for k, v in os.environ.items()}}

RESEND_ENDPOINT = "https://api.resend.com/emails"
RESEND_API_KEY = _ENV.get("RESEND_API_KEY")
# Absendername bewusst OHNE „Themen-Abo": dieselbe Mailstrecke trägt seit
# Paket C2 auch die Personen-Abos.
ABO_FROM = _ENV.get("ABO_MAIL_FROM",
                    "Ratsmonitor <ratsmonitor@example.org>")
ABO_REPLY_TO = _ENV.get("ABO_MAIL_REPLY_TO", "absender@example.org")
TOKEN_SECRET = _ENV.get("ABO_TOKEN_SECRET", "")
# Basis der Web-App. Anders als `ABO_BASE_URL` (das zeigt auf den Abo-DIENST und
# trägt die Abbestell-Links) ist das die Adresse, die der Redakteur kennt. Sie
# steht als Vorgabewert im Code, weil eine fehlende Env-Var sonst jeden
# Dokument-Link aus der Mail nähme. Seit 2026-10-12 ratsmonitor.example.org;
# die beiden alten Domains leiten per 308 mit Pfad und Query dorthin um, Links
# aus alten Mails bleiben also gültig.
WEB_BASIS_STANDARD = "https://ratsmonitor.example.org"
WEB_BASIS = (_ENV.get("RATSMONITOR_BASE_URL") or WEB_BASIS_STANDARD).rstrip("/")

MAX_BETREFF_LEN = 92
MAX_TERMINE = 3
# Länge des Fundstellen-Zitats im `stelle`-Parameter. Zwillingswert zu
# `stelleFuerLink` in frontend/lib/fundstelle-sprung.ts.
MAX_STELLE_LEN = 180
#: Zeichen, die `sicheresZiel` (frontend/lib/login-ziel.ts) verwirft: alle
#: C0-Steuerzeichen, DEL und der Backslash. Steht eines davon im Zitat, härtet
#: die Klick-Route das Ziel auf `/` — der Link sieht in der Mail tadellos aus
#: und führt trotzdem auf die Startseite (s. `_stelle`).
_ZIEL_VERBOTEN = re.compile(r"[\x00-\x1f\x7f\\]")
#: Trefferrahmen aus FTS5-`snippet()` (search_query.py) und alle übrigen
#: Steuerzeichen außer Tab und Zeilenumbruch.
_SUCHMARKER = re.compile(r"[\x01\x02]")
_STEUERZEICHEN = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")

# Schlichte, inline gesetzte Farben. Kein <style>-Block, kein externes Asset:
# Gmail wirft Style-Blöcke weg, Bilder werden ohnehin blockiert. Dunkelmodus
# heißt hier nur: keine Farbe, die beim Invertieren umkippt (kein Weiß auf
# Hellgrau, keine hellen Grautöne als Text).
#: Kennzeichnung jeder Zusammenfassung, die ein Modell formuliert hat
#: (abo_wortmeldung, abo_inhalt, im Rückfall die Begründung des Themen-Urteils).
#: Der Leser soll sehen, was maschinell formuliert ist und
#: was wörtlich im Dokument steht (das Zitat darunter).
KI_ETIKETT = "KI-generierte Kurzzusammenfassung"
#: Das Gegenstück über dem Beleg: dieser Text stammt unverändert aus dem
#: Dokument (maschinell geprüft, `beschluss_prompt.ist_woertlich`).
#: Zwilling in frontend/lib/meldungen.ts.
ZITAT_ETIKETT = "Wörtliches Zitat aus dem Dokument"
#: Über einer Fundstelle, die das Modell zitiert hat, die aber (noch) nicht
#: gegen den Dokumenttext geprüft ist: Rückfall ohne Volltext, Altbestand.
ZITAT_UNGEPRUEFT = "Von der KI zitierte Fundstelle, nicht geprüft"
KI_HINWEIS = ("Die Kurzzusammenfassungen formuliert eine KI aus dem Dokumenttext. "
              "Als wörtlich gekennzeichnete Zitate sind maschinell gegen das "
              "Dokument geprüft.")

_TEXT = "#1f1c19"
_MUTED = "#6b6259"
_LINK = "#0f6fae"
_RULE = "#e2ddd5"
_FONT = ("-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,"
         "Arial,sans-serif")


# --- kleine reine Helfer -------------------------------------------------

def _ohne_gedankenstrich(s: str) -> str:
    """Em-Dashes aus Fremdtext entfernen (Projektregel, outward-facing).

    Unsere eigenen Formulierungen enthalten von vornherein keine. Nur was aus
    den Dokumenten kommt (Betreff, Begründung, Zitat) muss entschärft werden,
    und dort ist ein Blick auf den Satzbau nicht möglich: der freistehende
    Gedankenstrich wird zum Komma, der geklammerte zum Bindestrich.
    """
    return (str(s or "").replace(" — ", ", ").replace("—", "-"))


def _txt(s) -> str:
    """Fremdtext für die Textfassung: entschärft, ohne Zeilenumbrüche und ohne
    Steuerzeichen. Die Suchmarker verschwinden ersatzlos (sie stehen direkt am
    Wort), jedes andere Steuerzeichen wird zum Leerzeichen."""
    s = _SUCHMARKER.sub("", _ohne_gedankenstrich(s))
    return " ".join(_STEUERZEICHEN.sub(" ", s).split())


def _esc(s) -> str:
    """Fremdtext fürs HTML: entschärft und escaped."""
    return _html.escape(_txt(s))


def _zitat_html(s) -> str:
    """Die Fundstelle fürs HTML, der Suchtreffer darin fett.

    Das Zitat eines Personen-Funds ist das rohe FTS5-Snippet (search_query.py):
    der Name steht zwischen \\x01 und \\x02. Ungefiltert zeigt der Mail-Client an
    beiden Stellen ein Kästchen. Der Explorer hebt dieselbe Stelle hervor
    (lib/fulltext-search.ts), also tut es die Mail auch. Ein Marker ohne
    Partner fällt einfach weg."""
    roh = _STEUERZEICHEN.sub(
        lambda z: z.group() if _SUCHMARKER.match(z.group()) else " ",
        _ohne_gedankenstrich(s))
    teile = re.split(r"\x01([^\x01\x02]*)\x02", " ".join(roh.split()))
    html = []
    for i, teil in enumerate(teile):
        teil = _html.escape(_SUCHMARKER.sub("", teil))
        html.append(f'<strong style="color:{_TEXT};">{teil}</strong>'
                    if i % 2 and teil else teil)
    return "".join(html)


def _datum(iso) -> str:
    """ISO-Datum als 05.08.2026; unbrauchbare Werte werden zu ''."""
    d = _als_datum(iso)
    return d.strftime("%d.%m.%Y") if d else ""


def _als_datum(iso):
    try:
        return datetime.date.fromisoformat(str(iso)[:10])
    except (ValueError, TypeError):
        return None


def _kuerze(s: str, laenge: int) -> str:
    """Auf Wortgrenze kürzen, mit Auslassungszeichen."""
    s = _txt(s)
    if len(s) <= laenge:
        return s
    schnitt = s[:laenge].rsplit(" ", 1)[0].rstrip(" ,;:.")
    return f"{schnitt or s[:laenge]}…"


def anstehende_beratungen(beratungen, heute=None, *, maximal: int = MAX_TERMINE) -> list:
    """Die nächsten Beratungstermine als fertige Sätze.

    Vergangene Termine fliegen raus: ein bereits gelaufener Ausschuss als
    "steht an" wäre eine Falschinformation, und danach glaubt niemand mehr den
    übrigen Terminen. Der heutige Tag zählt noch als anstehend (die Sitzung
    kann heute Abend sein).
    """
    heute = _als_datum(heute) or datetime.date.today()
    kommend = []
    for b in beratungen or []:
        d = _als_datum(b.get("sitzungsdatum"))
        gremium = _txt(b.get("gremium"))
        if not d or not gremium or d < heute:
            continue
        kommend.append((d, gremium, _txt(b.get("status"))))
    kommend.sort(key=lambda x: x[0])
    saetze = []
    for d, gremium, status in kommend[:maximal]:
        satz = f"steht am {d.strftime('%d.%m.%Y')} im {gremium}"
        saetze.append(f"{satz} ({status})" if status else satz)
    return saetze


# --- Links in den Ratsmonitor -------------------------------------------

def _pfad_aus_id(bereich: str, doc_id) -> str:
    """`<slug>:<source_id>` → `/<bereich>/<slug>/<source_id>`; "" bei kaputter Id.

    Zwilling von `idZuPfad` in frontend/lib/id-pfad.ts: zwei Pfadsegmente statt
    eines Doppelpunkts, geteilt am ERSTEN Doppelpunkt (der Slug enthält nie
    einen, die Quell-Kennung sehr wohl).
    """
    roh = str(doc_id or "")
    i = roh.find(":")
    if i <= 0 or i == len(roh) - 1:
        return ""
    slug, source_id = roh[:i], roh[i + 1:]
    return (f"/{bereich}/{urllib.parse.quote(slug, safe='')}"
            f"/{urllib.parse.quote(source_id, safe='')}")


def _stelle(snippet) -> str:
    """Das Fundstellen-Zitat für den `stelle`-Parameter des PDF-Viewers.

    Zwilling von `stelleFuerLink` in frontend/lib/fundstelle-sprung.ts. Weicht
    das Ergebnis leicht ab, springt der Viewer nur ungenauer; er wertet ohnehin
    einzelne Wörter aus, keine Zeichenkette.

    **Backslashes und Steuerzeichen fliegen zusätzlich raus** — hier liegt der
    Unterschied zum TS-Zwilling, und er ist Absicht. Der Weg der Mail führt
    über `/api/klick`, und dort härtet `sicheresZiel` jedes Ziel, das eines
    dieser Zeichen trägt, auf `/`. Ein einziger `\\` aus dem PDF-Text (die
    Volltextsuche liefert das Snippet roh) schickt den Redakteur also auf die
    Startseite statt an die Fundstelle, gezählt als `zielart: "start"` — ein
    stiller Linkverlust, den man der Mail nicht ansieht. Ersetzt wird durch ein
    LEERZEICHEN, nicht gelöscht: der Viewer sucht Anker-Wörter, und zwei
    zusammengeklebte Wörter fände er schlechter als zwei getrennte.
    """
    entschaerft = _ZIEL_VERBOTEN.sub(" ", str(snippet or ""))
    roh = " ".join(entschaerft.replace("‹", " ").replace("›", " ")
                   .replace("…", " ").split())
    if len(roh) <= MAX_STELLE_LEN:
        return roh
    kurz = roh[:MAX_STELLE_LEN]
    luecke = kurz.rfind(" ")
    return (kurz[:luecke] if luecke > 40 else kurz).strip()


def ratsmonitor_link(nachricht: dict) -> str:
    """Wohin führt der Dokumenttitel? "" heißt: kein Ratsmonitor-Link möglich.

    Drei Fälle, weil drei verschiedene Dinge gemeldet werden:

    - **Themen-Fund an einer Vorlage** → ihre Detailseite. Dort stehen
      Kurzzusammenfassung, Beratungsfolge und Anlagen, also alles, was der
      Redakteur zum Weiterrecherchieren braucht.
    - **Themen-Fund an einem Sitzungsdokument** (Id `<sitzung>#<doktyp>`) → die
      Sitzungsseite. Eine Vorlagen-Seite gibt es dafür nicht.
    - **Personen-Fund** → der PDF-Viewer mit Namen und Zitat. Der Fund kommt aus
      der Volltextsuche und trägt gar keine Vorlagen-Id; wichtiger noch: mit
      `q` und `stelle` springt der Viewer an das zitierte Wortumfeld statt auf
      die Anwesenheitsliste auf Seite 1 (s. lib/fundstelle-sprung.ts). Hat der
      Fund kein Dokument (Stammdaten-Änderung), führt der Weg ins Dossier.
    """
    k = nachricht.get("kandidat") or {}
    if nachricht.get("art") == "person":
        pdf = str(k.get("pdf_view_url") or "")
        if pdf:
            teile = {"src": pdf}
            nachname = str(nachricht.get("nachname") or "").strip()
            if nachname:
                teile["q"] = nachname
            # Der Beleg der Wortmeldung ist die bessere Sprungmarke: er steht
            # genau an der Stelle, an der die Person spricht.
            stelle = _stelle(_erster_beleg(nachricht) or k.get("snip"))
            if stelle:
                teile["stelle"] = stelle
            return f"{WEB_BASIS}/pdf?{urllib.parse.urlencode(teile)}"
        person_id = str(nachricht.get("person_id") or "").strip()
        if person_id:
            return f"{WEB_BASIS}/person/{urllib.parse.quote(person_id, safe='')}"
        return ""
    roh = str(k.get("id") or "")
    # Die Raute trennt den Doktyp von der Sitzungs-Id (s. abo_korpus).
    sitzung_id, raute, _doktyp = roh.partition("#")
    pfad = _pfad_aus_id("sitzung" if raute else "vorlage", sitzung_id)
    return f"{WEB_BASIS}{pfad}" if pfad else ""


def _erster_beleg(nachricht: dict) -> str:
    """Das Zitat der ersten Wortmeldung (abo_wortmeldung), sonst ""."""
    for t in nachricht.get("themen") or []:
        for w in t.get("wortmeldungen") or []:
            if (w or {}).get("zitat"):
                return str(w["zitat"])
    return ""


def _markiere_namen(text, nachname) -> str:
    """Den Nachnamen im Beleg mit den Suchmarkern rahmen, damit `_zitat_html`
    ihn fett setzt wie im Suchausschnitt. Ganzes Wort, mit Genitiv-s (wie
    abo_wortmeldung.nennungen; dort nicht importiert, weil diese Datei kein
    Modell-Modul laden soll)."""
    text, name = str(text or ""), str(nachname or "").strip()
    if not name:
        return text
    muster = re.compile(r"(?<![\w-])(" + re.escape(name) + r"s?)(?![\w-])")
    return muster.sub("\x01\\1\x02", text)


def _top_im_titel(top, titel) -> bool:
    """Nennt der Dokumenttitel diesen TOP schon? Verglichen ohne Satzzeichen
    und Leerraum („TOP 7.9. Antwort …" = „TOP 7.9 · Antwort …"), über die
    ersten 40 Zeichen, weil das Modell lange Überschriften kürzt."""
    def flach(s):
        return re.sub(r"[\W_]+", "", str(s or "")).casefold()
    kern = flach(top)[:40]
    return bool(kern) and kern in flach(titel)


def _wortmeldungen(stellen, nachname, titel=""):
    """Die Wortmeldungen eines Personen-Funds als (html, text): je Stelle der
    Tagesordnungspunkt, die Zusammenfassung und der wörtliche Beleg. Den TOP
    lässt sie weg, wenn der Dokumenttitel ihn schon nennt (Protokollauszug)."""
    html, text = [], []
    for w in stellen:
        w = dict(w, top="" if _top_im_titel(w.get("top"), titel) else w.get("top"))
        top, satz = _esc(w.get("top")), _esc(w.get("zusammenfassung"))
        # Wortmeldungen und Inhaltsauszüge sind geprüft; nur die Rückfall-Stelle
        # aus dem Urteil sagt es ausdrücklich (s. `_themen_stellen`).
        etikett = ZITAT_ETIKETT if w.get("geprueft", True) else ZITAT_UNGEPRUEFT
        zitat = _zitat_html(_markiere_namen(w.get("zitat"), nachname))
        html.append(
            f'<div style="margin:0 0 14px;">'
            + (f'<div style="font-size:13px;color:{_MUTED};margin-bottom:3px;">'
               f'{top}</div>' if top else "")
            + (f'<div style="font-size:12px;color:{_MUTED};margin-bottom:2px;">'
               f'{_html.escape(KI_ETIKETT)}</div>'
               f'<div style="margin:0 0 6px;">{satz}</div>' if satz else "")
            + (f'<div style="font-size:12px;color:{_MUTED};margin-bottom:2px;">'
               f'{_html.escape(etikett)}</div>'
               f'<blockquote style="margin:0;padding:6px 0 6px 12px;'
               f'border-left:3px solid {_RULE};color:{_MUTED};font-style:italic;">'
               f'„{zitat}“</blockquote>' if zitat else "")
            + '</div>')
        satz_txt = _txt(w.get("zusammenfassung"))
        zeilen = [z for z in (_txt(w.get("top")),
                              f"{KI_ETIKETT}: {satz_txt}" if satz_txt else "") if z]
        if w.get("zitat"):
            zeilen.append(f'{etikett}: „{_txt(w.get("zitat"))}“')
        text.append("\n".join(zeilen))
    return html, text


def mail_kennung(abo_id, tag=None) -> str:
    """`<YYYYMMDD>-<abo_id[:8]>` — die Kennung EINER Aussendung.

    Sie muss nur Klicks einer Aussendung zusammenfassen, nicht eine Mail
    eindeutig benennen: Tag und Abo reichen dafür, und acht Zeichen halten das
    Token kurz. Bewusst keine Zufalls-Id, die nirgends nachschlagbar wäre.
    """
    d = _als_datum(tag) or datetime.date.today()
    return f"{d.strftime('%Y%m%d')}-{str(abo_id or '')[:8]}"


def klick_link(ziel_url: str, pseudo, mail_id: str, art: str = None) -> str:
    """Den Dokument-Link durch den Klick-Zähler führen, oder ihn lassen.

    Unverändert bleibt er in zwei Fällen: wenn er gar nicht in den Ratsmonitor
    führt (der RIS-Rückfall zeigt auf eine fremde Seite) und wenn kein Secret
    anliegt. Beides ist fail-open — eine Mail ohne Zählung ist ein
    Schönheitsfehler, eine Mail mit totem Link ist einer für den Empfänger.
    """
    if not ziel_url or not ziel_url.startswith(f"{WEB_BASIS}/"):
        return ziel_url
    # Relativ ab WEB_BASIS: `/api/klick` härtet das Ziel zusätzlich mit
    # `sicheresZiel`, und das kennt nur Pfade. Ein absolutes Ziel im Token
    # machte aus der Route einen offenen Redirect.
    token = analytics_pseudonym.klick_token(ziel_url[len(WEB_BASIS):], pseudo,
                                            mail_id, art=art)
    return f"{WEB_BASIS}/api/klick?t={token}" if token else ziel_url


def _kopfzeile(k: dict) -> str:
    """Kommune, Dokumentart und Datum als eine Zeile."""
    teile = [_txt(k.get("kommune")) or _txt(k.get("stadt")),
             _txt(k.get("doktyp_label")) or _txt(k.get("vorlagenart"))
             or _txt(k.get("doktyp")),
             _datum(k.get("datum"))]
    return " · ".join(t for t in teile if t)


def _dokumenttitel(k) -> str:
    """Der sprechende Titel (abo_treffer.titel), sonst der Betreff aus dem RIS."""
    k = k or {}
    return str(k.get("titel") or k.get("betreff") or "")


def _themen_stellen(t: dict) -> list:
    """Was die Mail zu einem Themen-Treffer zeigt: der Inhaltsauszug
    (abo_inhalt), sonst als eine Stelle die Begründung des Urteils mit seiner
    Fundstelle. Beides hat ein Modell formuliert und wird gleich gekennzeichnet.
    Eine Fundstelle, die nachweislich nicht wörtlich im Dokument steht
    (`fundstelle_geprueft` False), wird nicht zitiert."""
    stellen = ((t.get("inhalt") or {}).get("stellen")) or []
    if stellen:
        return [dict(s, zitat=abo_treffer.entzitiert(s.get("zitat"))) for s in stellen]
    if not t.get("begruendung"):
        return []
    geprueft = t.get("fundstelle_geprueft")
    zitat = "" if geprueft is False else t.get("fundstelle")
    return [{"top": "", "zusammenfassung": t.get("begruendung"),
             "zitat": abo_treffer.entzitiert(zitat), "geprueft": geprueft is True}]


def _ist_person(nachrichten: list) -> bool:
    """Alle Meldungen dieses Bündels gehören zu einem Personen-Abo.

    Der Lauf verschickt je Abo eine Mail, das Bündel ist also sortenrein.
    Gemischt (was heute nicht vorkommt) gewinnt der Themen-Wortlaut, weil er
    der allgemeinere ist."""
    return bool(nachrichten) and all(
        (n or {}).get("art") == "person" for n in nachrichten)


def _person_titel(nachrichten: list) -> str:
    for n in nachrichten:
        for t in n.get("themen") or []:
            if t.get("titel"):
                return str(t["titel"])
    return "deiner beobachteten Person"


def betreffzeile(nachrichten: list) -> str:
    """Der Mailbetreff. Bei einem Dokument steht sein Titel drin, bei mehreren
    die Anzahl. In beiden Fällen ist erkennbar, worum es geht.

    Personen-Abos melden Fundstellen zu einem NAMEN. „… zu deinen Themen"
    wäre dort schlicht falsch: der Empfänger hat kein Thema abonniert,
    sondern einen Menschen."""
    person = _ist_person(nachrichten)
    if len(nachrichten) == 1:
        titel = _dokumenttitel(nachrichten[0].get("kandidat")) or "Neues Dokument"
        if person:
            return _kuerze(f"Neu zu {_person_titel(nachrichten)}: {titel}",
                           MAX_BETREFF_LEN)
        return _kuerze(f"Neu im Ratsmonitor: {titel}", MAX_BETREFF_LEN)
    if person:
        return _kuerze(f"{len(nachrichten)} neue Fundstellen zu "
                       f"{_person_titel(nachrichten)}", MAX_BETREFF_LEN)
    return f"{len(nachrichten)} neue Dokumente zu deinen Themen"


# --- Rendering -----------------------------------------------------------

class Gerendert(tuple):
    """`(betreff, html, text)` wie bisher, dazu `.archiv`: was der Versand als
    Abzug der Mail ablegt (`mail_archiv`), damit ein Feedback aus der Mail
    weiß, welche Mail gemeint war. Ein Tupel, damit jedes
    `betreff, html, text = render(...)` unverändert gilt."""

    def __new__(cls, betreff, html, text, *, archiv):
        obj = super().__new__(cls, (betreff, html, text))
        obj.archiv = archiv
        return obj


#: Der Query-Parameter, mit dem die Web-App den Feedback-Dialog öffnet
#: (frontend/lib/mail-feedback/param.ts, Zwilling).
FEEDBACK_PARAM = "feedback-mail"
FEEDBACK_KNOPF = "Feedback zu dieser Mail geben"
FEEDBACK_FRAGE = "Passt etwas an dieser Mail nicht?"


def feedback_knopf(mail_id: str, wickle):
    """Der Knopf „Feedback zu dieser Mail geben" als (html, text).

    Er führt auf die Startseite mit offenem Feedback-Dialog; das Token darin
    nennt nur die Mail-Id. Ohne Secret gibt es kein Token, der Dialog öffnet
    dann ohne Bezug. `wickle` führt den Link durch den Klick-Zähler, wie jeden
    Ratsmonitor-Link der Mail. Unten statt oben: Feedback folgt dem Lesen, und
    oben schöbe der Knopf auf dem Handy den Inhalt unter den Falz."""
    token = analytics_pseudonym.mailfeedback_token(mail_id) or ""
    url = wickle(f"{WEB_BASIS}/?{FEEDBACK_PARAM}={token}")
    href = _html.escape(url, quote=True)
    html = (f'<div style="margin-top:30px;padding:16px;border:1px solid {_RULE};'
            f'border-radius:8px;">'
            f'<div style="margin:0 0 10px;font-weight:600;">{FEEDBACK_FRAGE}</div>'
            f'<a href="{href}" style="display:inline-block;background:{_LINK};'
            f'color:#ffffff;text-decoration:none;font-weight:600;padding:10px 18px;'
            f'border-radius:6px;">{FEEDBACK_KNOPF}</a>'
            f'<div style="margin-top:10px;font-size:13px;color:{_MUTED};">'
            f'Oder antworte einfach auf diese Mail.</div></div>')
    text = f"{FEEDBACK_FRAGE} {FEEDBACK_KNOPF}: {url}\nOder antworte einfach auf diese Mail."
    return html, text


def render(nachrichten, *, empfaenger, unsubscribe_link, heute=None):
    """(betreff, html, text) für ein Bündel Nachrichten EINES Empfängers.

    `unsubscribe_link` ist eine Funktion abo_id -> URL; die Fußzeile führt
    jedes genannte Thema einzeln auf, denn abbestellt wird ein Thema, nicht
    "die Benachrichtigungen".
    """
    nachrichten = list(nachrichten or [])
    betreff = betreffzeile(nachrichten)

    # Themen über alle Dokumente hinweg, Reihenfolge erhalten (dict.fromkeys
    # reicht nicht, wir brauchen den Titel zum abo_id).
    themen_gesamt = {}
    for n in nachrichten:
        for t in n.get("themen") or []:
            themen_gesamt.setdefault(t.get("abo_id"), t.get("titel") or "Thema")

    # Einmal je Mail, nicht je Block: das Pseudonym des Empfängers (die Adresse
    # selbst steht nirgends in der Mail) und die Kennung dieser Aussendung. Ein
    # Bündel gehört immer zu EINEM Abo, der erste Eintrag nennt es also.
    pseudo = analytics_pseudonym.pseudonym(empfaenger)
    kennung = mail_kennung(
        next((n.get("abo_id") for n in nachrichten if n.get("abo_id")), ""), heute)
    # Die Abo-Art reist im Klick-Token mit: so trennt die Statistik Klicks aus
    # Themen- und aus Mandatsträger-Mails, ohne `abos.json` nachzuschlagen.
    art = "person" if _ist_person(nachrichten) else "thema"

    def wickle(url):
        return klick_link(url, pseudo, kennung, art)

    html_bloecke, text_bloecke = [], []
    for n in nachrichten:
        h, t = _block(n, heute, wickle)
        html_bloecke.append(h)
        text_bloecke.append(t)

    # Personen-Abo: der Empfänger beobachtet einen Menschen, kein Thema.
    if _ist_person(nachrichten):
        wer = _person_titel(nachrichten)
        einleitung = (f"Zu {wer} ist eine neue Fundstelle erschienen."
                      if len(nachrichten) == 1 else
                      f"Zu {wer} sind {len(nachrichten)} neue Fundstellen "
                      "erschienen.")
    else:
        einleitung = ("Zu deinen abonnierten Themen ist ein neues Dokument erschienen."
                      if len(nachrichten) == 1 else
                      f"Zu deinen abonnierten Themen sind {len(nachrichten)} neue "
                      "Dokumente erschienen.")

    mit_ki = any(t.get("wortmeldungen")
                 or (n.get("art") != "person" and _themen_stellen(t))
                 for n in nachrichten for t in (n.get("themen") or []))
    fuss_html, fuss_text = _fusszeile(themen_gesamt, unsubscribe_link,
                                      person=_ist_person(nachrichten), ki=mit_ki)
    mail_id = mail_archiv.neue_mail_id(kennung.split("-", 1)[-1], _als_datum(heute))
    knopf_html, knopf_text = feedback_knopf(mail_id, wickle)

    trenner = f'<hr style="border:0;border-top:1px solid {_RULE};margin:26px 0;">'
    html = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"></head>
<body style="margin:0;padding:0;">
<div style="max-width:640px;margin:0 auto;padding:26px 20px;font-family:{_FONT};
            font-size:15px;line-height:1.55;color:{_TEXT};">
  <div style="font-size:12px;letter-spacing:.06em;text-transform:uppercase;
              color:{_MUTED};margin-bottom:14px;">Ratsmonitor</div>
  <p style="margin:0 0 22px;">{_html.escape(einleitung)}</p>
  {trenner.join(html_bloecke)}
  {knopf_html}
  {fuss_html}
</div></body></html>"""

    text = (f"Ratsmonitor\n\n{einleitung}\n\n"
            + ("\n\n" + "-" * 52 + "\n\n").join(text_bloecke)
            + "\n\n" + knopf_text
            + "\n\n" + "-" * 52 + "\n\n" + fuss_text)
    archiv = {"mail_id": mail_id, "art": art,
              "abos": [{"abo_id": a, "titel": t} for a, t in themen_gesamt.items()]}
    return Gerendert(betreff, html, text, archiv=archiv)


def _block(n: dict, heute, wickle=None):
    """Ein Dokument als (html, text).

    `wickle` führt den Ratsmonitor-Link durch den Klick-Zähler; der RIS-Rückfall
    geht bewusst daran vorbei (fremde Seite, s. Modul-Docstring)."""
    k = n.get("kandidat") or {}
    titel = _esc(_dokumenttitel(k) or "Ohne Betreff")
    titel_txt = _txt(_dokumenttitel(k) or "Ohne Betreff")
    # Erste Wahl ist der Ratsmonitor. Lässt er sich nicht bilden (kaputte oder
    # fehlende Id), bleibt der gekennzeichnete Weg ins Ratsinformationssystem —
    # lieber der Beleg an der Quelle als gar kein Link.
    ziel_url = ratsmonitor_link(n)
    if ziel_url and wickle:
        ziel_url = wickle(ziel_url)
    ris_url = "" if ziel_url else str(k.get("detail_url") or "")
    ziel = _html.escape(ziel_url, quote=True)
    detail = _html.escape(ris_url, quote=True)
    kopf = _kopfzeile(k)
    termine = anstehende_beratungen(k.get("beratungen"), heute)
    themen = n.get("themen") or []
    # Personen-Abo: der Fund gehört zu einem Namen, nicht zu einem Thema.
    anrede = "Nennt" if n.get("art") == "person" else "Passt zu deinem Thema"

    # Linkfarbe UND Unterstreichung: in Textfarbe ohne beides sah der Titel wie
    # eine Überschrift aus, und niemand klickte darauf.
    titel_html = (f'<a href="{ziel}" style="color:{_LINK};'
                  f'text-decoration:underline;">{titel}</a>'
                  if ziel else titel)
    teile = [
        f'<h2 style="font-size:18px;line-height:1.35;margin:0 0 6px;font-weight:600;">'
        f'{titel_html}</h2>',
        f'<div style="font-size:13px;color:{_MUTED};margin:0 0 16px;">{_html.escape(kopf)}</div>',
    ]
    text_teile = [titel_txt, kopf]

    for t in themen:
        # Personen-Fund mit ermittelten Wortmeldungen: sie ersetzen Anrede und
        # Suchausschnitt. Der Name steht im Betreff und in jeder Zusammenfassung.
        if t.get("wortmeldungen"):
            h, tx = _wortmeldungen(t["wortmeldungen"], n.get("nachname"),
                                   k.get("betreff"))
            teile.extend(h)
            text_teile.extend(tx)
            continue
        titel_thema = _esc(t.get("titel") or "Thema")
        if n.get("art") != "person":
            # Themen-Fund: Anrede, dann Inhaltsauszug oder Begründung als
            # gekennzeichneter KI-Text mit genau einem Paar Anführungszeichen.
            teile.append(
                f'<div style="font-size:13px;color:{_MUTED};margin-bottom:8px;">'
                f'{_html.escape(anrede)} <strong style="color:{_TEXT};">'
                f'{titel_thema}</strong></div>')
            h, tx = _wortmeldungen(_themen_stellen(t), "", _dokumenttitel(k))
            teile.extend(h)
            text_teile.append("\n".join(
                [f'{anrede}: {_txt(t.get("titel") or "Thema")}'] + tx))
            continue
        begruendung = _esc(t.get("begruendung"))
        fundstelle = _zitat_html(t.get("fundstelle"))
        teile.append(
            f'<div style="margin:0 0 14px;">'
            f'<div style="font-size:13px;color:{_MUTED};margin-bottom:3px;">'
            f'{_html.escape(anrede)} <strong style="color:{_TEXT};">{titel_thema}</strong></div>'
            + (f'<div style="margin:0 0 6px;">{begruendung}</div>' if begruendung else "")
            # Personen-Fund ohne Wortmeldung: der Suchausschnitt stammt
            # unverändert aus dem Dokumenttext, also dasselbe Etikett wie über
            # einem geprüften Zitat.
            + (f'<div style="font-size:12px;color:{_MUTED};margin-bottom:2px;">'
               f'{_html.escape(ZITAT_ETIKETT)}</div>'
               f'<blockquote style="margin:0;padding:6px 0 6px 12px;'
               f'border-left:3px solid {_RULE};color:{_MUTED};font-style:italic;">'
               f'„{fundstelle}“</blockquote>' if fundstelle else "")
            + '</div>')
        zeilen = [f'{anrede}: {_txt(t.get("titel") or "Thema")}']
        if t.get("begruendung"):
            zeilen.append(_txt(t.get("begruendung")))
        if t.get("fundstelle"):
            zeilen.append(f'{ZITAT_ETIKETT}: „{_txt(t.get("fundstelle"))}“')
        text_teile.append("\n".join(zeilen))

    if termine:
        teile.append(
            f'<div style="font-size:14px;margin:0 0 14px;color:{_TEXT};">'
            + "".join(f'<div style="margin:2px 0;">{_html.escape(s)}</div>' for s in termine)
            + '</div>')
        text_teile.append("\n".join(termine))

    if detail:
        teile.append(f'<p style="margin:0;"><a href="{detail}" '
                     f'style="color:{_LINK};">Im Ratsinformationssystem ansehen</a></p>')

    # Die Textfassung kennt keine Verlinkung, also steht die Adresse ausgeschrieben.
    if ziel_url:
        text_teile.append(f'Im Ratsmonitor öffnen: {ziel_url}')
    elif ris_url:
        text_teile.append(f'Im Ratsinformationssystem ansehen: {ris_url}')

    return "".join(teile), "\n\n".join(p for p in text_teile if p)


def _fusszeile(themen_gesamt: dict, unsubscribe_link, *, person=False, ki=False):
    zeilen_html, zeilen_text = [], []
    for abo_id, titel in themen_gesamt.items():
        try:
            url = unsubscribe_link(abo_id)
        except Exception:
            continue
        if not url:
            continue
        zeilen_html.append(
            f'<div style="margin:3px 0;">{_esc(titel)}: '
            f'<a href="{_html.escape(str(url), quote=True)}" style="color:{_MUTED};">'
            f'abbestellen</a></div>')
        zeilen_text.append(f'{_txt(titel)} abbestellen: {url}')

    grund = ("Du bekommst diese Mail, weil du diese Person im Ratsmonitor "
             "beobachtest." if person else
             "Du bekommst diese Mail, weil du diese Themen im Ratsmonitor "
             "abonniert hast.")
    ki_html = (f'<div style="margin-bottom:6px;">{_html.escape(KI_HINWEIS)}</div>'
               if ki else "")
    html = (f'<div style="margin-top:30px;padding-top:16px;border-top:1px solid {_RULE};'
            f'font-size:12px;line-height:1.6;color:{_MUTED};">'
            f'{ki_html}'
            f'<div style="margin-bottom:6px;">{_html.escape(grund)}</div>'
            + "".join(zeilen_html) + '</div>')
    text = ((KI_HINWEIS + "\n") if ki else "") + grund + "\n" + "\n".join(zeilen_text)
    return html, text


# --- Abbestell-Token -----------------------------------------------------

def _b64(roh: bytes) -> str:
    return base64.urlsafe_b64encode(roh).decode("ascii").rstrip("=")


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def unsubscribe_token(abo_id: str, secret: str = None) -> str:
    """Selbsttragendes Abbestell-Token `<abo_id>.<hmac>`, URL-sicher.

    Selbsttragend, weil der Abbestell-Endpunkt sonst raten müsste, welches Abo
    gemeint ist. Signiert, weil die abo_id sonst frei wählbar wäre und jeder
    fremde Abos abbestellen könnte, ohne je eine Mail bekommen zu haben.
    """
    secret = TOKEN_SECRET if secret is None else secret
    nutzlast = _b64(str(abo_id).encode("utf-8"))
    sig = hmac.new(str(secret).encode("utf-8"), nutzlast.encode("ascii"),
                   hashlib.sha256).digest()
    return f"{nutzlast}.{_b64(sig)}"


def verify_unsubscribe_token(token: str, secret: str = None):
    """Die abo_id aus einem gültigen Token, sonst None. Nie werfend.

    Der Vergleich läuft über `compare_digest`; ein früher Abbruch verriete
    bei genug Versuchen die gültige Signatur."""
    secret = TOKEN_SECRET if secret is None else secret
    if str(token or "").startswith("v2."):
        return None
    try:
        nutzlast, sig = str(token).split(".", 1)
        erwartet = hmac.new(str(secret).encode("utf-8"), nutzlast.encode("ascii"),
                            hashlib.sha256).digest()
        if not hmac.compare_digest(_unb64(sig), erwartet):
            return None
        return _unb64(nutzlast).decode("utf-8")
    except Exception:
        return None


# --- Abmeldelink v2 (Gremien- und Sitzungs-Abos) --------------------------
#
# Die Sammelmail der Gremien-Abos bündelt mehrere Abos und geht an mehrere
# Adressen (Besitzerin plus Zusatz-Empfänger). Ein v1-Token kennt nur EIN Abo
# und keine Adresse; ein Klick der Kollegin bestellte damit das Abo für alle
# ab. Das v2-Token trägt die Abos DIESER Mail und die Adresse, an die sie
# ging: abgemeldet wird nur diese Adresse (die Besitzerin pausiert ihre Abos,
# s. abo_service `/abbestellen`).
#
# Signiert wird mit demselben Schlüssel, aber über `v2.` + Nutzlast. Diese
# Trennung heißt: keine Signatur des einen Formats gilt je für das andere,
# auch nicht, wenn eine Nutzlast zufällig wie die andere aussähe. v1-Tokens
# aus alten Mails bleiben unverändert gültig.

def _sig_v2(nutzlast: str, secret: str) -> bytes:
    return hmac.new(str(secret).encode("utf-8"), f"v2.{nutzlast}".encode("ascii"),
                    hashlib.sha256).digest()


def abbestell_token_v2(abo_ids, email: str, secret: str = None) -> str:
    """Token `v2.<nutzlast>.<hmac>` für die Abos `abo_ids` und diese Adresse."""
    secret = TOKEN_SECRET if secret is None else secret
    roh = json.dumps({"a": [str(a) for a in abo_ids or ()],
                      "e": " ".join(str(email or "").split()).lower()},
                     separators=(",", ":"), ensure_ascii=False)
    nutzlast = _b64(roh.encode("utf-8"))
    return f"v2.{nutzlast}.{_b64(_sig_v2(nutzlast, secret))}"


def pruefe_abbestell_token(token: str, secret: str = None):
    """v1 -> `{"v": 1, "abo_id"}`, v2 -> `{"v": 2, "abo_ids", "email"}`, sonst
    None. Nie werfend."""
    secret = TOKEN_SECRET if secret is None else secret
    roh = str(token or "")
    if roh.startswith("v2."):
        try:
            _, nutzlast, sig = roh.split(".", 2)
            if not hmac.compare_digest(_unb64(sig), _sig_v2(nutzlast, secret)):
                return None
            daten = json.loads(_unb64(nutzlast).decode("utf-8"))
            ids = [str(a) for a in daten.get("a") or [] if a]
            email = str(daten.get("e") or "")
        except Exception:
            return None
        if not ids or not email:
            return None
        return {"v": 2, "abo_ids": ids, "email": email}
    abo_id = verify_unsubscribe_token(roh, secret)
    return {"v": 1, "abo_id": abo_id} if abo_id else None


# --- Versand -------------------------------------------------------------

def _archiviere(archiv, empfaenger, betreff, html, text, resend_id):
    try:
        mail_archiv.archiviere({
            **archiv, "empfaenger": empfaenger, "betreff": betreff,
            "html": html, "text": text, "resend_id": resend_id,
            "gesendet": datetime.datetime.now(datetime.timezone.utc)
                        .strftime("%Y-%m-%dT%H:%M:%SZ")})
    except Exception as ex:  # noqa: BLE001 — die Mail ist schon zugestellt
        print(f"[abo_mail] Abzug nicht abgelegt: {ex!r}", flush=True)


def sende(empfaenger, betreff, html, text, *, idempotenz=None, archiv=None) -> bool:
    """Eine fertig gerenderte Mail verschicken. Nie werfend, Rückgabe bool.

    False heißt für den Aufrufer: NICHT als zugestellt markieren, sonst ist das
    Dokument für dieses Abo lautlos verloren.

    `idempotenz` geht als `Idempotency-Key` an Resend: eine zweite Anfrage mit
    derselben Kennung innerhalb von 24 Stunden verschickt nichts noch einmal.

    `archiv` (aus `Gerendert.archiv`): nach erfolgreichem Versand liegt die
    Mail als Abzug im privaten Bucket, für den Feedback-Knopf. Ein Fehler dabei
    ändert die Rückgabe nicht, die Mail ist ja zugestellt.
    """
    if not RESEND_API_KEY:
        print("[abo_mail] Kein RESEND_API_KEY gesetzt, Versand übersprungen.", flush=True)
        return False
    headers = {"Authorization": f"Bearer {RESEND_API_KEY}",
               "Content-Type": "application/json"}
    if idempotenz:
        headers["Idempotency-Key"] = str(idempotenz)[:256]
    try:
        resp = requests.post(  # http-konvention: Resend-API
            RESEND_ENDPOINT,
            headers=headers,
            json={"from": ABO_FROM, "to": empfaenger, "reply_to": ABO_REPLY_TO,
                  "subject": betreff, "html": html, "text": text},
            timeout=20,
        )
        if resp.status_code >= 300:
            print(f"[abo_mail] FEHLER Resend {resp.status_code}: {resp.text[:300]}",
                  flush=True)
            return False
        lokal, _, domain = str(empfaenger).partition("@")
        resend_id = resp.json().get("id")
        print(f"[abo_mail] Mail an {lokal[:1]}***@{domain} verschickt "
              f"(id={resend_id or '?'}): {betreff}", flush=True)
        if archiv:
            _archiviere(archiv, empfaenger, betreff, html, text, resend_id)
        return True
    except Exception as ex:
        print(f"[abo_mail] FEHLER beim Versand: {ex!r}", flush=True)
        return False
