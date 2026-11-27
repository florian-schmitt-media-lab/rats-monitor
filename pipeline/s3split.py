#!/usr/bin/env python3
"""Zeit-Split der Frontend-Indexe: die letzten `AKTUELL_MONATE` getrennt vom Archiv.

**Das Problem.** `data/explorer.json` geht komplett als RSC-Payload an jeden
Besucher von `/explorer` (die Seite ist ISR-vorgerendert, gefiltert wird im
Browser). Bei 7.105 Vorlagen sind das 10,2 MB; `data/sitzungen.json` kommt mit
5,1 MB dazu. Ein Archiv-Backfill über mehrere Jahre legt Tausende Vorlagen
und Hunderte Sitzungen obendrauf — Einträge, die für den redaktionellen Alltag
selten gebraucht werden und die niemand beim ersten Seitenaufruf herunterladen
sollte.

**Die Lösung ist eine ABLEITUNG, kein Umzug.** `explorer.json` und
`sitzungen.json` bleiben unverändert die eine, volle Wahrheit. Daran hängen
rund zwei Dutzend Leser: `build_fulltext_db` (die Volltextsuche deckt den
GANZEN Bestand ab), `s3index.audit/repair`, `build_summaries`,
`build_beschluss_status`, `build_entities`, `abo_korpus`, `analytics_rollup`,
`paritaet`, `leerlauf --messen`, die Vorlagen- und Sitzungs-Detailseiten, die
Gebiets-Aggregation, die Kommunen-Kennzahl. Ein physischer Split müsste sie
alle mitnehmen und machte jeden vergessenen Leser STILL blind — die
Fehlerklasse, vor der die Warums in `CLAUDE.md` mehrfach warnen. Eine
Ableitung kann das nicht: wer sie nicht kennt, liest weiter die volle Datei.

**Der Grenzmonat liegt in BEIDEN Dateien.** Rückt der Schnitt zum Monatswechsel
vor, kann ein Client die neue Aktuell-Datei (ohne den alten Grenzmonat) neben
einer noch gecachten alten Archiv-Datei sehen. Nur weil der Grenzmonat doppelt
liegt, fehlt er in keiner Kombination der beiden Stände. Doppelte entfernt das
Frontend per `id` (aktuell gewinnt, es ist der frischere Stand).

Geschrieben wird aus demselben Chokepoint wie die volle Datei (s3index/
s3sitzungen), zusätzlich einmal je Nacht — sonst wanderte die rollierende
Grenze in einer stillen Woche nie.

Die Ableitungen brauchen KEIN CAS, aber einen Nachzug (`nachziehen`). Seit
2026-09-24 mergen drei Gruppen des Stundenlaufs nebeneinander: schrieb Gruppe B
zwischen dem CAS von Gruppe A und deren Split, trüge die Aktuell-Datei sonst
A's älteren Stand, und nur der Nachtlauf heilte das. Deshalb prüft der
Schreiber nach dem Split die Generation der Quelle; ist sie nicht mehr seine
eigene, leitet er aus dem frischen Stand neu ab. Wer danach schreibt, splittet
auch danach, also landet der jüngste Stand zuletzt.
"""
import json
from datetime import date, datetime, timezone

import s3util

SCHEMA = 1
# Wie viele Monate der Explorer ohne Nachladen zeigt. Alles Ältere ist
# Recherche und darf einen Klick kosten.
#
# **Die Zahl ist eine Kostengrenze, keine Geschmacksfrage.** Vercel weist eine
# ISR-vorgerenderte Seite ab 19,07 MB Antwortkörper ab
# (FALLBACK_BODY_TOO_LARGE); am 2026-09-16 scheiterte das Deployment daran,
# /explorer wog 20,32 MB. Bei 12 Monaten trug die Aktuell-Ladung an jenem Stand
# 15,3 MB (7.210 Vorlagen + 3.225 Sitzungen), bei 6 Monaten 7,5 MB (3.215 +
# 1.876) — daraus wurde ein Payload von ~12,5 MB. Wer hochdreht, deployt die
# Seite zurück gegen die Wand; es wächst um ~0,5 MB je Monat.
#
# Die Redaktion verliert dadurch nichts Auffindbares: eine Volltextsuche läuft
# gegen die FTS-DB über den GANZEN Bestand und lädt das Archiv automatisch nach
# (`brauchtArchiv` in frontend/lib/explorer-archiv.ts). Nur das Blättern OHNE
# Suchbegriff endet jetzt nach 6 Monaten — mit sichtbarem Knopf für den Rest.
AKTUELL_MONATE = 6

EXPLORER_AKTUELL_KEY = "data/explorer-aktuell.json"
EXPLORER_ARCHIV_KEY = "data/explorer-archiv.json"
SITZUNGEN_AKTUELL_KEY = "data/sitzungen-aktuell.json"
SITZUNGEN_ARCHIV_KEY = "data/sitzungen-archiv.json"


# ---------------------------------------------------------------------------
# Reine Logik
# ---------------------------------------------------------------------------
def schnitt_datum(heute: date = None) -> str:
    """Monatsanfang vor `AKTUELL_MONATE` Monaten (ISO-Datum).

    Monatsgenau, nicht taggenau: die Zeitraum-Auswahl des Explorers arbeitet in
    Monaten, und eine taggenaue Grenze wanderte täglich — jeder ausgelieferte
    Stand wäre schon am nächsten Morgen gegen den frischen inkonsistent."""
    heute = heute or date.today()
    monat = heute.month - AKTUELL_MONATE
    jahr = heute.year + (monat - 1) // 12
    monat = (monat - 1) % 12 + 1
    return date(jahr, monat, 1).isoformat()


def naechster_monat(iso_monatsanfang: str) -> str:
    """Monatsanfang nach `iso_monatsanfang` — die Obergrenze des Archivteils."""
    d = date.fromisoformat(iso_monatsanfang)
    return (date(d.year + 1, 1, 1) if d.month == 12
            else date(d.year, d.month + 1, 1)).isoformat()


def teile(records: list, datumsfeld: str, schnitt: str) -> tuple:
    """(aktuell, archiv) — der Grenzmonat steht bewusst in beiden Listen.

    `aktuell` = Datum >= schnitt ODER gar kein Datum. Ein Eintrag ohne Datum
    darf nie unsichtbar werden, und im Archiv wäre er es, solange niemand den
    Zeitraum aufzieht. `archiv` = Datum < schnitt + 1 Monat."""
    bis = naechster_monat(schnitt)
    aktuell, archiv = [], []
    for r in records or ():
        tag = (r.get(datumsfeld) or "")[:10]
        if not tag or tag >= schnitt:
            aktuell.append(r)
        if tag and tag < bis:
            archiv.append(r)
    return aktuell, archiv


def _spanne(records: list, datumsfeld: str) -> tuple:
    """(von, bis) als Monate 'JJJJ-MM' — was das Frontend zur Auswahl stellt."""
    monate = sorted((r.get(datumsfeld) or "")[:7] for r in records
                    if (r.get(datumsfeld) or ""))
    return (monate[0], monate[-1]) if monate else (None, None)


def manifest(archiv: list, datumsfeld: str, archiv_key: str) -> list:
    """Der `archiv`-Eintrag der Aktuell-Datei — eine LISTE, damit ein späteres
    Sharding je Jahrgang das Schema nicht bricht. Leer, wenn es nichts
    nachzuladen gibt (heute der Normalfall)."""
    if not archiv:
        return []
    von, bis = _spanne(archiv, datumsfeld)
    return [{"key": archiv_key, "von": von, "bis": bis, "anzahl": len(archiv)}]


# ---------------------------------------------------------------------------
# GCS-Schreiben (unbedingt — die Ableitung ist reproduzierbar, s. Modul-Docstring)
# ---------------------------------------------------------------------------
def _put(s3, key: str, body: dict) -> None:
    s3util.put_bytes(s3, key,
                     json.dumps(body, ensure_ascii=False).encode("utf-8"),
                     content_type="application/json; charset=utf-8",
                     cache_control="public, max-age=60")


def _schreibe(s3, records, datumsfeld, aktuell_key, archiv_key, heute=None) -> dict:
    schnitt = schnitt_datum(heute)
    akt, arch = teile(records, datumsfeld, schnitt)
    # Archiv ZUERST: wandert der Schnitt gerade, ist der Grenzmonat dann nie in
    # keiner der beiden Dateien — höchstens kurz in beiden.
    _put(s3, archiv_key, {"v": SCHEMA, "schnitt_plus": naechster_monat(schnitt),
                          "records": arch})
    _put(s3, aktuell_key, {
        "v": SCHEMA, "schnitt": schnitt,
        "stand": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "archiv": manifest(arch, datumsfeld, archiv_key), "records": akt})
    return {"schnitt": schnitt, "aktuell": len(akt), "archiv": len(arch)}


def nachziehen(s3, quelle_key: str, records: list, generation, schreibe,
               versuche: int = 3) -> None:
    """`schreibe(s3, records)` und danach prüfen, ob die Quelle noch auf der
    eigenen `generation` steht; sonst aus dem frischen Stand neu ableiten.
    Ohne bekannte Generation (älterer Client) bleibt es beim einen Split."""
    for _ in range(versuche):
        schreibe(s3, records)
        if generation is None:
            return
        try:
            blob = s3.get_blob(quelle_key)
            if blob is None or blob.generation == generation:
                return
            records, generation = s3util.get_json_with_generation(
                s3, quelle_key, default=[])
        except Exception as e:  # noqa: BLE001 - eine Ableitung killt nie den Lauf
            print(f"[s3split] Nachzug {quelle_key} fehlgeschlagen (ignoriert): {e!r}",
                  flush=True)
            return


def schreibe_explorer(s3, records, heute=None) -> dict:
    return _schreibe(s3, records, "freigabedatum",
                     EXPLORER_AKTUELL_KEY, EXPLORER_ARCHIV_KEY, heute)


def schreibe_sitzungen(s3, records, heute=None) -> dict:
    return _schreibe(s3, records, "sitzungsdatum",
                     SITZUNGEN_AKTUELL_KEY, SITZUNGEN_ARCHIV_KEY, heute)


def veroeffentliche(s3=None) -> dict:
    """Beide Ableitungen aus dem aktuellen Stand der vollen Indexe erneuern.

    Der Nachtlauf ruft das UNBEDINGT — auch wenn weder Scrape noch Heilung
    etwas geschrieben haben. Sonst wanderte die rollierende Monatsgrenze in
    einer stillen Woche nie, und der älteste Aktuell-Monat bliebe stehen."""
    import s3index
    import s3sitzungen
    s3 = s3 or s3util.get_client()
    e = schreibe_explorer(s3, s3index.load_index(s3))
    s = schreibe_sitzungen(s3, s3sitzungen.load_index(s3))
    print(f"[s3split] Schnitt {e['schnitt']} — Vorlagen {e['aktuell']} aktuell / "
          f"{e['archiv']} Archiv, Sitzungen {s['aktuell']} / {s['archiv']}", flush=True)
    return {"explorer": e, "sitzungen": s}


if __name__ == "__main__":
    veroeffentliche()
