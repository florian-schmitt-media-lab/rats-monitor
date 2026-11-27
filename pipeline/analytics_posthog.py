#!/usr/bin/env python3
"""Die nächtliche Weiterleitung des Analytics-Journals an PostHog Cloud EU.

**PostHog ist eine Ableitung, nie die Wahrheit.** Die Rohereignisse bleiben in
`analytics/journal/<tag>/` und werden hier nur gelesen; der Rollup
(`analytics_rollup.py`) und `/statistik` laufen unverändert daneben. PostHog
liefert die Auswertungen, die der Eigenbau nicht hat (Retention-Kohorten,
Funnels, Pfade), um der Chefredaktion die Nutzung zu belegen.
"""
import datetime
import json
import re
import uuid
from zoneinfo import ZoneInfo

import analytics_hogql as hq
import analytics_pseudonym as ap
import analytics_rollup as ar
import healthcheck as hc

#: Stand-Marker im PRIVATEN Bucket. Liegt unter `analytics/`, weil der App-SA
#: dort nur unter diesem Prefix schreiben darf (bedingte IAM-Bindung, SPEC §13.4).
STAND_KEY = "analytics/posthog/stand.json"

#: Obergrenze je Kalendermonat. Über dem Free-Kontingent (1 Mio.) verwirft
#: PostHog still; die Bremse greift vorher und macht den Lauf laut (ungesund).
#: 700.000 statt 900.000, weil sich seit 2026-09-23 das Browser-Skript dasselbe
#: Kontingent teilt (es hat keine eigene Bremse).
MONATSBUDGET = 700_000

DEADMAN_SLUG = "posthog"   # Env HC_PING_POSTHOG

#: Fester Namensraum für die Ereignis-UUIDs. NIE ändern: PostHog dedupliziert
#: über die UUID, ein neuer Namensraum machte jeden Re-Run zur Doppelzählung.
NAMENSRAUM = uuid.UUID("9653dbfd-5eee-4eef-8c79-66c076f129b1")

#: `detail`-Schlüssel, die nie zu PostHog gehen. Der Schreibweg hält Freitext
#: schon aus dem Journal heraus (docs/analytics.md, Regel 5); das hier ist der
#: doppelte Boden vor dem Drittverarbeiter.
FREITEXT_SCHLUESSEL = frozenset(("q", "begriff", "stelle", "satz", "regel", "email",
                                 "titel", "text"))

#: distinct_id-Präfix für Ereignisse ohne Pseudonym (Versand-Lauf, anonyme
#: Suchen). Sie bekommen kein Personenprofil (`$process_person_profile: false`).
ANONYM = "anonym"

#: Welche Protokoll-Arten als welches PostHog-Ereignis mit welchen Feldern
#: rausgehen. Die EINE Regel für den Protokoll-Weg: Felder kommen nur aus dieser
#: Allowlist. Suchbegriffe dürfen mit Pseudonym zu PostHog (Florian, 2026-09-23);
#: `FREITEXT_SCHLUESSEL` gilt nur für den Journal-Weg (`_detail`). Der Name ist
#: `suchbegriff`, nicht `search_performed`: der Suchdienst zählt jede
#: Indexanfrage, das Protokoll eine Recherche. Abo-Titel und beobachtete Person
#: gehen seit 2026-09-25 mit (Florian: sehen, WELCHE Themen und Mandatsträger
#: verfolgt werden); Satz, Regel und Treffer bleiben im privaten Bucket.
#: Seit 2026-09-25 zusätzlich das komplette Themen-Monitoring (Vorschau, Fehler,
#: Rückblick, Änderung) samt Satz, Regel und Trefferlisten: /statistik/protokoll
#: wird abgeschaltet, PostHog ist dann der einzige Ort, an dem man es nachliest.
_REGEL_FELDER = ("regel",)
PROTOKOLL_EXPORT = {
    "abo_angelegt": ("abo_angelegt", ("abo_id", "titel", "satz", "regel", "rhythmus")),
    "person_abo_angelegt": ("person_abo_angelegt",
                            ("abo_id", "titel", "person_id", "kommunen", "rhythmus")),
    "abo_geloescht": ("abo_geloescht", ("abo_id", "titel")),
    "abo_uebernommen": ("abo_uebernommen", ("abo_id", "vorlage_id", "titel", "rhythmus")),
    "abo_geaendert": ("abo_geaendert", ("abo_id", "titel", "satz", "satz_alt", "regel",
                                        "regel_alt", "rhythmus", "regel_geaendert")),
    "abo_geteilt": ("abo_geteilt", ("abo_id", "titel", "geteilt")),
    "vorschau": ("vorschau", ("satz", "hinweis", "nachgeschaerft", "regel", "treffer",
                              "knapp_daneben", "kandidaten", "gefiltert", "geprueft",
                              "dauer_ms")),
    "vorschau_fehler": ("vorschau_fehler", ("satz", "hinweis", "nachgeschaerft", "meldung")),
    "rueckblick": ("rueckblick", ("abo_id", "titel", "satz", "regel", "treffer",
                                  "kandidaten", "geprueft", "tage", "dauer_ms")),
    "suche": ("suchbegriff", ("begriff", "treffer")),
    # Gremien- und Sitzungs-Abos (seit 2026-10-07): nur die Änderung. Die
    # Protokoll-Art `gremien_abo_angelegt` geht bewusst NICHT mit: das
    # Frontend schickt ein Journal-Ereignis desselben Namens, das PostHog schon
    # erreicht, und beide zu exportieren zählte jede Anlage doppelt.
    "gremien_abo_geaendert": ("gremien_abo_geaendert",
                              ("abo_id", "takt", "ausloeser", "zusatz_empfaenger")),
    # Storyalarm-Abo (seit 2026-10): wie bei den Gremien nur die Änderung; die
    # Anlage meldet das Frontend selbst (`meldeStoryalarmAbo`).
    "storyalarm_abo_geaendert": ("storyalarm_abo_geaendert",
                                 ("abo_id", "felder", "gebiete", "kategorien", "nur_stark",
                                  "takt", "aktiv")),
}
TEXT_DECKEL = 500
#: Längere Freitexte (Satz, Hinweis, Fehlermeldung): so lang, wie das Protokoll
#: sie speichert (`abo_protokoll.MAX_TEXT`).
LANGTEXT = {"satz": 2000, "satz_alt": 2000, "hinweis": 2000, "meldung": 2000}
#: Die Teile einer Regel, die mitgehen (Typ wie in Protokoll.tsx).
REGEL_TEILE = ("titel", "any_of", "orte", "slugs", "not", "begruendung", "rueckfrage")
#: Die Felder eines Treffers; `beratungen` und `detail_url` bleiben weg.
TREFFER_TEILE = ("id", "betreff", "kommune", "gremium", "doktyp", "datum",
                 "pdf_view_url", "begruendung", "fundstelle", "konfidenz")
#: Obergrenze der serialisierten Properties eines Ereignisses. PostHog verwirft
#: Ereignisse über 1 MB still; gekappt wird deshalb vorher und sichtbar.
EREIGNIS_DECKEL = 64 * 1024

_UUID_FORM = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")
#: distinct_id der Systemereignisse (Abo-Bestand), ebenfalls ohne Personenprofil.
SYSTEM = "ratsmonitor-system"


def ereignis_uuid(schluessel: str) -> str:
    return str(uuid.uuid5(NAMENSRAUM, schluessel))


def zeitstempel(empfangen: str, index: int) -> str:
    """Server-Empfangszeit plus `index` Millisekunden, ISO mit `…Z`.

    Deterministisch aus gespeicherten Feldern (Voraussetzung der PostHog-Dedup),
    und der Versatz hält die Reihenfolge innerhalb eines Batches."""
    basis = datetime.datetime.strptime(empfangen, "%Y-%m-%dT%H:%M:%SZ")
    t = basis + datetime.timedelta(milliseconds=index)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def _detail(detail) -> dict:
    """`detail` flach übernehmen, Freitext-Schlüssel raus, Dokument normiert."""
    out = {k: v for k, v in (detail or {}).items()
           if k not in FREITEXT_SCHLUESSEL and isinstance(v, (str, int, float, bool))}
    if "dokument" in out:
        out["dokument"] = ar.dokument_schluessel(out["dokument"])
    return out


def ereignisse_aus_objekt(obj, *, tag, basis_url, ausschluss=(), karte=None):
    """Ein Journal-Objekt -> Liste von PostHog-Ereignissen (rein, kein Netz).

    `karte` ist die Datumskarte des Rollups (`ar.datumskarte`): mit ihr trägt
    jedes Ereignis mit `dokument` dasselbe Archiv-Fach wie im Rollup."""
    karte = karte or {}
    out = []
    pseudo = obj.get("nutzer") or None
    if pseudo and pseudo in ausschluss:
        return out
    quelle = obj.get("quelle") or ""
    batch = obj.get("batch") or ""
    # Der Index zählt über ALLE Ereignisse, auch kaputte: so bleibt die UUID
    # eines Ereignisses stabil, egal was neben ihm im Batch steht.
    for i, ev in enumerate(obj.get("events") or ()):
        if not isinstance(ev, dict) or not ev.get("art"):
            continue
        art = str(ev.get("art"))
        pfad = ev.get("pfad") or ""
        detail = ev.get("detail") if isinstance(ev.get("detail"), dict) else {}
        props = _detail(detail)
        props.update(_basis_props(tag, quelle))
        props["batch"] = batch
        if not pseudo:
            props["$process_person_profile"] = False
        # Die PostHog-Session-Id, die das Browser-Skript an das Ereignis
        # gestempelt hat; nur in UUID-Form, sonst wäre sie eine erfundene Sitzung.
        sitzung = ev.get("sitzung")
        if isinstance(sitzung, str) and _UUID_FORM.match(sitzung):
            props["$session_id"] = sitzung
        if pfad:
            props["$pathname"] = pfad
            props["bereich"] = ar.bereich(pfad)
        props["kommune"] = props.get("kommune") or ar.kommune_aus_pfad(pfad)
        props["client_zeit"] = ev.get("zeit")
        # Archiv-Tiefe wie im Rollup (`aggregiere`): an jedem Ereignis mit
        # Dokument, ohne bekanntes Datum `unbekannt` statt einer Schätzung.
        key = ar.dokument_schluessel(detail.get("dokument"))
        if key:
            datum = karte.get(key)
            props["archiv_fach"] = ar.archiv_bucket(datum, tag)
            if datum:
                props["dokument_datum"] = datum

        if art == "seite":
            name = "$pageview"
            props["$current_url"] = basis_url.rstrip("/") + pfad
        elif art == "dauer":
            name = "verweildauer"
            ms = ar._zahl(ev.get("dauerMs"))
            props["gekappt"] = ms > ar.SEGMENT_DECKEL_MS
            props["dauer_ms"] = min(ms, ar.SEGMENT_DECKEL_MS)
        else:
            name = str(ev.get("name") or art)
            if art == "feature":
                # Der Funnel-Schritt „gearbeitet" (Registry `arbeit`).
                props["arbeit"] = name in hq.ARBEIT_FEATURES

        out.append({
            "event": name,
            "distinct_id": pseudo or f"{ANONYM}:{quelle or 'unbekannt'}",
            "uuid": ereignis_uuid(f"{batch}:{i}"),
            "timestamp": zeitstempel(obj.get("empfangen"), i),
            "properties": props,
        })
    return out


def _basis_props(tag, quelle):
    return {"quelle": quelle, "journal_tag": tag, "$geoip_disable": True,
            "$lib": "ratsmonitor-journal"}


def ereignisse_aus_protokoll(eintraege, *, tag, ausschluss=()):
    """Abo-Ereignisse und Suchbegriffe aus dem Protokoll (`PROTOKOLL_EXPORT`).

    Felder nur aus der Allowlist: Satz, Regeln, Kommunen und Trefferlisten
    bleiben im privaten Bucket. Ohne Pseudonym fällt der Eintrag weg (ein
    anonymes „abonniert" trägt keinen Funnel, ein Suchbegriff nur mit Person)."""
    out = []
    for e in eintraege or ():
        if not isinstance(e, dict) or e.get("art") not in PROTOKOLL_EXPORT:
            continue
        name, felder = PROTOKOLL_EXPORT[e["art"]]
        pseudo = e.get("pseudonym") or None
        if not pseudo or pseudo in ausschluss or not e.get("id") or not e.get("zeit"):
            continue
        try:
            zeit = zeitstempel(e["zeit"], 0)
        except (TypeError, ValueError):  # ein kaputter Eintrag ist eine Lücke, kein Tagesfehler
            continue
        props = _basis_props(tag, "abo-dienst" if name != "suchbegriff" else "explorer")
        for feld in felder:
            props.update(_protokoll_wert(feld, e.get(feld)))
        _kappe(props)
        out.append({
            "event": name,
            "distinct_id": pseudo,
            "uuid": ereignis_uuid(f"protokoll:{e['id']}"),
            "timestamp": zeit,
            "properties": props,
        })
    return out


def _text(wert, grenze=TEXT_DECKEL) -> str:
    return str(wert)[:grenze]


def _treffer(liste) -> list:
    out = []
    for t in liste or ():
        if not isinstance(t, dict):
            continue
        eintrag = {}
        for k in TREFFER_TEILE:
            v = t.get(k)
            if isinstance(v, str):
                eintrag[k] = v[:400]
            elif isinstance(v, (int, float)) and not isinstance(v, bool):
                eintrag[k] = v
        out.append(eintrag)
    return out


def _regel(regel) -> dict:
    """Die Regel als Objekt plus flache Ableitungen (Insights gruppieren nur
    auf Skalaren): Begriffsgruppen mit ` ; `, Begriffe darin mit ` | `."""
    if not isinstance(regel, dict):
        return {}
    teile = {k: regel[k] for k in REGEL_TEILE if k in regel}
    gruppen = [g for g in regel.get("any_of") or () if isinstance(g, list)]
    return {
        "regel": teile,
        "regel_begriffe": " ; ".join(" | ".join(str(b) for b in g) for g in gruppen),
        "regel_orte": ", ".join(str(o) for o in regel.get("orte") or ()),
        "regel_slugs": ", ".join(str(o) for o in regel.get("slugs") or ()),
        "regel_not": ", ".join(str(o) for o in regel.get("not") or ()),
        "regel_begruendung": _text(regel.get("begruendung") or ""),
        "regel_rueckfrage": _text(regel.get("rueckfrage") or ""),
    }


def _protokoll_wert(feld, wert) -> dict:
    """Ein Protokoll-Feld als PostHog-Properties (eins oder mehrere)."""
    if wert is None:
        return {}
    if feld in _REGEL_FELDER:
        return _regel(wert)
    if feld == "regel_alt":
        alt = _regel(wert)
        return {"regel_alt": alt["regel"], "regel_alt_begriffe": alt["regel_begriffe"]} if alt else {}
    if feld in ("treffer", "knapp_daneben") and isinstance(wert, list):
        # Eigene Namen: `treffer` führt PostHog schon als Zahl (Suchbegriffe),
        # eine Liste unter demselben Namen wäre dort nicht mehr abfragbar.
        liste = _treffer(wert)
        if feld == "treffer":
            return {"treffer_liste": liste, "treffer_n": len(liste)}
        return {"knapp_liste": liste, "knapp_n": len(liste)}
    if feld == "ausloeser" and isinstance(wert, dict):
        # Flach als sortierte Liste der eingeschalteten Auslöser: Insights
        # gruppieren nur auf Skalaren, und ein Objekt wäre dort nicht abfragbar.
        return {"ausloeser_an": ", ".join(sorted(str(k) for k, v in wert.items() if v))}
    if feld in ("kommunen", "felder", "gebiete", "kategorien") and isinstance(wert, list):
        return {feld: ", ".join(str(k) for k in wert)}
    if feld == "takt" and isinstance(wert, dict):
        # Storyalarm: `{"art": "woche", "wochentag": 1, "stunde": 8}` flach.
        out = {"takt": _text(wert.get("art") or "")}
        for k in ("wochentag", "stunde"):
            if isinstance(wert.get(k), int) and not isinstance(wert.get(k), bool):
                out[k] = wert[k]
        return out
    if isinstance(wert, bool):
        return {feld: wert}
    if isinstance(wert, str):
        return {feld: _text(wert, LANGTEXT.get(feld, TEXT_DECKEL))}
    if isinstance(wert, (int, float)):
        return {feld: ar._zahl(wert)}
    return {}


def _kappe(props: dict) -> None:
    """Hält ein Ereignis unter `EREIGNIS_DECKEL`: erst `knapp_liste` leeren,
    dann die Trefferliste halbieren. Die Zählfelder bleiben die echten Zahlen,
    und `gekappt` sagt, dass die Liste nicht vollständig ist."""
    def zu_gross():
        return len(json.dumps(props, ensure_ascii=False)) > EREIGNIS_DECKEL
    if not zu_gross():
        return
    props["gekappt"] = True
    if props.get("knapp_liste"):
        props["knapp_liste"] = []
    while zu_gross() and props.get("treffer_liste"):
        props["treffer_liste"] = props["treffer_liste"][:len(props["treffer_liste"]) // 2]
    while zu_gross():   # letzter Boden: lange Texte kürzen
        lang = max((k for k, v in props.items() if isinstance(v, str)),
                   key=lambda k: len(props[k]), default=None)
        if not lang or len(props[lang]) < 100:
            break
        props[lang] = props[lang][:len(props[lang]) // 2]


def _tagesende_utc(tag: str) -> str:
    """23:59:59 Berliner Zeit des Tages, als UTC-Zeitstempel. Das Projekt rechnet
    in Europe/Berlin; 23:59:59 UTC läge dort schon im Folgetag."""
    ende = datetime.datetime.fromisoformat(f"{tag}T23:59:59").replace(tzinfo=ZoneInfo("Europe/Berlin"))
    return ende.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def ereignis_aus_bestand(schnapp) -> dict:
    """Der Abo-Bestands-Snapshot des Rollups als ein Tagesereignis.

    Nur Zahlen, keine Pseudonyme: die Liste `nutzerMitAbo` geht als Anzahl."""
    tag = schnapp["tag"]
    props = _basis_props(tag, "rollup")
    props.update({
        "$process_person_profile": False,
        "themen_abos": ar._zahl(schnapp.get("themenAbos")),
        "personen_abos": ar._zahl(schnapp.get("personenAbos")),
        "aktive_abos": ar._zahl(schnapp.get("aktiveAbos")),
        "nutzer_mit_abo": len(schnapp.get("nutzerMitAbo") or ()),
    })
    # Je Art nur, wenn der Snapshot die Listen trägt: ältere Snapshots kennen
    # die Arten nicht, und ein fehlendes Feld ist ehrlicher als „0 Nutzer".
    for schluessel, feld in (("nutzerMitThemenAbo", "nutzer_mit_themen_abo"),
                             ("nutzerMitPersonenAbo", "nutzer_mit_personen_abo"),
                             ("nutzerMitGremienAbo", "nutzer_mit_gremien_abo"),
                             ("nutzerMitStoryalarmAbo", "nutzer_mit_storyalarm_abo")):
        if isinstance(schnapp.get(schluessel), list):
            props[feld] = len(schnapp[schluessel])
    # Gremien-Abos gibt es erst seit 2026-10: ältere Snapshots tragen keine Zahl.
    if "gremienAbos" in schnapp:
        props["gremien_abos"] = ar._zahl(schnapp.get("gremienAbos"))
    if "storyalarmAbos" in schnapp:
        props["storyalarm_abos"] = ar._zahl(schnapp.get("storyalarmAbos"))
    return {
        "event": "abo_bestand",
        "distinct_id": SYSTEM,
        "uuid": ereignis_uuid(f"bestand:{tag}"),
        "timestamp": _tagesende_utc(tag),
        "properties": props,
    }


def ereignis_datenbestand(tag, vorlagen, sitzungen) -> dict:
    """Der Datenbestand eines Tages, personenfrei: Portale (RIS-Slugs, Nenner
    von „X von N Portalen angesehen"), Vorlagen und Sitzungen im Index."""
    props = _basis_props(tag, "index")
    props.update({"$process_person_profile": False,
                  "portale": ar.portale_zahl(vorlagen),
                  "vorlagen": len(vorlagen or ()), "sitzungen": len(sitzungen or ())})
    return {"event": hq.EV_DATENBESTAND, "distinct_id": hq.SYSTEM,
            "uuid": ereignis_uuid(f"datenbestand:{tag}"),
            "timestamp": _tagesende_utc(tag), "properties": props}


def ereignisse_aus_bestand_abos(schnapp, *, ausschluss=()) -> list:
    """Jedes Abo des Snapshots als Tagesereignis `abo_im_bestand`.

    Beantwortet „welche Themen und Mandatsträger verfolgen die Redakteure"
    (Florian, 2026-09-25) für den BESTAND, also auch für Abos von vor dem
    Protokoll-Beginn; die Anlage-Ereignisse allein sähen nur Neues. Nur Titel,
    Art und Person, nie Satz, Regel oder Adresse (die stehen gar nicht im
    Snapshot). Ältere Snapshots ohne `abos` liefern nichts."""
    tag = schnapp["tag"]
    zeit = _tagesende_utc(tag)
    out = []
    for abo in schnapp.get("abos") or ():
        if not isinstance(abo, dict) or not abo.get("pseudonym") or not abo.get("id"):
            continue
        # Doppelter Boden: der Rollup filtert schon, führt die Liste aber optional.
        if abo["pseudonym"] in ausschluss:
            continue
        props = _basis_props(tag, "rollup")
        # Am System statt am Abonnenten: ein Bestand ist keine Aktivität, und
        # ein Ereignis unter dem Pseudonym machte jeden Abonnenten jeden Tag zum
        # aktiven Redakteur (WAU, DAU, Morgen-Mail). Wer abonniert hat, steht
        # als Property `abonnent`.
        props["$process_person_profile"] = False
        props.update({"abonnent": abo["pseudonym"], "abo_id": abo["id"],
                      "abo_art": abo.get("art"),
                      "titel": str(abo.get("titel") or "")[:TEXT_DECKEL],
                      "aktiv": bool(abo.get("aktiv", True)),
                      "rhythmus": abo.get("rhythmus")})
        if abo.get("art") == "person":
            props["person_id"] = abo.get("person_id")
            props["kommunen"] = ", ".join(str(k) for k in abo.get("kommunen") or ())
        elif abo.get("art") == "gremium":
            # Gremien- oder Sitzungs-Abo, dazu Gremium und Kommune (RIS-Slug),
            # soweit der Snapshot sie kennt: ein fehlendes Feld bleibt weg.
            for feld in ("typ", "gremium_name", "kommune"):
                if abo.get(feld):
                    props[feld] = str(abo[feld])[:TEXT_DECKEL]
        elif abo.get("art") == "storyalarm":
            # Gebiete und Kategorien flach (Insights gruppieren nur auf Skalaren).
            for feld in ("gebiete", "kategorien"):
                if isinstance(abo.get(feld), list):
                    props[feld] = ", ".join(str(x) for x in abo[feld])[:TEXT_DECKEL]
            if isinstance(abo.get("nur_stark"), bool):
                props["nur_stark"] = abo["nur_stark"]
        out.append({
            "event": "abo_im_bestand",
            "distinct_id": SYSTEM,
            "uuid": ereignis_uuid(f"bestand-abo:{tag}:{abo['id']}"),
            "timestamp": zeit,
            "properties": props,
        })
    return out


# --------------------------------------------------------------------------
# Sender
# --------------------------------------------------------------------------
PAKET = 500
#: Ein Paket schließt auch nach so vielen Bytes: `/batch/` nimmt höchstens 20 MB,
#: und Vorschauen mit Trefferlisten sind hundertmal größer als ein Seitenaufruf.
PAKET_BYTES = 4 * 1024 * 1024
VERSUCHE = 3
TIMEOUT_SEK = 30


class PosthogFehler(Exception):
    """Ein Paket kam endgültig nicht an. Die Meldung nennt nie den Key.

    `gesendet` zählt die Ereignisse der Pakete davor: sie sind schon im
    PostHog-Kontingent und gehören in den Monatszähler."""

    def __init__(self, meldung, gesendet=0):
        super().__init__(meldung)
        self.gesendet = gesendet


def _ohne_key(text, key) -> str:
    return str(text or "")[:300].replace(key, "phc_***") if key else str(text or "")[:300]


def _pakete(events):
    """Pakete zu höchstens `PAKET` Ereignissen und `PAKET_BYTES` Bytes."""
    paket, groesse = [], 0
    for ev in events:
        n = len(json.dumps(ev, ensure_ascii=False).encode()) + 1
        if paket and (len(paket) >= PAKET or groesse + n > PAKET_BYTES):
            yield paket
            paket, groesse = [], 0
        paket.append(ev)
        groesse += n
    if paket:
        yield paket


def sende(events, *, key, host, post=None, schlaf=None) -> int:
    """Schickt `events` in Paketen an `<host>/batch/`. Rückgabe: Anzahl Anfragen.

    429, 5xx und Verbindungsfehler werden bis zu `VERSUCHE`-mal mit Pause
    wiederholt; jeder andere Nicht-2xx-Status (400 kaputtes Paket, 401 falscher
    Key) ist ein Konfigurationsfehler und bricht sofort ab. Eine Wiederholung
    kann nicht doppelt zählen: PostHog dedupliziert über die UUID."""
    import time

    import requests
    post = post or requests.post
    schlaf = schlaf or time.sleep
    url = host.rstrip("/") + "/batch/"
    anfragen = gesendet = 0
    for teil in _pakete(events):
        paket = {"api_key": key, "batch": teil}
        for versuch in range(1, VERSUCHE + 1):
            anfragen += 1
            try:
                antwort = post(url, json=paket, timeout=TIMEOUT_SEK)
            except Exception as exc:  # noqa: BLE001 — Transport: wiederholen
                grund = f"Verbindungsfehler: {_ohne_key(exc, key)}"
            else:
                if 200 <= antwort.status_code < 300:
                    gesendet += len(paket["batch"])
                    break
                grund = f"HTTP {antwort.status_code}: {_ohne_key(antwort.text, key)}"
                if antwort.status_code != 429 and antwort.status_code < 500:
                    raise PosthogFehler(grund, gesendet)
            if versuch == VERSUCHE:
                raise PosthogFehler(grund, gesendet)
            schlaf(2 ** versuch)
    return anfragen


def pruefe_key(*, key, host, post=None) -> None:
    """Wirft `PosthogFehler`, wenn PostHog den Projekt-Key nicht kennt.

    `/batch/` nimmt auch einen falschen Key mit 200 an und verwirft die
    Ereignisse erst später still (PostHog-Issue #54670). `/flags` lehnt ihn
    dagegen mit 401 ab (gemessen 2026-09-23) und ist deshalb die Vorab-Probe,
    ohne die ein Tippfehler im Key wochenlang als gesunder Lauf durchginge."""
    import requests
    post = post or requests.post
    try:
        antwort = post(host.rstrip("/") + "/flags/?v=2",
                       json={"api_key": key, "distinct_id": "ratsmonitor-schluesselprobe"},
                       timeout=TIMEOUT_SEK)
    except Exception as exc:  # noqa: BLE001
        raise PosthogFehler(f"Schlüsselprobe: Verbindungsfehler: {_ohne_key(exc, key)}") from None
    if not 200 <= antwort.status_code < 300:
        raise PosthogFehler(f"Schlüsselprobe: HTTP {antwort.status_code}: "
                            f"{_ohne_key(antwort.text, key)}")


# --------------------------------------------------------------------------
# Lauf
# --------------------------------------------------------------------------
class BudgetErschoepft(Exception):
    pass


#: Protokoll-Arten, die vor 2026-09-25 nie exportiert wurden: nur sie gehen beim
#: Nachholen (`--nur-protokoll`) raus. Die übrigen liegen mit derselben UUID
#: schon in PostHog, und ein Re-Send mit neuen Feldern ersetzt dort nicht
#: verlässlich (Dedup behält irgendeine der beiden Zeilen).
NACHHOL_ARTEN = frozenset({"vorschau", "vorschau_fehler", "rueckblick",
                           "abo_geaendert", "abo_uebernommen", "abo_geteilt"})


def _tag_ereignisse(speicher, tag, *, basis_url, ausschluss, verworfen, karte=None,
                    nur_protokoll=False):
    """Alle PostHog-Ereignisse eines Tages plus die Zahl der Journal-Ereignisse
    und der Pseudonyme (beide für das Leer-Signal)."""
    if nur_protokoll:
        eintraege = [e for e in speicher.protokoll_eintraege(tag) or ()
                     if isinstance(e, dict) and e.get("art") in NACHHOL_ARTEN]
        return ereignisse_aus_protokoll(eintraege, tag=tag, ausschluss=ausschluss), 0, 0
    vortag = (datetime.date.fromisoformat(tag) - datetime.timedelta(days=1)).isoformat()
    gesehen = ar.batch_ids_aus_namen(speicher.journal_namen(vortag))
    events = []
    for obj in speicher.journal_objekte(tag):
        if not isinstance(obj, dict):
            verworfen["kaputt"] += 1
            continue
        batch = obj.get("batch")
        if batch in gesehen:
            verworfen["duplikate"] += 1
            continue
        if batch:
            gesehen.add(batch)
        try:
            events += ereignisse_aus_objekt(obj, tag=tag, basis_url=basis_url,
                                            ausschluss=ausschluss, karte=karte)
        except Exception:  # noqa: BLE001 — ein kaputtes Objekt ist eine Lücke, kein Tagesfehler
            verworfen["kaputt"] += 1
    n_journal = len(events)
    pseudonyme = {e["distinct_id"] for e in events
                  if not e["properties"].get("$process_person_profile") is False}
    events += ereignisse_aus_protokoll(speicher.protokoll_eintraege(tag), tag=tag,
                                       ausschluss=ausschluss)
    return events, n_journal, len(pseudonyme)


def lauf(speicher, *, key, host, basis_url, jetzt=None, ausschluss_emails=(),
         secret=None, tage=None, dry_run=False, monatsbudget=MONATSBUDGET,
         post=None, schlaf=None, nur_protokoll=False) -> dict:
    """Ein Weiterleitungs-Lauf. Außenkanten stecken in `speicher` und `post`.

    Dieselbe Marker-Logik wie der Rollup: nur die LÜCKENLOSE Folge vollständig
    gesendeter Tage schiebt `letzterTag` vor, ein gescheiterter Tag wird morgen
    wiederholt (PostHog dedupliziert die bereits angekommenen Pakete über die
    UUID). `--tag`/`--von/--bis` lassen `letzterTag` stehen, zählen aber das
    Monatsbudget mit, denn das Kontingent zählt jedes gesendete Ereignis."""
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    bericht = {"tage": [], "ereignisse": 0, "gesendet": 0, "fehler": [],
               "verworfen": {"kaputt": 0, "duplikate": 0}, "gesund": False}
    if not key:
        print("[posthog] POSTHOG_PROJECT_KEY fehlt — Export aus, kein Ping", flush=True)
        return bericht

    secret = ap.secret_aus_env() if secret is None else secret
    ausschluss = {p for p in (ap.pseudonym(e, secret) for e in ausschluss_emails or ()) if p}
    heute = ap.tag_berlin(jetzt)
    gestern = (datetime.date.fromisoformat(heute) - datetime.timedelta(days=1)).isoformat()
    monat = heute[:7]
    stand = speicher.posthog_stand() or {}
    erzwungen = tage is not None
    tage = list(tage) if erzwungen else ar.tage_zum_verarbeiten(stand, gestern)
    zaehler = ar._zahl(stand.get("gesendetImMonat")) if stand.get("monat") == monat else 0

    if not dry_run:
        try:
            pruefe_key(key=key, host=host, post=post)
        except PosthogFehler as exc:
            bericht["fehler"].append(("schluessel", str(exc)))
            print(f"[posthog] {exc}", flush=True)
            return bericht

    letzter_ok, kette_offen = None, False
    journal_je_tag, koepfe_je_tag = {}, {}
    karte = {}
    if tage and not nur_protokoll and hasattr(speicher, "datumskarte"):
        try:
            karte = speicher.datumskarte()
        except Exception as exc:  # noqa: BLE001
            # Kein Tag ohne Karte: die Dokument-Ereignisse gingen sonst mit
            # `archiv_fach: unbekannt` raus, und ein Re-Send ersetzt in PostHog
            # nicht verlässlich. Marker bleibt, morgen wird wiederholt (wie im
            # Rollup, der hier ebenfalls abbricht).
            bericht["fehler"].append(("datumskarte", str(exc)))
            print(f"[posthog] Datumskarte nicht geladen, keine Tage gesendet: {exc}",
                  flush=True)
            tage = []
    for tag in tage:
        try:
            events, n_journal, koepfe = _tag_ereignisse(
                speicher, tag, basis_url=basis_url, ausschluss=ausschluss,
                verworfen=bericht["verworfen"], karte=karte,
                nur_protokoll=nur_protokoll)
            if zaehler + len(events) > monatsbudget:
                raise BudgetErschoepft(
                    f"Monatsbudget {monatsbudget} erreicht ({zaehler} gesendet)")
            if not dry_run and events:
                try:
                    sende(events, key=key, host=host, post=post, schlaf=schlaf)
                except PosthogFehler as exc:
                    zaehler += exc.gesendet
                    bericht["gesendet"] += exc.gesendet
                    raise
                zaehler += len(events)
                bericht["gesendet"] += len(events)
            bericht["ereignisse"] += len(events)
            bericht["tage"].append(tag)
            journal_je_tag[tag], koepfe_je_tag[tag] = n_journal, koepfe
            if not kette_offen:
                letzter_ok = tag
        except Exception as exc:  # noqa: BLE001 — ein Tag reißt die anderen nicht mit
            kette_offen = True
            bericht["fehler"].append((tag, str(exc)))
            print(f"[posthog] {tag} nicht gesendet: {exc}", flush=True)
            if isinstance(exc, BudgetErschoepft):
                break

    # Der Abo-Bestand hat einen EIGENEN Wasserstand (`bestandBis`), weil er
    # nicht im Journal entsteht, sondern im Rollup (4:45): lief der zu spät oder
    # scheiterte er, fehlt der Snapshot beim Tageslauf. Hinge er an der
    # Tages-Kette, wäre er entweder für immer übersprungen (Kette läuft weiter)
    # oder hielte die Kette für immer fest (der Snapshot eines Nachhol-Tages
    # entsteht nie). So wird jeder Snapshot gesendet, sobald er existiert.
    bestand_bis = stand.get("bestandBis")
    try:
        if nur_protokoll:
            kandidaten = []
        elif erzwungen:
            kandidaten = [t for t in speicher.bestand_tage() if t in set(tage)]
        else:
            kandidaten = [t for t in speicher.bestand_tage()
                          if (not bestand_bis or t > bestand_bis) and t <= gestern]
        events = []
        for t in kandidaten:
            schnapp = speicher.bestand(t)
            events.append(ereignis_aus_bestand(schnapp))
            events += ereignisse_aus_bestand_abos(schnapp, ausschluss=ausschluss)
        if events and zaehler + len(events) > monatsbudget:
            raise BudgetErschoepft(f"Monatsbudget {monatsbudget} erreicht ({zaehler} gesendet)")
        if events and not dry_run:
            try:
                sende(events, key=key, host=host, post=post, schlaf=schlaf)
            except PosthogFehler as exc:
                zaehler += exc.gesendet
                bericht["gesendet"] += exc.gesendet
                raise
            zaehler += len(events)
            bericht["gesendet"] += len(events)
        bericht["ereignisse"] += len(events)
        if kandidaten and not erzwungen:
            bestand_bis = max(kandidaten)
    except Exception as exc:  # noqa: BLE001
        bericht["fehler"].append(("bestand", str(exc)))
        print(f"[posthog] Abo-Bestand nicht gesendet: {exc}", flush=True)

    # Der Datenbestand (Portale-Zahl, Nenner von „X von N Portalen") EINMAL je
    # Regellauf, am gestrigen Tag. Nicht beim Nachfahren: der Index von heute
    # gehört nicht an einen Alt-Tag. Ohne Index schweigt er, statt 0 zu melden.
    if not erzwungen and hasattr(speicher, "indexe"):
        try:
            vorlagen, sitzungen = speicher.indexe()
            if ar.portale_zahl(vorlagen):
                events = [ereignis_datenbestand(gestern, vorlagen, sitzungen)]
                if zaehler + 1 > monatsbudget:
                    raise BudgetErschoepft(f"Monatsbudget {monatsbudget} erreicht")
                if not dry_run:
                    sende(events, key=key, host=host, post=post, schlaf=schlaf)
                    zaehler += 1
                    bericht["gesendet"] += 1
                bericht["ereignisse"] += 1
        except Exception as exc:  # noqa: BLE001
            bericht["fehler"].append(("datenbestand", str(exc)))
            print(f"[posthog] Datenbestand nicht gesendet: {exc}", flush=True)

    if not dry_run and (bericht["tage"] or bericht["fehler"]
                        or bestand_bis != stand.get("bestandBis")):
        neu = {"monat": monat, "gesendetImMonat": zaehler,
               "erzeugt": jetzt.strftime("%Y-%m-%dT%H:%M:%SZ")}
        if bestand_bis:
            neu["bestandBis"] = bestand_bis
        vorher = stand.get("letzterTag")
        neuer_tag = vorher if erzwungen else (letzter_ok or vorher)
        if neuer_tag:
            neu["letzterTag"] = neuer_tag
        speicher.schreibe(STAND_KEY, neu)   # ZULETZT

    werktage = [t for t in bericht["tage"] if ar.ist_werktag(t)]
    gemessen = werktage[-1] if werktage else (bericht["tage"][-1] if bericht["tage"] else None)
    bericht["gesund"] = ar._lauf_gesund(
        journal_je_tag.get(gemessen, 0), bool(werktage), len(bericht["fehler"]),
        koepfe_je_tag.get(gemessen, 0))
    return bericht


def deadman(bericht: dict) -> None:
    """Erfolgs-Ping nur bei plausiblem Lauf, nie ein /fail (s. `healthcheck.py`)."""
    if bericht.get("gesund"):
        hc.ping_success(DEADMAN_SLUG)


# --------------------------------------------------------------------------
# Außenkanten: GCS und CLI
# --------------------------------------------------------------------------
HOST_STANDARD = "https://eu.i.posthog.com"
BASIS_URL_STANDARD = "https://ratsmonitor.example.org"


class PosthogSpeicher(ar.GcsSpeicher):
    """Liest Journal, Protokoll und Bestands-Snapshot wie der Rollup und hält
    den eigenen Stand-Marker. Schreibt nichts außer `STAND_KEY`."""

    def posthog_stand(self) -> dict:
        return ar.s3util.get_json(self.privat(), STAND_KEY, default={}) or {}

    def bestand_tage(self) -> list:
        return sorted(b.name[len(ar.BESTAND_PREFIX):-len(".json")]
                      for b in self.privat().list_blobs(prefix=ar.BESTAND_PREFIX)
                      if b.name.endswith(".json"))

    def bestand(self, tag: str):
        return ar.s3util.get_json(self.privat(), f"{ar.BESTAND_PREFIX}{tag}.json",
                                  default=None)


def parse_args(argv=None):
    import argparse
    p = argparse.ArgumentParser(description="Journal -> PostHog Cloud EU (nächtlich).")
    p.add_argument("--tag", metavar="YYYY-MM-DD", help="genau diesen Tag (ohne Marker)")
    p.add_argument("--von", metavar="YYYY-MM-DD", help="Backfill: erster Tag (ohne Marker)")
    p.add_argument("--bis", metavar="YYYY-MM-DD", help="Backfill: letzter Tag")
    p.add_argument("--dry-run", action="store_true", help="zählen, nichts senden/schreiben")
    p.add_argument("--nur-protokoll", action="store_true",
                   help="nur die vor 2026-09-25 nie exportierten Protokoll-Arten "
                        "(Vorschau, Rückblick, …) nachholen; mit --von/--bis")
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    tage = None
    if args.tag:
        tage = [args.tag]
    elif args.von or args.bis:
        if not (args.von and args.bis):
            raise SystemExit("--von und --bis gehören zusammen")
        tage = ar._spanne(args.von, args.bis)
    if args.nur_protokoll and tage is None:
        # Ein Regellauf ohne Journal schöbe den Marker vor, und die
        # Seitenaufrufe dieser Tage kämen nie mehr an.
        raise SystemExit("--nur-protokoll nur mit --tag oder --von/--bis")
    env = ar.s3util._ENV
    ausschluss = ar.ausschluss_aus_env()
    if not [a for a in ausschluss if a not in ap.TESTKONTEN]:
        # Kein harter Abbruch (lokale Probeläufe), aber laut: ohne Liste geht
        # Eigen-Traffic an den Drittverarbeiter. Die eingebauten `TESTKONTEN`
        # zählen hier nicht mit — sie decken nur die Abnahme ab, nicht den
        # Betreiber selbst.
        print("[posthog] WARNUNG: ANALYTICS_AUSSCHLUSS_EMAILS leer, Eigen-Traffic wird mitgesendet",
              flush=True)
    print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] PostHog-Export"
          f"{' [DRY-RUN]' if args.dry_run else ''}", flush=True)
    bericht = lauf(
        PosthogSpeicher(),
        key=(env.get("POSTHOG_PROJECT_KEY") or "").strip(),
        host=(env.get("POSTHOG_HOST") or "").strip() or HOST_STANDARD,
        basis_url=(env.get("POSTHOG_BASIS_URL") or "").strip() or BASIS_URL_STANDARD,
        ausschluss_emails=ausschluss,
        monatsbudget=ar._zahl(env.get("POSTHOG_MONATSBUDGET"), MONATSBUDGET) or MONATSBUDGET,
        tage=tage, dry_run=args.dry_run, nur_protokoll=args.nur_protokoll)
    print(f"Tage: {len(bericht['tage'])} ({', '.join(bericht['tage']) or 'keine'}) | "
          f"Ereignisse: {bericht['ereignisse']} | gesendet: {bericht['gesendet']} | "
          f"verworfen: {bericht['verworfen']} | Fehler: {len(bericht['fehler'])} | "
          f"gesund: {bericht['gesund']}", flush=True)
    for tag, meldung in bericht["fehler"]:
        print(f"  FEHLER {tag}: {meldung}", flush=True)
    if not args.dry_run and tage is None:
        deadman(bericht)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
