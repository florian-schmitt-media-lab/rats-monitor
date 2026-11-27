"""Der letzte gute Stammdaten-Stand je Kommune (seit 2026-09-28).

**Warum es das gibt.** Der wöchentliche Personen-Lauf (`build_personen_all`)
baut Profile, `personen-index.json` und Registry als Voll-Rebuild aus einer
frischen DB. Fällt eine Kommune aus, fielen ihre Personen aus dem Live-Index
(Vorfall 2026-07-09); deshalb schrieb der Lauf bei jedem Ausfall gar nichts,
und seit ein Portal jede Anfrage sperrte, schrieb er gar nicht mehr.

Jetzt legt jeder gesunde Lauf je gescrapter Kommune ihre DB-Zeilen hier ab, und
ein späterer Lauf, in dem sie ausfällt, lädt sie vor dem Profilbau zurück.
Rehydriert wird auf DB-Ebene, weil nur dort Merge, Registry, Ämter und
`gremien.json` von selbst zusammenpassen; ein Nachmischen alter Profile
bräche bei Personen, die in mehreren Kommunen sitzen.

Rehydrierte Zeilen tragen ihr altes `last_seen`: das Journal
(`mitgliedschafts_historie.lauf_snapshot` filtert `last_seen >= run_ts`), die
Besetzung und `gremien.json` (beide nur für gescrapte Kommunen) sehen sie nicht.
"""
import json
import os
from datetime import date

import s3util

KEY_PREFIX = "data/stammdaten-stand"
SCHEMA_VERSION = 1

#: Wie alt ein Schnappschuss werden darf, bevor der Lauf lieber gar nicht
#: schreibt. Acht Wochenläufe; eine Kommune, die so lange ausfällt, braucht eine
#: Entscheidung (`PERSONEN_OHNE`), keinen immer älteren Stand.
MAX_TAGE = int(os.environ.get("PERSONEN_STAND_MAX_TAGE", "56"))

_TABELLEN = ("gremien", "personen", "mitgliedschaften")
# `raw_json` kann mehr enthalten als die öffentlichen Profile und liest niemand;
# `id` der Mitgliedschaften ist AUTOINCREMENT, eindeutig ist (Person, Gremium, Rolle).
_OHNE = {"personen": {"raw_json"}, "mitgliedschaften": {"id"}, "gremien": set()}


def _key(slug: str) -> str:
    return f"{KEY_PREFIX}/{slug}.json"


def _spalten(conn, tabelle: str) -> list:
    return [r[1] for r in conn.execute(f"PRAGMA table_info({tabelle})")]


def exportiere(conn, slug: str, run_ts: str) -> dict:
    """Die Zeilen, die DIESER Lauf für die Kommune gesehen hat.

    Personen und Mitgliedschaften nur mit `last_seen >= run_ts`: lokal liegt
    die DB persistent und hält Zeilen aus früheren Läufen (derselbe Grund wie
    in `lauf_snapshot`). Gremien tragen kein `last_seen` und kommen ganz mit."""
    doc = {"v": SCHEMA_VERSION, "slug": slug, "run_ts": run_ts}
    for tabelle in _TABELLEN:
        spalten = [c for c in _spalten(conn, tabelle) if c not in _OHNE[tabelle]]
        where, args = "slug=?", [slug]
        if tabelle != "gremien":
            where += " AND last_seen IS NOT NULL AND last_seen >= ?"
            args.append(run_ts)
        rows = conn.execute(f"SELECT {', '.join(spalten)} FROM {tabelle} WHERE {where}", args)
        doc[tabelle] = [dict(zip(spalten, r)) for r in rows]
    return doc


def rehydriere(conn, doc: dict) -> int:
    """Ersetzt die Zeilen der Kommune durch den Schnappschuss; Zahl der Zeilen.

    Ersetzen, nicht ergänzen: ein abgebrochener Scrape hinterlässt Gremien und
    Personen ohne Mitgliedschaften, die sich sonst mit dem alten Stand mischten.
    Spalten per Schnitt mit dem heutigen Schema, damit ein Schnappschuss aus
    einem älteren oder neueren Stand lädt."""
    slug = doc["slug"]
    n = 0
    for tabelle in reversed(_TABELLEN):
        conn.execute(f"DELETE FROM {tabelle} WHERE slug=?", (slug,))
    for tabelle in _TABELLEN:
        vorhanden = set(_spalten(conn, tabelle)) - _OHNE[tabelle]
        for zeile in doc.get(tabelle) or []:
            werte = {k: v for k, v in zeile.items() if k in vorhanden}
            spalten = ", ".join(werte)
            platz = ", ".join(f":{k}" for k in werte)
            conn.execute(f"INSERT OR REPLACE INTO {tabelle} ({spalten}) VALUES ({platz})", werte)
            n += 1
    conn.commit()
    return n


def ist_frisch(doc, run_ts: str, max_tage: int = None) -> bool:
    """Ist der Schnappschuss jung genug, um ihn noch zu zeigen?"""
    max_tage = MAX_TAGE if max_tage is None else max_tage
    stand = (doc or {}).get("run_ts")
    if not stand:
        return False
    return (date.fromisoformat(run_ts) - date.fromisoformat(stand)).days <= max_tage


def hat_bestand(gremien_json, slug: str) -> bool:
    """Steht die Kommune im Live-`gremien.json`? Das ist per Slug geschlüsselt
    und damit sicherer als ein Namensabgleich über `personen-index.json`."""
    return bool((gremien_json or {}).get(slug))


def lade(s3, slug: str):
    return s3util.get_json(s3, _key(slug), default=None)


def schreibe(s3, doc: dict) -> None:
    body = json.dumps(doc, ensure_ascii=False, sort_keys=True).encode("utf-8")
    s3util.put_bytes(s3, _key(doc["slug"]), body,
                     content_type="application/json; charset=utf-8", cache_control="no-store")
