#!/usr/bin/env python3
"""Themen teilen, kopieren, Gebiet je Abo (Paket C4).

Drei Dinge, die zusammengehören und alle drei am Abo-Objekt hängen:

- **`geteilt`** macht ein Thema für die Redaktion sichtbar. **Ein fehlendes
  Feld heißt privat.** Alt-Abos wurden ohne jede Sichtbarkeitsfrage angelegt;
  sie nachträglich für alle zu öffnen wäre ein Vertrauensbruch. Ein Thema wie
  „Bauskandal Kommune X" verrät, woran jemand gerade arbeitet — das ist
  redaktionell heikler als die Adresse.
- **`gebiet`** ist ein Schnappschuss des persönlichen Gebiets zum Zeitpunkt des
  Anlegens, im selben Format wie im Nutzerprofil (`frontend/lib/gebiet.ts`):
  `None` = nie gewählt = alle, `[]` = bewusst alles abgewählt, sonst die
  Auswahl aus blanken Top-Facetten und `gemeinde:`-präfixierten
  Mitgliedsgemeinden.
- **Übernehmen ist Kopieren.** Die Kopie trägt KEINEN Verweis auf das Original.
  Das ist Absicht: ein Verweis suggerierte eine Kopplung, die es nicht gibt —
  wer das Original ändert oder löscht, ändert die Kopie nicht.

Reine Logik, kein Netz und kein Speicher.
"""
import uuid
import datetime

GEMEINDE_PRAEFIX = "gemeinde:"


def ist_geteilt(abo) -> bool:
    """Positiv gefragt: ein fehlendes Feld ist privat, nicht geteilt."""
    return bool((abo or {}).get("geteilt"))


def normiere_gebiet(gebiet):
    """Gebiets-Angabe auf die drei erlaubten Zustände bringen.

    Alles, was keine Liste ist (auch ein fehlendes Feld), wird zu `None` =
    „nie gewählt" = alle. Eine LEERE Liste bleibt leer — sie heißt „bewusst
    alles abgewählt" und ist etwas anderes."""
    if not isinstance(gebiet, list):
        return None
    return [g for g in gebiet if isinstance(g, str) and g]


def im_gebiet(treffer: dict, gebiet) -> bool:
    """Liegt ein Treffer im Gebiet des Abos?

    Zwei Sorten Einträge, wie im Nutzerprofil: eine blanke Top-Facette
    (`"Melle"`, `"Samtgemeinde Fürstenau"`) meint die ganze Kommune, eine
    `gemeinde:`-präfixierte nur eine Mitgliedsgemeinde. Das Präfix ist nicht
    Kosmetik — „Samtgemeinde Fürstenau" ist Top-Facette UND Mitglieds-Facette
    (für die Dokumente der SG-Verwaltung); in einem gemeinsamen Namensraum
    verlöre man mit den Verwaltungs-Dokumenten die ganze Samtgemeinde.
    """
    if gebiet is None:
        return True
    if not gebiet:
        return False
    stadt = (treffer or {}).get("stadt")
    kommune = (treffer or {}).get("kommune") or stadt
    if stadt in gebiet:
        return True
    return kommune is not None and (GEMEINDE_PRAEFIX + kommune) in gebiet


def filtere_treffer(treffer, gebiet) -> list:
    return [t for t in (treffer or ()) if im_gebiet(t, gebiet)]


def gebiet_weicht_ab(a, b) -> bool:
    """Weicht das Gebiet des Abos vom aktuellen persönlichen Gebiet ab?

    Verglichen wird als MENGE: die Reihenfolge der Auswahl ist bedeutungslos,
    und ein Hinweis „weicht ab", der nur an der Sortierung hängt, wäre reines
    Rauschen. `None` (alle) und `[]` (nichts) sind verschieden."""
    if a is None or b is None:
        return a is not b if (a is None) != (b is None) else False
    return set(a) != set(b)


def geteiltes_abo(abo: dict) -> dict:
    """Ein geteiltes Thema, wie es fremde Angemeldete sehen dürfen.

    OHNE Besitzer-Adresse. Mit der Trefferliste des letzten Laufs samt
    Standangabe: live neu zu rechnen dauert 40 bis 90 Sekunden, und dafür ist
    eine Übersichtsliste der falsche Ort."""
    abo = abo or {}
    rb = abo.get("rueckblick") or None
    return {
        "id": abo.get("id"),
        "titel": abo.get("titel"),
        "satz": abo.get("satz"),
        "regel": abo.get("regel"),
        "gebiet": normiere_gebiet(abo.get("gebiet")),
        "erstellt": abo.get("erstellt"),
        "letzter_lauf": ({"stand": rb.get("stand"), "treffer": rb.get("treffer") or []}
                         if rb else None),
    }


def kopie_von(original: dict, email: str, rhythmus: str, gebiet=None,
              geteilt: bool = False) -> dict:
    """Ein eigenständiges Abo aus einem geteilten Thema.

    Übernommen werden Satz und Regel — also das, was das Thema AUSMACHT.
    Gebiet und Sichtbarkeit bestimmt der Kopierende neu; der Rückblick wird
    nicht mitkopiert (er gehörte zum fremden Gebiet und Stand)."""
    original = original or {}
    return {
        "id": uuid.uuid4().hex[:12],
        "typ": original.get("typ") or "thema",
        "titel": original.get("titel"),
        "satz": original.get("satz"),
        "regel": original.get("regel"),
        "email": email,
        "rhythmus": rhythmus,
        "aktiv": True,
        "geteilt": bool(geteilt),
        "gebiet": normiere_gebiet(gebiet),
        "erstellt": datetime.datetime.now(datetime.timezone.utc).isoformat(
            timespec="seconds"),
        "rueckblick": None,
    }
