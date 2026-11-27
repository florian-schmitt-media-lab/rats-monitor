"""Registry des Storyalarms je Kommune. Datentext.

Was hier steht, ist Handarbeit und veraltet mit jeder Wahl, Gruppenbildung oder
Umbenennung. Deshalb trägt jede Gruppe eine Gültigkeit, und außerhalb davon
schaltet die Registry das Signal `koalitionsbruch` (A1) für die Kommune AUS und
sagt warum, statt zu raten. Dieser Grund landet in den Laufstatistiken.

Der Eintrag `musterstadt` ist ein erfundenes Beispiel, an dem die Tests die
Regeln prüfen. Er zeigt, was eine echte Kommune braucht:

- Wahlperiode von der konstituierenden Sitzung bis zum Ende der Periode.
- Mehrheitsgruppe aus Teilen, die die Protokolle getrennt nennen (hier die
  „Gruppe Ahorn/Birke“, die „Fraktion Liste Föhre“ und die „Bürgerunion“). Ein
  Bruch ist: ein Teil steht im Gegen- oder Enthaltungsteil, ein anderer nicht.
- Oppositionsgruppen nur mit belegten Gründungs- und Auflösungsdaten; ohne
  Beleg bleiben sie draußen, und A1 läuft nur für die Mehrheitsgruppe.
- Eine neue Wahlperiode ist unbekannt, bis jemand sie hier pflegt; bis dahin
  ist A1 für Belege danach aus.

Die Fraktionsnamen-Regeln normalisieren die Schreibweisen eines Rats:
Umbenennungen sehen sonst aus wie Positionswechsel. Eine Nennung kann mehrere
Fraktionen tragen („Gruppe Ahorn/Birke“ → ahorn, birke).
"""
import re

# Regel → Fraktionsschlüssel. Reihenfolge egal: jede passende Regel trägt bei.
_MUSTERSTADT_FRAKTIONEN = [
    (r"\bAhorn\b", "ahorn"),                          # Liste Ahorn, Gruppe Ahorn/Birke
    (r"\bBirke\b", "birke"),                          # Liste Birke, Gruppe Ahorn/Birke
    (r"\bF(?:ö|oe?)hre\b", "foehre"),                 # Liste Föhre, auch „Foehre“ und „Fohre“
    (r"\bLinde\b", "linde"),                          # Liste Linde
    (r"\bBürgerunion\b|\bBU\b", "bu"),               # Bürgerunion Musterstadt, BU-Fraktion
]

# Eine weitere Kommune bekommt hier einen eigenen Eintrag nach diesem Muster.
REGISTRY = {
    "musterstadt": {
        "land": "NI",
        # Nummernformat der Vorlagen: DS/2023/1955-03
        "nummer": r"DS/\d{4}/\d{3,5}(?:-\d{2})*",
        # Nur diese Gremien nennen Akteure; sonst Statistik.
        "gremien_akteure": [r"^Rat der Stadt", r"^Ausschuss für Planung und Bauen"],
        "fraktionen": _MUSTERSTADT_FRAKTIONEN,
        "wahlperiode": {"von": "2021-11-01", "bis": "2026-10-31"},
        "gruppen": [
            {"name": "Ahorn/Birke/Föhre/BU", "mehrheit": True,
             "einheiten": [{"ahorn", "birke"}, {"foehre"}, {"bu"}],
             "gueltig_von": "2021-11-01", "gueltig_bis": "2026-10-31"},
        ],
        # Formularfeld, dessen Inhalt abgelehnte Alternativen sind.
        "alternativen_feld": {"start": r"Alternativen zum Beschlussvorschlag",
                              "ende": r"Beteiligte Stellen|Sachverhalt:"},
    },
}


def _eintrag(slug):
    return REGISTRY.get(slug) or {}


def land(slug):
    return _eintrag(slug).get("land")


def fraktionen(slug, text) -> set:
    """Fraktionsschlüssel, die eine Nennung trägt (leer ohne Registry)."""
    out = set()
    for rx, key in _eintrag(slug).get("fraktionen") or []:
        if re.search(rx, text or ""):
            out.add(key)
    return out


def gruppen_am(slug, datum):
    """(gültige Gruppen, None) oder ([], Grund), wenn A1 hier aus ist."""
    e = _eintrag(slug)
    if not e.get("gruppen"):
        return [], f"keine Gruppen-Registry für {slug}"
    if not datum:
        return [], f"{slug}: Beleg ohne Sitzungsdatum, Gruppe nicht zuordenbar"
    gueltig = [g for g in e["gruppen"] if g["gueltig_von"] <= datum <= g["gueltig_bis"]]
    if gueltig:
        return gueltig, None
    von = min(g["gueltig_von"] for g in e["gruppen"])
    bis = max(g["gueltig_bis"] for g in e["gruppen"])
    if datum < von:
        return [], f"{slug}: Gruppen-Registry beginnt am {von}, Beleg vom {datum} liegt davor"
    return [], (f"{slug}: Gruppen-Registry gilt bis {bis}; neue Wahlperiode in "
                f"storyalarm_gruppen.REGISTRY pflegen, bis dahin ist koalitionsbruch aus")


def nennt_akteure(slug, gremium) -> bool:
    return any(re.search(rx, gremium or "") for rx in _eintrag(slug).get("gremien_akteure") or [])


def vorlagennummern(slug, text) -> list:
    rx = _eintrag(slug).get("nummer")
    if not rx:
        return []
    out = []
    for m in re.finditer(rx, text or ""):
        if m.group(0) not in out:
            out.append(m.group(0))
    return out


def nummer_regex(slug):
    return _eintrag(slug).get("nummer")


def alternativen_feld(slug):
    return _eintrag(slug).get("alternativen_feld")


def wahlperiode(slug):
    return _eintrag(slug).get("wahlperiode")
