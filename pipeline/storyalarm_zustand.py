"""Journal der Stufe 1 des Storyalarms (docs/storyalarm.md).

`storyalarm/zustand/<slug>.json` im privaten Bucket (`FEEDBACK_GCS_BUCKET`):

    {v: 1, slug, stand, kandidaten: {kandidat_id: Kandidat}, abstimmungen: [Abstimmung]}

Schema des Plans ohne `funde` (die liegen bei Stufe 2 unter `storyalarm/funde/`)
und ohne die Reihen (Kostenreihe, Aufsichtsreihe, Aufträge), die Stufe 1 in v1
nicht baut.

Regeln (Muster `mitgliedschafts_historie`):
- **Additiv, nie löschend.** Ein Kandidat bleibt stehen, auch wenn ihn ein
  späterer Lauf nicht mehr sieht; verworfen wird über `status`, nicht durch
  Entfernen.
- **Status läuft nur vorwärts** (offen → in_recherche → fund | verworfen).
  Stufe 1 legt nur `offen` an; ein Wiederholungslauf setzt einen von Stufe 2
  weitergeschobenen Kandidaten nie zurück.
- **Dedup je (Signal, vorlage_id)** auch über Läufe: das Protokoll kommt Wochen
  nach der Vorlage und darf denselben Vorgang nicht ein zweites Mal melden.
- **Idempotent.** Dieselben Kandidaten zweimal gemergt ändern nichts; deshalb
  schreibt `merge_nach_gcs` ohne Änderung gar nicht.

`storyalarm/gescannt/<slug>.json` = `{v, docids: {docid: zeichenzahl}, belege:
{vorlage_id: beleg_hash}}`, der Inkrement-Schlüssel (Muster
`protokoll-index.gescannt`), ebenfalls nur additiv.
"""
import copy

import s3util

SCHEMA_VERSION = 1
PREFIX = "storyalarm/"
STATUS_RANG = {"offen": 0, "in_recherche": 1, "fund": 2, "verworfen": 2}


def zustand_key(slug):
    return f"{PREFIX}zustand/{slug}.json"


def gescannt_key(slug):
    return f"{PREFIX}gescannt/{slug}.json"


def leer(slug):
    return {"v": SCHEMA_VERSION, "slug": slug, "stand": None, "kandidaten": {}, "abstimmungen": []}


def gescannt_leer():
    return {"v": SCHEMA_VERSION, "docids": {}, "belege": {}}


def _vorwaerts(alt, neu):
    return neu if STATUS_RANG.get(neu, 0) > STATUS_RANG.get(alt, 0) else alt


def merge(alt, neue_kandidaten, run_ts, abstimmungen=()):
    """Reiner Mutator: neuer Journalstand aus altem Stand und neuen Beobachtungen.

    Gibt einen neuen Stand zurück; `stand` wandert nur, wenn sich inhaltlich etwas
    geändert hat (sonst wäre jeder Lauf ein Schreibvorgang)."""
    j = copy.deepcopy(alt) if alt else None
    if not j or j.get("v") != SCHEMA_VERSION:
        j = {**leer((alt or {}).get("slug")), **(j or {})}
        j.setdefault("kandidaten", {})
        j.setdefault("abstimmungen", [])
    geaendert = False
    belegt = {(k["signal"], k["vorlage_id"]) for k in j["kandidaten"].values() if k.get("vorlage_id")}
    for k in neue_kandidaten:
        if not j.get("slug"):
            j["slug"] = k.get("slug")
        bestehend = j["kandidaten"].get(k["id"])
        if bestehend is None:
            if k.get("vorlage_id") and (k["signal"], k["vorlage_id"]) in belegt:
                continue
            j["kandidaten"][k["id"]] = copy.deepcopy(k)
            belegt.add((k["signal"], k.get("vorlage_id")))
            geaendert = True
            continue
        status = _vorwaerts(bestehend.get("status"), k.get("status"))
        if status != bestehend.get("status"):
            bestehend["status"] = status
            geaendert = True
        if _details_nachziehen(bestehend, k):
            geaendert = True
    vorhanden = {(a.get("vorlage_id"), a.get("beleg_hash")) for a in j["abstimmungen"]}
    for a in abstimmungen or ():
        schluessel = (a.get("vorlage_id"), a.get("beleg_hash"))
        if schluessel in vorhanden:
            continue
        j["abstimmungen"].append(copy.deepcopy(a))
        vorhanden.add(schluessel)
        geaendert = True
    if geaendert:
        j["stand"] = run_ts
    return j


def _details_nachziehen(bestehend, neu):
    """Ein wachsender Kandidat (dritte Absetzung, weiteres Familienmitglied) zieht
    seine Angaben nach, additiv: Listen werden vereinigt, Werte überschrieben,
    kein Schlüssel entfernt. Ein jüngeres Ereignisdatum bringt seine Fundstelle mit.
    Gibt zurück, ob sich etwas geändert hat."""
    geaendert = False
    details = bestehend.setdefault("details", {})
    for key, wert in (neu.get("details") or {}).items():
        alt = details.get(key)
        if isinstance(alt, list) and isinstance(wert, list):
            wert = alt + [w for w in wert if w not in alt]
        if alt != wert:
            details[key] = copy.deepcopy(wert)
            geaendert = True
    if (neu.get("datum") or "") > (bestehend.get("datum") or ""):
        for feld in ("datum", "fundstelle", "ausloeser"):
            if neu.get(feld) != bestehend.get(feld):
                bestehend[feld] = neu.get(feld)
                geaendert = True
    return geaendert


def merge_gescannt(alt, docids=None, belege=None, lauf=None):
    """Additiver Merge des Inkrement-Schlüssels. Ein Beleg-Hash wird ersetzt (der
    Eintrag ist nur „zuletzt gesehen“), ein Docid nie entfernt."""
    g = copy.deepcopy(alt) if alt else gescannt_leer()
    g.setdefault("docids", {})
    g.setdefault("belege", {})
    g["v"] = SCHEMA_VERSION
    g["docids"].update(docids or {})
    g["belege"].update(belege or {})
    if lauf:
        g["lauf"] = lauf        # Zeitpunkt des letzten Laufs, Basis für das Leer-Signal
    return g


# --- GCS (privater Bucket) ---------------------------------------------------

def lade(bucket, slug):
    return s3util.get_json(bucket, zustand_key(slug), default=None) or leer(slug)


def lade_gescannt(bucket, slug):
    return s3util.get_json(bucket, gescannt_key(slug), default=None) or gescannt_leer()


def merge_nach_gcs(bucket, slug, neue_kandidaten, run_ts, abstimmungen=(), schlaf=None):
    """Journal per CAS fortschreiben. Ohne inhaltliche Änderung kein Write."""
    def mutator(alt):
        basis = alt or leer(slug)
        neu = merge(basis, neue_kandidaten, run_ts, abstimmungen)
        return None if neu == basis else neu
    return s3util.cas_update(bucket, zustand_key(slug), mutator, default=None,
                             cache_control="no-store", schlaf=schlaf)


def gescannt_nach_gcs(bucket, slug, docids=None, belege=None, lauf=None, schlaf=None):
    def mutator(alt):
        basis = alt or gescannt_leer()
        neu = merge_gescannt(basis, docids, belege, lauf)
        return None if neu == basis else neu
    return s3util.cas_update(bucket, gescannt_key(slug), mutator, default=None,
                             cache_control="no-store", schlaf=schlaf)
