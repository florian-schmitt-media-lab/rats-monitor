#!/usr/bin/env python3
"""Sitzungsergebnisse der Beratungsfolge nachtragen (reine Regel, kein I/O).

**Worum es geht.** Die Beratungsfolge einer Vorlage nennt Gremium, Termin und
Beratungsart ("Vorberatung", "Entscheidung"). Was in der Sitzung herauskam,
steht bei OParl woanders: am Tagesordnungspunkt (`agendaItem.result`). Ohne das
Label standen im Explorer zwei Stationen desselben Gremiums ununterscheidbar
untereinander, beide mit der Pille "Entscheidung" — während das RIS "vertagt"
und "ungeändert beschlossen" auswies (aus der Redaktion gemeldet).

**Was es zusätzlich bewirkt.** `build_beschluss_status` hat eine Stufe
`beratungsfolge`, die die Status-Pille oben auf der Vorlagenseite ohne jeden
Modellaufruf aus genau diesem Feld ableitet (`beschluss_prompt.aus_label`, eine
Allowlist). Ein cc-eGov-Portal trug dort bis dahin nichts bei: Tausende Stationen, kein
einziges Label.

**Die Regel ist additiv.** Ein leerer Wert ersetzt nie einen gefüllten, und ein
gefülltes Label wird auch dann nicht überschrieben, wenn die Karte etwas
anderes sagt. Ein ersetzender Lauf macht sonst still Bestand kaputt.

**Kein Datumscheck nötig.** Ein `result` entsteht erst mit der Nachbereitung
einer Sitzung; für künftige Termine ist das Feld an der Quelle leer.

Die Karte baut `adapter_oparl.ergebnis_map` aus denselben Roh-Meetings, aus
denen `termin_map` den Termin zieht — kein zusätzlicher Abruf.
"""


def fuelle_ergebnisse(record: dict, ergebnis_karte: dict, top_karte: dict = None) -> int:
    """Trägt fehlende Ergebnis-Labels in `record["beratungen"]` nach.

    Zwei Wege, in dieser Reihenfolge:
    1. **consultation-Referenz** (`ergebnis_karte`) — exakt, meint genau EINEN
       Beratungsschritt.
    2. **TOP-Name** (`top_karte` aus `beratungstermine.ergebnisse_aus_meetings`,
       Schlüssel `(vorlage_id, gremium_key, tag)`) — für die Tagesordnungspunkte,
       an denen cc-eGov keine consultation nennt (etwa ein vertagter TOP).
       Nur für Stationen MIT Termin, und nur wenn Gremium und Tag die Station
       innerhalb der Vorlage eindeutig bestimmen.

    Arbeitet in-place und gibt zurück, wie viele Stationen NEU gefüllt wurden
    (0 heißt: nichts zu schreiben).
    """
    if not record or not (ergebnis_karte or top_karte):
        return 0
    from beratungstermine import gremium_key   # zyklischer Import auf Modulebene
    beratungen = record.get("beratungen") or ()
    rid = record.get("id")
    paare = [(gremium_key(b.get("gremium")), b.get("sitzungsdatum")) for b in beratungen]
    n = 0
    for b, paar in zip(beratungen, paare):
        if b.get("beschluss"):
            continue                    # gefüllt schlägt Karte (additiv)
        label = (ergebnis_karte or {}).get(b.get("_consultation"))
        if not label and top_karte and rid and paar[1] and paare.count(paar) == 1:
            label = top_karte.get((rid, *paar))
        if not label:
            continue                    # kein Join-Schlüssel, oder kein Ergebnis
        b["beschluss"] = label
        n += 1
    return n
