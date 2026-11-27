"""Die Storyalarm-Mail: rendern (rein, ohne Netz). Versand über `abo_mail.sende`.

Aufbau nach Variante 6, Bildschirm 7 (mockups/src/storyalarm/variante-6.html):
Kopf mit Zahl und Ort und dem Satz, dass „neu" hier „neu erfasst" heißt, dann
je Fund ein Kasten: Kategorie und Signale, der Titel als Link auf die
Fundseite, der Kurztext, das erste geprüfte Zitat, eine Fußzeile mit Datum,
Stärke und KI-Etikett, der Knopf „Fund im Ratsmonitor öffnen" und die drei
Rückmeldungen „trifft zu / kein Fund / schon bekannt". Unten der Grund des
Abos, „Abo ändern", Abbestellen und der Feedback-Knopf.

Regeln, die man dem Code nicht ansieht:

1. **Personenfunde ohne Wertung.** Ein Fund mit `satz` (wörtlicher
   Abstimmungssatz eines Personen-Signals) zeigt nur diesen Satz, nie den
   KI-Kurztext: über benannte Personen urteilt die Mail nicht.
2. **Nur geprüfte Zitate.** Aus dem Fund-Detail kommt der erste Beleg mit
   `geprueft: true`; fehlt das Detail, geht der Fund ohne Zitat raus.
3. **Rückmeldelinks ohne Login, nie über den Klick-Zähler.** Das Token
   (`analytics_pseudonym.storyalarm_token`) trägt Fund, Urteil und Adresse;
   die Route schreibt das Urteil und zeigt Link-Scannern eine
   Bestätigungsseite. Ohne Token (kein Secret) fehlt der Block, statt tote
   Links zu verschicken. Alle anderen Inhaltslinks laufen über `/api/klick`
   mit der Abo-Art `storyalarm`, der Abmeldelink nie.
4. **Deckel** `STORYALARM_MAX_FUNDE_MAIL` (Default 6): der Rest steht als
   „N weitere im Ratsmonitor" da; als geliefert gilt alles (das entscheidet
   der Lauf), sonst käme der Schwall am nächsten Morgen wieder.

Keine Gedankenstriche, auch nicht aus Fremdtext (`_t`).
"""
import datetime
import html as _html
import os
import urllib.parse

import abo_mail
import abo_storyalarm
import analytics_pseudonym
import mail_archiv
import storyalarm_katalog

DECKEL_STANDARD = 6
KI_ETIKETT = "KI-ausgearbeitet, Zitate geprüft"
KI_HINWEIS = ("Titel und Text der Funde arbeitet eine KI aus den Ratsunterlagen aus. "
              "Als wörtlich gekennzeichnete Zitate sind maschinell gegen das Dokument "
              "geprüft. Maßgeblich sind die Unterlagen selbst.")
NEU_ERFASST = ("Neu erfasst, nicht neu geschehen: Der Nachtlauf hat diese Funde gerade "
               "in den Unterlagen erkannt, die Vorgänge selbst können älter sein.")
RUECKMELDUNG_FRAGE = "Wie schätzt du den Fund ein?"
RUECKMELDUNG_HINWEIS = "Nur für dich sichtbar"
#: (Urteil im Token, Beschriftung). Werte wie im Nutzerzustand (docs/storyalarm.md).
URTEILE = (("trifft_zu", "trifft zu"), ("kein_fund", "kein Fund"),
           ("bekannt", "schon bekannt"))
STAERKE = {"stark": "stark", "mittel": "mittel"}

_TEXT, _MUTED, _LINK, _RULE, _FONT = (abo_mail._TEXT, abo_mail._MUTED, abo_mail._LINK,
                                      abo_mail._RULE, abo_mail._FONT)
MAX_BETREFF_LEN = 110


def deckel_aus_env() -> int:
    try:
        return max(1, int(os.environ.get("STORYALARM_MAX_FUNDE_MAIL") or DECKEL_STANDARD))
    except ValueError:
        return DECKEL_STANDARD


def _t(s) -> str:
    """Fremdtext: ohne Gedankenstrich (auch ohne Halbgeviertstrich), ohne
    Steuerzeichen."""
    return abo_mail._txt(str(s or "").replace(" – ", ", ").replace("–", "-"))


def _h(s) -> str:
    return _html.escape(_t(s))


def _link(pfad: str) -> str:
    return f"{abo_mail.WEB_BASIS}{pfad}"


def _a(text: str, url: str, stil: str = "") -> str:
    if not url:
        return _html.escape(text)
    return (f'<a href="{_html.escape(url, quote=True)}" style="color:{_LINK};'
            f'text-decoration:underline;{stil}">{_html.escape(text)}</a>')


def _ort(funde) -> str:
    gebiete = {f.get("gebiet") for f in funde}
    if len(gebiete) == 1:
        g = next(iter(gebiete))
        return abo_storyalarm.GEBIET_SATZ.get(g, "")
    return ""


def _ort_kurz(funde) -> str:
    gebiete = {f.get("gebiet") for f in funde}
    if len(gebiete) == 1:
        return abo_storyalarm.GEBIET_LABEL.get(next(iter(gebiete)), "")
    return ""


def betreffzeile(funde) -> str:
    """„Storyalarm <Ort>: <Titel>" bzw. „… und N weitere Funde". Gekürzt
    wird der Titel, nie der Zusatz: die Zahl ist die halbe Nachricht."""
    ort = _ort_kurz(funde)
    kopf = f"Storyalarm {ort}: " if ort else "Storyalarm: "
    rest = len(funde) - 1
    zusatz = ("" if rest <= 0 else " und 1 weiterer Fund" if rest == 1
              else f" und {rest} weitere Funde")
    titel = abo_mail._kuerze(_t(funde[0].get("titel")) or "Neuer Fund",
                             max(20, MAX_BETREFF_LEN - len(kopf) - len(zusatz)))
    return f"{kopf}{titel}{zusatz}"


def _erstes_zitat(detail):
    for b in (detail or {}).get("belege") or ():
        if isinstance(b, dict) and b.get("geprueft") is True and b.get("zitat"):
            return b
    return None


def _zitat_block(zitat: str, quelle: str) -> tuple:
    html = (f'<div style="margin:0 0 12px;">'
            f'<div style="font-size:12px;color:{_MUTED};margin-bottom:2px;">'
            f'{_html.escape(abo_mail.ZITAT_ETIKETT)}</div>'
            f'<div style="border-left:3px solid {_RULE};padding:2px 0 2px 12px;'
            f'font-style:italic;">„{_h(zitat)}“</div>'
            + (f'<div style="font-size:13px;color:{_MUTED};margin:4px 0 0 15px;">'
               f'{_h(quelle)}</div>' if quelle else "")
            + "</div>")
    text = f"{abo_mail.ZITAT_ETIKETT}: „{_t(zitat)}“" + (f" ({_t(quelle)})" if quelle else "")
    return html, text


def _rueckmeldung(fid: str, email: str) -> tuple:
    token_fn = getattr(analytics_pseudonym, "storyalarm_token", None)
    links = []
    for urteil, wort in URTEILE:
        token = token_fn(fid, urteil, email) if callable(token_fn) else None
        if not token:
            return "", ""
        links.append((wort, _link("/api/storyalarm/rueckmeldung?t="
                                  + urllib.parse.quote(str(token), safe=""))))
    zellen = "".join(
        f'<td width="33%" style="padding:0 4px;">'
        f'<a href="{_html.escape(url, quote=True)}" style="display:block;text-align:center;'
        f'border:1px solid {_RULE};border-radius:6px;padding:10px 4px;color:{_TEXT};'
        f'text-decoration:none;font-size:14px;">{_html.escape(wort)}</a></td>'
        for wort, url in links)
    html = (f'<div style="margin:18px 0 6px;font-weight:600;font-size:14px;">'
            f'{RUECKMELDUNG_FRAGE} <span style="font-weight:400;font-size:12px;'
            f'color:{_MUTED};">{RUECKMELDUNG_HINWEIS}</span></div>'
            f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
            f'style="border-collapse:collapse;margin:0 -4px;"><tr>{zellen}</tr></table>')
    text = (f"{RUECKMELDUNG_FRAGE} ({RUECKMELDUNG_HINWEIS})\n"
            + "\n".join(f"  {wort}: {url}" for wort, url in links))
    return html, text


def _fund_block(f: dict, detail, email: str, k) -> tuple:
    fid = str(f.get("id") or "")
    ziel = k(_link(f"/storyalarm/{urllib.parse.quote(fid, safe='')}"))
    kategorie = storyalarm_katalog.KATEGORIEN.get(f.get("kategorie"), "")
    signale = [storyalarm_katalog.SIGNALE.get(s, {}).get("label") or _t(s)
               for s in f.get("signale") or ()]
    titel = _t(f.get("titel")) or "Fund ohne Titel"
    satz = _t(f.get("satz"))
    h = ['<div style="padding:16px;border:1px solid %s;border-radius:8px;">' % _RULE]
    t = []
    meta = " · ".join(x for x in [kategorie, *signale] if x)
    if meta:
        h.append(f'<div style="font-size:12px;color:{_MUTED};margin:0 0 6px;">'
                 f'{_html.escape(meta)}</div>')
        t.append(meta)
    h.append(f'<div style="font-size:17px;font-weight:600;line-height:1.3;margin:0 0 8px;">'
             f'{_a(titel, ziel)}</div>')
    t.append(f"{titel}\n{ziel}")
    if satz:
        # Personenfund: nur der wörtliche Satz, keine Wertung.
        zh, zt = _zitat_block(satz, "")
        h.append(zh)
        t.append(zt)
    else:
        kurz = _t(f.get("kurz")) or _t((detail or {}).get("kurz"))
        if kurz:
            h.append(f'<p style="margin:0 0 12px;">{_html.escape(kurz)}</p>')
            t.append(kurz)
        beleg = _erstes_zitat(detail)
        if beleg:
            zh, zt = _zitat_block(beleg.get("zitat"), beleg.get("quelle"))
            h.append(zh)
            t.append(zt)
    fuss = []
    datum = abo_mail._datum(f.get("ereignis_am"))
    if datum:
        fuss.append(f"Ereignis am {datum}")
    if f.get("staerke") in STAERKE:
        fuss.append(f"Belege: {STAERKE[f['staerke']]}")
    fuss.append(KI_ETIKETT)
    h.append(f'<div style="font-size:12px;color:{_MUTED};margin:0 0 14px;">'
             f'{_html.escape(" · ".join(fuss))}</div>')
    t.append(" · ".join(fuss))
    h.append(f'<a href="{_html.escape(ziel, quote=True)}" style="display:inline-block;'
             f'background:{_LINK};color:#ffffff;text-decoration:none;font-weight:600;'
             f'padding:10px 18px;border-radius:6px;">Fund im Ratsmonitor öffnen</a>')
    rh, rt = _rueckmeldung(fid, email)
    if rh:
        h.append(rh)
        t.append(rt)
    h.append("</div>")
    return "".join(h), "\n".join(t)


def render(funde, *, abo, empfaenger, abmelde_link, details=None, heute=None,
           versandkennung=None, deckel=None):
    """(betreff, html, text) samt `.archiv` für EINE Adresse und EIN Abo.

    `funde`: Index-Einträge in Mail-Reihenfolge (`abo_storyalarm.neue_funde`).
    `details`: {fund_id: Fund-Detail} für das Zitat, darf fehlen.
    """
    heute = heute or datetime.date.today()
    funde = [f for f in funde or () if isinstance(f, dict) and f.get("id")]
    details = details or {}
    deckel = deckel or deckel_aus_env()
    betreff = betreffzeile(funde)

    # Ein Pseudonym nur für die Besitzerin; der Storyalarm kennt keine
    # Zusatz-Adressen, ein Testlauf (`--an`) klickt anonym.
    besitzerin = (analytics_pseudonym.normiere(empfaenger)
                  == analytics_pseudonym.normiere(abo.get("email")))
    pseudo = analytics_pseudonym.pseudonym(empfaenger) if besitzerin else None
    kennung = abo_mail.mail_kennung(abo.get("id"), heute)

    def k(url: str) -> str:
        return abo_mail.klick_link(url, pseudo, kennung, "storyalarm")

    n = len(funde)
    ort = _ort(funde)
    praep = ("in der" if ort.startswith("Stadt ")
             else "im" if ort.startswith(("Landkreis ", "Kreis ")) else "in")
    ueberschrift = (f"{n} neue Funde" if n != 1 else "1 neuer Fund") + (
        f" {praep} {ort}" if ort else "")
    gezeigt = funde[:deckel]
    bloecke_h, bloecke_t = [], []
    for f in gezeigt:
        bh, bt = _fund_block(f, details.get(f["id"]), empfaenger, k)
        bloecke_h.append(bh)
        bloecke_t.append(bt)
    rest = n - len(gezeigt)
    liste_link = k(_link("/storyalarm"))
    if rest > 0:
        bloecke_h.append(f'<div>{_a(f"{rest} weitere im Ratsmonitor", liste_link)}</div>')
        bloecke_t.append(f"{rest} weitere im Ratsmonitor: {liste_link}")

    grund = ("Du bekommst diese Mail, weil du den Storyalarm abonniert hast: "
             f"{abo_storyalarm.abo_grund(abo)}.")
    aendern = k(_link("/storyalarm?abo=aendern"))
    mail_id = mail_archiv.neue_mail_id(kennung.split("-", 1)[-1], heute,
                                       saat=versandkennung)
    knopf_html, knopf_text = abo_mail.feedback_knopf(mail_id, k)
    fuss_html = (f'<div style="margin-top:30px;padding-top:16px;border-top:1px solid {_RULE};'
                 f'font-size:12px;line-height:1.6;color:{_MUTED};">'
                 f'<div style="margin-bottom:6px;">{_html.escape(KI_HINWEIS)}</div>'
                 f'<div style="margin-bottom:6px;">{_html.escape(grund)}</div>'
                 f'<div>{_a("Abo ändern", aendern, f"color:{_MUTED};")}'
                 + (f' · {_a("Storyalarm abbestellen", abmelde_link, f"color:{_MUTED};")}'
                    if abmelde_link else "")
                 + "</div></div>")
    fuss_text = (f"{KI_HINWEIS}\n{grund}\nAbo ändern: {aendern}"
                 + (f"\nStoryalarm abbestellen: {abmelde_link}" if abmelde_link else ""))

    abstand = '<div style="height:18px;"></div>'
    html = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"></head>
<body style="margin:0;padding:0;">
<div style="max-width:640px;margin:0 auto;padding:26px 20px;font-family:{_FONT};
            font-size:15px;line-height:1.55;color:{_TEXT};">
  <div style="font-size:13px;color:{_MUTED};margin-bottom:14px;">Ratsmonitor · Storyalarm</div>
  <h1 style="margin:0 0 6px;font-size:20px;line-height:1.3;">{_html.escape(ueberschrift)}</h1>
  <p style="margin:0 0 20px;font-size:13px;color:{_MUTED};">{_html.escape(NEU_ERFASST)}</p>
  {abstand.join(bloecke_h)}
  {knopf_html}
  {fuss_html}
</div></body></html>"""
    text = (f"Ratsmonitor · Storyalarm\n\n{ueberschrift}\n{NEU_ERFASST}\n\n"
            + ("\n\n" + "-" * 52 + "\n\n").join(bloecke_t)
            + "\n\n" + knopf_text + "\n\n" + "-" * 52 + "\n\n" + fuss_text)
    archiv = {"mail_id": mail_id, "art": "storyalarm",
              "takt": ((abo.get("takt") or {}).get("art") or "sofort"),
              "abos": [{"abo_id": abo.get("id"), "titel": abo.get("titel") or "Storyalarm"}],
              "funde": [f["id"] for f in funde]}
    return abo_mail.Gerendert(betreff, html, text, archiv=archiv)
