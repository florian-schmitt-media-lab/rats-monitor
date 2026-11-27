"""Katalog des Storyalarms: Kategorien, Signale und Abdeckung.

Die eine Stelle für Wörter und Zuordnungen. Das Frontend liest die erzeugte
Kopie frontend/lib/storyalarm-katalog.json; `python3 storyalarm_katalog.py`
schreibt sie neu, test_storyalarm_katalog hält beide gleich.

Die Kategorie eines Signals ist der Vorschlag für neue Funde; ein Fund trägt
seine Kategorie selbst, weil ein Signal auch anders einsortiert sein kann (eine
Eilentscheidung unter Geld, einen Aufsichtskonflikt unter Abstimmungen).
`frage` ist die feste Recherchefrage, wenn der Agent keine liefert.
"""
import json
import pathlib

KATEGORIEN = {
    "geld": "Geld und Bauprojekte",
    "aufsicht": "Aufsicht, Prüfung und Recht",
    "vorhaben": "Aufgegebene und versandete Vorhaben",
    "abstimmungen": "Abstimmungen und Mehrheiten",
    "personen": "Personen, Gremien und Transparenz",
}

SIGNALE = {
    "kostensprung": {
        "label": "Kostensprung", "kategorie": "geld",
        "frage": "Was hat der Rat ursprünglich beschlossen, und wurde er über die Zwischenschritte entschieden oder nur unterrichtet?"},
    "kontrolle_abgegeben": {
        "label": "Kontrolle abgegeben", "kategorie": "geld",
        "frage": "Welche Wertgrenze galt vorher, und welche Fälle kommen künftig nicht mehr in den Rat?"},
    "eilentscheidung": {
        "label": "Eilentscheidung", "kategorie": "geld",
        "frage": "Warum war die Sache eilbedürftig, und welche Alternativen nennt die Vorlage selbst?"},
    "aufsichts_konflikt": {
        "label": "Aufsichtskonflikt", "kategorie": "aufsicht",
        "frage": "Wie ging das Verfahren aus, und was hat die Stadt nach der Beanstandung unternommen?"},
    "vorhaben_aufgegeben": {
        "label": "Vorhaben aufgegeben", "kategorie": "vorhaben",
        "frage": "Was ist an Planungs- und Gutachterkosten in das Vorhaben geflossen?"},
    "langlaeufer": {
        "label": "Langläufer", "kategorie": "vorhaben",
        "frage": "Liegt ein Sachstand vor, der nicht als Vorlage erschienen ist?"},
    "wiederholte_anfrage": {
        "label": "Wiederholte Anfrage", "kategorie": "vorhaben",
        "frage": "Was hat die Verwaltung beim letzten Mal geantwortet, und was hat sich seitdem getan?"},
    "knappe_mehrheit": {
        "label": "Knappe Mehrheit", "kategorie": "abstimmungen",
        "frage": "Wer hat wie abgestimmt, und wer fehlte bei der Abstimmung?"},
    "verwaltungsspitze_unterlegen": {
        "label": "Verwaltungsspitze unterlegen", "kategorie": "abstimmungen",
        "frage": "Wie begründet die Verwaltungsspitze ihre Gegenstimme?"},
    "verwaltungsvorlage_abgelehnt": {
        "label": "Verwaltungsvorlage abgelehnt", "kategorie": "abstimmungen",
        "frage": "Was passiert jetzt mit dem Vorhaben der Verwaltung?"},
    "koalitionsbruch": {
        "label": "Koalitionsbruch", "kategorie": "abstimmungen",
        "frage": "Warum stimmte ein Teil der Mehrheitsgruppe anders als der Rest?"},
    "abweichler": {
        "label": "Abweichler", "kategorie": "abstimmungen",
        "frage": "Wie begründet das Ratsmitglied seine Abweichung von der eigenen Fraktion?"},
    "positionswechsel": {
        "label": "Positionswechsel", "kategorie": "abstimmungen",
        "frage": "Was hat die Fraktion zum Umdenken gebracht?"},
    "wiederholt_abgesetzt": {
        "label": "Wiederholt abgesetzt", "kategorie": "abstimmungen",
        "frage": "Warum wurde der Punkt erneut von der Tagesordnung genommen?"},
    "fraktionswechsel": {
        "label": "Fraktionswechsel", "kategorie": "personen",
        "frage": "Was hat den Wechsel ausgelöst, und wie verschieben sich dadurch Sitze und Mehrheiten?"},
    "doppelrolle": {
        "label": "Doppelrolle", "kategorie": "personen",
        "frage": "Wie geht die Stadt mit den Interessenkonflikten aus den Doppelrollen um?"},
    "mitwirkungsverbot": {
        "label": "Mitwirkungsverbot", "kategorie": "personen",
        "frage": "Worin bestand die Interessenkollision, die das Protokoll nicht nennt?"},
    "intransparenz": {
        "label": "Intransparenz", "kategorie": "personen",
        "frage": "Auf welcher Grundlage wird die Sache nichtöffentlich behandelt?"},
    "personenweg": {
        "label": "Personenweg", "kategorie": "personen",
        "frage": "In welchen Rollen trifft die Person in den beteiligten Gremien auf dieselbe Sache?"},
}

# Gebiet (frontend/lib/regionen.ts GebietKey) -> Slugs mit Storyalarm. Ab Werk
# ohne Abdeckung: ein Betreiber trägt hier die Kommunen ein, für die der
# Nachtlauf (STORYALARM_SLUGS) Funde erzeugt, z.B. {"osnabrueck": ["melle"]}.
# Danach `python3 storyalarm_katalog.py`, das die Frontend-Kopie neu schreibt.
ABDECKUNG = {}

JSON_PFAD = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "lib" / "storyalarm-katalog.json"


def kategorie(signale):
    """Kategorie des ersten bekannten Signals, sonst None."""
    for s in signale:
        if s in SIGNALE:
            return SIGNALE[s]["kategorie"]
    return None


def slugs_fuer_gebiete(gebiete):
    """Slugs mit Storyalarm in den gewählten Gebieten, ohne Doppel, in Reihenfolge."""
    out = []
    for g in gebiete:
        for s in ABDECKUNG.get(g, []):
            if s not in out:
                out.append(s)
    return out


def als_json():
    return {
        "_hinweis": "Erzeugt aus storyalarm_katalog.py (python3 storyalarm_katalog.py). Nicht von Hand ändern.",
        "kategorien": KATEGORIEN,
        "signale": SIGNALE,
        "abdeckung": ABDECKUNG,
    }


if __name__ == "__main__":
    JSON_PFAD.write_text(json.dumps(als_json(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(JSON_PFAD)
