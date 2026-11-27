"""Dokument-Downloads der Jobs: aus dem eigenen Bucket, sonst vom Portal.

Dokument-URLs in explorer.json zeigen auf den eigenen Bucket. Fehlt dort ein
PDF, fällt die URL auf das Portal zurück, und dieser Abruf folgt denselben
Regeln wie jeder Adapter-Abruf: er läuft über `scrape_vorlagen.make_session`,
trägt also den ehrlichen User-Agent und prüft vor dem Senden die robots.txt,
auch für jedes Redirect-Ziel.

Der eigene Bucket braucht keine robots.txt-Prüfung, folgt aber keinem
Redirect: eine Weiterleitung aus dem Bucket heraus ginge sonst an der Prüfung
vorbei.

Genutzt von build_fulltext_db, build_markup und ocr_backfill (`_download`).
Eine Session je Thread, weil die Jobs mit Worker-Pools laden.
"""
import threading

import requests

import robots_txt
import s3util

# Rückgabe, wenn ein Dokument die Grenze `max_bytes` überschreitet.
ZU_GROSS = object()

_LOKAL = threading.local()
_STUECK = 1 << 16


def eigen(url: str) -> bool:
    """True für URLs im eigenen, öffentlichen Bucket."""
    return bool(url) and url.startswith(s3util.PUBLIC_BASE.rstrip("/") + "/")


def _portal_session():
    import scrape_vorlagen
    # Kein Captcha-Alarm: der Grace-Streak gehört dem Stundenlauf.
    return scrape_vorlagen.make_session(captcha_alarm=False)


def _bucket_session():
    s = requests.Session()   # http-konvention: eigener Bucket
    s.headers["User-Agent"] = robots_txt.USER_AGENT
    return s


def _session(bucket: bool):
    name = "bucket" if bucket else "portal"
    s = getattr(_LOKAL, name, None)
    if s is None:
        s = _bucket_session() if bucket else _portal_session()
        setattr(_LOKAL, name, s)
    return s


def _lesen(r, max_bytes):
    if max_bytes is None:
        return r.content
    laenge = r.headers.get("Content-Length")
    if laenge and laenge.isdigit() and int(laenge) > max_bytes:
        return ZU_GROSS
    teile, n = [], 0
    for stueck in r.iter_content(_STUECK):
        teile.append(stueck)
        n += len(stueck)
        if n > max_bytes:
            return ZU_GROSS
    return b"".join(teile)


def laden(url, *, timeout, max_bytes=None, kennung="dokument"):
    """Bytes des Dokuments, `ZU_GROSS` über `max_bytes`, None bei Fehler,
    Verbot der robots.txt oder einem Status außer 200."""
    if not url:
        return None
    bucket = eigen(url)
    try:
        r = _session(bucket).get(url, timeout=timeout, stream=True,
                                 allow_redirects=not bucket)
        with r:
            if r.status_code != 200:
                print(f"[{kennung}] Download-Fehler {url}: Status {r.status_code}", flush=True)
                return None
            return _lesen(r, max_bytes)
    except robots_txt.RobotsVerboten:
        print(f"[{kennung}] robots.txt verbietet den Rückfall auf {url}", flush=True)
        return None
    except Exception as e:  # noqa: BLE001
        print(f"[{kennung}] Download-Fehler {url}: {e!r}", flush=True)
        return None
