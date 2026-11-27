#!/usr/bin/env python3
"""Paritätsprüfung: was ist je Kommune tatsächlich erfasst?

Liest die Live-Artefakte aus GCS und misst je Kommune, welche Merkmale
vorhanden sind — Vorlagen, Anlagen, Beratungsfolge samt Termin, Sitzungen mit
Uhrzeit/Ort/Tagesordnung, Sitzungsdokumente je Doktyp, Volltext-Sidecars,
Kurzzusammenfassungen, Beschluss-Status, Personen mit Foto/Kontakt/Amt,
Gremien mit Besetzung.

**Der Zweck ist die Unterscheidung, die eine bloße Zahl nicht leistet:** eine
Null, die an der QUELLE liegt, darf nicht aussehen wie eine Erfassungslücke.
Die beiden Sylt-Portale führen keine Fotos und keine Kontaktdaten, manches
Portal verlinkt keine Personendetails oder weist kein Freigabedatum aus. Das
sind Eigenschaften der RIS, keine Fehler der Pipeline. `QUELLENGRENZEN`
hält sie fest, und nur was DORT nicht steht, zählt als Lücke.

Jeder Eintrag in `QUELLENGRENZEN` ist an der Quelle nachgesehen, nicht
vermutet; die Belege stehen in `docs/kommunen.md`. Wer hier etwas einträgt,
ohne es geprüft zu haben, macht aus dem Werkzeug eine Ausrede.

CLI:
  ./.venv/bin/python paritaet.py                 # Tabelle über alle Kommunen
  ./.venv/bin/python paritaet.py --slug amtsylt  # nur eine
  ./.venv/bin/python paritaet.py --markdown      # zum Weitergeben
"""
import sys
import argparse
from collections import Counter

import s3util

# ---------------------------------------------------------------------------
# Was die Quelle nachweislich nicht hergibt (Stand 2026-09-23)
# ---------------------------------------------------------------------------
# Schlüssel: Slug -> Menge der Merkmale, die dort strukturell fehlen.
# Merkmalsnamen sind die Spalten der Messung (s. `messe`).
QUELLENGRENZEN = {
    # more! rubin hat keinen öffentlichen Personen-Endpunkt: kein Foto, keine
    # Kontaktdaten, keine beendeten Mitgliedschaften (nur der Amtsstand).
    "amtsylt": {"foto", "email", "telefon", "historie"},
    "gemeindesylt": {"foto", "email", "telefon", "historie"},
    # Friesland/Wilhelmshaven (2026-09-23): Sande und Wilhelmshaven zeigen gar
    # kein Bild (je zehn Detailseiten geprüft). Wangerland führt einige echte
    # Fotos und fehlt hier.
    # Wangerland führt 63 von 64 Vorlagen als Sammel-Art „Sitzungsvorlage";
    # dafür gibt es keinen Beschluss-Status (wie bei regisafe, s. u.).
    "wangerland": {"beschluss"},
    "sande": {"foto"},
    "wilhelmshaven": {"foto"},
    # Bestand: Hilter führt in keinem Gremium eine Fraktion.
    "hilter": {"fraktionen"},
    # Itzehoe-Land: die Spalte „Mitgliedschaft" trägt nur „Mitglied", die
    # Personenliste keine Partei (kp0040 ?__kgrnr=3, kp0041, 2026-10-01). Die
    # eine „ABF-Fraktion" (Oldendorf) steht als Gremium, nicht an der Person;
    # deshalb keine Registry-Fahne `fraktionen_im_ris`.
    # Personenseite (pe0051, 13 Seiten) ohne Bild und ohne jede Kontaktzeile,
    # nur Name und Mitgliedschaften.
    "itzehoeland": {"fraktionen", "foto", "email", "telefon"},
    "papenburg": {"email", "telefon", "historie"},
    # Uetersen (more! rubin, 2026-09-25): in allen zehn Gremien sind
    # `email_address` und `phone_number` leer (0 „@" im API-JSON), und jede
    # Vorlage heißt „Vorlage" (kein Beschluss-Status).
    "uetersen": {"email", "telefon", "beschluss"},
}

# Kein Spitzenamt an der Quelle (gelesen von `abdeckung.befunde`, keine Spalte
# hier), live nachgesehen 2026-09-29: in Schleswig-Holstein sitzt der
# hauptamtliche Bürgermeister bzw. die Landrätin in keinem Gremium (Vorsitz
# führen Bürgervorsteher bzw. Kreispräsident); Bersenbrück und Hilter
# nennen keinen.
for _slug in ("bersenbrueck", "hilter"):
    QUELLENGRENZEN.setdefault(_slug, set()).add("spitzenamt")

# Keine Fraktionen im RIS: manche regisafe-Portale führen keinen Abschnitt an
# der Person, /fraktionen bleibt leer. Solche Portale tragen hier "fraktionen"
# ein; die Registry-Fahne heißt `fraktionen_im_ris` (adapter_regisafe).

# Merkmal je Spalte — nur Spalten, die überhaupt eine Quellengrenze haben können.
_SPALTE_MERKMAL = {
    "mit_foto": "foto",
    "mit_email": "email",
    "mit_telefon": "telefon",
    "mit_amt": "amt",
    "mit_freigabedatum": "freigabedatum",
    "vorlagen": "vorlagen",
    "beratungsschritte": "beratung",
    "schritte_mit_termin": "beratung",
    # Was aus den Vorlagen abgeleitet ist, erbt deren Grenze: eine Kommune ohne
    # Vorlagen hat zwangsläufig keine Anlagen und kein Freigabedatum.
    # Das als eigene Lücke zu melden hieße, dieselbe Tatsache viermal zu zählen.
    "mit_anlagen": "anlagen",
    # Den Beschluss-Status gibt es nur für `summary_prompt.PROTOKOLL_INDEX_ARTEN`
    # (Beschlussvorlage, Antrag, Änderungsantrag). regisafe kennt als EINZIGE Art
    # „Sitzungsvorlage", ein Sammelbecken aus Beschlüssen, Berichten und
    # Mitteilungen. Das ist eine Grenze der PIPELINE, nicht der Quelle. Die
    # Kurzzusammenfassung hat diese Grenze seit 2026-09-23 nicht mehr: die
    # Sitzungsvorlage hat einen eigenen Prompt (summary_prompt Rev. v11), und
    # die Tabelle misst dort wieder, statt eine Grenze zu melden.
    "summaries": "zusammenfassung",
    "beschluss_status": "beschluss",
}


def _slugs_von(person: dict) -> list:
    """Die Kommunen-Slugs einer Person.

    Der INDEX führt nur Kommune-NAMEN (`kommunen`); den Slug kennt allein das
    Profil unter `quellen[].slug`. `lade` reichert deshalb jeden Index-Eintrag
    um `_slugs` an — ohne das zählte die Tabelle für jede Kommune null Personen,
    also genau die Sorte stiller Fehlmessung, gegen die dieses Werkzeug antritt.
    """
    return [s for s in (person.get("_slugs") or []) if s]


def messe(slugs, artefakte: dict) -> list:
    """Je Kommune eine Zeile mit allen Merkmalen (reine Funktion).

    `artefakte` ist das bereits geladene Bündel (s. `lade`). Kommunen ohne
    einen einzigen Datensatz bekommen trotzdem eine Zeile — sie sind der
    wichtigste Fall der ganzen Tabelle.
    """
    vorlagen, sitzungen = artefakte["vorlagen"], artefakte["sitzungen"]
    summaries, beschluss = artefakte["summaries"], artefakte["beschluss"]
    personen, gremien = artefakte["personen"], artefakte["gremien"]
    sidecars = artefakte["sidecars"]

    v_je = {}
    for v in vorlagen:
        v_je.setdefault(v.get("slug"), []).append(v)
    s_je = {}
    for s in sitzungen:
        s_je.setdefault(s.get("slug"), []).append(s)

    zeilen = []
    for slug in slugs:
        vs = v_je.get(slug, [])
        ss = s_je.get(slug, [])
        schritte = [b for v in vs for b in (v.get("beratungen") or [])]
        doktypen = Counter(d.get("doktyp") for s in ss
                           for d in (s.get("dokumente") or []) if d.get("doktyp"))
        ps = [p for p in personen if slug in _slugs_von(p)]
        gs = gremien.get(slug) or []
        ids = {v.get("id") for v in vs}

        zeilen.append({
            "slug": slug,
            "vorlagen": len(vs),
            "mit_anlagen": sum(1 for v in vs
                               if len([d for d in (v.get("dokumente") or [])
                                       if d.get("rolle") == "anlage"]) > 0),
            "mit_freigabedatum": sum(1 for v in vs if v.get("freigabedatum")),
            "beratungsschritte": len(schritte),
            "schritte_mit_termin": sum(1 for b in schritte if b.get("sitzungsdatum")),
            "summaries": sum(1 for i in ids if (summaries.get(i) or {}).get("text")),
            "beschluss_status": sum(1 for i in ids if i in beschluss),
            "sitzungen": len(ss),
            "mit_uhrzeit": sum(1 for s in ss if s.get("uhrzeit")),
            "mit_ort": sum(1 for s in ss if s.get("ort")),
            "mit_tops": sum(1 for s in ss if s.get("tops")),
            "doktypen": doktypen,
            "sidecars": sidecars.get(slug, 0),
            "personen": len(ps),
            "mit_foto": sum(1 for p in ps if p.get("foto") or p.get("hat_foto")),
            "mit_email": sum(1 for p in ps if (p.get("_kontakt") or {}).get("email")),
            "mit_telefon": sum(1 for p in ps
                               if (p.get("_kontakt") or {}).get("telefon")
                               or (p.get("_kontakt") or {}).get("mobil")),
            "mit_amt": sum(1 for p in ps if p.get("_aemter")),
            "gremien": len(gs),
            "gremien_besetzt": sum(1 for g in gs if g.get("mitglieder")),
            "quellengrenzen": sorted(QUELLENGRENZEN.get(slug, ())),
        })
    return zeilen


def bewerte(zeile: dict, spalte: str) -> str:
    """„ok" | „quelle" | „leer" für EINE Zahl der Tabelle.

    - `ok`     : es gibt Daten.
    - `quelle` : Null, aber die Quelle führt das Merkmal nachweislich nicht.
    - `leer`   : Null ohne bekannte Erklärung -> hier lohnt das Hinsehen.
    """
    if (zeile.get(spalte) or 0) > 0:
        return "ok"
    merkmal = _SPALTE_MERKMAL.get(spalte)
    if merkmal and merkmal in (zeile.get("quellengrenzen") or []):
        return "quelle"
    return "leer"


# ---------------------------------------------------------------------------
# Netz-Schale
# ---------------------------------------------------------------------------
def _reichere_personen_an(s3, personen, workers: int = 16) -> None:
    """Slug, Kontakt und Ämter je Person aus ihrem Profil nachladen (in-place).

    Der Index ist bewusst schlank — er geht an jeden Client. Slug, E-Mail,
    Telefon und Amt stehen nur im Profil `data/personen/<canonical_id>.json`.
    Für eine Paritätsmessung ist ein Abruf je Person vertretbar (rund 4.200
    kleine JSONs); für die Anzeige wäre er es nicht.
    """
    from concurrent.futures import ThreadPoolExecutor

    def hole(p):
        cid = p.get("canonical_id")
        if not cid:
            return
        prof = s3util.get_json(s3, f"data/personen/{cid}.json", default=None) or {}
        p["_slugs"] = sorted({q.get("slug") for q in (prof.get("quellen") or [])
                              if q.get("slug")})
        p["_kontakt"] = prof.get("kontakt") or {}
        p["_aemter"] = prof.get("aemter") or []

    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(hole, personen))


def lade(s3=None, slugs=None) -> dict:
    """Die Artefakte aus GCS holen. Ein `list_blobs` je Slug für die Sidecars."""
    s3 = s3 or s3util.get_client()
    hole = lambda key, default: s3util.get_json(s3, key, default=default)  # noqa: E731
    explorer = hole("data/explorer.json", {}) or {}
    vorlagen = list(explorer.values()) if isinstance(explorer, dict) else list(explorer)
    sitz = hole("data/sitzungen.json", {}) or {}
    sitzungen = list(sitz.values()) if isinstance(sitz, dict) else list(sitz)
    personen = hole("data/personen-index.json", []) or []
    if isinstance(personen, dict):
        personen = list(personen.values())
    _reichere_personen_an(s3, personen)

    sidecars = {}
    for slug in (slugs or []):
        sidecars[slug] = sum(1 for _ in s3.list_blobs(prefix=f"{slug}/text/"))

    return {
        "vorlagen": vorlagen,
        "sitzungen": sitzungen,
        "summaries": hole("data/summaries.json", {}) or {},
        # Das Artefakt trägt seine Einträge unter `status` (neben `version`
        # und `arten`) — ein falscher Schlüssel liefert hier still eine leere
        # Karte und damit für JEDE Kommune eine Null.
        "beschluss": (hole("data/beschluss-status.json", {}) or {}).get("status", {}),
        "personen": personen,
        "gremien": hole("data/gremien.json", {}) or {},
        "sidecars": sidecars,
    }


_SPALTEN = [
    ("vorlagen", "Vorlagen"), ("mit_anlagen", "m. Anl."),
    ("mit_freigabedatum", "m. Datum"), ("beratungsschritte", "Berat."),
    ("schritte_mit_termin", "m. Termin"), ("summaries", "Zusammenf."),
    ("beschluss_status", "Beschluss"), ("sitzungen", "Sitzungen"),
    ("mit_uhrzeit", "m. Zeit"), ("mit_ort", "m. Ort"), ("mit_tops", "m. TO"),
    ("sidecars", "Volltext"), ("personen", "Personen"), ("mit_foto", "m. Foto"),
    ("mit_email", "m. Mail"), ("mit_amt", "m. Amt"), ("gremien", "Gremien"),
]

_MARKE = {"ok": "", "quelle": "°", "leer": "!"}


def drucke(zeilen, markdown=False):
    kopf = ["Kommune"] + [t for _, t in _SPALTEN]
    breite = [max(14, len(kopf[0]))] + [max(9, len(t)) for _, t in _SPALTEN]
    trenn = "|" if markdown else " "

    def zeile_aus(werte):
        return trenn.join(f"{w:>{b}}" for w, b in zip(werte, breite))

    print(zeile_aus(kopf))
    if markdown:
        print(trenn.join("-" * b for b in breite))
    for z in zeilen:
        werte = [z["slug"]]
        for sp, _ in _SPALTEN:
            werte.append(f"{z[sp]}{_MARKE[bewerte(z, sp)]}")
        print(zeile_aus(werte))
    print("\n°  Null, aber die Quelle führt das Merkmal nachweislich nicht.")
    print("!  Null ohne bekannte Erklärung — hier lohnt das Hinsehen.")

    doktypen = Counter()
    for z in zeilen:
        doktypen.update(z["doktypen"])
    if doktypen:
        print("\nSitzungsdokumente gesamt: "
              + ", ".join(f"{k} {v}" for k, v in doktypen.most_common()))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Paritätsprüfung über alle Kommunen.")
    ap.add_argument("--slug", action="append", dest="slugs", default=None)
    ap.add_argument("--markdown", action="store_true")
    a = ap.parse_args(argv)

    from scrape_stammdaten import ALL_SLUGS
    slugs = a.slugs or list(ALL_SLUGS)
    zeilen = messe(slugs, lade(slugs=slugs))
    drucke(zeilen, markdown=a.markdown)
    luecken = [(z["slug"], sp) for z in zeilen for sp, _ in _SPALTEN
               if bewerte(z, sp) == "leer"]
    print(f"\n{len(luecken)} unerklärte Nullen über {len(zeilen)} Kommunen.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
