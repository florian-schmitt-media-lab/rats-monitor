#!/usr/bin/env python3
"""Sitzungstermine UND Sitzungsergebnisse der Beratungsfolge nachtragen.

**Warum es dieses Modul gibt.** Die Beratungsfolge sagt einer Redakteurin, durch
welche Gremien eine Vorlage läuft — nützlich wird sie erst mit dem Termin
("steht am 27.08. im Ausschuss für Stadtentwicklung"). Drei der fünf
RIS-Familien liefern den Termin in derselben Quelle wie den Gremiumsnamen; der
Adapter liest ihn dort einfach mit. Bei OParl geht das nicht:

- **RIM** hängt an den Beratungsschritt eine `meeting`-URL, aber
  kein Datum. Das Datum steht am Meeting.
- **cc-eGov** nennt am Beratungsschritt WEDER Termin NOCH Sitzung.
  Die Verbindung existiert nur umgekehrt: die Tagesordnung einer Sitzung nennt
  die consultation. Und sie tut das erst NACH der Sitzung.

Der Adapter schreibt deshalb zwei Join-Schlüssel an jeden OParl-Beratungsschritt
(`_consultation`, `_meeting`, s. `adapter_oparl.paper_to_record`). Dieses Modul
löst sie gegen drei Karten auf:

1. **URL-Karte** (`adapter_oparl.termin_map`) aus den rohen Meetings — deckt
   vergangene Sitzungen ab, sobald die Quelle die consultation-Referenz am
   Tagesordnungspunkt nachträgt.
2. **Tagesordnungs-Karte** (`termine_aus_tagesordnung`) aus `data/sitzungen.json`
   — deckt KÜNFTIGE Sitzungen ab, die der Kalender-Job erfasst hat. Genau die
   Fälle, die Weg 1 bei cc-eGov strukturell nicht sieht.
3. **TOP-Namen-Karte** (`termine_aus_meetings`) aus denselben rohen Meetings —
   schließt die Lücke DAZWISCHEN: bei cc-eGov trägt die consultation-Referenz
   erst nach der Nachbereitung, an frischen Sitzungen fehlt sie durchgehend
   (gemessen: an den jüngsten Sitzungen keine einzige Referenz). Der TOP-Name
   ist dort wörtlich der Betreff der Vorlage — dieselbe Brücke, die der
   Kalender-Job schon nutzt, über `top_verknuepfung`.
4. **Beleg-Karte** (`termine_aus_fundstellen`) aus `data/protokoll-index.json` —
   kein Plan, sondern ein Nachweis: dort liegt je Vorlage der Protokollabschnitt
   mit Gremium und Sitzungsdatum. Sie deckt als einzige den Fall MEHRERER
   Stationen desselben Gremiums ab (vertagt, danach entschieden), an dem die
   Wege 2 und 3 grundsätzlich aussteigen, und sie reicht weiter zurück als
   `HORIZONT_TAGE`.

5. **Ergebnis-Karte** (`adapter_oparl.ergebnis_map`) aus denselben rohen
   Meetings — kein Termin, sondern das, was in der Sitzung herauskam. Die
   OParl-`consultation` kennt kein Ergebnisfeld, `agendaItem.result` schon
   ("ungeändert beschlossen", "vertagt"). Ein cc-eGov-Portal stand deshalb mit
   Tausenden Stationen ohne ein einziges Label da, und im Explorer standen zwei
   Stationen desselben Gremiums ununterscheidbar untereinander.
   Gefüllt wird additiv (`beratungsergebnisse.fuelle_ergebnisse`); das Label
   speist außerdem ohne Modellaufruf die Status-Pille der Vorlagenseite
   (`build_beschluss_status`, Stufe `beratungsfolge`).

**Was auch damit nicht geht:** Der Verwaltungsausschuss tagt
nichtöffentlich; die Quelle veröffentlicht dazu weder Sitzung noch Termin (auch
die RIS-Oberfläche zeigt die VA-Zeile ohne Datum). Diese Stationen bleiben leer,
und das ist die Wahrheit der Quelle, kein Erfassungsfehler.

Die Auflösung läuft NICHT im stündlichen Lauf (der kennt beim Erfassen nur, was
das RIS gerade freigegeben hat), sondern nachts im Rebuild-Job — nach demselben
Muster wie die Index-Heilung: die Sidecars sind die Wahrheit, geheilt wird
nachts. Eine erst Wochen später freigegebene Tagesordnung trägt den Termin so
von selbst nach.
"""
import os
import json
import argparse
from datetime import date, timedelta
import re

import beratungsergebnisse
import s3util
import s3index
import s3sitzungen
import adapter_oparl
import adapter_session
import time
import top_verknuepfung as TV
import protokollauszug

# "Sitzung des Kreistages des Landkreises Osnabrück" -> "Kreistages des …".
# Nur das erste Vorkommen, und nur am Anfang: der Rest des Namens kann selbst
# ein "des" tragen.
_SITZUNG_PREFIX = re.compile(r"^\s*Sitzung\s+(?:des|der)\s+", re.I)


def gremium_key(name) -> str:
    """Vergleichsschlüssel eines Gremiumsnamens (nur für den Kalender-Weg).

    Die beiden Artefakte schreiben denselben Namen verschieden: `sitzungen.json`
    übernimmt den Sitzungsnamen der Quelle ("Sitzung des Kreisausschusses"), die
    Beratungsfolge den blanken Gremiumsnamen. Angeglichen wird nur, was sicher
    dasselbe meint: Präfix weg, Kleinschreibung, Leerraum zusammengezogen.
    Bewusst KEINE Genitiv-/Fuzzy-Heuristik — was nicht sicher passt, bekommt
    lieber kein Datum.
    """
    n = _SITZUNG_PREFIX.sub("", str(name or ""))
    return " ".join(n.split()).casefold()


def termine_aus_tagesordnung(sitzungen) -> dict:
    """`data/sitzungen.json` -> Karte `(vorlage_id, gremium_key) -> Termin`.

    Grundlage sind die vom Kalender-Job aufgelösten Tagesordnungspunkte
    (`tops[].vorlage_id`). Ein Paar, das auf MEHRERE Termine zeigt, fällt raus:
    dieselbe Vorlage kann im selben Gremium zweimal beraten werden (1./2.
    Lesung), und dann sagt der Gremiumsname nicht, welcher Termin gemeint ist.
    Dieselbe Regel wie bei der TOP-Verknüpfung: bei Mehrdeutigkeit kein Treffer.

    Rein und netzfrei.
    """
    treffer = {}
    for s in sitzungen or ():
        if not isinstance(s, dict):
            continue
        tag, gremium = s.get("sitzungsdatum"), s.get("gremium")
        if not tag or not gremium:
            continue
        tag = str(tag)[:10]
        gk = gremium_key(gremium)
        for top in s.get("tops") or ():
            vid = (top or {}).get("vorlage_id") if isinstance(top, dict) else None
            if vid:
                treffer.setdefault((vid, gk), set()).add(tag)
    return {k: next(iter(v)) for k, v in treffer.items() if len(v) == 1}


def _gremien_des_meetings(meeting: dict, orgmap: dict) -> list:
    """Vergleichsschlüssel der Gremien EINER Sitzung.

    Bewusst je Organisation einen Schlüssel und NICHT den Sitzungsnamen: der
    trägt Genitiv und Sitzungszähler ("Sitzung des Rates der Stadt Musterstadt
    (12)"), die Beratungsfolge nennt dagegen das Gremium ("Rat der Stadt
    Musterstadt") — und zwar aus derselben orgmap (s. `paper_to_record`). Eine
    gemeinsame Sitzung zweier Gremien bekommt beide Schlüssel; der Sitzungsname
    ist nur der Rückfall, wenn die Quelle keine Organisation nennt.
    """
    namen = [(orgmap or {}).get(o) for o in (meeting.get("organization") or ())]
    namen = [n for n in namen if n]
    return [gremium_key(n) for n in (namen or [meeting.get("name")]) if gremium_key(n)]


def termine_aus_meetings(meetings, index: dict, slug: str, orgmap: dict = None) -> dict:
    """Roh-Meetings -> Karte `(vorlage_id, gremium_key) -> Termin` über die TOP-Namen.

    **Warum es diese zweite Meeting-Karte gibt.** `adapter_oparl.termin_map`
    joint rückwärts über `agendaItem.consultation` — bei cc-eGov trägt diese
    Referenz aber erst, wenn die Sitzung nachbereitet ist. Gemessen an einem
    cc-eGov-Portal: an KEINEM Tagesordnungspunkt der jüngsten Sitzungen stand
    eine consultation (auch nicht an einer Ratssitzung mit über hundert TOPs),
    an den älteren Sitzungen durchgehend. Ausgerechnet die frischen Beratungen — die
    journalistisch interessanten — blieben so ohne Termin.

    Die Brücke ist dieselbe, die der Kalender-Job schon nutzt: der TOP-Name IST
    bei cc-eGov wörtlich der Betreff der Vorlage. Deshalb läuft die Auflösung
    über `top_verknuepfung` und erbt dessen Regeln (Quell-Kennung schlägt
    Nummer schlägt Betreff; bei Mehrdeutigkeit kein Treffer), und der
    Betreff-Rückfall ist auf `TV.BETREFF_SLUGS` beschränkt — bei RIM
    hängt die Sitzung direkt an der consultation, dort wäre ein
    gleichlautender Betreff aus einem anderen Jahr ein Risiko ohne Gewinn.

    Ein Paar, das auf MEHRERE Termine zeigt, fällt raus (1./2. Lesung im selben
    Gremium) — dieselbe Regel wie in `termine_aus_tagesordnung`.

    Rein und netzfrei.
    """
    treffer = {}
    for vid, gks, tag, _item in _verknuepfte_tops(meetings, index, slug, orgmap):
        for gk in gks:
            treffer.setdefault((vid, gk), set()).add(tag)
    return {k: next(iter(v)) for k, v in treffer.items() if len(v) == 1}


def ergebnisse_aus_meetings(meetings, index: dict, slug: str, orgmap: dict = None) -> dict:
    """Roh-Meetings -> Karte `(vorlage_id, gremium_key, tag) -> Ergebnis-Label`.

    **Warum es diese Karte neben `adapter_oparl.ergebnis_map` gibt.** Jene joint
    über `agendaItem.consultation`, und die Referenz fehlt bei cc-eGov an rund
    der Hälfte der Tagesordnungspunkte — auch an nachbereiteten. Ein Fall aus der
    Redaktion: ein TOP trägt `result: "vertagt"`, aber keine consultation; im
    selben Ausschuss hatte nur etwa die Hälfte der TOPs eine. Die Station blieb deshalb bei der
    bloßen Beratungsart „Entscheidung" stehen.

    Die Brücke ist dieselbe wie bei `termine_aus_meetings` (TOP-Name =
    Betreff, nur für `TV.BETREFF_SLUGS`). Anders als dort gehört der TAG mit in
    den Schlüssel: ein Ergebnis gilt für genau eine Sitzung, und die Station
    kennt ihren Termin bereits (aus einem der Termin-Wege). Zwei TOPs derselben
    Sitzung, die auf dieselbe Vorlage zeigen und Verschiedenes sagen, fallen
    raus — bei Mehrdeutigkeit kein Treffer.

    Rein und netzfrei.
    """
    treffer = {}
    for vid, gks, tag, item in _verknuepfte_tops(meetings, index, slug, orgmap):
        label = adapter_oparl._ergebnis_label(item.get("result"))
        if not label:
            continue
        for gk in gks:
            treffer.setdefault((vid, gk, tag), set()).add(label)
    return {k: next(iter(v)) for k, v in treffer.items() if len(v) == 1}


def ergebnisse_aus_sitzungstops(sitzung: dict, tops: list, index: dict) -> dict:
    """EINE nachbereitete SessionNet-Tagesordnung -> Karte
    `(vorlage_id, gremium_key, tag) -> Ergebnis-Label` (Schlüssel wie bei
    `ergebnisse_aus_meetings`, gefüllt über denselben Weg in
    `beratungsergebnisse.fuelle_ergebnisse`).

    **Warum.** SessionNet schreibt das Ergebnis erst nach der Sitzung unter den
    TOP („Beschluss: einstimmig empfohlen", `adapter_session._ergebnis_am_top`).
    Der Kalender liest die Tagesordnung nur VOR der Sitzung, der Beratungsfolge-
    Pass der Vorlage (`vo0053`) kennt kein Ergebnis — über 20 Session-Kommunen
    standen deshalb ohne ein einziges Label da.

    Verknüpft wird allein über die Vorlagen-Kennung am TOP (`__kvonr`), nie
    über den Betreff: die Quelle nennt sie, dann wäre der Name nur ein Risiko.
    Zwei TOPs derselben Vorlage mit verschiedenem Ergebnis fallen raus.

    Rein und netzfrei."""
    slug, tag = sitzung.get("slug"), str(sitzung.get("sitzungsdatum") or "")[:10]
    gk = gremium_key(sitzung.get("gremium"))
    if not slug or not tag or not gk:
        return {}
    treffer = {}
    for t in TV.verknuepfe_tops([{**t, "vorlagennummer": None} for t in tops or ()
                                 if isinstance(t, dict)], slug, index):
        label = adapter_oparl._ergebnis_label(t.get("beschlussart"))
        if t.get("vorlage_id") and label:
            treffer.setdefault((t["vorlage_id"], gk, tag), set()).add(label)
    return {k: next(iter(v)) for k, v in treffer.items() if len(v) == 1}


def kandidaten_sitzungen(sitzungen, records, slugs, *, heute: str, since: str) -> list:
    """Die vergangenen Sitzungen, deren Tagesordnung ein Ergebnis nachtragen KANN.

    Kandidat ist eine Sitzung einer Kommune aus `slugs` im Fenster
    [`since`, `heute`), zu der eine erfasste Vorlage eine Station desselben
    Gremiums am selben Tag OHNE Ergebnis hat. Jede andere Sitzung wäre ein
    Request ohne möglichen Ertrag; ist eine Station einmal gefüllt, fällt ihre
    Sitzung von selbst aus der Liste.

    Rein und netzfrei."""
    offen = set()
    for r in records or ():
        slug = r.get("slug")
        if slug not in slugs:
            continue
        for b in r.get("beratungen") or ():
            tag = b.get("sitzungsdatum")
            if tag and not b.get("beschluss") and since <= tag < heute:
                offen.add((slug, gremium_key(b.get("gremium")), tag))
    out = []
    for s in sitzungen or ():
        if not isinstance(s, dict) or s.get("slug") not in slugs or not s.get("detail_url"):
            continue
        tag = str(s.get("sitzungsdatum") or "")[:10]
        if (s["slug"], gremium_key(s.get("gremium")), tag) in offen:
            out.append(s)
    return out


def top_anzahl(meetings, index: dict, slug: str, orgmap: dict = None) -> dict:
    """Roh-Meetings -> `(vorlage_id, gremium_key, tag) -> Zahl der
    Tagesordnungspunkte`, die über den Namen auf die Vorlage zeigen.

    Der Beleg, den `korrigiere_termine` braucht, bevor es einer Station ein
    Datum wegnimmt: behandelte die Sitzung die Vorlage in genau EINEM Punkt,
    kann nur eine Station diesen Tag tragen. Bei zwei Punkten (Vorberatung und
    Entscheidung am selben Tag) kann es die zweite zu Recht.

    Rein und netzfrei."""
    anzahl = {}
    for vid, gks, tag, _item in _verknuepfte_tops(meetings, index, slug, orgmap):
        for gk in gks:
            anzahl[(vid, gk, tag)] = anzahl.get((vid, gk, tag), 0) + 1
    return anzahl


def _verknuepfte_tops(meetings, index: dict, slug: str, orgmap: dict = None):
    """`(vorlage_id, gremium_keys, tag, agendaItem)` je über den Namen
    aufgelöstem Tagesordnungspunkt — die gemeinsame Brücke der TOP-Karten."""
    mit_betreff = slug in TV.BETREFF_SLUGS
    for m in meetings or ():
        if not isinstance(m, dict) or m.get("deleted"):
            continue
        tag = adapter_oparl._iso_day(m.get("start"))
        if not tag:
            continue                       # ein Termin ohne Datum ordnet nichts ein
        gks = _gremien_des_meetings(m, orgmap)
        if not gks:
            continue
        items = [i for i in (m.get("agendaItem") or ())
                 if isinstance(i, dict) and not i.get("deleted")]
        tops = [{"vorlage_source_id": None, "vorlagennummer": None, "betreff": i.get("name")}
                for i in items]
        for item, t in zip(items, TV.verknuepfe_tops(tops, slug, index,
                                                      mit_betreff=mit_betreff,
                                                      sitzungsdatum=tag)):
            if t.get("vorlage_id"):
                yield t["vorlage_id"], gks, tag, item


def termine_aus_fundstellen(index: dict) -> dict:
    """`data/protokoll-index.json` -> Karte `(vorlage_id, gremium_key) -> {Termine}`.

    **Warum es diese dritte Karte gibt.** Die beiden anderen leiten aus einer
    PLANUNG ab (Tagesordnung, Meeting-Liste) und reichen nur so weit zurück wie
    `HORIZONT_TAGE`. Der Fundstellen-Index ist dagegen ein BELEG: dort steht ein
    Protokollabschnitt, den `protokollauszug` dieser Vorlage zugeordnet hat,
    samt Gremium und Sitzungsdatum. Ist eine Vorlage dort verzeichnet, hat das
    Gremium sie an dem Tag nachweislich behandelt.

    Typischer Fall (aus der Redaktion gemeldet): eine Vorlage hat zwei
    Stationen im selben Fachausschuss — in der ersten Sitzung zurückgestellt, in
    der zweiten entschieden. Nur die zweite trägt ein Datum. Der Kalender kennt
    die erste Sitzung nicht (sie liegt vor seinem Horizont), die Fundstellen kennen
    beide: zu genau diesen zwei Terminen liegt je ein Protokollauszug.

    Anders als die beiden Planungs-Karten wirft diese MEHRDEUTIGKEIT NICHT WEG,
    sondern gibt die Menge aller belegten Termine zurück — welcher davon noch
    frei ist, entscheidet `fuelle_termine` erst am einzelnen Record.

    **Nur Fundstellen MIT Ergebnis zählen.** Eine Fundstelle ohne Ergebnis-Marker
    heißt „die Nummer stand im Kopf dieses Abschnitts", nicht „das Gremium hat
    behandelt" — und das ist hier der Unterschied zwischen Beleg und Vermutung.
    Gemessen am Bestand trägt rund jede zehnte Fundstelle kein Ergebnis, und
    darunter sind echte Fehlleiter. Ein Antrag etwa erscheint im Kopf zweier
    ANFRAGE-Auszüge, die ihn nur zitieren („Sachstand zur Anfrage … zum Antrag
    VO/2025/0815"); ohne diesen Filter trüge seine
    offene Rat-Station den Termin einer Sitzung, in der der Rat ihn nie
    behandelt hat. Korrigiert würde so ein Datum nur, wenn die URL-Karte einer
    anderen Station desselben Gremiums denselben Tag zuweist
    (`korrigiere_termine`); sonst bliebe der Fehler dauerhaft. Preis des Filters: rund ein Drittel weniger
    nachgetragene Termine, und die fehlenden waren nicht belegt, sondern geraten.

    Rein und netzfrei.
    """
    karte = {}
    for vid, fundstellen in ((index or {}).get("fundstellen") or {}).items():
        for f in fundstellen or ():
            if not isinstance(f, dict) or not f.get("ergebnis"):
                continue
            tag, gremium = f.get("sitzungsdatum"), f.get("gremium")
            gk = gremium_key(gremium)
            if tag and gk:
                karte.setdefault((vid, gk), set()).add(str(tag)[:10])
    return karte


def korrigiere_termine(record: dict, url_karte: dict, ergebnis_karte: dict = None,
                       heute: str = None, top_anzahl: dict = None) -> int:
    """Die amtliche Verknüpfung schlägt ein abgeleitetes Datum — auch nachträglich.

    **Der Fall (aus der Redaktion gemeldet).** Die erste Station eines
    Fachausschusses hatte im RIS zwei Sitzungen: in der ersten vertagt, in der
    zweiten entschieden. Der erste TOP nennt keine consultation; der
    TOP-Namen-Weg gab der Station deshalb das erste Datum, bevor die zweite
    Sitzung nachbereitet war. Als die Referenz dann da war, lief sie ins Leere,
    weil `fuelle_termine` ein gefülltes Datum nie anfasst. Das amtliche Ergebnis
    der zweiten Sitzung hing fortan am ersten Datum, und die Beleg-Karte gab das
    zweite einer weiteren Station, die im RIS gar keine Sitzung hat.

    **Warum hier überschrieben werden darf.** An einer OParl-Station (erkennbar
    an `_consultation`/`_meeting`) kann ein Datum nur zwei Herkünfte haben: die
    URL-Karte selbst (der Adapter liest beim Erfassen dieselbe Karte, s.
    `adapter_oparl.paper_to_record`) oder einen der abgeleiteten Wege (Kalender,
    TOP-Name, Beleg). Die Herkunft steht damit schon in den Daten: widerspricht
    die URL-Karte, war das Datum abgeleitet, und die Quelle hat recht. Leer
    ersetzt dabei nie gefüllt: ohne Eintrag in der Karte bleibt alles, wie es
    ist. HTML-Quellen tragen keinen Join-Schlüssel und bleiben unberührt.

    Zwei Schritte:
    1. **Datum korrigieren.** Das Ergebnis wandert nicht mit: war es amtlich
       (`ergebnis_karte`), wird es gesetzt, sonst stammt es vom TOP-Namen-Weg
       des alten Tages und fällt. `fuelle_ergebnisse` trägt das Ergebnis des
       richtigen Tages danach nach.
    2. **Geratenen Doppelgänger räumen.** Trägt eine andere Station desselben
       Gremiums ohne amtliches Datum genau den Tag, den die Karte einer
       Station zuweist, UND behandelte die Sitzung die Vorlage in genau einem
       Tagesordnungspunkt (`top_anzahl`), war er geraten. Datum und
       nicht-amtliches Ergebnis fallen; die Beleg-Karte verteilt danach, was
       wirklich frei ist. Ohne diese Zählung, oder bei zwei Punkten
       (Vorberatung und Entscheidung am selben Tag), bleibt die Station stehen.

    **Ein künftiger Termin bleibt stehen**, wenn die Karte einen früheren
    nennt: dann ist die frühere Sitzung nachbereitet (meist vertagt), die
    kommende aber noch nicht. Zurückgesetzt verschwände der anstehende Termin
    aus Beratungsfolge und Abo-Mail, bis auch er nachbereitet ist.

    Läuft im Nachtlauf VOR `fuelle_termine`. Ändert den Record in-place,
    Rückgabe = Anzahl geänderter Stationen.
    """
    beratungen = record.get("beratungen") or []
    ergebnis_karte = ergebnis_karte or {}
    heute = heute or date.today().isoformat()

    def amtlich(b):
        return url_karte.get(b.get("_meeting")) or url_karte.get(b.get("_consultation"))

    geaendert = 0
    for b in beratungen:
        tag = amtlich(b)
        alt = b.get("sitzungsdatum")
        if not tag or not alt or alt == tag or (alt > tag and alt >= heute):
            continue
        b["sitzungsdatum"] = tag
        b["beschluss"] = ergebnis_karte.get(b.get("_consultation"))
        geaendert += 1

    rid = record.get("id")
    belegt = {(gremium_key(b.get("gremium")), amtlich(b)) for b in beratungen if amtlich(b)}
    for b in beratungen:
        if amtlich(b) or not (b.get("_consultation") or b.get("_meeting")):
            continue
        paar = (gremium_key(b.get("gremium")), b.get("sitzungsdatum"))
        if paar not in belegt or (top_anzahl or {}).get((rid, *paar)) != 1:
            continue
        b["sitzungsdatum"] = None
        if b.get("beschluss") and ergebnis_karte.get(b.get("_consultation")) != b["beschluss"]:
            b["beschluss"] = None
        geaendert += 1
    return geaendert


def fuelle_termine(record: dict, url_karte: dict, top_karte: dict,
                   beleg_karte: dict = None) -> int:
    """Trägt fehlende Sitzungstermine in die Beratungsfolge EINES Records nach.

    Drei Wege, in dieser Reihenfolge:
    1. **URL-Karte** — exakt, weil `_meeting`/`_consultation` genau EINEN
       Beratungsschritt meinen. Auch bei zwei Lesungen im selben Gremium richtig.
    2. **Tagesordnungs-Karte** — nur, wenn der Gremiumsname den Schritt innerhalb
       dieser Vorlage eindeutig bestimmt. Steht dasselbe Gremium mehrfach in der
       Beratungsfolge, bleibt dieser Weg außen vor (er könnte den Termin an die
       falsche Lesung hängen).
    3. **Beleg-Karte** (`termine_aus_fundstellen`) — greift genau dort, wo Weg 2
       aussteigt: bei MEHREREN Stationen desselben Gremiums. Sie darf das, weil
       sie die Termine nicht rät, sondern schon belegt hat; die Zuordnung
       innerhalb des Gremiums bleibt trotzdem eine Rechenaufgabe, und die wird
       nur gelöst, wenn sie AUFGEHT: in einem Gremium genau eine Station ohne
       Datum und genau ein belegter Termin, den keine andere Station dieses
       Gremiums schon trägt. Sonst bliebe offen, welcher Termin zu welcher
       Lesung gehört — und ein falsches Datum ist schlimmer als keines.

    Ein bereits gefülltes Datum wird hier NIE angefasst: was der Adapter direkt
    aus der Quelle gelesen hat, steht über jeder abgeleiteten Karte. Ein
    abgeleitetes Datum, dem die URL-Karte später widerspricht, korrigiert
    `korrigiere_termine` in einem eigenen Schritt davor. Ändert den
    Record in-place, Rückgabe = Anzahl neu gefüllter Termine.
    """
    beratungen = record.get("beratungen") or []
    rid = record.get("id")
    mehrfach = set()
    if rid and top_karte:
        gesehen = set()
        for b in beratungen:
            gk = gremium_key(b.get("gremium"))
            (mehrfach if gk in gesehen else gesehen).add(gk)
    gefuellt = 0
    for b in beratungen:
        if b.get("sitzungsdatum"):
            continue
        tag = url_karte.get(b.get("_meeting")) or url_karte.get(b.get("_consultation"))
        if not tag and rid and top_karte:
            gk = gremium_key(b.get("gremium"))
            if gk not in mehrfach:
                tag = top_karte.get((rid, gk))
        if tag:
            b["sitzungsdatum"] = tag
            gefuellt += 1

    if rid and beleg_karte:
        gefuellt += _fuelle_aus_belegen(beratungen, rid, beleg_karte)
    return gefuellt


def _fuelle_aus_belegen(beratungen: list, rid: str, beleg_karte: dict) -> int:
    """Weg 3 aus `fuelle_termine`: belegte Termine je Gremium zuordnen.

    Läuft NACH den beiden anderen Wegen, damit deren Treffer schon als „belegt"
    zählen und die Rechnung nicht unnötig mehrdeutig wird.
    """
    nach_gremium = {}
    for b in beratungen:
        nach_gremium.setdefault(gremium_key(b.get("gremium")), []).append(b)
    gefuellt = 0
    for gk, gruppe in nach_gremium.items():
        if not gk:
            continue
        offen = [b for b in gruppe if not b.get("sitzungsdatum")]
        if len(offen) != 1:
            continue                       # geht nicht auf -> nichts eintragen
        belegt = {b.get("sitzungsdatum") for b in gruppe if b.get("sitzungsdatum")}
        frei = sorted(set(beleg_karte.get((rid, gk)) or ()) - belegt)
        if len(frei) != 1:
            continue
        offen[0]["sitzungsdatum"] = frei[0]
        gefuellt += 1
    return gefuellt


def uebernehmen(alt, neu) -> bool:
    """Darf eine frisch aus der Quelle gelesene Beratungsfolge die alte ersetzen?

    Zwei Regeln, dieselbe Haltung wie beim Sidecar-Refresh der Volltextsuche
    ("gefüllt schlägt leer"):

    - Eine LEERE neue Folge ersetzt nie eine gefüllte. Ein Lese-Fehler an der
      Quelle (Timeout, Gate, geändertes Markup) sieht genauso aus wie "diese
      Vorlage hat keine Beratungsfolge" — ein einziger kaputter Lauf würde sonst
      den ganzen Bestand leeren.
    - Unverändert wird nicht geschrieben: das spart Sidecar-Writes und hält die
      Index-Generation (und damit den Frontend-Cache) stabil.
    """
    return bool(neu) and neu != (alt or [])



# ---------------------------------------------------------------------------
# Netz-Shell: Karten bauen, Sidecars heilen, Index patchen
# ---------------------------------------------------------------------------
# Wie weit die Termin-Karte zurückreicht. Muss WEITER zurückgehen als das
# Vorlagen-Fenster: eine heute freigegebene Vorlage nennt in ihrer
# Beratungsfolge auch Stationen, die längst stattgefunden haben. 400 Tage decken
# den aktuell erfassten Jahrgang ab; für den 12-Jahres-Backfill bewusst per
# --since erhöhen (und dann `_list_since`s Seiten-Deckel im Blick behalten).
HORIZONT_TAGE = int(os.environ.get("BERATUNG_TERMIN_HORIZONT_TAGE", "400"))


# Unter so vielen Sitzungen MIT Tagesordnung sagt eine leere Karte nichts aus
# (Sommerpause, enges --since, frische Kommune) — darunter schweigt der Wächter.
LEER_MINDEST_MEETINGS = int(os.environ.get("BERATUNG_LEER_MINDEST", "10"))


def karten_bauen(session, since, slugs=None, index=None):
    """Alle Meeting-Karten aller OParl-Kommunen aus EINEM Abruf je Kommune.

    Rückgabe `(url_karte, top_karte, ergebnis_karte, top_ergebnisse, anzahl, befund)`:
    - `url_karte` — consultation-/meeting-URL -> Termin (`termin_map`).
    - `top_karte` — `(vorlage_id, gremium_key)` -> Termin über die TOP-Namen
      (`termine_aus_meetings`); nur mit `index` (dem Vorlagen-Index aus
      `top_verknuepfung.baue_index`) und nur für die Dialekte, die am TOP keine
      consultation nennen. Ohne Index bleibt sie leer — und dann unterbleibt
      auch der orgmap-Abruf.
    - `ergebnis_karte` — consultation-URL -> Ergebnis-Label
      (`adapter_oparl.ergebnis_map`). Dritte Karte aus DERSELBEN Antwort: das
      Ergebnis steht am Tagesordnungspunkt, direkt neben der Referenz, aus der
      schon der Termin kommt. Kostet keinen zusätzlichen Abruf.
    - `top_ergebnisse` — `(vorlage_id, gremium_key, tag)` -> Ergebnis-Label über
      die TOP-Namen (`ergebnisse_aus_meetings`), für TOPs ohne consultation;
      wie `top_karte` nur mit `index`.
    - `anzahl` — `(vorlage_id, gremium_key, tag)` -> Zahl der TOPs
      (`top_anzahl`), der Beleg für `korrigiere_termine`; wie `top_karte` nur
      mit `index`.
    - `befund` — je Slug `{meetings, mit_tops, termin_refs, ergebnis_refs,
      ergebnis_am_top, fehler}`. Grundlage für `lauf_gesund`: ohne ihn
      verschwand ein 503 in einer print-Zeile und der Deadman pingte trotzdem.

    Je Kommune isoliert: eine, deren API gerade klemmt, darf die andere nicht
    mitreißen — der Nachtlauf soll so viel nachtragen, wie er kann.
    """
    url_karte, top_karte, ergebnis_karte, top_ergebnisse, anzahl, befund = \
        {}, {}, {}, {}, {}, {}
    for slug, cfg in adapter_oparl.CITIES.items():
        if slugs and slug not in slugs:
            continue
        eintrag = {"meetings": 0, "mit_tops": 0, "termin_refs": 0,
                   "ergebnis_refs": 0,
                   "ergebnis_am_top": bool(cfg.get("ergebnis_am_top")),
                   "fehler": None}
        befund[slug] = eintrag
        try:
            raws = adapter_oparl.rohe_meetings_since(session, since, cfg=cfg)
            teil = adapter_oparl.termin_map(raws)
            erg = adapter_oparl.ergebnis_map(raws, cfg=cfg)
            tops, top_erg, top_n = {}, {}, {}
            if index:
                orgmap = adapter_oparl.org_name_map(session, cfg=cfg)
                tops = termine_aus_meetings(raws, index, slug, orgmap)
                top_erg = ergebnisse_aus_meetings(raws, index, slug, orgmap)
                top_n = top_anzahl(raws, index, slug, orgmap)
        except Exception as ex:                                  # noqa: BLE001
            eintrag["fehler"] = repr(ex)
            print(f"[termine] {slug}: Meetings nicht ladbar: {ex!r}", flush=True)
            continue
        # Nur Schlüssel unterhalb der eigenen API-Wurzel. Alle Karten laufen in
        # EIN Dict; nennte eine Quelle die URL einer anderen Kommune, setzte sie
        # dort einen Termin — und die später iterierte Kommune überschriebe sogar
        # den ehrlichen Wert. Derselbe Schutz greift bei einem Registry-Eintrag,
        # der versehentlich zweimal auf denselben Host zeigt. Die TOP-Karte
        # braucht ihn nicht: ihr Schlüssel trägt die Vorlagen-ID und die ist je
        # Kommune gebildet.
        teil = {k: v for k, v in teil.items() if k.startswith(cfg["base"])}
        erg = {k: v for k, v in erg.items() if k.startswith(cfg["base"])}
        eintrag["meetings"] = len(raws or [])
        eintrag["mit_tops"] = sum(1 for m in (raws or [])
                                  if isinstance(m, dict) and m.get("agendaItem"))
        eintrag["termin_refs"] = len(teil)
        eintrag["ergebnis_refs"] = len(erg)
        print(f"[termine] {slug}: {len(teil)} Termin-Referenzen, "
              f"{len(erg)} Ergebnis-Referenzen, {len(tops)} TOP-Paare, "
              f"{len(top_erg)} TOP-Ergebnisse ab {since}",
              flush=True)
        url_karte.update(teil)
        top_karte.update(tops)
        ergebnis_karte.update(erg)
        top_ergebnisse.update(top_erg)
        anzahl.update(top_n)
    return url_karte, top_karte, ergebnis_karte, top_ergebnisse, anzahl, befund


# Wie weit der Nachtlauf SessionNet-Sitzungen zurück nachliest. Das Ergebnis
# steht erst nach der Nachbereitung am TOP (Wochen, nicht Monate); weiter zurück
# holt ein Einmal-Lauf mit `--since`. Jede Kandidatin kostet einen Request.
SESSION_RUECKBLICK_TAGE = int(os.environ.get("BERATUNG_SESSION_RUECKBLICK_TAGE", "120"))


def session_ergebnisse(session, sitzungen, index: dict, *, fetch=None,
                       pause: float = adapter_session.REQUEST_PAUSE):
    """Netz-Shell: die Tagesordnungen der Kandidatinnen (s.
    `kandidaten_sitzungen`) abrufen und zur Ergebnis-Karte verdichten.

    Rückgabe `(karte, befund)`, `befund` je Slug `{abgerufen, mit_tops,
    ergebnisse, fehler}` für `lauf_gesund`. Ein klemmender Host kostet nur
    seine eigenen Sitzungen — der Pass trägt nach, so viel er kann."""
    fetch = fetch or adapter_session.list_tops
    karte, befund = {}, {}
    for s in sitzungen or ():
        slug = s.get("slug")
        cfg = adapter_session.CITIES.get(slug) or {"slug": slug}
        b = befund.setdefault(slug, {"abgerufen": 0, "mit_tops": 0,
                                     "ergebnisse": 0, "fehler": 0})
        b["abgerufen"] += 1
        try:
            tops = fetch(session, cfg, s) or []
        except Exception as ex:                                  # noqa: BLE001
            b["fehler"] += 1
            print(f"[termine] {s.get('id')}: Tagesordnung nicht ladbar: {ex!r}", flush=True)
            continue
        finally:
            if pause:
                time.sleep(pause)
        if tops:
            b["mit_tops"] += 1
        teil = ergebnisse_aus_sitzungstops(s, tops, index)
        b["ergebnisse"] += len(teil)
        karte.update(teil)
    return karte, befund


def lauf_gesund(stats: dict) -> bool:
    """Hat dieser Lauf wirklich etwas gesehen — oder nur nichts geworfen?

    Der Deadman kennt nur „geworfen oder nicht". Der typische Defekt hier ist
    aber Status 200 mit null Zeilen: die Meeting-Liste kommt, die Tagesordnungen
    kommen, und trotzdem steht kein einziges `result` oder keine einzige
    consultation-Referenz mehr drin (umbenanntes Feld, umgebautes RIS,
    WAF-Gate-Seite). Der Pass hätte dann nichts nachzutragen und sähe gesund aus.

    Gemessen wird die KARTE, nicht der Ertrag: sind alle Felder längst gefüllt,
    trägt ein kerngesunder Lauf null nach. Unter `LEER_MINDEST_MEETINGS`
    Sitzungen mit Tagesordnung schweigt der Wächter — Sommerpause, enges
    `--since` und eine frische Kommune sind keine Störung.

    Rein; das Pingen entscheidet der Aufrufer (`build_fulltext_db`).
    """
    befund = stats.get("befund") or {}
    if not befund:
        return False                 # gar nicht bis zu den Karten gekommen
    for eintrag in befund.values():
        if eintrag.get("fehler"):
            return False
        if (eintrag.get("mit_tops") or 0) < LEER_MINDEST_MEETINGS:
            continue
        if not eintrag.get("termin_refs"):
            return False
        if eintrag.get("ergebnis_am_top") and not eintrag.get("ergebnis_refs"):
            return False
    # SessionNet: gemessen wird, ob die abgerufenen Seiten überhaupt noch
    # TOP-Zeilen tragen. Ein fehlendes ERGEBNIS ist dagegen Normalbetrieb —
    # nicht jede Kommune trägt es ein, und Kandidatinnen sind gerade die
    # Sitzungen, denen es noch fehlt.
    for eintrag in (stats.get("befund_session") or {}).values():
        if (eintrag.get("abgerufen") or 0) >= LEER_MINDEST_MEETINGS \
                and not eintrag.get("mit_tops"):
            return False
    return True


def run(slugs=None, since=None, dry_run=False, limit=0) -> dict:
    """Sitzungstermine nachtragen: Sidecars heilen, danach den Index patchen.

    Reihenfolge mit Absicht: der Index wird ERST nach der langen Lese-/Rechen-
    phase angefasst, damit das Fenster zum stündlichen `merge_new` so klein wie
    möglich bleibt (gleiche Regel wie in repair_beratung_status.py).
    """
    from scrape_stammdaten import ALL_SLUGS
    from scrape_vorlagen import make_session

    slugs = sorted(slugs or ALL_SLUGS)
    # Ein ausdrückliches --since gilt auch für SessionNet (Einmal-Backfill);
    # nachts reicht dort der kürzere Rückblick, jede Sitzung kostet einen Request.
    session_since = since or (date.today() - timedelta(days=SESSION_RUECKBLICK_TAGE))
    since = since or (date.today() - timedelta(days=HORIZONT_TAGE))
    bucket = s3util.get_client()

    # Die Sidecars zuerst: aus ihnen entsteht der Vorlagen-Index, ohne den die
    # TOP-Namen der Meetings nicht auflösbar sind.
    records = s3index.load_records_from_gcs(bucket, slugs)
    if limit:
        records = records[:limit]
    index = TV.baue_index([{**r, "id": s3index.record_id(r)} for r in records])

    url_karte, meeting_karte, ergebnis_karte, top_ergebnisse, anzahl, befund = karten_bauen(
        make_session(), since, slugs=slugs, index=index)
    # Der Sitzungskalender gewinnt bei Gleichstand: seine Tagesordnung ist
    # freigegeben und je TOP aufgelöst, die Meeting-Karte leitet über den
    # TOP-Namen ab. In der Praxis überschneiden sich beide kaum — der Kalender
    # sieht nur künftige, die Meeting-Karte vor allem vergangene Sitzungen.
    sitzungen = s3sitzungen.load_index(bucket)
    top_karte = {**meeting_karte, **termine_aus_tagesordnung(sitzungen)}
    print(f"[termine] Tagesordnungs-Karte: {len(top_karte)} Vorlage/Gremium-Paare "
          f"(davon {len(meeting_karte)} aus TOP-Namen)", flush=True)
    # Die Beleg-Karte hat keinen Horizont: sie reicht so weit zurück wie der
    # Fundstellen-Index, und der kennt auch die Sitzungen vor `since`.
    beleg_karte = termine_aus_fundstellen(protokollauszug.lade_index(bucket))
    print(f"[termine] Beleg-Karte: {len(beleg_karte)} Vorlage/Gremium-Paare "
          f"aus Protokoll-Fundstellen", flush=True)
    print(f"[termine] Ergebnis-Karte: {len(ergebnis_karte)} consultation-Referenzen "
          f"mit Ergebnis-Label, {len(top_ergebnisse)} weitere über TOP-Namen", flush=True)
    # SessionNet: das Ergebnis steht an der NACHBEREITETEN Tagesordnung, die
    # sonst niemand mehr liest. Abgerufen werden nur Sitzungen, die etwas
    # nachtragen können (s. `kandidaten_sitzungen`).
    kandidaten = kandidaten_sitzungen(
        sitzungen, records, set(adapter_session.CITIES) & set(slugs),
        heute=date.today().isoformat(), since=session_since.isoformat())
    session_karte, befund_session = session_ergebnisse(make_session(), kandidaten, index)
    print(f"[termine] SessionNet: {len(kandidaten)} Sitzungen nachgelesen ab "
          f"{session_since}, {len(session_karte)} Ergebnisse", flush=True)
    top_ergebnisse = {**top_ergebnisse, **session_karte}
    fixes, offen, neue_ergebnisse, korrigiert = {}, 0, 0, 0
    for rec in records:
        offen += sum(1 for b in (rec.get("beratungen") or []) if not b.get("sitzungsdatum"))
        korr = korrigiere_termine(rec, url_karte, ergebnis_karte, top_anzahl=anzahl)
        aenderungen = fuelle_termine(rec, url_karte, top_karte, beleg_karte)
        erg = beratungsergebnisse.fuelle_ergebnisse(rec, ergebnis_karte, top_ergebnisse)
        if not korr and not aenderungen and not erg:
            continue
        rid = s3index.record_id(rec)
        if not rid:
            continue
        if dry_run:
            neue_ergebnisse += erg
            korrigiert += korr
            fixes[rid] = rec["beratungen"]
            continue
        key = rec.pop("_meta_key", None) or s3util.meta_key(rec["slug"],
                                                            f"{rec['source_id']}.json")

        # Der Mutator läuft auf dem FRISCHEN Stand aus GCS, nicht auf dem vor
        # Minuten gelesenen Record: zwischen Lesen und Schreiben liegt hier die
        # ganze Karten- und Rechenphase, und ein unbedingter Write machte die
        # Änderung eines zweiten Schreibers (Reparaturlauf, zweite Session)
        # spurlos rückgängig. Wiederholbar, wie `cas_update` es verlangt —
        # beide Füll-Funktionen sind idempotent und zählen nur, was sie selbst
        # neu setzen.
        # Gezählt wird, was der MUTATOR auf dem frischen Stand gefüllt hat,
        # nicht was der vor Minuten gelesene Record hergab: schreibt der Pass
        # am Ende gar nicht (Sidecar weg, Fremdschreiber war schneller), darf
        # die Statistik keinen Nachtrag behaupten, den es nicht gibt.
        gezaehlt = {"erg": 0, "korr": 0}

        def _heile(alt, _u=url_karte, _t=top_karte, _b=beleg_karte,
                   _e=ergebnis_karte, _te=top_ergebnisse, _a=anzahl, _z=gezaehlt):
            # `cas_update` reicht None durch, wenn das Sidecar zwischen unserem
            # Listing und dem Write verschwunden ist. Dann gibt es nichts zu
            # heilen — und vor allem darf hier kein AttributeError hochkommen:
            # er risse den ganzen Pass mitsamt allen übrigen Records ab.
            _z["erg"] = _z["korr"] = 0   # jeder Versuch fängt bei null an (s. `cas_update`)
            if alt is None:
                return None
            # Korrektur vor dem Füllen: erst danach ist klar, welcher belegte
            # Termin noch frei ist. Termine vor Ergebnissen: der TOP-Namen-Weg
            # des Ergebnisses braucht den Termin der Station, und der kann in
            # genau diesem Schritt entstehen.
            _z["korr"] = korrigiere_termine(alt, _u, _e, top_anzahl=_a)
            n = _z["korr"] + fuelle_termine(alt, _u, _t, _b)
            _z["erg"] = beratungsergebnisse.fuelle_ergebnisse(alt, _e, _te)
            n += _z["erg"]
            return alt if n else None

        geschrieben = s3util.cas_update(bucket, key, _heile)
        if geschrieben:
            neue_ergebnisse += gezaehlt["erg"]
            korrigiert += gezaehlt["korr"]
            # Den GESCHRIEBENEN Stand in den Index-Patch, nicht den eigenen:
            # er trägt auch, was ein fremder Schreiber inzwischen ergänzt hat.
            fixes[rid] = geschrieben.get("beratungen") or rec["beratungen"]

    gefuellt = sum(1 for b in
                   (b for v in fixes.values() for b in v) if b.get("sitzungsdatum"))
    print(f"[termine] {len(records)} Sidecars, {offen} Beratungen ohne Termin -> "
          f"{len(fixes)} Vorlagen ergänzt, {neue_ergebnisse} Ergebnisse nachgetragen, "
          f"{korrigiert} abgeleitete Termine korrigiert",
          flush=True)
    stats = {"records": len(records), "offen": offen, "vorlagen": len(fixes),
             "beratungen": gefuellt, "ergebnisse": neue_ergebnisse,
             "korrigiert": korrigiert,
             "ergebnis_karte": len(ergebnis_karte), "befund": befund,
             "befund_session": befund_session, "index": 0}
    if dry_run:
        print(f"[termine] (dry-run — nichts geschrieben; {neue_ergebnisse} Stationen "
              f"bekämen ein Ergebnis-Label)", flush=True)
        return stats
    stats["index"] = s3index.patch_beratungen(bucket, fixes)
    print(f"[termine] explorer.json: {stats['index']} Einträge gepatcht", flush=True)
    return stats


def main():
    ap = argparse.ArgumentParser(
        description="Fehlende Sitzungstermine und Ergebnisse der Beratungsfolge nachtragen.")
    ap.add_argument("--slug", action="append", metavar="SLUG",
                    help="nur diese Kommune(n); mehrfach angebbar (Default: alle)")
    ap.add_argument("--since", metavar="YYYY-MM-DD",
                    help=f"Beginn des Termin-Fensters (Default heute-{HORIZONT_TAGE}d)")
    ap.add_argument("--dry-run", action="store_true",
                    help="nur lesen und melden, nichts schreiben")
    ap.add_argument("--limit", type=int, default=0, help="max. N Sidecars (Test)")
    args = ap.parse_args()
    run(slugs=args.slug,
        since=date.fromisoformat(args.since) if args.since else None,
        dry_run=args.dry_run, limit=args.limit)


if __name__ == "__main__":
    main()
