"""Zweite Stufe: entscheidet, ob ein Dokument wirklich zu einem Thema gehört.

Ein Aufruf je (Dokument × Nutzer): der Volltext ist der teure Teil des Prompts,
ihn pro Thema erneut zu schicken vervielfacht die Kosten für denselben
Erkenntnisgewinn. Die Themen eines Nutzers stehen gemeinsam im Prompt, Themen
fremder Nutzer nie — sonst vermischen sich deren Korrekturen.

`parse_urteile` ist bewusst misstrauisch: fehlende Themen, doppelte Nummern,
Nummern außerhalb des Bereichs und fehlende Felder kommen in der Praxis vor.
Ein fehlendes Urteil gilt als "passt nicht" — im Zweifel lieber eine Meldung
verpassen als eine falsche schicken, denn die falsche kostet Vertrauen.
"""

import abo_prompts


def parse_urteile(antwort: dict, n_themen: int) -> list:
    """Modellantwort auf genau `n_themen` Urteile normalisieren (Index 0-basiert)."""
    roh = (antwort or {}).get("urteile") or []
    out = [{"passt": False, "konfidenz": 0.0,
            "begruendung": "kein Urteil geliefert", "fundstelle": ""}
           for _ in range(n_themen)]
    gesehen = set()
    for eintrag in roh:
        if not isinstance(eintrag, dict):
            continue
        try:
            i = int(eintrag.get("thema")) - 1
        except (TypeError, ValueError):
            continue
        if not 0 <= i < n_themen or i in gesehen:
            continue
        gesehen.add(i)
        try:
            konf = float(eintrag.get("konfidenz", 0.0))
        except (TypeError, ValueError):
            konf = 0.0
        out[i] = {
            "passt": bool(eintrag.get("passt")),
            "konfidenz": min(max(konf, 0.0), 1.0),
            "begruendung": str(eintrag.get("begruendung") or "").strip(),
            "fundstelle": str(eintrag.get("fundstelle") or "").strip()[:200],
        }
    return out


def beurteile(kandidat: dict, themen: list, volltext: str = "", *, llm=None,
              model: str = None) -> list:
    """Ein Dokument gegen die Themen eines Nutzers. `llm` nur für Tests.

    Läuft auf dem Urteils-Paar (`llm.STELLEN["urteil"]`, gpt-6-luna mit
    medium): hier fallen die vielen Aufrufe MIT Volltext an, also praktisch
    die gesamten Kosten. Modell und Denk-Tiefe werden nur an einen selbst
    aufgelösten LLM-Aufruf durchgereicht (s. `abo_thema.regel_aus_satz`).
    """
    if not themen:
        return []
    extra = {}
    if llm is None:
        import llm as _llm
        llm = _llm.complete_json
        extra["model"] = model or _llm.modell("urteil")
        extra["reasoning_effort"] = _llm.effort("urteil")
    elif model:
        extra["model"] = model
    antwort = llm(abo_prompts.URTEIL_SYSTEM,
                  abo_prompts.urteil_user(kandidat, themen, volltext),
                  schema=abo_prompts.URTEIL_SCHEMA, **extra)
    return parse_urteile(antwort, len(themen))
