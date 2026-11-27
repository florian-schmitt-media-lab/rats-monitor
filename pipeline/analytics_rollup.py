#!/usr/bin/env python3
"""Der nächtliche Rollup der Nutzungs-Analyse (SPEC §8).

**Was er tut:** Er liest die Rohereignisse aus `analytics/journal/<tag>/` und
leitet daraus die bequeme Tagesansicht ab — ein Tages-Aggregat, ein Profil je
Nutzer-Pseudonym und einen Abo-Bestands-Snapshot. `/statistik` liest nur noch
diese Ableitungen (plus einen Live-Nachschlag für den laufenden Tag).

**Warum die Ableitung nachts passiert und nicht beim Schreiben.** Die
Vorgänger-Fassung zählte Enum-Ereignisse direkt beim Request hoch. Das war
billig und an genau einer Stelle teuer: an jeder Frage, die niemand vorher
bedacht hatte. Seit dem Umbau sind die Rohdaten die Wahrheit und diese Datei
nur eine Meinung darüber. Ist eine Ableitung falsch, wird sie korrigiert und
der Rollup neu gefahren — deshalb ist jede Ausgabe **überschreib-idempotent**
und deshalb ist alles Rechnende eine reine Funktion.

**Label-agnostisch, mit Absicht** (SPEC §8.1, ANNAHME am Ende): Der Rollup
liest die TS-Registry NICHT. Er aggregiert rohe Segment- und Feature-Namen;
das Mapping auf Labels und die „unbekannt: X"-Ausweisung macht `/statistik`
mit der Registry. So bleibt die Registry in genau einer Datei und dieser Job
frei von Frontend-Wissen. Der Preis: ein neues Feature zählt sofort mit, heißt
aber bis zum Registry-Eintrag so, wie die Call-Site es nennt.

**Reihenfolge der Schreibvorgänge ist Teil der Semantik:** erst Tages-Aggregat,
dann Profile, dann Bestand, **`stand.json` ZULETZT**. Ein Absturz mitten im
Lauf lässt den Stand-Marker stehen, wo er war; der nächste Lauf wiederholt
denselben Tag komplett. Das ist nur deshalb harmlos, weil alle Ausgaben
überschreibend sind.

**Die Nutzer-Profile werden OHNE Compare-and-Swap geschrieben.** Dieser Job ist
ihr einziger Schreiber und läuft genau einmal in der Nacht; ein
Read-Modify-Write ohne Precondition ist hier korrekt und spart je Profil einen
Round-Trip. Wer je einen ZWEITEN Schreiber einführt (eine Löschroutine, eine
Live-Fortschreibung im Frontend), muss auf das CAS-Muster von `abo_store._aendere`
wechseln — sonst gewinnt der letzte Schreiber und löscht die Tage des anderen,
ohne dass irgendwo ein Fehler auftaucht.

**IAM:** Der Job läuft als `ratsmonitor-app`. Der SA hat auf dem privaten
Bucket eine bedingte Schreib-Bindung auf `analytics/` (zweite Bindung neben
`abos/`, s. SPEC §13.4). Wer einen der Prefixe hier verschiebt, verliert das
Schreibrecht. Ein Test nagelt sie fest.

CLI:
  ./.venv/bin/python analytics_rollup.py                 # alles bis gestern nachholen
  ./.venv/bin/python analytics_rollup.py --tag 2026-08-24        # ohne Marker/Bestand
  ./.venv/bin/python analytics_rollup.py --von 2026-08-01 --bis 2026-08-07
  ./.venv/bin/python analytics_rollup.py --dry-run       # rechnen, nichts schreiben
"""
import argparse
import datetime
import json
from urllib.parse import unquote, urlsplit

import analytics_journal as aj
import analytics_pseudonym as ap
import healthcheck as hc
import s3util

# --------------------------------------------------------------------------
# Schlüssel im privaten Bucket (SPEC §4.4). Siehe IAM-Hinweis im Docstring.
# --------------------------------------------------------------------------
JOURNAL_PREFIX = aj.PREFIX
TAGE_PREFIX = "analytics/rollup/tage/"
BESTAND_PREFIX = "analytics/rollup/bestand/"
NUTZER_PREFIX = "analytics/nutzer/"
STAND_KEY = "analytics/rollup/stand.json"
#: Das Klartext-Protokoll des Abo-Dienstes. Der Rollup LIEST es nur (die
#: Abo-Anlagen des Tages, SPEC §12.1 „Recherche-Output"); geschrieben wird es
#: allein von `abo_protokoll.py` und `lib/protokoll/store.ts`.
PROTOKOLL_PREFIX = "abos/protokoll/"

#: Die öffentlichen Indexe, gegen die die Archiv-Tiefe joint (SPEC §8.2).
EXPLORER_KEY = "data/explorer.json"
SITZUNGEN_KEY = "data/sitzungen.json"

#: Schema-Version der Ausgaben. Gelesen wird offen (unbekannte Schlüssel werden
#: toleriert); die Version ist der Notausgang, falls sich die BEDEUTUNG eines
#: Feldes je ändert.
VERSION = 1

#: Deckel je EINZELNEM Verweildauer-Segment (SPEC §8.2, ANNAHME). Ein Laptop,
#: der ohne `hidden`-Ereignis zugeklappt wurde, meldet beim Aufwachen ein
#: Phantom-Segment über Stunden. Ohne Deckel wäre die „aktive Arbeitszeit" vor
#: der Chefredaktion nicht verteidigbar.
SEGMENT_DECKEL_MS = 60 * 60 * 1000

#: Wie viele Dokumente das Tages-Aggregat namentlich führt (SPEC §4.5).
#: Die vollen IDs stehen weiterhin im Journal; wer mehr braucht, fragt dort.
TOP_DOKUMENTE = 20

#: So viele Tage holt ein Lauf höchstens nach. Mehr wäre kein Catch-up mehr,
#: sondern ein Backfill — und der gehört mit `--von/--bis` von Hand gefahren,
#: damit er nicht in das 900-s-Job-Timeout läuft. Der Stand-Marker wandert nur
#: bis zum letzten wirklich verarbeiteten Tag, der Rest kommt beim nächsten Lauf.
MAX_NACHHOLTAGE = 14

DEADMAN_SLUG = "analytics"   # Env HC_PING_ANALYTICS

#: Fächer der Archiv-Tiefe (SPEC §4.5). Die Grenze bei 90 Tagen ist die
#: Kernzahl fürs 12-Jahres-Argument.
ARCHIV_FAECHER = ("u7t", "u30t", "u90t", "u365t", "mehr_als_1j", "unbekannt")
# Die Abo-Arten, nach denen Versand und Mail-Klicks getrennt zählen. `gremium`
# (seit 2026-10-07) umfasst Gremien- und Sitzungs-Abos; deren Lauf schreibt ein
# eigenes `versand`-Objekt und wickelt seine Links mit der Art `gremium`.
# `storyalarm` (seit 2026-10): eigener Lauf, eigenes `versand`-Objekt, Klick-Art.
ABO_ARTEN = ("thema", "person", "gremium", "storyalarm")
VERSAND_FELDER = ("mails", "empfaenger", "dokumente") + tuple(
    f"{feld}_{art}" for feld in ("mails", "empfaenger", "dokumente") for art in ABO_ARTEN)

#: Das Fach für Seiten-Ereignisse ohne verwertbaren Pfad (s. `bereich`).
BEREICH_UNBEKANNT = "unbekannt"


# --------------------------------------------------------------------------
# Reine Funktionen — der testbare Kern (kein Netz, keine Uhr)
# --------------------------------------------------------------------------
def bereich(pfad) -> str:
    """Der Bereich eines rohen Pfades (SPEC §8.1).

    `/` ist der Explorer (die Startseite leitet dorthin), sonst zählt das erste
    Pfadsegment. Bewusst OHNE Registry-Abgleich: unbekannte Segmente zählen
    sofort mit und heißen so, wie sie in der URL stehen; das Etikett vergibt
    `/statistik`.

    **Ein FEHLENDER Pfad ist kein Explorer-Aufruf**, sondern ein kaputter oder
    künftiger Schreiber, und bekommt deshalb sein eigenes Fach. Auf „explorer"
    zu fallen polierte still den meistgenutzten Zähler des Hauses: die Zahl
    stiege, niemand sähe warum, und der eigentliche Defekt bliebe unsichtbar."""
    p = (pfad or "").strip()
    if not p:
        return BEREICH_UNBEKANNT
    teile = [t for t in p.split("?", 1)[0].split("/") if t]
    if teile:
        return teile[0]
    # Kein Segment übrig: entweder wirklich die Wurzel (`/`, `/?stadt=Melle`)
    # oder etwas, das gar kein absoluter Pfad ist (`?q=x`) — und das ist ein
    # Schreibfehler, kein Seitenaufruf.
    return "explorer" if p.startswith("/") else BEREICH_UNBEKANNT


def kommune_aus_pfad(pfad):
    """Der Kommunen-Slug aus `/vorlage/<slug>/…` bzw. `/sitzung/<slug>/…`.

    Speist die Kennzahl „Kommunen-Abdeckung" ohne jede Client-Arbeit — die
    Call-Sites müssten den Slug sonst überall mitschleppen. Andere Bereiche
    tragen an zweiter Stelle keinen Slug (`/person/<id>`), deshalb die enge
    Liste statt einer Heuristik."""
    teile = [t for t in (pfad or "").split("?", 1)[0].split("/") if t]
    if len(teile) >= 2 and teile[0] in ("vorlage", "sitzung"):
        return teile[1]
    return None


def dokument_schluessel(wert):
    """Ein `detail.dokument` auf den GCS-Objekt-Key herunterbrechen.

    Die Call-Sites liefern mal den blanken Key, mal die kanonische GCS-URL
    (`resolvePdfSrc` akzeptiert beides und gibt die URL zurück). Ohne
    Vereinheitlichung stünde dasselbe PDF zweimal in `topDokumente` und fiele
    beim Datums-Join einmal durch. Prozent-Kodierung wird aufgelöst, weil die
    Gegenseite (`s3util.cdn_url`) sie erzeugt."""
    s = (wert or "").strip() if isinstance(wert, str) else ""
    if not s:
        return None
    if "://" in s:
        teile = urlsplit(s)
        pfad = unquote(teile.path).lstrip("/")
        # `https://storage.googleapis.com/<bucket>/<key>` — das Bucket-Segment
        # gehört nicht zum Key. Eine eigene Domain (Load Balancer) hätte es nicht.
        if teile.netloc.endswith("storage.googleapis.com") and "/" in pfad:
            pfad = pfad.split("/", 1)[1]
        return pfad or None
    return unquote(s).lstrip("/") or None


def _tag_nur(wert):
    """Die ersten zehn Zeichen eines Datums, wenn sie ein Datum sind."""
    s = str(wert or "")[:10]
    try:
        datetime.date.fromisoformat(s)
    except ValueError:
        return None
    return s


def datumskarte(vorlagen, sitzungen) -> dict:
    """Objekt-Key -> Dokumentdatum, gebaut aus den ÖFFENTLICHEN Indexen.

    Der Join liegt bewusst hier und nicht an der Call-Site: der Client müsste
    das Datum sonst überall mitschleppen, und ein hier gebauter Join ist
    rückwirkend verbesserbar (das Journal bleibt ja stehen). Vorlagen datieren
    auf ihr Freigabedatum, Sitzungsdokumente auf den Sitzungstermin."""
    karte = {}

    def eintragen(url, datum):
        key = dokument_schluessel(url)
        if key and datum:
            karte.setdefault(key, datum)

    for rec in vorlagen or ():
        datum = _tag_nur((rec or {}).get("freigabedatum"))
        if not datum:
            continue
        eintragen((rec or {}).get("pdf_view_url"), datum)
        for d in (rec or {}).get("dokumente") or ():
            eintragen((d or {}).get("url"), datum)
    for rec in sitzungen or ():
        datum = _tag_nur((rec or {}).get("sitzungsdatum"))
        if not datum:
            continue
        for d in (rec or {}).get("dokumente") or ():
            eintragen((d or {}).get("url"), datum)
    return karte


def portale_zahl(vorlagen) -> int:
    """Wie viele Portale (RIS-Slugs) der Bestand umfasst. Zwilling von
    `zaehlePortale` in frontend/lib/kommunen-zahl.ts: der Nenner von „X von N
    Portalen angesehen"."""
    return len({r.get("slug") for r in vorlagen or () if isinstance(r, dict) and r.get("slug")})


def archiv_bucket(dokument_datum, tag: str) -> str:
    """Das Alters-Fach eines Dokumentzugriffs (SPEC §4.5).

    Ohne bekanntes Dokumentdatum gibt es `unbekannt` statt einer geratenen
    Einordnung — die Kernzahl „Anteil älter als 90 Tage" darf nicht von
    Lückenfüllern leben. Ein Dokument, das jünger ist als der Zugriffstag
    (Freigabe von morgen), ist kein Archivfund, sondern der frischeste Fall."""
    datum = _tag_nur(dokument_datum)
    if not datum:
        return "unbekannt"
    alter = (datetime.date.fromisoformat(tag) - datetime.date.fromisoformat(datum)).days
    if alter <= 7:
        return "u7t"
    if alter <= 30:
        return "u30t"
    if alter <= 90:
        return "u90t"
    if alter <= 365:
        return "u365t"
    return "mehr_als_1j"


def ist_werktag(tag: str) -> bool:
    """Montag bis Freitag. Grundlage des Deadman (SPEC §8.5)."""
    return datetime.date.fromisoformat(tag).weekday() < 5


def _lauf_gesund(n_events: int, tag_ist_werktag: bool, fehler: int,
                 n_nutzer: int) -> bool:
    """Erfolgs-Ping nur, wenn der Lauf plausibel war.

    - fehler > 0 (ein Tag nicht verarbeitbar, Snapshot gescheitert): nie gesund.
    - 0 Events an einem Werktag (Mo-Fr, Europe/Berlin, bezogen auf den
      verarbeiteten Tag): NICHT gesund -> kein Ping -> Alarm nach Grace.
      Fängt den Fall „Job läuft sauber durch, aber der Client sendet seit dem
      letzten Deploy nichts mehr" — der klassische stille Totalausfall.
    - **Events, aber KEIN einziges Pseudonym an einem Werktag: ebenfalls nicht
      gesund.** Das ist ein zweiter, ganz anderer stiller Ausfall, den die
      Event-Zahl allein nie sieht: fehlt `ANALYTICS_PSEUDONYM_SECRET` auf
      Vercel, nimmt `/api/nutzung` jeden Batch weiter an und schreibt ihn mit
      `nutzer: null`. Die Ereignisse fließen, der Lauf ist grün — aber WAU,
      DAU, Funnel und aktive Arbeitszeit stehen dauerhaft auf 0, und das kann
      wochenlang unbemerkt bleiben, weil die Kennzahlen von einer leeren
      Redaktionswoche nicht zu unterscheiden sind.
    - 0 Events am Wochenende: gesund (die Redaktion muss samstags nichts beweisen).
      Aus demselben Grund gilt die Pseudonym-Regel auch nur am Werktag.
    """
    if fehler:
        return False
    if not tag_ist_werktag:
        return True
    if n_events == 0:
        return False
    if n_nutzer == 0:
        return False
    return True


def _zahl(wert, standard=0):
    """Eine Zahl aus dem Journal — oder der Standard. Das Journal nimmt offen
    entgegen (SPEC §5.3), also steht hier gelegentlich Unsinn."""
    try:
        n = float(wert)
    except (TypeError, ValueError):
        return standard
    if n != n or n in (float("inf"), float("-inf")):  # NaN/Inf
        return standard
    return int(n)


def _leeres_aggregat(tag: str) -> dict:
    return {
        "v": VERSION,
        "tag": tag,
        "erzeugt": None,
        # Alle angenommenen Ereignisse des Tages. Speist die Karte „Events
        # heute" und ist die Zahl, an der der Deadman den stillen
        # Client-Totalausfall erkennt (SPEC §8.5).
        "events": 0,
        "nutzer": [],
        "zeitMsJeNutzer": {},
        "seiten": {},
        "features": {},
        "suchen": 0,
        # `jeArt.unbekannt`: Klicks aus Tokens von vor der Aufteilung nach
        # Abo-Art (kein Feld `abo_art`) — sie werden keiner Art zugeschlagen.
        "klicksMail": {"gesamt": 0, "jeMail": {},
                       "jeArt": {art: 0 for art in (*ABO_ARTEN, "unbekannt")}},
        "topDokumente": [],
        "topKommunen": [],
        "archivTiefe": {fach: 0 for fach in ARCHIV_FAECHER},
        "logins": 0,
        # Je Art flach neben der Summe; `empfaenger` ist keine Summe der Arten.
        "versand": {feld: 0 for feld in VERSAND_FELDER},
        "aboEreignisse": {},
        "verworfen": {"duplikate": 0, "ausgeschlossen": 0, "kaputt": 0,
                      "gekappteSegmente": 0},
    }


def aggregiere(objekte, *, tag: str, ausschluss=(), karte=None,
               bekannte_batches=(), jetzt=None):
    """Ein Tag Rohereignisse -> (Tages-Aggregat, Profil-Tageswerte je Nutzer).

    Rein: keine Uhr (außer dem optionalen `jetzt` für `erzeugt`), kein Netz,
    kein Bucket. Genau deshalb ist eine falsche Ableitung hier ein Testfall und
    kein Datenverlust — das Journal bleibt ja stehen.

    `karte` ist die injizierte Datumskarte für die Archiv-Tiefe (s.
    `datumskarte`), `bekannte_batches` sind die Batch-Ids des VORTAGS.

    Die drei Zähler unter `verworfen` haben bewusst verschiedene Einheiten:
    `duplikate` zählt OBJEKTE (ein doppelt gelieferter Batch ist ein Objekt),
    `ausgeschlossen`, `kaputt` und `gekappteSegmente` zählen EREIGNISSE. Ein
    gemeinsamer Nenner wäre hübscher und würde jede der drei Zahlen unschärfer
    machen."""
    agg = _leeres_aggregat(tag)
    agg["erzeugt"] = (jetzt or datetime.datetime.now(datetime.timezone.utc)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    verworfen = agg["verworfen"]
    ausschluss = set(ausschluss or ())
    karte = karte or {}

    gesehen = set(bekannte_batches or ())
    nutzer = set()
    dokumente = {}
    kommunen = {}
    profile = {}

    for obj in objekte or ():
        if not isinstance(obj, dict):
            verworfen["kaputt"] += 1
            continue
        batch = obj.get("batch")
        if batch:
            if batch in gesehen:
                verworfen["duplikate"] += 1
                continue
            gesehen.add(batch)
        quelle = obj.get("quelle") or ""
        pseudo = obj.get("nutzer") or None
        events = obj.get("events") or []
        if pseudo and pseudo in ausschluss:
            verworfen["ausgeschlossen"] += len(events)
            continue
        if pseudo:
            nutzer.add(pseudo)
            profile.setdefault(pseudo, {"zeitMs": 0, "events": 0, "suchen": 0,
                                        "pdf": 0, "features": {}})
        eigen = profile.get(pseudo) if pseudo else None

        for ev in events:
            if not isinstance(ev, dict) or not ev.get("art"):
                verworfen["kaputt"] += 1
                continue
            art = str(ev.get("art"))
            name = str(ev.get("name") or "")
            detail = ev.get("detail") if isinstance(ev.get("detail"), dict) else {}
            agg["events"] += 1
            if eigen is not None:
                eigen["events"] += 1

            if art == "seite":
                b = bereich(ev.get("pfad"))
                agg["seiten"][b] = agg["seiten"].get(b, 0) + 1
            elif art == "dauer":
                ms = _zahl(ev.get("dauerMs"))
                # Erst zuordnen, DANN kappen und zählen: `gekappteSegmente` ist
                # die Zahl, mit der die Kappung offengelegt wird. Ein anonymes
                # Segment landet nie in `zeitMsJeNutzer` — es mitzuzählen
                # behauptete eine Korrektur, die es gar nicht gab.
                if ms > 0 and pseudo:
                    if ms > SEGMENT_DECKEL_MS:
                        ms = SEGMENT_DECKEL_MS
                        verworfen["gekappteSegmente"] += 1
                    agg["zeitMsJeNutzer"][pseudo] = \
                        agg["zeitMsJeNutzer"].get(pseudo, 0) + ms
                    eigen["zeitMs"] += ms
            elif art == "feature" and name:
                agg["features"][name] = agg["features"].get(name, 0) + 1
                if eigen is not None:
                    eigen["features"][name] = eigen["features"].get(name, 0) + 1
                if name == "search_performed" and quelle == "search":
                    agg["suchen"] += 1
                    if eigen is not None:
                        eigen["suchen"] += 1
                if name == "pdf_opened" and eigen is not None:
                    eigen["pdf"] += 1
                if name == "login":
                    agg["logins"] += 1
                if name == "abo_klick":
                    agg["klicksMail"]["gesamt"] += 1
                    mail = str(detail.get("mail") or "")
                    if mail:
                        agg["klicksMail"]["jeMail"][mail] = \
                            agg["klicksMail"]["jeMail"].get(mail, 0) + 1
                    abo_art = detail.get("abo_art")
                    je_art = agg["klicksMail"]["jeArt"]
                    je_art[abo_art if abo_art in ABO_ARTEN else "unbekannt"] += 1
            elif art == "versand":
                for feld in VERSAND_FELDER:
                    agg["versand"][feld] += _zahl(detail.get(feld))
            elif art == "login":
                # Der Login kommt heute als Feature-Event; eine eigene `art`
                # wäre die naheliegende Alternative und soll nicht durchfallen.
                agg["logins"] += 1

            # Dimensionen, die an JEDEM Event hängen dürfen.
            key = dokument_schluessel(detail.get("dokument"))
            if key:
                dokumente[key] = dokumente.get(key, 0) + 1
                agg["archivTiefe"][archiv_bucket(karte.get(key), tag)] += 1
            slug = str(detail.get("kommune") or "") or kommune_aus_pfad(ev.get("pfad"))
            if slug:
                kommunen[slug] = kommunen.get(slug, 0) + 1

    agg["nutzer"] = sorted(nutzer)
    # Absteigend nach Zahl, bei Gleichstand alphabetisch: sonst wechselte die
    # Reihenfolge zwischen zwei Läufen desselben Tages und das Aggregat wäre
    # nicht mehr byte-identisch idempotent.
    agg["topDokumente"] = [{"id": k, "n": n} for k, n in
                           sorted(dokumente.items(), key=lambda kv: (-kv[1], kv[0]))
                           ][:TOP_DOKUMENTE]
    agg["topKommunen"] = [{"slug": k, "n": n} for k, n in
                          sorted(kommunen.items(), key=lambda kv: (-kv[1], kv[0]))]

    for werte in profile.values():
        # `arbeit` ist NUR die Aktions-Hälfte der Funnel-Regel (SPEC §12.1).
        # Die Zehn-Minuten-Schwelle zählt über den gewählten ZEITRAUM, nicht je
        # Tag — fünf Minuten am Montag plus sechs am Dienstag sind gearbeitet —
        # und sie steht als EINE Konstante im Leser
        # (`frontend/lib/analytics/kennzahlen.ts`). Sie hier zusätzlich zu
        # prüfen ergäbe eine zweite, strengere und stumme Schwelle.
        #
        # Das Registry-Flag `arbeit: true` kennt dieser Job nicht (er ist
        # label-agnostisch). Deshalb zählt hier JEDES Feature-Event als Aktion,
        # und `features` trägt die rohen Namen des Tages mit — damit der Leser
        # die Regel exakt nachziehen kann, ohne dass die Registry nach Python
        # wandert.
        werte["arbeit"] = bool(werte["features"])
    return agg, profile


#: Protokoll-Arten, die als Abo-Anlage/-Löschung in den Recherche-Output zählen
#: (SPEC §12.1). Bewusst eine Allowlist: das Protokoll trägt auch Vorschauen mit
#: vollen Trefferlisten, und was davon eine Kennzahl ist, entscheidet nicht die
#: Menge der vorhandenen Arten.
PROTOKOLL_ARTEN = ("abo_angelegt", "person_abo_angelegt", "abo_geloescht")


def batch_ids_aus_namen(namen) -> set:
    """Die Batch-Ids aus einem Prefix-Listing (`<HHMMSS>-<batch>.json`).

    Für den Vortags-Dedupe reicht das Listing; ein Download je Vortags-Objekt
    wäre Verschwendung, denn gebraucht wird nur die Id."""
    out = set()
    for name in namen or ():
        letzter = str(name or "").rsplit("/", 1)[-1]
        if not letzter.endswith(".json") or "-" not in letzter:
            continue
        out.add(letzter[:-len(".json")].split("-", 1)[1])
    return out


def protokoll_zaehlung(eintraege) -> dict:
    """Abo-Anlagen/-Löschungen des Tages aus dem Klartext-Protokoll.

    Sie stehen dort und nicht im Journal, weil der Abo-Dienst ein eigener
    Server ist und sein Protokoll ohnehin schreibt (SPEC §6.3). Nur gezählte
    Arten erscheinen im Ergebnis — eine Null je Art wäre eine Behauptung über
    einen Bestand, den diese Funktion nicht kennt."""
    out = {}
    for e in eintraege or ():
        if not isinstance(e, dict):
            continue
        art = e.get("art")
        if art in PROTOKOLL_ARTEN:
            out[art] = out.get(art, 0) + 1
    return out


def bestand_snapshot(abos, *, tag: str, secret: str, ausschluss=()) -> dict:
    """Der Abo-Bestand des Tages, eingefroren (SPEC §8.4).

    Der Snapshot friert ein, was AN DIESEM TAG bestand: die Wachstumskurve
    bleibt damit richtig, auch wenn später Abos gelöscht werden. Null
    Client-Code, exakte Zahl.

    `beispiel`-Abos zählen nie mit (sie entstehen beim Ausprobieren des
    Dienstes, nicht durch eine Redakteurin), und ohne Secret bleibt
    `nutzerMitAbo` LEER statt auf Klartext-Adressen zurückzufallen — dieselbe
    fail-open-ohne-Rückfall-Regel wie überall in diesem Feature.

    **Eigen-Traffic zählt auch hier nicht** (SPEC §5.5). Der Bestand kommt aus
    `abos.json` und nicht aus dem Journal, erbt den Ausschluss der Ereignisse
    also nicht von selbst — und die Karte „Aktive Abos" steht auf /statistik
    unmittelbar neben den Nutzungszahlen und meint dieselbe Redaktion. Ohne
    Secret ist `ausschluss` leer und der Bestand notgedrungen ungefiltert;
    dieselbe Grenze wie bei `nutzerMitAbo`."""
    themen = personen = gremien = storyalarm = aktive = 0
    pseudonyme = set()
    je_art = {art: set() for art in ABO_ARTEN}
    einzeln = []
    ausschluss = set(ausschluss or ())
    for abo in abos or ():
        if not isinstance(abo, dict) or abo.get("beispiel"):
            continue
        p = ap.pseudonym(abo.get("email"), secret)
        # Test-Identitäten (`abnahme-…@`) zählen nie — auch ohne Secret und Liste.
        if (p and p in ausschluss) or ap.ist_testkonto(abo.get("email")):
            continue
        typ = abo.get("typ")
        # Gremien- und Sitzungs-Abos sind eine Art: beide folgen einem Gremium.
        art = ("person" if typ == "person"
               else "gremium" if typ in ("gremium", "sitzung")
               else "storyalarm" if typ == "storyalarm" else "thema")
        if art == "person":
            personen += 1
        elif art == "gremium":
            gremien += 1
        elif art == "storyalarm":
            storyalarm += 1
        else:
            themen += 1
        if abo.get("aktiv", True):
            aktive += 1
        if p:
            pseudonyme.add(p)
            je_art[art].add(p)
            eintrag = {"id": abo.get("id"), "pseudonym": p, "art": art,
                       "titel": abo.get("titel"), "aktiv": abo.get("aktiv", True),
                       "rhythmus": abo.get("rhythmus")}
            if art == "person":
                eintrag["person_id"] = abo.get("person_id")
                eintrag["kommunen"] = list(abo.get("kommunen") or [])
            elif art == "gremium":
                # Gremien-Abos führen `takt` statt `rhythmus`. Rückfall nur, wo
                # kein Rhythmus steht (additiv), sonst hieße es in PostHog bei
                # jedem Gremien-Abo „ohne Rhythmus".
                if eintrag["rhythmus"] is None:
                    eintrag["rhythmus"] = abo.get("takt")
                eintrag["typ"] = typ
                g = abo.get("gremium") if isinstance(abo.get("gremium"), dict) else {}
                if g.get("name"):
                    eintrag["gremium_name"] = g["name"]
                if g.get("slug"):
                    eintrag["kommune"] = g["slug"]
            elif art == "storyalarm":
                # Takt-Art als Rhythmus; Gebiete und Kategorien beantworten,
                # WOFÜR der Storyalarm abonniert ist. Nie die Liste des Gelieferten.
                if eintrag["rhythmus"] is None and isinstance(abo.get("takt"), dict):
                    eintrag["rhythmus"] = abo["takt"].get("art")
                eintrag["gebiete"] = list(abo.get("gebiete") or [])
                eintrag["kategorien"] = list(abo.get("kategorien") or [])
                eintrag["nur_stark"] = bool(abo.get("nur_stark"))
            einzeln.append(eintrag)
    return {"tag": tag, "themenAbos": themen, "personenAbos": personen,
            "gremienAbos": gremien, "storyalarmAbos": storyalarm,
            "aktiveAbos": aktive, "nutzerMitAbo": sorted(pseudonyme),
            "nutzerMitThemenAbo": sorted(je_art["thema"]),
            "nutzerMitPersonenAbo": sorted(je_art["person"]),
            "nutzerMitGremienAbo": sorted(je_art["gremium"]),
            "nutzerMitStoryalarmAbo": sorted(je_art["storyalarm"]),
            # Je Abo Pseudonym, Art und Titel (Florian, 2026-09-25: in PostHog
            # soll stehen, WELCHE Themen und Mandatsträger verfolgt werden).
            # Nie die Adresse, nie Satz oder Regel.
            "abos": sorted(einzeln, key=lambda a: str(a.get("id")))}


def profil_aktualisiert(altes, pseudonym: str, tag: str, werte: dict) -> dict:
    """Das Nutzer-Profil mit den Tageswerten (SPEC §4.6).

    Eine Tages-MAP statt fortgeschriebener Summen: der Rollup darf denselben
    Tag beliebig oft neu verarbeiten (Wiederanlauf nach Absturz, manueller
    Re-Run). Summen wären dann doppelt, die Map ist idempotent. `ersterTag` und
    `letzterTag` werden aus der Map ABGELEITET und nicht fortgeschrieben — aus
    demselben Grund."""
    profil = dict(altes or {})
    tage = dict(profil.get("tage") or {})
    tage[tag] = dict(werte or {})
    profil.update({"v": VERSION, "pseudonym": pseudonym, "tage": tage,
                   "ersterTag": min(tage), "letzterTag": max(tage)})
    return profil


def tage_zum_verarbeiten(stand, gestern: str) -> list:
    """Welche Tage dieser Lauf verarbeitet (SPEC §8.1).

    Alle Tage nach dem Stand-Marker bis einschließlich gestern — ein
    ausgefallener Lauf holt am Folgetag alles nach, statt eine Lücke zu
    hinterlassen. Zwei Grenzen: ohne Marker (Kaltstart) nur gestern, sonst
    liefe der erste Lauf durch den gesamten Bucket; und höchstens
    `MAX_NACHHOLTAGE` am Stück, damit der Job nicht ins Timeout läuft. Die
    ÄLTESTEN zuerst, weil der Marker nur bis zum letzten verarbeiteten Tag
    wandert und der Rest morgen an der Reihe ist."""
    letzter = _tag_nur((stand or {}).get("letzterTag"))
    ende = datetime.date.fromisoformat(gestern)
    if not letzter:
        return [gestern]
    start = datetime.date.fromisoformat(letzter) + datetime.timedelta(days=1)
    out = []
    while start <= ende and len(out) < MAX_NACHHOLTAGE:
        out.append(start.isoformat())
        start += datetime.timedelta(days=1)
    return out


def ausschluss_aus_env(roh=None) -> list:
    """Die Adressen aus `ANALYTICS_AUSSCHLUSS_EMAILS` (Komma-Liste, SPEC §5.5),
    immer ergänzt um die festen `ap.TESTKONTEN`."""
    text = roh if roh is not None else s3util._ENV.get("ANALYTICS_AUSSCHLUSS_EMAILS", "")
    return ap.ausschluss_liste(text)


def lauf(speicher, *, jetzt=None, ausschluss_emails=(), secret=None,
         tage=None, dry_run=False) -> dict:
    """Ein vollständiger Rollup-Lauf. Alle Außenkanten stecken im `speicher`,
    damit der Lauf ohne Netz und ohne Bucket prüfbar ist (Muster `abo_lauf.lauf`).

    Rückgabe: Bericht mit `tage`, `events`, `fehler`, `letzterWerktag`, `gesund`.

    **Jeder Tag hat seine eigene Fehler-Domäne.** Ein Tag, der nicht lesbar ist,
    darf die übrigen nicht mitreißen — aber er hält den Stand-Marker zurück:
    fortgeschrieben wird nur die LÜCKENLOSE Folge erfolgreicher Tage vom Anfang.
    Andernfalls überspränge der nächste Lauf den kaputten Tag für immer, denn
    der Marker ist das einzige Gedächtnis dieses Jobs.

    **`--tag`/`--von/--bis` schreiben den Marker NICHT fort.** Ein von Hand
    nachgefahrener Alt-Tag soll den laufenden Betrieb nicht zurückdrehen. Sie
    schreiben aus demselben Grund auch **keinen Bestands-Snapshot** — s. dort.

    Rückgabe-Feld `bestand`: der Tag, unter dem der Snapshot abgelegt wurde,
    `"uebersprungen"` beim erzwungenen Lauf, `None` wenn er scheiterte."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    secret = ap.secret_aus_env() if secret is None else secret
    gestern = (datetime.date.fromisoformat(ap.tag_berlin(jetzt))
               - datetime.timedelta(days=1)).isoformat()
    erzwungen = tage is not None
    stand = {} if erzwungen else (speicher.stand() or {})
    tage = list(tage) if erzwungen else tage_zum_verarbeiten(stand, gestern)

    ausschluss = {p for p in (ap.pseudonym(e, secret) for e in ausschluss_emails or ())
                  if p}
    karte = speicher.datumskarte() if tage else {}
    bericht = {"tage": [], "events": 0, "fehler": [], "letzterWerktag": None,
               "gesund": False, "bestand": None}
    letzter_ok = None
    kette_offen = False
    events_je_tag = {}
    # Die Zahl unterscheidbarer Pseudonyme je Tag. Sie speist den zweiten
    # Deadman-Test (`_lauf_gesund`) — ein Tag voller Ereignisse ohne einen
    # einzigen Nutzer ist der Fingerabdruck eines fehlenden Pseudonym-Secrets.
    nutzer_je_tag = {}

    for tag in tage:
        try:
            vortag = (datetime.date.fromisoformat(tag)
                      - datetime.timedelta(days=1)).isoformat()
            agg, profile = aggregiere(
                speicher.journal_objekte(tag), tag=tag, ausschluss=ausschluss,
                karte=karte, jetzt=jetzt,
                bekannte_batches=batch_ids_aus_namen(speicher.journal_namen(vortag)))
            # Die Abo-Anlagen stehen im KLARTEXT-Protokoll, nicht im Journal
            # (der Abo-Dienst ist ein eigener Server, SPEC §6.3). Sie landen
            # doppelt: unter `aboEreignisse`, wo ihre Herkunft ablesbar bleibt,
            # UND in derselben `features`-Karte, aus der der Leser den
            # Recherche-Output summiert (SPEC §12.1,
            # `kennzahlen.FEATURE_ABO_ANGELEGT`). Kollisionsfrei, weil es zu
            # diesen Arten bewusst KEIN Frontend-Event gibt (SPEC §6.2).
            agg["aboEreignisse"] = protokoll_zaehlung(speicher.protokoll_eintraege(tag))
            for art, n in agg["aboEreignisse"].items():
                agg["features"][art] = agg["features"].get(art, 0) + n
            if not dry_run:
                speicher.schreibe(f"{TAGE_PREFIX}{tag}.json", agg)
                for pseudo in sorted(profile):
                    speicher.schreibe(
                        f"{NUTZER_PREFIX}{pseudo}.json",
                        profil_aktualisiert(speicher.profil(pseudo), pseudo, tag,
                                            profile[pseudo]))
            bericht["tage"].append(tag)
            bericht["events"] += agg["events"]
            events_je_tag[tag] = agg["events"]
            nutzer_je_tag[tag] = len(agg["nutzer"])
            if not kette_offen:
                letzter_ok = tag
        except Exception as exc:  # noqa: BLE001 — ein Tag reißt die anderen nicht mit
            kette_offen = True
            bericht["fehler"].append((tag, str(exc)))
            print(f"[analytics-rollup] {tag} nicht verarbeitet: {exc}", flush=True)

    # Der Bestands-Snapshot kommt EINMAL je Lauf und trägt den jüngsten
    # verarbeiteten Tag. Denselben aktuellen Bestand unter mehreren Nachhol-
    # Tagen abzulegen wäre eine erfundene Historie.
    #
    # **Beim erzwungenen Lauf entfällt er ganz.** `speicher.abos()` liefert
    # immer den Bestand von HEUTE; `--tag 2026-08-01` schriebe ihn also unter
    # `bestand/2026-08-01.json` und überschriebe damit den echten Snapshot
    # jenes Tages — genau die erfundene Historie, die der Absatz darüber
    # vermeidet, nur schlimmer: das Original ist danach weg, und die
    # Abo-Wachstumskurve wie der Funnel-Schritt „abonniert" sind für den
    # nachgefahrenen Zeitraum dauerhaft falsch. Ein Re-Run ist ein
    # ausdrücklich vorgesehener Betriebsfall und darf nichts kaputtmachen.
    if erzwungen:
        bericht["bestand"] = "uebersprungen"
        print("[analytics-rollup] Bestands-Snapshot übersprungen "
              "(erzwungener Lauf: der Bestand von heute gehört nicht in einen "
              "Alt-Tag)", flush=True)
    else:
        try:
            schnapp_tag = bericht["tage"][-1] if bericht["tage"] else gestern
            schnapp = bestand_snapshot(speicher.abos(), tag=schnapp_tag,
                                       secret=secret, ausschluss=ausschluss)
            if not dry_run:
                speicher.schreibe(f"{BESTAND_PREFIX}{schnapp_tag}.json", schnapp)
            bericht["bestand"] = schnapp_tag
        except Exception as exc:  # noqa: BLE001
            bericht["fehler"].append(("bestand", str(exc)))
            print(f"[analytics-rollup] Bestands-Snapshot gescheitert: {exc}", flush=True)

    # ZULETZT der Marker: ein Absturz davor wiederholt den Tag komplett, und
    # das ist nur deshalb harmlos, weil alle Ausgaben überschreibend sind.
    if letzter_ok and not dry_run and not erzwungen:
        speicher.schreibe(STAND_KEY, {
            "letzterTag": letzter_ok,
            "erzeugt": jetzt.strftime("%Y-%m-%dT%H:%M:%SZ")})

    werktage = [t for t in bericht["tage"] if ist_werktag(t)]
    bericht["letzterWerktag"] = werktage[-1] if werktage else None
    if werktage:
        gemessener_tag, werktag = werktage[-1], True
    elif bericht["tage"]:
        gemessener_tag, werktag = bericht["tage"][-1], False
    else:
        gemessener_tag, werktag = None, False
    gemessen = events_je_tag.get(gemessener_tag, 0)
    koepfe = nutzer_je_tag.get(gemessener_tag, 0)
    bericht["gesund"] = _lauf_gesund(gemessen, werktag, len(bericht["fehler"]), koepfe)
    return bericht


def deadman(bericht: dict) -> None:
    """Erfolgs-Ping nur bei plausiblem Lauf. KEIN /fail-Ping: der würde sofort
    alarmieren und die Grace-Zeit aushebeln, die genau ein Aussetzer sein darf
    (Projektregel, s. `healthcheck.py`)."""
    if bericht.get("gesund"):
        hc.ping_success(DEADMAN_SLUG)


# --------------------------------------------------------------------------
# Außenkanten: GCS
# --------------------------------------------------------------------------
#: Parallele Downloads je Tag. Die Objekte sind winzig (ein Beacon-Batch), die
#: Laufzeit ist reine Latenz — dieselbe Größenordnung wie in `abo_service`.
LADER = 16


class GcsSpeicher:
    """Liest das Journal, das Protokoll und die Abos aus dem PRIVATEN Bucket
    und die zwei Indexe fürs Dokumentdatum aus dem ÖFFENTLICHEN.

    Zwei Buckets mit Absicht: alles mit Personenbezug liegt ausschließlich im
    privaten (`public-access-prevention: enforced`), das Dokumentdatum kommt aus
    demselben Index, den auch jeder Besucher sieht."""

    def __init__(self, privat=None, oeffentlich=None):
        self._privat, self._oeffentlich = privat, oeffentlich
        self._karte = None
        self._indexe = None

    def privat(self):
        if self._privat is None:
            name = (s3util._ENV.get("FEEDBACK_GCS_BUCKET") or "").strip()
            if not name:
                raise RuntimeError("FEEDBACK_GCS_BUCKET fehlt")
            self._privat = s3util.get_bucket(name)
        return self._privat

    def oeffentlich(self):
        if self._oeffentlich is None:
            self._oeffentlich = s3util.get_client()
        return self._oeffentlich

    # --- lesen ---
    def stand(self) -> dict:
        return s3util.get_json(self.privat(), STAND_KEY, default={}) or {}

    def journal_namen(self, tag: str) -> list:
        return [b.name for b in self.privat().list_blobs(prefix=f"{JOURNAL_PREFIX}{tag}/")
                if b.name.endswith(".json")]

    def _lade_alle(self, namen) -> list:
        from concurrent.futures import ThreadPoolExecutor

        def lies(name):
            try:
                return json.loads(self.privat().blob(name).download_as_bytes())
            except Exception as exc:  # noqa: BLE001
                # Ein einzelnes unlesbares Objekt ist eine Lücke im Journal,
                # kein Grund, den ganzen Tag fallen zu lassen. `aggregiere`
                # zählt es unter `verworfen.kaputt`.
                print(f"[analytics-rollup] {name} nicht lesbar: {exc}", flush=True)
                return None
        with ThreadPoolExecutor(max_workers=LADER) as pool:
            return list(pool.map(lies, namen))

    def journal_objekte(self, tag: str) -> list:
        return self._lade_alle(self.journal_namen(tag))

    def protokoll_eintraege(self, tag: str) -> list:
        namen = [b.name for b in
                 self.privat().list_blobs(prefix=f"{PROTOKOLL_PREFIX}{tag}/")
                 if b.name.endswith(".json")]
        return [e for e in self._lade_alle(namen) if isinstance(e, dict)]

    def abos(self) -> list:
        daten = s3util.get_json(self.privat(), "abos/abos.json", default=[])
        return daten if isinstance(daten, list) else []

    def indexe(self) -> tuple:
        """(Vorlagen, Sitzungen) aus den öffentlichen Indexen, einmal je Lauf:
        `explorer.json` wiegt Megabytes, Datumskarte und Portale-Zahl teilen ihn."""
        if self._indexe is None:
            s3 = self.oeffentlich()
            self._indexe = (s3util.get_json(s3, EXPLORER_KEY, default=[]) or [],
                            s3util.get_json(s3, SITZUNGEN_KEY, default=[]) or [])
        return self._indexe

    def datumskarte(self) -> dict:
        """Einmal je Lauf gebaut und gehalten, jeder Tag braucht dieselbe Karte."""
        if self._karte is None:
            self._karte = datumskarte(*self.indexe())
        return self._karte

    def profil(self, pseudonym: str):
        return s3util.get_json(self.privat(), f"{NUTZER_PREFIX}{pseudonym}.json",
                               default=None)

    # --- schreiben ---
    def schreibe(self, key: str, obj) -> None:
        s3util.put_bytes(
            self.privat(), key,
            json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode(),
            content_type="application/json; charset=utf-8",
            cache_control="no-store")


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _spanne(von: str, bis: str) -> list:
    a, b = datetime.date.fromisoformat(von), datetime.date.fromisoformat(bis)
    out = []
    while a <= b:
        out.append(a.isoformat())
        a += datetime.timedelta(days=1)
    return out


def parse_args(argv=None):
    p = argparse.ArgumentParser(
        description="Nächtlicher Rollup der Nutzungs-Analyse (SPEC §8).")
    p.add_argument("--tag", metavar="YYYY-MM-DD",
                   help="genau diesen Tag verarbeiten (schreibt weder den "
                        "Stand-Marker noch den Bestands-Snapshot)")
    p.add_argument("--von", metavar="YYYY-MM-DD",
                   help="Backfill: erster Tag (wie --tag ohne Marker und Bestand)")
    p.add_argument("--bis", metavar="YYYY-MM-DD", help="Backfill: letzter Tag")
    p.add_argument("--dry-run", action="store_true", help="rechnen, nichts schreiben")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    tage = None
    if args.tag:
        tage = [args.tag]
    elif args.von or args.bis:
        if not (args.von and args.bis):
            raise SystemExit("--von und --bis gehören zusammen")
        tage = _spanne(args.von, args.bis)
    print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] Analytics-Rollup"
          f"{' [DRY-RUN]' if args.dry_run else ''}", flush=True)
    bericht = lauf(GcsSpeicher(), ausschluss_emails=ausschluss_aus_env(),
                   tage=tage, dry_run=args.dry_run)
    print(f"Tage: {len(bericht['tage'])} ({', '.join(bericht['tage']) or 'keine'}) | "
          f"Events: {bericht['events']} | Bestand: {bericht['bestand'] or 'gescheitert'} | "
          f"Fehler: {len(bericht['fehler'])} | "
          f"gesund: {bericht['gesund']}", flush=True)
    for tag, meldung in bericht["fehler"]:
        print(f"  FEHLER {tag}: {meldung}", flush=True)
    if not args.dry_run:
        deadman(bericht)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
