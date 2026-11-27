"""Welcher Protokollabschnitt gehört zu welcher Vorlage.

Eine Beschlussvorlage wird in einer Sitzung unter EINEM Tagesordnungspunkt
behandelt; das Sitzungsprotokoll hält dort Beratungsverlauf, Beschlusstext und
Abstimmungsergebnis fest. Dieses Modul schneidet genau diesen Abschnitt aus dem
Protokoll-Volltext und führt Buch darüber, welche Vorlage in welcher Sitzung
vorkam.

Warum über den PROTOKOLLTEXT und nicht über das Feld `beratungen[].beschluss`:
Die Beratungsfolge einer Vorlage ist ein Snapshot vom Erst-Scrape. Der stündliche
Lauf liest sie für bereits erfasste Vorlagen nie erneut, und eine Vorlage wird
fast immer VOR ihrer Sitzung erfasst — das Ergebnis trägt das Feld also nie nach.
Bei OParl kommt hinzu, dass die Consultation oft überhaupt kein Ergebnis
liefert. Am Bestand gemessen trägt nur ein kleiner Teil der Beschlussvorlagen
ein Ergebnis-Label, während in großen Kommunen die meisten einen
protokollierten Beschluss-Abschnitt haben. Das Protokoll ist die belastbare
Quelle, das Label bestenfalls eine Zugabe.
"""


import bisect
import collections
import json
import re
from urllib.parse import unquote

import build_fulltext_db as ftidx
import s3util


# Abschnittsgrenzen im Protokoll-Volltext. Die Sidecars sind whitespace-geplättet
# (eine Zeile), Zeilenanker gibt es also nicht — es zählt allein das Muster.
# Die Grund-Dialekte: OParl/cc-eGov schreibt "Zu 5.2 <Betreff> <Vorlagennummer>",
# ALLRIS/Session schreiben "TOP 5 <Betreff> Vorlage: <Vorlagennummer>".
# Dazu „TOP 5." (SessionNet) und die nackte Nummer „5. <Betreff>" (s. unten). Alles VOR der ersten Marke ist Deckblatt plus
# Inhaltsverzeichnis und wird nie zum Abschnitt — genau das hält die
# Inhaltsverzeichnis-Treffer draußen (dort steht die Nummer zuerst).
#
# Die Dialekte stehen getrennt, weil je Dokument nur EINER die Überschriften
# stellt — s. `_marken`.
#
# Der Zu-Dialekt kommt in BEIDEN Schreibweisen vor, und die kleine ist keine
# Randerscheinung: gut jedes siebte Korpus-Protokoll gliedert mit „zu 7.1.3
# <Betreff> <Nummer>" und kennt kein großes „Zu" (etwa Bohmte, Bad Rothenfelde
# und Hilter). Sie hatten deshalb GAR KEINE Abschnitte und lebten von den
# TOP-Marken, die dort fast nur Querverweise sind. Mit der Marke zerfällt ein
# langes Ratsprotokoll in Dutzende Abschnitte statt in eine Handvoll. Fürs
# Archiv ist das der Unterschied zwischen segmentiert und nicht segmentiert.
#
# Die kleine Schreibweise braucht zwei Schranken, denn „zu" ist als Präposition
# allgegenwärtig. Ein Großbuchstabe dahinter allein GENÜGT NICHT — im Deutschen
# ist jedes Substantiv groß, und die häufigste Zahlangabe im Protokoll ist
# „bis zu N <Einheit>". Gemessener Schaden ohne die Schranken: das Protokoll
# eines Finanzausschusses (großer Zu-Dialekt, vorher KORREKT segmentiert) bekam
# neun falsche Marken aus einem einzigen Beschlusstext, der eine Liste von
# Zuschussrahmen „<Empfänger> bis zu <Betrag> Euro" aufzählte. Der echte
# Abschnitt endete beim ersten „bis", und seine Abstimmungszeile landete in
# einem Geister-Abschnitt.
#
#   `_ZU_VOR`     — kein Präpositions-Wort davor („bis zu", „von bis zu", „mit
#                   4 zu 3 Stimmen"). Deckt allein rund 140 der 153 belegten
#                   Fehltreffer.
#   `_ZU_EINHEIT` — kein Einheitswort dahinter („Euro", „Prozent", „Jahren",
#                   „Punkte"). Fängt den Rest.
#
# Am Korpus: 2.229 naive Kleinschreib-Treffer, davon 139 verworfen. Beim
# Finanzausschuss-Protokoll bleiben 0 von 9 übrig, bei Glandorf 0 von 14 — und in den echten Kleinschreib-Protokollen 42 von 43 bzw.
# 12 von 12, die Überschriften bleiben also stehen.
_ZU_MARKE = re.compile(r"\bZu\s+\d+(?:\.\d+)*(?=\s)")
_ZU_KLEIN_MARKE = re.compile(r"\bzu\s+\d+(?:\.\d+)*(?=\s+[A-ZÄÖÜ])")
# „TOP 5:" mit Doppelpunkt gehört zum selben Dialekt (SessionNet PHP im Amt
# Itzehoe-Land, 2026-10-01): ohne ihn ergaben 38 von 76 Protokollen keinen
# Abschnitt und keine der 319 Vorlagen einen Beschluss-Status. Hinter „zu"
# ist die Doppelpunkt-Form ein Verweis („Beschluss 2 zu TOP 7:", ein ALLRIS-net-Portal);
# die Form ohne Doppelpunkt bleibt dort Überschrift (s. `_VERWEIS`).
_TOP_MARKE = re.compile(
    r"\bTOP\s+\d+(?:\.\d+)*(?=\s)|(?<![Zz]u )\bTOP\s+\d+(?:\.\d+)*:(?=\s)")

# „TOP n." mit Punkt hinter der Nummer ist ein VIERTER Dialekt, kein Zusatz zu
# „TOP n": ein SessionNet-Portal schreibt „TOP 8. <Betreff> Vorlage:
# <Nummer>", und ohne ihn fand es keine einzige Marke (keine Vorlage mit
# Beschluss-Status). Überall sonst ist die Form ein Verweis im Satz („der unter
# TOP 14. vorgesehene Antrag", „unter TOP 12.", „ab TOP 9.", „siehe TOP 5.")
# oder der Kopf der Tagesordnungs-Tabelle
# („TOP 1. Betreff Eröffnung …", Georgsmarienhütte). Deshalb gliedert sie nur,
# wenn das Protokoll wirklich nach ihr aufgebaut ist: „TOP 1.", „TOP 2.",
# „TOP 3." stehen der Reihe nach da (`_TOP_PUNKT_FOLGE`). Am Korpus (3.147
# Protokolle) mit der bloßen Schreibweise als Marke: die neuen Fundstellen
# lagen fast alle in diesem einen Portal, der Rest waren Verweise dieser Art; der
# Tabellenkopf allein kostete Georgsmarienhütte 27 falsche Fundstellen und 7
# verdrängte richtige.
_TOP_PUNKT_MARKE = re.compile(r"\bTOP\s+(\d+)(\.\d+)*\.(?=\s)")
_TOP_PUNKT_FOLGE = 3

# „Zu N." mit Punkt ist ein SECHSTER Dialekt: ALLRIS net in manchen
# Amtsportalen gliedert den Protokollteil mit „Zu 3. <Betreff> …",
# die Tagesordnung davor aber mit „TOP N". Er gilt nur als fortlaufende Kette
# (wie „TOP n.", `_TOP_PUNKT_FOLGE`), und vor seinem ersten Glied steht die
# Tagesordnung: dort stimmt kein anderer Dialekt mit ab (s. `_marken`). Ohne
# das hatte „TOP" die Mehrheit, zerlegt wurde die Tagesordnung, und Hunderte
# Fundstellen trugen nur deren Zeile.
# Bad Essen (SessionNet) schreibt dieselbe Kette klein: „zu 11. Annahme und
# Vermittlung von Spenden 2025 Vorlage: BV/FD2/2025/770". Als Kette (1., 2.,
# 3. der Reihe nach) ist das so sicher wie die große Form. In der Korpus-Simulation über alle Texte mit kleinem
# „zu 1." kamen Fundstellen hinzu, Bad-Essener Fundstellen trugen statt der
# Anwesenheitsliste jetzt den eigenen Abschnitt, keine ging verloren.
_ZU_PUNKT_MARKE = re.compile(r"\b[Zz]u\s+(\d+)(\.\d+)*\.(?=\s)")

_ZU_VOR = re.compile(
    r"\b(?:bis|von|auf|um|und|mit|dabei|bzw|gegen|je|Tendenz)\s+$", re.I)
_ZU_EINHEIT = re.compile(
    r"^\s*(?:Euro|EUR|Cent|Prozent|Meter|Metern|Kilometer|Quadratmeter|Liter|"
    r"Litern|Jahr|Jahre|Jahren|Monate|Monaten|Wochen|Tage|Tagen|Stunden|"
    r"Minuten|Personen|Einwohner|Mio|Mrd|Grad|Punkte|Punkten|P\.|Stimme|"
    r"Stimmen|Ladepunkten|Plätze|Wohneinheiten|Nr|Abs)\b")

# Die Einleiter, hinter denen eine Marke sicher ein Querverweis ist (s.
# `_marken`, Regel 2). „ziehe"/„seihe" sind gemessene OCR-/Tippfehler für
# „siehe" und stehen deshalb mit drin.
_VERWEIS = re.compile(r"(?:^|[\s(])(?:s\.|sh\.|vgl\.|siehe|ziehe|seihe)\s*$", re.I)


# Der fünfte Dialekt: die nackte Nummer „4. Vorstellung des Vorentwurfes …
# Vorlage: 167/2025" (SessionNet in Sande, der Protokollteil von
# Georgsmarienhütte, auch mit Unterpunkten „4.1").
# „N." steht aber auch in Datumsangaben, Aufzählungen im Beschlusstext und
# Betreffs („die 1. Änderung des Bebauungsplans"), einzeln ist die Marke also
# wertlos. Was sie trägt, sind die ANKER und ihre Reihenfolge, s.
# `_nackte_kette`. Hinter der Nummer steht ein Großbuchstabe, ein
# Anführungszeichen oder die nächste Nummer — Letzteres für „6. 1. Änderung …",
# wo der Betreff selbst mit einer Ordnungszahl beginnt.
_NACKT_MARKE = re.compile(
    r"(?<![\w.,/§-])([1-9]\d?)\.(?:([1-9]\d?)\.?)?\s+"
    r"(?!(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|"
    r"November|Dezember|Mio|Mrd|Euro|EUR|Prozent|Uhr)\b)"
    r"(?=[A-ZÄÖÜ\"„]|\d{1,2}\.\s)")
# Was vor der Zahl nie vor einer Überschrift steht: „TOP"/„Zu" (die Zahl gehört
# dem jeweiligen Dialekt), ein Artikel oder eine Präposition — die Zahl ist
# dann eine Ordnungszahl im Satz („die Aufstellung der 9. Änderung des
# Flächennutzungsplans", „Die 2. Änderung der Richtlinie", „die unter 1.
# genannten Konditionen"; ein Amtsportal bekam daraus sonst eine Kette 1., 2., 9.
# quer durch einen Tagesordnungspunkt) — oder ein Komma/Semikolon („Nr. 12
# "Am Bach", 3. Änderung", „Ortskern; 11. Änderung").
_NACKT_VOR = re.compile(
    r"(?:\b(?:TOP|Zu|zu|[Dd]er|[Dd]ie|[Dd]as|[Dd]es|[Dd]em|[Dd]en|[Ee]ine[rsmn]?|"
    r"[Ee]in|zur|zum|vom|im|am|unter|über|für|mit|nach|bis|ab|und|oder|sowie|"
    r"bzw|gem|gemäß|Nr|Abs)\.?|[,;])\s+$")
# Eine Vorlagennummer: das Etikett („Vorlage:", „SV-Nr.", „DS" vor „<Nr>-<Jahr>")
# oder die Gestalt („167/2025", „01/2026/0031", „BV/FD2/2025/770",
# „Pei/AfF/1931/2026", auch mit doppeltem Schrägstrich oder einem Kürzel aus
# Buchstaben vor der laufenden Nummer). Ein Jahrespaar („Schuljahr
# 2028/2029", „2026/27") ist keine: Melles Beschlussübersicht bekam sonst aus
# der Aufzählung eines Beschlussvorschlags fünf Überschriften.
_NACKT_NUMMER = re.compile(
    r"(?<![\d.,])\b(?:[A-Za-z]{1,6}[ ./-]{0,2})?"
    r"(?!(?:19|20)\d\d/(?:19|20)?\d\d\b)\d{1,6}/{1,2}\d{2,6}(?:[/-]\s?\d+)*|"
    r"\b[A-Z][A-Za-z]{1,5}/\d{3,6}(?:/\d+)*|\bDS\s+\d+-\d{4}")
_NACKT_ETIKETT = re.compile(r"Vorlage(?:n-?Nr\.?|-Nr\.?)?\s*:|SV-Nr\.?|AN-Nr\.?:?")
# „Protokoll Nr. 1/2026" steht in manchem Portal als Fußzeile auf jeder Seite und hat
# Vorlagen-Gestalt — als Vorlagennummer gelesen, machte ihr Wiederkehren jede
# Überschrift zur Tagesordnung.
_PROTOKOLL_NR = re.compile(r"Protokolls?\s+(?:Nr\.?\s*)?$")
# Ein Satzende zwischen Nummer und Vorlagennummer: dann ist die Nummer der
# Beginn eines Aufzählungspunkts im Beschlusstext („3. Der sich aus dem
# Förderprogramm ergebende Eigenanteil wird … veranschlagt.") und die
# Vorlagennummer gehört zu etwas anderem. Eine Überschrift endet nicht vor
# ihrer Vorlagennummer.
_SATZENDE = re.compile(r"[a-zäöüß]{3,}[.!?]\s+[A-ZÄÖÜ]")
# Mindestlänge der Anker-Folge, und wie weit zwei Anker auseinanderliegen
# dürfen. Dazwischen stehen Punkte ohne Vorlage („Mitteilungen", „Anfragen"),
# aber selten mehr als eine Handvoll. Ohne die Grenze bildete Fürstenau eine
# Kette „2. … 3. … 64. Änderung des Flächennutzungsplanes … 71. Änderung …"
# aus einer Aufzählung und zwei Ordnungszahlen — die echten Überschriften
# heißen dort „Punkt Ö 15)".
_NACKT_FOLGE = 3
_NACKT_SPRUNG = 5
# Als Kopf für die Tagesordnungs-Erkennung, auch wo „zu N." keine Kette bildet
# (ein Protokoll, das bei „zu 11." beginnt); als Kette gliedert es seit
# 2026-10-16 über `_ZU_PUNKT_MARKE`.
_ZU_PUNKT_KOPF = re.compile(r"\b[Zz]u\s+\d+(?:\.\d+)*\.(?=\s)")


def _vorlagennummern(text: str, von: int, bis: int) -> list:
    """Die Vorlagennummern (ganze Wörter) zwischen `von` und `bis`, ohne
    Protokollnummern. Das ganze Wort, nicht nur der Teil in Vorlagen-Gestalt:
    „BV/FD3/2025/758" statt „FD3/2025/758", eine am Zeilenende umgebrochene
    Nummer („SV 118/2026- 01") samt Umbruch."""
    worte = []
    for m in _NACKT_NUMMER.finditer(text, von, bis):
        if _PROTOKOLL_NR.search(text[max(0, m.start() - 20):m.start()]):
            continue
        wort = text[text.rfind(" ", 0, m.start()) + 1:m.end()]
        if wort.lower().startswith(("vorlage", "nr")):
            wort = m.group(0)
        worte.append(wort.lstrip("([„\"'").rstrip(",;)"))
    return worte


def _nackte_kette(text: str, koepfe: list) -> tuple:
    """(Stimmen, Marken, Anker) des nackten Dialekts; (0, [], []) ohne
    tragfähige Kette.

    `koepfe` sind die Startpositionen ALLER Marken-Kandidaten der übrigen
    Dialekte — für die Tagesordnungs-Erkennung (Schritt 2).

    1. KANDIDATEN: jede `_NACKT_MARKE`, außer hinter Verweis, Artikel oder
       Präposition, und außer direkt hinter einer anderen Nummer („6. 1.
       Änderung", „4. 5. 6. Vorstellung …" einer Tagesordnungs-Tabelle).
    2. TAGESORDNUNG: steht die eigene Vorlagennummer einer Marke weiter hinten
       noch einmal im KOPF einer Überschrift, ist die Marke die Tagesordnung
       und die Behandlung kommt erst (Bad Essen gliedert sie mit „zu 15.",
       die Tagesordnung vorne bildete sonst eine eigene Kette aus
       Einzeilern). Solche Marken fallen ganz weg, und alles davor auch
       (ein OParl-Portal listet Unterpunkte und danach ihre Nummern am Stück;
       Georgsmarienhütte: „3.6 Neue Wertgrenzen … 4. 5. 6. … Vorlage: …"
       blieb sonst als Grenze stehen und sammelte die Tagesordnung ein).
       Ein Wiederkehren im Rumpf zählt nicht —
       „… wurde zur Vorlage MV/025/2025 in Session eingestellt" steht in
       Georgsmarienhütte im Abschnitt des Punkts selbst.
    3. ANKER: Marken mit GENAU EINER erkannten Vorlagennummer vor der
       nächsten Marke und ohne Satzende davor. Ein Etikett „Vorlage:" ohne
       erkennbare Nummer genügt nicht. Manches Portal listet mehrere Punkte samt
       Nummern am Stück („4.2 <Betreff> <Nummer A> <Betreff> <Nummer B> …
       abgelehnt"); dort gehörte das Ergebnis der zweiten Vorlage sonst auch
       der ersten.
    4. FOLGE: die längste Folge von Ankern mit aufsteigender Nummer (Sprung
       ≤ `_NACKT_SPRUNG`); bei gleicher Länge die später endende.
    5. GRENZEN: Punkte ohne Vorlage („12. Mitteilungen, Anfragen") schneiden
       mit, sonst liefe der Abschnitt davor über sie hinweg und nähme ihr
       Ergebnis mit. Eine Grenze zählt nur, wenn ihre Nummer in die Lücke
       zwischen zwei Ankern passt; gesucht wird VORWÄRTS, denn eine
       Aufzählung im Beschlusstext („14. Es ist ortsüblich bekannt zu
       machen …") steht hinter der echten Überschrift gleicher Nummer. Hinter
       dem letzten Anker nur mit kleinem Sprung, sonst liefen Aufzählungen
       („23.–29." eines Aufstellungsbeschlusses) als Grenzen nach.

    Abgestimmt wird nur mit den Ankern, nicht mit den Grenzen: sonst schlüge
    eine Beschluss-Aufzählung, die zufällig in eine Lücke passt, einen echten
    „zu N"-Dialekt (ein Ratsprotokoll mit 20 echten Marken).
    """
    kandidaten, voriges_ende = [], -1
    for m in _NACKT_MARKE.finditer(text):
        direkt_dahinter = m.start() == voriges_ende
        voriges_ende = m.end()
        if (direkt_dahinter
                or _VERWEIS.search(text[max(0, m.start() - 25):m.start()])
                or _NACKT_VOR.search(text[max(0, m.start() - 8):m.start()])):
            continue
        kandidaten.append(((int(m.group(1)), int(m.group(2) or 0)), m.start()))
    if len(kandidaten) < _NACKT_FOLGE:
        return 0, [], []

    alle_koepfe = sorted(set(koepfe) | {s for _, s in kandidaten})

    def im_kopf_spaeter(wort, ab):
        muster = re.compile(r"(?<!\S)" + re.escape(wort).replace(r"\-\ ", r"-\s?")
                            + r"(?![\w/-])")
        for t in muster.finditer(text, ab):
            k = bisect.bisect_right(alle_koepfe, t.start()) - 1
            if k >= 0 and t.start() - alle_koepfe[k] <= KOPF_FENSTER:
                return True
        return False

    anker, behalten, tagesordnung_bis = [], [], -1
    for i, (nummer, start) in enumerate(kandidaten):
        # Der Kopf reicht bis zur nächsten HÖHEREN Nummer: eine kleinere
        # dahinter ist Teil des Betreffs („3. Bebauungsplan Nr. 281 - 1.
        # Änderung … Vorlage: BV/266/2025", „7. 2. Änderung der
        # Hundesteuersatzung … Vorlage: <Nummer>").
        ende = next((s for n, s in kandidaten[i + 1:] if n > nummer), len(text))
        ende = min(ende, start + KOPF_FENSTER)
        nummern = _vorlagennummern(text, start, ende)
        etikett = _NACKT_ETIKETT.search(text, start, ende)
        if etikett:
            # Die EIGENE Nummer: das Wort hinter dem Etikett.
            eigene = _vorlagennummern(text, etikett.end(), ende)[:1]
        else:
            eigene = nummern[:1]
        if eigene and im_kopf_spaeter(eigene[0], ende):
            tagesordnung_bis = start
            continue
        behalten.append((nummer, start))
        erste = etikett or _NACKT_NUMMER.search(text, start, ende)
        if (len(set(nummern)) == 1
                and not _SATZENDE.search(text, start, erste.start())):
            anker.append((nummer, start))
    kandidaten = [k for k in behalten if k[1] > tagesordnung_bis]
    anker = [a for a in anker if a[1] > tagesordnung_bis]

    laenge, vor = [1] * len(anker), [-1] * len(anker)
    for i in range(len(anker)):
        for j in range(i):
            if (anker[j][0] < anker[i][0]
                    and anker[i][0][0] - anker[j][0][0] <= _NACKT_SPRUNG
                    and laenge[j] + 1 > laenge[i]):
                laenge[i], vor[i] = laenge[j] + 1, j
    if not anker or max(laenge) < _NACKT_FOLGE:
        return 0, [], []
    letzter = max(range(len(anker)), key=lambda i: (laenge[i], anker[i][1]))
    folge = []
    while letzter >= 0:
        folge.append(anker[letzter])
        letzter = vor[letzter]
    folge.reverse()

    marken = []
    for k, (nummer, start) in enumerate(folge):
        marken.append(start)
        naechster = folge[k + 1] if k + 1 < len(folge) else None
        zuletzt = nummer
        for n, s in kandidaten:
            if s <= start or (naechster and s >= naechster[1]):
                continue
            if n > zuletzt and (naechster and n < naechster[0]
                                or not naechster
                                and n[0] - zuletzt[0] <= _NACKT_SPRUNG):
                marken.append(s)
                zuletzt = n
    return len(folge), sorted(marken), [s for _, s in folge]


def _marken(text: str) -> list:
    """Die Startpositionen der ECHTEN Abschnittsüberschriften.

    Eine Marke im Fließtext ist ein QUERVERWEIS, keine Überschrift, und ein
    Verweis an der falschen Stelle zerschneidet einen Abschnitt mitten im Satz.
    Gemessener Schaden (ein Fachausschuss, cc-eGov): der Abschnitt eines
    Änderungsantrags enthielt „Beratungsverlauf: Keine Aussprache; Siehe TOP
    <n> Beschluss: … Abstimmungsergebnis: Mehrheitlich abgelehnt". Die Marke
    „TOP <n>" im Fließtext schnitt den Abschnitt des Änderungsantrags direkt
    hinter „Siehe" ab — der Änderungsantrag verlor damit sein eigenes Ergebnis
    (kein Ergebnis-Marker mehr, also gar kein Urteil), und der abgeschnittene Rest
    wurde zu einem Geister-Abschnitt, den über den Verweis „(Anlage zur Vorlage
    <Nummer>)" im Kopffenster die URSPRUNGSVORLAGE einsammelte. Sie stand
    danach auf „abgelehnt", obwohl das Protokoll für sie „Mehrheitlich
    angenommen" ausweist.

    Zwei Regeln, beide am Bestand gemessen:

    1. **Nur der vorherrschende Dialekt schneidet.** Fünf Dialekte treten an
       („Zu N", „zu N", „TOP N", „TOP N." und die nackte Nummer „N." — s.
       `_TOP_PUNKT_MARKE`, `_nackte_kette`), und nur der häufigste gliedert;
       die seltenen sind Querverweise, Anwesenheitsvermerke oder Geldbeträge.
       In dem Protokoll oben: 42 „Zu"-Marken gegen 6 „TOP"-Marken, und drei
       der sechs sind wörtlich „Siehe TOP …". Bei Gleichstand schneiden alle,
       die ihn halten — dann ist nichts entschieden, und Wegwerfen wäre
       geraten. Ausnahme: hält die nackte Nummer ihn, schneidet sie allein.
       Wie sicher die Entscheidung ist, wurde nachgezählt: von 545 Protokollen
       mit Marken benutzen 516 nur EINEN Dialekt, 27 entscheiden mit Faktor ≥2,
       und die beiden knappsten Fälle (9:5 und 3:2) liegen ebenfalls richtig —
       dort ist die Minderheit die Anwesenheitsliste („… bis einschl. TOP 7
       ö.T."), also wieder ein Verweis.

    2. **Ein Verweis-Einleiter direkt davor entwertet die Marke.** Hält die
       Dialekt-Regel nicht (weil der Verweis den vorherrschenden Dialekt
       benutzt), greift diese: „s.", „siehe", „vgl." und ihre Verschreiber
       („Ziehe TOP 5.1", „Seihe TOP 9.1.1" — beide echt im Bestand) leiten nie
       eine Überschrift ein. Bewusst NUR diese unmissverständlichen Einleiter:
       die naheliegenden Präpositionen („zu TOP 5", „unter TOP 3") mit
       aufzunehmen kostete im Korpus 108 von 818 Auszügen, und darunter waren
       echte Überschriften der Form „TOP 7 <Betreff> Vorlage: <Nummer>".
    """
    text = text or ""

    def kein_verweis(pos):
        return [s for s in pos
                if not _VERWEIS.search(text[max(0, s - 25):s])]

    def echt(rx):
        return kein_verweis([m.start() for m in rx.finditer(text)])

    def echt_klein():
        return kein_verweis([
            m.start() for m in _ZU_KLEIN_MARKE.finditer(text)
            if not _ZU_VOR.search(text[max(0, m.start() - 14):m.start()])
            and not _ZU_EINHEIT.match(text[m.end():m.end() + 24])])

    # Erst die Verweise wegwerfen, DANN zählen. Andernfalls stimmen die
    # Querverweise über die Gliederung mit ab: bei cc-eGov bringt jeder
    # Änderungsantrag eine „Zu"-Überschrift und zwei „TOP"-Verweise mit
    # („… Änderungsantrag der Gruppe X zu TOP 5.2 … Beratungsverlauf: s. TOP
    # 5.2"). Ein Haushaltsausschuss mit einer Vorlage und vier
    # Änderungsanträgen stünde bei 5 zu 8 — der seltenere Dialekt hätte
    # gewonnen und ALLE echten Überschriften wären weggefallen.
    #
    # Die Kleinschreibung ist ein EIGENER Dialekt und kein Zusatz zum großen
    # „Zu": im gemessenen Finanzausschuss-Protokoll stehen 29 echte
    # „Zu"-Überschriften gegen (vor den Schranken) neun „bis zu N Euro". Als
    # ein Topf gezählt hätten die Geldbeträge dort mitgeschnitten; als eigener
    # Dialekt verlieren sie gegen die 29 und fallen ganz weg.
    def kette(rx, ohne_ergebnis=False):
        treffer = [m for m in rx.finditer(text)
                   if not _VERWEIS.search(text[max(0, m.start() - 25):m.start()])
                   and not (ohne_ergebnis and _ERGEBNIS_MARKER.match(
                       text[m.end():m.end() + 40].lstrip()))]
        erwartet = 1
        for m in treffer:
            if m.group(2) is None and int(m.group(1)) == erwartet:
                erwartet += 1
        return ([m.start() for m in treffer]
                if erwartet > _TOP_PUNKT_FOLGE else [])

    # Trägt der Text eine „Zu N."-Kette, ist alles davor Tagesordnung und
    # stimmt nicht mit ab (s. `_ZU_PUNKT_MARKE`). Zwei Ausnahmen, beide aus
    # einem Amtsportal: „Zu 1. einstimmig Zu 2. mehrheitlich …" ist die Liste der
    # Einzelabstimmungen eines Punkts, keine Überschrift; und steht vor der
    # Kette schon ein Ergebnis, ist das davor Protokoll, keine Tagesordnung.
    zu_punkt = kette(_ZU_PUNKT_MARKE, ohne_ergebnis=True)
    ab = (zu_punkt[0] if zu_punkt and not _ERGEBNIS_MARKER.search(text, 0, zu_punkt[0])
          else 0)

    def hinten(d):
        return [s for s in d if s >= ab]

    # Je Dialekt (Stimmen, Marken); die nackten Nummern stimmen nur mit ihren
    # Ankern ab (s. `_nackte_kette`).
    dialekte = [(len(d), d) for d in (hinten(echt(_ZU_MARKE)), hinten(echt_klein()),
                                      hinten(echt(_TOP_MARKE)),
                                      hinten(kette(_TOP_PUNKT_MARKE)), zu_punkt)]
    stimmen, marken, anker = _nackte_kette(text, [m.start() for rx in (
        _ZU_MARKE, _ZU_KLEIN_MARKE, _TOP_MARKE, _TOP_PUNKT_MARKE, _ZU_PUNKT_KOPF)
        for m in rx.finditer(text)])
    if ab:
        marken, anker = hinten(marken), hinten(anker)
        stimmen = min(stimmen, len(anker))
    # Liegen alle Anker innerhalb EINES Abschnitts eines anderen Dialekts,
    # dessen Marken selbst Überschriften mit Vorlage sind, ist die Kette eine
    # Aufzählung in diesem Abschnitt — ein nummerierter Beschlussvorschlag
    # mit Vorlagen-Verweisen — und keine Gliederung. Nur gegen solche
    # Überschriften: vereinzelte Verweise (ein Anwesenheitsvermerk mit
    # TOP-Nummer, Amtsportal; „Wurde unter TOP 1 abgesetzt", Georgsmarienhütte) umschließen
    # sonst die ganze Kette und schlügen ein nackt gegliedertes Protokoll.
    def mit_vorlage(d, i):
        """Eine Überschrift: Betreff mit Großbuchstaben, Vorlage im Kopf. Ein
        Verweis („TOP 4 wird durch die Vorlage … ersetzt", „TOP 6 2. Lesung")
        erfüllt das nicht."""
        bis = min(d[i + 1] if i + 1 < len(d) else len(text), d[i] + KOPF_FENSTER)
        betreff = re.match(r"\S+\s+[\d.]+:?\s+[A-ZÄÖÜ\"„]", text[d[i]:bis])
        return bool(betreff and (_NACKT_ETIKETT.search(text, d[i], bis)
                                 or _vorlagennummern(text, d[i], bis)))

    for _, d in dialekte:
        if not (d and anker):
            continue
        if (len({bisect.bisect_right(d, a) for a in anker}) == 1
                and sum(mit_vorlage(d, i) for i in range(len(d))) >= 2):
            stimmen = 0
    nackt = (stimmen, marken)
    dialekte.append(nackt)
    hoechste = max(n for n, _ in dialekte)
    if not hoechste:
        return []
    # Die nackten Nummern gewinnen einen Gleichstand allein: ihre Anker sind
    # geprüfte Überschriften (Nummer, Vorlage, Reihenfolge), eine gleich
    # häufige „TOP N"-Marke daneben ist ein Verweis („stellt die
    # Beschlussvorlage zu TOP 6 vor", Bersenbrück), der sonst mitschnitte.
    if nackt[0] == hoechste:
        return sorted(nackt[1])
    # Gleichstand heißt „nichts entschieden": dann schneiden alle, die ihn
    # halten — Wegwerfen wäre geraten.
    return sorted(s for n, d in dialekte if n == hoechste for s in d)


# Woran ein Abschnitt als Behandlung (statt bloßer Erwähnung) erkennbar ist.
# Bewusst breit: neben "Beschluss:"/"Abstimmungsergebnis" zählen auch die reinen
# Stimmenblöcke, die der Landkreis bei Haushaltsvorlagen statt eines
# Beschlusssatzes druckt ("Ja-Stimmen : 6 Nein-Stimmen: 9").
# Bewusst KEIN blosses "Beschluss": das Teilwort steckt in
# "Beschlussvorschlag", und den druckt das Protokoll wörtlich ab, BEVOR es die
# Beratung protokolliert. Ebenso raus ist "Beratungsverlauf" — eine
# Zwischenüberschrift, die in jedem OParl-Abschnitt steht, auch wenn darunter
# nur "s." folgt. Gemessen am 2026-08-21 über alle 1.187 Sitzungen: die weite
# Marke stufte 328 Vorlagen als behandelt ein, die kein Ergebnis tragen; davon
# sind 39 Beschlussvorlagen (der Rest sind Arten ohne Protokoll-Prompt). Der
# Preis ist gering, der Schaden war es nicht: ohne Ergebnis berichtet das
# Modell den Vorschlag als Absicht, obwohl der Rat längst entschieden hat.
_ERGEBNIS_MARKER = re.compile(
    r"(Abstimmungsergebnis|Beschluss\s*:|beschlossen|Ja-Stimme|Gegenstimme|"
    r"Stimmenthaltung|einstimmig|mehrheitlich|abgelehnt|vertagt|zurückgestellt|"
    r"zurückgezogen|zur Kenntnis genommen|empfohlen|Empfehlung)", re.IGNORECASE)

# Deckel je Auszug. Er fängt die Ausreisser (Haushaltsdebatten), ohne den
# Modell-Input zu sprengen.
MAX_AUSZUG = 6000

# Wie der Deckel kürzt: Kopf + Schluss, nie nur der Anfang. Der Abschnitt ist
# chronologisch aufgebaut — Überschrift, abgedruckter Beschlussvorschlag,
# Debatte, und ganz am Ende die Abstimmung. Ein reines `[:maxlen]` wirft also
# ausgerechnet das Ergebnis weg und lässt die Debatte stehen. Gemessen am
# 2026-08-21: 19 von 661 Zusammenfassungen blieben deshalb im Planungsmodus
# ("Der Rat SOLL die Baumschutzsatzung beschließen"), obwohl der Rat sie
# beschlossen hatte. Der Kopf muss trotzdem mit: über die Vorlagennummer darin
# ist der Auszug überhaupt zugeordnet, und ohne Überschrift weiss das Modell
# nicht, worüber es berichtet.
KOPF_ANTEIL = 0.4
AUSLASSUNG = "\n[…]\n"

# Wie weit vorne im Abschnitt die Vorlagennummer stehen muss. Sie gehört zur
# TOP-Überschrift ("TOP 5 <Betreff> Vorlage: VO/2026/118"), und Betreffs werden
# lang. Steht sie erst tief im Fließtext, ist entweder nur von der Vorlage die
# Rede — oder die Segmentierung ist falsch abgebogen: SOMACOS-Protokolle
# nummerieren ihre Punkte "1." "2." "3." und schreiben "TOP" nur im Fließtext
# ("... TOP 4 vorzuziehen"); dort erzeugt die Marke einen Riesen-Abschnitt quer
# über mehrere Tagesordnungspunkte. (Seit dem fünften Dialekt gliedern solche
# Protokolle meist über ihre nackten Nummern, das Fenster bleibt die Schranke.) Gemessen an allen 833 Protokollen im
# Bestand: ohne diese Regel 1011 Vorlagen mit Auszug, davon 110 ohne den
# eigenen Betreff im Auszug; mit 600 Zeichen 660 Vorlagen, davon 14. Ein
# falscher Auszug lässt das Modell einen fremden Beschluss berichten — die
# Präzision ist die 350 Vorlagen wert.
KOPF_FENSTER = 600


def abschnitte(text: str) -> list:
    """Der Protokolltext, zerlegt an den TOP-Marken.

    Was vor der ERSTEN Marke steht (Deckblatt, Anwesenheit, Tagesordnung),
    gehört zu keinem Abschnitt und fällt weg. Welche Marken überhaupt
    schneiden, entscheidet `_marken` — ein Querverweis im Fließtext ist keine
    Überschrift."""
    starts = _marken(text)
    return [text[s:(starts[i + 1] if i + 1 < len(starts) else len(text))]
            for i, s in enumerate(starts)]


def _nummer_muster(vorlagennummer: str):
    """Sucht die Vorlagennummer als Ganzes.

    Die beiden negativen Anker sind der Grund für diese Funktion, und beide
    stehen für einen gemessenen Fall:
    - RECHTS: 'VO/2026/118' darf 'VO/2026/118-1' NICHT treffen — das ist eine
      andere Vorlage (die Ergänzung/der Änderungsantrag dazu) und steht meist
      im direkt folgenden Unter-TOP.
    - LINKS: manches Portal nummeriert ohne Präfix ('47/2026'), und ohne diesen
      Anker trifft '7/2026' mitten in '47/2026'. Über die Auszug-Labels des
      Bestands gemessen: 19 Fälle, in denen bisher allein die
      Mehrdeutigkeitsregel eine falsche Zuordnung verhinderte — stünde die
      längere Nummer nicht im Bestand, hätte die kürzere still gewonnen."""
    return re.compile(r"(?<![\w/.-])" + re.escape(vorlagennummer.strip())
                      + r"(?![\w/.-])")


# Woran der RUMPF eines Abschnitts beginnt. Alles ab hier ist Fließtext, und
# eine Vorlagennummer darin ist ein Zitat, keine Überschrift.
#
# Das ist die schärfere Fassung von `KOPF_FENSTER` und der Grund, warum der
# beobachtete Fehler auftrat: der Abschnitt eines Änderungsantrags („<Nummer>-01")
# nennt im BESCHLUSSTEXT die Ursprungsvorlage („… beschließt das Konzept …
# (Anlage zur Vorlage <Nummer>) …"). Das Zitat steht rund 450 Zeichen tief,
# also noch im 600er-Fenster — die Beschlussvorlage sammelte den Abschnitt
# ihres eigenen Änderungsantrags ein, und weil er der spätere mit Ergebnis-
# Marker ist, gewann er. Aus „Mehrheitlich angenommen" wurde „Mehrheitlich
# abgelehnt".
#
# Bewusst über die RUMPF-Marke und nicht über „welche Nummer steht zuerst":
# eine Sammel-Überschrift („TOP 3.4 Zuschussanträge der Vereine <Nummer A>
# <Nummer B> …") führt mehrere Vorlagen NEBENEINANDER auf, und die
# gehören wirklich alle dazu. Die Zuerst-Regel gab den Abschnitt nur der ersten
# und kostete am Korpus 58 Auszüge, 44 davon mit dem eigenen Betreff im Text.
# Die Rumpf-Regel behält sie und wirft trotzdem mehr Geister-Abschnitte weg
# (Abschnitte, die mitten im Satz beginnen: 57 -> 30, gegenüber 33 bei der
# Zuerst-Regel).
_RUMPF = re.compile(r"\b(?:Beratungsverlauf|Beschluss|Beschlussvorschlag|"
                    r"Abstimmungsergebnis|Beratungsergebnis|Sachverhalt|"
                    r"Abweichender\s+Beschluss)\s*:", re.I)


def kopf_ende(abschnitt: str, fenster: int = KOPF_FENSTER) -> int:
    """Bis wohin der KOPF eines Abschnitts reicht.

    Der kleinere von zwei Werten: das feste `KOPF_FENSTER` und der Beginn des
    Rumpfs. Findet sich keine Rumpf-Marke (nicht jede RIS-Familie schreibt
    eine), bleibt es beim Fenster wie bisher.

    Die Marke wird etwas ÜBER dem Fenster gesucht, damit ein knapp dahinter
    liegendes „Beschluss:" das Fenster trotzdem nicht ausweitet — es kann nur
    kürzen, nie verlängern.
    """
    m = _RUMPF.search(abschnitt or "", 0, fenster + 200)
    return min(fenster, m.start()) if m else fenster


def auszug_aus_protokoll(text: str, vorlagennummer: str, maxlen: int = MAX_AUSZUG,
                         _abschnitte=None):
    """Der Protokollabschnitt zu dieser Vorlagennummer, oder None.

    Die Nummer muss in der ÜBERSCHRIFT des Abschnitts stehen (`kopf_ende`), nicht
    irgendwo in seinem Fließtext — sonst gehört der Abschnitt einer anderen
    Vorlage, die ihn dort nur zitiert.

    Kommt die Nummer in mehreren Abschnitten vor, gewinnt der LETZTE mit
    Ergebnis-Marker; ohne jeden Marker der letzte überhaupt (eine Vorlage wird
    im späteren Abschnitt behandelt und im früheren höchstens erwähnt).

    `_abschnitte` ist der Sparschalter für `aktualisiere_index`: die Zerlegung
    hängt nur am Text, nicht an der Nummer, und wurde sonst je Kandidat erneut
    gerechnet — bei einer großen Kommune tausendfach pro Protokoll (gemessen
    fast dreimal so lang).
    """
    if not text or not vorlagennummer:
        return None
    muster = _nummer_muster(vorlagennummer)
    treffer = [a for a in (abschnitte(text) if _abschnitte is None else _abschnitte)
               if (m := muster.search(a)) and m.start() <= kopf_ende(a)]
    if not treffer:
        return None
    mit_ergebnis = [a for a in treffer if _ERGEBNIS_MARKER.search(a)]
    return _gekuerzt((mit_ergebnis or treffer)[-1].strip(), maxlen)


def _gekuerzt(auszug: str, maxlen: int) -> str:
    """Kürzt auf maxlen und behält dabei Kopf UND Schluss (s. KOPF_ANTEIL)."""
    if len(auszug) <= maxlen:
        return auszug
    platz = maxlen - len(AUSLASSUNG)
    kopf = int(platz * KOPF_ANTEIL)
    return auszug[:kopf] + AUSLASSUNG + auszug[len(auszug) - (platz - kopf):]


def hat_ergebnis(auszug: str) -> bool:
    """Trägt der Abschnitt eine Behandlung (Beschluss/Abstimmung) — oder wurde
    die Vorlage dort nur erwähnt?"""
    return bool(auszug and _ERGEBNIS_MARKER.search(auszug))


# --- Vom Sitzungs-PDF zum extrahierten Text --------------------------------

def sitzungs_text_key(slug: str, pdf_url: str):
    """GCS-Key des Text-Sidecars eines Sitzungs-PDFs, oder None.

    Bewusst über die Funktionen der Volltext-Pipeline (build_fulltext_db)
    statt einer eigenen Ableitung: der Sidecar entsteht dort, und zwei
    Ableitungen würden bei der nächsten Key-Änderung auseinanderlaufen
    (dieselbe Falle, vor der der Docstring von _docid_from_url warnt)."""
    praefix = f"{s3util.PUBLIC_BASE}/{slug}/sitzungen/"
    if not pdf_url or not pdf_url.startswith(praefix):
        return None
    key = unquote(pdf_url[len(s3util.PUBLIC_BASE) + 1:])
    return ftidx._text_key(slug, ftidx._session_docid(key, slug))


# --- Fundstellen-Index -----------------------------------------------------
# Artefakt data/protokoll-index.json, rein pipeline-intern. Das Frontend liest
# ihn NIE — den fertigen Kontextblock bekommt es aus data/summary-kontext.json
# (geschrieben von build_summaries).
#
#   {"gescannt":  {"<protokoll-pdf-url>": <zeichenzahl des sidecars>},
#    "fundstellen": {"<vorlage-id>": [{sitzung_id, gremium, sitzungsdatum,
#                                      pdf_url, auszug, ergebnis}, ...]}}
#
# `gescannt` ist der Inkrement-Schluessel: ein Protokoll wird genau einmal
# ausgewertet. Die Zeichenzahl steht dort statt eines bloßen True, damit ein
# spaeter per OCR gefuelltes oder neu extrahiertes Sidecar erkennbar bleibt.

INDEX_KEY = "data/protokoll-index.json"


def leerer_index() -> dict:
    return {"gescannt": {}, "fundstellen": {}}


def _protokoll_dokumente(sitzung: dict) -> list:
    """Die auswertbaren Sitzungsdokumente: Protokoll, sonst Beschlussuebersicht.

    Die Beschlussuebersicht trägt denselben Beschlusstext ohne den
    Beratungsverlauf — als Rückfall besser als nichts, aber nie zusätzlich
    (sonst stuende derselbe Beschluss zweimal im Modell-Input).

    Protokollauszüge laufen NICHT hierueber: sie brauchen keine Segmentierung
    und eine eigene Zuordnungsregel (s. `_auszug_dokumente`)."""
    docs = list(sitzung.get("dokumente") or [])
    protokolle = [d for d in docs if d.get("doktyp") == "protokoll"]
    return protokolle or [d for d in docs if d.get("doktyp") == "beschlussuebersicht"]


def _auszug_dokumente(sitzung: dict) -> list:
    """Die Protokollauszüge einer Sitzung (je einer zu genau EINEM Punkt)."""
    return [d for d in (sitzung.get("dokumente") or [])
            if d.get("doktyp") == "protokollauszug"]


# Wie stark eine Fundstelle wiegt, wenn dieselbe Vorlage in derselben Sitzung
# aus mehreren Quellen belegt ist. Das Vollprotokoll gewinnt: es traegt den
# ganzen Beratungsverlauf und ist der genehmigte Endstand, waehrend der Auszug
# ein Zwischenstand sein kann. Der Auszug schlaegt die Beschlussuebersicht,
# weil er den Verlauf mitbringt, den die Uebersicht weglaesst.
_QUELLEN_RANG = {"protokoll": 3, "protokollauszug": 2, "beschlussuebersicht": 1}


def _rang(fundstelle: dict) -> int:
    # Alt-Eintraege ohne `quelle` stammen ausnahmslos aus dem Vollprotokoll-
    # bzw. BUE-Pfad; sie als Protokoll zu werten haelt den Bestand unberuehrt.
    rang = _QUELLEN_RANG.get(fundstelle.get("quelle") or "protokoll", 0)
    # Über den Betreff zugeordnet wiegt weniger als jede Nummer, außer der
    # Beschlussübersicht: ein später eintreffender Auszug verdrängt sie.
    return rang - 1.5 if fundstelle.get("zuordnung") == "betreff" else rang


def _fundstelle(sitzung: dict, doc: dict, auszug: str, zuordnung=None) -> dict:
    f = {"sitzung_id": sitzung.get("id"), "gremium": sitzung.get("gremium"),
         "sitzungsdatum": sitzung.get("sitzungsdatum"),
         "pdf_url": doc.get("url"), "auszug": auszug,
         "ergebnis": hat_ergebnis(auszug),
         "quelle": doc.get("doktyp") or "protokoll"}
    if zuordnung:
        f["zuordnung"] = zuordnung
    return f


# Ab wie vielen Zeichen ein Betreff als Zuordnungsschluessel taugt. Kurze
# Betreffs wie "Bericht" oder "Verschiedenes" stehen in jeder zweiten Sitzung.
_BETREFF_MINDESTLAENGE = 12


def _geplaettet(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip().lower()


def _nummern_treffer(haystack: str, kandidaten) -> list:
    """Die Vorlagennummern aus `kandidaten`, die in `haystack` vorkommen.

    Eine ECHTE Schachtelung wird dabei aufgelöst: manches RIS führt die Ergänzung
    einer Vorlage als eigene Vorlage mit eigener Nummer, und "BV-31/2025" ist
    Präfix von "BV-31/2025 Erg. 1". Im Label "Beschlußtext BV-31/2025 Erg. 1
    (öffentlich) …" treffen deshalb beide — der Lookahead von `_nummer_muster`
    greift hier nicht, weil auf die kürzere Nummer ein Leerzeichen folgt. Als
    Mehrdeutigkeit behandelt kostete das 151 von 2.804 Auszügen ihre Zuordnung,
    obwohl die Antwort eindeutig ist: die längere Nummer ist die spezifischere.

    Aufgelöst wird NUR die Schachtelung. Nennt ein Auszug zwei voneinander
    unabhängige Vorlagen, bleiben beide stehen — dann ist die Lage wirklich
    mehrdeutig, und der Aufrufer verzichtet auf eine Zuordnung.

    Die Bindestrich-Form ("VO/2026/118-1") ist davon unberührt: dort verhindert
    der Lookahead schon den Treffer der kürzeren Nummer, es gibt gar nichts
    aufzulösen.
    """
    treffer = [(nummer, vid) for nummer, _betreff, vid in kandidaten
               if nummer and _nummer_muster(nummer).search(haystack)]
    if len(treffer) < 2:
        return treffer
    return [(n, vid) for n, vid in treffer
            if not any(m != n and m.startswith(n) for m, _v in treffer)]


def vorlage_fuer_auszug(label: str, text: str, kandidaten) -> str:
    """Zu welcher Vorlage gehoert dieser Auszug? Vorlagen-Id oder None.

    `kandidaten` = [(vorlagennummer, betreff, vorlage_id), ...] der Kommune.

    Drei Stufen, absteigend nach Belastbarkeit — und in JEDER Stufe gilt: mehr
    als ein Treffer heisst KEIN Treffer (dieselbe Regel wie in
    `beratungstermine`; ein falsch zugeordneter Auszug laesst das Modell einen
    fremden Beschluss berichten, und das ist schlimmer als eine Luecke):

    1. **Die Vorlagennummer im LABEL.** Manches RIS schreibt sie dorthin
       ("Beschlußtext <Nummer> (öffentlich) <Gremium> <Datum>") — die
       zeichengenaueste Zuordnung, die es gibt.
    2. **Die Vorlagennummer im KOPF des Textes.** Ein cc-eGov-Auszug nennt sie
       in der TOP-Ueberschrift ("TOP 4.3. <Betreff> <Nummer>"). Der Kopf
       endet hier ueber `kopf_ende` an derselben Rumpf-Marke wie beim
       Vollprotokoll — und aus demselben Grund: der Auszug eines
       Änderungsantrags nennt im Beschlusstext die Ursprungsvorlage ("… (Anlage
       zur Vorlage <Nummer>) …"), und beide Nummern lagen im 600er-Fenster.
       Das ergab ZWEI Treffer, also Mehrdeutigkeit, also keine Zuordnung — und
       weil die URL trotzdem als `gescannt` vermerkt wird, war der Auszug bis
       zum naechsten `--rebuild-protokolle` verloren. Der negative Lookahead
       haelt weiterhin `VO/2026/118-1` von `VO/2026/118` fern.
    3. **Der Betreff im Label.** Manches OParl-RIS nennt im Auszug KEINE
       Vorlagennummer, weder im Dateinamen noch im Text — nur den Betreff, und
       der steht dank `adapter_oparl.auszug_docs` im Label. Nur ab
       `_BETREFF_MINDESTLAENGE` Zeichen, sonst traefe "Bericht" ueberall.
    """
    lab, txt = label or "", text or ""
    treffer = _nummern_treffer(lab, kandidaten)
    if len(treffer) == 1:
        return treffer[0][1]
    if not treffer:
        treffer = _nummern_treffer(txt[:kopf_ende(txt)], kandidaten)
        if len(treffer) == 1:
            return treffer[0][1]
        if not treffer:
            lab_norm = _geplaettet(lab)
            treffer = [vid for _nummer, betreff, vid in kandidaten
                       if betreff and len(betreff.strip()) >= _BETREFF_MINDESTLAENGE
                       and _geplaettet(betreff) in lab_norm]
            if len(treffer) == 1:
                return treffer[0]
    return None


# Was die Extraktion in einen Betreff streut: das weiche Trennzeichen, das
# Ersatzzeichen und den Trennstrich am Zeilenende („Haushaltssat- zung",
# „Ta- gesordnung"). Beide Seiten laufen durch dieselbe Regel, ein echtes
# „Bau- und" wird also auf beiden Seiten gleich verkürzt.
_TRENNUNG = re.compile(r"[\xad\uffff]\s*|(?<=[a-zäöüß])-\s+(?=[a-zäöüß])")
# So viel vom Betreff muss im Kopf stehen. Lange Betreffs bricht die Quelle
# im Abschnitt nicht anders um als in der Vorlage, aber Satzzeichen und
# Klammern am Ende schwanken.
_BETREFF_ANKER = 60
# Wie weit hinter dem Abschnittsbeginn der Betreff anfangen darf: nur die Marke
# („zu 12", „TOP 7.5") steht davor. Tiefer im Kopf steht er in einer
# Aufzählung („TOP 4 Tagesordnung: 1 . 2 . …") oder hinter einem Seitenkopf,
# und das ist nicht sein Abschnitt.
_BETREFF_VORLAUF = 25
# Steht hinter der Marke eine Klammer oder ein Anführungszeichen, zitiert der
# Satz den Punkt nur: „den TOP 6 (Kita-Bedarfsplanung) vorzuziehen", „TOP 12
# „Neubau eines Bolzplatzes …" zu vertagen". Eine Überschrift setzt ihren
# Betreff nie so.
# Was vor einer Marke steht, wenn sie ein Querverweis ist: „den TOP 6", „und
# TOP 13", „zum TOP 7.3 erledigt". Bewusst OHNE das blanke „zu":
# Manches Portal überschreibt jeden Punkt mit „zu TOP 7.5 <Betreff>".
_VERWEIS_VOR = re.compile(
    r"(?:\b(?:[Dd]e[nrms]|[Dd]ie|[Dd]as|zum|zur|unter|und|oder|sowie|bzw|ab|bis|"
    r"nach|mit|über|für|im|vom)\.?|[,;])\s+$")
# Endet ein Abschnitt mit einem Bindewort, geht die Zeile in die nächste Marke
# über: „TOP 12 Neubau … und TOP 13 Konzept … zu vertagen".
_AUFZAEHLUNG = re.compile(r"(?:\b(?:und|oder|sowie|bzw)\.?|[,;])\s*$")
_ZITAT_HINTER_MARKE = re.compile(r"^\s*\S+\s+[\d.]+[.:]?\s*[(\[„“”\"«»‚‘']")


def _flach(text: str) -> str:
    return re.sub(r"[^0-9a-zäöüß]+", " ", _TRENNUNG.sub("", text or "").lower()).strip()


def vorlagen_ueber_betreff(teile, kandidaten, alle_nummern=(), offen=None) -> dict:
    """{vorlage_id: abschnitt} für Abschnitte ohne Vorlagennummer im Kopf.

    ALLRIS net in den Ämtern eines Kreises nennt die Vorlagennummer nur
    in der Tagesordnung, und die zerfällt beim Extrahieren in Spalten
    (Betreffs, Nummern, Vorlagen getrennt). Der Abschnitt „Zu 3. <Betreff> …"
    trägt dafür den Betreff der Vorlage. Die Schranken halten den Weg so
    streng wie die Nummer:

    - `kandidaten` sind nur die Vorlagen, deren Beratungsfolge GENAU diese
      Sitzung nennt (Gremium und Datum), nicht die ganze Kommune; zugeordnet
      wird nur, wer in `offen` steht, die Mehrdeutigkeit zählt aber über alle
      (eine Ergänzung „-1" mit dem Betreff der Stammvorlage teilt den Abschnitt);
    - ein Abschnitt mit einer Vorlagennummer im Kopf gehört dem Nummern-Weg;
    - der Betreff ist die Überschrift: er beginnt direkt hinter der Marke
      (`_BETREFF_VORLAUF`), als ganze Wörter (ein kurzer Betreff
      „Bebauungsplan Nr. 8" trifft nicht „… Nr. 80"), nicht in Klammern oder
      Anführungszeichen (`_ZITAT_HINTER_MARKE`);
    - ein Querverweis ist keine Überschrift: steht vor der Marke ein Bindewort
      oder Artikel (`_VERWEIS_VOR`, „den TOP 6", „und TOP 13"), oder geht die
      eigene Zeile mit „und"/„oder"/Komma in die nächste Marke über („TOP 12 …
      und TOP 13 … zu vertagen"), fällt der Abschnitt weg;
    - mehrdeutig heißt kein Treffer, in beide Richtungen.
    """
    def verweis(i):
        vor = teile[i - 1][-14:] if i else ""
        nach = teile[i][-14:] if i + 1 < len(teile) else ""
        return bool(vor and _VERWEIS_VOR.search(vor)) or bool(nach and _AUFZAEHLUNG.search(nach))

    koepfe = []
    for i, a in enumerate(teile):
        kopf = a[:kopf_ende(a)]
        frei = not (verweis(i) or _nummern_treffer(kopf, alle_nummern)
                    or _ZITAT_HINTER_MARKE.match(a))
        koepfe.append(_flach(kopf) if frei else None)
    treffer = {}
    for _nummer, betreff, vid in kandidaten:
        voll = _flach(betreff)
        b = voll[:_BETREFF_ANKER]
        if len(b) < _BETREFF_MINDESTLAENGE:
            continue
        muster = re.compile(r"(?<![^ ])" + re.escape(b)
                            + (r"(?![^ ])" if len(voll) <= _BETREFF_ANKER else ""))
        orte = [i for i, k in enumerate(koepfe)
                if k and (m := muster.search(k)) and m.start() <= _BETREFF_VORLAUF]
        if len(orte) == 1:
            treffer[vid] = orte[0]
    belegt = collections.Counter(treffer.values())
    return {vid: teile[i] for vid, i in treffer.items()
            if belegt[i] == 1 and (offen is None or vid in offen)}

def _sortiert(fundstellen: list) -> list:
    """Chronologisch — die Beratung laeuft von der Vorberatung zur Entscheidung,
    und genau diese Reihenfolge braucht das Modell für die Fallunterscheidung."""
    return sorted(fundstellen, key=lambda f: (f.get("sitzungsdatum") or "",
                                              f.get("sitzung_id") or ""))


def aktualisiere_index(s3, *, sitzungen: list, vorlagen: list, index: dict = None,
                       max_neu: int = None, rebuild: bool = False,
                       log=print) -> dict:
    """Wertet noch nicht gescannte Sitzungsprotokolle aus und pflegt den Index.

    `vorlagen` = die Index-Records, für die überhaupt gesucht wird (der
    Aufrufer filtert auf die Vorlagenarten mit Protokoll-Prompt). Gibt den
    aktualisierten Index zurueck; das Schreiben macht `schreibe_index`.

    Ein Protokoll mit LEEREM Sidecar (Bild-Scan vor dem OCR-Lauf) wird bewusst
    NICHT als gescannt vermerkt — sonst bliebe es für immer unausgewertet.

    rebuild=True wertet auch schon gescannte Protokolle erneut aus (nötig, wenn
    sich die Auszug-Regeln geändert haben)."""
    index = index if index is not None else leerer_index()
    if rebuild:
        index["gescannt"] = {}
    gescannt = index.setdefault("gescannt", {})
    fundstellen = index.setdefault("fundstellen", {})

    nummern = {}
    termine = {}   # (slug, datum, Gremium flach) -> Kandidaten für den Betreff-Weg
    gesucht = {rec.get("id") for rec in vorlagen if rec.get("id")}
    for rec in vorlagen:
        nummer = (rec.get("vorlagennummer") or "").strip()
        eintrag = (nummer, (rec.get("betreff") or "").strip(), rec.get("id"))
        if nummer and rec.get("id"):
            nummern.setdefault(rec.get("slug"), []).append(eintrag)
        for b in (rec.get("beratungen") or []) if rec.get("id") else []:
            if b.get("sitzungsdatum") and b.get("gremium"):
                termine.setdefault((rec.get("slug"), b["sitzungsdatum"],
                                    _flach(b["gremium"])), []).append(eintrag)

    def _text_von(slug, url):
        key = sitzungs_text_key(slug, url)
        blob = s3.get_blob(key) if key else None
        return (blob.download_as_bytes().decode("utf-8", "replace")
                if blob is not None else "")

    def _vergessen(url):
        """Alle Fundstellen DIESES Dokuments verwerfen, bevor es neu gelesen wird.

        Ohne diesen Schritt raeumt der Rebuild nur auf, wo die neuen Regeln fuer
        dasselbe Paar (Vorlage, PDF) wieder einen Treffer liefern — `_eintragen`
        faellt ja gar nicht an, wenn nichts gefunden wird. Ein Geister-Abschnitt,
        den die reparierte Segmentierung nicht mehr erzeugt, ueberlebte deshalb
        den Rebuild, inklusive seines `ergebnis: True` und damit seines Urteils
        im Explorer-Filter. Gemessen am Prod-Index nach dem Lauf vom 2026-09-16:
        35 solche Vollprotokoll-Segmente, alle mit Ergebnis, alle mit einem
        fremden Punkt im Kopf („TOP 9 wird verwiesen. Beschlussvorschlag: …").

        Das ist KEIN Bruch der Additiv-Regel: verworfen wird nur, was aus genau
        diesem Dokument stammt, und genau dieses Dokument wird im selben Atemzug
        neu ausgewertet. Alles andere bleibt unangetastet — auch die Fundstellen
        derselben Vorlage aus anderen Protokollen.

        Nebenwirkung, die einen zweiten Defekt mit erledigt: Alt-Eintraege ohne
        `quelle` zaehlen in `_rang` als Vollprotokoll (Rang 3) und verdraengten
        damit einen neu gefundenen Protokollauszug (Rang 2) — auch dann, wenn sie
        in Wahrheit aus einer Beschlussuebersicht (Rang 1) stammten. Nach einem
        vollen Rebuild traegt jede Fundstelle ihre `quelle`.
        """
        for vid, liste in list(fundstellen.items()):
            rest = [f for f in liste if f.get("pdf_url") != url]
            if len(rest) == len(liste):
                continue
            if rest:
                fundstellen[vid] = rest
            else:
                del fundstellen[vid]

    def _eintragen(vid, sitzung, doc, url, auszug, zuordnung=None):
        """Traegt eine Fundstelle ein — hoechstens EINE je Vorlage und Sitzung.

        Dieselbe Vorlage kann in derselben Sitzung aus mehreren Quellen belegt
        sein (der Auszug erscheint Wochen vor der Niederschrift, danach liegen
        beide vor). Zweimal derselbe Beschluss im Modell-Input ist genau das,
        was der Docstring von `_protokoll_dokumente` seit jeher vermeidet —
        also entscheidet `_QUELLEN_RANG`, welche bleibt."""
        neue = _fundstelle(sitzung, doc, auszug, zuordnung)
        andere, verdraengt = [], False
        for f in fundstellen.get(vid, []):
            if f.get("pdf_url") == url:
                continue                       # eigener Neustand
            if f.get("sitzung_id") == neue["sitzung_id"]:
                if _rang(f) >= _rang(neue):
                    verdraengt = True
                else:
                    continue                   # schwaechere Quelle faellt raus
            andere.append(f)
        fundstellen[vid] = _sortiert(andere if verdraengt else andere + [neue])

    def _ueber_betreff(sitzung, beraten, ueber_betreff):
        """Der Betreff-Weg füllt nur Lücken: nach den Auszügen derselben
        Sitzung, und nur für Vorlagen, die für sie noch keine Fundstelle
        haben (s. `vorlagen_ueber_betreff`)."""
        for doc, url, teile in ueber_betreff:
            offen = {k[2] for k in beraten
                     if not any(f.get("sitzung_id") == sitzung.get("id")
                                for f in fundstellen.get(k[2], []))}
            for vid, abschnitt in vorlagen_ueber_betreff(
                    teile, beraten, nummern.get(sitzung.get("slug"), []), offen).items():
                _eintragen(vid, sitzung, doc, url, _gekuerzt(abschnitt.strip(), MAX_AUSZUG),
                           zuordnung="betreff")
        ueber_betreff.clear()

    neu = 0
    for sitzung in sitzungen:
        slug = sitzung.get("slug")
        beraten = termine.get((slug, sitzung.get("sitzungsdatum"),
                               _flach(sitzung.get("gremium"))), [])
        am_top = any(d.get("vorlage_source_id") for d in _auszug_dokumente(sitzung))
        if not nummern.get(slug) and not beraten and not am_top:
            continue
        ueber_betreff = []   # (doc, url, teile): erst nach den Auszügen, s. unten
        for doc in _protokoll_dokumente(sitzung):
            url = doc.get("url") or ""
            if url in gescannt:
                continue
            if max_neu is not None and neu >= max_neu:
                _ueber_betreff(sitzung, beraten, ueber_betreff)
                return index
            text = _text_von(slug, url)
            if not text.strip():
                continue                       # wartet auf OCR/Extraktion
            neu += 1
            # Erst den Alt-Stand DIESES Dokuments verwerfen, dann neu auswerten.
            _vergessen(url)
            # Einmal zerlegen, dann alle Kandidaten darauf laufen lassen.
            teile = abschnitte(text)
            for nummer, _betreff, vid in nummern.get(slug, []):
                auszug = auszug_aus_protokoll(text, nummer, _abschnitte=teile)
                if auszug:
                    _eintragen(vid, sitzung, doc, url, auszug)
            if beraten:
                ueber_betreff.append((doc, url, teile))
            gescannt[url] = len(text)
        for doc in _auszug_dokumente(sitzung):
            url = doc.get("url") or ""
            if url in gescannt:
                continue
            if max_neu is not None and neu >= max_neu:
                _ueber_betreff(sitzung, beraten, ueber_betreff)
                return index
            text = _text_von(slug, url)
            if not text.strip():
                continue                       # wartet auf OCR/Extraktion
            neu += 1
            _vergessen(url)
            # Keine Segmentierung: das Dokument IST der Abschnitt. Nennt die
            # Quelle die Vorlage des Punktes (more! rubin), entscheidet allein
            # sie: ist die nicht gesucht (andere Art), bleibt der Auszug ohne
            # Fundstelle, statt dass eine Textregel eine andere einsetzt.
            # Sonst die drei Stufen aus `vorlage_fuer_auszug`.
            if doc.get("vorlage_source_id"):
                vid = f"{slug}:{str(doc['vorlage_source_id']).strip()}"  # store.make_id
                vid = vid if vid in gesucht else None
            else:
                vid = vorlage_fuer_auszug(doc.get("label"), text, nummern.get(slug, []))
            if vid:
                _eintragen(vid, sitzung, doc, url, _gekuerzt(text.strip(), MAX_AUSZUG))
            # Auch ohne Zuordnung als gescannt vermerken: ein zweiter Lauf
            # ueber denselben Text liefert dasselbe Nichts.
            gescannt[url] = len(text)
        _ueber_betreff(sitzung, beraten, ueber_betreff)
    if neu:
        log(f"[protokoll-index] {neu} Protokolle ausgewertet, "
            f"{len(fundstellen)} Vorlagen mit Fundstelle")
    return index


def lade_index(s3) -> dict:
    daten = s3util.get_json(s3, INDEX_KEY, default=None)
    if not isinstance(daten, dict):
        return leerer_index()
    daten.setdefault("gescannt", {})
    daten.setdefault("fundstellen", {})
    return daten


def _merge_index(alt: dict, neu: dict) -> dict:
    """Fremden Stand und eigenen zusammenlegen; je Schlüssel gewinnt der eigene.

    Rein, billig und WIEDERHOLBAR — `cas_update` lässt den Mutator bei einem
    Konflikt ein zweites Mal laufen, er darf also nichts Teures tun und nichts
    ausserhalb hochzählen.

    Additiv, weil der Index im Normalbetrieb nur wächst: `gescannt` bekommt
    ausgewertete Protokolle dazu, `fundstellen` die Treffer daraus. Wer einen
    Schlüssel neu gescannt hat, hat den frischeren Stand — deshalb gewinnt der
    eigene Wert, und alles, was nur der andere kennt, bleibt erhalten.
    """
    alt = alt if isinstance(alt, dict) else leerer_index()
    return {
        **alt, **neu,
        "gescannt": {**(alt.get("gescannt") or {}), **(neu.get("gescannt") or {})},
        "fundstellen": {**(alt.get("fundstellen") or {}),
                        **(neu.get("fundstellen") or {})},
    }


def schreibe_index(s3, index: dict, *, ersetzend: bool) -> None:
    """Index zurückschreiben — MIT Precondition, nie unbedingt.

    Warum das hier zwingend ist: `build_summaries.run` lädt den Index zu
    Lauf-BEGINN und schreibt ihn am ENDE zurück. Zwischen beidem liegen bei
    einem Rebuild Stunden. Schrieb dieser Weg unbedingt, machten zwei
    überlappende Läufe sich spurlos rückgängig — letzter Schreiber gewinnt,
    ohne Fehler, ohne Log. Seit der Aufteilung des Stundenlaufs (16.09.2026)
    ist das kein Randfall mehr: der Nachlauf-Job schreibt den Index, und ein
    Hand-Lauf von `build_summaries` daneben ist Alltag.

    `ersetzend=True` ist der Rebuild: er ENTFERNT veraltete Fundstellen, und
    ein additiver Merge holte sie aus dem fremden Stand zurück — der Rebuild
    liefe durch, meldete Erfolg, und die Geister-Segmente stünden wieder da.
    Ersetzend heisst aber nicht bedingungslos: auch dieser Weg läuft über
    `cas_update` und fällt damit nie in einen halben fremden Schreibvorgang.
    Ein Rebuild überschreibt allerdings, was ein paralleler Lauf beigetragen
    hat — er sollte der einzige Schreiber sein.

    **`ersetzend` hat bewusst keinen Default.** Die verallgemeinerbare Regel
    hinter beiden bisherigen Fällen: ein additiver Merge kann ein vollständiges
    Löschen prinzipiell nie abbilden — er kennt nur „vorhanden" und „nicht
    erwähnt", und beides liest er als „behalten". Wer entfernt statt ergänzt,
    braucht deshalb immer `ersetzend=True`. Mit einem Default erbte jeder neue
    Aufrufer diesen Fehler stillschweigend; so ist er am 16.09.2026 gleich
    zweimal entstanden (Rebuild und Reparatur-Werkzeug). Also muss sich jeder
    Aufrufer entscheiden.
    """
    if ersetzend:
        # Laut sagen, was passiert: dieser Weg verwirft, was ein paralleler Lauf
        # beigetragen hat. Wer das im Log sieht, kann eine verschwundene
        # Fundstelle zuordnen, statt sie fuer einen Geist zu halten.
        print(f"[protokoll-index] ERSETZENDER Schreibvorgang: "
              f"{len(index.get('gescannt') or {})} gescannt, "
              f"{len(index.get('fundstellen') or {})} Vorlagen mit Fundstelle — "
              f"paralleler Beitrag geht dabei verloren", flush=True)
    mutator = (lambda _alt: index) if ersetzend else (lambda alt: _merge_index(alt, index))
    s3util.cas_update(
        s3, INDEX_KEY, mutator, default=leerer_index(),
        content_type="application/json; charset=utf-8",
        cache_control="public, max-age=300")


def fundstellen_fuer(index: dict, vorlage_id: str) -> list:
    return list((index.get("fundstellen") or {}).get(vorlage_id) or [])
