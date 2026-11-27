#!/usr/bin/env python3
"""Die werktägliche Nutzungs-Mail: was die Redaktion gestern im Tool gemacht hat.

Liest ausschließlich aus PostHog Cloud EU (HogQL-Query-API) und schickt dem Admin
Mo–Fr um 6:00 eine Mail per Resend. **PostHog ist eine Ableitung des Journals,
diese Mail eine Ableitung davon** — sie schreibt nichts, nirgends.
"""
import datetime
import os
import re

import analytics_hogql
import healthcheck as hc


#: Mehr Tage holt eine Mail nie nach (nach Urlaub oder langem Ausfall).
MAX_TAGE = 7


def berichtszeitraum(heute: datetime.date, letzter: datetime.date = None):
    """Erster und letzter abgeschlossener Kalendertag, den die Mail von `heute`
    abdeckt, oder None, wenn für gestern schon eine Mail rausging.

    Nie der laufende Tag: die Journal-Ereignisse landen erst mit dem Export um
    5:15 in PostHog, dann aber unter ihrem echten Empfangstag. Mit Marker
    (`letzter` = letzter schon berichteter Tag) beginnt die Mail am Tag danach,
    so geht nach einer ausgefallenen Mail kein Tag verloren. Ohne Marker Di–Fr
    der Vortag und montags Freitag bis Sonntag: Es gibt keine Samstagsmail, der
    Freitag käme sonst in keiner Mail vor."""
    bis = heute - datetime.timedelta(days=1)
    if letzter is not None:
        if letzter >= bis:
            return None
        von = max(letzter + datetime.timedelta(days=1), bis - datetime.timedelta(days=MAX_TAGE - 1))
        return von, bis
    von = bis - datetime.timedelta(days=2) if heute.weekday() == 0 else bis
    return von, bis


# --------------------------------------------------------------------------
# Rendern (rein): Abfrage-Ergebnisse -> Betreff, HTML, Text
# --------------------------------------------------------------------------
#: Link unter jeder Mail; Projekt-ID und Dashboard der eigenen PostHog-Instanz
#: kommen aus der Umgebung (`POSTHOG_PROJECT_ID`, `POSTHOG_DASHBOARD_URL`).
DASHBOARD_URL = (os.environ.get("POSTHOG_DASHBOARD_URL")
                 or f"https://eu.posthog.com/project/{os.environ.get('POSTHOG_PROJECT_ID') or '0'}")

#: Recherche-Aktionen in Anzeige-Reihenfolge. `suchbegriff` statt
#: `search_performed`: der Suchdienst zählt jede Indexanfrage, das Protokoll
#: eine Recherche (docs/analytics.md § PostHog, Regel 3).
AKTIONEN = (
    ("suchbegriff", "Suchen"),
    ("pdf_opened", "PDFs geöffnet"),
    ("person_opened", "Personenprofile"),
    ("gremium_opened", "Gremien"),
    ("filter_used", "Filter gesetzt"),
    ("summary_regenerated", "Zusammenfassungen neu erstellt"),
    ("abo_angelegt", "Themen-Abos angelegt"),
    ("person_abo_angelegt", "Personen-Abos angelegt"),
    ("abo_klick", "Klicks aus Abo-Mails"),
    ("kalender_eintrag", "Kalendereinträge"),
    ("feedback_sent", "Feedback"),
)

BEREICHE = {"explorer": "Explorer", "sitzung": "Sitzungen", "vorlage": "Vorlagen",
            "pdf": "PDF-Ansicht", "themen-monitoring": "Themen-Abos",
            "person": "Personenprofil", "personen": "Mandatsträger",
            "gremium": "Gremien", "heute": "Heute", "statistik": "Statistik",
            "anmelden": "Anmeldung", "feedback": "Feedback"}

PROBLEME = (("$exception", "JavaScript-Fehler"), ("$rageclick", "Frust-Klicks"),
            ("$dead_click", "Klicks ohne Wirkung"))

#: Die 30-Tage-Summen, die gegen die 30 Tage davor laufen.
SUMMEN = (("aktive", "Aktive Redakteure"), ("stunden", "Arbeitszeit"),
          ("seitenaufrufe", "Seitenaufrufe"), ("suchen", "Suchen"),
          ("pdfs", "PDFs geöffnet"))

MAX_BEGRIFFE = 12

_WOCHENTAG = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")

# Inline-Farben wie in abo_mail (Gmail wirft <style>-Blöcke weg).
_TEXT = "#1f1c19"
_MUTED = "#6b6259"
_LINK = "#0f6fae"
_RULE = "#e2ddd5"
_BALKEN = "#0f6fae"
_BALKEN_WE = "#b9cfe0"
_WARN_BG = "#fff4e5"
_WARN_RAND = "#c26b00"
_FONT = ("-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,"
         "Arial,sans-serif")


def _tag(d: datetime.date) -> str:
    return f"{_WOCHENTAG[d.weekday()]} {d:%d.%m.}"


def _spanne(von: datetime.date, bis: datetime.date) -> str:
    return _tag(von) if von == bis else f"{_tag(von)}–{_tag(bis)}"


def _zahl(n) -> str:
    return f"{int(round(n or 0)):,}".replace(",", ".")


def _stunden(h) -> str:
    return f"{(h or 0):.1f}".replace(".", ",") + " h"


def _wert(schluessel, v) -> str:
    return _stunden(v) if schluessel == "stunden" else _zahl(v)


def delta(neu, alt) -> str:
    """Veränderung in Prozent mit echtem Vorzeichen; `neu`, wenn es vorher nichts gab."""
    neu, alt = neu or 0, alt or 0
    if not alt:
        return "neu" if neu else "±0 %"
    p = round((neu - alt) / alt * 100)
    return "±0 %" if p == 0 else (f"+{p} %" if p > 0 else f"−{-p} %")


def _warnung(d: dict):
    """Hinweis, wenn PostHog den Zeitraum noch nicht vollständig kennt, sonst None.

    Zwei Signale: der Export-Marker liegt hinter dem Zeitraum (Export lief nicht),
    oder PostHog kennt an einem Tag weniger Seitenaufrufe als der Rollup
    (`luecken`, Export angenommen, aber noch nicht eingelesen)."""
    stand = d.get("export_bis")
    luecken = d.get("luecken") or []
    if stand is not None and stand >= d["bis"] and not luecken:
        return None
    if stand is None or stand < d["bis"]:
        bis = f"bis {_tag(stand)}" if stand else "gar nicht"
        return (f"Daten unvollständig: Der PostHog-Export reicht nur {bis}. "
                "Seitenaufrufe, Suchen und Arbeitszeit fehlen für den Rest des Zeitraums.")
    return ("Daten unvollständig: PostHog kennt für " + ", ".join(_tag(t) for t in luecken)
            + " weniger Seitenaufrufe als die eigene Statistik.")


def _esc(s) -> str:
    import html as _h
    return _h.escape(str(s), quote=True)


def _sparkline(werte) -> str:
    stufen = "▁▂▃▄▅▆▇█"
    hoch = max(werte) if werte else 0
    if not hoch:
        return stufen[0] * len(werte)
    return "".join(stufen[min(7, round(w / hoch * 7))] for w in werte)


def _bestand_satz(b: dict) -> str:
    satz = (f"Abo-Bestand: {_zahl(b.get('aktive_abos'))} aktive Abos "
            f"({_zahl(b.get('themen_abos'))} Themen, "
            f"{_zahl(b.get('personen_abos'))} Personen) "
            f"von {_zahl(b.get('nutzer_mit_abo'))} Redakteuren")
    # Je Art nur, wenn der Snapshot sie kennt (ältere Snapshots nicht).
    t, p = b.get("nutzer_mit_themen_abo"), b.get("nutzer_mit_personen_abo")
    if t is not None and p is not None:
        satz += f" ({_zahl(t)} mit Themen-, {_zahl(p)} mit Personen-Abo)"
    return satz


def _abo_mails_satz(a: dict) -> str:
    """Versand und Klicks der Abo-Mails, je Art nur bei vollständiger Aufteilung.

    Tage vor der Aufteilung tragen keine Art: dann ergeben die Teilsummen nicht
    die Summe, und die Mail schweigt über die Arten, statt zu raten."""
    mails = int(a.get("mails") or 0)
    thema, person = int(a.get("mails_thema") or 0), int(a.get("mails_person") or 0)
    k = a.get("klicks") or {}
    kt, kp, ku = (int(k.get(x) or 0) for x in ("thema", "person", "unbekannt"))
    if thema + person != mails:
        return f"Abo-Mails: {_zahl(mails)} versandt, {_zahl(kt + kp + ku)} Klicks"
    # Klicks aus Mails von vor der Aufteilung tragen keine Art (Tokens verfallen
    # nie). Sie stehen eigens da, statt die Aufteilung zu verschweigen.
    alt = f", {_zahl(ku)} aus älteren Mails" if ku else ""
    return (f"Abo-Mails: {_zahl(mails)} versandt ({_zahl(thema)} Themen, "
            f"{_zahl(person)} Personen). Klicks: {_zahl(kt)} aus Themen-, "
            f"{_zahl(kp)} aus Personen-Mails{alt}")


def bericht_rendern(d: dict, *, namen: dict = None) -> tuple:
    """(Betreff, HTML, Text) aus den Ergebnissen von `abfragen`. Ohne Netz.

    Die Mail nennt nie ein Pseudonym und nie einen Namen neben einer
    Nutzungszahl (docs/analytics.md, Regel 2): nur Summen und Suchbegriffe."""
    namen = namen or {}
    z = d["zeitraum"]
    ausgelassen = (f"Hinweis: {_tag(d['ausgelassen'][0])} bis {_tag(d['ausgelassen'][1])} "
                   f"nicht berichtet (mehr als {MAX_TAGE} Tage seit der letzten Mail)."
                   if d.get("ausgelassen") else None)
    warnung = _warnung(d)
    spanne = _spanne(d["von"], d["bis"])
    betreff = (f"Ratsmonitor-Nutzung {spanne}: {z['aktive']} aktiv, "
               f"{_zahl(z['aktionen'].get('suchbegriff', 0))} Suchen, {_stunden(z['stunden'])}")
    if warnung:
        betreff = "[unvollständig] " + betreff

    kacheln = (("Aktive Redakteure", _zahl(z["aktive"])),
               ("davon neu", _zahl(z["neu"])),
               ("Seitenaufrufe", _zahl(z["seitenaufrufe"])),
               ("Arbeitszeit", _stunden(z["stunden"])))
    aktionen = [(t, z["aktionen"].get(k, 0)) for k, t in AKTIONEN if z["aktionen"].get(k)]
    bereiche = [(BEREICHE.get(b, b), n) for b, n in z["bereiche"]]
    kommunen = [(namen.get(s, s), nutzer, n) for s, nutzer, n in z["kommunen"]]
    begriffe = [(b, n) for b, n, _ in z["suchbegriffe"]][:MAX_BEGRIFFE]
    ohne = [(b, o) for b, _, o in z["suchbegriffe"] if o][:MAX_BEGRIFFE]
    probleme = [(t, z["probleme"].get(k, 0)) for k, t in PROBLEME]
    tage = d["tage"]
    # Ohne volle Vorperiode (Journal-Beginn 2026-08-24) kein Delta: +2400 % wäre
    # ein Artefakt des Datenbeginns, keine Entwicklung.
    vorher = d.get("summe30_vorher")
    summen = [(t, _wert(k, d["summe30"].get(k)),
               _wert(k, vorher.get(k)) if vorher else None,
               delta(d["summe30"].get(k), vorher.get(k)) if vorher else None)
              for k, t in SUMMEN]
    ohne_vergleich = (f"Vergleich mit den 30 Tagen davor ab {_tag(d['vergleich_ab'])}"
                      if not vorher and d.get("vergleich_ab") else None)
    bestand = d.get("bestand")

    # --- Text ------------------------------------------------------------
    t = []
    if warnung:
        t += [f"ACHTUNG: {warnung}", ""]
    t += [f"Ratsmonitor-Nutzung {spanne}", ""]
    if ausgelassen:
        t += [ausgelassen, ""]
    t += [f"{k}: {v}" for k, v in kacheln]
    if aktionen:
        t += ["", "Recherche:"] + [f"  {k}: {_zahl(v)}" for k, v in aktionen]
    if bereiche:
        t += ["", "Bereiche (Seitenaufrufe):"] + [f"  {k}: {_zahl(v)}" for k, v in bereiche]
    if kommunen:
        t += ["", "Kommunen (Redakteure / Aufrufe):"]
        t += [f"  {k}: {_zahl(u)} / {_zahl(n)}" for k, u, n in kommunen]
    if begriffe:
        t += ["", "Suchbegriffe:"] + [f"  {b} ({_zahl(n)})" for b, n in begriffe]
    if ohne:
        t += ["", "Suchen ohne Treffer:"] + [f"  {b} ({_zahl(n)})" for b, n in ohne]
    t += ["", "Probleme: " + ", ".join(f"{k} {_zahl(v)}" for k, v in probleme)]
    if bestand:
        t += ["", _bestand_satz(bestand)]
    if d.get("abo_mails"):
        t += [_abo_mails_satz(d["abo_mails"])]
    t += ["", "Letzte 30 Tage", ""]
    if tage:
        t += [f"Aktive je Tag ({_tag(tage[0][0])} bis {_tag(tage[-1][0])}, "
              f"höchstens {max(n for _, n in tage)}):", "  " + _sparkline([n for _, n in tage])]
    if d.get("wochen"):
        t += ["", "Aktive je Woche:"] + [f"  KW ab {w:%d.%m.}: {_zahl(n)}" for w, n in d["wochen"]]
    if vorher:
        t += ["", "30 Tage gegen die 30 Tage davor:"]
        t += [f"  {k}: {a} (davor {b}, {dl})" for k, a, b, dl in summen]
    else:
        t += ["", "Summe der letzten 30 Tage:"] + [f"  {k}: {a}" for k, a, _, _ in summen]
        if ohne_vergleich:
            t += [f"  ({ohne_vergleich})"]
    t += ["", f"Dashboard: {DASHBOARD_URL}"]
    text = "\n".join(t) + "\n"

    # --- HTML ------------------------------------------------------------
    def h2(s):
        return (f'<h2 style="font-size:15px;margin:26px 0 8px;color:{_TEXT};">{_esc(s)}</h2>')

    def liste(zeilen):
        return ('<table role="presentation" cellpadding="0" cellspacing="0" '
                'style="border-collapse:collapse;width:100%;font-size:14px;">'
                + "".join(f'<tr><td style="padding:3px 0;border-bottom:1px solid {_RULE};">'
                          f'{_esc(a)}</td><td style="padding:3px 0 3px 12px;text-align:right;'
                          f'border-bottom:1px solid {_RULE};white-space:nowrap;">{_esc(b)}</td></tr>'
                          for a, b in zeilen) + "</table>")

    h = [f'<div style="max-width:640px;margin:0 auto;padding:22px 18px;font-family:{_FONT};'
         f'color:{_TEXT};font-size:14px;line-height:1.45;">']
    if warnung:
        h.append(f'<div style="background:{_WARN_BG};border-left:4px solid {_WARN_RAND};'
                 f'padding:10px 12px;margin-bottom:16px;"><strong>{_esc(warnung)}</strong></div>')
    h.append(f'<h1 style="font-size:19px;margin:0 0 14px;">Ratsmonitor-Nutzung {_esc(spanne)}</h1>')
    if ausgelassen:
        h.append(f'<p style="margin:0 0 14px;color:{_MUTED};">{_esc(ausgelassen)}</p>')
    h.append('<table role="presentation" cellpadding="0" cellspacing="0" '
             'style="border-collapse:collapse;width:100%;"><tr>')
    for k, v in kacheln:
        h.append(f'<td style="width:25%;padding:8px 6px;border:1px solid {_RULE};text-align:center;">'
                 f'<div style="font-size:22px;font-weight:600;">{_esc(v)}</div>'
                 f'<div style="font-size:12px;color:{_MUTED};">{_esc(k)}</div></td>')
    h.append("</tr></table>")
    if aktionen:
        h += [h2("Recherche"), liste((k, _zahl(v)) for k, v in aktionen)]
    if bereiche:
        h += [h2("Bereiche (Seitenaufrufe)"), liste((k, _zahl(v)) for k, v in bereiche)]
    if kommunen:
        h += [h2("Kommunen (Redakteure / Aufrufe)"),
              liste((k, f"{_zahl(u)} / {_zahl(n)}") for k, u, n in kommunen)]
    if begriffe:
        h += [h2("Suchbegriffe"), liste((b, _zahl(n)) for b, n in begriffe)]
    if ohne:
        h += [h2("Suchen ohne Treffer"), liste((b, _zahl(n)) for b, n in ohne)]
    h += [h2("Probleme"), liste((k, _zahl(v)) for k, v in probleme)]
    if bestand:
        h.append(f'<p style="margin:14px 0 0;color:{_MUTED};">{_esc(_bestand_satz(bestand))}</p>')
    if d.get("abo_mails"):
        h.append(f'<p style="margin:6px 0 0;color:{_MUTED};">'
                 f'{_esc(_abo_mails_satz(d["abo_mails"]))}</p>')

    h.append(f'<hr style="border:0;border-top:1px solid {_RULE};margin:26px 0 0;">')
    h.append(h2("Letzte 30 Tage: aktive Redakteure je Tag"))
    if tage:
        hoch = max(n for _, n in tage) or 1
        h.append('<table role="presentation" cellpadding="0" cellspacing="0" '
                 'style="border-collapse:collapse;width:100%;"><tr>')
        for tag, n in tage:
            farbe = _BALKEN_WE if tag.weekday() >= 5 else _BALKEN
            px = max(2, round(n / hoch * 80)) if n else 0
            h.append(f'<td style="vertical-align:bottom;padding:0 1px;height:96px;" '
                     f'title="{_esc(_tag(tag))}: {n}">'
                     f'<div style="font-size:9px;color:{_MUTED};text-align:center;">{n or ""}</div>'
                     f'<div style="background:{farbe};height:{px}px;line-height:{px}px;'
                     f'font-size:1px;">&nbsp;</div></td>')
        h.append(f'</tr><tr><td colspan="{len(tage)}" style="font-size:11px;color:{_MUTED};'
                 f'padding-top:4px;">{_esc(_tag(tage[0][0]))} bis {_esc(_tag(tage[-1][0]))}, '
                 f'Wochenenden hell</td></tr></table>')
    if d.get("wochen"):
        h += [h2("Aktive Redakteure je Woche"),
              liste((f"KW ab {w:%d.%m.}", _zahl(n)) for w, n in d["wochen"])]
    zelle = f'style="text-align:right;border-bottom:1px solid {_RULE};'
    if vorher:
        h.append(h2("30 Tage gegen die 30 Tage davor"))
        kopf = ('<td style="text-align:right;">30 Tage</td><td style="text-align:right;">davor</td>'
                '<td style="text-align:right;">Veränderung</td>')
        zeilen = "".join(f'<tr><td style="padding:3px 0;border-bottom:1px solid {_RULE};">{_esc(k)}</td>'
                         f'<td {zelle}">{_esc(a)}</td><td {zelle}color:{_MUTED};">{_esc(b)}</td>'
                         f'<td {zelle}">{_esc(dl)}</td></tr>' for k, a, b, dl in summen)
    else:
        h.append(h2("Summe der letzten 30 Tage"))
        kopf = '<td style="text-align:right;">30 Tage</td>'
        zeilen = "".join(f'<tr><td style="padding:3px 0;border-bottom:1px solid {_RULE};">{_esc(k)}</td>'
                         f'<td {zelle}">{_esc(a)}</td></tr>' for k, a, _, _ in summen)
    h.append('<table role="presentation" cellpadding="0" cellspacing="0" '
             'style="border-collapse:collapse;width:100%;font-size:14px;">'
             f'<tr style="color:{_MUTED};font-size:12px;"><td></td>{kopf}</tr>{zeilen}</table>')
    if ohne_vergleich:
        h.append(f'<p style="margin:6px 0 0;font-size:12px;color:{_MUTED};">{_esc(ohne_vergleich)}</p>')
    h.append(f'<p style="margin:22px 0 0;font-size:13px;"><a href="{DASHBOARD_URL}" '
             f'style="color:{_LINK};">PostHog-Dashboard öffnen</a></p></div>')
    return betreff, "".join(h), text


# --------------------------------------------------------------------------
# Lauf
# --------------------------------------------------------------------------
STAND_KEY = "analytics/nutzungsmail/stand.json"
DEADMAN_SLUG = "nutzungsmail"   # Env HC_PING_NUTZUNGSMAIL


def luecken(von, bis, seiten_posthog: dict, rollup_seiten) -> list:
    """Tage, an denen PostHog weniger Seitenaufrufe kennt als der eigene Rollup.

    Der Export-Marker beweist nur „an PostHog übergeben“, nicht „abfragbar“:
    `/batch/` sagt 200 und liest später ein (docs/analytics.md § PostHog, 7).
    Beide Zählungen filtern denselben Eigen-Traffic; fehlt der Rollup-Tag,
    gibt es keinen Vergleich und keinen Befund."""
    out, tag = [], von
    while tag <= bis:
        soll = rollup_seiten(tag)
        if soll and (seiten_posthog.get(tag) or 0) < soll:
            out.append(tag)
        tag += datetime.timedelta(days=1)
    return out


def lauf(*, heute, speicher, abfragen, sende, empfaenger, namen=None,
         dry_run=False) -> dict:
    """Eine Nutzungs-Mail: Zeitraum aus dem Marker, Zahlen aus PostHog, Versand.

    Gesund (Deadman-Ping) nur, wenn die Mail rausging, die Daten vollständig
    waren und an einem Werktag im Zeitraum jemand aktiv war: eine Mail voller
    Nullen ist genau der stille Ausfall, den der Deadman melden soll. Der
    Marker rückt vor, sobald die Mail raus ist, auch mit Warnung (sie sagte
    es ja), damit morgen nicht derselbe Tag noch einmal kommt."""
    bericht = {"zeitraum": None, "gesendet": False, "gesund": False, "warnung": None}
    stand = speicher.stand() or {}
    letzter = stand.get("letzterBerichtstag")
    zeitraum = berichtszeitraum(heute, datetime.date.fromisoformat(letzter) if letzter else None)
    if zeitraum is None:
        # Nicht gesund: sonst holte ein Hand-Lauf nach einer Warnmail den
        # bewusst ausgebliebenen Ping nach, und der Deadman schwiege.
        print(f"[nutzungsmail] für {letzter} schon verschickt, nichts zu tun", flush=True)
        return bericht
    von, bis = bericht["zeitraum"] = zeitraum

    d = abfragen(von, bis, heute)
    d["von"], d["bis"] = von, bis
    if letzter and von > datetime.date.fromisoformat(letzter) + datetime.timedelta(days=1):
        d["ausgelassen"] = (datetime.date.fromisoformat(letzter) + datetime.timedelta(days=1),
                            von - datetime.timedelta(days=1))
    d["export_bis"] = speicher.export_bis()
    d["luecken"] = luecken(von, bis, d.get("seiten_je_tag") or {}, speicher.rollup_seiten)
    betreff, html, text = bericht_rendern(d, namen=namen)
    bericht["warnung"] = _warnung(d)
    print(f"[nutzungsmail] {betreff}", flush=True)
    if dry_run:
        print(text, flush=True)
        return bericht

    bericht["gesendet"] = bool(sende(empfaenger, betreff, html, text))
    if not bericht["gesendet"]:
        return bericht
    speicher.schreibe_stand({"letzterBerichtstag": bis.isoformat(),
                             "erzeugt": datetime.datetime.now(datetime.timezone.utc)
                             .strftime("%Y-%m-%dT%H:%M:%SZ")})
    werktag = any((von + datetime.timedelta(days=i)).weekday() < 5
                  for i in range((bis - von).days + 1))
    plausibel = d["zeitraum"]["aktive"] > 0 or not werktag
    bericht["gesund"] = not bericht["warnung"] and plausibel
    return bericht


def deadman(bericht: dict) -> None:
    """Erfolgs-Ping nur bei gesundem Lauf, nie ein /fail (s. `healthcheck.py`)."""
    if bericht.get("gesund"):
        hc.ping_success(DEADMAN_SLUG)


# --------------------------------------------------------------------------
# Außenkanten: PostHog-Query-API, GCS, Resend, CLI
# --------------------------------------------------------------------------
POSTHOG_API = "https://eu.posthog.com"
POSTHOG_PROJEKT = int(os.environ.get("POSTHOG_PROJECT_ID") or "0")
EMPFAENGER_STANDARD = "absender@example.org"
ABSENDER = "Ratsmonitor-Statistik <ratsmonitor@example.org>"

#: DIE Nutzerregel aller Abfragen, wie im Dashboard: Versand-Lauf, anonyme
#: Suchen und der Abo-Bestand tragen keine Person (docs/analytics.md § PostHog, 6).
#: Jede neue Abfrage hängt sie an, sonst zählt sie Systemereignisse als Redakteure.
# `testkonto`: Ereignisse des Test-Kontos der Browser-Abnahme, das PostHog nur
# auf ausdrücklichen Schalter startet (frontend/lib/analytics/posthog-config.ts).
NUTZER = analytics_hogql.NUTZER
#: Kalendertag in Berlin; Journal-Ereignisse tragen die Empfangszeit.
TAG = analytics_hogql.TAG

_KEY_FORM = re.compile(r"ph[xc]_[A-Za-z0-9]+")


class PosthogFehler(RuntimeError):
    pass


def posthog_abfrage(key: str, *, host: str = POSTHOG_API, projekt: int = POSTHOG_PROJEKT,
                    post=None):
    """HogQL-Abfrage-Funktion für einen Personal API Key (Scope query:read)."""
    import requests
    post = post or requests.post

    def abfrage(hogql: str) -> list:
        r = post(f"{host}/api/projects/{projekt}/query/",
                 headers={"Authorization": f"Bearer {key}"},
                 # Nach UUID dedupliziert: PostHog behält wiederholt gesendete
                 # Ereignisse teils doppelt (analytics_hogql.dedupliziert).
                 json={"query": {"kind": "HogQLQuery",
                                 "query": analytics_hogql.dedupliziert(hogql)}},
                 timeout=90)
        if r.status_code >= 300:
            raise PosthogFehler(f"PostHog {r.status_code}: "
                                + _KEY_FORM.sub("ph*_***", r.text[:300]))
        return r.json().get("results") or []
    return abfrage


def _d(x) -> datetime.date:
    return x if isinstance(x, datetime.date) else datetime.date.fromisoformat(str(x)[:10])


def _zwischen(von, bis) -> str:
    return f"{TAG} BETWEEN toDate('{von.isoformat()}') AND toDate('{bis.isoformat()}')"


def abfragen_posthog(abfrage):
    """`abfragen(von, bis, heute)` über die PostHog-Query-API: vierzehn Abfragen,
    weit unter dem Kontingent von 120 je Stunde."""

    def abfragen(von, bis, heute):
        im = f"{NUTZER} AND {_zwischen(von, bis)}"
        [[aktive, seiten, dauer_ms]] = abfrage(
            f"SELECT count(DISTINCT distinct_id), countIf(event = '$pageview'), "
            f"sumIf(toFloat(properties.dauer_ms), event = 'verweildauer') FROM events WHERE {im}")
        je_event = dict(abfrage(f"SELECT event, count() FROM events WHERE {im} "
                                f"AND {analytics_hogql.KEIN_ZWISCHENSTAND} GROUP BY event"))
        [[neu]] = abfrage(
            f"SELECT count() FROM (SELECT distinct_id, min(timestamp) AS erst FROM events "
            f"WHERE {NUTZER} GROUP BY distinct_id) WHERE toDate(toTimeZone(erst, 'Europe/Berlin')) "
            f"BETWEEN toDate('{von.isoformat()}') AND toDate('{bis.isoformat()}')")
        bereiche = abfrage(
            f"SELECT properties.bereich AS b, count() FROM events WHERE {im} "
            f"AND event = '$pageview' AND b IS NOT NULL GROUP BY b ORDER BY count() DESC LIMIT 12")
        kommunen = abfrage(
            f"SELECT properties.kommune AS k, count(DISTINCT distinct_id), "
            f"countIf(event IN ('$pageview', 'pdf_opened')) FROM events "
            f"WHERE {im} AND k IS NOT NULL AND k != '' GROUP BY k "
            f"ORDER BY count(DISTINCT distinct_id) DESC, count() DESC LIMIT 12")
        begriffe = abfrage(
            f"SELECT properties.begriff AS b, count(), countIf(toInt(properties.treffer) = 0) "
            f"FROM events WHERE {im} AND {analytics_hogql.SUCHE} AND b IS NOT NULL "
            f"GROUP BY b ORDER BY count() DESC LIMIT 50")

        a30 = heute - datetime.timedelta(days=30)
        a60 = heute - datetime.timedelta(days=60)
        gestern = heute - datetime.timedelta(days=1)
        # Seitenaufrufe je Tag OHNE Nutzerfilter (nur ohne Systemereignisse): sie
        # laufen gegen `seiten` im Rollup, und der zählt auch nicht angemeldete
        # Besucher (`anonym:web`). Mit Filter stünde fast jeder Tag als Lücke da.
        tage_roh = {_d(t): (int(n), int(s)) for t, n, s in abfrage(
            f"SELECT {TAG} AS t, count(DISTINCT if({NUTZER}, distinct_id, NULL)), "
            f"countIf(event = '$pageview') FROM events "
            f"WHERE distinct_id != 'ratsmonitor-system' AND {_zwischen(a30, gestern)} GROUP BY t")}
        tage = [(a30 + datetime.timedelta(days=i),
                 tage_roh.get(a30 + datetime.timedelta(days=i), (0, 0))[0]) for i in range(30)]
        montag = bis - datetime.timedelta(days=bis.weekday())
        w0 = montag - datetime.timedelta(weeks=4)
        wochen_roh = {_d(w): int(n) for w, n in abfrage(
            f"SELECT toStartOfWeek({TAG}, 1) AS w, count(DISTINCT distinct_id) FROM events "
            f"WHERE {NUTZER} AND {_zwischen(w0, bis)} GROUP BY w")}
        wochen = [(w0 + datetime.timedelta(weeks=i),
                   wochen_roh.get(w0 + datetime.timedelta(weeks=i), 0)) for i in range(5)]

        def summe(a, b):
            [[aktive_, dauer_, seiten_, suchen_, pdfs_]] = abfrage(
                f"SELECT count(DISTINCT distinct_id), "
                f"sumIf(toFloat(properties.dauer_ms), event = 'verweildauer'), "
                f"countIf(event = '$pageview'), countIf({analytics_hogql.SUCHE}), "
                f"countIf(event = 'pdf_opened') FROM events WHERE {NUTZER} AND {_zwischen(a, b)}")
            return {"aktive": aktive_, "stunden": (dauer_ or 0) / 3_600_000,
                    "seitenaufrufe": seiten_, "suchen": suchen_, "pdfs": pdfs_}

        [[beginn]] = abfrage(f"SELECT min({TAG}) FROM events WHERE {NUTZER}")
        beginn = _d(beginn) if beginn else heute
        vergleich_ab = beginn + datetime.timedelta(days=60)
        bestand = abfrage(
            f"SELECT toInt(properties.aktive_abos), toInt(properties.nutzer_mit_abo), "
            f"toInt(properties.themen_abos), toInt(properties.personen_abos), "
            f"toInt(properties.nutzer_mit_themen_abo), toInt(properties.nutzer_mit_personen_abo) "
            f"FROM events WHERE event = 'abo_bestand' "
            f"AND distinct_id = 'ratsmonitor-system' AND {TAG} <= toDate('{bis.isoformat()}') "
            f"ORDER BY timestamp DESC LIMIT 1")
        # Versand OHNE `NUTZER`: der Abo-Lauf schreibt als `anonym:abo-lauf`,
        # mit der Nutzerregel käme still 0 heraus. Klicks dagegen MIT ihr.
        [[mails, mails_thema, mails_person]] = abfrage(
            f"SELECT sum(toFloat(properties.mails)), sum(toFloat(properties.mails_thema)), "
            f"sum(toFloat(properties.mails_person)) FROM events WHERE event = 'versand' "
            f"AND distinct_id = 'anonym:abo-lauf' AND {_zwischen(von, bis)}")
        klicks = {"thema": 0, "person": 0, "unbekannt": 0}
        for art, n in abfrage(
                f"SELECT properties.abo_art, count() FROM events "
                f"WHERE event = 'abo_klick' AND {im} GROUP BY properties.abo_art"):
            klicks[art if art in ("thema", "person") else "unbekannt"] += int(n)
        seiten_je_tag = {t: s for t, (_, s) in tage_roh.items()}
        return {
            "zeitraum": {
                "aktive": int(aktive or 0), "neu": int(neu or 0),
                "seitenaufrufe": int(seiten or 0), "stunden": (dauer_ms or 0) / 3_600_000,
                "aktionen": {k: int(v) for k, v in je_event.items()},
                "bereiche": [(b, int(n)) for b, n in bereiche],
                "kommunen": [(k, int(u), int(n)) for k, u, n in kommunen],
                "suchbegriffe": [(b, int(n), int(o or 0)) for b, n, o in begriffe],
                "probleme": {k: int(je_event.get(k, 0)) for k, _ in PROBLEME},
            },
            "tage": tage, "wochen": wochen,
            "summe30": summe(a30, gestern),
            # Volle Vorperiode erst 60 Tage nach Datenbeginn, vorher kein Vergleich.
            "summe30_vorher": (summe(a60, a30 - datetime.timedelta(days=1))
                               if beginn <= a60 else None),
            "vergleich_ab": vergleich_ab,
            "bestand": (dict(zip(("aktive_abos", "nutzer_mit_abo", "themen_abos",
                                  "personen_abos", "nutzer_mit_themen_abo",
                                  "nutzer_mit_personen_abo"), bestand[0])) if bestand else None),
            "abo_mails": {"mails": int(mails or 0), "mails_thema": int(mails_thema or 0),
                          "mails_person": int(mails_person or 0), "klicks": klicks},
            "seiten_je_tag": seiten_je_tag,
        }
    return abfragen


def resend_sender(key: str, *, post=None):
    """`sende(empfaenger, betreff, html, text) -> bool`, nie werfend (wie abo_mail.sende)."""
    import requests
    post = post or requests.post

    def sende(empfaenger, betreff, html, text) -> bool:
        if not key:
            print("[nutzungsmail] Kein RESEND_API_KEY gesetzt, Versand übersprungen.", flush=True)
            return False
        try:
            r = post("https://api.resend.com/emails",
                     headers={"Authorization": f"Bearer {key}"},
                     json={"from": ABSENDER, "to": [e.strip() for e in empfaenger.split(",")],
                           "subject": betreff, "html": html, "text": text}, timeout=20)
            if r.status_code >= 300:
                print(f"[nutzungsmail] FEHLER Resend {r.status_code}: {r.text[:300]}", flush=True)
                return False
            print(f"[nutzungsmail] verschickt an {empfaenger} (id={r.json().get('id', '?')})",
                  flush=True)
            return True
        except Exception as exc:  # noqa: BLE001
            print(f"[nutzungsmail] FEHLER beim Versand: {exc!r}", flush=True)
            return False
    return sende


class GcsSpeicher:
    """Liest den PostHog-Export-Marker und die Rollup-Tage, hält den eigenen Marker.
    Schreibt nichts außer `STAND_KEY` (unter `analytics/`, dort darf der App-SA)."""

    def __init__(self):
        import analytics_rollup as ar
        self._ar = ar
        self._gcs = ar.GcsSpeicher()

    def stand(self) -> dict:
        return self._ar.s3util.get_json(self._gcs.privat(), STAND_KEY, default={}) or {}

    def export_bis(self):
        import analytics_posthog as aph
        s = self._ar.s3util.get_json(self._gcs.privat(), aph.STAND_KEY, default={}) or {}
        return _d(s["letzterTag"]) if s.get("letzterTag") else None

    def rollup_seiten(self, tag):
        agg = self._ar.s3util.get_json(self._gcs.privat(),
                                       f"{self._ar.TAGE_PREFIX}{tag.isoformat()}.json", default=None)
        if not agg:
            return None
        seiten = agg.get("seiten")
        return sum(seiten.values()) if isinstance(seiten, dict) else seiten

    def schreibe_stand(self, neu: dict) -> None:
        self._gcs.schreibe(STAND_KEY, neu)


def kommunen_namen() -> dict:
    """slug -> Anzeigename aus den Adapter-Registries; leer, wenn das scheitert
    (dann steht der Slug in der Mail, kein Grund für einen Abbruch)."""
    try:
        import repair_sitzungstermine as rs
        return {c["slug"]: c.get("stadt") or c["slug"] for c in rs.alle_kommunen()}
    except Exception as exc:  # noqa: BLE001
        print(f"[nutzungsmail] Kommunen-Namen nicht ladbar: {exc!r}", flush=True)
        return {}


def main(argv=None):
    import argparse
    from zoneinfo import ZoneInfo
    import s3util
    p = argparse.ArgumentParser(description="Werktägliche Nutzungs-Mail aus PostHog.")
    p.add_argument("--dry-run", action="store_true", help="nur ausgeben, nichts senden/schreiben")
    p.add_argument("--heute", metavar="YYYY-MM-DD", help="Stichtag (Test); ohne Marker-Nutzung")
    p.add_argument("--an", metavar="ADRESSE", help="Testempfänger; ohne Marker-Nutzung")
    args = p.parse_args(argv)
    env = s3util._ENV
    key = (env.get("POSTHOG_PERSONAL_KEY") or "").strip()
    if not key:
        raise SystemExit("POSTHOG_PERSONAL_KEY fehlt")
    heute = (datetime.date.fromisoformat(args.heute) if args.heute
             else datetime.datetime.now(ZoneInfo("Europe/Berlin")).date())
    speicher = GcsSpeicher()
    if args.heute or args.an:
        # Hand-Lauf auf einen Stichtag oder an einen Testempfänger: Marker weder
        # lesen noch fortschreiben, sonst fiele die 6-Uhr-Mail aus.
        class _OhneMarker(GcsSpeicher):
            def stand(self):
                return {}

            def schreibe_stand(self, neu):
                pass
        speicher = _OhneMarker()
    bericht = lauf(heute=heute, speicher=speicher,
                   abfragen=abfragen_posthog(posthog_abfrage(key)),
                   sende=resend_sender((env.get("RESEND_API_KEY") or "").strip()),
                   empfaenger=args.an or (env.get("NUTZUNGSMAIL_TO") or "").strip()
                   or EMPFAENGER_STANDARD,
                   namen=kommunen_namen(), dry_run=args.dry_run)
    print(f"[nutzungsmail] Zeitraum {bericht['zeitraum']} | gesendet {bericht['gesendet']} | "
          f"gesund {bericht['gesund']} | Warnung {bericht['warnung']}", flush=True)
    if not args.dry_run and not args.heute and not args.an:
        deadman(bericht)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
