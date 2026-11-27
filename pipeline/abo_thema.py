"""Aus dem Satz eines Redakteurs eine Filterregel machen — und sie bändigen.

Der LLM-Teil ist der leichte: ein Aufruf mit dem Prompt aus `abo_prompts`. Der
schwierige Teil ist das, was danach kommt. Modelle liefern zuverlässig
unzuverlässige Regeln: erfundene Portal-Kürzel, Vollformen statt Wortstämmen,
Ein-Buchstaben-Begriffe, leere Gruppen, dreifach dasselbe Wort. Ungeprüft
übernommen ergibt das entweder ein Abo, das nichts findet, oder eines, das
alles findet.

`normalisiere_regel` ist deshalb rein und einzeln getestet: sie ist die
eigentliche Qualitätssicherung des Features.
"""

import collections

import abo_prompts
import abo_regel

# Drei Zeichen sind die Untergrenze, nicht vier: "OGS", "VHS", "BBS" und "Kita"
# sind im Schul- und Sozialressort gängige Kürzel und stehen so in den
# Dokumenten. Gefährlich sind sie nicht, weil Begriffe unter sechs Zeichen nur
# am Wortanfang matchen (siehe abo_regel.term_trifft) - " ogs" schlägt in
# "Prognose" nicht an.
MIN_TERM_LEN = 3
MAX_GRUPPEN = 3
MAX_TERME_JE_GRUPPE = 14

# Deckel für den fortgeschriebenen Themensatz. Er wandert bei JEDEM Urteil in
# den Prompt; ein Modell, das statt eines Satzes einen Aufsatz zurückgibt,
# verteuerte damit jeden einzelnen Aufruf und verwässerte die Prüffrage.
SATZ_MAX = 500


def kommunen_katalog(index: list) -> list:
    """Portale mit den enthaltenen Kommunen — Grundlage der Ortsauflösung.

    Ein Portal kann mehrere Gemeinden führen (Samtgemeinde-Split), deshalb
    reicht der Slug allein dem Modell nicht aus.
    """
    orte = collections.defaultdict(set)
    for rec in index:
        slug = rec.get("slug")
        if not slug:
            continue
        for feld in ("kommune", "stadt"):
            if rec.get(feld):
                orte[slug].add(rec[feld])
    return [{"slug": s, "orte": sorted(orte[s])} for s in sorted(orte)]


def _saubere_terme(terme) -> list:
    """Aufräumen, zu kurze verwerfen, deduplizieren, Reihenfolge erhalten.

    Umlaute bleiben BEWUSST erhalten. Der Substring-Vergleich faltet ohnehin
    beide Seiten (abo_regel.term_trifft), und die Volltextsuche des
    Such-Service faltet anders als wir: ihr FTS5-Tokenizer macht aus "Grün"
    ein "grun", wir machen "gruen". Ein vorgefalteter Term wäre für die
    Kandidatensuche über den Volltext-Index damit unbrauchbar - er fände
    nichts. Die natürliche Schreibweise funktioniert für beide Wege.

    Zusätzlich werden Begriffe entfernt, die ein anderer Begriff derselben
    Gruppe bereits abdeckt: enthält die Gruppe "grundschul", ist
    "grundschulneubau" wirkungslos (der kürzere Stamm matcht ohnehin), bläht
    aber den Prompt und suggeriert Präzision, die es nicht gibt.

    Verglichen wird dabei die GEFALTETE Form (`abo_regel.normalize`), nicht die
    rohe. Sonst überlebt jede Umlaut-Dublette: das Modell liefert zuverlässig
    beide Schreibweisen desselben Begriffs ("am mühlenteich" und "am muehlenteich",
    "tsv lüttdorf" und "tsv luettdorf"), obwohl der Vergleich ohnehin beide
    Seiten faltet - für die Suche ist das derselbe Begriff, in der Anzeige
    stehen zwei Chips, die dasselbe sagen und wie ein Fehler aussehen.
    Übrig bleibt die Fassung MIT Umlaut, und zwar ohne Zusatzregel: die
    Ersatzschreibung ist immer länger, und sortiert wird nach Länge. Das ist
    auch die richtige Wahl - nur die natürliche Schreibweise findet über den
    FTS-Index überhaupt Kandidaten (s.o.).
    """
    sauber = []
    for t in terme or []:
        n = " ".join(str(t or "").lower().split()).strip(" .,;:!?\"'()[]")
        if len(n) >= MIN_TERM_LEN and n not in sauber:
            sauber.append(n)
    sauber.sort(key=len)
    behalten, kerne = [], []
    for t in sauber:
        kern = abo_regel.normalize(t).strip()
        if kern and not any(k in kern for k in kerne):
            behalten.append(t)
            kerne.append(kern)
    return behalten[:MAX_TERME_JE_GRUPPE]


def normalisiere_regel(roh: dict, katalog: list = None) -> dict:
    """Rohe Modellausgabe in eine belastbare Regel überführen."""
    roh = roh or {}
    bekannte = {k["slug"] for k in (katalog or [])}
    slugs = [s for s in (roh.get("slugs") or [])
             if not bekannte or s in bekannte]
    gruppen = []
    for gruppe in roh.get("any_of") or []:
        terme = _saubere_terme(gruppe if isinstance(gruppe, list) else [gruppe])
        if terme:
            gruppen.append(terme)
    # Ausschlüsse dürfen nichts treffen, was die Regel gerade sucht - sonst
    # hebt sich das Abo selbst auf.
    gesucht = {abo_regel.normalize(t).strip() for g in gruppen for t in g}
    ausschluss = [t for t in _saubere_terme(roh.get("not"))
                  if not any(abo_regel.normalize(t).strip() in s
                             or s in abo_regel.normalize(t).strip()
                             for s in gesucht)]
    return {
        "titel": (roh.get("titel") or "").strip()[:80],
        "slugs": sorted(dict.fromkeys(slugs)),
        "orte": _saubere_terme(roh.get("orte")),
        "any_of": gruppen[:MAX_GRUPPEN],
        "not": ausschluss,
        "begruendung": (roh.get("begruendung") or "").strip(),
        "rueckfrage": (roh.get("rueckfrage") or "").strip(),
    }


def fortgeschriebener_satz(alt: str, vorschlag) -> str:
    """Der Themensatz nach einem Änderungswunsch — Vorschlag des Modells oder
    der alte Satz.

    Warum der Rückfall auf den ALTEN Satz und nicht auf eine mechanische
    Verkettung aus Satz und Wunsch: Der Satz ist die Frage, gegen die später
    jedes Dokument einzeln geprüft wird, und er steht dem Redakteur vor dem
    Speichern im Feld. Ein zusammengeklebter Satz läse sich wie ein Fehler,
    und der Redakteur korrigierte ihn ohnehin von Hand. Ein LEERER Satz wäre
    dagegen der einzige wirklich gefährliche Ausgang: dann urteilte der
    Betrieb gegen nichts.
    """
    neu = " ".join(str(vorschlag or "").split()).strip()
    return neu[:SATZ_MAX] if neu else (alt or "")


def regel_aus_satz(satz: str, katalog: list, *, llm=None, bisher: dict = None,
                   hinweis: str = "", model: str = None) -> dict:
    """Ein LLM-Aufruf, danach die Bändigung. `llm` nur für Tests injizierbar.

    Modell und Denk-Tiefe (`llm.STELLEN["regel"]`, gpt-6-luna/medium) werden
    NUR mitgegeben, wenn wir den LLM-Aufruf selbst auflösen. Ein injizierter
    Aufruf (Tests,
    `simulate_abo`) darf eine schlanke Signatur ohne `model` haben; ihm ein
    unerwartetes Schlüsselwort unterzuschieben würde genau die Injektion
    kaputtmachen, für die sie existiert.

    **Beim Nachschärfen (`bisher` gesetzt) schreibt das Modell den Themensatz
    mit fort.** Grund: Das spätere Urteil prüft jedes Dokument gegen den SATZ,
    nicht gegen die Regel (`abo_service._urteile`). Bliebe der Satz stehen,
    während der Änderungswunsch nur die Regel umbaut, suchte der Vorfilter das
    Neue und das Urteil verwürfe es wieder. Ohne `bisher` ändert sich am
    Anlage-Pfad nichts: dort gibt es keinen Wunsch, der fortzuschreiben wäre,
    und das Schema bleibt dasselbe wie vorher.
    """
    extra = {}
    if llm is None:
        import llm as _llm
        llm = _llm.complete_json
        extra["model"] = model or _llm.modell("regel")
        extra["reasoning_effort"] = _llm.effort("regel")
    elif model:
        extra["model"] = model
    nachschaerfen = bool(bisher)
    schema = (abo_prompts.REGEL_SCHEMA_MIT_SATZ if nachschaerfen
              else abo_prompts.REGEL_SCHEMA)
    roh = llm(abo_prompts.REGEL_SYSTEM,
              abo_prompts.regel_user(satz, katalog, hinweis, bisher),
              schema=schema, **extra)
    regel = normalisiere_regel(roh, katalog)
    regel["satz"] = (fortgeschriebener_satz(satz, roh.get("satz"))
                     if nachschaerfen else satz)
    return regel
