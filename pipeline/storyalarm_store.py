"""Ablage der Storyalarm-Funde im privaten Bucket (`FEEDBACK_GCS_BUCKET`).

Vertrag: docs/storyalarm.md, Abschnitt „Objekte“. Drei Regeln, die man dem
Code nicht ansieht:

1. **Alles liegt unter `storyalarm/`.** Der App-SA schreibt im privaten Bucket
   nur über die bedingte Bindung `storyalarm-prefix` (setup_storyalarm_iam.sh);
   ein Key anderswo wäre ein stiller 403 (`test_storyalarm_store` hält den
   Prefix fest).
2. **Reihenfolge Detail, Index, Verweise.** Stirbt ein Lauf dazwischen, liegt
   ein Fund ohne Indexeintrag (oder ohne Verweise) da; `index_heilen` trägt ihn
   im nächsten Nachtlauf nach (`storyalarm_stufe2`, je Kommune), ein Retry von
   `veroeffentliche` gleicht die Verweise ebenfalls ab. Umgekehrt (Eintrag ohne
   Detail) gäbe es eine tote Fundseite.
3. **Nichts wird gelöscht.** Das Detail ist create-only; eine neue Fassung
   schiebt die alte nach `archiv/<id>/<fassung>.json` und ersetzt sie per CAS.
   Der Index ist additiv: ein Eintrag wird ersetzt, nie entfernt.
"""
import json
import re
from datetime import datetime, timezone

from google.api_core import exceptions as gexc

import s3util
import storyalarm_fund

PREFIX = "storyalarm/"
KEY_VERWEISE = f"{PREFIX}verweise.json"
CACHE = "no-store"
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
# Felder, die der Store selbst setzt; sie zählen beim Vergleich zweier Fassungen nicht.
_META = ("fassung", "erstellt", "aktualisiert")


def key_fund(slug: str, fund_id: str) -> str:
    return f"{PREFIX}funde/{slug}/{fund_id}.json"


def key_archiv(fund_id: str, fassung: int) -> str:
    return f"{PREFIX}archiv/{fund_id}/{int(fassung)}.json"


def key_index(slug: str) -> str:
    return f"{PREFIX}index/{slug}.json"


def bucket_aus_env():
    name = s3util._ENV.get("FEEDBACK_GCS_BUCKET")
    if not name:
        raise RuntimeError("FEEDBACK_GCS_BUCKET ist nicht gesetzt; der Storyalarm gehört "
                           "in den privaten Bucket.")
    return s3util.get_bucket(name)


def _jetzt():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _pruefe_schluessel(slug, fund_id):
    if not (isinstance(slug, str) and _SLUG_RE.match(slug)):
        raise ValueError(f"ungültiger Slug {slug!r}")
    if not storyalarm_fund.ist_gueltige_fund_id(fund_id):
        raise ValueError(f"ungültige Fund-Id {fund_id!r}")


def _inhalt(fund) -> dict:
    return {k: v for k, v in fund.items() if k not in _META}


def _json(obj) -> bytes:
    return json.dumps(obj, ensure_ascii=False).encode("utf-8")


def _archiviere(s3, alt):
    """Alte Fassung create-only ablegen; liegt sie schon da, ist das recht."""
    try:
        s3util.put_bytes(s3, key_archiv(alt["id"], alt.get("fassung") or 1), _json(alt),
                         content_type="application/json; charset=utf-8",
                         cache_control=CACHE, if_generation_match=0)
    except gexc.PreconditionFailed:
        pass


def _schreibe_detail(s3, fund, jetzt) -> str:
    """'neu' | 'neue_fassung' | 'unveraendert'"""
    ergebnis = {}

    def mutator(alt):
        if alt is None:
            ergebnis["art"] = "neu"
            return {**fund, "fassung": 1, "erstellt": jetzt, "aktualisiert": jetzt}
        if _inhalt(alt) == _inhalt(fund):
            ergebnis["art"] = "unveraendert"
            return None
        _archiviere(s3, alt)
        ergebnis["art"] = "neue_fassung"
        return {**fund, "fassung": (alt.get("fassung") or 1) + 1,
                "erstellt": alt.get("erstellt") or jetzt, "aktualisiert": jetzt}

    # default None -> Generation 0 -> das erste Schreiben ist create-only.
    s3util.cas_update(s3, key_fund(fund["slug"], fund["id"]), mutator, default=None,
                      cache_control=CACHE)
    return ergebnis["art"]


def _leerer_index(slug):
    return {"v": 1, "slug": slug, "stand": None, "funde": []}


def _index_eintragen(s3, slug, eintraege, jetzt) -> bool:
    """Einträge ersetzen oder anhängen, nie entfernen. True, wenn geschrieben."""
    def mutator(alt):
        alt = alt or _leerer_index(slug)
        funde = list(alt.get("funde") or [])
        pos = {e.get("id"): i for i, e in enumerate(funde)}
        geaendert = False
        for e in eintraege:
            if e["id"] in pos:
                if funde[pos[e["id"]]] != e:
                    funde[pos[e["id"]]] = e
                    geaendert = True
            else:
                pos[e["id"]] = len(funde)
                funde.append(e)
                geaendert = True
        if not geaendert:
            return None
        return {**alt, "v": 1, "slug": slug, "stand": jetzt, "funde": funde}

    return s3util.cas_update(s3, key_index(slug), mutator, default=None,
                             cache_control=CACHE) is not None


def _alle_indexeintraege(s3) -> list:
    out = []
    for blob in s3.list_blobs(prefix=f"{PREFIX}index/"):
        idx = s3util.get_json(s3, blob.name, default=None) or {}
        out.extend(idx.get("funde") or [])
    return out


def verweise_erneuern(s3, jetzt=None) -> bool:
    """`verweise.json` aus allen Indexen ableiten; schreibt nur bei Änderung."""
    jetzt = jetzt or _jetzt()
    neu = storyalarm_fund.verweise([e for e in _alle_indexeintraege(s3) if e.get("id")])

    def mutator(alt):
        if alt and {k: alt.get(k) for k in neu} == neu:
            return None
        return {"v": 1, "stand": jetzt, **neu}

    return s3util.cas_update(s3, KEY_VERWEISE, mutator, default=None,
                             cache_control=CACHE) is not None


def veroeffentliche(s3, fund, jetzt=None) -> dict:
    """Fund-Detail, dann Index, dann Verweise. Idempotent: ein zweiter Aufruf mit
    demselben Inhalt schreibt nichts. Die Verweise werden auch bei unverändertem
    Index abgeglichen: starb ein früherer Aufruf nach dem Index-Write, heilt der
    Retry sie (`verweise_erneuern` schreibt nur bei Abweichung, per CAS)."""
    _pruefe_schluessel(fund.get("slug"), fund.get("id"))
    jetzt = jetzt or _jetzt()
    detail = _schreibe_detail(s3, fund, jetzt)
    index = _index_eintragen(s3, fund["slug"], [storyalarm_fund.index_eintrag(fund)], jetzt)
    verweise = verweise_erneuern(s3, jetzt)
    return {"detail": detail, "index": index, "verweise": verweise}


def lade_index(s3, slug) -> dict:
    if not (isinstance(slug, str) and _SLUG_RE.match(slug)):
        return _leerer_index(slug)
    return s3util.get_json(s3, key_index(slug), default=None) or _leerer_index(slug)


def lade_fund(s3, slug, fund_id):
    try:
        _pruefe_schluessel(slug, fund_id)
    except ValueError:
        return None
    return s3util.get_json(s3, key_fund(slug, fund_id), default=None)


def index_heilen(s3, slug, jetzt=None) -> int:
    """Funde, deren Indexeintrag fehlt oder veraltet ist, nachtragen, dann die
    Verweise abgleichen (auch bei vollständigem Index). Gibt die Zahl der
    nachgetragenen Einträge zurück; entfernt nie etwas."""
    jetzt = jetzt or _jetzt()
    vorhanden = {e.get("id"): e for e in lade_index(s3, slug).get("funde") or []}
    fehlend = []
    for blob in s3.list_blobs(prefix=f"{PREFIX}funde/{slug}/"):
        fund = s3util.get_json(s3, blob.name, default=None)
        if not fund or not storyalarm_fund.ist_gueltige_fund_id(fund.get("id")):
            continue
        eintrag = storyalarm_fund.index_eintrag(fund)
        if vorhanden.get(eintrag["id"]) != eintrag:
            fehlend.append(eintrag)
    if fehlend:
        _index_eintragen(s3, slug, fehlend, jetzt)
    verweise_erneuern(s3, jetzt)
    return len(fehlend)
