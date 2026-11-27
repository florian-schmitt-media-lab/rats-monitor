"""Welche RIS-Rolle ein Amt ist — und wie es heißt.

Die Funktion einer Person steht in den Stammdaten längst da: als `rolle` an der
Mitgliedschaft. Die „Bürgermeisterin" an einer Rats-Mitgliedschaft liegt
längst in der DB, sichtbar war sie nur in der Gremien-Tabelle des Dossiers,
zwischen dreißig Zeilen „Ausschussmitglied". Dieses Modul trennt das Amt vom normalen Sitz, damit
es oben neben den Namen kann.

Vier Dinge, die man dem Code sonst nicht ansieht:

1. **Beobachtet wird die Rolle, nicht das Gremium.** Kein RIS führt ein Feld
   „Amt"; die Funktion steckt in derselben Spalte wie „Ausschussmitglied"
   (OParl `membership.role`, Session „Funktion", ALLRIS mgTable).

2. **Ein blankes „Vorsitz" braucht die Gremienart.** Rund 130 Mitgliedschaften
   tragen nur „Vorsitz"/„Vorsitzende/r" ohne jeden Zusatz. Im Rat ist das der
   Ratsvorsitz, im Ausschuss der Ausschussvorsitz — ohne `gremium_art` wäre
   beides nicht zu unterscheiden, und die Rangfolge wäre geraten.

3. **Stellvertretungen zählen nur beim Spitzenamt.** Ein stellvertretender
   Bürgermeister ist eine Angabe wert; ein stellvertretender Ausschussvorsitz
   ist der Normalfall (allein 38 im Bestand) und wäre Rauschen. Er steht
   weiterhin in der Gremien-Tabelle des Dossiers.

4. **Die Schrägstrichform wird nur aufgelöst, wenn das Geschlecht bekannt ist.**
   „Vorsitzende/r" als Chip neben einem Namen sieht unfertig aus; geraten wird
   deswegen trotzdem nicht — ohne `gender` bleibt die Schreibweise der Quelle.

5. **Schleswig-Holstein hat eigene Wörter für dieselben Ämter.** Der
   Bürgervorsteher ist der Ratsvorsitz, Amtsvorsteher und Amtsdirektor sind
   das Spitzenamt eines Amtes, die Senatorin ein Mitglied des Magistrats.
   „Stadtverordnete/r" und „Gemeindevertreter/in" sind dagegen der NORMALE
   Sitz und ausdrücklich kein Amt, sonst trüge in einer Stadtvertretung jede
   Zeile der Mandatsträgerliste einen Chip.

Reines Modul, netzfrei und ohne DB — die Regel liegt hier und NICHT im Frontend,
sonst driften Dossier, Mandatsträgerliste und Zusammenfassungs-Links wieder
auseinander (dieselbe Lehre wie bei `s3gremien._partei_zusatz`).
"""
import re

# Rangfolge: kleiner = wichtiger. Die Zahl steht mit im Artefakt, damit das
# Frontend „Spitzenamt" von „Ausschussvorsitz" unterscheiden kann, ohne die
# Beschriftung zu interpretieren.
RANG_SPITZE = 1              # (Ober-)Bürgermeister, Landrat, Ortsbürgermeister
RANG_SPITZE_STV = 2          # deren Stellvertretung
RANG_RATSVORSITZ = 3         # Rats-/Kreistagsvorsitz
RANG_FRAKTIONSVORSITZ = 4    # Fraktions-/Gruppenvorsitz, Fraktionssprecher
RANG_AUSSCHUSSVORSITZ = 5    # Ausschussvorsitz und jeder sonstige Gremienvorsitz

# Hauptverwaltungsbeamte und Ortsvorsteher. „Beigeordnete" fehlt bewusst: das
# ist in Niedersachsen ein gewähltes Ratsmitglied im Verwaltungsausschuss, kein
# Amt im Sinne dieser Anzeige (und 76-mal im Bestand).
#
# Schleswig-Holstein bringt zwei eigene Bezeichnungen mit: an der Spitze eines
# AMTES (Gemeindeverband) steht der Amtsvorsteher bzw., wo die Verwaltung
# hauptamtlich geführt wird, der Amtsdirektor. Beide sind dort, was der
# Bürgermeister in der Gemeinde ist.
#
# Bewusst KEIN blankes „vorsteher": das träfe den Bürgervorsteher mit, und der
# ist etwas ganz anderes (s. `_BUERGERVORSTEHER`).
_SPITZE = re.compile(r"bürgermeister|landrat|landrät|ortsvorsteher"
                     r"|amtsvorsteher|amtsdirektor", re.I)

# Der Bürgervorsteher leitet in Schleswig-Holstein die Rats-/Stadtverordneten-
# versammlung — das SH-Wort für den Ratsvorsitz. Er braucht eine eigene Marke,
# weil er weder ein Spitzenamt ist noch das Wort „Vorsitz" enthält; ohne sie
# stünde ein Bürgervorsteher ganz ohne Amt da (live gegen `amt()` geprüft:
# alle SH-Begriffe kamen als None zurück).
# Der Kreispräsident ist dasselbe auf Kreisebene: er leitet den Kreistag
# (Kreistage in Schleswig-Holstein; vor 2026-10-07 stand er ohne Amt da).
_BUERGERVORSTEHER = re.compile(r"bürgervorsteher|kreispräsident", re.I)

# Städte mit Magistratsverfassung (in Schleswig-Holstein möglich): Senatorinnen
# und Senatoren bilden zusammen mit dem Bürgermeister den Magistrat, also die
# Verwaltungsspitze. Sie stehen deshalb auf der Stufe der
# Spitzenamts-Stellvertretung, neben dem Bürgermeister, nicht auf einer Höhe
# mit ihm.
#
# NUR das ausgeschriebene Wort. Abkürzungen wie „Sen." oder „Sen'in" stehen
# VOR dem Namen, und dort putzt sie
# `scrape_stammdaten.clean_person_name` weg; als Chip neben einem Namen wäre
# „Sen'in" unlesbar, und die Spalte „Funktion" derselben Zeile schreibt das
# Amt ohnehin aus.
_SENATOR = re.compile(r"\bsenator(?:in)?\b", re.I)

# Ein ABGELEGTES Amt ist keines. `_SPITZE` matcht als Substring, deshalb schlägt
# es auch bei „Altbürgermeister" an, und „Bürgermeister a. D. Hans Meyer" ergäbe
# den verstümmelten Chip „Bürgermeister a." — beides Falschbehauptungen über
# eine reale Person. Das „alt" ist bewusst an die Amtsbezeichnung gebunden:
# ein „Altersvorsitzender" ist ein amtierender Vorsitz.
# Die „Alt-"-Formen müssen einzeln stehen, weil `_SPITZE` und
# `_BUERGERVORSTEHER` als Substring matchen: ohne sie wäre ein
# „Altamtsvorsteher" ein amtierendes Spitzenamt.
# „Vorsitz abgegeben am <Datum>" (SessionNet) ist die
# Übergabe an den Nachfolger, nicht der Vorsitz; „übernommen" bleibt ein Amt.
_EHEMALIG = re.compile(r"\ba\.\s?d\.|\behem(?:alig(?:e[rns]?)?)?\.?\s|"
                       r"\balt(?:orts)?(?:bürgermeister|bürgervorsteher"
                       r"|amtsvorsteher|amtsdirektor)|\baltlandrat|\babgegeben\b", re.I)

# „stellv.", „stv.", „1. Stellv.", „1.stellv." (ein Kreisportal, ohne Leerzeichen)
# und die ausgeschriebene Form.
# Die Stellvertretung steht nicht immer vorn („Gremienmitglied (Stellv.
# Vorsitz)", „Stadtverordnete/r / 2. stellv. Vorsitzende/r") und nicht immer als
# „stellv." („stell.", „stellvertr."): jede dieser Abkürzungen am Wortanfang zählt.
# Eine Ordnungszahl ab 2 davor ist die Vertretung („2. Vorsitzender"), die 1.
# nicht: „1. Vorsitzender" führt den Vorsitz.
_STV = re.compile(r"^(stellv|stv|st\.?v)[\. ]|^(?:[2-9]|II|III|IV)\.\s|"
                  r"(?<![a-zäöüß])(stellv|stell\.|stv\b|st\.\s?v\.)", re.I)

# Sitzkategorie statt Amtsbezeichnung: Bad Essen schreibt die Einwohnerklasse
# des Ortsteils in dieselbe Spalte („Ortsbürgermeister/in bis 2500").
_SITZKATEGORIE = re.compile(r"\s+(bis|ab)\s+\d+$", re.I)

# Schrägstrich-/Sternform am Wortende („Vorsitzende/r", „Bürgermeister*in").
_PAARFORM = re.compile(r"^(.+?)[/*](r|in)$", re.I)

# Gremienarten, deren blanker „Vorsitz" der Ratsvorsitz ist bzw. der
# Fraktionsvorsitz. Alles Übrige (Ausschuss, Verwaltungsausschuss, Sonstige,
# Bürgerforum, unbekannt) fällt auf den Ausschussvorsitz.
_ART_RATSVORSITZ = {"Rat", "Ortsrat"}
_ART_FRAKTIONSVORSITZ = {"Fraktion/Gruppe"}


def _beschriftung(teil: str, gender) -> str:
    """Die Rolle, wie sie neben einem Namen stehen kann."""
    text = _SITZKATEGORIE.sub("", teil.strip())
    m = _PAARFORM.match(text)
    if not m or gender not in ("female", "male"):
        return text
    stamm, endung = m.group(1), m.group(2).lower()
    if endung == "r":
        return stamm + "r" if gender == "male" else stamm
    return stamm + "in" if gender == "female" else stamm


def _rang(teil: str, gremium_art):
    """`(rang, generisch)` einer EINZELNEN Rollenangabe; rang 0 = kein Amt.

    `generisch` heißt: die Rolle sagt nicht selbst, WO sie gilt („Vorsitz",
    „Vorsitzende/r"). Nur dann wird sie über die Gremienart eingeordnet — und
    nur dann braucht die Anzeige den Gremiumsnamen dazu."""
    low = teil.lower()
    if _EHEMALIG.search(teil):
        return 0, False
    if re.search(r"verein(?:s|e)?\b", low):   # nicht „Vereinigte Liste"
        # „Vorsitzender des Museumsvereins", „Vorsitzende Kulturverein e.V.":
        # der Verein, für den die Person im Gremium sitzt, nicht das Gremium.
        # Ein Verein hat in keinem RIS ein Amt.
        return 0, False
    stellvertretend = bool(_STV.search(teil))
    if _SPITZE.search(low):
        return (RANG_SPITZE_STV if stellvertretend else RANG_SPITZE), False
    if _SENATOR.search(low):
        # Regel 3 des Moduls: eine Stellvertretung zählt nur beim Spitzenamt.
        return (0 if stellvertretend else RANG_SPITZE_STV), False
    if _BUERGERVORSTEHER.search(low):
        return (0 if stellvertretend else RANG_RATSVORSITZ), False
    # „Fraktionssprecher" ist der Fraktionsvorsitz unter anderem Namen und
    # trägt das Wort „Vorsitz" nicht.
    sprecher = re.search(r"fraktionssprecher|gruppensprecher", low)
    if "vorsitz" not in low and not sprecher:
        return 0, False
    if stellvertretend:
        return 0, False
    if "ratsvorsitz" in low or "kreistag" in low:
        return RANG_RATSVORSITZ, False
    if sprecher or re.search(r"fraktionsvorsitz|gruppenvorsitz", low):
        return RANG_FRAKTIONSVORSITZ, False
    if "ausschussvorsitz" in low:
        return RANG_AUSSCHUSSVORSITZ, False
    if gremium_art in _ART_RATSVORSITZ:
        return RANG_RATSVORSITZ, True
    if gremium_art in _ART_FRAKTIONSVORSITZ:
        return RANG_FRAKTIONSVORSITZ, True
    return RANG_AUSSCHUSSVORSITZ, True


# Wer als Gast oder beratendes Mitglied im Gremium sitzt, führt dort keinen
# Vorsitz: „Gast, Vorsitzender Sportverein" und „Beratendes Mitglied,
# Vorsitzende Schulelternrat" nennen den Verein bzw. Beirat,
# den die Person draußen leitet. Ein Spitzenamt bleibt davon unberührt, ein
# Bürgermeister als Gast ist Bürgermeister. Den Vereinsvorsitz eines
# ordentlichen Mitglieds („Vorsitzender des Museumsvereins") fängt `_rang`.
_EXTERN = re.compile(r"^(gast|beratende[sr]?\s+mitglied)$", re.I)


def _extern(rolle) -> bool:
    return any(_EXTERN.search(t.strip()) for t in rollen(rolle))


# Eine Aufzählung im Amt („Ortsbürgermeister der Ortsteile Dietrichsfeld,
# Pfalzdorf und Plaggenburg", Aurich) teilt dasselbe Komma wie die Rollenliste.
# Offen ist sie nach einem Ortsteil-Plural, solange noch kein „und" kam.
# Hinter dem Plural muss ein Name stehen: „Vertreter der Städte und Gemeinden,
# Vorsitzender" endet auf dem Plural und ist keine offene Aufzählung.
_AUFZAEHLUNG_OFFEN = re.compile(
    r"\b(?:Ortsteile|Ortschaften|Stadtteile|Bauerschaften|Gemeinden)\s+\S(?!.*\bund\b)")


def rollen(rolle) -> list:
    """Die Rollen einer Zelle, am Komma getrennt, Aufzählungen im Amt ganz."""
    out = []
    for teil in (rolle or "").split(","):
        if out and _AUFZAEHLUNG_OFFEN.search(out[-1]):
            out[-1] += "," + teil
        else:
            out.append(teil)
    return out


def amt(rolle, gremium_art=None, gender=None):
    """`{"rang", "amt"}` — oder None, wenn die Rolle der normale Sitz ist.

    Mehrere Rollen in einer Zelle sind der Normalfall: `s3gremien` fasst sie
    kommagetrennt zusammen („Mitglied, Ortsbürgermeister"), und einzelne RIS
    liefern sie schon so. Es gewinnt die wichtigste."""
    best = None
    extern = _extern(rolle)
    for roh in rollen(rolle):
        # Gestrippt, BEVOR der Rang bestimmt wird: `_STV` verankert "stellv."
        # am Wortanfang, und `s3gremien` fügt Rollen mit ", " zusammen — mit
        # führendem Leerzeichen würde aus dem stellvertretenden Bürgermeister
        # der Bürgermeister.
        teil = roh.strip()
        if not teil:
            continue
        rang, generisch = _rang(teil, gremium_art)
        if extern and rang >= RANG_RATSVORSITZ:
            continue
        # Bei GLEICHEM Rang gewinnt die benannte Rolle vor der generischen:
        # Ein Bürgervorsteher steht in derselben Zelle wie das blanke

        # „Vorsitzender" der Spalte „Art der Mitarbeit", und beide sind der
        # Ratsvorsitz. „Bürgervorsteher" sagt, WELCHER Vorsitz das ist.
        if rang and (best is None or (rang, generisch) < (best[0], best[2])):
            best = (rang, teil, generisch)
    if best is None:
        return None
    return {"rang": best[0], "amt": _beschriftung(best[1], gender),
            "generisch": best[2]}


# Anrede am Namensanfang; das Amt steht dahinter („Herr Bürgermeister Erich
# Bollmann").
_ANREDE_VORN = re.compile(r"^(?:herr|frau)\s+", re.I)


def amt_aus_name(name: str, bis_rang: int = None):
    """Das Amt, das im NAMEN steckt — „Bürgermeisterin Dagmar Bahlo".

    Georgsmarienhütte führt es nirgends sonst: die Spalte sagt „Ordentliches
    Mitglied", über der Zeile steht „Mitglieder". Erkannt wird nur ein
    SPITZENAMT: ein „Vorsitzender Meyer" gibt es in den Quellen nicht, und die
    Vorsitze stehen ohnehin in den Spalten.

    Es müssen mindestens zwei Namensbestandteile übrig bleiben — sonst wäre
    „Bürgermeister" selbst der ganze Name, und das ist ein unbesetzter Sitz
    (dieselbe Grenze wie `person_merge.ist_platzhalter`)."""
    roh = _ANREDE_VORN.sub("", (name or "").strip())
    # Geprüft wird der GANZE Name, nicht nur der Kandidat: „Bürgermeister a. D.
    # Hans Meyer" trüge sonst „Bürgermeister", weil das „a. D." erst dahinter steht.
    if _EHEMALIG.search(roh):
        return None
    teile = roh.split()
    # Das Amtswort als GANZES Token, davor nur Zusätze wie „1. stellv.":
    # per Teilstring ergab „Bürgermeisterin Dagmar Maria Bahlo" das Amt
    # „Bürgermeisterin Dagmar".
    for i, t in enumerate(teile):
        if not _AMTSWORT.fullmatch(t):
            if _AMT_ZUSATZ.fullmatch(t):
                continue
            return None
        if len(teile) - (i + 1) < 2:
            return None
        kand = " ".join(teile[:i + 1])
        a = amt(kand)
        # Der Ratsvorsitz („Ratsvorsitzende Manuela Mohr“, Sande) nur auf
        # Anfrage: der Name gilt in jedem Gremium der Person, der Vorsitz nur im Rat.
        return kand if a and a["rang"] <= (bis_rang or RANG_SPITZE_STV) else None
    return None


# Das Amtswort darf zusammengesetzt sein („Samtgemeindebürgermeister",
# „Bürgermeister/in"), aber kein Doppelname („Bürgermeister-Meyer").
_AMTSWORT = re.compile(r"[^\W\d_]*(?:bürgermeister|landrat|landrät|vorsteher|amtsdirektor"
                       r"|ratsvorsitzende)"
                       r"[^\W\d_]*(?:/[^\W\d_]*)?", re.I)
_AMT_ZUSATZ = re.compile(r"\d\.|(?:\d\.)?(?:stellv\.?|stv\.?)|stellvertretende[rn]?"
                         r"|erste[rn]?|zweite[rn]?|dritte[rn]?", re.I)


def ist_vorsitz(rolle, gremium_art=None) -> bool:
    """Führt diese Rolle den VORSITZ DIESES Gremiums?

    Nicht dasselbe wie „irgendein Vorsitz": seit die Adapter mehrere Angaben in
    eine Rolle schreiben („Ratsmitglied, Fraktionsvorsitzender der CDU"), würde
    ein Substring-Test auf „vorsitz" den Fraktionsvorsitzenden zum Vorsitzenden
    des RATES machen. Es zählt nur, was zur Art des Gremiums passt: im Rat der
    Ratsvorsitz, in der Fraktion der Fraktionsvorsitz, sonst der Ausschuss-
    bzw. sonstige Gremienvorsitz. Stellvertretungen zählen nie (s. `_rang`)."""
    ist_fraktion = gremium_art in _ART_FRAKTIONSVORSITZ
    if _extern(rolle):
        return False
    for teil in rollen(rolle):
        teil = teil.strip()
        if not teil:
            continue
        rang, generisch = _rang(teil, gremium_art)
        if rang < RANG_RATSVORSITZ:
            continue  # kein Amt oder ein Spitzenamt — beides ist kein Vorsitz
        # Ausgeschlossen wird genau EIN Fall: ein AUSDRÜCKLICHER Fraktions-
        # oder Gruppenvorsitz in einem Gremium, das keine Fraktion ist. Nur der
        # entsteht neu, seit die Adapter mehrere Angaben in eine Rolle
        # schreiben. Alles andere bleibt, wie es war — auch der „Vorsitzende des
        # Kreistages", den der Landkreis als Gremienart „Sonstige" führt.
        if rang == RANG_FRAKTIONSVORSITZ and not generisch and not ist_fraktion:
            continue
        return True
    return False


_VERBAND = re.compile(r"verband", re.I)


_BUERGERMEISTER = re.compile(r"^(?!orts)\w*bürgermeister", re.I)


def buergermeister_runden(mits_je_person: dict) -> set:
    """Gremien-IDs, in denen mindestens zwei Personen als Bürgermeister sitzen,
    außer dem Rat: interkommunale Runden (Schulverband, Lenkungsgruppe
    insulares Amt in der Gemeinde Sylt). Nur Bürgermeister: im Amtsausschuss
    sitzen Amtsdirektorin und Amtsvorsteher zu Recht nebeneinander."""
    je_gremium = {}
    for pid, mits in mits_je_person.items():
        for m in mits:
            if not m.get("aktuell") or m.get("gremium_art") == "Rat":
                continue
            a = amt(m.get("rolle"), m.get("gremium_art"))
            if a and a["rang"] == RANG_SPITZE and _BUERGERMEISTER.search(a["amt"]):
                je_gremium.setdefault(m.get("gremium_id"), set()).add(pid)
    return {g for g, personen in je_gremium.items() if len(personen) >= 2}


def aus_mitgliedschaften(mits, gender=None, runden=frozenset()) -> list:
    """Die Ämter einer Person aus ihren LAUFENDEN Mitgliedschaften.

    Beendete zählen nicht: ein OParl-Portal liefert die Historie über Jahrzehnte
    zurück, und ein längst abgegebenes Amt gehört nicht neben den heutigen Namen.

    Dasselbe Amt steht nur einmal je Kommune — eine Bürgermeisterin steht oft in
    mehreren Gremien mit ihrer Funktion (Rat, Verwaltungsausschuss,
    Fraktionseintrag), das ist eine Angabe und nicht mehrere. `gremium` behält
    dabei das erste Vorkommen; die Anzeige braucht es nur beim Ausschussvorsitz,
    wo das Amt ohne den Ausschussnamen nichts sagt.

    **Ein Verband belegt kein Spitzenamt allein.** Die Verbandsversammlung
    eines kreisweiten Verbandes kann auf dem Portal einer
    Verwaltungsgemeinschaft liegen und die Bürgermeister des ganzen Kreises
    versammeln; jeder stünde danach als Bürgermeister der VG da.

    Ein Bürgermeister-Eintrag an einem Verband sagt nicht, WESSEN Bürgermeister.
    Er zählt nur, wenn dieselbe Kommune das Amt auch außerhalb eines Verbands
    belegt. Dasselbe gilt für `runden` (`buergermeister_runden`): Gremien, in
    denen mehrere Bürgermeister sitzen, ohne dass „Verband" im Namen steht."""
    laufend = [m for m in mits if m.get("aktuell")]

    def fremd(m, a):
        return (bool(_VERBAND.search(m.get("gremium_name") or ""))
                or (m.get("gremium_id") in runden and bool(_BUERGERMEISTER.search(a["amt"]))))

    spitze_belegt = set()
    for m in laufend:
        a = amt(m.get("rolle"), m.get("gremium_art"), gender)
        if a and a["rang"] <= RANG_SPITZE_STV and not fremd(m, a):
            spitze_belegt.add(m.get("stadt"))
    gefunden = {}
    for m in laufend:
        a = amt(m.get("rolle"), m.get("gremium_art"), gender)
        if not a:
            continue
        stadt = m.get("stadt")
        if a["rang"] <= RANG_SPITZE_STV and stadt not in spitze_belegt and fremd(m, a):
            continue
        # Der Gremiumsname steht nur dabei, wo das Amt ohne ihn nichts sagt:
        # beim Ausschussvorsitz (welcher Ausschuss?) und bei einer generischen
        # Rolle ("Vorsitz" — Glandorf hat sieben Ortsraete). "Buergermeisterin"
        # oder "Ratsvorsitzender" brauchen ihn nicht, die Kommune steht daneben.
        gremium = (m.get("gremium_name")
                   if a["generisch"] or a["rang"] == RANG_AUSSCHUSSVORSITZ else None)
        # Das Gremium gehoert in den Schluessel, sonst faellt der zweite
        # Ortsratsvorsitz derselben Person spurlos weg.
        key = (stadt, a["amt"], gremium)
        vorhanden = gefunden.get(key)
        if vorhanden and vorhanden["rang"] <= a["rang"]:
            continue
        gefunden[key] = {"amt": a["amt"], "rang": a["rang"], "stadt": stadt,
                         "slug": m.get("slug"), "gremium": gremium}
    return sorted(gefunden.values(),
                  key=lambda e: (e["rang"], e["stadt"] or "", e["amt"], e["gremium"] or ""))


def je_kommune(liste) -> dict:
    """Pro Kommune das wichtigste Amt — die Form, die in den Index geht.

    Der Index geht komplett an jeden Client und trägt deshalb nur, was Liste und
    Zusammenfassungs-Links brauchen: Beschriftung und Rang, kein Gremium."""
    best = {}
    for e in liste:
        stadt = e.get("stadt")
        if not stadt:
            continue
        cur = best.get(stadt)
        if cur is None or (e["rang"], e["amt"]) < (cur["rang"], cur["amt"]):
            best[stadt] = {"amt": e["amt"], "rang": e["rang"]}
    return best
