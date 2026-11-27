"""Simulator: Was hätte ein Abo im echten Bestand gemeldet?

Das ist das Messinstrument des Features. Ohne diesen Lauf ist jede Aussage über
die Trefferqualität geraten. Er fährt die vollständige Kette gegen das echte
Archiv: Themensatz -> Regel -> grobe Kandidatur -> Volltext -> Urteil.

Zwei Betriebsarten:

  python simulate_abo.py --thema "Was wird aus dem Freibad in Melle?"
      Ein Thema, ausführliche Ausgabe: erzeugte Regel, Kandidaten, Urteile.

  python simulate_abo.py --goldset pfad/zu/abo-goldset.json
      Alle Themen des Goldstandards, mit Trefferquote je Stufe. Die wichtigste
      Zahl ist der Recall der GROBEN Stufe: was der Vorfilter nicht durchlässt,
      kann kein Urteil mehr retten - dieser Verlust ist der einzige, den im
      Betrieb niemand bemerken würde.
"""

import argparse
import datetime
import json
import sys

import abo_kandidaten
import abo_korpus
import abo_ranking
import abo_regel
import abo_thema
import abo_urteil


def _im_fenster(kandidat: dict, tage: int) -> bool:
    if not tage:
        return True
    datum = kandidat.get("datum")
    if not datum:
        return True
    grenze = (datetime.date.today() - datetime.timedelta(days=tage)).isoformat()
    return str(datum) >= grenze


def kandidaten_finden(regel: dict, alle: list, *, tage: int = 0) -> list:
    """Stufe 1: Volltext-Index plus Metadaten-Vorfilter (siehe abo_kandidaten)."""
    im_fenster = [k for k in alle if _im_fenster(k, tage)]
    return abo_kandidaten.kandidaten(regel, im_fenster)


def mit_volltext(kandidaten: list, *, workers: int = 12) -> dict:
    """Volltexte aller Kandidaten laden (gecacht). Map doc-id -> Text."""
    keys = [k for kand in kandidaten for k in kand.get("text_keys") or []]
    texte = abo_korpus.volltexte(keys, workers=workers)
    return {kand["id"]: "\n".join(texte.get(k, "")
                                  for k in kand.get("text_keys") or [])
            for kand in kandidaten}


def simuliere(satz: str, *, tage: int = 90, max_urteile: int = 40,
              alle: list = None, katalog: list = None, llm=None,
              regel: dict = None, leise: bool = False) -> dict:
    """Vollständige Kette für einen Themensatz."""
    def sag(*a):
        if not leise:
            print(*a, file=sys.stderr)

    if alle is None:
        alle = abo_korpus.alle_kandidaten()
    if katalog is None:
        katalog = abo_thema.kommunen_katalog(abo_korpus.lade_index())
    if regel is None:
        sag(f"[1/4] Regel erzeugen für: {satz!r}")
        regel = abo_thema.regel_aus_satz(satz, katalog, llm=llm)

    sag(f"[2/4] Grobe Kandidatur über {len(alle)} Dokumente")
    grob = kandidaten_finden(regel, alle, tage=tage)
    sag(f"      {len(grob)} Kandidaten")

    sag("[3/4] Volltexte laden")
    texte = mit_volltext(grob)

    fein = [k for k in grob if abo_regel.matches(regel, k, texte.get(k["id"], ""))]
    sag(f"      {len(fein)} nach voller Regel (mit Volltext)")

    # Nach Relevanz, nicht nach Datum: bei breiten Themen stehen sonst 700
    # Kandidaten an und der Deckel schneidet die wichtigsten weg.
    zu_urteilen = abo_ranking.sortiere(regel, fein, texte)[:max_urteile]
    sag(f"[4/4] {len(zu_urteilen)} Urteile")

    thema = [{"satz": satz}]
    treffer = []
    if zu_urteilen:
        # llm=None lässt `beurteile` selbst auflösen — nur dann läuft das
        # Urteil auf seinem Produktions-Paar (llm.STELLEN["urteil"]) statt
        # auf dem generischen Fallback von `complete_json`.
        llm_fn = llm
        import concurrent.futures as cf
        with cf.ThreadPoolExecutor(max_workers=6) as ex:
            futs = {ex.submit(abo_urteil.beurteile, k, thema,
                              texte.get(k["id"], ""), llm=llm_fn): k
                    for k in zu_urteilen}
            for fut in cf.as_completed(futs):
                k = futs[fut]
                try:
                    urteil = fut.result()[0]
                except Exception as exc:  # pragma: no cover - Netz/LLM
                    sag(f"      Urteil fehlgeschlagen für {k['id']}: {exc}")
                    continue
                if urteil["passt"]:
                    treffer.append({"kandidat": k, "urteil": urteil})
    treffer.sort(key=lambda t: str(t["kandidat"].get("datum") or ""), reverse=True)
    return {"satz": satz, "regel": regel, "grob": grob, "fein": fein,
            "treffer": treffer, "ungeprueft": max(0, len(fein) - len(zu_urteilen))}


def _bewerte(ergebnis: dict, thema: dict) -> dict:
    """Ergebnis gegen den Goldstandard halten."""
    soll = {t["id"] for t in thema.get("treffer") or []}
    verwechslung = {t["id"] for t in thema.get("verwechslungen") or []}
    grob_ids = {k["id"] for k in ergebnis["grob"]}
    ist = {t["kandidat"]["id"] for t in ergebnis["treffer"]}
    return {
        "soll": len(soll),
        "grob_recall": len(soll & grob_ids),
        "verloren_im_vorfilter": sorted(soll - grob_ids),
        "gemeldet": len(ist),
        "richtig": len(soll & ist),
        "verpasst": sorted(soll - ist),
        "verwechslungen_gemeldet": sorted(verwechslung & ist),
        "zusaetzlich": sorted(ist - soll - verwechslung),
    }


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--thema")
    p.add_argument("--goldset")
    p.add_argument("--tage", type=int, default=90)
    p.add_argument("--max-urteile", type=int, default=40)
    p.add_argument("--json", action="store_true")
    args = p.parse_args()

    alle = abo_korpus.alle_kandidaten()
    katalog = abo_thema.kommunen_katalog(abo_korpus.lade_index())

    if args.thema:
        erg = simuliere(args.thema, tage=args.tage,
                        max_urteile=args.max_urteile, alle=alle, katalog=katalog)
        if args.json:
            print(json.dumps({k: v for k, v in erg.items() if k != "grob"},
                             ensure_ascii=False, default=str, indent=2))
            return 0
        print(f"\nREGEL: {json.dumps(erg['regel'], ensure_ascii=False)}")
        print(f"\n{len(erg['treffer'])} Treffer "
              f"(aus {len(erg['grob'])} groben / {len(erg['fein'])} feinen "
              f"Kandidaten):\n")
        for t in erg["treffer"]:
            k, u = t["kandidat"], t["urteil"]
            print(f"  {k.get('datum')}  {k['id']}  [{u['konfidenz']:.2f}]")
            print(f"     {k.get('betreff', '')[:100]}")
            print(f"     -> {u['begruendung'][:160]}")
        return 0

    if args.goldset:
        gold = json.load(open(args.goldset, encoding="utf-8"))
        gesamt = []
        for thema in gold["themen"]:
            erg = simuliere(thema["satz"], tage=0,
                            max_urteile=args.max_urteile, alle=alle,
                            katalog=katalog, leise=True)
            b = _bewerte(erg, thema)
            b["id"] = thema["id"]
            b["satz"] = thema["satz"]
            b["regel"] = erg["regel"]
            gesamt.append(b)
            print(f"\n{thema['id']}: {thema['satz']}")
            print(f"  Vorfilter fängt {b['grob_recall']}/{b['soll']} "
                  f"({len(erg['grob'])} Kandidaten insgesamt)")
            print(f"  Gemeldet {b['gemeldet']}, davon richtig {b['richtig']}")
            if b["verloren_im_vorfilter"]:
                print(f"  VERLOREN im Vorfilter: {b['verloren_im_vorfilter']}")
            if b["verwechslungen_gemeldet"]:
                print(f"  FEHLTREFFER: {b['verwechslungen_gemeldet']}")
        soll = sum(b["soll"] for b in gesamt)
        print(f"\n=== GESAMT: Vorfilter-Recall "
              f"{sum(b['grob_recall'] for b in gesamt)}/{soll}, "
              f"gemeldet richtig {sum(b['richtig'] for b in gesamt)}/{soll}, "
              f"Fehltreffer {sum(len(b['verwechslungen_gemeldet']) for b in gesamt)}")
        json.dump(gesamt, open("abo-simulation.json", "w", encoding="utf-8"),
                  ensure_ascii=False, indent=2, default=str)
        return 0

    p.error("--thema oder --goldset angeben")


if __name__ == "__main__":
    raise SystemExit(main())
