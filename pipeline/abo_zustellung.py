"""Wer bekommt wann welche Meldung — reine Entscheidungslogik, kein Versand.

Die Regeln hier sind unscheinbar und tragen trotzdem das Vertrauen des
Redakteurs: eine Doppelmeldung wirkt wie ein Fehler, eine ausgebliebene
Meldung ist einer.

Doppeltreffer (ein Dokument passt zu mehreren Themen desselben Nutzers) werden
zu EINER Nachricht zusammengefasst, die alle betroffenen Themen nennt. Das
Dokument wird dabei einem Gewinner-Abo zugeordnet, weil Rhythmus und
Tagesdeckel am Abo hängen. Zwei Fallen dabei, beide real:

1. Der Gewinner darf nur unter den Abos gesucht werden, die auch zustellen
   können - ein pausiertes oder am Tagesdeckel angekommenes Abo würde das
   Dokument sonst "gewinnen", nichts verschicken, und die übrigen Abos hätten
   es still als erledigt vermerkt. Das Dokument wäre für immer weg.
2. Markiert werden die übrigen Abos erst NACH erfolgreichem Versand. Andernfalls
   verliert ein Absturz zwischen Markierung und Versand das Dokument lautlos.
"""

import datetime

# Seit 2026-08-11 gibt es nur noch zwei Rhythmen (Entscheidung Florians).
# "sofort" ist ersatzlos raus: es gab dafür nie einen Auslöser im Minutentakt,
# der periodische Lauf geht einmal am Tag (6:30 Berlin). Ein Abo, das "sofort"
# versprach, aber frühestens am nächsten Morgen meldete, war ein falsches
# Versprechen. Alt-Abos tragen den Wert weiter im Speicher — `normiere_rhythmus`
# fängt sie ab, statt sie zu migrieren (ein Schreiblauf über fremde Abos ist
# das größere Risiko als eine Zeile Übersetzung).
RHYTHMEN = ("taeglich", "woechentlich")
_RANG = {"taeglich": 0, "woechentlich": 1}
MAX_ZUSTELLUNGEN_JE_TAG = 10


def normiere_rhythmus(wert) -> str:
    """Jeder Eingabewert auf einen der beiden gültigen Rhythmen.

    Alles Unbekannte (auch das abgeschaffte "sofort" und ein fehlendes Feld)
    wird "taeglich" — nie "woechentlich": ein Abo soll im Zweifel zu oft
    melden, nicht zu selten.
    """
    wert = (wert or "").strip() if isinstance(wert, str) else ""
    return wert if wert in RHYTHMEN else "taeglich"


def _dt(wert):
    if isinstance(wert, datetime.datetime):
        return wert
    return datetime.datetime.fromisoformat(str(wert).replace("Z", "+00:00"))


def faellig(abo: dict, state: dict, jetzt) -> bool:
    """Ist für dieses Abo jetzt ein Versand fällig?

    Beide Rhythmen messen ab der letzten Zustellung, nicht ab einer festen
    Uhrzeit: ein Tagesdigest soll ungefähr 24 Stunden abdecken, auch wenn ein
    Lauf ausgefallen ist.
    """
    if not abo.get("aktiv", True):
        return False
    rhythmus = normiere_rhythmus(abo.get("rhythmus"))
    letzte = (state or {}).get("letzte_zustellung")
    if not letzte:
        return True
    stunden = (_dt(jetzt) - _dt(letzte)).total_seconds() / 3600
    return stunden >= (24 if rhythmus == "taeglich" else 168)


def rest_kontingent(state: dict, jetzt, *, deckel: int = MAX_ZUSTELLUNGEN_JE_TAG) -> int:
    """Wie viele Dokumente darf dieses Abo heute noch namentlich melden?"""
    zaehler = (state or {}).get("zustellungen_heute") or {}
    heute = _dt(jetzt).date().isoformat()
    if zaehler.get("datum") != heute:
        return deckel
    return max(0, deckel - int(zaehler.get("anzahl") or 0))


def bereits_geliefert(state: dict, doc_id: str) -> bool:
    return doc_id in ((state or {}).get("geliefert") or {})


def plane_nachrichten(treffer: list, abos: dict, states: dict, jetzt) -> list:
    """Aus Einzeltreffern die tatsächlich zu versendenden Nachrichten bauen.

    `treffer` = [{"abo_id", "doc_id", "kandidat", "urteil"}]. Rückgabe: eine
    Nachricht je Dokument mit allen betroffenen Themen; `still_markieren` sind
    die Abos, die das Dokument nach erfolgreichem Versand als erledigt
    vermerken - NICHT vorher.
    """
    je_dokument = {}
    for t in treffer:
        je_dokument.setdefault(t["doc_id"], []).append(t)

    kontingent = {aid: rest_kontingent(states.get(aid), jetzt) for aid in abos}
    nachrichten = []
    for doc_id, gruppe in je_dokument.items():
        offen = [t for t in gruppe
                 if not bereits_geliefert(states.get(t["abo_id"]), doc_id)]
        if not offen:
            continue
        versandfaehig = [
            t for t in offen
            if faellig(abos[t["abo_id"]], states.get(t["abo_id"]), jetzt)
            and kontingent.get(t["abo_id"], 0) > 0]
        if not versandfaehig:
            continue
        versandfaehig.sort(
            key=lambda t: (_RANG[normiere_rhythmus(abos[t["abo_id"]].get("rhythmus"))],
                           -float(t["urteil"].get("konfidenz") or 0)))
        gewinner = versandfaehig[0]
        kontingent[gewinner["abo_id"]] -= 1
        nachrichten.append({
            "abo_id": gewinner["abo_id"],
            "doc_id": doc_id,
            "kandidat": gewinner["kandidat"],
            "themen": [{"abo_id": t["abo_id"],
                        "titel": abos[t["abo_id"]].get("titel"),
                        "begruendung": t["urteil"].get("begruendung"),
                        "fundstelle": t["urteil"].get("fundstelle")}
                       for t in offen],
            "still_markieren": [t["abo_id"] for t in offen
                                if t["abo_id"] != gewinner["abo_id"]],
        })
    return nachrichten


def buendle_je_nutzer(nachrichten: list, abos: dict) -> dict:
    """Nachrichten nach Nutzer gruppieren — eine Mail statt fünf."""
    out = {}
    for n in nachrichten:
        besitzer = abos[n["abo_id"]].get("email")
        out.setdefault(besitzer, []).append(n)
    return out
