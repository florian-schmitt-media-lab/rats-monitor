"""Die Sammelmail der Gremien- und Sitzungs-Abos: rendern (rein, ohne Netz).

Eine Mail je Empfängeradresse und Takt über alle fälligen Abos. Sie muss in
drei Sekunden beantworten: in welchem Gremium tut sich was, bei welcher
Sitzung, und was genau (Tagesordnung, Protokoll, Vorlage). Deshalb:

- **je Abo ein Block** (Gremium mit Kommune bzw. die eine Sitzung),
- darin **je Sitzung eine Zwischenzeile** („Sitzung am 22.10.2026, 18:00 Uhr")
  mit Link auf die Sitzungsseite im Ratsmonitor,
- darunter **je Art eine Zeile**: 47 Protokollauszüge derselben Sitzung sind
  EINE Zeile „Protokollauszüge veröffentlicht (47)", nicht 47. Vorlagen und
  Anlagen stehen einzeln, denn dort ist der Titel die Nachricht.

**Schwall-Deckel:** mehr als `DECKEL` Zeilen je Mail (Archiv-Import, neues
Portal) → der Rest steht als „N weitere im Ratsmonitor" da (N zählt Meldungen). Als gemeldet gilt
trotzdem alles (das entscheidet der Lauf), sonst käme der Schwall morgen wieder.

**Abmeldelink je Adresse.** Der Link trägt die Abos dieser Mail und die
Adresse (v2-Token, `abo_mail.abbestell_token_v2`) und meldet nur diese Adresse
ab. Die Fußzeile sagt das ausdrücklich, damit eine Kollegin auf dem
Team-Verteiler nicht zögert, weil sie fürchtet, alle abzumelden.

**Klick-Zähler:** jeder Inhaltslink (Blockkopf, Sitzungszeile, jede Zeile,
„N weitere") läuft über `/api/klick` mit der Abo-Art `gremium`, in HTML und
Text. Der Abmeldelink nie: er ist kein Inhalt, und gewickelt zählte jede
Abmeldung als Klick. Ohne Secret bleiben die Direktlinks stehen
(`abo_mail.klick_link`, fail-open).

Keine Gedankenstriche, auch nicht aus Fremdtext (Projektregel, `_t`).
Versand über `abo_mail.sende`.
"""
import datetime
import html as _html
import re

import abo_gremien
import abo_mail
import analytics_pseudonym
import mail_archiv

DECKEL = 40

TAKT_LABEL = {"sofort": "Neu", "taeglich": "Täglich", "woechentlich": "Wöchentlich",
              "2wochen": "Alle 2 Wochen", "3wochen": "Alle 3 Wochen",
              "4wochen": "Alle 4 Wochen"}

# Mehrzahl für zusammengefasste Zeilen derselben Art an einer Sitzung.
_MEHRZAHL = {
    "protokoll": "Protokolle veröffentlicht",
    "protokollauszug": "Protokollauszüge veröffentlicht",
    "beschlussuebersicht": "Beschlussübersichten veröffentlicht",
    "tagesordnung": "Tagesordnungen veröffentlicht",
    "einladung": "Einladungen veröffentlicht",
    "anlage": "Neue Anlagen zur Sitzung",
}
#: Fußzeile, sobald die Mail KI-Text trägt. Anders als in den Themen-Abos
#: (`abo_mail.KI_HINWEIS`) ohne den Satz über geprüfte Zitate: hier gibt es keine.
KI_HINWEIS = ("Die Kurzzusammenfassungen formuliert eine KI aus dem Dokumenttext. "
              "Maßgeblich ist das Dokument selbst.")

#: Meldungen, zu denen die KI-Vorschau aus der Einladung gehört
#: (`data/sitzungs-summaries.json`). Zum Protokoll nicht: dann ist die Sitzung
#: vorbei, und die Vorschau beschreibt nur, was geplant war.
_MIT_VORSCHAU = ("sitzung_neu", "tagesordnung_neu", "tagesordnung_geaendert",
                 "tagesordnung", "einladung")
VORSCHAU_ETIKETT = abo_mail.KI_ETIKETT + " der Einladung"

# Einzeln aufgeführte Arten: hier ist der Titel die Nachricht.
_EINZELN = ("vorlage_neu", "anlage_neu")

_TEXT, _MUTED, _LINK, _RULE, _FONT = (abo_mail._TEXT, abo_mail._MUTED, abo_mail._LINK,
                                      abo_mail._RULE, abo_mail._FONT)


def _t(s) -> str:
    """Fremdtext für die Textfassung: ohne Gedankenstrich (auch ohne den
    freistehenden Halbgeviertstrich), ohne Steuerzeichen."""
    return abo_mail._txt(str(s or "").replace(" – ", ", "))


def _h(s) -> str:
    return _html.escape(_t(s))


_FETT = re.compile(r"\*\*(.+?)\*\*")
_ABSATZ = re.compile(r"\n\s*\n")


def _absaetze(s) -> list:
    """Absätze einer Kurzzusammenfassung, je Absatz entschärft (`_t`)."""
    return [a for a in (_t(x) for x in _ABSATZ.split(str(s or ""))) if a]


def _kurz_text(s) -> str:
    """Die Kurzzusammenfassung für die Textfassung: `**fett**` ohne Sterne."""
    return " ".join(a.replace("**", "") for a in _absaetze(s))


def _kurz_html(s) -> str:
    """Die Kurzzusammenfassung fürs HTML: `**fett**` wie auf der Vorlagenseite
    (lib/parse-bold.ts), übrige Sterne fallen weg."""
    return "".join(
        f'<div style="margin:0 0 4px;">'
        + _FETT.sub(lambda m: f'<strong style="color:{_TEXT};">{m.group(1)}</strong>',
                    _html.escape(a)).replace("**", "")
        + "</div>"
        for a in _absaetze(s))


def _link(pfad: str) -> str:
    return f"{abo_mail.WEB_BASIS}{pfad}" if pfad else ""


def _gremium_label(abo: dict) -> str:
    g = (abo or {}).get("gremium") or {}
    name = _t(g.get("name") or abo.get("titel") or "Gremium")
    stadt = _t(g.get("stadt"))
    if stadt and stadt.lower() not in name.lower():
        return f"{name} {stadt}"
    return name


def _im(label: str) -> str:
    """„im Bauausschuss", aber „in der Gemeindevertretung". Eine Heuristik
    über die Endung; die Gremien heißen fast alle -ausschuss, -rat, -tag."""
    erstes = label.split(" ")[0].lower()
    weiblich = ("ung", "ion", "versammlung", "konferenz", "kammer", "runde")
    return f"in der {label}" if erstes.endswith(weiblich) else f"im {label}"


def _gremien_schluessel(abo: dict) -> str:
    g = (abo or {}).get("gremium") or {}
    return g.get("id") or f"{g.get('slug')}|{abo_gremien.normiere_adresse(g.get('name'))}"


def betreffzeile(eintraege, takt: str) -> str:
    alle = [e for x in eintraege for e in x["ereignisse"]]
    n = len(alle)
    gremien = {_gremien_schluessel(x["abo"]) for x in eintraege if x["ereignisse"]}
    erster = next((x["abo"] for x in eintraege if x["ereignisse"]), {})
    if n == 1:
        betreff = f"Neu {_im(_gremium_label(erster))}: {abo_gremien.art_text(alle[0]['art'])}"
    else:
        vorne = TAKT_LABEL.get(takt, "Neu")
        if len(gremien) == 1:
            betreff = f"{vorne}: {n} Neuigkeiten {_im(_gremium_label(erster))}"
        else:
            betreff = f"{vorne}: {n} Neuigkeiten aus {len(gremien)} Gremien"
    return abo_mail._kuerze(betreff, abo_mail.MAX_BETREFF_LEN)


def _datum(iso) -> str:
    return abo_mail._datum(iso)


def _sitzungs_zeile(e: dict) -> str:
    teile = [f"Sitzung am {_datum(e.get('sitzungsdatum'))}" if e.get("sitzungsdatum")
             else "Ohne Sitzungstermin"]
    if e.get("uhrzeit"):
        teile[0] += f", {_t(e['uhrzeit'])} Uhr"
    return teile[0]


def _zeilen(ereignisse: list) -> list:
    """Ereignisse eines Blocks -> [(gruppen_kopf, link, [(text, link, anzahl,
    kurz)], vorschau)].

    Gruppiert je Sitzung (bzw. Sitzungstag bei Vorlagen ohne Sitzungs-Id), in
    der Reihenfolge des ersten Auftretens; je Art eine Zeile."""
    gruppen = {}
    for e in ereignisse:
        schluessel = e.get("sid") or e.get("sitzungsdatum") or ""
        g = gruppen.setdefault(schluessel, {"kopf": e, "arten": {}, "einzeln": [],
                                            "vorschau": None})
        if e.get("art") in _MIT_VORSCHAU and not _absaetze(g["vorschau"]):
            g["vorschau"] = e.get("kurz")
        if g["kopf"].get("sid") is None and e.get("sid"):
            g["kopf"] = e
        if e.get("art") in _EINZELN:
            g["einzeln"].append(e)
        else:
            g["arten"].setdefault(e.get("art"), []).append(e)
    out = []
    for g in gruppen.values():
        kopf = g["kopf"]
        sitzung_link = _link(abo_mail._pfad_aus_id("sitzung", kopf.get("sid")))
        zeilen = []
        for art, liste in g["arten"].items():
            if art in ("tagesordnung_neu", "tagesordnung_geaendert"):
                e = liste[-1]
                text = abo_gremien.art_text(art)
                if e.get("tops_n"):
                    text += f" ({e['tops_n']} Punkte)"
                zeilen.append((text, sitzung_link, len(liste), None))
            elif len(liste) > 1:
                zeilen.append((f"{_MEHRZAHL.get(art, abo_gremien.art_text(art))} "
                               f"({len(liste)})", sitzung_link, len(liste), None))
            else:
                zeilen.append((abo_gremien.art_text(art), sitzung_link, 1, None))
        for e in g["einzeln"]:
            vorlage_link = _link(abo_mail._pfad_aus_id("vorlage", e.get("vid")))
            if e.get("art") == "anlage_neu":
                text = f"Neue Anlage zu {_t(e.get('vorlage') or 'einer Vorlage')}: {_t(e.get('titel'))}"
            else:
                text = f"Neue Vorlage: {_t(e.get('titel'))}"
            kurz = e.get("kurz") if e.get("art") == "vorlage_neu" else None
            zeilen.append((text, vorlage_link or sitzung_link, 1, kurz))
        out.append((_sitzungs_zeile(kopf), sitzung_link, zeilen, g["vorschau"]))
    return out


def _block_kopf(abo: dict) -> tuple:
    g = (abo or {}).get("gremium") or {}
    if abo.get("typ") == "sitzung":
        s = abo.get("sitzung") or {}
        text = f"Sitzung {_t(g.get('name') or abo.get('titel'))}, {_t(g.get('stadt'))}"
        return text.rstrip(", "), _link(abo_mail._pfad_aus_id("sitzung", s.get("id")))
    text = f"{_t(g.get('name') or abo.get('titel'))}, {_t(g.get('stadt'))}".rstrip(", ")
    return text, _link(abo_mail._pfad_aus_id("gremium", g.get("id")))


def _ki_block(etikett: str, kurz) -> str:
    """Etikett und Kurzzusammenfassung, bündig unter ihrer Zeile und leiser
    als sie: die Zeile bleibt die Nachricht, der Text hilft beim Entscheiden,
    ob sich der Klick lohnt."""
    return (f'<div style="margin:2px 0 10px 12px;font-size:14px;">'
            f'<div style="font-size:12px;color:{_MUTED};margin-bottom:2px;">'
            f'{_html.escape(etikett)}</div>{_kurz_html(kurz)}</div>')


def _a(text: str, url: str, stil: str = "") -> str:
    if not url:
        return _html.escape(text)
    return (f'<a href="{_html.escape(url, quote=True)}" style="color:{_LINK};'
            f'text-decoration:underline;{stil}">{_html.escape(text)}</a>')


def render(eintraege, *, empfaenger, takt, abmelde_link, heute=None, versandkennung=None):
    """(betreff, html, text) für EINE Adresse und EINEN Takt.

    `versandkennung` (Idempotency-Key des Laufs) macht die Mail-Id des
    Feedback-Knopfs stabil, s. `mail_archiv.neue_mail_id`.

    `eintraege` = [{"abo": …, "ereignisse": […]}], Gremien-Abos zuerst (die
    Reihenfolge legt der Lauf fest, ebenso das Entfernen doppelter Meldungen).
    """
    heute = heute or datetime.date.today()
    eintraege = [x for x in eintraege or () if x.get("ereignisse")]
    betreff = betreffzeile(eintraege, takt)
    gesamt = sum(len(x["ereignisse"]) for x in eintraege)

    # Einmal je Mail: das Pseudonym der Adresse (die Adresse selbst steht nie im
    # Token) und die Kennung dieser Aussendung, benannt nach dem ersten Abo.
    # Pseudonym nur für die Besitzerin eines Abos: eine Zusatz-Adresse (oft ein
    # Team-Verteiler) hat sich nie angemeldet und wäre in PostHog sonst eine
    # Phantom-Redakteurin, die die Klicks vieler Menschen bündelt.
    besitzer = {analytics_pseudonym.normiere((x.get("abo") or {}).get("email"))
                for x in eintraege}
    pseudo = (analytics_pseudonym.pseudonym(empfaenger)
              if analytics_pseudonym.normiere(empfaenger) in besitzer else None)
    kennung = abo_mail.mail_kennung(
        next((x["abo"].get("id") for x in eintraege if (x.get("abo") or {}).get("id")), ""),
        heute)

    def k(url: str) -> str:
        return abo_mail.klick_link(url, pseudo, kennung, "gremium")

    # Der Deckel zählt ZEILEN: 47 Protokollauszüge derselben Sitzung sind eine
    # Zeile und sollen den Rest der Mail nicht verdrängen. `gezeigt` zählt die
    # Meldungen in diesen Zeilen, der Rest steht als „N weitere" da.
    gezeigt = zeilen_n = 0
    ki = False
    html_bloecke, text_bloecke = [], []
    for x in eintraege:
        if zeilen_n >= DECKEL:
            break
        kopf_text, kopf_link = _block_kopf(x["abo"])
        kopf_link = k(kopf_link)
        h = [f'<div style="font-size:17px;font-weight:600;margin:0 0 8px;">'
             f'{_a(kopf_text, kopf_link)}</div>']
        t = [kopf_text, ""]
        for gruppe_text, gruppe_link, zeilen, vorschau in _zeilen(x["ereignisse"]):
            sichtbar = []
            gruppe_link = k(gruppe_link)
            for text, link, anzahl, kurz in zeilen:
                if zeilen_n >= DECKEL:
                    break
                sichtbar.append((text, k(link), kurz))
                zeilen_n += 1
                gezeigt += anzahl
            if not sichtbar:
                break
            h.append(f'<div style="color:{_MUTED};font-size:13px;margin:10px 0 4px;">'
                     f'{_a(gruppe_text, gruppe_link, f"color:{_MUTED};")}</div>')
            t.append(gruppe_text + (f" ({gruppe_link})" if gruppe_link else ""))
            if _absaetze(vorschau):
                ki = True
                h.append(_ki_block(VORSCHAU_ETIKETT, vorschau))
                t.append(f"  {VORSCHAU_ETIKETT}: {_kurz_text(vorschau)}")
            for text, link, kurz in sichtbar:
                h.append(f'<div style="margin:2px 0 2px 12px;">{_a(text, link)}</div>')
                t.append(f"  {text}" + (f": {link}" if link else ""))
                if _absaetze(kurz):
                    ki = True
                    h.append(_ki_block(abo_mail.KI_ETIKETT, kurz))
                    t.append(f"    {abo_mail.KI_ETIKETT}: {_kurz_text(kurz)}")
            if zeilen_n >= DECKEL:
                break
        html_bloecke.append("".join(h))
        text_bloecke.append("\n".join(t))

    rest = gesamt - gezeigt
    abos_link = k(_link("/abos"))
    if rest > 0:
        html_bloecke.append(f'<div>{_a(f"{rest} weitere im Ratsmonitor", abos_link)}</div>')
        text_bloecke.append(f"{rest} weitere im Ratsmonitor: {abos_link}")

    einleitung = ("Neues aus den Gremien und Sitzungen, die diese Adresse im "
                  "Ratsmonitor verfolgt.")
    grund = ("Du bekommst diese Mail, weil diese Adresse im Ratsmonitor für diese "
             "Gremien und Sitzungen eingetragen ist.")
    abmelden = ("Der Abmeldelink meldet nur diese Adresse ab. Alle anderen "
                "Empfänger bekommen die Mails weiter.")
    fuss_html = (f'<div style="margin-top:30px;padding-top:16px;border-top:1px solid {_RULE};'
                 f'font-size:12px;line-height:1.6;color:{_MUTED};">'
                 + (f'<div style="margin-bottom:6px;">{_html.escape(KI_HINWEIS)}</div>'
                    if ki else "") +
                 f'<div style="margin-bottom:6px;">{_html.escape(grund)}</div>'
                 f'<div style="margin-bottom:6px;">{_html.escape(abmelden)}</div>'
                 + (f'<div>{_a("Diese Adresse abmelden", abmelde_link, f"color:{_MUTED};")}</div>'
                    if abmelde_link else "")
                 + "</div>")
    mail_id = mail_archiv.neue_mail_id(kennung.split("-", 1)[-1], heute,
                                       saat=versandkennung)
    knopf_html, knopf_text = abo_mail.feedback_knopf(mail_id, k)
    fuss_text = ((KI_HINWEIS + "\n" if ki else "") + f"{grund}\n{abmelden}"
                 + (f"\nDiese Adresse abmelden: {abmelde_link}" if abmelde_link else ""))

    trenner = f'<hr style="border:0;border-top:1px solid {_RULE};margin:22px 0;">'
    html = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light dark"></head>
<body style="margin:0;padding:0;">
<div style="max-width:640px;margin:0 auto;padding:26px 20px;font-family:{_FONT};
            font-size:15px;line-height:1.55;color:{_TEXT};">
  <div style="font-size:13px;color:{_MUTED};margin-bottom:14px;">Ratsmonitor</div>
  <p style="margin:0 0 22px;">{_html.escape(einleitung)}</p>
  {trenner.join(html_bloecke)}
  {knopf_html}
  {fuss_html}
</div></body></html>"""
    text = (f"Ratsmonitor\n\n{einleitung}\n\n"
            + ("\n\n" + "-" * 52 + "\n\n").join(text_bloecke)
            + "\n\n" + knopf_text
            + "\n\n" + "-" * 52 + "\n\n" + fuss_text)
    archiv = {"mail_id": mail_id, "art": "gremium", "takt": takt,
              "abos": [{"abo_id": (x.get("abo") or {}).get("id"),
                        "titel": (x.get("abo") or {}).get("titel")} for x in eintraege]}
    return abo_mail.Gerendert(betreff, html, text, archiv=archiv)
