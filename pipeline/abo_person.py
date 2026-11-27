#!/usr/bin/env python3
"""„Person beobachten" — der zweite Abo-Typ (Paket C2).

Ein Themen-Abo beobachtet einen Sachverhalt, ein Personen-Abo einen Menschen.
Technisch liegen beide im selben Speicher und derselben Abo-Liste; sie
unterscheiden sich am Feld `typ`. Alt-Abos ohne das Feld sind Themen-Abos —
deshalb fragt `ist_person_abo` positiv und nicht negativ.

**Zwei Auslöser, zwei Quellen:**

1. *Ein neues Dokument nennt den Namen.* Kommt aus der Volltextsuche, begrenzt
   auf die Kommunen der Person. Die Treffer werden mit derselben Heuristik wie
   im Dossier in inhaltliche Nennung und reine Anwesenheitsliste getrennt
   (`fundstellen.py`, Zwilling von `frontend/lib/fundstellen.ts`).
   **Anwesenheit mailt NICHT.** Wer in einer Sitzung anwesend war, ist keine
   Nachricht — eine Mail dafür wäre nach zwei Wochen der Grund, das Abo wieder
   abzubestellen. Im Rückblick steht sie trotzdem, denn manchmal ist genau das
   die Frage („war er da, als das beschlossen wurde?").

2. *Die Stammdaten haben sich geändert.* Kommt aus
   `data/personen-aenderungen.json`, das der wöchentliche Personen-Lauf
   schreibt (`person_changes.py`). Fraktionswechsel, neues oder beendetes
   Gremium, Vorsitz, ausgeschieden.

Reine Logik, kein Netz und kein Speicher — genau wie `abo_zustellung`.
"""
import uuid
import hashlib
import datetime

import fundstellen
import abo_zustellung

# Wie viele bereits gemeldete Kennungen ein Abo mitschleppt. Die Liste steht IM
# Abo-Objekt und wird bei jedem Lauf gelesen und geschrieben; ohne Deckel wüchse
# sie über Jahre mit jedem Dokument mit. 500 decken den Rückblick-Horizont
# mehrfach ab, und ein Dokument, das 500 Treffer zurückliegt, taucht nicht
# wieder als „neu" auf.
GEMELDET_MAX = 500

# Version der Kennungen in `gemeldet`. 1 (Alt-Abos ohne Feld) = FTS-Rowid, die
# der nächtliche Neuaufbau des Suchindex (build_fulltext_db --rebuild) jede
# Nacht neu vergibt; dieselbe Vorlage kam damit zehn Tage in Folge als „neu".
# 2 = Sidecar-Key `<slug>/text/<doc_id>.txt`, abgeleitet aus dem PDF-Pfad und
# damit stabil (s. `fund_kennung`).
GEMELDET_VERSION = 2

# Ab wie vielen NEUEN inhaltlichen Nennungen in EINEM Lauf keine Mail mehr
# rausgeht. Der Deckel unterscheidet Nachrichtenlage von Bestandsänderung:
# eine Person wird in einer Woche nicht 25-mal neu in Ratsunterlagen genannt,
# aber ein Archiv-Import spült auf einen Schlag hunderte Alt-Fundstellen in die
# Volltextsuche — und die sind aus dem Suchtreffer nicht als alt erkennbar
# (die FTS-Zeile einer Vorlage trägt kein Datum, s. build_fulltext_db).
#
# Ein Sprung wird trotzdem VERMERKT: alles gilt als gemeldet und steht im
# Rückblick. Sonst käme derselbe Schwall beim nächsten Lauf wieder — und der
# Folgelauf soll genau das Frische melden, nicht nochmal das Archiv.
# Dieselbe Haltung wie `pending_protocols.alerts_due`: im Zweifel schweigen,
# denn eine Mail mit 500 Fundstellen von 2021 kostet das Abo den Abonnenten.
MAIL_DECKEL = 25

# Wie viele Meldungen ein Abo als lesbare Kurzfassung mitschleppt. Sie sind
# allein für die Übersicht „wen beobachte ich" da; alles Ältere steht im
# Rückblick. Zehn reichen für den Satz „3 neue Nennungen, zuletzt am …" und
# halten das Abo-Objekt klein — es wird bei jedem Lauf ganz gelesen und
# geschrieben.
MELDUNGEN_MAX = 10


def ist_person_abo(abo) -> bool:
    """Positiv gefragt, weil Alt-Abos gar kein `typ`-Feld haben."""
    return (abo or {}).get("typ") == "person"


def normiere_ausloeser(roh) -> dict:
    """Die zwei Auslöser als sauberes Paar aus echten Booleans.

    Bewusst FEHLEND heißt aus: die Angabe kommt aus zwei Ankreuzfeldern, und
    ein nicht angekreuztes Feld schickt der Browser gar nicht erst mit.
    """
    roh = roh if isinstance(roh, dict) else {}
    return {"dokumente": bool(roh.get("dokumente")),
            "stammdaten": bool(roh.get("stammdaten"))}


def neues_person_abo(daten: dict, email: str, rhythmus: str) -> dict:
    """Ein Personen-Abo aus den Angaben des Dossiers."""
    daten = daten or {}
    nachname = (daten.get("nachname") or "").strip()
    ausloeser = daten.get("ausloeser") or {}
    return {
        "id": uuid.uuid4().hex[:12],
        "typ": "person",
        "titel": (daten.get("name") or nachname or "Person").strip()[:80],
        "person_id": (daten.get("person_id") or "").strip(),
        "nachname": nachname,
        # Kommunen-NAMEN wie im Personen-Index („Stadt Norden"), keine Facetten.
        "kommunen": [k for k in (daten.get("kommunen") or []) if k],
        "ausloeser": {"dokumente": bool(ausloeser.get("dokumente")),
                      "stammdaten": bool(ausloeser.get("stammdaten"))},
        "email": email,
        "rhythmus": rhythmus,
        "aktiv": True,
        "erstellt": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"),
        "gemeldet": [],
        "gemeldet_version": GEMELDET_VERSION,
        "rueckblick": None,
    }


def pruefe_person_eingaben(daten, email: str, rhythmus: str) -> str:
    """Rückgabe: Fehlertext oder leerer String."""
    daten = daten if isinstance(daten, dict) else {}
    if not (daten.get("person_id") or "").strip():
        return "Es fehlt die Person, die beobachtet werden soll."
    if not (daten.get("nachname") or "").strip():
        return "Es fehlt der Nachname, nach dem gesucht wird."
    a = daten.get("ausloeser") or {}
    if not (a.get("dokumente") or a.get("stammdaten")):
        return ("Bitte mindestens einen Auslöser wählen: neue Dokumente oder "
                "Änderungen der Stammdaten.")
    if "@" not in (email or "") or "." not in (email or "").split("@")[-1]:
        return "Bitte eine gültige E-Mail-Adresse angeben."
    # Der Rhythmus wird am Endpunkt normiert (abo_zustellung.normiere_rhythmus)
    # und kann hier deshalb nicht mehr falsch sein.
    return ""


# ---------------------------------------------------------------------------
# Auslöser 1: neue Dokumente
# ---------------------------------------------------------------------------
def fund_kennung(hit: dict) -> str:
    """Die stabile Kennung eines Suchtreffers: sein Sidecar-Key.

    Zwilling von `abo_kandidaten.text_key_aus_hit` (hier dupliziert, damit
    dieses Modul ohne Netz-Konfiguration importierbar bleibt). NIE `hit["id"]`:
    das ist die FTS-Rowid, s. GEMELDET_VERSION. Ohne slug/doc_id gibt es keine
    Kennung; ein Rückfall auf die Rowid brächte den Fehler zurück."""
    hit = hit or {}
    slug, doc_id = hit.get("slug"), hit.get("doc_id")
    return f"{slug}/text/{doc_id}.txt" if slug and doc_id else ""


def neue_funde(abo: dict, treffer: list, *, mail_deckel: int = None) -> dict:
    """Treffer der Volltextsuche -> `{mail, rueckblick, ids, umstieg}`.

    `mail` sind die inhaltlichen Nennungen (die einzigen, die eine Mail wert
    sind), `rueckblick` alle neuen Treffer inklusive Anwesenheit, `ids` das,
    was anschließend als gemeldet vermerkt wird — auch die Anwesenheitstreffer,
    sonst stünden sie in jedem Lauf erneut als neu im Rückblick.

    Übersteigt die Zahl der inhaltlichen Nennungen `mail_deckel`
    (s. MAIL_DECKEL), bleibt `mail` leer: das ist ein Index-Sprung, keine
    Nachrichtenlage. `rueckblick` und `ids` sind davon unberührt — der Schwall
    ist damit sichtbar, gilt als abgearbeitet und wiederholt sich nicht.

    Mehrere Treffer desselben Dokuments sind EIN Fund (der erste gewinnt): ein
    Protokoll, das den Namen dreimal nennt, ist eine Nachricht, keine drei.

    `umstieg`: ein Alt-Abo (Kennungen noch Rowids, s. GEMELDET_VERSION) meldet
    in diesem Lauf keine Dokumente, sondern vermerkt alles Gefundene still.
    Die alten Rowids lassen sich keinem Dokument mehr zuordnen; ohne den
    Umstieg käme der ganze Bestand noch einmal als „neu".
    """
    abo = abo or {}
    if not (abo.get("ausloeser") or {}).get("dokumente"):
        return {"mail": [], "rueckblick": [], "ids": [], "umstieg": False}
    umstieg = (abo.get("gemeldet_version") or 1) < GEMELDET_VERSION
    kommunen = {k for k in (abo.get("kommunen") or [])}
    gemeldet = set(abo.get("gemeldet") or [])
    neu, kennungen = [], []
    for t in treffer or ():
        kennung = fund_kennung(t)
        if not kennung or kennung in gemeldet or kennung in kennungen:
            continue
        # Ohne erfasste Kommunen wird NICHT gefiltert: ein Profil ohne Kommune
        # soll nicht stumm bleiben. Mit Kommunen ist die Begrenzung Pflicht —
        # Nachnamen sind nicht eindeutig, sonst meldete das Abo jeden
        # gleichnamigen Menschen im Landkreis.
        if kommunen and t.get("stadt") not in kommunen:
            continue
        neu.append(t)
        kennungen.append(kennung)
    if umstieg:
        print(f"[abo-person] Umstieg auf stabile Kennungen: {len(kennungen)} "
              f"Fundstellen für '{abo.get('nachname')}' vermerkt, nicht gemailt.",
              flush=True)
        return {"mail": [], "rueckblick": [], "ids": kennungen, "umstieg": True}
    inhalt, _anwesenheit = fundstellen.teile_funde(neu, abo.get("nachname") or "")
    deckel = MAIL_DECKEL if mail_deckel is None else mail_deckel
    if deckel and len(inhalt) > deckel:
        print(f"[abo-person] Index-Sprung: {len(inhalt)} neue Nennungen für "
              f"'{abo.get('nachname')}' (Deckel {deckel}) — vermerkt, "
              f"nicht gemailt.", flush=True)
        inhalt = []
    return {"mail": inhalt, "rueckblick": neu, "ids": kennungen, "umstieg": False}


def merke_gemeldet(abo: dict, kennungen) -> None:
    """Kennungen als gemeldet vermerken (dedupliziert, auf GEMELDET_MAX gekappt).

    Gekappt werden die ÄLTESTEN: ein frisch gemeldetes Dokument darf nie wieder
    als neu erscheinen, ein Jahre altes braucht den Platz nicht mehr."""
    bestand = list(abo.get("gemeldet") or [])
    gesehen = set(bestand)
    for k in kennungen or ():
        if k and k not in gesehen:
            gesehen.add(k)
            bestand.append(k)
    abo["gemeldet"] = bestand[-GEMELDET_MAX:]
    # Auch bei leerer Liste: ein Abo ohne heutige Treffer ist trotzdem
    # umgestiegen, sonst verschluckte der Umstieg später seinen ersten Fund.
    abo["gemeldet_version"] = GEMELDET_VERSION


def meldungen_aus_nachrichten(nachrichten, jetzt) -> list:
    """Kurzfassung dessen, was gerade gemailt wurde — für die Übersicht.

    `gemeldet` hält nur Kennungen; daraus lässt sich kein Satz bauen. Hier
    steht, was ein Mensch lesen kann: Titel, Anlass, Ort.

    Festgehalten wird der ZUSTELL-Zeitpunkt, nicht ein Dokumentdatum. Ein
    Stammdaten-Ereignis hat gar keins (`person_changes` datiert nur die Datei,
    nicht die Änderung), und für den Leser zählt ohnehin, wann er davon
    erfahren hat.
    """
    stand = jetzt.isoformat(timespec="seconds")
    meldungen = []
    for n in nachrichten or ():
        n = n or {}
        kandidat = n.get("kandidat") or {}
        thema = (n.get("themen") or [{}])[0] or {}
        meldungen.append({
            "id": n.get("doc_id"),
            "art": n.get("anlass") or "dokument",
            "titel": (kandidat.get("betreff") or "").strip() or "Neues Dokument",
            # Nur Stammdaten-Ereignisse tragen einen fertigen Satz („Neu im
            # Gremium …"). Bei Dokumenten steht das Zitat im Rückblick, nicht
            # hier — die Übersicht zeigt einen Einzeiler, keine Fundstelle.
            "text": thema.get("begruendung") or None,
            # Was die Person gesagt hat, als Einzeiler. Eigenes Feld, damit
            # die Ansichten es als KI-Text kennzeichnen können (`text` ist der
            # fertige Satz eines Stammdaten-Ereignisses, von Menschen gebaut).
            "zusammenfassung": meldungstext(thema.get("wortmeldungen")) or None,
            # Der Weg zurück ins Dokument: die Kennung ist keine Vorlagen-Id,
            # also springt das Dossier wie die Mail in den PDF-Viewer, an den
            # Beleg der Wortmeldung oder sonst an den Suchausschnitt
            # (frontend/lib/meldungen.meldungsZiel).
            "pdf_view_url": kandidat.get("pdf_view_url") or None,
            "stelle": (_erster_beleg(thema.get("wortmeldungen"))
                       or kandidat.get("snip") or None),
            "stadt": kandidat.get("stadt"),
            "gemeldet_am": stand,
        })
    return meldungen


def _erster_beleg(wortmeldungen) -> str:
    for w in wortmeldungen or ():
        if (w or {}).get("zitat"):
            return str(w["zitat"])
    return ""


def meldungstext(wortmeldungen) -> str:
    """Einzeiler für die Übersicht aus der ersten Wortmeldung: „<TOP>:
    <Zusammenfassung>" (ohne TOP nur die Zusammenfassung). "" ohne Wortmeldung."""
    erste = (wortmeldungen or [None])[0] or {}
    satz = (erste.get("zusammenfassung") or "").strip()
    if not satz:
        return ""
    top = (erste.get("top") or "").strip()
    text = f"{top}: {satz}" if top else satz
    return text if len(text) <= 300 else text[:299].rstrip() + "…"


def merke_meldungen(abo: dict, meldungen) -> None:
    """Meldungen ans Abo hängen, auf MELDUNGEN_MAX gekappt (jüngste bleiben)."""
    bestand = list(abo.get("meldungen") or [])
    bestand.extend(m for m in (meldungen or ()) if m)
    abo["meldungen"] = bestand[-MELDUNGEN_MAX:]


# ---------------------------------------------------------------------------
# Auslöser 2: Stammdaten-Änderungen
# ---------------------------------------------------------------------------
def ereignis_id(ereignis: dict) -> str:
    """Stabile Kennung eines Änderungs-Ereignisses.

    Der Wochenlauf ERSETZT `personen-aenderungen.json`. Ein Abo-Lauf, der öfter
    läuft als wöchentlich, sähe dieselbe Änderung sonst mehrfach. Gehasht wird
    der inhaltliche Kern, nicht der fertige Text — sonst brächte schon eine
    umformulierte Meldung dieselbe Änderung erneut."""
    e = ereignis or {}
    roh = "|".join(str(e.get(k) or "") for k in
                   ("typ", "person_id", "kommune", "gremium", "alt", "neu"))
    return "ev:" + hashlib.sha256(roh.encode("utf-8")).hexdigest()[:16]


def neue_ereignisse(abo: dict, ereignisse) -> list:
    """Die noch nicht gemeldeten Stammdaten-Ereignisse dieser Person."""
    abo = abo or {}
    if not (abo.get("ausloeser") or {}).get("stammdaten"):
        return []
    pid = abo.get("person_id")
    gemeldet = set(abo.get("gemeldet") or [])
    return [e for e in (ereignisse or ())
            if e.get("person_id") == pid and ereignis_id(e) not in gemeldet]
