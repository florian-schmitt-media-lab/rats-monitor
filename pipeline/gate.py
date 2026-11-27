#!/usr/bin/env python3
"""Erkennung von Anti-Bot-Gates für alle RIS-Adapter.

Manche Ratsinformationssysteme schalten ihren Seiten eine Prüfseite vor
(Proof-of-Work, Browser-Verifizierung, Captcha). Ratsmonitor löst solche Gates
nicht. Eine Gate-Seite antwortet aber meist mit HTTP 200; ungeprüft käme sie
beim Parser als „null Zeilen" an, und der Lauf wirkte gesund.

Deshalb hängt `install_gate_handling` an jede Session aus
`scrape_vorlagen.make_session` einen Response-Hook, der jede HTML-Antwort
prüft. Bei einem Gate

- markiert er die Session (`session._gate_blocked = kind`), damit Aufrufer, die
  Ausnahmen schlucken, den Lauf trotzdem als gescheitert werten
  (`scrape_incremental._fail_if_gate_blocked`),
- ruft er `alert(url, kind)` (E-Mail-Alarm mit Grace, `notify_captcha`),
- und wirft `GateBlockiert`.

`GateBlockiert` ist eine `portal_block.PortalGesperrt`: der Riegel in
`portal_block.bewachen` merkt sich den Host, danach geht in diesem Prozess kein
Abruf mehr an ihn hinaus, und die Jobs behandeln das Gate wie jede Sperre (kein
zweiter Pass, kein Retry, Pause über `portal_sperre`).

Ein Gate über 64 KiB (etwa eine WAF mit eingebettetem JavaScript) erkennt der
Hook nicht; es fiele als „200 mit null Zeilen" auf (Leer-Signale der Jobs).

Die reinen Funktionen (`is_gate`, `gate_kind`) sind ohne Netz testbar.
"""
import portal_block

# Marker, an denen ein Anti-Bot-Gate erkannt wird (case-insensitive). Bewusst
# breit: lieber eine Kommune als blockiert melden als still leere Daten liefern.
_GATE_MARKERS = (
    "altcha-widget", "/_gate/challenge", "_gate/verify",
    "zugriff pruefen", "zugriff prüfen", "zum schutz vor automatisierten",
    "g-recaptcha", "recaptcha/api.js", "h-captcha", "hcaptcha.com",
    "cf-challenge", "cdn-cgi/challenge-platform", "turnstile",
    "checking if the site connection is secure", "just a moment",
    "rescaled waf", "rescaled-waf", "verifying browser", "/rescaled-waf/verify",
)

# Gate-Typ -> Marker. Reihenfolge = Priorität (spezifisch vor generisch).
_KIND_MARKERS = (
    ("altcha", ("altcha-widget", "/_gate/challenge", "_gate/verify")),
    ("recaptcha", ("g-recaptcha", "recaptcha/api.js", "recaptcha")),
    ("hcaptcha", ("h-captcha", "hcaptcha.com", "hcaptcha")),
    ("cloudflare", ("cf-challenge", "cdn-cgi/challenge-platform", "turnstile",
                    "just a moment", "checking if the site connection is secure")),
    ("waf", ("rescaled waf", "rescaled-waf", "verifying browser", "/rescaled-waf/verify")),
)


class GateBlockiert(portal_block.PortalGesperrt):
    """Das Portal antwortet mit einer Anti-Bot-Prüfseite statt mit Inhalt."""

    def __init__(self, url: str, kind: str):
        from urllib.parse import urlsplit
        super().__init__(f"Gate ({kind}) vor {url}", host=urlsplit(url or "").hostname)
        self.url = url
        self.kind = kind


def is_gate(text: str) -> bool:
    """True, wenn die HTML-Antwort eine Anti-Bot-/Captcha-Prüfseite ist."""
    if not text:
        return False
    low = text.lower()
    return any(m in low for m in _GATE_MARKERS)


def gate_kind(text):
    """Typ der Prüfseite: "altcha", "recaptcha", "hcaptcha", "cloudflare",
    "waf", "unknown" (erkennbar ein Gate, Typ unbekannt) oder None (kein Gate)."""
    if not text:
        return None
    low = text.lower()
    for kind, markers in _KIND_MARKERS:
        if any(m in low for m in markers):
            return kind
    return "unknown" if is_gate(text) else None


def install_gate_handling(session, alert=None):
    """Hängt die Gate-Erkennung als Response-Hook an die Session.

    Nur HTML-Antworten bis `portal_block.MAX_BYTES` werden geprüft (PDFs,
    JSON und große Seiten bleiben unberührt). Bei
    einem Gate: Session markieren, `alert(url, kind)` rufen, `GateBlockiert`
    werfen. Ein Fehler im Alarm-Callback verdeckt das Gate nicht."""

    def hook(resp, **kwargs):
        if "html" not in resp.headers.get("content-type", "").lower():
            return resp
        # Eine Prüfseite ist klein. In einer großen Seite (Formular mit
        # eingebettetem reCAPTCHA) ist ein Marker Inhalt, kein Gate.
        if len(resp.content or b"") > portal_block.MAX_BYTES:
            return resp
        text = resp.text
        if not is_gate(text):
            return resp
        kind = gate_kind(text) or "unknown"
        try:
            session._gate_blocked = kind
        except Exception:
            pass
        if alert:
            try:
                alert(resp.url, kind)
            except Exception as ex:
                print(f"[gate] Alert-Callback fehlgeschlagen: {ex!r}", flush=True)
        print(f"[gate] {kind} vor {resp.url}: Abruf abgebrochen", flush=True)
        raise GateBlockiert(resp.url, kind)

    session.hooks.setdefault("response", []).append(hook)
    return session
