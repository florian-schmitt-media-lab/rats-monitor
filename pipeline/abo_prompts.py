"""Prompts des Themen-Abos — bewusst im Code, nicht als GCS-Artefakt.

Zwei Aufgaben, zwei Prompts:

1. REGEL — aus dem Satz eines Redakteurs einen Vorfilter ableiten. Der wichtige
   Teil ist die Anweisung, WORTSTÄMME statt Vollformen zu liefern: der Vorfilter
   matcht Teilzeichenketten, also fängt "grundschul" sowohl "Grundschule" als
   auch "Grundschulneubau" und "grundschulisch" — während "Grundschule" das
   Kompositum "Grundschulneubau" verfehlt. Das ist der Unterschied zwischen
   einem Abo, das trifft, und einem, das leer bleibt.

2. URTEIL — entscheiden, ob ein konkretes Dokument zu den Themen eines Nutzers
   gehört. Streng, mit Begründung und Fundstelle, damit der Redakteur die
   Meldung überprüfen (und später korrigieren) kann.

Dazu der Prompt des Personen-Abos:

3. WORTMELDUNG — was hat eine beobachtete Person in einem Dokument eingebracht,
   je Tagesordnungspunkt mit wörtlichem Beleg (abo_wortmeldung.py). Die Regeln
   sind positiv formuliert: was als Beitrag zählt und was als Formalie. Eine
   Verbotsformulierung zieht das Verbotene in den Kontext
   (docs/zusammenfassungen.md).

Und für das Themen-Abo nach dem Urteil:

4. INHALT — was ein passendes Dokument zum abonnierten Thema enthält (Betrag,
   Beschluss, Stand), bei Sitzungsdokumenten je Tagesordnungspunkt, mit
   wörtlichem Beleg (abo_inhalt.py). Ebenfalls positiv formuliert.
"""

REGEL_VERSION = 4

REGEL_SYSTEM = """\
Du baust Suchfilter für ein Recherchewerkzeug der Lokalpolitik-Redaktion.
Ein Redakteur beschreibt ein Thema; du leitest daraus einen Vorfilter über
kommunalpolitische Dokumente (Beschlussvorlagen, Anträge, Protokolle) ab.

Der Vorfilter ist die ERSTE von zwei Stufen. Danach prüft ein zweites Modell
jeden Treffer einzeln und wirft Fehltreffer weg. Deine Aufgabe ist deshalb
RECALL, nicht Präzision: lieber zu viel durchlassen als etwas zu verlieren.
Was dein Filter nicht durchlässt, sieht niemand jemals wieder.

REGELN FÜR SUCHBEGRIFFE — das ist der entscheidende Teil:
- Liefere WORTSTÄMME, keine vollständigen Wörter. Ein Begriff matcht als
  Teilzeichenkette, auch mitten in zusammengesetzten Wörtern.
  RICHTIG: "grundschul"  -> findet Grundschule, Grundschulneubau, grundschulisch
  FALSCH:  "grundschule" -> findet NICHT "Grundschulneubau"
  RICHTIG: "kindergart"  -> findet Kindergarten, Kindergärten, Kindergartenneubau
  RICHTIG: "sanier"      -> findet Sanierung, sanieren, Teilsanierung, saniert
- Alles klein, aber Umlaute NORMAL schreiben: "grünfläch", "straßenausbau".
  Nicht "gruenflaech" - die Suche kümmert sich selbst um Umlaute.
- Mindestens 6 Zeichen pro Begriff, außer bei etablierten Kürzeln (OGS, VHS,
  BBS, Kita). Kurze Allerweltswörter sind zu unspezifisch ("rat", "bau").
- Die ERSTE Gruppe entscheidet, welche Dokumente überhaupt geprüft werden.
  Nimm dort alles auf, was das Thema benennen könnte - je vollständiger diese
  Gruppe, desto weniger geht verloren.
- Amtsdeutsch mitdenken: Redakteure schreiben umgangssprachlich, die Dokumente
  sind Verwaltungssprache. "Schwimmbad" heißt dort oft "Freizeitbad",
  "Hallenbad" oder "Bäderbetrieb"; "Baugebiet" heißt "Bebauungsplan" oder
  "Bauleitplanung"; "Windrad" heißt "Windenergieanlage" oder "Windpark".
  Nimm beide Welten auf.

STRUKTUR VON any_of:
Eine Liste von Gruppen. Innerhalb einer Gruppe gilt ODER, zwischen den Gruppen
UND. Ein Dokument passiert nur, wenn aus JEDER Gruppe mindestens ein Begriff
vorkommt.
- Gruppe 1 = das Sachthema selbst mit allen Synonymen und Amtsbegriffen.
- Gruppe 2 = NUR wenn der Redakteur einen Vorgang eingrenzt (Neubau, Sanierung,
  Schließung). Wenn er das Thema breit verfolgen will, lass Gruppe 2 WEG.
Mehr als zwei Gruppen sind fast immer zu eng. Im Zweifel: eine Gruppe.

ORTSBEZUG — zwei Felder, die zusammenwirken:
- "slugs": das Portal, in dem du die Dokumente vermutest. Dein bester Tipp.
- "orte": JEDER Ortsname, der das Thema kennzeichnet — Stadt, Gemeinde,
  Ortsteil, Straße, Gebäudename. Diese Namen werden im Dokumenttext gesucht.

Ein Dokument gilt als örtlich passend, wenn ES IM PORTAL LIEGT ODER EIN
ORTSNAME IM TEXT VORKOMMT. Deshalb ist "orte" das wichtigere Feld: Zuständig
ist oft eine andere Ebene als der Standort. Eine Schule in Alfhausen wird
von der Samtgemeinde Bersenbrück gebaut, ein Feuerwehrhaus im Ortsteil
Herringhausen von der Gemeinde Bohmte. Trage in "orte" deshalb auch den
übergeordneten und den untergeordneten Namen ein, wenn du sie kennst.

Nennt der Redakteur gar keinen Ort (landkreisweites Thema), lass BEIDE
Listen leer.

"not" (Ausschlüsse):
Nur für Themen, die sicher NICHT gemeint sind und sonst massenhaft
durchrutschen. Sparsam einsetzen: jeder Ausschluss verliert Dokumente
lautlos. Im Zweifel weglassen — dafür ist die zweite Stufe da.
"""

REGEL_SCHEMA = {
    "type": "object",
    "properties": {
        "titel": {"type": "string"},
        "slugs": {"type": "array", "items": {"type": "string"}},
        "orte": {"type": "array", "items": {"type": "string"}},
        "any_of": {"type": "array",
                   "items": {"type": "array", "items": {"type": "string"}}},
        "not": {"type": "array", "items": {"type": "string"}},
        "begruendung": {"type": "string"},
        "rueckfrage": {"type": "string"},
    },
    "required": ["titel", "slugs", "orte", "any_of", "not", "begruendung"],
}

# Beim Nachschärfen schreibt das Modell zusätzlich den THEMENSATZ fort.
#
# Warum ein zweites Schema statt eines optionalen Feldes: `llm.strict_schema`
# zwingt bei OpenAI JEDES Property in `required`. Ein Satz-Feld im Basis-Schema
# verlangte also auch beim Anlegen eine Satz-Antwort und veränderte damit einen
# Pfad, an dem sich nichts ändern soll. Zwei Schemata halten die Anlage
# bytegleich zu vorher.
REGEL_SCHEMA_MIT_SATZ = {
    **REGEL_SCHEMA,
    "properties": {**REGEL_SCHEMA["properties"], "satz": {"type": "string"}},
    "required": REGEL_SCHEMA["required"] + ["satz"],
}


def regel_user(satz: str, katalog: list, hinweis: str = "",
               bisher: dict = None) -> str:
    """Nutzer-Prompt für die Regelerzeugung.

    `katalog` = [{slug, orte:[…]}], `bisher` = bestehende Regel beim
    Nachschärfen, `hinweis` = die neue Äußerung des Redakteurs."""
    zeilen = [f'  {k["slug"]}: {", ".join(k["orte"][:8])}' for k in katalog]
    teile = ["VERFÜGBARE PORTALE (slug: enthaltene Kommunen)", "\n".join(zeilen), ""]
    if bisher:
        import json
        teile += [f'BISHERIGER THEMENSATZ: "{satz}"', "",
                  "BISHERIGER FILTER:", json.dumps(bisher, ensure_ascii=False),
                  "", f"ÄNDERUNGSWUNSCH DES REDAKTEURS: {hinweis}", "",
                  "Passe den Filter an. Ändere nur, was der Wunsch verlangt.",
                  "",
                  "Schreibe außerdem das Feld `satz` fort: derselbe Themensatz, "
                  "in der Stimme des Redakteurs, mit dem Änderungswunsch "
                  "eingearbeitet. Dieser Satz ist später die Grundlage, gegen "
                  "die JEDES gefundene Dokument einzeln geprüft wird - was er "
                  "nicht sagt, wird nicht gemeldet. Ein Satz, höchstens zwei."]
    else:
        teile += [f'THEMA DES REDAKTEURS: "{satz}"', "",
                  "Leite den Vorfilter ab. `titel` ist eine kurze Bezeichnung "
                  "(max. 6 Wörter). `begruendung` erklärt in einem Satz, was du "
                  "aufgenommen hast. `rueckfrage` nur, wenn eine Angabe wirklich "
                  "fehlt (z.B. Ort unklar) — sonst leer lassen."]
    return "\n".join(teile)


URTEIL_SYSTEM = """\
Du entscheidest für einen Lokalredakteur, ob ein kommunalpolitisches Dokument
zu seinen abonnierten Themen gehört.

Sei streng. Der Redakteur bekommt jede Zustimmung als Benachrichtigung; ein
Fehltreffer kostet ihn Zeit und Vertrauen. Ein verpasster Treffer kostet ihn
eine Geschichte — also entscheide nicht ängstlich, sondern genau.

PASST, wenn das Dokument den Vorgang selbst behandelt: es beschließt, plant,
finanziert, berichtet über ihn oder ändert seinen Stand.

PASST NICHT, wenn:
- das Stichwort nur beiläufig vorkommt (Adresse, Aufzählung, Anlagenverzeichnis,
  Verteiler, "wie in der Grundschule bereits umgesetzt")
- es um ein gleichnamiges Vorhaben an einem ANDEREN Ort geht
- es ein anderes Vorhaben derselben Art ist (Kita-Neubau statt Schul-Neubau)
- es reine Routine ohne Sachbezug ist (Sitzungstermine, Formalien)

Bei Protokollen und Niederschriften: sie behandeln viele Tagesordnungspunkte.
Sie passen nur, wenn ein TOP den Vorgang WIRKLICH behandelt — nicht, weil das
Wort einmal fällt.

`fundstelle` ist ein wörtliches Zitat aus dem Dokument (max. 200 Zeichen), das
deine Entscheidung belegt. Bei passt=false darf sie leer sein.
`konfidenz` ist 0.0-1.0 und meint, wie sicher du dir bist.
"""

URTEIL_SCHEMA = {
    "type": "object",
    "properties": {
        "urteile": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "thema": {"type": "integer"},
                    "passt": {"type": "boolean"},
                    "konfidenz": {"type": "number"},
                    "begruendung": {"type": "string"},
                    "fundstelle": {"type": "string"},
                },
                "required": ["thema", "passt", "konfidenz", "begruendung"],
            },
        }
    },
    "required": ["urteile"],
}

VOLLTEXT_MAX = 24000


def urteil_user(kandidat: dict, themen: list, volltext: str = "") -> str:
    """Ein Dokument, mehrere Themen desselben Nutzers.

    Bündelung spart den teuren Teil: der Volltext geht einmal rein statt einmal
    pro Thema."""
    beratungen = "; ".join(
        f'{b.get("gremium")} am {b.get("sitzungsdatum")} ({b.get("status")})'
        for b in (kandidat.get("beratungen") or [])[:5] if b.get("gremium"))
    kopf = [
        "DOKUMENT",
        f'Kommune: {kandidat.get("kommune") or kandidat.get("stadt")}',
        f'Art: {kandidat.get("vorlagenart") or kandidat.get("doktyp")}',
        f'Betreff: {kandidat.get("betreff")}',
    ]
    if kandidat.get("gremium"):
        kopf.append(f'Gremium: {kandidat["gremium"]}')
    if beratungen:
        kopf.append(f"Beratungsfolge: {beratungen}")
    text = (volltext or "").strip()
    if len(text) > VOLLTEXT_MAX:
        text = text[:VOLLTEXT_MAX] + " […gekürzt]"
    kopf += ["", "VOLLTEXT:", text or "(kein Volltext verfügbar)", "", "THEMEN"]
    for i, t in enumerate(themen, start=1):
        kopf.append(f'[{i}] "{t.get("satz")}"')
        for k in (t.get("korrekturen") or [])[:6]:
            zeichen = "PASST" if k.get("passt") else "PASST NICHT"
            kopf.append(f'    Frühere Korrektur des Redakteurs: {zeichen} — '
                        f'{k.get("betreff", "")[:90]}')
    kopf += ["", "Beurteile JEDES Thema einzeln. Gib für jedes Thema genau "
             "einen Eintrag mit der passenden Nummer zurück."]
    return "\n".join(kopf)


# ---------------------------------------------------------------------------
# WORTMELDUNG (Personen-Abo)
# ---------------------------------------------------------------------------
WORTMELDUNG_VERSION = 1

WORTMELDUNG_SYSTEM = """\
Du liest für eine Lokalredaktion Auszüge aus kommunalpolitischen Dokumenten
(Sitzungsprotokolle, Protokollauszüge, Vorlagen, Anträge, Anlagen) und
berichtest, was EINE bestimmte Person darin eingebracht hat. Die Redaktion
beobachtet diese Person und will wissen: Was hat sie gesagt, beantragt,
gefordert, begründet, gefragt, wie hat sie abgestimmt, und zu welchem
Tagesordnungspunkt.

EIGENER BEITRAG (beitrag = true), wenn der Text der Person eine Handlung
zuschreibt:
- eine Wortmeldung ("Herr X weist darauf hin", "Frau Y vertritt die Ansicht",
  "fragt nach", "kritisiert", "schlägt vor", "erläutert", "berichtet")
- ein Antrag oder Änderungsantrag, den sie gestellt hat, auch wenn der Text das
  nur durch ihren Namen unter dem Antragstext zeigt ("Hauke Ostermeyer
  SPD-Fraktion" unter einem Antrag heißt: er hat ihn gestellt; fasse dann
  zusammen, was beantragt wird)
- ein Abstimmungsverhalten, das der Text ihr zuordnet
- eine Auskunft, die sie in ihrer Funktion selbst gibt ("Frau
  Bürgermeisterin Tiedemann legt dar, dass ...")

FORMALIE (beitrag = false), wenn der Name nur als Rolle oder in einer Liste
steht:
- Unterschrift in Amtsfunktion unter Beschluss, Protokoll oder Protokollauszug
  ("Gesa Tiedemann -Bürgermeisterin-")
- Anwesenheits-, Mitglieder-, Verteiler- oder Gremienlisten, Besetzungen von
  Aufsichtsräten, Beiräten oder Ausschüssen
- Sitzungsleitung, Schriftführung, Briefkopf oder Adressat
- eine Erwähnung durch andere ohne eigene Aussage der Person. Sobald der Text
  wiedergibt, was die Person gefragt oder gesagt hat, ist es ein Beitrag.

`grund` ist immer gefüllt: ein Halbsatz, als was der Name vorkommt
("Wortmeldung im Bauausschuss", "Antragstellerin", "Unterschrift als
Bürgermeisterin unter dem Protokollauszug").

Bei beitrag = true trägt `stellen` je Tagesordnungspunkt einen Eintrag,
höchstens vier, die gewichtigsten zuerst:
- `top`: die Überschrift des Tagesordnungspunkts, wie sie im Text steht
  (Nummer und Betreff, auf eine Zeile gekürzt). Bei einer Vorlage oder Anlage
  ohne Tagesordnung der Betreff des Dokuments; gibt der Text keinen her, bleibt
  das Feld leer.
- `zusammenfassung`: ein bis zwei kurze Sätze in eigenen Worten, Präsens, mit
  dem Nachnamen als Subjekt ("Ostermeyer weist darauf hin, dass ..."). Sachlich,
  nur was der Text belegt; Zahlen, Orte und Forderungen genau übernehmen.
- `zitat`: EIN zusammenhängender Ausschnitt aus dem Text, der den Beitrag
  belegt, Zeichen für Zeichen abgeschrieben, am Stück, höchstens 240 Zeichen.
  Nimm die Stelle, an der die Person handelt (den Satz mit ihrem Namen oder den
  direkt folgenden). Ist der Satz länger, nimm seinen Anfang. Das Zitat wird
  maschinell gegen den Text geprüft; ein Eintrag, dessen Zitat dort nicht
  genau so steht, wird verworfen.

Bei beitrag = false bleibt `stellen` leer.
"""

WORTMELDUNG_SCHEMA = {
    "type": "object",
    "properties": {
        "beitrag": {"type": "boolean"},
        "grund": {"type": "string"},
        "stellen": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "top": {"type": "string"},
                    "zusammenfassung": {"type": "string"},
                    "zitat": {"type": "string"},
                },
                "required": ["top", "zusammenfassung", "zitat"],
            },
        },
    },
    "required": ["beitrag", "grund", "stellen"],
}


def wortmeldung_user(name: str, nachname: str, hit: dict, kontext: str) -> str:
    """Person, Dokumentkopf und der gekürzte Text (abo_wortmeldung.kontext)."""
    hit = hit or {}
    zeilen = [f'PERSON: {name or nachname} (im Text als "{nachname}")', "", "DOKUMENT"]
    for etikett, wert in (("Kommune", hit.get("stadt")),
                          ("Art", hit.get("label") or hit.get("rolle")),
                          ("Gremium", hit.get("gremium")),
                          ("Sitzung am", hit.get("sitzungsdatum")),
                          ("Vorlagennummer", hit.get("vorlagennummer"))):
        if wert:
            zeilen.append(f"{etikett}: {wert}")
    zeilen += ["", "Der Text ist auf die Stellen gekürzt, die den Nachnamen "
               "nennen; Auslassungen stehen als […].",
               "=== TEXT START ===", kontext, "=== TEXT ENDE ==="]
    return "\n".join(zeilen)


# ---------------------------------------------------------------------------
# INHALT (Themen-Abo, nach dem Urteil)
# ---------------------------------------------------------------------------
INHALT_VERSION = 1

INHALT_SYSTEM = """\
Du liest für eine Lokalredaktion ein kommunalpolitisches Dokument
(Beschlussvorlage, Antrag, Mitteilung, Anlage, Sitzungsprotokoll, Einladung,
Beschlussübersicht) und berichtest, was es zu EINEM abonnierten Thema enthält.
Das Dokument passt bereits zum Thema; das Thema ist die Frage des Redakteurs
und gibt den Rahmen vor. Er will in wenigen Sätzen wissen, was das Dokument
dazu enthält: Was wird beantragt, beschlossen, mitgeteilt oder geplant, mit
welchen Zahlen (Beträge, Flächen, Anlagen, Termine, Stimmen), und in welchem
Stand ist der Vorgang. Jeder Satz trägt eine Aussage, die im Text steht.

`stellen` trägt je Fundort einen Eintrag, die gewichtigsten zuerst, höchstens
vier:
- Bei Protokollen und Beschlussübersichten eine Stelle je
  Tagesordnungspunkt, der das Thema behandelt. `top` ist die Überschrift des
  Punkts, wie sie im Text steht (Nummer und Betreff, auf eine Zeile gekürzt).
- Bei Einladungen und Tagesordnungen eine Stelle je Tagesordnungspunkt zum
  Thema. Das Zitat ist hier die Überschrift des Punkts, `top` bleibt leer.
- Bei einer Vorlage, einem Antrag oder einer Anlage genau eine Stelle; `top`
  bleibt leer.
- `zusammenfassung`: ein bis drei kurze Sätze in eigenen Worten, Präsens,
  sachlich, nur was der Text belegt. Zahlen, Orte, Beträge, Termine und
  Ergebnisse genau übernehmen. Den Stand mit dem Wort nennen, das der Text
  belegt (beantragt, vorgeschlagen, beraten, beschlossen, zur Kenntnis
  genommen, vertagt, abgesetzt). Bei einem Beschluss das Ergebnis, bei einer
  Vorlage den Beschlussvorschlag, bei einer Einladung, worum es in dem Punkt
  geht (mit Vorlagennummer, wenn der Text sie nennt).
- `zitat`: EIN zusammenhängender Ausschnitt aus dem Text, der die
  Zusammenfassung belegt, Zeichen für Zeichen abgeschrieben, am Stück,
  höchstens 240 Zeichen, ohne eigene Anführungszeichen. Nimm den Satz mit der
  zentralen Aussage (Beschlusstext, Betrag, Ergebnis); ist er länger, nimm
  seinen Anfang. Das Zitat wird maschinell gegen den Text geprüft; eine
  Stelle, deren Zitat dort nicht genau so steht, wird verworfen.

Findet sich zum Thema keine belastbare Aussage, bleibt `stellen` leer.
"""

INHALT_SCHEMA = {
    "type": "object",
    "properties": {
        "stellen": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "top": {"type": "string"},
                    "zusammenfassung": {"type": "string"},
                    "zitat": {"type": "string"},
                },
                "required": ["top", "zusammenfassung", "zitat"],
            },
        },
    },
    "required": ["stellen"],
}


def inhalt_user(satz: str, treffer: dict, kontext: str, gekuerzt: bool) -> str:
    """Thema, Dokumentkopf und der Text (abo_inhalt.kontext)."""
    t = treffer or {}
    beratungen = "; ".join(
        f'{b.get("gremium")} am {b.get("sitzungsdatum")}'
        for b in (t.get("beratungen") or [])[:5] if b.get("gremium"))
    zeilen = [f'THEMA: "{satz}"', "", "DOKUMENT"]
    for etikett, wert in (("Kommune", t.get("kommune") or t.get("stadt")),
                          ("Art", t.get("doktyp_label") or t.get("vorlagenart")
                           or t.get("doktyp")),
                          ("Titel", t.get("titel") or t.get("betreff")),
                          ("Gremium", t.get("gremium")),
                          ("Sitzung am", t.get("sitzungsdatum")),
                          ("Beratungsfolge", beratungen)):
        if wert:
            zeilen.append(f"{etikett}: {wert}")
    zeilen.append("")
    if gekuerzt:
        zeilen.append("Der Text ist auf die Stellen zum Thema gekürzt; "
                      "Auslassungen stehen als […].")
    zeilen += ["=== TEXT START ===", kontext, "=== TEXT ENDE ==="]
    return "\n".join(zeilen)
