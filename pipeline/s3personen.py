"""Aggregierter Personen-Index fuer die Web-App (Phase 1).

Baut aus den Stammdaten-Tabellen (personen, mitgliedschaften, gremien) kanonische
Personenprofile: fuehrt RIS-Identitaeten ueber Kommunen hinweg transparent zusammen
(person_merge), reichert Mitgliedschaften/Quellen/Soft-Hinweise an und liefert:

  build_from_db(conn) -> {
    "registry": {person_id -> canonical_id},   # persistent, stabile IDs
    "profiles": [ <Profil je kanonischer Person> ],
    "index":    [ {canonical_id, name, fraktionen, kommunen, hat_foto, foto} ],
  }

GCS-Layout (geschrieben von build_personen_index.py):
  data/personen/<canonical_id>.json   (ein Profil je Datei, on-demand geladen)
  data/personen-index.json            (schlanker Index fuer Suche/Verlinkung)
  data/person_registry.json           (persistente Merge-Registry)

Anreicherung (Fotos, OParl-Historie mit von/bis, Autorschaft) ist Phase 2 und hier
bewusst leer (foto=None, eingebracht=[], behandelt=[]).
"""
from collections import defaultdict
from datetime import date

import aemter
import fraktion_norm
import person_merge
import s3util
import store
import summary_prompt

# Anzeigename (Anrede/Titel weg, Schreibweise erhalten) — eine Quelle in person_merge.
_display_name = person_merge.display_name

# Anreicherungs-Felder, die aus den Personen-Detailseiten stammen (Phase 2). email
# und oparl_id sind zugleich starke Merge-Signale (person_merge liest sie).
_ENRICH_COLS = ("partei", "vorname", "titel", "gender", "status", "foto_url", "foto_key",
                "email", "telefon", "mobil", "anschrift", "geburtsdatum", "beruf",
                "oparl_id")

# Deckel fuer die abgeleiteten Vorlagen-Sektionen: fuer ein Rats-Mitglied explodiert
# "behandelt" (der Rat beruehrt fast jede Vorlage). Kompakt = die letzten N (Plan
# §4.2), damit das pro-Person-JSON auch im 12-Jahres-Archiv klein bleibt.
BEHANDELT_CAP = 50
EINGEBRACHT_CAP = 100


def load_persons(conn) -> list:
    """RIS-Personen aus der DB — ohne unbesetzte Sitze und Rollenplatzhalter.

    Gefiltert wird HIER und nicht erst im Frontend, damit "N.N." und
    "Elternvertreter/innen" aus Liste, Suche UND Zaehler fallen (und gar keine
    canonical_id bekommen). Die Stammdaten-Tabelle behaelt sie: sie stehen so im
    RIS und gehoeren in die Gremien-Besetzung."""
    cols = ("id, slug, stadt, quelle, source_id, name, nachname, fraktion, detail_url, "
            + ", ".join(_ENRICH_COLS))
    # `gebiet` und `nur_verband` braucht der Merge über Portale (person_merge,
    # Regel 2c): ein Portal, das die Person nur als Verbandsvertreterin führt,
    # zeigt auf ihr Mandat anderswo im selben Gebiet.
    nur_verband = {r[0] for r in conn.execute(
        "SELECT m.person_id FROM mitgliedschaften m JOIN gremien g ON g.id = m.gremium_id "
        "GROUP BY m.person_id HAVING MIN(g.name LIKE '%verband%') = 1")}
    return [{**dict(r), "gebiet": summary_prompt.GEBIETE.get(r["slug"]),
             "nur_verband": r["id"] in nur_verband}
            for r in conn.execute(f"SELECT {cols} FROM personen")
            if not person_merge.ist_platzhalter(r["name"])]


def _parteien(members: list, fraktionen: list) -> list:
    """Parteien, die die Fraktionsangabe NICHT schon nennt.

    Ein Chip "CDU" neben "CDU-Fraktion" waere Rauschen; gemeint ist der Fall
    "fraktionslos" + Partei: die Fraktionsangabe stimmt, verschweigt aber die
    Partei, fuer die die Person im Rat sitzt."""
    bekannt = " ".join(fraktionen).casefold()
    return sorted({p for m in members if (p := (m.get("partei") or "").strip())
                   if p.casefold() not in bekannt})


def _fraktionen(members: list) -> list:
    """Fraktionen der Person — je Fraktion EINE Schreibweise.

    Die RIS setzen Leerzeichen um Trennzeichen beliebig ("Bündnis 90 / Die
    Grünen" vs. "Bündnis 90/ Die Grünen"). Seit `person_merge._norm_frak` das
    beim Vergleich ignoriert, landen beide Schreibweisen in derselben Person —
    ohne diese Dedupe stuenden dort zwei Chips, die dasselbe sagen. Angezeigt
    wird die alphabetisch erste ORIGINAL-Schreibweise; hier entsteht kein
    erfundener Fraktionsname."""
    best = {}
    for f in sorted({m["fraktion"] for m in members if m.get("fraktion")}):
        best.setdefault(person_merge._norm_frak(f), f)
    return sorted(best.values())


def _first_grad(members: list):
    """Akademischer Grad aus dem ROHNAMEN, falls keine Quelle ihn strukturiert
    fuehrt. Rueckfall fuer die RIS ohne eigenes Titel-Feld."""
    for m in members:
        grad = person_merge.grad_aus_name(m.get("name") or "")
        if grad:
            return grad
    return None


def _first(members: list, key: str):
    """Erster nicht-leerer Wert eines Feldes ueber die gemergten RIS-Identitaeten.

    Eine kanonische Person kombiniert Quellen: OParl liefert gender/oparl_id,
    die SOMACOS-HTML-Seite Foto/Kontakt -> pro Feld die erste Quelle, die es hat."""
    for m in members:
        v = m.get(key)
        if v:
            return v
    return None


def _load_memberships(conn) -> dict:
    """person_id -> Liste von Mitgliedschaften (angereichert um Gremiumsname).

    `kommune` ist die Mitgliedsgemeinde des GREMIUMS, nicht der Person: ein
    Amtsportal traegt die Gremien mehrerer Gemeinden, `personen.stadt` kennt
    aber nur den Portalnamen. Ueber diesen Weg bekommt die Person ihre
    Gemeinde (s. `_gemeinden`).

    `aktuell` folgt `store.laufend_am`, derselben Regel wie `gremien.json`: ein
    `bis` in der Zukunft ist ein angekündigtes Ende, kein eingetretenes. Hier
    stand früher `bis IS NULL`, und damit galten nach der Kommunalwahl alle
    Mandate eines Rates, dessen RIS das Ende der Wahlperiode vorab eintrug, im
    Dossier als beendet.
    """
    heute = date.today().isoformat()
    out = {}
    for r in conn.execute("""
        SELECT m.person_id AS person_id, m.gremium_id AS gremium_id, m.rolle AS rolle,
               m.von AS von, m.bis AS bis, m.wahlperiode AS wahlperiode,
               m.stimmrecht AS stimmrecht,
               g.name AS gremium_name, g.art AS gremium_art,
               g.slug AS slug, g.stadt AS stadt, g.kommune AS kommune
        FROM mitgliedschaften m
        JOIN gremien g ON g.id = m.gremium_id
        ORDER BY (CASE WHEN m.bis IS NULL THEN 0 ELSE 1 END), g.stadt, g.name, m.rolle
    """):
        out.setdefault(r["person_id"], []).append({
            "slug": r["slug"], "stadt": r["stadt"], "kommune": r["kommune"],
            "gremium_id": r["gremium_id"], "gremium_name": r["gremium_name"],
            "gremium_art": r["gremium_art"], "rolle": r["rolle"],
            "fraktion": None,  # wird unten je Mitglied gesetzt
            "von": r["von"], "bis": r["bis"], "wahlperiode": r["wahlperiode"],
            "stimmrecht": (None if r["stimmrecht"] is None else bool(r["stimmrecht"])),
            "aktuell": store.laufend_am(r["bis"], heute, von=r["von"]),
            # Gewählt, noch nicht im Amt. Additiv und nur gesetzt, wenn wahr:
            # ein Alt-Profil ohne das Feld liest sich wie bisher.
            **({"kuenftig": True} if store.kuenftig_am(r["von"], heute, bis=r["bis"]) else {}),
        })
    return out


def _quelle(p: dict) -> dict:
    return {"slug": p["slug"], "stadt": p["stadt"], "quelle": p["quelle"],
            "source_id": p["source_id"], "detail_url": p.get("detail_url")}


def _norm_grem(name: str) -> str:
    """Normalisierter Gremiumsname (analog frontend normalizeGremiumName)."""
    return " ".join((name or "").lower().split())


def _date_in_membership(datum, von, bis) -> bool:
    """Liegt das Vorlagen-Datum im Mitgliedschaftszeitraum? Unbekanntes Datum
    (None) wird mitgenommen (nicht ausgeschlossen)."""
    if not datum:
        return True
    if von and datum < von:
        return False
    if bis and datum > bis:
        return False
    return True


def _load_urheber(conn):
    """Vorlage-Urheber -> (by_gremium_id, by_person_id). Werte sind Roh-Vorlagen-
    infos (PersonUrheberVorlage ohne urheber_typ/basis)."""
    by_org, by_person = defaultdict(list), defaultdict(list)
    for r in conn.execute("""
        SELECT u.organization_id AS org, u.person_id AS pid, u.slug AS uslug,
               v.id AS vid, v.betreff AS titel, v.vorlagenart AS typ,
               v.freigabedatum AS datum, v.stadt AS stadt, v.slug AS vslug
        FROM vorlage_urheber u JOIN vorlagen v ON v.id = u.vorlage_id
    """):
        info = {"vorlage_id": r["vid"], "titel": r["titel"], "datum": r["datum"],
                "typ": r["typ"], "slug": r["vslug"], "stadt": r["stadt"]}
        if r["org"]:
            by_org[f'{r["uslug"]}:{r["org"]}'].append(info)
        if r["pid"]:
            by_person[r["pid"]].append(info)
    return by_org, by_person


def _load_behandelt(conn):
    """Normalisierter Gremiumsname -> [PersonBehandelteVorlage ohne rolle_im_gremium].

    Basis der abgeleiteten Sektion 'in meinen Gremien behandelt': eine Vorlage lief
    ueber ihre Beratungsfolge durch ein Gremium, in dem die Person saß."""
    out = defaultdict(list)
    for r in conn.execute("""
        SELECT b.gremium AS gremium, b.sitzungsdatum AS datum,
               v.id AS vid, v.betreff AS titel, v.slug AS slug
        FROM beratungen b JOIN vorlagen v ON v.id = b.vorlage_id
        WHERE b.gremium IS NOT NULL
    """):
        out[_norm_grem(r["gremium"])].append(
            {"vorlage_id": r["vid"], "titel": r["titel"], "datum": r["datum"],
             "slug": r["slug"], "gremium_name": r["gremium"]})
    return out


def _build_eingebracht(members, mits, by_org, by_person):
    out, seen = [], set()
    for m in members:                                   # Personen-Ebene (Titel-Parsing)
        for info in by_person.get(m["id"], []):
            if info["vorlage_id"] not in seen:
                seen.add(info["vorlage_id"])
                out.append({**info, "urheber_typ": "person", "basis": "titel"})
    for mit in mits:                                    # Fraktions-Ebene (zeitlich passend)
        for info in by_org.get(mit["gremium_id"], []):
            if info["vorlage_id"] in seen:
                continue
            if _date_in_membership(info["datum"], mit.get("von"), mit.get("bis")):
                seen.add(info["vorlage_id"])
                out.append({**info, "urheber_typ": "fraktion", "basis": "underDirectionOf"})
    out.sort(key=lambda x: (x["datum"] or "", x["vorlage_id"]), reverse=True)
    return out[:EINGEBRACHT_CAP]


def _build_behandelt(mits, behandelt_idx):
    out, seen = [], set()
    for mit in mits:
        for info in behandelt_idx.get(_norm_grem(mit["gremium_name"]), []):
            if info["vorlage_id"] not in seen:
                seen.add(info["vorlage_id"])
                out.append({**info, "rolle_im_gremium": mit.get("rolle")})
    out.sort(key=lambda x: (x["datum"] or "", x["vorlage_id"]), reverse=True)
    return out[:BEHANDELT_CAP]


def _ist_amtierend(mits: list) -> bool:
    """Sitzt die Person heute noch irgendwo? (Feld `aktuell` im Index.)

    Die Regel ist bewusst NICHT "hat eine laufende Mitgliedschaft", sondern
    "keine Quelle belegt das Gegenteil": Die Stammdaten-Tabelle loescht beendete
    Mitgliedschaften nicht, sie datiert sie ab — nur so wird ein Ausscheiden
    ueberhaupt sichtbar. Eine Person GANZ OHNE erfasste Mitgliedschaft ist
    dagegen eine Luecke der Quelle (manches RIS fuehrt solche Personen),
    kein Ausscheiden; als "ehemalig" versteckt waeren das amtierende
    Mandatstraeger, die niemand mehr findet."""
    return (not mits) or any(m.get("aktuell") for m in mits)


def _ab(mits: list):
    """Ab wann sitzt eine Person, die heute nirgends sitzt, wieder (oder
    erstmals) in einem Gremium? Der früheste künftige Beginn, sonst `None`.

    Nach der Kommunalwahl tragen die RIS Erstgewählte mit dem Beginn der neuen
    Wahlperiode ein. Ohne die Angabe stünden sie bis zum Amtsantritt als
    „ehemalig" in der Liste: sie haben Mitgliedschaften, aber keine laufende."""
    if _ist_amtierend(mits):
        return None
    return min((m["von"] for m in mits if m.get("kuenftig")), default=None)


def _gremien_aktuell(mits: list) -> int:
    """Zahl der Gremien mit laufender Mitgliedschaft.

    Distinkt je Gremium, nicht je Zeile: der Primaerschluessel ist
    person+gremium+ROLLE, ein Ratsmitglied mit Vorsitz stuende sonst doppelt.
    Dient der Liste als Unterscheidungsmerkmal, wenn zwei Eintraege gleichen
    Namens in derselben Kommune uebrig bleiben."""
    return len({m.get("gremium_id") for m in mits if m.get("aktuell")})


def _gemeinden(mits: list) -> list:
    """Mitgliedsgemeinden der Person, aus den Gremien ihrer Mitgliedschaften.

    Nur wo das Gremium wirklich eine fuehrt — KEIN Rueckfall auf `stadt`. Der
    waere fuer die 37 nicht aufgeschluesselten Kommunen eine Verdopplung von
    `kommunen` und blaehte den Index auf, ohne eine Frage zu beantworten. Fehlt
    die Angabe, faellt der Filter auf die Kommune zurueck und verhaelt sich wie
    vor der Aenderung.

    BEENDETE Mitgliedschaften zaehlen mit: sonst verschwaende ein Ehemaliger,
    den die Pille "Auch ehemalige" gerade eingeblendet hat, sobald das Gebiet
    auf seine Gemeinde eingegrenzt ist. Wer die Gemeinde gewechselt hat, steht
    danach in beiden — und das ist die Wahrheit.
    """
    return sorted({k for m in mits if (k := (m.get("kommune") or "").strip())})


def _fraktion_je_kommune(mits: list) -> dict:
    """Pro Kommune (stadt) die "beste" Fraktion aus den Mitgliedschaften.

    Bevorzugt eine laufende Mitgliedschaft (`aktuell`), dann das juengste
    `von`-Datum; bei exaktem Gleichstand deterministisch die alphabetisch
    kleinere Fraktion (unabhaengig von der Eingabereihenfolge). Eintraege ohne
    `fraktion` oder `stadt` werden uebersprungen.

    Speist den Klammerzusatz "(CDU)" hinter Mandatstraeger-Namen in den
    Kurzzusammenfassungen (Frontend), damit die Fraktion pro Kommune stimmt
    (jemand kann in zwei Kommunen unterschiedliche Fraktionen haben)."""
    best = {}  # stadt -> (rank, fraktion)
    for m in mits:
        stadt = m.get("stadt")
        fraktion = m.get("fraktion")
        if not stadt or not fraktion:
            continue
        rank = (1 if m.get("aktuell") else 0, m.get("von") or "")
        cur = best.get(stadt)
        if cur is None or rank > cur[0] or (rank == cur[0] and fraktion < cur[1]):
            best[stadt] = (rank, fraktion)
    return {stadt: v[1] for stadt, v in best.items()}


def build_from_db(conn, existing_registry: dict = None, overrides: dict = None,
                  weist_fraktionen_aus=None) -> dict:
    """Baut Registry, Profile und Index aus den Stammdaten-Tabellen.

    `weist_fraktionen_aus(slug) -> bool` beantwortet je Kommune, ob ihr RIS
    Fraktionen ueberhaupt fuehrt. Ist es fuer eine Quelle des Profils `False`,
    traegt das Profil deren Kommunennamen in `kommunen_ohne_fraktionen` — das
    Dossier kann die Luecke dann benennen, statt sie unerklaert zu lassen. Ohne
    Resolver entsteht derselbe Stand wie vor der Aenderung.
    """
    persons = load_persons(conn)
    groups = person_merge.merge_persons(persons, overrides)
    registry = person_merge.assign_canonical_ids(groups, existing_registry)
    memberships = _load_memberships(conn)
    runden = aemter.buergermeister_runden(memberships)
    urheber_by_org, urheber_by_person = _load_urheber(conn)
    behandelt_idx = _load_behandelt(conn)

    # Anker -> (canonical_id, Anzeigename) fuer die Aufloesung der Soft-Hinweise
    anchor_meta = {}
    for g in groups:
        rep = max(g["members"], key=lambda m: len(person_merge.normalize_name(m["name"])))
        anchor_meta[g["anchor"]] = (g["canonical_id"], _display_name(rep["name"]))

    profiles = []
    index = []
    for g in groups:
        cid = g["canonical_id"]
        members = g["members"]
        rep = max(members, key=lambda m: len(person_merge.normalize_name(m["name"])))
        name = _display_name(rep["name"])
        fraktionen = _fraktionen(members)
        parteien = _parteien(members, fraktionen)
        kommunen = sorted({m["stadt"] for m in members if m.get("stadt")})
        # Nur die Quellen, deren RIS die Angabe gar nicht fuehrt. Bewusst NICHT
        # aus „dieses Profil hat keine Fraktion" abgeleitet: Buergermeister,
        # beratende Mitglieder und Ortsratsmitglieder haben in einer normalen
        # Kommune ZU RECHT keine.
        ohne_fraktionen = sorted({
            m["stadt"] for m in members
            if m.get("stadt") and m.get("slug") and weist_fraktionen_aus
            and not weist_fraktionen_aus(m["slug"])
        }) if weist_fraktionen_aus else []

        mits = []
        for m in members:
            for mit in memberships.get(m["id"], []):
                mits.append({**mit, "fraktion": m.get("fraktion")})

        pm = [{"canonical_id": anchor_meta[x["anchor"]][0],
               "name": anchor_meta[x["anchor"]][1],
               "reason": x["reason"]}
              for x in g["possible_matches"] if x["anchor"] in anchor_meta]

        gender = _first(members, "gender")
        # Aemter aus den laufenden Mitgliedschaften (aemter.py). Bewusst HIER
        # und nicht im Frontend: Dossier, Mandatstraegerliste und die
        # Personen-Links in den Kurzzusammenfassungen erben dieselbe Regel.
        ae = aemter.aus_mitgliedschaften(mits, gender, runden=runden)
        gemeinden = _gemeinden(mits)

        kontakt = {"email": _first(members, "email"), "telefon": _first(members, "telefon"),
                   "mobil": _first(members, "mobil"), "anschrift": _first(members, "anschrift")}
        fjk = _fraktion_je_kommune(mits)

        foto_key = _first(members, "foto_key")
        foto = s3util.cdn_url(foto_key) if foto_key else None
        # Strukturierter Titel (OParl `title`) vor dem aus dem Rohnamen
        # gezogenen Grad: OParl schreibt ihn sauber, die uebrigen RIS fuehren
        # ihn nur im Namensfeld ("Dipl.Ing. (FH) Claudia Fuchs").
        titel = _first(members, "titel") or _first_grad(members)

        profiles.append({
            "canonical_id": cid,
            "name": name, "vorname": _first(members, "vorname"),
            "nachname": _first(members, "nachname") or rep.get("nachname"),
            "titel": titel, "gender": gender,
            "foto": foto,
            "fraktionen": fraktionen, "parteien": parteien, "kommunen": kommunen,
            **({"gemeinden": gemeinden} if gemeinden else {}),
            "kontakt": kontakt,
            "geburtsdatum": _first(members, "geburtsdatum"), "beruf": _first(members, "beruf"),
            "status": _first(members, "status"),
            "quellen": [_quelle(m) for m in members],
            "merge": {
                "confidence": g["confidence"], "basis": g["basis"],
                "merged_from": [_quelle(m) for m in members] if len(members) > 1 else [],
                "possible_matches": pm,
            },
            "mitgliedschaften": mits,
            "eingebracht": _build_eingebracht(members, mits, urheber_by_org, urheber_by_person),
            "behandelt": _build_behandelt(mits, behandelt_idx),
            # Additiv, nur im Ausnahmefall gesetzt: ein Profil ohne das Feld
            # heisst „alle Quellen fuehren Fraktionen" — so bleiben alte
            # Artefakt-Staende gueltig.
            **({"kommunen_ohne_fraktionen": ohne_fraktionen} if ohne_fraktionen else {}),
            # Additiv wie oben: die weitaus meisten Mandatstraeger haben kein
            # Amt, ein leeres Feld je Person blaehte beide Artefakte nur auf.
            **({"aemter": ae} if ae else {}),
        })
        # `foto` steht bewusst AUCH im Index (nicht nur im Einzelprofil): die
        # Mandatstraeger-Liste zeigt seit 2026-08 eine kleine Vorschau je Zeile.
        # Ohne die URL im Index muesste sie fuer 300 sichtbare Zeilen 300
        # Einzelprofile nachladen. Kosten: rund 43 KB auf 233 KB Index, nur fuer
        # die ~450 Personen, die ueberhaupt ein Foto haben.
        index.append({"canonical_id": cid, "name": name, "titel": titel,
                      "fraktionen": fraktionen, "parteien": parteien,
                      "kommunen": kommunen, "hat_foto": bool(foto), "foto": foto,
                      **({"gemeinden": gemeinden} if gemeinden else {}),
                      "aktuell": _ist_amtierend(mits),
                      **({"ab": _ab(mits)} if _ab(mits) else {}),
                      "gremien": _gremien_aktuell(mits),
                      "fraktion_je_kommune": fjk,
                      # Mandatsträger-Seite (2026-10-07), additiv: der
                      # Fraktionsfilter braucht EINEN Schlüssel je Partei
                      # (`fraktion_norm`, dieselbe Regel wie `raete.json`), die
                      # Ergebnistabelle zeigt E-Mail und Telefon je Zeile. Die
                      # Werte sind RIS-öffentlich und stehen ohnehin im Profil.
                      "fraktionen_norm": fraktion_norm.liste(fraktionen),
                      "fraktion_norm_je_kommune": {
                          k: n for k, v in fjk.items() if (n := fraktion_norm.schluessel(v))},
                      "hat_email": bool(kontakt["email"]),
                      "hat_telefon": bool(kontakt["telefon"] or kontakt["mobil"]),
                      "email": kontakt["email"] or None,
                      "telefon": kontakt["telefon"] or kontakt["mobil"] or None,
                      # Nur Beschriftung + Rang, kein Gremium: der Index geht
                      # komplett an jeden Client (s. aemter.je_kommune).
                      **({"aemter_je_kommune": aemter.je_kommune(ae)} if ae else {})})

    profiles.sort(key=lambda p: p["canonical_id"])
    index.sort(key=lambda e: e["canonical_id"])
    return {"registry": registry, "profiles": profiles, "index": index}
