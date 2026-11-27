#!/usr/bin/env python3
"""Zwei-Stufen-Alarm für neu veröffentlichte Sitzungsergebnisse (Resend).

Die Verzögerung zwischen Sitzung und Protokoll ist journalistisch KEIN Bug,
sondern zwei getrennte Anlässe:
  Stufe 1 'beschluss'  – die Beschlussübersicht ("WAS wurde entschieden") kommt
                         meist wenige Tage nach der Sitzung -> früher Alarm.
  Stufe 2 'protokoll'  – das Vollprotokoll/die Niederschrift ("WIE wurde
                         debattiert/abgestimmt") kommt oft Wochen später -> zweiter Alarm.
Jede Stufe je Sitzung genau einmal (Dedup über den zuvor bekannten Fund-Stand).

Der Mailversand teilt sich den Resend-Transport mit notify_captcha (ein Absender,
ein Key). Env: RESEND_API_KEY (ohne Key still übersprungen), RATSMONITOR_ALERT_TO,
RATSMONITOR_ALERT_FROM.

CLI:
  ./.venv/bin/python notify_protocol.py --test
"""
import sys
import html as _html

from notify_captcha import _send, ALERT_TO

# Doktyp -> Alarm-Stufe. Nur diese beiden Doktypen lösen überhaupt einen Alarm aus.
_STAGE_OF = {
    "beschlussuebersicht": "beschluss",
    "protokoll": "protokoll",
}

_STAGE_LABEL = {
    "beschluss": ("Beschlüsse veröffentlicht",
                  "Die Beschlussübersicht dieser Sitzung ist jetzt online (was wurde entschieden)."),
    "protokoll": ("Protokoll veröffentlicht",
                  "Das vollständige Protokoll/die Niederschrift dieser Sitzung ist jetzt online "
                  "(Debattenverlauf und Abstimmungen)."),
}


# Die Doktypen, die überhaupt einen Alarm auslösen (Fund-Übergang-Anker).
ALARM_DOKTYPEN = frozenset(_STAGE_OF)


def stage_for_doktyp(doktyp: str):
    """Alarm-Stufe eines Doktyps ('beschluss' | 'protokoll') oder None."""
    return _STAGE_OF.get(doktyp)


def decide_alerts(prev_found, new_found):
    """Welche Alarm-Stufen sind NEU auszulösen?

    prev_found: Doktypen, die für die Sitzung schon bekannt waren (bereits alarmiert).
    new_found:  Doktypen, die jetzt (nach diesem Lauf) für die Sitzung bekannt sind.
    Rückgabe: Liste der neu fälligen Stufen in fester Reihenfolge (beschluss vor protokoll).
    """
    prev_stages = {stage_for_doktyp(d) for d in prev_found}
    fresh = set()
    for d in new_found:
        st = stage_for_doktyp(d)
        if st and st not in prev_stages:
            fresh.add(st)
    return [s for s in ("beschluss", "protokoll") if s in fresh]


def alert_protocol(stufe: str, sitzung: dict, to=None):
    """Verschickt EINEN Zwei-Stufen-Alarm (nie werfend).

    sitzung: dict mit stadt, gremium, sitzungsdatum, kommune?, detail_url?.
    Rückgabe: True bei Versand, sonst False (kein Key / Fehler).
    """
    headline, intro = _STAGE_LABEL.get(stufe, ("Neues Dokument", ""))
    stadt = sitzung.get("kommune") or sitzung.get("stadt") or sitzung.get("slug") or ""
    gremium = sitzung.get("gremium") or "Sitzung"
    datum = sitzung.get("sitzungsdatum") or ""
    url = sitzung.get("detail_url") or ""

    subject = f"[Ratsmonitor] {headline}: {gremium} {datum} ({stadt})".strip()
    s_stadt, s_grem, s_datum, s_url = (_html.escape(str(x)) for x in (stadt, gremium, datum, url))
    accent = "#0f6fae" if stufe == "beschluss" else "#1a7f37"
    link_html = (f'<tr><td style="color:#8a8175;padding-right:10px;vertical-align:top;">Quelle</td>'
                 f'<td><a href="{s_url}" style="color:#0f6fae;">{s_url}</a></td></tr>') if url else ""
    html_body = f"""<!DOCTYPE html><html><body style="margin:0;padding:0;background:#f4f1ea;">
<div style="max-width:640px;margin:0 auto;padding:28px 22px;font-family:-apple-system,
            Segoe UI,Roboto,Helvetica,Arial,sans-serif;color:#2b2723;">
  <div style="font-size:13px;color:#8a8175;margin-bottom:4px;">Ratsmonitor</div>
  <h1 style="font-size:21px;margin:0 0 14px;color:{accent};">{_html.escape(headline)}: {s_stadt}</h1>
  <p style="font-size:15px;line-height:1.55;margin:0 0 14px;">{_html.escape(intro)}</p>
  <table cellpadding="0" cellspacing="0" style="font-size:14px;line-height:1.6;">
    <tr><td style="color:#8a8175;padding-right:10px;">Gremium</td><td><strong>{s_grem}</strong></td></tr>
    <tr><td style="color:#8a8175;padding-right:10px;">Sitzung</td><td>{s_datum}</td></tr>
    <tr><td style="color:#8a8175;padding-right:10px;">Kommune</td><td>{s_stadt}</td></tr>
    {link_html}
  </table>
  <p style="font-size:12px;color:#8a8175;margin-top:24px;line-height:1.5;">
    Automatischer Hinweis des stündlichen Ratsmonitor-Laufs (Zwei-Stufen-Alarm:
    erst Beschlussübersicht, dann Vollprotokoll).</p>
</div></body></html>"""
    text_body = (
        f"{headline}: {stadt}\n\n{intro}\n\n"
        f"Gremium: {gremium}\nSitzung: {datum}\nKommune: {stadt}\n"
        + (f"Quelle:  {url}\n" if url else "")
        + "\nAutomatischer Hinweis des stündlichen Ratsmonitor-Laufs."
    )
    return _send(to or ALERT_TO, subject, html_body, text_body)


def _test():
    to = "test@example.org"
    ok = alert_protocol("protokoll", {
        "stadt": "Bramsche", "gremium": "Ausschuss für Planen und Bauen",
        "sitzungsdatum": "2026-05-12",
        "detail_url": "https://ris.example.org/public/to010?SILFDNR=4711",
    }, to=to)
    return 0 if ok else 1


if __name__ == "__main__":
    if "--test" in sys.argv:
        sys.exit(_test())
    print(__doc__)
