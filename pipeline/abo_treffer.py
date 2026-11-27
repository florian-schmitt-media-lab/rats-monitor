"""Anzeige-Regeln eines Themen-Treffers: Titel, lesbare Dokumentart, Zitat.

Ein Treffer läuft in die Mail (abo_mail), die Trefferkarte im Themen-Monitoring,
die Startseite und das Statistik-Protokoll. Die Regeln entstehen deshalb EINMAL
an der Quelle (`aufbereitet`, gerufen aus abo_service._treffer) und tragen sich
als eigene Felder durch; das Frontend (frontend/lib/abo-treffer.ts) hat nur die
Rückfälle für Altbestand im Rückblick, der die Felder noch nicht trägt.
"""

#: Dieselben Bezeichnungen wie frontend/lib/sitzungen.ts DOKTYP_LABEL, dazu
#: die Vorlagen-Doktypen, die es nur im Abo gibt.
DOKTYP_LABEL = {
    "protokoll": "Protokoll",
    "protokollauszug": "Protokollauszug",
    "beschlussuebersicht": "Beschlussübersicht",
    "tagesordnung": "Tagesordnung",
    "einladung": "Einladung",
    "bekanntmachung": "Bekanntmachung",
    "anlage": "Anlage",
    "vorlage": "Vorlage",
}

#: Öffnendes Zeichen -> die Zeichen, die es schließen dürfen. Zwilling von
#: frontend/lib/abo-treffer.ts (SCHLIESSER), dieselben Fälle im Test.
_SCHLIESSER = {
    "„": "“\"”", '"': '"“”', "“": "”“\"", "»": "«", "«": "»",
    "‚": "‘'’", "'": "'‘’", "‘": "’‘'", "›": "‹", "‹": "›",
}
#: Einzelne Randzeichen fallen nur weg, wenn sie kein Apostroph sein können
#: („Klaus’" behält seins).
_EINZELN_VORNE = set("„\"“»«‚‘›‹")
_EINZELN_HINTEN = set("“\"”«»‘‹›")


def _innen_ausgeglichen(innen: str, auf: str, zu: str) -> bool:
    """Bleiben die inneren Zeichen nach dem Abnehmen der Ränder aufgeräumt?
    Sonst gehörten die Randzeichen zu zwei inneren Zitaten („Ja“ sagte sie,
    „nein“) und dürfen nicht weg."""
    if auf == zu:
        return innen.count(auf) % 2 == 0
    tiefe = 0
    for ch in innen:
        if ch == auf:
            tiefe += 1
        elif ch == zu:
            tiefe -= 1
            if tiefe < 0:
                return False
    return True


def _einmal_entzitiert(s: str) -> str:
    erstes, letztes = s[0], s[-1]
    schliesser = _SCHLIESSER.get(erstes, "")
    if len(s) >= 2 and letztes in schliesser and \
            _innen_ausgeglichen(s[1:-1], erstes, letztes):
        return s[1:-1]
    if erstes in _EINZELN_VORNE and not any(ch in schliesser for ch in s[1:]):
        return s[1:]
    if letztes in _EINZELN_HINTEN and not any(
            letztes in _SCHLIESSER.get(ch, "") for ch in s[:-1]):
        return s[:-1]
    return s


def entzitiert(s) -> str:
    """Das Zitat ohne umschließende Anführungszeichen.

    Das Urteil liefert die Fundstelle mal nackt, mal in „…“ oder "…", und die
    Ansicht setzt selbst ein Paar drumherum; so stand „„…““ in der Mail.
    Entfernt werden nur Zeichen am Rand, die kein inneres Zitat und kein
    Apostroph sind; wiederholt, bis nichts mehr fällt."""
    aktuell = str(s or "").strip()
    while aktuell:
        naechst = _einmal_entzitiert(aktuell).strip()
        if naechst == aktuell:
            break
        aktuell = naechst
    return aktuell


def ist_sitzungsdokument(kandidat: dict) -> bool:
    k = kandidat or {}
    return k.get("typ") == "sitzung" or "#" in str(k.get("id") or "")


def doktyp_label(kandidat: dict) -> str:
    """„Beschlussübersicht" statt „beschlussuebersicht"; bei einer Vorlage ihre
    Art („Mitteilungsvorlage"), sonst „Vorlage"."""
    k = kandidat or {}
    doktyp = str(k.get("doktyp") or "").strip()
    if not ist_sitzungsdokument(k) and (k.get("vorlagenart") or "").strip():
        return k["vorlagenart"].strip()
    return DOKTYP_LABEL.get(doktyp.lower()) or doktyp


def _tt_mm_jjjj(iso) -> str:
    teile = str(iso or "")[:10].split("-")
    return f"{teile[2]}.{teile[1]}.{teile[0]}" if len(teile) == 3 else ""


def titel(kandidat: dict) -> str:
    """Der Titel über dem Treffer.

    Sitzungsdokumente heißen im RIS „Protokoll öffentlich" oder „Einladung
    Samtgemeinde Ausschüsse"; daraus erfährt der Redakteur nicht, welche
    Sitzung es war. Sie heißen deshalb wie im Personen-Abo
    (abo_lauf._fund_betreff): Dokumentart, Gremium, Sitzungstag."""
    k = kandidat or {}
    betreff = str(k.get("betreff") or "").strip()
    if not ist_sitzungsdokument(k):
        return betreff
    gremium = str(k.get("gremium") or "").strip()
    datum = _tt_mm_jjjj(k.get("sitzungsdatum") or k.get("datum"))
    if not gremium and not datum:
        return betreff
    rechts = ", ".join(t for t in (gremium, datum) if t)
    return f"{doktyp_label(k) or betreff or 'Sitzungsdokument'}: {rechts}"


def aufbereitet(kandidat: dict, treffer: dict) -> dict:
    """Den Treffer additiv um die Anzeige-Felder ergänzen. Gefüllte Felder
    bleiben, wie sie sind; nur die Fundstelle wird entzitiert."""
    k = kandidat or {}
    for feld, wert in (("titel", titel(k)),
                       ("doktyp_label", doktyp_label(k)),
                       ("vorlagenart", k.get("vorlagenart")),
                       ("sitzungsdatum", k.get("sitzungsdatum"))):
        if wert and not treffer.get(feld):
            treffer[feld] = wert
    if treffer.get("fundstelle"):
        treffer["fundstelle"] = entzitiert(treffer["fundstelle"])
    return treffer


def zusammengefuehrt(alt: dict, neu: dict) -> dict:
    """Ein neuer Fund desselben Dokuments über einem gespeicherten.

    Der frischere gewinnt, aber nur mit gefüllten Feldern: den Inhaltsauszug
    (abo_inhalt) schreibt allein der Zustell-Lauf, je Dokument einmal, und ein
    späterer Fund (Folgelauf im 14-Tage-Fenster, Rückblick-Knopf) trägt ihn
    nicht. Bringt der neue Fund eine andere Fundstelle, gilt die alte Prüfung
    `fundstelle_geprueft` nicht mehr für sie und fällt weg."""
    alt, neu = dict(alt or {}), neu or {}
    frisch = {k: v for k, v in neu.items() if v not in (None, "", [], {})}
    if "fundstelle" in frisch and frisch["fundstelle"] != alt.get("fundstelle"):
        alt.pop("fundstelle_geprueft", None)
    return {**alt, **frisch}
