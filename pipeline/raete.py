"""Die Räte für die Mandatsträger-Seite: `data/raete.json`.

Je Volksvertretung (Gremien mit `art == "Rat"`: Rat, Kreistag,
Gemeindevertretung, Stadtverordnetenversammlung, Samtgemeinderat …, s.
`scrape_stammdaten.classify_art`) die laufende Besetzung mit Sitzen,
Spitzenämtern und Fraktionsblöcken, und nach einer Wahl der künftige Rat
daneben. Geschrieben vom wöchentlichen Personen-Job (`build_personen_all.run`)
nach dem Personen-Index, gebaut aus der noch offenen DB.

Schema: `{"v":1, "stand": ISO, "raete": {<gremium_id>: Rat}}`. Die
`gremium_id` trägt den Slug schon („melle:1", `store.make_id`), sie ist
derselbe Schlüssel wie `id` in `gremien.json`.

Vier Regeln, die man dem Code sonst nicht ansieht:
1. **Laufend und künftig heißen hier, was sie überall heißen**
   (`store.sql_laufend`/`sql_kuenftig`): ein angekündigtes Ende läuft, ein
   Beginn in der Zukunft ist der neue Rat (`kuenftig`), nicht der heutige.
2. **Der Fraktionsschlüssel ist derselbe wie im Personen-Index**
   (`fraktion_norm.schluessel`): „CDU" und „CDU-Fraktion" sind ein Block.
   Mitglieder ohne Angabe stehen in keinem Block; ihre Zahl ist
   `sitze` minus die Summe der Blöcke.
3. **Die Spitzenämter einer Gemeinde stehen an IHREM Rat.** Ein Amtsportal
   führt bis zu 27 Gemeindevertretungen; ein Bürgermeister zählt bei der
   Gemeinde, in deren Gremium er das Amt trägt, und nur, wenn `aemter.py` es
   im Profil führt (dort sind Verbands- und Bürgermeisterrunden schon heraus).
   Ämter im Ortsrat (Ortsbürgermeister, Ortsratsvorsitz) gehören nicht dazu.
4. **Ein Rat ohne laufende und ohne künftige Mitglieder fehlt** (eine Hülse
   wie ein „Kreistag" auf dem Portal eines Amts). Die
   Ansicht sagt dann nichts, statt einen leeren Rat zu zeigen.
"""
from collections import Counter
from datetime import date, datetime, timezone

import abdeckung
import aemter
import fraktion_norm
import person_merge
import s3gremien
import s3util
import store

RAETE_KEY = "data/raete.json"
SPITZE_BIS_RANG = aemter.RANG_RATSVORSITZ


def baue(conn, slugs, profile, stichtag: str = None) -> dict:
    """{gremium_id: Rat} der übergebenen Slugs aus einer offenen DB.

    `profile` sind die Profile dieses Laufs (Name, Ämter, Mitgliedschaften);
    `personen.canonical_id` muss schon gespeichert sein (`save_canonical_ids`)."""
    stichtag = stichtag or date.today().isoformat()
    slugs = list(slugs or [])
    if not slugs:
        return {}
    je_id = {p["canonical_id"]: p for p in profile or []}
    marken = ",".join("?" * len(slugs))
    gremien = conn.execute(
        f"SELECT id, slug, stadt, name, art, kommune FROM gremien "
        f"WHERE art = 'Rat' AND slug IN ({marken}) ORDER BY slug, name, id", slugs).fetchall()
    out = {}
    for g in gremien:
        laufend = _zeilen(conn, g["id"], store.sql_laufend("m"), stichtag)
        kuenftig = _zeilen(conn, g["id"], store.sql_kuenftig("m"), stichtag)
        mitglieder = _mitglieder(laufend, g["art"], je_id)
        kommende = _mitglieder(kuenftig, g["art"], je_id)
        if not mitglieder and not kommende:
            continue
        out[g["id"]] = {
            "slug": g["slug"], "stadt": g["stadt"], "kommune": g["kommune"] or None,
            "gremium_id": g["id"], "name": g["name"], "sitze": len(mitglieder),
            "vorsitz": _vorsitz(laufend, g["art"], je_id),
            "spitze": _spitze(g, profile),
            "fraktionen": _fraktionen(mitglieder),
            "mitglieder": mitglieder,
            "kuenftig": ({"ab": min(r["von"] for r in kuenftig),
                          "mitglieder": kommende, "fraktionen": _fraktionen(kommende)}
                         if kommende else None),
        }
    return out


def fortschreiben(alt, neu: dict, slugs, stand: str) -> dict:
    """Neuer Stand: die Räte der gescrapten `slugs` ersetzen ihre alten (auch
    ein verschwundener Rat fällt), alle übrigen Slugs bleiben, wie sie sind."""
    if alt is None:
        alt = {"v": 1, "raete": {}}
    if not isinstance(alt, dict) or not isinstance(alt.get("raete"), dict):
        raise ValueError(f"{RAETE_KEY} ist kein Räte-Stand, wird nicht überschrieben")
    gescrapt = set(slugs or ())
    raete = {k: v for k, v in alt["raete"].items() if (v or {}).get("slug") not in gescrapt}
    raete.update(neu or {})
    return {"v": 1, "stand": stand, "raete": dict(sorted(raete.items()))}


def schreibe(s3, neu: dict, slugs, stand: str = None) -> dict:
    stand = stand or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc = _cas(s3, lambda alt: fortschreiben(alt, neu, slugs, stand))
    print(f"[raete] {len(neu)} Räte aus {len(set(slugs or ()))} Kommunen, "
          f"{len((doc or {}).get('raete') or {})} gesamt -> {RAETE_KEY}", flush=True)
    return doc


def schreibe_lokal(out: str, neu: dict) -> str:
    """Für `build_personen_all.py --local`: der Stand dieses Laufs als Datei."""
    import json
    import os
    os.makedirs(out, exist_ok=True)
    pfad = os.path.join(out, "raete.json")
    with open(pfad, "w", encoding="utf-8") as f:
        json.dump(fortschreiben(None, neu, (), datetime.now(timezone.utc)
                                .strftime("%Y-%m-%dT%H:%M:%SZ")), f, ensure_ascii=False)
    return pfad


def _cas(s3, mutator):
    return s3util.cas_update(s3, RAETE_KEY, mutator, default=None,
                             cache_control="public, max-age=300")


def _zeilen(conn, gremium_id, bedingung, stichtag):
    return [dict(r) for r in conn.execute(f"""
        SELECT p.canonical_id AS person_ref, p.name AS name, p.fraktion AS fraktion,
               p.gender AS gender, p.partei AS partei, m.rolle AS rolle, m.von AS von
        FROM mitgliedschaften m JOIN personen p ON p.id = m.person_id
        WHERE m.gremium_id = ? AND {bedingung}
        ORDER BY p.nachname, p.name, m.rolle
    """, (gremium_id, stichtag))]


def _name(r, je_id):
    p = je_id.get(r["person_ref"])
    return p["name"] if p else person_merge.display_name(r["name"])


def _mitglieder(rows, art, je_id) -> list:
    """Eine Zeile je Person, Rollen zusammengefasst (wie `gremien.json`)."""
    nach_person = {}
    for r in rows:
        if person_merge.ist_platzhalter(r["name"]):
            continue
        key = r["person_ref"] or (r["name"], r["fraktion"])
        z = nach_person.get(key)
        if z is None:
            z = nach_person[key] = {
                "person_ref": r["person_ref"], "name": _name(r, je_id),
                "fraktion": r["fraktion"], "fraktion_key": fraktion_norm.schluessel(r["fraktion"]),
                "rollen": [], "amt": None, "_rang": None, "_mandat": False}
            partei = fraktion_norm.parteien_in(r["partei"])
            if len(partei) == 1:
                z["partei"] = partei[0]
            elif person_merge.normalisiere_partei(r["partei"]) == "parteilos":
                # Eine Angabe, keine Lücke: wird nie einer Partei zugeschlagen.
                z["partei"] = "parteilos"
        # Verwaltung, Gäste, Protokoll, Amtsdirektor sind keine Sitze:
        # dieselbe Regel wie der Abdeckungs-Wächter.
        z["_mandat"] = z["_mandat"] or abdeckung._mit_mandat(r["rolle"])
        if r["rolle"] and r["rolle"] not in z["rollen"]:
            z["rollen"].append(r["rolle"])
        a = aemter.amt(r["rolle"], art, r["gender"])
        if a and (z["_rang"] is None or a["rang"] < z["_rang"]):
            z["amt"], z["_rang"] = a["amt"], a["rang"]
    out = [{k: v for k, v in z.items() if not k.startswith("_")}
           for z in nach_person.values() if z["_mandat"]]
    _parteien_erschliessen(out)
    return sorted(out, key=lambda m: (m["fraktion_key"] or "￿", m["name"]))


def _parteien_erschliessen(mitglieder) -> None:
    """Die Partei der Gruppenmitglieder ohne Herkunft im RIS, wo sie feststeht.

    Eine Gruppe besteht aus den Parteien ihres Namens. Tragen alle Mitglieder
    mit Herkunft Parteien daraus, fehlt genau eine der genannten und ist genau
    EIN Mitglied ohne Angabe, muss es zu ihr gehören (etwa 14 x Grüne,
    einmal ohne Angabe in einer „Gruppe Grüne/Volt"). Bei zweien ohne Angabe
    kann einer zur bekannten Partei gehören, die Sitzzahl wäre geraten. Passt
    die Gruppe nicht zu ihrem Namen oder bleiben zwei Parteien offen, bleibt
    die Angabe leer, statt geraten zu werden;
    ebenso, wenn der Name eine Wählerliste nennt („GRÜNE/FDP/CDW-Gruppe") oder
    ein Mitglied ausdrücklich parteilos ist."""
    je_block = {}
    for m in mitglieder:
        if m["fraktion_key"]:
            je_block.setdefault(m["fraktion_key"], []).append(m)
    for key, block in je_block.items():
        genannt = fraktion_norm.parteien_in(key)
        bekannt = {m["partei"] for m in block if m.get("partei")}
        offen = set(genannt) - bekannt
        ohne = [m for m in block if not m.get("partei")]
        if (len(genannt) < 2 or not fraktion_norm.nur_parteien(key) or not bekannt
                or not bekannt <= set(genannt) or len(offen) != 1 or len(ohne) != 1):
            continue
        ohne[0]["partei"], ohne[0]["partei_erschlossen"] = next(iter(offen)), True


def _fraktionen(mitglieder) -> list:
    n = Counter(m["fraktion_key"] for m in mitglieder if m["fraktion_key"])
    return [{"key": k, "label": k, "sitze": c, "parteien": fraktion_norm.parteien_in(k)}
            for k, c in sorted(n.items(), key=lambda kv: (-kv[1], kv[0]))]


def _vorsitz(rows, art, je_id):
    for r in rows:
        if s3gremien._is_vorsitz(r["rolle"], art) and not person_merge.ist_platzhalter(r["name"]):
            return {"person_ref": r["person_ref"], "name": _name(r, je_id)}
    return None


def _spitze(g, profile) -> list:
    """Ämter bis zum Ratsvorsitz, die zu DIESEM Rat gehören (Regel 3 oben)."""
    out = {}
    for p in profile or []:
        im_profil = {e["amt"] for e in p.get("aemter") or []
                     if e.get("slug") == g["slug"] and e["rang"] <= SPITZE_BIS_RANG}
        if not im_profil:
            continue
        for m in p.get("mitgliedschaften") or []:
            if not m.get("aktuell") or m.get("slug") != g["slug"]:
                continue
            if m.get("gremium_art") == "Ortsrat":
                continue
            if g["kommune"] and m.get("kommune") != g["kommune"]:
                continue
            for teil in aemter.rollen(m.get("rolle")):
                a = aemter.amt(teil.strip(), m.get("gremium_art"), p.get("gender"))
                if not a or a["amt"] not in im_profil:
                    continue
                key = (p["canonical_id"], a["amt"])
                if key not in out or a["rang"] < out[key]["rang"]:
                    out[key] = {"amt": a["amt"], "rang": a["rang"],
                                "person_ref": p["canonical_id"], "name": p["name"],
                                "fraktion": m.get("fraktion")}
    return sorted(out.values(), key=lambda s: (s["rang"], s["name"], s["amt"]))
