"""Reine Regeln des Storyalarm-Abos (`typ: "storyalarm"`), ohne Netz und Speicher.

Vertrag: docs/storyalarm.md § Abo. Ein Abo je Adresse; es trägt Gebiete
(GebietKeys aus frontend/lib/regionen.ts), Kategorien aus dem Katalog,
„nur starke Funde" und einen Takt: `{"art": "sofort"}` oder
`{"art": "woche", "wochentag": 1..7, "stunde": 6..20}` in Europe/Berlin.

Regeln, die man dem Code sonst nicht ansieht:

1. **Ein Gebiet ohne Abdeckung ist erlaubt.** Es liefert, sobald
   `storyalarm_katalog.ABDECKUNG` es aufnimmt; bis dahin fällt es in
   `neue_funde` still heraus (keine Slugs).
2. **Neu heißt: `bestand is False`, nicht geliefert, und gefunden ab dem Tag
   des Abos** (nach Wiederaufnahme oder geweitetem Filter ab diesem Tag,
   `zustellung.ab`, `mit_starttag`). `bestand: true` (Testlauf, Rückblick) geht nie per Mail. Ohne die
   Tagesgrenze brächte die erste Mail eines frischen Abos jeden Nachtlauf-Fund
   der Vergangenheit; die stehen im Reiter, nicht im Postfach.
3. **`sofort` geht ab 7 Uhr**, also nach dem Nachtlauf, und nur, wenn etwas
   neu ist (das entscheidet der Lauf). **`woche`** geht am gewählten Tag ab der
   gewählten Stunde, einmal je Slot; ein verpasster Tag wird nicht am Folgetag
   nachgeholt, die Funde kommen dann in der nächsten Woche.
4. **Der Vermerk ergänzt nur** (`merke_geliefert`): ein gelieferter Fund bleibt
   geliefert, auch wenn das Abo später Gebiete oder Kategorien ändert.
"""
import datetime
import uuid
from zoneinfo import ZoneInfo

import storyalarm_katalog

TYP = "storyalarm"
BERLIN = ZoneInfo("Europe/Berlin")

#: Zwilling von `GEBIETE` und `GEBIETS_LABEL` in frontend/lib/regionen.ts
#: (test_abo_storyalarm hält beide gleich).
GEBIET_KEYS = ("osnabrueck", "sh", "friesland", "emsland", "pinneberg",
               "steinburg", "aurich")
GEBIET_LABEL = {
    "osnabrueck": "Landkreis Osnabrück",
    "sh": "Nordfriesland",
    "friesland": "Friesland/Wilhelmshaven",
    "emsland": "Emsland",
    "pinneberg": "Kreis Pinneberg",
    "steinburg": "Kreis Steinburg",
    "aurich": "Landkreis Aurich",
}
#: Wie ein Gebiet im Satz heißt. Deckt der Storyalarm ein Gebiet nur teilweise
#: ab (`storyalarm_katalog.ABDECKUNG`), kann hier ein engerer Name stehen.
GEBIET_SATZ = dict(GEBIET_LABEL)

KATEGORIEN = tuple(storyalarm_katalog.KATEGORIEN)
TAKT_ARTEN = ("sofort", "woche")
STUNDE_MIN, STUNDE_MAX = 6, 20
SOFORT_AB_STUNDE = 7
WOCHENTAGE = ("Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag",
              "Sonntag")

FEHLER_GEBIET = "Wähle mindestens ein Gebiet aus der Liste."
FEHLER_GEBIET_UNBEKANNT = "Ein gewähltes Gebiet gibt es nicht. Wähle eines aus der Liste."
FEHLER_KATEGORIE = "Wähle mindestens eine Kategorie, sonst käme nie eine Mail."
FEHLER_KATEGORIE_UNBEKANNT = "Eine gewählte Kategorie gibt es nicht. Wähle eine aus der Liste."
FEHLER_TAKT = "Der Takt ist entweder sofort oder einmal pro Woche."
FEHLER_WOCHENTAG = "Der Wochentag muss zwischen Montag und Sonntag liegen."
FEHLER_STUNDE = "Die Uhrzeit muss zwischen 6 und 20 Uhr liegen."
FEHLER_NUR_STARK = "„Nur starke Funde“ ist entweder an oder aus."


def ist_storyalarm_abo(abo) -> bool:
    return (abo or {}).get("typ") == TYP


def _ganzzahl(wert):
    """Nur echte Ganzzahlen; `True` ist in Python auch eine."""
    return wert if isinstance(wert, int) and not isinstance(wert, bool) else None


def _pruefe_takt(roh):
    if not isinstance(roh, dict) or roh.get("art") not in TAKT_ARTEN:
        return None, FEHLER_TAKT
    if roh["art"] == "sofort":
        return {"art": "sofort"}, ""
    tag = _ganzzahl(roh.get("wochentag"))
    if tag is None or not 1 <= tag <= 7:
        return None, FEHLER_WOCHENTAG
    stunde = _ganzzahl(roh.get("stunde"))
    if stunde is None or not STUNDE_MIN <= stunde <= STUNDE_MAX:
        return None, FEHLER_STUNDE
    return {"art": "woche", "wochentag": tag, "stunde": stunde}, ""


def _liste(roh, erlaubt, leer, unbekannt):
    if not isinstance(roh, list) or not roh:
        return None, leer
    out = []
    for x in roh:
        if x not in erlaubt:
            return None, unbekannt
        if x not in out:
            out.append(x)
    return out, ""


def pruefe_eingaben(daten, *, teil: bool = False) -> tuple:
    """(normiert, fehler). Fehlertexte gehen wörtlich in die Oberfläche.

    `teil=True` (Teiländerung): geprüft und zurückgegeben wird nur, was in
    `daten` steht. Sonst sind die Gebiete Pflicht, Kategorien fehlen = alle,
    Takt fehlt = sofort, nur_stark fehlt = aus."""
    daten = daten if isinstance(daten, dict) else {}
    out = {}
    if "gebiete" in daten or not teil:
        out["gebiete"], f = _liste(daten.get("gebiete"), GEBIET_KEYS, FEHLER_GEBIET,
                                   FEHLER_GEBIET_UNBEKANNT)
        if f:
            return None, f
    if "kategorien" in daten:
        out["kategorien"], f = _liste(daten.get("kategorien"), KATEGORIEN, FEHLER_KATEGORIE,
                                      FEHLER_KATEGORIE_UNBEKANNT)
        if f:
            return None, f
    elif not teil:
        out["kategorien"] = list(KATEGORIEN)
    if "nur_stark" in daten:
        if not isinstance(daten["nur_stark"], bool):
            return None, FEHLER_NUR_STARK
        out["nur_stark"] = daten["nur_stark"]
    elif not teil:
        out["nur_stark"] = False
    if "takt" in daten:
        out["takt"], f = _pruefe_takt(daten.get("takt"))
        if f:
            return None, f
    elif not teil:
        out["takt"] = {"art": "sofort"}
    return out, ""


def _iso(jetzt) -> str:
    return jetzt.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def neues_abo(normiert: dict, email: str, jetzt) -> dict:
    return {
        "id": uuid.uuid4().hex[:12],
        "typ": TYP,
        "titel": "Storyalarm",
        "email": email,
        "aktiv": True,
        "erstellt": _iso(jetzt),
        "gebiete": list(normiert["gebiete"]),
        "kategorien": list(normiert["kategorien"]),
        "nur_stark": bool(normiert["nur_stark"]),
        "takt": dict(normiert["takt"]),
        "zustellung": {"geliefert": {}, "letzte_zustellung": None},
    }


def _als_zeit(wert):
    if not wert:
        return None
    try:
        z = datetime.datetime.fromisoformat(str(wert).replace("Z", "+00:00"))
    except ValueError:
        return None
    return z if z.tzinfo else z.replace(tzinfo=datetime.timezone.utc)


def faellig(abo: dict, jetzt, letzter_lauf) -> bool:
    """Ist das Abo in diesem stündlichen Lauf dran?

    `letzter_lauf`: Zeitpunkt der letzten Zustellung dieses Abos (ISO oder
    None). `sofort` braucht ihn nicht (ob etwas neu ist, entscheidet der Lauf),
    `woche` misst daran, ob der Slot dieser Woche schon bedient ist."""
    abo = abo or {}
    if not abo.get("aktiv", True):
        return False
    takt, _ = _pruefe_takt(abo.get("takt"))
    if takt is None:
        takt = {"art": "sofort"}
    lokal = jetzt.astimezone(BERLIN)
    if takt["art"] == "sofort":
        return lokal.hour >= SOFORT_AB_STUNDE
    if lokal.isoweekday() != takt["wochentag"] or lokal.hour < takt["stunde"]:
        return False
    slot = lokal.replace(hour=takt["stunde"], minute=0, second=0, microsecond=0)
    vorher = _als_zeit(letzter_lauf)
    return vorher is None or vorher < slot


def _tag(wert) -> str:
    return str(wert or "")[:10]


def _erstellt_tag(abo) -> str:
    z = _als_zeit(abo.get("erstellt"))
    return z.astimezone(BERLIN).date().isoformat() if z else ""


def _starttag(abo) -> str:
    """Ab welchem Fundtag die Mail liefert: Tag des Abos, nach einer Wiederaufnahme
    oder einem geweiteten Filter dieser Tag (`zustellung.ab`)."""
    ab = str(((abo.get("zustellung") or {}).get("ab")) or "")[:10]
    return max(_erstellt_tag(abo), ab)


def _geweitet(alt: dict, neu: dict) -> bool:
    if neu.get("aktiv", True) and not alt.get("aktiv", True):
        return True
    if alt.get("nur_stark") and not neu.get("nur_stark"):
        return True
    for feld in ("gebiete", "kategorien"):
        if set(neu.get(feld) or ()) - set(alt.get(feld) or ()):
            return True
    return False


def mit_starttag(alt: dict, neu: dict, jetzt) -> dict:
    """Das geänderte Abo, bei Wiederaufnahme oder geweitetem Filter mit
    `zustellung.ab` = heute (Berlin). Sonst brächte die nächste Mail alles, was
    seit dem Anlegen in der neuen Klasse gefunden wurde, auf einmal (Regel 2).
    Engen und Taktwechsel lassen den Starttag stehen."""
    if not _geweitet(alt, neu):
        return neu
    zustellung = dict(neu.get("zustellung") or {})
    zustellung["ab"] = jetzt.astimezone(BERLIN).date().isoformat()
    return {**neu, "zustellung": zustellung}


def neue_funde(abo: dict, index_funde) -> list:
    """Die Index-Einträge, die diese Mail bringen darf, in Mail-Reihenfolge:
    starke zuerst, dann die zuletzt gefundenen, dann nach Titel."""
    abo = abo or {}
    slugs = set(storyalarm_katalog.slugs_fuer_gebiete(abo.get("gebiete") or []))
    kategorien = set(abo.get("kategorien") or KATEGORIEN)
    geliefert = (abo.get("zustellung") or {}).get("geliefert") or {}
    ab = _starttag(abo)
    out = []
    for f in index_funde or ():
        if not isinstance(f, dict) or not f.get("id"):
            continue
        if f.get("bestand") is not False or f["id"] in geliefert:
            continue
        if f.get("slug") not in slugs or f.get("kategorie") not in kategorien:
            continue
        if abo.get("nur_stark") and f.get("staerke") != "stark":
            continue
        if ab and _tag(f.get("gefunden_am")) < ab:
            continue
        out.append(f)
    # Zweistufig stabil sortiert: Titel, dann Datum absteigend, dann Stärke.
    out.sort(key=lambda f: str(f.get("titel") or ""))
    out.sort(key=lambda f: _tag(f.get("gefunden_am")), reverse=True)
    out.sort(key=lambda f: f.get("staerke") != "stark")
    return out


def merke_geliefert(abo: dict, fund_ids, jetzt) -> dict:
    """Kopie des Abos mit vermerkten Funden. Ergänzt, ersetzt nie."""
    stempel = _iso(jetzt)
    zustellung = dict(abo.get("zustellung") or {})
    geliefert = dict(zustellung.get("geliefert") or {})
    for fid in fund_ids:
        geliefert.setdefault(fid, stempel)
    zustellung.update(geliefert=geliefert, letzte_zustellung=stempel)
    return {**abo, "zustellung": zustellung}


def _und(teile, wort="und") -> str:
    teile = [t for t in teile if t]
    if len(teile) < 2:
        return "".join(teile)
    return ", ".join(teile[:-1]) + f" {wort} " + teile[-1]


def takt_satz(takt) -> str:
    """„sofort" oder „montags um 8 Uhr"."""
    t, _ = _pruefe_takt(takt)
    if not t or t["art"] == "sofort":
        return "sofort"
    return f"{WOCHENTAGE[t['wochentag'] - 1].lower()}s um {t['stunde']} Uhr"


def abo_grund(abo: dict) -> str:
    """Wofür die Mail kommt, in Worten (Fuß der Mail)."""
    kats = [k for k in KATEGORIEN if k in (abo.get("kategorien") or KATEGORIEN)]
    teile = [takt_satz(abo.get("takt")),
             "alle fünf Kategorien" if len(kats) == len(KATEGORIEN)
             else _und([storyalarm_katalog.KATEGORIEN[k] for k in kats], "sowie")]
    if abo.get("nur_stark"):
        teile.append("nur starke Funde")
    teile.append(_und([GEBIET_SATZ.get(g, g) for g in abo.get("gebiete") or []]))
    return ", ".join(t for t in teile if t)
