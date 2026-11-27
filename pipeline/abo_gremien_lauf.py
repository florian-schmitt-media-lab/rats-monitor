#!/usr/bin/env python3
"""Der Zustell-Lauf der Gremien- und Sitzungs-Abos.

Eigener Job neben `abo_lauf.py`, aus zwei Gründen: er kostet kein Modell
(was neu ist, ergibt ein Schnappschuss-Diff, `abo_gremien`), und er läuft
„sofort", also stündlich kurz nach dem Scrape (`--takt stunde`, :35 von 8 bis
18 Uhr, nur Abos mit Takt `sofort`). Der Morgenlauf (`--takt morgen`, 06:35)
bedient alle Takte und holt für `sofort` die Nacht nach. Themen- und
Personen-Abos bleiben im täglichen 6:30-Lauf; `abo_lauf` überspringt diese
Typen.

**Ablauf je Lauf:** Quelle laden (Sitzungen, Vorlagen, Gremien), Leer-Signal
prüfen, je fälligem Abo den Zustand lesen, Neues gegen den Zustand bestimmen,
dann je Empfängeradresse und Takt EINE Sammelmail über alle fälligen Abos
bauen und senden, zuletzt je Abo den Zustand fortschreiben.

**Regeln, die nicht aus dem Code folgen:**

1. **Vermerkt wird je Adresse erst NACH erfolgreichem Versand.** Was an eine
   Adresse nicht ging, bleibt in `offen` und geht beim nächsten Lauf nur an
   diese Adresse. Andersherum verlöre ein Versandfehler die Meldung lautlos.
2. **Erststand still.** Ein Abo ohne Zustand (oder mit `erststand: null`,
   wenn der Dienst die Quelle beim Anlegen nicht laden konnte) bekommt beim
   ersten Sehen seinen Zustand und keine Mail.
3. **Leer-Signal.** Eine Quelle mit 0 Sitzungen oder 0 Vorlagen ist ein
   Defekt (umgebauter Index, halber Upload), kein ruhiger Tag. Dann wird
   nichts bearbeitet und nichts geschrieben (ein Diff gegen nichts striche
   den Zustand), und der Deadman schweigt.
4. **Ein Abo kippt den Lauf nicht**, verhindert aber den Erfolgs-Ping.
5. **Kill-Switch `GREMIEN_ABO_SUPPRESS=1`** an genau einer Stelle
   (`_versende`): nichts geht raus, alles bleibt offen, nichts gilt als Fehler.
6. **Versand-Journal je echtem Lauf** (`_versand_journal`), auch ohne Mail:
   der Nenner von „Klicks je versandter Abo-Mail" in Rollup und PostHog.
   Eigene Adressen (`ausschluss`) und Abnahme-Identitäten bekommen die Mail,
   zählen dort aber nicht, wie im Themen-Lauf.

CLI:
  ./.venv/bin/python abo_gremien_lauf.py --takt morgen --dry-run
  ./.venv/bin/python abo_gremien_lauf.py --takt stunde
  ./.venv/bin/python abo_gremien_lauf.py --nur <abo-id> --an test@inbox.example.org
"""
import argparse
import datetime
import hashlib
import os

import abo_gremien
import analytics_journal as aj
import analytics_pseudonym
import healthcheck as hc

DEADMAN_SLUG = "gremien_abos"        # Env HC_PING_GREMIEN_ABOS
TAKT_MODI = ("morgen", "stunde")


def _unterdrueckt() -> bool:
    return (os.environ.get("GREMIEN_ABO_SUPPRESS") or "").strip() in ("1", "true", "ja")


def _versende(mail, an, betreff, html, text, kennung=None, archiv=None):
    """Der EINE Chokepoint des Versands. None = unterdrückt (Kill-Switch).

    `archiv` ist der Abzug der Mail (abo_mail.Gerendert) für den Feedback-Knopf."""
    if _unterdrueckt():
        print(f"[gremien-lauf] unterdrückt (GREMIEN_ABO_SUPPRESS): {betreff}", flush=True)
        return None
    return bool(mail.sende(an, betreff, html, text, idempotenz=kennung,
                           **({"archiv": archiv} if archiv else {})))


def versandkennung(adresse: str, takt: str, ereignis_ids) -> str:
    """Stabile Kennung einer Sammelmail: dieselbe Adresse, derselbe Takt,
    dieselben Meldungen ergeben dieselbe Kennung.

    Vermerkt wird erst nach dem Versand. Scheitert genau dieses Schreiben (oder
    laufen zwei Ausführungen gleichzeitig), baut der nächste Lauf dieselbe Mail
    noch einmal; Resend verwirft sie anhand der Kennung (Idempotency-Key, 24 h)."""
    roh = "|".join([adresse.strip().lower(), takt, *sorted(ereignis_ids)])
    return "gremien-" + hashlib.sha256(roh.encode("utf-8")).hexdigest()[:48]


def _maskiert(adresse: str) -> str:
    lokal, _, domain = str(adresse or "").partition("@")
    return f"{lokal[:1]}***@{domain}" if domain else "***"


def _arten_kurz(ereignisse) -> str:
    """„Protokollauszug veröffentlicht ×46, Neue Vorlage ×3" für den Probelauf."""
    zaehler = {}
    for e in ereignisse:
        t = abo_gremien.art_text(e.get("art"))
        zaehler[t] = zaehler.get(t, 0) + 1
    return ", ".join(f"{t} ×{n}" if n > 1 else t for t, n in zaehler.items())


def buendel(arbeit: list, adressen_von) -> dict:
    """{(adresse, takt): [{"abo", "ereignisse"}]} über alle bearbeiteten Abos.

    Gremien-Abos stehen vor Sitzungs-Abos. Ein Ereignis, das schon im Block
    eines Gremien-Abos derselben Mail steht, fällt aus dem Sitzungs-Block:
    dieselbe Tagesordnung zweimal in einer Mail wirkt wie ein Fehler.
    """
    out = {}
    reihe = sorted(arbeit, key=lambda w: (w["abo"].get("typ") != "gremium",
                                          (w["abo"].get("titel") or "").lower()))
    for w in reihe:
        abo = w["abo"]
        takt = abo_gremien.normiere_takt(abo.get("takt"), abo.get("typ"))
        for adresse in adressen_von(abo):
            ev = abo_gremien.offen_fuer(w["stand"], w["ereignisse"], adresse)
            if not ev:
                continue
            liste = out.setdefault((adresse, takt), [])
            schon = {e["id"] for eintrag in liste for e in eintrag["ereignisse"]}
            liste.append({"abo": abo, "ereignisse": [e for e in ev if e["id"] not in schon],
                          "alle": ev})
    for liste in out.values():
        liste[:] = [e for e in liste if e["ereignisse"] or e["alle"]]
    return out


def lauf(speicher, stand_speicher, *, quelle, mail, takt="morgen", jetzt=None,
         nur=None, an=None, dry_run=False, abmelde_link=None, journal=None,
         ausschluss=()) -> dict:
    """Ein vollständiger Lauf. Alle Außenkanten kommen als Argumente herein.

    `an`: alle Mails an diese eine Adresse und NICHTS vermerken (Testlauf).
    `ausschluss`: eigene Adressen; sie bekommen ihre Mail, zählen aber nicht im
    Versand-Journal (`journal`, Standard ist das echte).
    Rückgabe: Bericht mit `abos` (bearbeitet), `erststand`, `mails`,
    `ereignisse`, `empfaenger`, `quelle`, `fehler`.
    """
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    heute = jetzt.date()
    bericht = {"abos": 0, "erststand": 0, "mails": 0, "ereignisse": 0,
               "empfaenger": 0, "fehler": [], "takt": takt, "dry_run": dry_run}
    schreiben = not dry_run and not an

    q = quelle()
    bericht["quelle"] = {"sitzungen": len(q.sitzungen), "vorlagen": len(q.vorlagen)}
    if not q.sitzungen or not q.vorlagen:
        bericht["fehler"].append(
            ("quelle", f"{len(q.sitzungen)} Sitzungen, {len(q.vorlagen)} Vorlagen"))
        return bericht

    abos = [a for a in speicher.lade_abos()
            if abo_gremien.ist_gremien_abo(a) and not a.get("beispiel")]
    if nur:
        abos = [a for a in abos if a.get("id") == nur]

    arbeit = []
    for abo in abos:
        try:
            stand = stand_speicher.lese(abo["id"])
            if not abo_gremien.faellig(abo, stand, takt, jetzt):
                continue
            bericht["abos"] += 1
            sitzungen, vorlagen = q.fuer_abo(abo, heute)
            if not stand or not stand.get("erststand"):
                bericht["erststand"] += 1
                if schreiben:
                    _erststand(stand_speicher, abo["id"], stand, sitzungen, vorlagen, jetzt)
                continue
            neu = abo_gremien.ereignisse(abo, stand, sitzungen, vorlagen, heute)
            offen = list(((stand.get("offen") or {}).values()))
            ids = {e["id"] for e in neu}
            ev = [e for e in offen if e.get("id") not in ids] + neu
            arbeit.append({"abo": abo, "stand": stand, "sitzungen": sitzungen,
                           "vorlagen": vorlagen, "ereignisse": ev})
        except Exception as ex:  # noqa: BLE001 - ein Abo kippt den Lauf nie
            print(f"[{abo.get('id')}] FEHLER: {ex!r}", flush=True)
            bericht["fehler"].append((abo.get("id"), repr(ex)))

    def adressen_von(abo):
        return [an] if an else abo_gremien.empfaenger_adressen(abo)

    mails_je_abo = {}
    zugestellt = {}            # abo_id -> {ereignis_id: [adressen]}
    gemeldete_ids = set()
    empfaenger = set()
    # Fürs Versand-Journal nur, was an fremde Adressen ging. Gezählt statt
    # abgezogen: `dokumente` sind verschiedene Meldungen, und dieselbe Meldung
    # an Florian und an eine Kollegin bleibt eine gemeldete Meldung.
    ausschluss = {a for a in (analytics_pseudonym.normiere(x)
                              for x in (ausschluss or ())) if a}
    fremd = {"mails": 0, "empfaenger": set(), "ids": set()}
    for (adresse, takt_abo), eintraege in buendel(arbeit, adressen_von).items():
        # Die KI-Kurzzusammenfassung kommt erst hier an die Meldung, an eine
        # Kopie: im Zustand (`offen`) stünde sonst beim Nachholen ein alter Text.
        sichtbar = [dict(e, ereignisse=[dict(x, kurz=q.kurzfassung(x))
                                        for x in e["ereignisse"]])
                    for e in eintraege if e["ereignisse"]]
        anzahl = sum(len(e["ereignisse"]) for e in sichtbar)
        abo_ids = [e["abo"]["id"] for e in eintraege]
        if dry_run:
            print(f"[dry-run] {_maskiert(adresse)} ({takt_abo}): {anzahl} Meldung(en) "
                  f"aus {len(sichtbar)} Abo(s): "
                  + "; ".join(f"{e['abo'].get('titel')}: " + _arten_kurz(e["ereignisse"])
                              for e in sichtbar), flush=True)
            bericht["mails"] += 1
            gemeldete_ids.update(x["id"] for e in eintraege for x in e["alle"])
            continue
        try:
            link = abmelde_link(abo_ids, adresse) if abmelde_link else ""
            kennung = versandkennung(adresse, takt_abo,
                                     (x["id"] for e in eintraege for x in e["alle"]))
            g = mail.render(sichtbar, empfaenger=adresse, takt=takt_abo,
                            abmelde_link=link, heute=heute, versandkennung=kennung)
            betreff, html, text = g
            ok = _versende(mail, adresse, betreff, html, text, kennung,
                           archiv=getattr(g, "archiv", None))
        except Exception as ex:  # noqa: BLE001 - eine Mail kippt den Lauf nie
            print(f"[gremien-lauf] Mail an {_maskiert(adresse)} gescheitert: {ex!r}",
                  flush=True)
            ok = False
        if ok is None:
            continue
        if not ok:
            bericht["fehler"].append((",".join(abo_ids), "Versand abgelehnt"))
            continue
        bericht["mails"] += 1
        empfaenger.add(adresse)
        normiert = analytics_pseudonym.normiere(adresse)
        if normiert not in ausschluss and not analytics_pseudonym.ist_testkonto(adresse):
            fremd["mails"] += 1
            fremd["empfaenger"].add(normiert)
            fremd["ids"].update(x["id"] for e in eintraege for x in e["alle"])
        for e in eintraege:
            aid = e["abo"]["id"]
            mails_je_abo[aid] = mails_je_abo.get(aid, 0) + 1
            for x in e["alle"]:
                zugestellt.setdefault(aid, {}).setdefault(x["id"], []).append(adresse)
                gemeldete_ids.add(x["id"])
    bericht["empfaenger"] = len(empfaenger)
    # Verschiedene Meldungen, nicht Zeilen: dieselbe Meldung an drei Adressen
    # ist eine Neuigkeit.
    bericht["ereignisse"] = len(gemeldete_ids)

    if schreiben:
        for w in arbeit:
            _schreibe(stand_speicher, w, zugestellt.get(w["abo"]["id"]) or {},
                      adressen_von(w["abo"]), jetzt, mails_je_abo.get(w["abo"]["id"], 0),
                      bericht)
        _versand_journal(fremd["mails"], len(fremd["empfaenger"]), len(fremd["ids"]),
                         journal)
    return bericht


def _versand_journal(mails: int, empfaenger: int, dokumente: int, journal=None) -> None:
    """Ein Journal-Objekt `versand` je Lauf, auch bei null Mails: „nichts
    zugestellt" ist eine Aussage, ein fehlendes Objekt nicht von einem
    ausgefallenen Job zu unterscheiden (wie `abo_lauf._versand_journal`).

    Die Summen stehen neben den Art-Feldern `*_gremium`, damit Rollup und
    PostHog Themen-, Personen- und Gremien-Mails getrennt UND zusammen zählen.
    Nicht geschrieben wird bei Probelauf, Testlauf (`--an`) und kaputter
    Quelle (dann gab es keinen Lauf, der etwas zustellen konnte). Fail-open."""
    detail = {"mails": mails, "empfaenger": empfaenger, "dokumente": dokumente,
              "mails_gremium": mails, "empfaenger_gremium": empfaenger,
              "dokumente_gremium": dokumente}
    aj.sicher_schreibe("gremien-abo-lauf", None, [{"art": "versand", "detail": detail}],
                       journal=journal)


def _erststand(stand_speicher, abo_id, stand, sitzungen, vorlagen, jetzt):
    neu = abo_gremien.erststand(abo_id, sitzungen, vorlagen, jetzt)
    if stand is None:
        if stand_speicher.anlegen(abo_id, neu):
            return
    # Vorhanden, aber ohne Erststand (der Dienst konnte die Quelle beim
    # Anlegen nicht laden): ergänzen, Vermerke bleiben stehen.
    def setze(alt):
        if alt.get("erststand"):
            return None
        return {**alt, **{k: neu[k] for k in ("sitzungen", "vorlagen", "erststand",
                                              "letzter_lauf")}}
    stand_speicher.aendere(abo_id, setze)


def _schreibe(stand_speicher, w, zugestellt, adressen, jetzt, mails, bericht):
    """Zustand fortschreiben: Schnappschuss ergänzen, Vermerk je Adresse."""
    def setze(alt):
        fort = abo_gremien.fortgeschrieben(alt, w["sitzungen"], w["vorlagen"], jetzt)
        return abo_gremien.vermerke(fort, w["ereignisse"], zugestellt, adressen,
                                    jetzt, mails=mails)
    try:
        if stand_speicher.aendere(w["abo"]["id"], setze) is None:
            print(f"[{w['abo']['id']}] Zustand während des Laufs gelöscht, "
                  f"nichts geschrieben", flush=True)
    except Exception as ex:  # noqa: BLE001
        print(f"[{w['abo']['id']}] Zustand nicht schreibbar: {ex!r}", flush=True)
        bericht["fehler"].append((w["abo"]["id"], f"Zustand: {ex!r}"))


def lauf_gesund(bericht: dict) -> bool:
    """Gesund heißt: kein Fehler. Ein Lauf ohne Abos oder ohne Neuigkeiten ist
    gesund; eine leere Quelle ist es nicht (sie steht in `fehler`)."""
    return not bericht.get("fehler")


def deadman(bericht: dict) -> None:
    """Nur Erfolgs-Ping, kein /fail (Grace-Zeit, s. healthcheck.py)."""
    if lauf_gesund(bericht):
        hc.ping_success(DEADMAN_SLUG)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------
def _abmelde_link(abo_ids, adresse) -> str:
    import abo_mail
    basis = (os.environ.get("ABO_BASE_URL") or "").rstrip("/")
    if not basis:
        return ""
    return f"{basis}/abbestellen?t={abo_mail.abbestell_token_v2(abo_ids, adresse)}"


class _Mail:
    """Render aus `abo_gremien_mail`, Versand über `abo_mail.sende` (Resend)."""

    def __init__(self):
        import abo_gremien_mail
        import abo_mail
        self._render = abo_gremien_mail.render
        self.sende = abo_mail.sende

    def render(self, eintraege, *, empfaenger, takt, abmelde_link, heute=None):
        return self._render(eintraege, empfaenger=empfaenger, takt=takt,
                            abmelde_link=abmelde_link, heute=heute)


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Zustell-Lauf der Gremien- und Sitzungs-Abos.")
    p.add_argument("--takt", choices=TAKT_MODI, default="morgen",
                   help="morgen = alle Takte (06:35), stunde = nur sofort (8–18 Uhr)")
    p.add_argument("--dry-run", action="store_true", help="nichts senden, nichts vermerken")
    p.add_argument("--nur", metavar="ABO_ID", help="nur dieses Abo")
    p.add_argument("--an", metavar="ADRESSE",
                   help="alle Mails an diese Adresse, nichts vermerken (Testlauf)")
    return p.parse_args(argv)


def main(argv=None):
    import abo_gremien_quelle
    import abo_gremien_stand
    import abo_store
    import s3util  # lokal wie in `abo_lauf.main`: kein Netz beim Import der Tests

    args = parse_args(argv)
    print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] Gremien-Abo-Lauf "
          f"({args.takt}){' [DRY-RUN]' if args.dry_run else ''}"
          f"{' [an ' + args.an + ']' if args.an else ''}", flush=True)
    # ABO_DATEN wie beim Dienst: lokal liegen Abos und Zustand nebeneinander.
    bericht = lauf(abo_store.aus_env(datei=os.environ.get("ABO_DATEN") or None),
                   abo_gremien_stand.aus_env(),
                   quelle=abo_gremien_quelle.lade, mail=_Mail(), takt=args.takt,
                   nur=args.nur, an=args.an, dry_run=args.dry_run,
                   abmelde_link=_abmelde_link,
                   ausschluss=analytics_pseudonym.ausschluss_liste(
                       s3util._ENV.get("ANALYTICS_AUSSCHLUSS_EMAILS", "")))
    q = bericht.get("quelle") or {}
    print(f"Quelle: {q.get('sitzungen', 0)} Sitzungen, {q.get('vorlagen', 0)} Vorlagen | "
          f"Abos bearbeitet: {bericht['abos']} (Erststand {bericht['erststand']}) | "
          f"Mails: {bericht['mails']} | Meldungen: {bericht['ereignisse']} | "
          f"Fehler: {len(bericht['fehler'])}", flush=True)
    for aid, meldung in bericht["fehler"]:
        print(f"  FEHLER {aid}: {meldung}", flush=True)
    if not args.dry_run and not args.an and not args.nur:
        deadman(bericht)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
