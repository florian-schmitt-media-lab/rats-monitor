"""Das Journal der Mitgliedschaften: was ein Lauf gesehen hat, bleibt gesehen.

**Warum es das gibt.** Mitgliedschafts-Zeiträume liefern nur wenige
Familien: OParl und ALLRIS net, der Landkreis halb (`von` ja, `bis` nie).
SessionNet, regisafe und rubin liefern gar nichts: gemessen am 2026-09-16 ist
`von` in keiner SessionNet- oder regisafe-Zeile gefüllt, `wahlperiode` in
keiner einzigen Zeile überhaupt. Für diese Kommunen kann
keine Ansicht sagen, wer wann in einem Gremium saß.

Die vorhandene Snapshot-Mechanik (`store.close_stale_mitgliedschaften`) hilft
dort nicht: `build_personen_all` baut die SQLite-Datenbank in JEDEM Lauf neu, in
einem ephemeren Container. Ohne Vorlauf gibt es nichts zu schließen, `first_seen`
ist immer `run_ts`, und ein ausgeschiedenes Mitglied verschwindet spurlos.

**Warum jetzt.** Die niedersächsische Kommunalwahl war am 13.09.2026, die
Wahlperiode endet am 31.10.2026, die neuen Gremien treten im November zusammen.
Sobald die Ratsinformationssysteme umstellen, ist der Rat 2021–2026 in diesen 35
Kommunen weg.

**Beobachtung, keine Behauptung.** `belegt` sagt „an diesen Tagen stand die
Zeile im RIS", nicht „die Mitgliedschaft begann an diesem Tag" — das wahre Ende
liegt irgendwo zwischen der letzten positiven und der ersten negativen Sichtung,
und genau deshalb stehen beide da (`bis` und `fehlt_seit`). Was die Quelle selbst
datiert, steht daneben in `von`/`bis` und hat Vorrang. Die Ableitung für die
Oberfläche macht `gremien_besetzung.py`.

**Additiv, nie ersetzend.** Ein geschlossenes Intervall wird nie wieder
geöffnet; eine Rückkehr ist ein NEUES Intervall. Ein Slug, den der Lauf nicht
gesehen hat, bleibt unangetastet — geschlossen wird nur, was ein Lauf, der den
Slug wirklich gescrapt hat, nicht mehr findet.
"""
import json
import os

import s3util
import store

HISTORIE_KEY = "data/mitgliedschafts-historie.json"
SCHEMA_VERSION = 1

#: Wie stark der Bestand eines Slugs schrumpfen darf, bevor der Lauf als
#: Leerlieferung gilt. Ein stiller Ausfall (Status 200 mit null Zeilen, umgebautes
#: RIS, WAF-Gate) schriebe sonst eine Massen-Abwahl ins Journal — additiv zwar,
#: aber falsch, und nicht mehr zurückzunehmen.
LEER_QUOTE = float(os.environ.get("HISTORIE_LEER_QUOTE", "0.5"))

#: Unter so vielen bekannten laufenden Zeilen löst ein Slug kein Leer-Signal aus.
#: Bei drei Zeilen ist „eine weniger" kein Ausfall, sondern der Normalfall.
LEER_MINDESTBESTAND = 10


def leer() -> dict:
    """Ein Journal ohne Inhalt — der Startwert für den allerersten Lauf."""
    return {"v": SCHEMA_VERSION, "stand": None, "laeufe": [], "slugs": {}}


def _ist_quell_ende(bis, last_seen) -> bool:
    """Stammt `bis` aus der QUELLE — oder hat `close_stale` es geraten?

    `close_stale_mitgliedschaften` setzt `bis = last_seen = run_ts`. Das ist
    eine Ratedatierung, keine Angabe des RIS; würde das Journal sie übernehmen,
    stünde in einer lokal fortgeführten Datenbank irgendwann ein erfundenes
    Austrittsdatum. Ein echtes Quell-`bis` (SessionNet führt eine Tabelle
    „Mitgliedschaft beendet") trägt ein anderes Datum als den Lauf.

    **Der Test gilt unabhängig vom Eintrittsdatum.** `close_stale` filtert
    nicht auf leeres `von` (`store.py`: `WHERE bis IS NULL AND last_seen < ?`),
    trifft also auch die Zeilen von lkos, ALLRIS net und RIM, die einen
    Eintritt melden und zum Austritt schweigen. Ein `von` als Freibrief zu
    nehmen hiesse, ausgerechnet dort ein geratenes Ende durchzulassen, wo die
    Quelle nie eines liefert — und `gremien_besetzung` läse daraus, dieses RIS
    halte Austritte fest. Der Preis ist ein echtes Quell-`bis`, das zufällig auf
    den Lauftag fällt; es gilt dann als laufend, und die Beobachtung trägt es.

    Das `von` bleibt davon unberührt: es kommt immer aus der Quelle.
    """
    return bool(bis) and bis != last_seen


def lauf_snapshot(conn, slugs, run_ts: str) -> dict:
    """Was dieser Lauf in der Datenbank sieht — reine Lesung, keine Wertung.

    Muss laufen, SOLANGE die Verbindung offen ist, und NACH
    `store.save_canonical_ids`: sonst wäre `person_ref` einen Lauf alt.
    """
    slugs = list(slugs)
    out = {"run_ts": run_ts, "slugs": {s: {"gremien": {}, "zeilen": []} for s in slugs}}
    if not slugs:
        return out
    platzhalter = ",".join("?" for _ in slugs)
    # **Nur, was DIESER Lauf gesehen hat.** Der Cloud-Job baut die Datenbank je
    # Lauf neu, ein lokaler Lauf nicht: `ROOT/ratsmonitor.db` hält Zeilen aus
    # Juli neben denen von heute (gemessen 2026-09-16: 3.536 undatierte
    # Mitgliedschaften mit einem `last_seen` aus Juli/August). Ohne diesen
    # Filter meldete `build_personen_all.py --all` von einem Entwicklungsrechner
    # aus sie alle als laufend — und hängte damit Beobachtungs-Intervalle an
    # Mitgliedschaften, die es seit Monaten nicht mehr gibt. Das Journal nimmt
    # nichts zurück.
    #
    # `>=` statt `==`: `run_ts` entsteht VOR den Scrapes; läuft der Job über
    # Mitternacht, trägt die Zeile den Folgetag und ist trotzdem gerade gesehen
    # worden. `last_seen` ist in keiner Zeile NULL (0 von 6.616, gemessen am
    # selben Tag) — jeder Stammdaten-Pfad setzt es.
    for r in conn.execute(f"""
        SELECT g.slug AS slug, g.id AS gremium_id, g.name AS gremium_name,
               g.art AS gremium_art, g.kommune AS kommune, g.detail_url AS detail_url,
               p.id AS person_id, p.name AS name, p.canonical_id AS person_ref,
               p.fraktion AS fraktion, p.partei AS partei, p.nachname AS nachname,
               m.rolle AS rolle, m.von AS von, m.bis AS bis, m.last_seen AS last_seen,
               m.perioden AS perioden
        FROM mitgliedschaften m
        JOIN gremien g ON g.id = m.gremium_id
        JOIN personen p ON p.id = m.person_id
        WHERE g.slug IN ({platzhalter})
          AND m.last_seen IS NOT NULL AND m.last_seen >= ?
    """, [*slugs, run_ts]):
        eintrag = out["slugs"][r["slug"]]
        eintrag["gremien"][r["gremium_id"]] = {
            "name": r["gremium_name"], "art": r["gremium_art"],
            "kommune": r["kommune"], "detail_url": r["detail_url"],
        }
        quell_ende = _ist_quell_ende(r["bis"], r["last_seen"])
        bis = r["bis"] if quell_ende else None
        eintrag["zeilen"].append({
            "gremium_id": r["gremium_id"], "person_id": r["person_id"],
            "rolle": r["rolle"] or "Mitglied",
            "name": r["name"], "nachname": r["nachname"], "person_ref": r["person_ref"],
            "fraktion": r["fraktion"], "partei": r["partei"],
            "von": r["von"],
            "bis": bis,
            "mehrere_perioden": (r["perioden"] or 1) > 1,
            # Läuft die Zeile am Lauftag? Ohne Quelldatum ist jede gesehene
            # Zeile eine laufende (die Gremien-Maske eines RIS ohne
            # Datumsangaben führt nur die aktuelle Besetzung). Ein Quell-`bis`
            # beendet sie erst, wenn der Tag erreicht ist — `store.laufend_am`
            # entscheidet das für alle Ausgabewege gleich. Sonst gälten die Mandate
            # einer Kommune, die vorab auf das Ende der Wahlperiode datiert
            # sind, schon Wochen vorher als erloschen, und der
            # Leerlauf-Wächter hielte den ganzen Wochenlauf an.
            "laufend": store.laufend_am(bis, run_ts, von=r["von"]),
        })
    # Die Gremien der Kommune auch dann führen, wenn sie gerade niemanden haben:
    # sonst verlöre das Journal Namen und Art, sobald das RIS umstellt.
    for r in conn.execute(f"""
        SELECT slug, id, name, art, kommune, detail_url FROM gremien
        WHERE slug IN ({platzhalter})
    """, slugs):
        out["slugs"][r["slug"]]["gremien"].setdefault(r["id"], {
            "name": r["name"], "art": r["art"],
            "kommune": r["kommune"], "detail_url": r["detail_url"],
        })
    return out


def _person_eintrag(mits: dict, zeile: dict) -> dict:
    je_gremium = mits.setdefault(zeile["gremium_id"], {})
    person = je_gremium.setdefault(zeile["person_id"], {"rollen": {}})
    # Stammdaten der Person bei jeder Sichtung nachziehen: ein geänderter Merge
    # verschiebt `person_ref`, ein Fraktionswechsel die Fraktion. Die Zeile
    # bleibt dieselbe — geschlüsselt wird über die RIS-Identität `person_id`.
    for feld in ("name", "nachname", "person_ref", "fraktion", "partei"):
        if zeile.get(feld):
            person[feld] = zeile[feld]
    return person


def merge(alt: dict, snapshot: dict, run_ts: str) -> dict:
    """Trägt einen Lauf ins Journal ein. Pure Funktion, wiederholbar.

    Wiederholbar sein MUSS sie, weil `s3util.cas_update` den Mutator bei einem
    Konflikt ein zweites Mal auf frischem Stand laufen lässt.
    """
    neu = json.loads(json.dumps(alt or leer()))
    neu.setdefault("v", SCHEMA_VERSION)
    neu.setdefault("slugs", {})
    laeufe = neu.setdefault("laeufe", [])
    if run_ts not in laeufe:
        laeufe.append(run_ts)
        laeufe.sort()
    neu["stand"] = max(neu.get("stand") or "", run_ts)

    for slug, gesehen in snapshot["slugs"].items():
        eintrag = neu["slugs"].setdefault(slug, {"seit": run_ts, "gremien": {}, "mitgliedschaften": {}})
        eintrag.setdefault("seit", run_ts)
        eintrag.setdefault("gremien", {})
        mits = eintrag.setdefault("mitgliedschaften", {})
        for gid, g in gesehen["gremien"].items():
            eintrag["gremien"][gid] = {**eintrag["gremien"].get(gid, {}), **g,
                                       "gesehen": run_ts}

        gesehen_jetzt = set()
        for zeile in gesehen["zeilen"]:
            person = _person_eintrag(mits, zeile)
            rolle = person["rollen"].setdefault(zeile["rolle"], {})
            # Quell-Datierung spiegeln, Zwilling von `store.upsert_mitgliedschaft`:
            # `von` wird nur befüllt, nie geleert — und eine DATIERTE Quelle
            # ohne `bis` sagt aktiv „läuft" und löscht ein gespeichertes Ende.
            # Ohne diese Ausnahme stünde eine im November für dieselbe Rolle
            # wiedergewählte Person dauerhaft mit `bis = 2026-10-31` im Journal.
            if zeile["von"]:
                rolle["von"] = min(rolle["von"], zeile["von"]) if rolle.get("von") else zeile["von"]
            # Gefaltete Perioden ohne `bis` sagen ebenso „läuft" (Spiegel der
            # `perioden > 1`-Regel im Upsert): eine wiedergewählte Mandatsträgerin
            # behielte sonst das Ende ihrer alten Periode.
            if (zeile["von"] or zeile.get("mehrere_perioden")) and not zeile["bis"]:
                rolle.pop("bis", None)
            if zeile["bis"]:
                rolle["bis"] = zeile["bis"]
            if zeile.get("mehrere_perioden"):
                # Die Quelle führt mehrere Perioden: ein früher gespeicherter
                # Beginn (ein Parser las nur die erste Periode) überbrückte die
                # Lücken. `gremien_besetzung` liest die
                # Rolle danach wie eine undatierte.
                rolle.pop("von", None)
                rolle["mehrere_perioden"] = True
            else:
                rolle.pop("mehrere_perioden", None)
            rolle["gesehen"] = run_ts
            gesehen_jetzt.add((zeile["gremium_id"], zeile["person_id"], zeile["rolle"]))
            if not zeile["laufend"]:
                # Eine an der Quelle beendete Zeile bekommt kein Beobachtungs-
                # Intervall: ihr Zeitraum steht schon da, genauer als wir ihn
                # je beobachten könnten.
                continue
            belegt = rolle.setdefault("belegt", [])
            if belegt and belegt[-1].get("bis") and not rolle.get("fehlt_seit"):
                belegt[-1]["bis"] = run_ts
            elif belegt and rolle.get("fehlt_seit"):
                # Rückkehr nach einer Lücke: ein NEUES Intervall, das alte
                # bleibt stehen. Eine Unterbrechung ist ein Fakt, kein Rauschen.
                belegt.append({"ab": run_ts, "bis": run_ts})
                rolle.pop("fehlt_seit", None)
            else:
                belegt.append({"ab": run_ts, "bis": run_ts})

        # Was dieser Lauf NICHT mehr gesehen hat: die erste negative Sichtung
        # festhalten. Das Intervall endet bei der letzten positiven.
        #
        # Geprüft wird die SICHTUNG, nicht das Laufen. Eine Zeile, deren
        # angekündigtes Ende inzwischen eingetreten ist, steht weiter im RIS —
        # sie ist beendet, nicht verschwunden. Über die Laufend-Menge bekäme sie beim
        # Stichtagswechsel ein `fehlt_seit`, und das Journal nimmt nichts zurück:
        # die Falschangabe bliebe für immer stehen.
        for gid, personen in mits.items():
            for pid, person in personen.items():
                for rname, rolle in person["rollen"].items():
                    if (gid, pid, rname) in gesehen_jetzt:
                        continue
                    if not rolle.get("belegt") or rolle.get("fehlt_seit"):
                        continue
                    rolle["fehlt_seit"] = run_ts
    return neu


def pruefe_leerlauf(alt: dict, snapshot: dict) -> list:
    """Slugs, deren Bestand in diesem Lauf verdächtig geschrumpft ist.

    Das eigene Leer-Signal dieser Pipeline (CLAUDE.md: „ein stiller Ausfall
    wirft nichts"). Der Deadman kennt nur „geworfen oder nicht", und ein
    umgebautes RIS liefert Status 200 mit null Zeilen — ohne diesen Wächter
    schriebe genau das eine Massen-Abwahl ins Journal.
    """
    verdaechtig = []
    run_ts = snapshot["run_ts"]
    for slug, gesehen in snapshot["slugs"].items():
        # Zeilen, die die Quelle in diesem Lauf MIT eingetretenem Ende meldet,
        # sind nicht verschwunden, sondern datiert beendet. So sieht der Lauf aus,
        # der einen Parser repariert, der nur `von` las: das Journal

        # kannte jede historische Rolle als laufend, weil nur `von` gelesen
        # wurde, und hätte den Wochenlauf ausgerechnet dann angehalten.
        beendet = {(z["gremium_id"], z["person_id"], z["rolle"])
                   for z in gesehen["zeilen"] if z["bis"] and not z["laufend"]}
        bekannt = 0
        for gid, personen in (alt.get("slugs", {}).get(slug, {}).get("mitgliedschaften", {}) or {}).items():
            for pid, person in personen.items():
                for rname, rolle in person["rollen"].items():
                    belegt = rolle.get("belegt")
                    if not belegt or rolle.get("fehlt_seit"):
                        continue
                    if (gid, pid, rname) in beendet:
                        continue
                    # Nur, was am Lauftag ueberhaupt noch laufen SOLL. Eine
                    # Zeile, deren Ende eingetreten ist, bekommt kein
                    # `fehlt_seit` (der Lauf sieht sie ja) und bliebe sonst fuer
                    # immer im Erwartungswert stehen, waehrend sie nie wieder
                    # als laufend gezaehlt wird. Nach dem Ende einer Wahlperiode
                    # traefe das auf alle vorab datierten Zeilen zu: der Waechter haette
                    # jeden Wochenlauf angehalten, ohne dass etwas kaputt ist.
                    if not store.laufend_am(rolle.get("bis"), run_ts, von=rolle.get("von")):
                        continue
                    bekannt += 1
        if bekannt < LEER_MINDESTBESTAND:
            continue
        jetzt = sum(1 for z in gesehen["zeilen"] if z["laufend"])
        if jetzt < LEER_QUOTE * bekannt:
            verdaechtig.append(slug)
    return sorted(verdaechtig)


def lade(s3) -> dict:
    """Das Journal aus GCS (leeres Gerüst, falls noch nicht vorhanden)."""
    data = s3util.get_json(s3, HISTORIE_KEY, default=None)
    return data if isinstance(data, dict) and data.get("slugs") is not None else leer()


def merge_nach_gcs(s3, snapshot: dict, run_ts: str) -> dict:
    """Trägt den Lauf per CAS ins Journal ein und gibt den neuen Stand zurück.

    MIT Precondition, weil der Wochenjob und ein lokaler Lauf dasselbe Objekt
    anfassen — ohne Schutz verlöre der Zweite die Läufe des Ersten still
    (s. `s3util.cas_update`). Wirft bei erschöpften Versuchen: still aufgeben
    hieße hier, eine Woche Beobachtung wegzuwerfen.
    """
    return s3util.cas_update(
        s3, HISTORIE_KEY, lambda alt: merge(alt, snapshot, run_ts),
        # `no-store` ist eine CACHE-, keine Zugriffsregel: der Daten-Bucket ist
        # public-read, und das Journal darf das auch sein (es führt nur, was
        # ohnehin in `gremien.json` steht). Der Header hält bloss CDN und
        # Browser davon ab, ein Objekt zu spiegeln, das kein Leser braucht.
        default=leer(), cache_control="no-store")
