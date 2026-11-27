#!/usr/bin/env python3
"""Der Zustell-Lauf des Storyalarm-Abos (Job `ratsmonitor-storyalarm-lauf`).

Stündlich von 6 bis 20 Uhr (Europe/Berlin). Kein Modell, keine Kosten: was neu
ist, steht im Index `storyalarm/index/<slug>.json` (privater Bucket), was schon
ging, am Abo (`zustellung.geliefert`). Regeln der Fälligkeit und der Auswahl:
`abo_storyalarm`; Mail: `storyalarm_mail`. Vertrag: docs/storyalarm.md § Abo.

**Ablauf je Lauf:** alle abgedeckten Indexe lesen (Leer-Signal), je fälligem
Abo die neuen Funde bestimmen, Fund-Details für das Zitat holen (best effort),
eine Mail rendern und senden, erst danach die Funde am Abo vermerken (CAS
über `abo_store.abo_aendern`, frisch gelesen).

**Regeln, die nicht aus dem Code folgen:**

1. **Vermerkt wird erst NACH erfolgreichem Versand.** Was nicht ging, kommt
   im nächsten Lauf wieder. Scheitert nur das Vermerken, baut der nächste Lauf
   dieselbe Mail mit derselben Kennung; Resend verwirft sie (Idempotency-Key,
   24 h).
2. **Leer-Signal.** Ein Index, der sich nicht lesen lässt, kein Objekt ist
   oder keinen einzigen Fund trägt, ist ein Defekt (Rechte, halber Upload,
   umgebauter Store), kein ruhiger Tag: eine eingetragene Kommune trägt
   Funde im Bestand. Dann geht nichts raus, nichts wird geschrieben, und der Deadman
   schweigt.
3. **Ein Abo kippt den Lauf nicht**, verhindert aber den Erfolgs-Ping.
4. **Kill-Switch `STORYALARM_ABO_SUPPRESS=1`** an genau einer Stelle
   (`_versende`): nichts geht raus, nichts wird vermerkt, kein Fehler.
5. **Versand-Journal je echtem Lauf**, auch bei null Mails: der Nenner von
   „Klicks je Abo-Mail" in Rollup und PostHog (Art `storyalarm`). Eigene
   Adressen und Abnahme-Identitäten bekommen die Mail, zählen aber nicht.
6. **`--an` ist ein Testlauf:** alle Mails an diese Adresse, unabhängig vom
   Takt, nichts vermerkt, kein Journal, kein Deadman.

CLI:
  ./.venv/bin/python storyalarm_abo_lauf.py --dry-run [--html-ordner DIR]
  ./.venv/bin/python storyalarm_abo_lauf.py --nur <abo-id> --an test@inbox.example.org
"""
import argparse
import datetime
import hashlib
import json
import os
import pathlib

import abo_storyalarm
import analytics_journal as aj
import analytics_pseudonym
import healthcheck as hc
import storyalarm_katalog

DEADMAN_SLUG = "storyalarm_abos"        # Env HC_PING_STORYALARM_ABOS
JOURNAL_QUELLE = "storyalarm-abo-lauf"
INDEX_PREFIX = "storyalarm/index/"
FUNDE_PREFIX = "storyalarm/funde/"


def _unterdrueckt() -> bool:
    return (os.environ.get("STORYALARM_ABO_SUPPRESS") or "").strip().lower() in (
        "1", "true", "ja")


def _versende(mail, an, betreff, html, text, kennung=None, archiv=None):
    """Der EINE Chokepoint des Versands. None = unterdrückt (Kill-Switch)."""
    if _unterdrueckt():
        print(f"[storyalarm-lauf] unterdrückt (STORYALARM_ABO_SUPPRESS): {betreff}",
              flush=True)
        return None
    return bool(mail.sende(an, betreff, html, text, idempotenz=kennung,
                           **({"archiv": archiv} if archiv else {})))


def versandkennung(adresse: str, abo_id: str, fund_ids) -> str:
    """Dieselbe Adresse, dasselbe Abo, dieselben Funde ergeben dieselbe Kennung."""
    roh = "|".join([analytics_pseudonym.normiere(adresse), str(abo_id),
                    *sorted(fund_ids)])
    return "storyalarm-" + hashlib.sha256(roh.encode("utf-8")).hexdigest()[:48]


def _maskiert(adresse: str) -> str:
    lokal, _, domain = str(adresse or "").partition("@")
    return f"{lokal[:1]}***@{domain}" if domain else "***"


def _lies_indexe(index_laden, slugs, bericht) -> list:
    """Alle Funde aller abgedeckten Slugs, oder None bei einem Defekt."""
    funde = []
    for slug in slugs:
        try:
            idx = index_laden(slug)
        except Exception as ex:  # noqa: BLE001 - Defekt, kein Absturz
            bericht["fehler"].append(("index", f"{slug}: unlesbar ({ex!r})"))
            continue
        liste = idx.get("funde") if isinstance(idx, dict) else None
        if not isinstance(liste, list) or not liste:
            bericht["fehler"].append(("index", f"{slug}: fehlt oder leer"))
            continue
        bericht["index"][slug] = len(liste)
        funde.extend(f for f in liste if isinstance(f, dict))
    return None if bericht["fehler"] else funde


def lauf(speicher, *, index_laden, mail, details_laden=None, jetzt=None, nur=None,
         an=None, dry_run=False, abmelde_link=None, journal=None, ausschluss=(),
         html_ordner=None, slugs=None) -> dict:
    """Ein vollständiger Lauf. Alle Außenkanten kommen als Argumente herein.

    `index_laden(slug) -> dict` wirft oder liefert None bei einem Defekt;
    `details_laden(slug, fund_id) -> dict|None` darf scheitern (Mail ohne
    Zitat). Rückgabe: Bericht mit `abos` (mit Mail), `mails`, `funde`,
    `index`, `fehler`.
    """
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    heute = jetzt.astimezone(abo_storyalarm.BERLIN).date()
    bericht = {"abos": 0, "mails": 0, "funde": 0, "index": {}, "fehler": [],
               "dry_run": dry_run}
    schreiben = not dry_run and not an
    slugs = slugs if slugs is not None else sorted(
        {s for liste in storyalarm_katalog.ABDECKUNG.values() for s in liste})

    alle_funde = _lies_indexe(index_laden, slugs, bericht)
    if alle_funde is None:
        return bericht

    abos = [a for a in speicher.lade_abos()
            if abo_storyalarm.ist_storyalarm_abo(a) and not a.get("beispiel")
            and a.get("aktiv", True)]
    if nur:
        abos = [a for a in abos if a.get("id") == nur]

    ausschluss = {a for a in (analytics_pseudonym.normiere(x) for x in ausschluss or ())
                  if a}
    fremd = {"mails": 0, "empfaenger": set(), "funde": set()}
    deckel = None
    for abo in abos:
        try:
            letzte = (abo.get("zustellung") or {}).get("letzte_zustellung")
            if not an and not abo_storyalarm.faellig(abo, jetzt, letzte):
                continue
            neue = abo_storyalarm.neue_funde(abo, alle_funde)
            if not neue:
                continue
            ids = [f["id"] for f in neue]
            adresse = an or abo.get("email")
            if deckel is None:
                import storyalarm_mail
                deckel = storyalarm_mail.deckel_aus_env()
            details = {}
            for f in neue[:deckel]:
                if details_laden is None:
                    break
                try:
                    d = details_laden(f.get("slug"), f["id"])
                except Exception as ex:  # noqa: BLE001 - Mail geht ohne Zitat
                    print(f"[{abo['id']}] Detail {f['id']} nicht lesbar: {ex!r}", flush=True)
                    d = None
                if isinstance(d, dict):
                    details[f["id"]] = d
            kennung = versandkennung(adresse, abo["id"], ids)
            link = abmelde_link([abo["id"]], abo.get("email")) if abmelde_link else ""
            g = mail.render(neue, abo=abo, empfaenger=adresse, abmelde_link=link,
                            details=details, heute=heute, versandkennung=kennung)
            betreff, html, text = g
            if dry_run:
                print(f"[dry-run] {_maskiert(adresse)}: {betreff} ({len(neue)} Funde: "
                      f"{', '.join(ids)})", flush=True)
                if html_ordner:
                    ordner = pathlib.Path(html_ordner)
                    ordner.mkdir(parents=True, exist_ok=True)
                    (ordner / f"storyalarm-{abo['id']}.html").write_text(
                        html, encoding="utf-8")
                bericht["mails"] += 1
                bericht["abos"] += 1
                bericht["funde"] += len(neue)
                continue
            ok = _versende(mail, adresse, betreff, html, text, kennung,
                           archiv=getattr(g, "archiv", None))
            if ok is None:
                continue
            if not ok:
                bericht["fehler"].append((abo["id"], "Versand abgelehnt"))
                continue
            bericht["mails"] += 1
            bericht["abos"] += 1
            bericht["funde"] += len(neue)
            normiert = analytics_pseudonym.normiere(adresse)
            if normiert not in ausschluss and not analytics_pseudonym.ist_testkonto(adresse):
                fremd["mails"] += 1
                fremd["empfaenger"].add(normiert)
                fremd["funde"].update(ids)
            if schreiben:
                _vermerke(speicher, abo["id"], ids, jetzt, bericht)
        except Exception as ex:  # noqa: BLE001 - ein Abo kippt den Lauf nie
            print(f"[{abo.get('id')}] FEHLER: {ex!r}", flush=True)
            bericht["fehler"].append((abo.get("id"), repr(ex)))

    if schreiben:
        _versand_journal(fremd["mails"], len(fremd["empfaenger"]), len(fremd["funde"]),
                         journal)
    return bericht


def _vermerke(speicher, abo_id, ids, jetzt, bericht):
    try:
        if speicher.abo_aendern(
                abo_id, lambda a: abo_storyalarm.merke_geliefert(a, ids, jetzt)) is None:
            print(f"[{abo_id}] Abo während des Laufs gelöscht, nichts vermerkt", flush=True)
    except Exception as ex:  # noqa: BLE001
        print(f"[{abo_id}] Vermerk nicht schreibbar: {ex!r}", flush=True)
        bericht["fehler"].append((abo_id, f"Vermerk: {ex!r}"))


def _versand_journal(mails: int, empfaenger: int, funde: int, journal=None) -> None:
    """Ein Journal-Objekt `versand` je echtem Lauf, auch bei null Mails, mit
    den Summen und denselben Zahlen als `*_storyalarm` (wie der Gremien-Lauf).
    `dokumente` zählt hier verschiedene gemeldete Funde. Fail-open."""
    detail = {"mails": mails, "empfaenger": empfaenger, "dokumente": funde,
              "mails_storyalarm": mails, "empfaenger_storyalarm": empfaenger,
              "dokumente_storyalarm": funde}
    aj.sicher_schreibe(JOURNAL_QUELLE, None, [{"art": "versand", "detail": detail}],
                       journal=journal)


def lauf_gesund(bericht: dict) -> bool:
    """Gesund heißt: kein Fehler. Ein Lauf ohne Abos oder ohne neue Funde ist
    gesund; ein unlesbarer oder leerer Index ist es nicht."""
    return not bericht.get("fehler")


def deadman(bericht: dict) -> None:
    """Nur Erfolgs-Ping, kein /fail (Grace-Zeit, s. healthcheck.py)."""
    if lauf_gesund(bericht):
        hc.ping_success(DEADMAN_SLUG)


# ---------------------------------------------------------------------------
# Außenkanten
# ---------------------------------------------------------------------------
class GcsQuelle:
    """Index und Fund-Details aus dem privaten Bucket, direkt über s3util
    (dieselben Schlüssel wie `storyalarm_store.key_index` / `key_fund`)."""

    def __init__(self, bucket=None):
        self._bucket = bucket

    def bucket(self):
        if self._bucket is None:
            import s3util
            name = s3util._ENV.get("FEEDBACK_GCS_BUCKET")
            if not name:
                raise RuntimeError("FEEDBACK_GCS_BUCKET ist nicht gesetzt")
            self._bucket = s3util.get_bucket(name)
        return self._bucket

    def index(self, slug):
        import s3util
        return s3util.get_json_with_generation(
            self.bucket(), f"{INDEX_PREFIX}{slug}.json", default=None)[0]

    def detail(self, slug, fund_id):
        import s3util
        return s3util.get_json_with_generation(
            self.bucket(), f"{FUNDE_PREFIX}{slug}/{fund_id}.json", default=None)[0]


class LokaleQuelle:
    """Lokal (`ABO_STORE=lokal`): `<ordner>/index/<slug>.json` und
    `<ordner>/funde/<slug>/<id>.json`, Ordner neben den lokalen Abos."""

    def __init__(self, ordner):
        self.ordner = pathlib.Path(ordner)

    def _lies(self, pfad):
        return json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else None

    def index(self, slug):
        return self._lies(self.ordner / "index" / f"{slug}.json")

    def detail(self, slug, fund_id):
        return self._lies(self.ordner / "funde" / slug / f"{fund_id}.json")


def quelle_aus_env():
    import abo_store
    speicher = abo_store.aus_env(datei=os.environ.get("ABO_DATEN") or None)
    if speicher.art == "lokal":
        return speicher, LokaleQuelle(pathlib.Path(speicher.datei).parent / "storyalarm")
    return speicher, GcsQuelle()


def _abmelde_link(abo_ids, adresse) -> str:
    import abo_mail
    basis = (os.environ.get("ABO_BASE_URL") or "").rstrip("/")
    if not basis:
        return ""
    return f"{basis}/abbestellen?t={abo_mail.abbestell_token_v2(abo_ids, adresse)}"


class _Mail:
    """Render aus `storyalarm_mail`, Versand über `abo_mail.sende` (Resend)."""

    def __init__(self):
        import abo_mail
        import storyalarm_mail
        self.render = storyalarm_mail.render
        self.sende = abo_mail.sende


def parse_args(argv=None):
    p = argparse.ArgumentParser(description="Zustell-Lauf des Storyalarm-Abos.")
    p.add_argument("--dry-run", action="store_true", help="nichts senden, nichts vermerken")
    p.add_argument("--nur", metavar="ABO_ID", help="nur dieses Abo")
    p.add_argument("--an", metavar="ADRESSE",
                   help="alle Mails an diese Adresse, unabhängig vom Takt, nichts vermerken")
    p.add_argument("--html-ordner", metavar="DIR",
                   help="mit --dry-run: jede Mail als HTML-Datei hier ablegen")
    return p.parse_args(argv)


def main(argv=None):
    import s3util  # lokal wie in `abo_gremien_lauf.main`: kein Netz beim Import der Tests

    args = parse_args(argv)
    print(f"[{datetime.datetime.now().isoformat(timespec='seconds')}] Storyalarm-Abo-Lauf"
          f"{' [DRY-RUN]' if args.dry_run else ''}"
          f"{' [an ' + args.an + ']' if args.an else ''}", flush=True)
    speicher, quelle = quelle_aus_env()
    bericht = lauf(speicher, index_laden=quelle.index, details_laden=quelle.detail,
                   mail=_Mail(), nur=args.nur, an=args.an, dry_run=args.dry_run,
                   abmelde_link=_abmelde_link, html_ordner=args.html_ordner,
                   ausschluss=analytics_pseudonym.ausschluss_liste(
                       s3util._ENV.get("ANALYTICS_AUSSCHLUSS_EMAILS", "")))
    print(f"Index: {bericht['index']} | Abos mit Mail: {bericht['abos']} | "
          f"Mails: {bericht['mails']} | Funde: {bericht['funde']} | "
          f"Fehler: {len(bericht['fehler'])}", flush=True)
    for aid, meldung in bericht["fehler"]:
        print(f"  FEHLER {aid}: {meldung}", flush=True)
    if not args.dry_run and not args.an and not args.nur:
        deadman(bericht)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
