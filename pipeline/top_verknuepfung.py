"""TOP -> Vorlage verknuepfen.

Ein Tagesordnungspunkt nennt die Vorlage, um die es geht — mal ueber die
Quell-Kennung (VOLFDNR, __kvonr, schriftgutId, OParl-paper-Tail), mal nur ueber
die angezeigte Vorlagennummer, mal nur ueber den Betreff. Diese Datei macht
daraus den Ratsmonitor-Schluessel `<slug>:<source_id>`.

Drei Regeln, die nicht aus dem Code folgen:

1. **Niemals ueber Kommunengrenzen.** Vorlagennummern sind nur JE KOMMUNE
   eindeutig; "VO/2026/1" gibt es in fast jeder. Ein Match ueber den ganzen
   Index waere ein Link auf ein fremdes Dokument, und zwar ein plausibel
   aussehender.
2. **Bei Mehrdeutigkeit kein Match.** Lieber der Link ins Ratsinformations-
   system als ein falscher Link in den Ratsmonitor. Ein falscher Link kostet
   Vertrauen, ein fehlender nur einen Klick.
3. **Betreff nur als letzter Ausweg.** Der OParl-Dialekt cc-eGov liefert an
   seinen agendaItems KEINE `consultation` und am Paper keine Rueckreferenz —
   dort ist der Betreff die einzige Bruecke (gemessen: gut drei Viertel eindeutig). Ueberall
   sonst bleibt er ungenutzt, weil Quell-Kennung und Vorlagennummer genauer sind.
4. **Beim Betreff entscheidet das Sitzungsdatum.** Ein Rat hat wiederkehrende
   Titel („Entgegennahme von Sponsoringleistungen ...", „Besetzung von
   Gremien") — ohne Datum war jeder davon mehrdeutig, und eine Ratssitzung
   stand mit vielen Punkten ohne Link und ohne Zusammenfassung da.
   Gemeint ist die juengste gleichnamige Vorlage, die es zur Sitzung schon gab,
   hoechstens `BETREFF_HORIZONT_TAGE` alt; sonst waere „Besetzung von Gremien"
   in jeder Ratssitzung die Vorlage von 2021. Gibt es keine, die fruehste bis
   `BETREFF_NACHLAUF_TAGE` danach.
"""
import datetime as _dt


# Kommunen, deren Quelle am Tagesordnungspunkt WEDER consultation NOCH
# Vorlagennummer nennt — dort ist der Betreff die einzige Bruecke (Regel 3).
# Steht hier und nicht bei den Aufrufern, damit Kalender-Job und Termin-Nachtrag
# nicht auseinanderlaufen: beide bauen dieselbe Verknuepfung. Betroffen ist der
# OParl-Dialekt cc-eGov; derzeit ist kein solches Portal eingetragen
# (docs/robots-befund.md). Ein neues traegt hier seinen Slug ein.
BETREFF_SLUGS = ()

# Wie alt eine Vorlage zur Sitzung hoechstens sein darf, damit ihr Betreff sie
# traegt. Gemessen ueber alle exakt verknuepften Punkte (Kennung oder Nummer):
# 99 % liegen unter 120 Tagen, der weiteste knapp unter einem Jahr (ein
# Bebauungsplan). 400 laesst das durch und schliesst
# gleichnamige Vorlagen aus frueheren Jahren aus.
BETREFF_HORIZONT_TAGE = 400
# Und wie weit NACH der Sitzung sie freigegeben sein darf: bei cc-eGov nennt
# eine Vorlage in ihrer Beratungsfolge auch Stationen VOR ihrem Datum (dieselbe
# Zahl traegt das Backfill-Rezept, docs/runbook.md).
BETREFF_NACHLAUF_TAGE = 90


def _norm(s) -> str:
    """Vergleichsform: Kleinschreibung, Mehrfach-Leerzeichen zusammengezogen."""
    return " ".join(str(s or "").split()).lower()


def baue_index(vorlagen) -> dict:
    """Baut die Nachschlage-Tabellen aus dem Explorer-Index (einmal je Lauf).

    `vorlagen` = Eintraege aus data/explorer.json (id, slug, source_id,
    vorlagennummer, betreff). Alle drei Tabellen sind je slug getrennt.
    """
    nach_source_id = {}
    nach_nummer = {}
    nach_betreff = {}
    betreff_kandidaten = {}
    bekannt = set()
    for v in vorlagen:
        slug = v.get("slug")
        vid = v.get("id")
        if not slug or not vid:
            continue
        bekannt.add(vid)
        sid = v.get("source_id")
        if sid is None and str(vid).startswith(f"{slug}:"):
            # data/explorer.json traegt kein `source_id`, nur die daraus
            # gebildete id (`store.make_id`). Ohne diese Ableitung blieb die
            # Quell-Kennung im Kalender-Job wirkungslos.
            sid = str(vid)[len(slug) + 1:]
        if sid is not None and str(sid).strip():
            nach_source_id[(slug, str(sid).strip())] = vid
        betreff = _norm(v.get("betreff"))
        if betreff:
            datum = str(v.get("freigabedatum") or "")[:10] or None
            betreff_kandidaten.setdefault((slug, betreff), []).append((datum, vid))
        for tabelle, feld in ((nach_nummer, "vorlagennummer"), (nach_betreff, "betreff")):
            wert = _norm(v.get(feld))
            if not wert:
                continue
            schluessel = (slug, wert)
            # Mehrdeutig -> als solche merken (None), nicht ueberschreiben.
            tabelle[schluessel] = None if schluessel in tabelle else vid
    return {"source_id": nach_source_id, "nummer": nach_nummer, "betreff": nach_betreff,
            "betreff_kandidaten": betreff_kandidaten, "ids": bekannt}


def _betreff_kandidaten(index: dict, slug: str, betreff, tag: str):
    """Gleichnamige Vorlagen im Horizont um den Sitzungstag, als (datum, id).
    None, wenn der Tag kein ISO-Datum ist."""
    try:
        t = _dt.date.fromisoformat(tag)
    except ValueError:
        return None
    frueh = (t - _dt.timedelta(days=BETREFF_HORIZONT_TAGE)).isoformat()
    spaet = (t + _dt.timedelta(days=BETREFF_NACHLAUF_TAGE)).isoformat()
    kandidaten = index.get("betreff_kandidaten", {}).get((slug, _norm(betreff))) or []
    return sorted((d, vid) for d, vid in kandidaten if d and frueh <= d <= spaet)


def _per_betreff(index: dict, slug: str, betreff, sitzungsdatum):
    """Vorlage zum TOP-Namen (Regel 3 und 4). Ohne Sitzungsdatum nur ein
    eindeutiger Name; mit Datum die juengste Vorlage bis zum Sitzungstag, sonst
    die fruehste danach (im Nachlauf)."""
    schluessel = (slug, _norm(betreff))
    tag = str(sitzungsdatum or "")[:10]
    alle = index.get("betreff_kandidaten", {}).get(schluessel) or []
    if len(alle) == 1 and not alle[0][0]:
        return alle[0][1]               # die einzige, undatiert: wie ohne Datum
    passend = _betreff_kandidaten(index, slug, betreff, tag) if tag else None
    if passend is None:
        return index["betreff"].get(schluessel)
    vorher = [p for p in passend if p[0] <= tag]
    if vorher:
        datum = vorher[-1][0]
    elif passend:
        datum = passend[0][0]
    else:
        return None
    ids = [vid for d, vid in passend if d == datum]
    return ids[0] if len(ids) == 1 else None


def verknuepfe_tops(tops, slug: str, index: dict, mit_betreff: bool = False,
                    sitzungsdatum=None) -> list:
    """Setzt `vorlage_id` an jedem TOP, soweit eindeutig auffloesbar.

    Reihenfolge: Quell-Kennung schlaegt Vorlagennummer schlaegt Betreff. Gibt
    eine NEUE Liste zurueck; die Eingabe bleibt unveraendert.

    `mit_betreff` schaltet den Rueckfall ueber den Betreff frei — bewusst
    per Flag und nicht immer an: er ist unschaerfer als die anderen beiden und
    wird nur dort gebraucht, wo die Quelle nichts Besseres hergibt (cc-eGov).
    `sitzungsdatum` entscheidet dann zwischen gleichnamigen Vorlagen (Regel 4).
    """
    out = []
    for top in tops:
        vid = None
        quelle = top.get("vorlage_source_id")
        if quelle:
            vid = index["source_id"].get((slug, str(quelle).strip()))
        if not vid and top.get("vorlagennummer"):
            vid = index["nummer"].get((slug, _norm(top["vorlagennummer"])))
        if not vid and mit_betreff and top.get("betreff"):
            vid = _per_betreff(index, slug, top["betreff"], sitzungsdatum)
        out.append({**top, "vorlage_id": vid})
    return out


def verknuepfe_bestand(sitzungen, index: dict) -> int:
    """Verknuepft die Tagesordnungen des BESTANDS neu, an Ort und Stelle.

    Der Kalender-Job verknuepft nur, solange eine Sitzung vor ihm liegt. Eine
    Vorlage, die erst danach im Index auftaucht (ein Antrag, am Sitzungstag
    veroeffentlicht), bekam ihren Link sonst nie. Rueckgabe: Zahl der
    geaenderten Sitzungen.

    Additiv mit einer Ausnahme: ein Link, den der Index nicht nachbilden kann,
    bleibt stehen (er kann aus einer Adapter-Karte stammen) — AUSSER er hing
    allein am Betreff einer Betreff-Kommune und zeigt auf eine Vorlage
    ausserhalb des Horizonts (Regel 4). Der war geraten, und ein falscher Link
    kostet mehr als ein fehlender.
    """
    geaendert = 0
    if not index.get("ids"):
        return 0                        # leerer Index: nicht geladen, nicht "keine Vorlagen"
    for s in sitzungen or ():
        tops = s.get("tops") if isinstance(s, dict) else None
        if not tops:
            continue
        slug = s.get("slug")
        mit_betreff = slug in BETREFF_SLUGS
        neu = verknuepfe_tops(tops, slug, index, mit_betreff=mit_betreff,
                              sitzungsdatum=s.get("sitzungsdatum"))
        anders = False
        for top, n in zip(tops, neu):
            alt, vid = top.get("vorlage_id"), n["vorlage_id"]
            if not vid and alt:
                nur_betreff = (mit_betreff and not top.get("vorlage_source_id")
                               and not top.get("vorlagennummer"))
                if not nur_betreff:
                    continue
                # Zurueck nur, was ausserhalb des Horizonts liegt. Ein Link auf
                # einen gleichnamigen Kandidaten im Horizont bleibt, auch wenn
                # die Regel heute keinen eindeutigen waehlt.
                tag = str(s.get("sitzungsdatum") or "")[:10]
                im_horizont = _betreff_kandidaten(index, slug, top.get("betreff"), tag) if tag else None
                if im_horizont is None or alt in {v for _, v in im_horizont}:
                    continue
                # Und nur, wenn der Index das Ziel KENNT: fehlt es (leerer oder
                # halber Index), wissen wir nichts ueber sein Datum.
                if alt not in index.get("ids", ()):
                    continue
            if vid != alt:
                top["vorlage_id"] = vid
                anders = True
        geaendert += anders
    return geaendert
