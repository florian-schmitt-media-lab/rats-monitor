#!/usr/bin/env python3
"""Abdeckung je Kommune gegen Invarianten messen (docs/abdeckung-pruefen.md).

Die typische Lücke dieser Pipeline wirft nichts: der Personen-Lauf endet grün,
und erst eine Quote je Kommune verrät sie („0 von 24 Bürgermeistern" in einem
Amt, ein Gemeinderat zu drei Vierteln ohne Fraktion). Eine
Summe über alle Kommunen versteckt genau diesen Ausreißer; gemessen wird
deshalb je Kommune, gegen Aussagen, die für jede Kommune gelten müssen, solange
die Quelle nichts anderes belegt (`paritaet.QUELLENGRENZEN`).

Reiner Teil: `messe` (Zahlen je Kommune), `befunde` (Urteil), `vergleiche`
(nur was seit dem letzten Lauf neu bricht). Netz-Schale: `waechter`, nach dem
wöchentlichen Personen-Lauf.
"""
import html
import re

import aemter
import person_merge
import s3util
from notify_captcha import _send, ALERT_TO

STAND_KEY = "data/abdeckung-stand.json"


# Die Ebene eines Spitzenamts: je Kommune zählt nur die höchste, die vorkommt.
# Eine größere Stadt führt neben dem Oberbürgermeister oft ehrenamtliche
# Bürgermeister (ebenfalls Rang 1 in `aemter`), manche einen „Ersten
# Bürgermeister" neben dem Oberbürgermeister.
_EBENEN = (
    (re.compile(r"^ober", re.I), 3),
    (re.compile(r"^(samtgemeinde|landr|amtsvorsteher|amtsdirektor)", re.I), 2),
)
_KEIN_SPITZENAMT_DER_KOMMUNE = re.compile(r"^orts", re.I)

# Fraktion je Ratsmitglied. Gesund liegt die Quote bei 0,84 bis 1,0 (gemessen
# 2026-09-29 über alle Räte), ein Fehler im Fraktions-Parser drückte sie weit
# unter die Hälfte, die SessionNet-Portale ohne Fraktionsspalte lagen bei 0.
# Unter RAT_MIN_FUER_QUOTE Mitgliedern sagt eine Quote nichts.
FRAKTION_QUOTE_MIN = 0.5
RAT_MIN_FUER_QUOTE = 7

# Zwei Fraktionsvorsitze, die das RIS wirklich so führt (live nachgesehen
# 2026-09-28, docs/personen-gremien.md). Nur mit Beleg eintragen.
DOPPELSPITZEN = {
    # GRÜNE/FDP/CDW: kp020_r.asp?KPLFDNR=65 und =55, beide „Gruppenvorsitzende/r
    # seit 01.11.2021" (2026-09-29).
    "lkos": {"CDU-Fraktion", "GRÜNE/FDP/CDW-Gruppe"},
    # kp0040?__kgrnr=10335: zweimal „Gruppensprecher" (2026-09-29).
    "wilhelmshaven": {'Gruppe "Gemeinsam BUNT"'},
    # gr0040 Fraktion GRÜNE: zwei Personen, beide „Vorsitzende/r"
    # (2026-10-15).
    "lkaurich": {"Fraktion GRÜNE"},
}

# Ratssitze in Kommunen nebeneinander, die das RIS wirklich so führt. Probewinkel
# (regisafe, 2026-10-15) führt den Samtgemeindebürgermeister als
# „Mitglied" im Samtgemeinderat und in allen fünf Gemeinderäten, an denen er
# nach NKomVG beratend teilnimmt; ein Amt nennt die Quelle nicht. Nur mit Beleg.
RAT_DOPPELT_BELEGT = {
}

# Räte, deren Portal keine Fraktionen führt, während die übrigen Räte desselben
# Slugs es tun; ein slugweites „fraktionen" in `paritaet.QUELLENGRENZEN` ließe
# diese bewacht. Schlüssel ist der Gremienname oder die `kommune`. Live belegt
# 2026-09-29 (Fixtures der Sitzung rats-monitor). Nur mit Beleg eintragen.
RAETE_OHNE_FRAKTION = {
}

# In Gemeinden bis 70 Einwohner ist die Gemeindeversammlung der Rat (§ 54 GO
# SH, `classify_art`): alle Wahlberechtigten, keine Fraktionen. Sie zählt zu
# den Ratsmitgliedern, nicht zur Fraktionsquote.
_GEMEINDEVERSAMMLUNG = re.compile(r"gemeindeversammlung", re.I)

# Wer so im Rat steht, hat kein Mandat: „Verwaltung", „Teilnehmer
# der Verwaltung" (Wangerland), Gäste und Protokollführung,
# beratende Mitglieder, Beauftragte und Beiräte („Gleichstellungsbeauftragte",
# „Kreisseniorenbeirat"). Ein Spitzenamt daneben zählt: „Verwaltung,
# Samtgemeindebürgermeister" (Neuenkirchen) sitzt kraft Amtes im Rat.
# Verwandt: `aemter._EXTERN` (kein Vorsitz für Gäste); beide ändern sich zusammen.
_OHNE_MANDAT = re.compile(r"^\s*(verwaltung|teilnehmer der verwaltung|gast|"
                          r"protokollf|schriftf|beratende[sr]?\s+mitglied|"
                          r"[^\W\d_]*beauftragte|[^\W\d_]*beirat)", re.I)

# Stand der Zählweise in der Messung. Ändert sie sich, vergleicht `vergleiche`
# die Größen nicht über den Wechsel hinweg, sonst meldete der erste Lauf
# danach einen Sprung, den es an der Quelle nicht gab. 3 (2026-10-07): das
# Umlaufverfahren („Umlauf Stadtrat") zählt nicht mehr als zweiter Rat
# (`classify_art`), die betroffenen Räte halbieren ihre Ratsmitglieder.
# 4 (2026-10-08): Gemeindeversammlungen zählen als Rat, die Ämter in SH
# gewinnen bis zu 100 Mitglieder.
ZAEHLUNG = 4

#: Fällt eine dieser Invarianten NEU (gegen den letzten Stand), schreibt der
#: Personen-Lauf die Kommune nicht, sondern hält ihren letzten Stand und mailt
#: (Florians Entscheidung 2026-09-29). Alle anderen Befunde gehen live, der
#: Wächter meldet sie nach dem Write.
HALTE_BEFUNDE = ("rat_fehlt", "spitzenamt_fehlt")

# Ein Komma im Namen heißt meist vertauschte Teile („Albers, Bernd") oder eine
# Funktion am Namen; diese Zusätze sind Teil des Namens.
_NAMENSZUSATZ = re.compile(r",\s*(jun|sen|jr|MdL|MdB|MdEP)\.?$", re.I)


# Eine Einrichtung im Namensfeld: der Verein hängt am Personennamen („Jens
# Harms Heimatverein") oder sitzt als Person im Ausschuss („Oberschule
# Nord"). Bewusst
# lockerer als `person_merge.ist_platzhalter`, das nur filtert, was es kennt:
# gemeldet wird hier die NÄCHSTE Form, die noch niemand gesehen hat.
_EINRICHTUNG = re.compile(r"(verband|verein|schule|gmbh)\b|\be\.\s?v\b", re.I)
# „1. Vorsitzender GSB Bernd Albers" (Sande): eine Funktion vor dem Namen.
_ZIFFER_VORN = re.compile(r"^\s*\d")


def _ebene(amt):
    for muster, ebene in _EBENEN:
        if muster.search(amt):
            return ebene
    return 1


def _spitze(slug, profile):
    """Die Namen der Spitzenamts-Inhaber einer Kommune, höchste Ebene."""
    treffer = {}
    for p in profile:
        for a in p.get("aemter") or []:
            if (a.get("slug") == slug and a.get("rang") == 1
                    and not _KEIN_SPITZENAMT_DER_KOMMUNE.search(a.get("amt") or "")):
                treffer[p.get("name")] = max(treffer.get(p.get("name"), 0),
                                             _ebene(a.get("amt") or ""))
    if not treffer:
        return []
    oben = max(treffer.values())
    return sorted(n for n, e in treffer.items() if e == oben)


def _mehr_koerperschaften(gremien):
    """Ein Portal für mehrere Körperschaften (Amt, Samtgemeinde mit
    Mitgliedsgemeinden): seine Gremien nennen mehr als eine `kommune`."""
    return len({g.get("kommune") for g in gremien if g.get("kommune")}) > 1


def _namen_auffaellig(gremien):
    namen = {m.get("name") or "" for g in gremien for m in g.get("mitglieder") or []}
    return sorted(n for n in namen
                  if aemter.amt_aus_name(n) or ("," in n and not _NAMENSZUSATZ.search(n))
                  or _EINRICHTUNG.search(n) or _ZIFFER_VORN.match(n))


def _doppelspitzen(slug, gremien):
    out = []
    for g in gremien:
        if g.get("art") != "Fraktion/Gruppe" or g.get("name") in DOPPELSPITZEN.get(slug, ()):
            continue
        vorsitz = [m for m in g.get("mitglieder") or []
                   if (a := aemter.amt(m.get("rolle"), "Fraktion/Gruppe"))
                   and a["rang"] == aemter.RANG_FRAKTIONSVORSITZ]
        if len(vorsitz) > 1:
            out.append(g.get("name"))
    return sorted(out)


def dubletten(profile) -> dict:
    """{slug: [Name]}: dieselbe Person als zwei Profile, wo `person_merge` sie
    zusammenführen müsste (gleicher Name, gleiche Partei-Wurzel, dieselbe oder
    eine Kommune in der anderen). Zugeschrieben wird die innere Kommune.
    Nachbargemeinden bleiben zwei Menschen.

    Das ist ein Regressionswächter für `person_merge.merge_persons` (Regel 2b),
    kein Detektor für einen fehlenden `LIEGT_IN`-Eintrag: ohne ihn gelten die
    Kommunen als nicht verschachtelt, und die Dublette bleibt hier unsichtbar.
    Den Eintrag erzwingt `test_person_merge::test_jede_kommune_liegt_in_oder_ist_bewusst_ohne_kreis`."""
    je_name = {}
    for p in profile:
        slugs = {q.get("slug") for q in p.get("quellen") or [] if q.get("slug")}
        wurzeln = {person_merge.partei_wurzel(f)
                   for f in (p.get("fraktionen") or []) + (p.get("parteien") or [])} - {None}
        je_name.setdefault(person_merge.normalize_name(p.get("name") or ""), []).append(
            (p.get("canonical_id"), p.get("name"), slugs, wurzeln))
    out = {}
    for eintraege in je_name.values():
        for i, (cid_a, name, slugs_a, wz_a) in enumerate(eintraege):
            for cid_b, _, slugs_b, wz_b in eintraege[i + 1:]:
                if cid_a == cid_b or not (wz_a & wz_b):
                    continue
                for a in slugs_a:
                    for b in slugs_b:
                        if a == b or person_merge._verschachtelt(a, b):
                            innen = b if a in person_merge._ahnen(b) else a
                            out.setdefault(innen, set()).add(name)
    return {s: sorted(n) for s, n in out.items()}


# Eine Körperschaft, die andere im selben Portal umschließt: der Samtgemeinderat
# neben dem Rat einer Mitgliedsgemeinde ist kein Widerspruch.
_UMSCHLIESSEND = re.compile(r"^(samtgemeinde|amt|kreis|landkreis)\b", re.I)


def _nebeneinander(a, b) -> bool:
    """Zwei Ratssitze (slug, kommune), die nicht ineinander liegen."""
    (slug_a, k_a), (slug_b, k_b) = a, b
    if slug_a != slug_b:
        return not person_merge._verschachtelt(slug_a, slug_b)
    return bool(k_a and k_b and k_a != k_b
                and not _UMSCHLIESSEND.match(k_a) and not _UMSCHLIESSEND.match(k_b))


def rat_doppelt(profile) -> dict:
    """{slug: [Name]}: Personen mit laufendem Ratsmandat in zwei Kommunen, die
    nicht ineinander liegen. Gewählt wird man nur, wo man wohnt; zwei Räte
    nebeneinander heißen, dass `person_merge` zwei Menschen zu einem gemacht
    hat (Gegenstück zu `dubletten`) oder der Kommune-Split eines Amts eine
    Person an jede Gemeindevertretung hängt. Zugeschrieben wird jede
    beteiligte Kommune."""
    out = {}
    for p in profile:
        sitze = sorted({(m.get("slug"), m.get("kommune"))
                        for m in p.get("mitgliedschaften") or []
                        if m.get("gremium_art") == "Rat" and m.get("aktuell") and m.get("slug")
                        and _mit_mandat(m.get("rolle"))},
                       key=str)
        for i, a in enumerate(sitze):
            for b in sitze[i + 1:]:
                if _nebeneinander(a, b):
                    for slug in (a[0], b[0]):
                        out.setdefault(slug, set()).add(p.get("name"))
    return {s: sorted(n) for s, n in out.items()}


# Der hauptamtliche Amtsdirektor steht in manchen Amtsportalen in JEDER
# Gemeindevertretung seiner Gemeinden (gr020 ohne Personenlink). Er ist
# Verwaltung des Amtes; das Spitzenamt zählt er im Profil, nicht als Mandat
# in einer Gemeinde.
_AMTSDIREKTOR = re.compile(r"amtsdirektor", re.I)


def _mit_mandat(rolle) -> bool:
    if _AMTSDIREKTOR.search(rolle or ""):
        return False
    if not _OHNE_MANDAT.match(rolle or ""):
        return True
    a = aemter.amt(rolle, "Rat")
    return bool(a and a["rang"] == aemter.RANG_SPITZE)


def _raete(gremien):
    return [g for g in gremien if g.get("art") == "Rat" and not g.get("aufgeloest")]


def messe_slug(slug, gremien, profile, dubletten_je_slug=None, rat_doppelt_je_slug=None) -> dict:
    raete = _raete(gremien)
    ohne = RAETE_OHNE_FRAKTION.get(slug, set())

    def mitglieder(rs):
        return [m for g in rs for m in g.get("mitglieder") or [] if _mit_mandat(m.get("rolle"))]

    alle = mitglieder(raete)
    quote = mitglieder([g for g in raete if not ({g.get("name"), g.get("kommune")} & ohne)
                        and not _GEMEINDEVERSAMMLUNG.search(g.get("name") or "")])
    return {"zaehlung": ZAEHLUNG,
            "raete": len(raete),
            "rat_mitglieder": len(alle),
            "rat_mit_fraktion": sum(1 for m in alle if m.get("fraktion")),
            "quote_mitglieder": len(quote),
            "quote_mit_fraktion": sum(1 for m in quote if m.get("fraktion")),
            "mehr_koerperschaften": _mehr_koerperschaften(gremien),
            "spitze": _spitze(slug, profile),
            "namen": _namen_auffaellig(gremien),
            "doppelspitzen": _doppelspitzen(slug, gremien),
            "dubletten": (dubletten_je_slug or {}).get(slug, []),
            "rat_doppelt": (rat_doppelt_je_slug or {}).get(slug, [])}


def messe(slugs, gremien_json: dict, profile: list) -> dict:
    """{slug: Messung} für JEDE Kommune, auch die ohne einen Datensatz: sie
    ist der wichtigste Fall (Muster `paritaet.messe`)."""
    doppelt, zwei_raete = dubletten(profile), rat_doppelt(profile)
    return {s: messe_slug(s, gremien_json.get(s) or [], profile, doppelt, zwei_raete)
            for s in slugs}


def befunde(slug, messung: dict, grenzen: set) -> list:
    """Die gebrochenen Invarianten als sortierte Schlüssel. Was die Quelle
    nachweislich nicht führt (`grenzen`), ist kein Befund."""
    out = []
    if not messung["raete"]:
        out.append("rat_fehlt")
    if not messung["spitze"]:
        if "spitzenamt" not in grenzen:
            out.append("spitzenamt_fehlt")
    elif len(messung["spitze"]) > 1 and not messung["mehr_koerperschaften"]:
        out.append("spitzenamt_mehrfach")
    n = messung["quote_mitglieder"]
    if (n >= RAT_MIN_FUER_QUOTE and "fraktionen" not in grenzen
            and messung["quote_mit_fraktion"] / n < FRAKTION_QUOTE_MIN):
        out.append("fraktion_quote")
    out += [f"name:{n}" for n in messung["namen"]]
    out += [f"doppelspitze:{g}" for g in messung["doppelspitzen"]]
    out += [f"dublette:{n}" for n in messung["dubletten"]]
    # `.get`: ein Stand von vor dieser Invariante kennt das Feld nicht.
    out += [f"rat_doppelt:{n}" for n in messung.get("rat_doppelt") or []
            if n not in RAT_DOPPELT_BELEGT.get(slug, ())]
    return sorted(out)


# Einbruch gegen den letzten Lauf, auch über den absoluten Schwellen: eine
# Quote von 0,9 auf 0,6 ist kein Normalfall, und ein Rat, der von einem Lauf
# zum nächsten um ein Fünftel wächst, hat meist beendete Mitgliedschaften als
# laufend gelesen. Nachrücker bewegen die Zahl um ein, zwei Köpfe.

FRAKTION_EINBRUCH = 0.25
RAT_SPRUNG = 0.2
RAT_SPRUNG_MIN = 3


def _quote(m):
    n = m.get("quote_mitglieder") or 0
    return m.get("quote_mit_fraktion", 0) / n if n >= RAT_MIN_FUER_QUOTE else None


def vergleiche(alt: dict, messung: dict, befunde_neu: list) -> list:
    """Was seit dem letzten Lauf NEU bricht, als sortierte Schlüssel.

    Ohne letzten Lauf (`alt` None) nichts: der erste Lauf legt den Ausgangs-
    stand an, sonst mailte er jeden bekannten Bruch auf einmal."""
    if not alt:
        return []
    out = set(befunde_neu) - set(alt.get("befunde") or [])
    if (alt.get("messung") or {}).get("zaehlung") != messung.get("zaehlung"):
        return sorted(out)
    vorher, jetzt = _quote(alt.get("messung") or {}), _quote(messung)
    if vorher is not None and jetzt is not None and vorher - jetzt >= FRAKTION_EINBRUCH:
        out.add("fraktion_einbruch")
    n_alt = (alt.get("messung") or {}).get("rat_mitglieder") or 0
    if n_alt and abs(messung["rat_mitglieder"] - n_alt) >= max(RAT_SPRUNG_MIN, RAT_SPRUNG * n_alt):
        out.add("rat_sprung")
    return sorted(out)


def zurueckzuhalten(alt, befunde_neu) -> list:
    """Die Halte-Befunde, die gegen den letzten Stand NEU sind. Ohne gemessenen
    letzten Stand nichts: dann fehlt der Vergleich, und der Lauf schreibt."""
    if not alt or not alt.get("messung"):
        return []
    return sorted(set(befunde_neu) & set(HALTE_BEFUNDE) - set(alt.get("befunde") or []))


def freigegeben(slug, env=None) -> bool:
    """`ABDECKUNG_FREIGABE` (Kommaliste oder `alle`): diese Kommunen werden nie
    gehalten. Für einen legitimen Wegfall, etwa ein nach der Wahl unbesetztes
    Bürgermeisteramt, als Env EINER Execution (`gcloud run jobs execute …
    --update-env-vars`, nie dauerhaft am Job): der Lauf schreibt den frischen
    Stand, der Wächter meldet ihn einmal, danach ist er der Ausgangsstand."""
    import os
    werte = {w.strip() for w in (os.environ.get("ABDECKUNG_FREIGABE", "") if env is None
                                  else env).split(",") if w.strip()}
    return "alle" in werte or slug in werte


def ist_voll_lauf(slugs, ausgelassen=(), alle=None) -> bool:
    """Deckt der Lauf (plus bewusst ausgelassene) alle Kommunen? Ein Teil-Lauf
    sieht nur einen Teil der Profile."""
    if alle is None:
        from scrape_stammdaten import ALL_SLUGS as alle
    return set(alle) <= set(slugs) | set(ausgelassen)


# ---------------------------------------------------------------------------
# Netz-Schale: der Wächter nach dem wöchentlichen Personen-Lauf
# ---------------------------------------------------------------------------
def _beschreibe(key, m, alt_m):
    art, _, wert = key.partition(":")
    vorher = alt_m or {}
    if art == "rat_fehlt":
        return "kein Gremium der Art „Rat“ (Rat, Gemeindevertretung, Kreistag …)"
    if art == "spitzenamt_fehlt":
        return "kein Bürgermeister bzw. Landrat unter den laufenden Ämtern"
    if art == "spitzenamt_mehrfach":
        return f"{len(m['spitze'])} Spitzenämter: {', '.join(m['spitze'])}"
    if art in ("fraktion_quote", "fraktion_einbruch"):
        text = f"Ratsmitglieder mit Fraktion {m['quote_mit_fraktion']} von {m['quote_mitglieder']}"
        if vorher.get("quote_mitglieder"):
            text += (f", voriger Lauf {vorher['quote_mit_fraktion']} "
                     f"von {vorher['quote_mitglieder']}")
        return text
    if art == "rat_sprung":
        return (f"Rat mit {m['rat_mitglieder']} Mitgliedern, "
                f"voriger Lauf {vorher.get('rat_mitglieder')}")
    if art == "name":
        return f"Name mit Amt oder Komma: „{wert}“"
    if art == "doppelspitze":
        return f"zwei Fraktionsvorsitze in „{wert}“"
    if art == "dublette":
        return f"„{wert}“ steht als zwei Profile da (Kreis und Gemeinde)"
    if art == "rat_doppelt":
        return f"„{wert}“ sitzt im Rat zweier Kommunen, die nicht ineinander liegen"
    return key


def _text(alarme, namen, run_ts):
    zeilen = [
        f"Diese Kommunen brechen seit dem Personen-Lauf vom {run_ts} eine Invariante,",
        "die beim vorigen Lauf noch galt. Der Lauf selbst war gesund; verdächtig ist",
        "die Quelle oder der Parser (docs/abdeckung-pruefen.md).",
        "",
    ]
    for slug, keys, m, alt_m in alarme:
        zeilen.append(f"  {namen.get(slug, slug)} ({slug}):")
        zeilen += [f"      {_beschreibe(k, m, alt_m)}" for k in keys]
    zeilen += [
        "",
        "Nächster Schritt: die Rohseite der Kommune im RIS öffnen und die Angabe suchen.",
        "Führt die Quelle sie nicht, gehört der Beleg nach paritaet.QUELLENGRENZEN bzw.",
        "abdeckung.DOPPELSPITZEN bzw. abdeckung.RAT_DOPPELT_BELEGT. Messung wiederholen: ./.venv/bin/python abdeckung.py --slug <slug>",
    ]
    return "\n".join(zeilen)


def halte_pruefen(s3, slugs, gremien_json, profile, env=None) -> dict:
    """{slug: {"befunde", "messung"}} für die Kommunen, deren frischer Stand
    gegen `data/abdeckung-stand.json` NEU Rat oder Spitzenamt verliert
    (`HALTE_BEFUNDE`). Liest nur. Wirft nie: bei jedem Fehler {}, dann schreibt
    der Lauf wie bisher, und der Wächter meldet nach dem Write."""
    try:
        alt_je = (s3util.get_json(s3, STAND_KEY, default={}) or {}).get("slugs") or {}
        messungen = messe(slugs, gremien_json, profile)
        out = {}
        for slug in slugs:
            if freigegeben(slug, env):
                continue
            m = messungen[slug]
            keys = zurueckzuhalten(alt_je.get(slug), befunde(slug, m, _grenzen(slug)))
            if keys:
                print(f"[abdeckung] HALTEN {slug}: {', '.join(keys)}", flush=True)
                out[slug] = {"befunde": keys, "messung": m}
        return out
    except Exception as ex:                             # noqa: BLE001
        print(f"[abdeckung] WARN halte_pruefen(): {ex!r}", flush=True)
        return {}


def _halte_text(gehalten, staende, namen, run_ts, marker_je):
    from datetime import date, timedelta

    import stammdaten_stand
    zeilen = [
        f"Der Personen-Lauf vom {run_ts} hat diese Kommunen NICHT neu geschrieben, weil",
        "ihnen gegenüber dem letzten Lauf der Rat oder das Spitzenamt fehlt. Live bleibt",
        "ihr letzter guter Stand.",
        "",
    ]
    for slug, g in sorted(gehalten.items()):
        stand_ts = (staende.get(slug) or {}).get("run_ts")
        seit = (marker_je.get(slug) or {}).get("seit") or run_ts
        frist = ""
        if stand_ts:
            frist = (date.fromisoformat(stand_ts[:10])
                     + timedelta(days=stammdaten_stand.MAX_TAGE)).isoformat()
        zeilen.append(f"  {namen.get(slug, slug)} ({slug}): gehalten seit {seit}, "
                      f"live bleibt der Stand vom {stand_ts or '?'}"
                      + (f", längstens bis {frist}" if frist else ""))
        zeilen += [f"      {_beschreibe(k, g['messung'], None)}" for k in g["befunde"]]
    zeilen += [
        "",
        "Nächster Schritt: die Rohseite der Kommune im RIS öffnen. Fehlt die Angabe dort",
        "wirklich (Rat umbenannt, Amt unbesetzt), gibt ein Einmal-Lauf den frischen Stand frei:",
        "  gcloud run jobs execute ratsmonitor-personen --region europe-west3 --update-env-vars ABDECKUNG_FREIGABE=<slug>",
        "Sonst ist es der Parser: Befunde im Log „[abdeckung] HALTEN“ der Execution. Nach der",
        "Frist geht der frische Stand live, und der Abdeckungs-Wächter meldet ihn.",
    ]
    return "\n".join(zeilen)


def halte_melden(s3, gehalten: dict, staende: dict, namen: dict, run_ts, *, to=None) -> bool:
    """Mailt EINMAL je neuem oder verschärftem Halt und merkt ihn in
    `data/abdeckung-stand.json` (`zurueckgehalten`: seit, run_ts, befunde).
    Die gesunde Messung bleibt der Ausgangsstand. Nicht zugestellt: kein
    Marker, der nächste Lauf mailt erneut. Wirft nie; Rückgabe: zugestellt."""
    try:
        alt_je = (s3util.get_json(s3, STAND_KEY, default={}) or {}).get("slugs") or {}
        marker_je = {s: (alt_je.get(s) or {}).get("zurueckgehalten") for s in gehalten}
        neu = {s: g for s, g in gehalten.items()
               if set(g["befunde"]) - set((marker_je.get(s) or {}).get("befunde") or [])}
        zugestellt = True
        if neu:
            titel = ", ".join(namen.get(s, s) for s in sorted(neu))
            text = _halte_text(neu, staende, namen, run_ts, marker_je)
            print(f"[abdeckung] ALTER STAND GEHALTEN: {titel}", flush=True)
            zugestellt = _send(to or ALERT_TO, f"Ratsmonitor: alter Stand gehalten: {titel}",
                               "<pre>" + html.escape(text) + "</pre>", text)

        def markieren(alt):
            alt = alt or {}
            slugs_alt = dict(alt.get("slugs") or {})
            for slug, g in gehalten.items():
                if slug in neu and not zugestellt:
                    continue
                eintrag = dict(slugs_alt.get(slug) or {})
                vorher = eintrag.get("zurueckgehalten") or {}
                eintrag["zurueckgehalten"] = {"seit": vorher.get("seit") or run_ts,
                                              "run_ts": run_ts, "befunde": g["befunde"]}
                slugs_alt[slug] = eintrag
            return {**alt, "v": 1, "slugs": slugs_alt}

        s3util.cas_update(s3, STAND_KEY, markieren, default={}, cache_control="no-store")
        return zugestellt
    except Exception as ex:                             # noqa: BLE001
        print(f"[abdeckung] WARN halte_melden(): {ex!r}", flush=True)
        return False


def _grenzen(slug):
    import paritaet
    return set(paritaet.QUELLENGRENZEN.get(slug, ()))


def _namen(profile):
    return {q.get("slug"): q.get("stadt") for p in profile for q in p.get("quellen") or []
            if q.get("slug") and q.get("stadt")}


def waechter(s3, profile, slugs, run_ts, *, ausgelassen=(), alle=None, to=None,
             zurueckgehalten=()) -> int:
    """Misst nach dem Personen-Lauf jede Kommune, mailt EINMAL alles, was seit
    dem letzten Lauf neu bricht, und schreibt den Stand fort.

    Meldet per Mail, nie per Deadman: der Lauf war gesund, gebrochen ist die
    Abdeckung (Muster Leerlauf-/Laufzeit-Wächter, docs/alarme.md). Wirft nie.
    Rückgabe: Zahl der gemeldeten Kommunen.

    Nur ein Voll-Lauf misst (`slugs` plus bewusst `ausgelassen` decken `alle`
    Kommunen): ein Teil-Lauf sieht nur einen Teil der Profile, Dubletten
    verschwänden aus dem Stand und kämen im nächsten Voll-Lauf als neu zurück."""
    try:
        if not ist_voll_lauf(slugs, ausgelassen, alle):
            print("[abdeckung] Teil-Lauf, Abdeckung nicht gemessen", flush=True)
            return 0
        # Ein gesperrtes Portal (portal_sperre) hat keinen Rat, weil es
        # gesperrt ist, nicht weil der Parser bricht: nicht messen, der alte
        # Stand bleibt, bis die Sperre fällt.
        import portal_sperre
        gesperrt = set(portal_sperre.laden(s3))
        slugs = [s for s in slugs if s not in gesperrt]
        # Eine gehaltene Kommune (`halte_pruefen`) veröffentlicht ihren alten
        # Stand; ihr Eintrag behält die gesunde Messung samt Halte-Marker.
        slugs = [s for s in slugs if s not in set(zurueckgehalten)]
        gremien_json = s3util.get_json(s3, "data/gremien.json", default={}) or {}
        messungen = messe(slugs, gremien_json, profile)
        stand = s3util.get_json(s3, STAND_KEY, default={}) or {}
        alt_je = stand.get("slugs") or {}
        neu_je, alarme = {}, []
        for slug in slugs:
            m = messungen[slug]
            b = befunde(slug, m, _grenzen(slug))
            neu_je[slug] = {"run_ts": run_ts, "messung": m, "befunde": b}
            alt = alt_je.get(slug)
            keys = vergleiche(alt, m, b) if alt and alt.get("messung") else []
            if keys:
                alarme.append((slug, keys, m, alt["messung"]))
        print(f"[abdeckung] {len(slugs)} Kommunen gemessen, "
              f"{len(alarme)} mit neuem Bruch", flush=True)
        zugestellt = True
        if alarme:
            namen = _namen(profile)
            titel = ", ".join(namen.get(a[0], a[0]) for a in alarme)
            text = _text(alarme, namen, run_ts)
            print(f"[abdeckung] NEU GEBROCHEN: {titel}", flush=True)
            zugestellt = _send(to or ALERT_TO, f"Ratsmonitor: Abdeckung gebrochen: {titel}",
                               "<pre>" + html.escape(text) + "</pre>", text)
        # Nicht zugestellt: die gemeldeten Kommunen behalten ihren alten Stand,
        # damit der nächste Lauf den Übergang noch einmal sieht.
        halten = set() if zugestellt else {a[0] for a in alarme}

        def fortschreiben(alt):
            alt = alt or {}
            slugs_alt = dict(alt.get("slugs") or {})
            for slug, eintrag in neu_je.items():
                if slug not in halten:
                    slugs_alt[slug] = eintrag
            return {"v": 1, "stand": run_ts, "slugs": slugs_alt}

        s3util.cas_update(s3, STAND_KEY, fortschreiben, default={}, cache_control="no-store")
        return len(alarme)
    except Exception as ex:                             # noqa: BLE001
        print(f"[abdeckung] WARN waechter(): {ex!r}", flush=True)
        return 0


# ---------------------------------------------------------------------------
# CLI: Messung von Hand, über die öffentlichen Artefakte (keine GCS-Rechte nötig)
# ---------------------------------------------------------------------------
def _lade_oeffentlich(workers=48):  # http-konvention: eigener Bucket
    import json
    import urllib.request
    from concurrent.futures import ThreadPoolExecutor

    def hole(key):
        try:
            with urllib.request.urlopen(s3util.cdn_url(key), timeout=60) as r:
                return json.load(r)
        except Exception:                               # noqa: BLE001
            return None

    # Ein gescheiterter Abruf ist ein Abbruch, kein leerer Bestand: sonst
    # stünde jede Kommune als „kein Rat" da.
    gremien_json = hole("data/gremien.json")
    index = hole("data/personen-index.json")
    if not gremien_json or not index:
        raise SystemExit("gremien.json oder personen-index.json nicht lesbar, keine Messung")
    if isinstance(index, dict):
        index = list(index.values())
    with ThreadPoolExecutor(max_workers=workers) as ex:
        profile = [p for p in ex.map(lambda e: hole(f"data/personen/{e['canonical_id']}.json"),
                                     index) if p]
    if len(profile) < 0.99 * len(index):
        raise SystemExit(f"nur {len(profile)} von {len(index)} Profilen lesbar, keine Messung")
    return gremien_json, profile


def _gesperrt_oeffentlich() -> dict:  # http-konvention: eigener Bucket
    import json
    import urllib.request

    import portal_sperre
    try:
        with urllib.request.urlopen(s3util.cdn_url(portal_sperre.KEY), timeout=30) as r:
            stand = json.load(r)
        return stand if isinstance(stand, dict) else {}
    except Exception:                                   # noqa: BLE001
        return {}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Abdeckung je Kommune gegen Invarianten.")
    ap.add_argument("--slug", action="append", dest="slugs", default=None)
    a = ap.parse_args(argv)

    from scrape_stammdaten import ALL_SLUGS
    slugs = a.slugs or list(ALL_SLUGS)
    gremien_json, profile = _lade_oeffentlich()
    gesperrt = _gesperrt_oeffentlich()
    messungen = messe(slugs, gremien_json, profile)
    mit_befund = 0
    for slug in slugs:
        if slug in gesperrt:
            print(f"  {slug:20} Portal gesperrt seit {gesperrt[slug].get('seit', '?')}, "
                  "nicht gemessen")
            continue
        m = messungen[slug]
        grenzen = _grenzen(slug)
        b = befunde(slug, m, grenzen)
        mit_befund += bool(b)
        quote = (f"{m['quote_mit_fraktion']}/{m['quote_mitglieder']}"
                 if m["quote_mitglieder"] else "-")
        print(f"{'!' if b else ' '} {slug:20} Räte {m['raete']:3}  Fraktion {quote:9} "
              f"Spitze {len(m['spitze'])}"
              + (f"  (Quelle: {', '.join(sorted(grenzen & {'spitzenamt', 'fraktionen'}))})"
                 if grenzen & {"spitzenamt", "fraktionen"} else ""))
        for k in b:
            print(f"      {_beschreibe(k, m, None)}")
    print(f"\n{mit_befund} von {len(slugs)} Kommunen mit Befund "
          f"({len(profile)} Profile gelesen). Vorgehen: docs/abdeckung-pruefen.md")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
