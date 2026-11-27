#!/usr/bin/env python3
"""Der periodische Zustell-Lauf für alle Abo-Arten.

**Warum es ihn geben muss:** Bis hierher gab es ihn nicht. Der Abo-Dienst
konnte eine Vorschau rechnen, einen Rückblick berechnen und eine Beispielmail
verschicken — aber immer nur, wenn jemand im Browser darauf klickte. Ein Abo
erfasste damit korrekt und meldete sich trotzdem nie von selbst. Für ein
Frühwarn-Werkzeug ist genau das der eine Zweck.

**Was der Lauf tut**, je Abo und in eigener Fehler-Domäne:

- *Themen-Abo:* die Pipeline des Dienstes über den Dokumentenbestand
  (`abo_service.durchlauf`), dann Gebietsfilter, dann Abgleich gegen das schon
  Gemeldete, dann Versand über `abo_mail`.
- *Personen-Abo:* Volltextsuche nach dem Nachnamen, begrenzt auf die Kommunen
  der Person, getrennt in inhaltliche Nennung und Anwesenheitsliste
  (`abo_person`/`fundstellen`). **Anwesenheit mailt nicht**, landet aber im
  Rückblick. Für die inhaltlichen Funde ermittelt ein Modell je Dokument, was
  die Person gesagt oder beantragt hat (`abo_wortmeldung`); ohne eigenen
  Beitrag (Unterschrift, Gremienliste) fällt der Fund aus der Mail, bleibt aber
  im Rückblick. Scheitert das Modell, geht der Fund wie bisher mit dem
  Suchausschnitt raus. Dazu die Stammdaten-Ereignisse aus
  `data/personen-aenderungen.json`.

**Zwei Regeln, die nicht aus dem Code folgen:**

1. **Vermerkt wird erst NACH erfolgreichem Versand.** Andersherum verliert ein
   Absturz zwischen Markierung und Versand das Dokument lautlos — es gilt als
   erledigt und wird nie wieder gemeldet. Dieselbe Regel steht schon in
   `abo_zustellung`, hier gilt sie genauso.
2. **Ein gescheitertes Abo kippt den Lauf nicht**, aber es verhindert den
   Deadman-Ping. Der Erfolgs-Ping ist der einzige Alarmweg dieses Jobs.
3. **Jeder Lauf schreibt EIN Versand-Ereignis ins Journal** (SPEC §9.4), auch
   der Lauf ohne eine einzige Mail. Das ist die billigste belastbare Zahl der
   ganzen Nutzungs-Statistik: sie entsteht auf dem Server und belegt die
   Zustellung unabhängig davon, ob im Browser irgendein Zähler durchkommt.
   Fail-open wie alles Telemetrische, und beim Probelauf (`--dry-run`) gar
   nicht: er verschickt nichts und darf deshalb auch nichts behaupten.

CLI:
  ./.venv/bin/python abo_lauf.py --dry-run
  ./.venv/bin/python abo_lauf.py --nur <abo-id> --an test@inbox.example.org
"""
import os
import argparse
import datetime

import analytics_journal as aj
import analytics_pseudonym
import healthcheck as hc
import abo_person
import abo_teilen
import abo_inhalt
import abo_treffer
import abo_wortmeldung
import abo_zustellung

# Wie viele gemeldete Dokument-Kennungen ein Abo mitschleppt. Die Liste steht IM
# Abo-Objekt und wird bei jedem Lauf gelesen und geschrieben; ohne Deckel wüchse
# sie über Jahre mit jedem gemeldeten Dokument mit.
GELIEFERT_MAX = 500
# Wie viele Treffer der Rückblick eines Themen-Abos höchstens mitschleppt. Er
# steht IM Abo-Objekt und geht bei jedem Lauf durch Lesen und Schreiben; die
# geteilte Ansicht zeigt ohnehin nur eine Übersicht.
RUECKBLICK_MAX = 50
# Deckel des einmaligen Erst-Rückblicks (langes Fenster, s. _echte_kanten).
ERST_RUECKBLICK_DECKEL = int(os.environ.get("ABO_ERST_RUECKBLICK_DECKEL", "20"))
# Je Abo und Lauf höchstens so viele Dokumente prüfen (Modellkosten).
DECKEL = int(os.environ.get("ABO_LAUF_DECKEL", "8"))
# Rückwärtsfenster der Suche in Tagen.
FENSTER_TAGE = int(os.environ.get("ABO_LAUF_TAGE", "14"))
# Modellaufrufe für Wortmeldungen je Lauf, über ALLE Personen-Abos (ein Aufruf
# je Dokument und Person, s. abo_wortmeldung). Die Bremse hängt am Job, nicht
# an einem einzelnen Lauf. 0 schaltet die Stufe ab: dann gehen alle Funde wie
# bisher mit dem Suchausschnitt raus.
WORTMELDUNG_DECKEL = int(os.environ.get("ABO_WORTMELDUNG_DECKEL", "24"))
# Zeitbudget der Stufe ab Laufbeginn. Der Deckel zählt nur Aufrufe; die Abos
# laufen nacheinander, 24 langsame Aufrufe (bis 180 s) rissen das
# Task-Timeout von 1800 s. Nach 900 s startet kein neuer Aufruf mehr, ein
# laufender endet spätestens 180 s später, der Rest bleibt für Versand und
# Schreiben.
WORTMELDUNG_BUDGET_S = int(os.environ.get("ABO_WORTMELDUNG_BUDGET_S", "900"))
# Dasselbe für den Inhaltsauszug der Themen-Abos (abo_inhalt): ein Aufruf je
# neuem Treffer und Themensatz, über alle Abos. 0 schaltet die Stufe ab, dann
# gehen die Treffer wie bisher mit der Begründung des Urteils raus. Das
# Zeitbudget misst wie das der Wortmeldungen ab Laufbeginn.
INHALT_DECKEL = int(os.environ.get("ABO_INHALT_DECKEL", "40"))
INHALT_BUDGET_S = int(os.environ.get("ABO_INHALT_BUDGET_S", "900"))
DEADMAN_SLUG = "abos"      # Env HC_PING_ABOS
AENDERUNGEN_KEY = "data/personen-aenderungen.json"
# Die zwei Abo-Arten, nach denen das Versand-Ereignis getrennt zählt.
ARTEN = ("thema", "person")


# ---------------------------------------------------------------------------
# Zustell-Zustand — liegt AM ABO, nicht in einem zweiten Speicher
# ---------------------------------------------------------------------------
def zustand(abo: dict) -> dict:
    """Der Zustell-Zustand eines Abos (leer, solange nichts lief).

    Bewusst am Abo statt in einer eigenen Datei: der Store schreibt Abos
    ohnehin per Read-Modify-Write mit Precondition, und ein zweiter Speicher
    könnte gegenüber dem ersten veralten — dann meldete ein gelöschtes Abo
    weiter oder ein neues bekäme fremde Vermerke."""
    return (abo or {}).get("zustellung") or {"geliefert": {}}


def merke_zustellung(abo: dict, doc_ids, jetzt) -> dict:
    """Dokumente als gemeldet vermerken; Zeitpunkt und Tageszähler nachziehen."""
    z = dict(zustand(abo))
    geliefert = dict(z.get("geliefert") or {})
    stempel = jetzt.isoformat()
    for d in doc_ids or ():
        if d:
            geliefert[d] = stempel
    # Gekappt werden die ÄLTESTEN: ein eben gemeldetes Dokument darf nie wieder
    # als neu erscheinen, ein Jahre altes braucht den Platz nicht mehr.
    if len(geliefert) > GELIEFERT_MAX:
        neueste = sorted(geliefert.items(), key=lambda kv: kv[1])[-GELIEFERT_MAX:]
        geliefert = dict(neueste)
    z["geliefert"] = geliefert
    z["letzte_zustellung"] = stempel
    tag = jetzt.date().isoformat()
    zaehler = z.get("zustellungen_heute") or {}
    anzahl = int(zaehler.get("anzahl") or 0) if zaehler.get("datum") == tag else 0
    z["zustellungen_heute"] = {"datum": tag, "anzahl": anzahl + len(list(doc_ids or ()))}
    abo["zustellung"] = z
    return z


# ---------------------------------------------------------------------------
# Themen-Abo: was ist neu und im Gebiet?
# ---------------------------------------------------------------------------
def neue_treffer(abo: dict, treffer) -> list:
    """Treffer, die dieses Abo melden darf: aktiv, im Gebiet, noch nicht gemeldet."""
    if not (abo or {}).get("aktiv", True):
        return []
    gebiet = abo_teilen.normiere_gebiet(abo.get("gebiet"))
    schon = set((zustand(abo).get("geliefert") or {}))
    out = []
    for t in treffer or ():
        tid = (t or {}).get("id")
        if not tid or tid in schon:
            continue
        if not abo_teilen.im_gebiet(t, gebiet):
            continue
        out.append(t)
    return out


def _nachrichten(abo: dict, treffer: list) -> list:
    """Treffer in die Struktur, die `abo_mail.render` erwartet — dieselbe, die
    `abo_zustellung.plane_nachrichten` erzeugt."""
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


def _tt_mm_jjjj(iso) -> str:
    teile = str(iso or "").split("-")
    return f"{teile[2]}.{teile[1]}.{teile[0]}" if len(teile) == 3 else ""


def _fund_betreff(hit: dict) -> str:
    """Ein Titel für die Mail aus einem Treffer des Such-Dienstes.

    Der Such-Dienst liefert KEIN Feld `betreff` — er trägt `label`, `gremium`,
    `sitzungsdatum` und bei Vorlagen die `vorlagennummer`. `abo_mail` liest
    aber `betreff`; ohne diese Übersetzung stand über jedem Protokoll-Fund
    „Ohne Betreff" (an einer echten Mail gesehen, 2026-08-11). Der Aufbau folgt
    dem Dossier: erst das Dokument, dann Gremium und Sitzungstag.
    """
    hit = hit or {}
    label = (hit.get("label") or "").strip()
    gremium = (hit.get("gremium") or "").strip()
    datum = _tt_mm_jjjj(hit.get("sitzungsdatum"))
    vnr = (hit.get("vorlagennummer") or "").strip()

    if gremium or datum:
        rechts = ", ".join(t for t in (gremium, datum) if t)
        return f"{label or 'Sitzungsdokument'}: {rechts}"
    if label:
        return f"{label} ({vnr})" if vnr else label
    return f"Vorlage {vnr}" if vnr else "Neues Dokument"


def _person_doktyp(hit: dict):
    """Die Dokumentart für die Kopfzeile der Mail. Meist das Label des
    Such-Dienstes („Niederschrift", „Protokoll Rat"); beim Protokollauszug ist
    das Label aber sein TOP, und der steht schon im Titel."""
    if (hit or {}).get("rolle") == "protokollauszug":
        return "Protokollauszug"
    return ((hit or {}).get("label") or "").strip() or None


def _person_nachrichten(abo: dict, funde: list, ereignisse: list) -> list:
    """Dasselbe für ein Personen-Abo. Ein Stammdaten-Ereignis hat kein Dokument;
    sein fertiger Satz aus `person_changes` wird zur Begründung.

    `art: "person"` schaltet in `abo_mail` den Wortlaut um: Betreff und Block
    sprechen von einem Namen, nicht von einem Thema.
    """
    aus_funden = [{
        "abo_id": abo["id"],
        # Die stabile Kennung, nicht die Rowid des Such-Dienstes (s.
        # abo_person.GEMELDET_VERSION): sie wird zur Id der Meldung.
        "doc_id": abo_person.fund_kennung(t),
        "art": "person",
        # Beides nur für den Link in der Mail (`abo_mail.ratsmonitor_link`):
        # der Nachname markiert die Nennung im PDF-Viewer, die person_id führt
        # bei einem Fund ohne Dokument ins Dossier.
        "nachname": abo.get("nachname"),
        "person_id": abo.get("person_id"),
        # Der Anlass steht AN der Nachricht, statt ihn später aus der Kennung
        # zu erraten: die Übersicht unterscheidet Fundstelle und Stammdaten.
        "anlass": "dokument",
        # Der Treffer wird ergänzt, nicht ersetzt: `abo_mail._kopfzeile` liest
        # `stadt`/`doktyp`/`datum`, der Titelblock `betreff`.
        "kandidat": dict(t, betreff=_fund_betreff(t),
                         datum=t.get("sitzungsdatum"),
                         doktyp=_person_doktyp(t)),
        # Keine Begründung: Über dem Block steht schon „Nennt: <Name>", und
        # darunter das Zitat. „nennt Abendroth" dazwischen sagt dasselbe ein
        # drittes Mal. Hat das Modell die Wortmeldungen ermittelt
        # (abo_wortmeldung), zeigt die Mail diese statt des Suchausschnitts.
        "themen": [{"abo_id": abo["id"], "titel": abo.get("titel"),
                    "begruendung": None,
                    "fundstelle": t.get("snip"),
                    "wortmeldungen": list(t.get("wortmeldungen") or [])}],
        "still_markieren": [],
    } for t in funde or ()]
    aus_ereignissen = [{
        "abo_id": abo["id"],
        "doc_id": abo_person.ereignis_id(e),
        "art": "person",
        "nachname": abo.get("nachname"),
        "person_id": abo.get("person_id"),
        "anlass": "stammdaten",
        "kandidat": {"id": abo_person.ereignis_id(e),
                     "betreff": "Änderung der Stammdaten",
                     "stadt": e.get("kommune")},
        "themen": [{"abo_id": abo["id"], "titel": abo.get("titel"),
                    "begruendung": e.get("text"), "fundstelle": None}],
        "still_markieren": [],
    } for e in ereignisse or ()]
    return aus_funden + aus_ereignissen


# ---------------------------------------------------------------------------
# Versand
# ---------------------------------------------------------------------------
def _abbestell_link(modul, abo_id: str) -> str:
    basis = (os.environ.get("ABO_BASE_URL") or "").rstrip("/")
    token = getattr(modul, "unsubscribe_token", None)
    if callable(token) and basis:
        return f"{basis}/abbestellen?token={token(abo_id)}"
    return f"{basis}/abbestellen?abo={abo_id}" if basis else ""


def _versende(mail, abo: dict, nachrichten: list, an: str = None) -> bool:
    empfaenger = an or abo.get("email")
    g = mail.render(
        nachrichten, empfaenger=empfaenger,
        unsubscribe_link=lambda aid: _abbestell_link(mail, aid))
    # Der Abzug der Mail (abo_mail.Gerendert) für den Feedback-Knopf.
    abzug = getattr(g, "archiv", None)
    return bool(mail.sende(empfaenger, *g, **({"archiv": abzug} if abzug else {})))


# ---------------------------------------------------------------------------
# Der Lauf
# ---------------------------------------------------------------------------
def lauf(speicher, *, korpus, durchlaufen, suche_person, ereignisse, mail,
         rueckblick_lauf=None, jetzt=None, nur=None, an=None,
         dry_run=False, journal=None, ausschluss=(), wortmeldungen=None,
         inhalte=None) -> dict:
    """Ein vollständiger Zustell-Lauf. Alle Außenkanten kommen als Argumente
    herein, damit der Lauf ohne Netz, Modell und Mailversand prüfbar ist.

    Rückgabe: Bericht mit `abos`, `mails`, `person_mails`, `empfaenger`,
    `dokumente`, `fehler`, `eigen`.

    **`ausschluss` verhindert keine Mail, es zählt nur anders** (SPEC §5.5).
    Ein Abo auf der Eigen-Traffic-Liste wird ganz normal zugestellt — Florian
    will seine Alert-Mails ja sehen. Nur das Versand-Ereignis im Journal lässt
    sie weg, denn es liefert den NENNER zu „X Klicks auf Y versandte Mails",
    und der Zähler filtert den Eigen-Traffic bereits heraus. Der `bericht`
    bleibt davon unberührt: er protokolliert, was tatsächlich rausging.
    """
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    bericht = {"abos": 0, "mails": 0, "person_mails": 0, "dokumente": 0,
               "fehler": []}
    ausschluss = {a for a in (analytics_pseudonym.normiere(x)
                              for x in (ausschluss or ())) if a}
    # Was von oben abzuziehen ist, bevor die Zahl ins Journal geht. Je Art
    # (`thema`/`person`) getrennt, damit Florians Personen-Mail keine
    # Themen-Mail der Kollegin wegzählt.
    eigen = {"mails": 0, "dokumente": 0}
    for art in ARTEN:
        eigen[f"mails_{art}"] = eigen[f"dokumente_{art}"] = 0
    bericht.update({f"dokumente_{art}": 0 for art in ARTEN})
    eigen_empfaenger = {art: set() for art in ARTEN}

    def _vermerke(adresse: str, dokumente: int, art: str) -> None:
        """Eine zugestellte Mail buchen — und merken, ob sie Eigen-Traffic war."""
        empfaenger[art].add(adresse)
        bericht[f"dokumente_{art}"] += dokumente
        # Test-Identitäten (`abnahme-…@`) zählen nie — auch ohne Liste.
        if adresse in ausschluss or analytics_pseudonym.ist_testkonto(adresse):
            eigen["mails"] += 1
            eigen["dokumente"] += dokumente
            eigen[f"mails_{art}"] += 1
            eigen[f"dokumente_{art}"] += dokumente
            eigen_empfaenger[art].add(adresse)
    # Adressen, nicht Mails: zwei Abos derselben Person sind zwei Mails und ein
    # Empfänger. Normiert wie überall, sonst wäre `A@redaktion.example` ein zweiter
    # Redakteur. Die Menge bleibt LOKAL — ins Journal geht nur ihre Größe.
    empfaenger = {art: set() for art in ARTEN}
    # Leer-Signal über den GANZEN Lauf: scheitert jedes Urteil, ist „keine
    # Treffer" gelogen (so lief der Job wochenlang ohne Modell-Backend und
    # meldete „Fehler: 0"). Bewusst nicht je Abo: ein ruhiges Thema mit einem
    # einzigen Kandidaten und einem Timeout soll nicht alarmieren, ein
    # fehlendes Backend trifft ohnehin jedes Abo.
    urteile = {"geprueft": 0, "gescheitert": 0}

    # Dasselbe für die Wortmeldungen der Personen-Abos, samt Memo über alle
    # Abos: zwei Redakteure, die dieselbe Person beobachten, kosten EINEN
    # Aufruf je Dokument.
    wm_stand = abo_wortmeldung.Stand(WORTMELDUNG_DECKEL,
                                     budget_s=WORTMELDUNG_BUDGET_S)
    # Und für die Inhaltsauszüge der Themen-Abos: ein übernommenes Thema kostet
    # keinen zweiten Aufruf je Dokument.
    inhalt_stand = abo_inhalt.Stand(INHALT_DECKEL, budget_s=INHALT_BUDGET_S)

    def _zaehle_urteile(ergebnis: dict) -> None:
        urteile["geprueft"] += int(ergebnis.get("geprueft") or 0)
        urteile["gescheitert"] += int(ergebnis.get("gescheitert") or 0)

    abos = [a for a in speicher.lade_abos() if not a.get("beispiel")]
    if nur:
        abos = [a for a in abos if a.get("id") == nur]
    bestand = None
    events = None

    for abo in abos:
        # Gremien- und Sitzungs-Abos hat ein eigener Job (abo_gremien_lauf):
        # ohne Regel liefen sie hier in den Themen-Zweig, das Urteil gegen
        # nichts, und im schlimmsten Fall ginge eine Themen-Mail ohne Thema raus.
        # Dasselbe gilt für den Storyalarm (storyalarm_abo_lauf).
        if abo.get("typ") in ("gremium", "sitzung", "storyalarm"):
            continue
        bericht["abos"] += 1
        try:
            if abo_person.ist_person_abo(abo):
                # Pausiert heißt still, wie beim Themen-Abo (`faellig`).
                if not abo.get("aktiv", True):
                    continue
                if events is None:
                    events = ereignisse() or []
                treffer = suche_person(abo.get("nachname") or "") or []
                funde = abo_person.neue_funde(abo, treffer)
                zu_melden = funde["mail"]
                # Was hat die Person gesagt? Ein Fund ohne eigenen Beitrag fällt
                # hier aus der Mail (bleibt aber im Rückblick, s. anwenden).
                if wortmeldungen and zu_melden and not dry_run:
                    ergebnisse = wortmeldungen(zu_melden, abo, wm_stand) or {}
                    zu_melden = abo_wortmeldung.anwenden(zu_melden, ergebnisse)
                neue_events = abo_person.neue_ereignisse(abo, events)
                nachrichten = _person_nachrichten(abo, zu_melden, neue_events)
                gesehen = list(funde["ids"]) + [
                    abo_person.ereignis_id(e) for e in neue_events]
                if not nachrichten:
                    # Nichts zu melden. Anwesenheitstreffer trotzdem vermerken,
                    # sonst stünden sie in jedem Lauf erneut als neu im Rückblick.
                    # Ein Umstieg ohne Treffer auch: sonst bliebe das Abo im
                    # Umstieg und schluckte später seinen ersten Fund.
                    if (gesehen or funde.get("umstieg")) and not dry_run:
                        _schreibe_person(speicher, abo, gesehen, funde["rueckblick"], jetzt)
                    continue
                if dry_run:
                    print(f"[dry-run] {abo['titel']}: {len(nachrichten)} Meldung(en)",
                          flush=True)
                    continue
                if not _versende(mail, abo, nachrichten, an):
                    bericht["fehler"].append((abo["id"], "Versand abgelehnt"))
                    continue
                bericht["person_mails"] += 1
                bericht["dokumente"] += len(nachrichten)
                _vermerke(analytics_pseudonym.normiere(an or abo.get("email")),
                          len(nachrichten), "person")
                _schreibe_person(
                    speicher, abo, gesehen, funde["rueckblick"], jetzt,
                    abo_person.meldungen_aus_nachrichten(nachrichten, jetzt))
                continue

            # Themen-Abo
            if not abo_zustellung.faellig(abo, zustand(abo), jetzt):
                continue
            if bestand is None:
                bestand = korpus()
            ergebnis = durchlaufen(abo.get("regel") or {}, bestand) or {}
            _zaehle_urteile(ergebnis)
            gefunden = ergebnis.get("treffer") or []
            treffer = neue_treffer(abo, gefunden)
            # Erster Lauf dieses Abos: einmalig das LANGE Fenster nachholen.
            # Sonst bliebe ein geteiltes Thema, das in den letzten 14 Tagen
            # nichts hat (Sommerpause!), bei den Kollegen dauerhaft leer — und
            # ein leeres Thema sieht wertlos aus, obwohl es Treffer hat.
            # Danach genügt die tägliche Fortschreibung.
            #
            # Das Ergebnis geht AUSSCHLIESSLICH in den Rückblick, nie in den
            # Versand: sonst mailte der erste Lauf eines neuen Abos den Stapel
            # der letzten Monate in einem Rutsch hinaus.
            fuer_rueckblick = gefunden
            if rueckblick_lauf and not abo.get("rueckblick"):
                lang = rueckblick_lauf(abo.get("regel") or {}, bestand) or {}
                _zaehle_urteile(lang)
                fuer_rueckblick = (lang.get("treffer") or []) + gefunden
            if dry_run:
                print(f"[dry-run] {abo['titel']}: {len(treffer)} neu von "
                      f"{len(gefunden)} Treffern", flush=True)
                continue
            # Was steht drin? Nur für die Treffer, die gleich gemailt werden.
            # Sie sind dieselben Objekte wie im Rückblick, der Auszug steht
            # also auch dort.
            if inhalte and treffer:
                try:
                    abo_inhalt.anwenden(treffer, inhalte(treffer, abo, inhalt_stand,
                                                         bestand) or {})
                except Exception as ex:  # noqa: BLE001 - die Mail geht trotzdem
                    print(f"[{abo.get('titel')}] Inhaltsauszug gescheitert: {ex!r}",
                          flush=True)
                    bericht["fehler"].append((abo.get("id"), f"Inhaltsauszug: {ex!r}"))
            # Der Rückblick hängt am FUND, nicht am Versand. Ein geteiltes
            # Thema, das diese Woche nichts Neues hat, soll bei den Kollegen
            # trotzdem seine Trefferliste zeigen — sonst steht es dort leer da
            # und sieht wertlos aus (an einem echten Lauf gesehen).
            if fuer_rueckblick:
                _schreibe_rueckblick(speicher, abo, fuer_rueckblick, jetzt)
            if not treffer:
                continue
            nachrichten = _nachrichten(abo, treffer)
            if not _versende(mail, abo, nachrichten, an):
                # NICHT vermerken: sonst gilt das Dokument als erledigt und
                # wird nie wieder gemeldet.
                bericht["fehler"].append((abo["id"], "Versand abgelehnt"))
                continue
            bericht["mails"] += 1
            bericht["dokumente"] += len(treffer)
            _vermerke(analytics_pseudonym.normiere(an or abo.get("email")),
                      len(treffer), "thema")
            _schreibe_thema(speicher, abo, treffer, jetzt)
        except Exception as ex:  # noqa: BLE001 — ein Abo darf den Lauf nie killen
            print(f"[{abo.get('titel')}] FEHLER: {ex!r}", flush=True)
            bericht["fehler"].append((abo.get("id"), repr(ex)))
    if urteile["geprueft"] and urteile["gescheitert"] >= urteile["geprueft"]:
        bericht["fehler"].append(
            ("lauf", f"alle {urteile['geprueft']} Urteile gescheitert"))
    # Die Mails sind trotzdem raus (mit Suchausschnitt); ohne dieses Signal
    # fiele ein totes Modell-Backend hier niemandem auf.
    if wm_stand.geprueft and wm_stand.gescheitert >= wm_stand.geprueft:
        bericht["fehler"].append(
            ("lauf", f"alle {wm_stand.geprueft} Wortmeldungs-Aufrufe gescheitert"))
    # Ebenso für die Inhaltsauszüge: die Mails gehen mit der Begründung raus.
    if inhalt_stand.geprueft and inhalt_stand.gescheitert >= inhalt_stand.geprueft:
        bericht["fehler"].append(
            ("lauf", f"alle {inhalt_stand.geprueft} Inhalts-Aufrufe gescheitert"))
    # Gesamt ist die Vereinigung, nicht die Summe: wer beide Arten abonniert
    # hat, ist ein Empfänger.
    bericht["empfaenger"] = len(empfaenger["thema"] | empfaenger["person"])
    for art in ARTEN:
        bericht[f"empfaenger_{art}"] = len(empfaenger[art])
        eigen[f"empfaenger_{art}"] = len(eigen_empfaenger[art])
    eigen["empfaenger"] = len(eigen_empfaenger["thema"] | eigen_empfaenger["person"])
    bericht["eigen"] = eigen
    if not dry_run:
        _versand_journal(bericht, journal)
    return bericht


def _versand_journal(bericht: dict, journal=None) -> None:
    """Ein Journal-Objekt je Lauf, auch bei null Zustellungen (SPEC §9.4).

    **Warum auch der leere Lauf schreibt:** „heute nichts zugestellt" ist eine
    Aussage; ein fehlendes Objekt dagegen ist von einem ausgefallenen Job nicht
    zu unterscheiden. Und weil diese Zahl serverseitig entsteht, trägt sie auch
    dann, wenn im Browser jeder Zähler geblockt wird.

    Ein Probelauf schreibt nichts: er verschickt nichts und darf deshalb auch
    keine Zustellung behaupten (der Aufrufer prüft das, s. `lauf`)."""
    eigen = bericht.get("eigen") or {}

    def ohne_eigene(wert: int, schluessel: str) -> int:
        # max(0, …): der Abzug darf nie unter null rutschen, auch wenn ein
        # Aufrufer einen von Hand gebauten Bericht hereinreicht. Eine negative
        # Zustellzahl wäre in jeder Auswertung Gift.
        return max(0, wert - int(eigen.get(schluessel) or 0))

    # Je Art flach neben der Summe: der PostHog-Export lässt nur Skalare durch.
    # `empfaenger` ist KEINE Summe der Arten (eine Adresse mit beiden Arten
    # zählt dort einmal).
    detail = {
        "mails": ohne_eigene(bericht["mails"] + bericht["person_mails"], "mails"),
        "empfaenger": ohne_eigene(bericht["empfaenger"], "empfaenger"),
        "dokumente": ohne_eigene(bericht["dokumente"], "dokumente"),
        "mails_thema": ohne_eigene(bericht["mails"], "mails_thema"),
        "mails_person": ohne_eigene(bericht["person_mails"], "mails_person"),
    }
    for art in ARTEN:
        detail[f"empfaenger_{art}"] = ohne_eigene(
            bericht.get(f"empfaenger_{art}") or 0, f"empfaenger_{art}")
    for art in ARTEN:
        detail[f"dokumente_{art}"] = ohne_eigene(
            bericht.get(f"dokumente_{art}") or 0, f"dokumente_{art}")
    aj.sicher_schreibe("abo-lauf", None, [{"art": "versand", "detail": detail}],
                       journal=journal)


def fortgeschriebener_rueckblick(alt, neue, stand: str) -> dict:
    """Den Rückblick eines Themen-Abos um die Treffer dieses Laufs ergänzen.

    **Warum das nötig ist:** `abo_teilen.geteiltes_abo` zeigt Kollegen die
    Trefferliste des letzten Laufs aus genau diesem Feld. Geschrieben wurde es
    bisher nur, wenn jemand im Browser auf „Rückblick" klickte — ein geteiltes
    Thema, das nie jemand angeklickt hat, stand bei allen anderen ohne einen
    einzigen Treffer da und sah damit wertlos aus.

    **Warum ergänzen und nicht ersetzen:** Der manuelle Rückblick misst 90 Tage
    mit grossem Deckel, dieser Lauf nur die Neuzugänge seit gestern. Ein
    Ersetzen machte aus einer reichen Liste ein „heute nichts" — genau der
    Eindruck, den das Feld vermeiden soll. Die Zähler des manuellen Laufs
    (`tage`, `geprueft`, `kandidaten`) bleiben deshalb stehen.
    """
    alt = dict(alt or {})
    nach_id = {}
    for t in (alt.get("treffer") or []) + list(neue or []):
        tid = (t or {}).get("id")
        schluessel = tid if tid else id(t)
        # Der frischere Eintrag gewinnt: derselbe Vorgang kann inzwischen einen
        # anderen Betreff oder eine neue Begründung tragen. Den Inhaltsauszug
        # behält er (abo_treffer.zusammengefuehrt).
        nach_id[schluessel] = abo_treffer.zusammengefuehrt(nach_id.get(schluessel), t)
    # Gekappt wird am ALTEN Ende; das eben Gefundene darf nie herausfallen.
    alt["treffer"] = list(nach_id.values())[-RUECKBLICK_MAX:]
    alt["status"] = "fertig"
    alt["stand"] = stand
    return alt


def _schreibe_rueckblick(speicher, abo, gefunden, jetzt):
    """Die Fundlage dieses Laufs am Abo festhalten — unabhängig vom Versand."""
    stand = jetzt.isoformat(timespec="seconds")

    def setze(gespeichert):
        gespeichert["rueckblick"] = fortgeschriebener_rueckblick(
            gespeichert.get("rueckblick"), gefunden, stand)
        return gespeichert
    speicher.abo_aendern(abo["id"], setze)
    setze(abo)


def _schreibe_thema(speicher, abo, treffer, jetzt):
    """Den Zustellvermerk setzen. Getrennt vom Rückblick, weil die beiden
    verschiedenen Regeln folgen: der Vermerk erst NACH erfolgreichem Versand
    (sonst ist das Dokument für immer weg), der Rückblick schon beim Fund."""
    def setze(gespeichert):
        merke_zustellung(gespeichert, [t["id"] for t in treffer], jetzt)
        return gespeichert
    speicher.abo_aendern(abo["id"], setze)
    merke_zustellung(abo, [t["id"] for t in treffer], jetzt)


def _schreibe_person(speicher, abo, kennungen, rueckblick_treffer, jetzt,
                     meldungen=()):
    stand = jetzt.isoformat(timespec="seconds")

    def setze(gespeichert):
        abo_person.merke_gemeldet(gespeichert, kennungen)
        abo_person.merke_meldungen(gespeichert, meldungen)
        merke_zustellung(gespeichert, kennungen, jetzt)
        alt = (gespeichert.get("rueckblick") or {}).get("treffer") or []
        gespeichert["rueckblick"] = {
            "status": "fertig", "stand": stand,
            "treffer": (alt + list(rueckblick_treffer or []))[-50:],
        }
        return gespeichert

    speicher.abo_aendern(abo["id"], setze)
    setze(abo)


def lauf_gesund(bericht: dict) -> bool:
    """Ein Lauf ohne Fehler ist gesund — auch ein Lauf ganz ohne Abos.

    „Nichts zu tun" ist der Normalfall an einem ruhigen Tag und darf keinen
    Alarm auslösen; „ein Abo ist gescheitert" dagegen schon, denn dann bleibt
    ein Redakteur ohne seine Meldung."""
    return not bericht.get("fehler")


def deadman(bericht: dict) -> None:
    """Erfolgs-Ping nur bei gesundem Lauf. Kein /fail-Ping: der würde sofort
    alarmieren und die Grace-Zeit aushebeln, die einen einzelnen Aussetzer der
    Gegenstelle abfangen soll."""
    if lauf_gesund(bericht):
        hc.ping_success(DEADMAN_SLUG)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _echte_kanten():
    """Die Außenkanten für den echten Betrieb (Netz, Modell, Mail, Speicher)."""
    import s3util
    import abo_mail
    import abo_store
    import abo_korpus
    import abo_service
    import abo_kandidaten

    speicher = abo_store.aus_env()

    def durchlaufen(regel, alle):
        return abo_service.durchlauf(regel, alle, deckel=DECKEL, tage=FENSTER_TAGE)

    def rueckblick_lauf(regel, alle):
        """Einmalig je Abo: das lange Fenster für den ersten Rückblick.

        Der Deckel ist bewusst NIEDRIGER als der des Knopfs im Browser
        (`abo_service.RUECKBLICK_DECKEL`): Dort wartet ein Mensch auf ein
        vollständiges Bild, hier füllt eine Nachtarbeit eine Übersichtsliste.
        Zwanzig Treffer zeigen einem Kollegen genauso gut, worum es geht — und
        begrenzen die Modellkosten, falls jemand an einem Tag ein Dutzend
        Themen anlegt."""
        return abo_service.durchlauf(regel, alle, deckel=ERST_RUECKBLICK_DECKEL,
                                     tage=abo_service.RUECKBLICK_TAGE)

    def suche_person(nachname):
        if not nachname:
            return []
        return abo_kandidaten.fts_suche(nachname)

    def ereignisse():
        daten = s3util.get_json(s3util.get_client(), AENDERUNGEN_KEY, default={})
        return (daten or {}).get("aenderungen") or []

    def wortmeldungen(hits, abo, stand):
        # llm=None: `llm.complete_json` mit dem Paar der Stelle `wortmeldung`.
        return abo_wortmeldung.fuer_funde(hits, abo, stand,
                                          volltexte=abo_korpus.volltexte)

    def inhalte(treffer, abo, stand, bestand):
        """Der Treffer trägt keine `text_keys`; die stehen am Kandidaten im
        Bestand. Vorlage und Anlagen zusammen, wie im Urteil."""
        keys = {k["id"]: k.get("text_keys") or [] for k in bestand or []
                if k.get("id") in {t.get("id") for t in treffer}}

        def volltexte(ids):
            texte = abo_korpus.volltexte([k for i in ids for k in keys.get(i, [])])
            return {i: "\n\n".join(texte.get(k) or "" for k in keys.get(i, [])).strip()
                    for i in ids}
        # llm=None: `llm.complete_json` mit dem Paar der Stelle `inhalt`.
        return abo_inhalt.fuer_treffer(treffer, abo, stand, volltexte=volltexte)

    return (speicher, abo_korpus.alle_kandidaten, durchlaufen, suche_person,
            ereignisse, abo_mail, rueckblick_lauf, wortmeldungen, inhalte)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Periodischer Zustell-Lauf für alle Abos.")
    p.add_argument("--dry-run", action="store_true", help="nichts senden, nichts vermerken")
    p.add_argument("--nur", metavar="ABO_ID", help="nur dieses Abo")
    p.add_argument("--an", metavar="ADRESSE",
                   help="Empfänger überschreiben (Testlauf, z.B. Test-Postfach)")
    return p.parse_args(argv)


def main(argv=None):
    import s3util  # lokal wie in `_echte_kanten`: kein Netz beim Import der Tests

    args = parse_args(argv)
    (speicher, korpus, durchlaufen, suche_person, ereignisse, mail,
     rueckblick_lauf, wortmeldungen, inhalte) = _echte_kanten()
    print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] Abo-Zustell-Lauf"
          f"{' [DRY-RUN]' if args.dry_run else ''}"
          f"{' [an ' + args.an + ']' if args.an else ''}", flush=True)
    bericht = lauf(speicher, korpus=korpus, durchlaufen=durchlaufen,
                   suche_person=suche_person, ereignisse=ereignisse, mail=mail,
                   rueckblick_lauf=rueckblick_lauf, wortmeldungen=wortmeldungen,
                   inhalte=inhalte,
                   nur=args.nur, an=args.an, dry_run=args.dry_run,
                   ausschluss=analytics_pseudonym.ausschluss_liste(
                       s3util._ENV.get("ANALYTICS_AUSSCHLUSS_EMAILS", "")))
    print(f"Abos: {bericht['abos']} | Mails: {bericht['mails']} Themen, "
          f"{bericht['person_mails']} Personen | Dokumente: {bericht['dokumente']} | "
          f"Fehler: {len(bericht['fehler'])}", flush=True)
    for aid, meldung in bericht["fehler"]:
        print(f"  FEHLER {aid}: {meldung}", flush=True)
    if not args.dry_run and not args.an:
        deadman(bericht)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
