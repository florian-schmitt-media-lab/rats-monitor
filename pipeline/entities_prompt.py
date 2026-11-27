"""Der Extraktions-Prompt fuer das Entitaeten-Register (Feature „Themen").

Prompt v2 aus dem validierten Prototyp (gut hundert Dokumente einer Samtgemeinde, ~85-90 % saubere
Cluster) — hier generalisiert: der feste Ortsbezug der ersten Zeile ist durch eine
pro Dokument eingesetzte Kontextzeile zur Kommune/Stadt ersetzt (build_input).
Ausschliesslich Datentext + Input-Bauer, keine Logik.

v3 (2026-09-24): Die Beispiele sind erkennbare Platzhalter („Muster…"). In v2
waren es echte Namen aus dem Einzugsgebiet (eine Person, ein Bebauungsplan,
eine Firma), und gpt-5.4-mini hat sie als Entitäten
in Dokumente übernommen, in denen sie nicht stehen. Ein übernommener Platzhalter
fällt sofort auf, ein übernommener echter Name nicht (test_entities_prompt.py).

Versions-Tag wandert als prompt_version in data/entities-raw.json, damit spaeter
nachvollziehbar ist, mit welcher Prompt-Fassung ein Dokument extrahiert wurde.
"""

PROMPT_VERSION = "v3-2026-09-24"

# Wird VOR den Volltext gehaengt; {kontext} = Kontextzeile zur Kommune (s. build_input).
_PROMPT_TEMPLATE = """Du extrahierst benannte Entitäten aus dem Volltext eines Dokuments aus einem kommunalen Ratsinformationssystem. {kontext} Ziel ist ein redaktionelles Register: Nutzer klicken auf eine Entität und sehen alle Dokumente dazu. Deshalb ist der WICHTIGSTE Teil deiner Aufgabe, dass dieselbe reale Entität in verschiedenen Dokumenten denselben kanonischen Namen bekommt.

Extrahiere NUR echte Eigennamen/eindeutig benannte Dinge, KEINE generischen Begriffe. Kategorien:

- "person": natürliche Personen mit Namen (Mandatsträger, Verwaltungsmitarbeiter, Gutachter, Geehrte, Unterzeichner wie "gez. Mustermann"). rolle = Funktion/Amt, falls im Text genannt. NICHT: unbenannte Funktionsbezeichnungen ("die Bürgermeisterin" ohne Namen).
- "bauprojekt": konkrete Bauwerke und Bauvorhaben (Gebäude, Schulen, Sporthallen, Feuerwehrhäuser, Brücken, Straßen-/Radwegebau-Vorhaben, Leitungen, Plätze mit Umbau).
- "bplan": Bebauungspläne und Flächennutzungsplan-Änderungen mit Name und/oder Nummer.
- "organisation": Firmen, Vereine, Institutionen, kommunale Gesellschaften/Eigenbetriebe, beauftragte Büros, Hochschulen, andere Behörden. NICHT die Gremien/Verwaltung der dokumenterstellenden Kommune selbst (Rat, Ausschüsse, Fachbereiche) und nicht die Kommunen selbst.
- "projekt": benannte Projekte, Programme und regelmäßige Veranstaltungen mit echtem EIGENNAMEN — der Name muss wie ein Titel funktionieren (z.B. "Musterfest", "Musterdorfer Kirmes", "Musterflitzer" als Name eines Rufbusses). NICHT: Verwaltungs-Gattungsbegriffe, auch wenn sie wie Titel wirken ("Kommunale Wärmeplanung", "Wirtschaftsförderungskonzept", "Raumordnung", "Haushaltskonsolidierung", "Streetworking-Projekt" sind KEINE Entitäten). Faustregel: würde man den Begriff in jeder beliebigen Kommune identisch verwenden, ist es KEIN Eigenname.
- "fraktion": Parteien, Fraktionen, Gruppen im Rat.
- "ort": Ortsteile, Stadtteile, Straßen, benannte Flurstücke/Gebiete.

Kanonisierungs-Regeln (entscheidend für dokumentübergreifende Konsistenz). Alle Namen in den Beispielen dieses Prompts sind Platzhalter („Muster…“) und zeigen nur das Format; jede Entität, die du ausgibst, steht wörtlich im Dokument-Volltext unten.
- "text" = eine repräsentative Nennung, wie sie wörtlich im Dokument steht.
- "kanonisch" = der kürzeste eindeutige Eigenname ohne Zusätze:
  - Bauvorhaben: das Objekt selbst, ohne Vorhaben-Präfix ("Neubau einer Grundschule Musterdorf" -> "Grundschule Musterdorf").
  - B-Pläne: Format "Bebauungsplan Nr. <Nummer> <Name>" ohne Anführungszeichen; ÄNDERUNGEN desselben Plans gehören zum Grundplan ("Bebauungsplan Nr. 123 „Musterweg Süd", 10. Änderung" -> kanonisch "Bebauungsplan Nr. 123 Musterweg Süd"). Flächennutzungsplan-Änderungen: "Flächennutzungsplan <Gebietsname>" ohne Änderungs-Nummer.
  - Organisationen: Name mit Rechtsform, aber ohne Sitz-/Ortszusatz ("Musterfirma GmbH, Musterstadt" -> "Musterfirma GmbH").
  - Personen: der vollständigste im Dokument genannte Name ("Herrn Max Mustermann" -> "Max Mustermann"); steht nur der Nachname im Text ("gez. Mustermann"), dann nur der Nachname — NIEMALS einen Vornamen erfinden.
- Dedupliziere innerhalb des Dokuments: jede Entität nur einmal.
- "rolle" nur bei Personen, sonst null.
- Lieber weglassen als raten: nimm nur auf, was klar benannt ist.

Dokument-Volltext:
"""

# JSON-Schema fuer Structured Outputs (response_format json_schema, strict).
SCHEMA = {
    "name": "entities",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "entities": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "properties": {
                        "typ": {"type": "string", "enum": [
                            "person", "bauprojekt", "bplan", "organisation",
                            "projekt", "fraktion", "ort"]},
                        "text": {"type": "string"},
                        "kanonisch": {"type": "string"},
                        "rolle": {"type": ["string", "null"]},
                    },
                    "required": ["typ", "text", "kanonisch", "rolle"],
                },
            }
        },
        "required": ["entities"],
    },
}


def _kontext(stadt: str = None) -> str:
    """Kontextzeile zur Herkunfts-Kommune des Dokuments (statt des im Prototyp
    hart codierten Ortsbezugs); ohne Stadt der generische Regionsbezug."""
    if stadt:
        return f"Das Dokument stammt aus {stadt} (Region Osnabrück, Niedersachsen)."
    return ("Das Dokument stammt aus einer Kommune in der Region Osnabrück "
            "(Niedersachsen).")


def build_input(volltext: str, stadt: str = None) -> str:
    """Kompletter Modell-Input: Prompt (mit Kommune-Kontextzeile) + Volltext."""
    return _PROMPT_TEMPLATE.format(kontext=_kontext(stadt)) + (volltext or "")
