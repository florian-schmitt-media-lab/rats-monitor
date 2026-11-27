#!/usr/bin/env python3
"""Stammdaten-Scraper ("Golden Records") fuer den Ratsmonitor.

Erfasst die offiziellen Gremien-, Personen- und Mitgliederlisten je Kommune und
schreibt sie ueber die store-Helfer in die Tabellen `gremien`, `personen` und
`mitgliedschaften`. Diese Stammdaten aendern sich selten (nicht stuendlich) und
dienen als Referenz fuer den Explorer (klickbares Gremien-Profil + kanonischer
Gremien-Filter) sowie spaeter fuer NER / Entity-Linking.

Mehrere RIS-Familien, ein Adapter-Modell wie bei den Vorlagen:
- Session (SOMACOS): Melle, Georgsmarienhuette, Bersenbrueck u.a.
    gr0040.<ext>                  -> Gremienliste (kp0040.<ext>?__kgrnr=<N>-Links)
    kp0040.<ext>?__kgrnr=<N>      -> Mitglieder (Tabelle Name/Fraktion/.../Funktion)
    pe0051.<ext>?__kpenr=<N>      -> Personen-Detailseite (source_id der Person)
    (<ext> = asp, bei manchem Portal php; s. adapter_session.maske. Multi-Mandanten-
     Portale zeigen ohne `__cpanr=<N>` nur ihre Amt-Gremien.)
- OParl (adapter_oparl): Struktur + Historie aus der API; optional Foto/Kontakt
    aus dem HTML-Kiosk (`kiosk` in der cfg), sonst email/telefon direkt am
    OParl-Objekt.
- ALLRIS classic (adapter_allris): Landkreis Osnabrueck (lkos, kp041/kp020_r).
- regisafe (adapter_regisafe): Liferay, tokenisierte Foto-URL.
- gremien.info (adapter_gremieninfo) und ALLRIS net (adapter_allrisnet).

Jeder Abruf laeuft ueber make_session und damit ueber die robots.txt-Pruefung.

CLI:
  ./.venv/bin/python scrape_stammdaten.py --slug melle
  ./.venv/bin/python scrape_stammdaten.py --all
"""
import re
import sys
import json
import hashlib
import html
import time
import random
import argparse
import threading
from datetime import date
from urllib.parse import urljoin
from concurrent.futures import ThreadPoolExecutor, as_completed

from bs4 import BeautifulSoup

import aemter
import doktypen
import s3util
import store
from scrape_vorlagen import make_session, sanitize

import adapter_session
import adapter_oparl
import adapter_allris
import adapter_regisafe
import adapter_gremieninfo
import adapter_allrisnet


# ---------------------------------------------------------------------------
# Foto-Cache: Portraits nach GCS spiegeln (kein Hotlinking auf die RIS-Hosts)
# ---------------------------------------------------------------------------
_IMAGE_MAGIC = (b"\xff\xd8\xff", b"\x89PNG", b"GIF8")

# Bekannte Platzhalter-Bilder nach Inhalts-Hash: der ALLRIS-Publickiosk liefert
# fuer Personen ohne Portrait ein generisches "Leider noch kein Bild vorhanden."-
# JPEG (150x150, 14860 Bytes) mit 200/image/jpeg — vom echten Portrait nur ueber
# den Inhalt unterscheidbar. Neu ermitteln: Foto-URL einer Person ohne Bild laden,
# md5 des Bodys hierher.
_PLACEHOLDER_MD5 = {"47ae53926c091405308804e0739f8386"}


def foto_key_stamm(slug, source_id) -> str:
    """Key-Stamm eines Portraits ohne Endung. Eine Ableitung für Ablage und
    Löschung, sonst löschte ein geändertes Layout still ins Leere."""
    return f"personen/foto/{slug}__{sanitize(str(source_id))}"


def cache_foto(session, bucket, slug, source_id, foto_url, timeout=60):
    """Laedt ein Portrait herunter und spiegelt es nach GCS. Idempotent ueber die
    Objekt-Existenz (kein erneuter Download). Rueckgabe: foto_key oder None.

    Key-Layout: personen/foto/<slug>__<source_id>.<ext>. Kein Hotlinking auf die
    RIS-Hosts (die Portraits haengen an der Session und wandern sonst nicht mit).
    Nicht-Bild-Antworten (HTML-Fehlerseiten) und Platzhalter werden verworfen."""
    if not foto_url:
        return None
    # Platzhalter-Grafiken (z.B. default_m.svg fuer Personen ohne Portrait)
    # sind keine Fotos -> nie cachen/anzeigen, gar nicht erst herunterladen.
    basename = foto_url.split("?", 1)[0].rstrip("/").rsplit("/", 1)[-1].lower()
    if basename.startswith("default"):
        return None
    ext = ".png" if foto_url.lower().rsplit(".", 1)[-1] == "png" else ".jpg"
    key = foto_key_stamm(slug, source_id) + ext
    if s3util.object_exists(bucket, key):
        return key
    r = session.get(foto_url, timeout=timeout)
    r.raise_for_status()
    ctype = (r.headers.get("content-type") or "").lower()
    if not ctype.startswith("image/") and not r.content.startswith(_IMAGE_MAGIC):
        return None
    # SVG passiert den image/-Check (image/svg+xml), ist aber Silhouette/
    # Platzhalter, nie ein echtes Portrait -> verwerfen.
    if "svg" in ctype or r.content[:300].lstrip().startswith((b"<svg", b"<?xml")):
        return None
    if hashlib.md5(r.content).hexdigest() in _PLACEHOLDER_MD5:
        return None
    s3util.put_bytes(bucket, key, r.content, content_type=ctype or "image/jpeg",
                     cache_control="public, max-age=86400")
    return key


# Anreicherungs-Felder, die ein Detail-Parser in einen Personen-Record mergt.
_ENRICH_FIELDS = ("vorname", "titel", "gender", "status", "email", "telefon",
                  "mobil", "anschrift", "geburtsdatum", "beruf", "foto_url", "partei")


def apply_enrichment(prec: dict, det: dict, foto_key: str = None) -> dict:
    """Mergt die Detail-Anreicherung (Foto/Kontakt/gender) in einen Personen-Record.

    Nur nicht-leere Werte werden gesetzt (None ueberschreibt nichts; die COALESCE-
    Upsert-Logik erhaelt Bestehendes ohnehin). foto_key kommt separat aus cache_foto.
    Reine Funktion."""
    out = dict(prec)
    for k in _ENRICH_FIELDS:
        if det.get(k):
            out[k] = det[k]
    if foto_key:
        out["foto_key"] = foto_key
    return out


# ---------------------------------------------------------------------------
# Gemeinsame Helfer
# ---------------------------------------------------------------------------
def _text(el) -> str:
    return html.unescape(el.get_text(" ", strip=True)) if el else ""


def nachname_of(name: str) -> str:
    """Heuristik fuer den Nachnamen (letztes Wort, Titel/Anrede vorn entfernt)."""
    n = re.sub(r"\s+", " ", (name or "")).strip()
    if not n:
        return ""
    return n.split(" ")[-1]


# Anreden/Titel, die vor dem eigentlichen Namen stehen koennen (Session listet sie mit).
# Kürzel-Anreden: Bramsche schreibt „BGM Heiner Pahlmann" und „ESTR'in Silke
# Gerdes" (Erste Stadträtin) in die Namensspalte. Sie stehen NICHT in der
# ausgeschriebenen Liste darunter und müssen einzeln genannt werden — ein
# generisches „Großbuchstaben-Kürzel am Wortanfang" träfe echte Namen.
# Schleswig-Holstein schreibt seine Funktionskuerzel ebenfalls in die
# Namensspalte: „BV" (Buergervorsteher), „Stv."/„Stve"/„Stve."
# (Stadtverordnete/r), „Sen."/„Sen'in" (Senator/in), jeweils vor dem Namen.
# Ohne sie hiesse der Buergervorsteher in der Mandatstraegerliste „BV Max
# Muster",

# derselbe Fall wie „BGM Heiner Pahlmann" (Bramsche). Das Amt selbst geht
# dabei nicht verloren: die Spalte „Funktion" derselben Zeile schreibt es aus.
_ANREDEN = re.compile(
    r"^\s*((?:Ober|Samtgemeinde)?B(?:ue|ü)rgermeister(?:in)?|Erste(r)?\s+|"
    # Sande: „stellv. Bürgermeisterin Kirstin Pöppelmeier“, „Beigeordneter
    # Nikolai Dumke“, „Ratsvorsitzende Manuela Mohr“. Das Amt kommt über
    # `aemter.amt_aus_name` in die Rolle, ein Beigeordneter ist keins.
    r"(?:\d\.\s*)?(?:stellv\.|stv\.)\s+B(?:ue|ü)rgermeister(?:in)?|Beigeordnete[r]?|"
    r"Ratsvorsitzende[r]?|"
    r"BGM|E?STR'?(in)?|BV|Stve?\.?|Sen\.|Sen'in|"
    r"Dr\.|Prof\.|Dipl\.[-\w]*\s*|Ratsfrau|Ratsherr)\s+",
    re.I,
)

# „b. M." ist das beratende Mitglied und steht in der Quelle ausnahmslos KLEIN.
# Gross sind es Initialen — „B. M. Schroeder" wegzukuerzen liesse nur den
# Nachnamen als Anzeigenamen stehen. Deshalb eine eigene, gross-/klein-
# empfindliche Regel statt eines Eintrags in der Liste oben (die laeuft mit
# `re.I`).
_ANREDEN_KLEIN = re.compile(r"^\s*b\.\s?M\.\s+")


# SessionNet: „Merle Haak, von“ — der Namensvorsatz steht hinter dem
# Komma; `person_merge._swap_comma` machte „von Merle Haak“ daraus.
_VORSATZ_HINTEN = re.compile(r"^(?P<vorn>.*\S)\s+(?P<nach>\S+),\s*"
                             r"(?P<vorsatz>von|van|de|zu|von der|van der|von und zu)$", re.I)


def clean_person_name(raw: str) -> str:
    """Entfernt fuehrende Funktions-/Titel-Prefixe aus dem angezeigten Namen."""
    n = re.sub(r"\s+", " ", html.unescape(raw or "")).strip()
    prev = None
    while prev != n:
        prev = n
        n = _ANREDEN.sub("", n).strip()
        n = _ANREDEN_KLEIN.sub("", n).strip()
    # Aurich: „Glen Manuel," — ein Komma am Ende gehört nie zum Namen.
    n = n.rstrip(" ,")
    m = _VORSATZ_HINTEN.match(n)
    if m:
        n = f"{m.group('vorn')} {m.group('vorsatz')} {m.group('nach')}"
    return n or raw.strip()


_KEINE_FRAKTION = re.compile(r"interfraktion|übergreifende fraktionssitzung")
_KEINE_GRUPPE = re.compile(r"(arbeits|lenkungs|steuerungs|projekt|koordinierungs)gruppe")


# Gremienart aus dem Namen klassifizieren (kanonische Klassen fuer den Explorer-Filter).
def classify_art(name: str) -> str:
    # Manches Amtsportal nummeriert: „02 - Gemeindevertretung Musterdorf".
    n = re.sub(r"^\s*\d+\s*-\s*", "", (name or "").lower())
    # „fraktion“ und „gruppe“ im Wort machen noch keine Fraktion: die
    # „Interfraktionelle Sitzung“ eines Kreisportals ist der ganze Kreistag, die
    # Lenkungsgruppe in Sylt eine Runde aus Bürgermeistern.
    if (("fraktion" in n and not _KEINE_FRAKTION.search(n))
            or ("gruppe" in n and not _KEINE_GRUPPE.search(n))):
        return "Fraktion/Gruppe"
    if "verwaltungsausschuss" in n:
        return "Verwaltungsausschuss"
    if "ortsrat" in n or "ortschaftsrat" in n:
        return "Ortsrat"
    if "buergerforum" in n or "bürgerforum" in n:
        return "Buergerforum"
    # „Rat Gemeinde Bohmte“; „Rathausausschuss“ bleibt Ausschuss. Der Rat steht
    # VORN im Namen: „Partnerschaft - Jugend Gemeinderat“ ist keiner, und
    # „Umlauf Stadtrat“ ist das Umlaufverfahren
    # desselben Rates, kein zweiter (Räte-Liste der Mandatsträger-Seite).
    if not n.startswith("umlauf") and re.match(r"(rat\b|stadtrat|(?:samt)?gemeinderat)", n):
        return "Rat"
    # Schleswig-Holstein und die Kreise nennen den Rat anders, manche mit dem
    # Ort davor („Hörnum, Gemeindevertretung“, Amt Sylt); ein „Hauptausschuss
    # der Stadtvertretung" bleibt Ausschuss. In Gemeinden bis 70 Einwohner ist
    # die Gemeindeversammlung das Hauptorgan (§ 54 GO SH, etwa auf den
    # Halligen und in kleinen Amtsgemeinden).
    if "ausschuss" not in n and re.match(
            r"(?:[\w-]+,?\s+)?(gemeindevertretung|gemeindeversammlung|stadtvertretung|stadtverordnetenversammlung"
            r"|stadtverordneten-?kollegium|ratsversammlung|kreistag)\b", n):
        return "Rat"
    # Amt Itzehoe-Land kürzt die Gemeindevertretung ab: „GV Bekdorf", „Gv Hodorf".
    if re.match(r"gv\s+\w", n):
        return "Rat"
    if "ausschuss" in n or "beirat" in n or "kommission" in n:
        return "Ausschuss"
    return "Sonstige"


def amt_zu_gremium(funktion, gremien):
    """An welches Gremium das Amt gehört — oder None.

    Die Detailseite sagt nicht, WO jemand Bürgermeister ist. Ein Bürgermeister
    gehört an den Rat, ein Ortsbürgermeister an einen Ortsrat; findet sich
    keines, bleibt das Amt lieber unverortet, als am Bauausschuss zu hängen.
    Bei mehreren gleicher Art gewinnt das erste."""
    if not funktion:
        return None
    ziel = "Ortsrat" if funktion.lower().startswith("ortsbürgermeister") else "Rat"
    for name in gremien or []:
        if classify_art(name) == ziel:
            return name
    return None


def _regisafe_rolle(mitgliedschaft, det, funktion_liste=None):
    """Die Rolle EINER regisafe-Mitgliedschaft.

    regisafe liefert an der Mitgliedschaft nichts (`rolle` ist dort immer None),
    das Amt steht nur im Personenkopf. Es wird deshalb genau an dem Gremium
    verortet, zu dem es gehört (`amt_zu_gremium`) — an allen übrigen bleibt es
    beim bisherigen "Mitglied".

    `funktion_liste` ist das Amt aus der Personenliste (`is-mayor-data`): manche
    Amtsportale führen es nur dort, nicht in der Detail-Überschrift."""
    rolle = mitgliedschaft.get("rolle") or "Mitglied"
    funktion = det.get("funktion") or funktion_liste
    gremien = [g.get("gremium") for g in det.get("gremien", [])]
    # „Ratsvorsitzender, Ortsbürgermeister": zwei Ämter, zwei Gremien.
    for teil in (t.strip() for t in aemter.rollen(funktion)):
        ziel = amt_zu_gremium(teil, gremien)
        if teil and ziel and mitgliedschaft.get("gremium") == ziel:
            rolle = teil if rolle == "Mitglied" else f"{rolle}, {teil}"
    return rolle


def _regisafe_name(person, det):
    """Der Listenname vor der Detail-Überschrift: die trägt das Amt vor dem
    Namen („Ratsvorsitzender und Ortsbürgermeister Bernd Albers"), die
    Liste setzt es in eine eigene Zeile."""
    return person.get("name") or det.get("name")


# ---------------------------------------------------------------------------
# Session (SOMACOS): Melle / Georgsmarienhuette / Bersenbrueck
# ---------------------------------------------------------------------------
SESSION_PAUSE = 0.20


def session_list_gremien(session, cfg):
    """gr0040 -> [{source_id, name, detail_url}] (jede kp0040-Zeile = ein Gremium).

    Hinweis: Bei Samtgemeinden (z.B. Bersenbrueck) listet das oeffentliche BI hier
    NUR die Samtgemeinde-Gremien. Die Raete/Ausschuesse der Mitgliedsgemeinden
    (Alfhausen, Rieste, ...) tauchen zwar in der Beratungsfolge auf, sind ueber
    gr0040 aber nicht erreichbar (auch nicht via __cmandant) -> fuer diese bleibt
    das Gremium im Explorer Klartext ohne Profil (graceful fallback).

    Bei Amtsportalen mit Mandanten geht genau das doch, und zwar ueber den
    Mandanten-Parameter: `gr0040?__cpanr=<N>` liefert die Gremien der jeweiligen
    Mitgliedsgemeinde. Ohne die Iteration stuenden dort nur die drei bis vier
    Gremien des Amtes, waehrend `si0040` (ebenfalls iteriert) die Sitzungen der
    Gemeindevertretungen listet — und die Mitglieder-Seitenspalte der
    Sitzungsseite, die ihr Gremium ueber den NAMEN in `gremien.json` sucht,
    fiele fuer diese Sitzungen still weg. Beide Seiten muessen iterieren.

    Der Gremiumsname kommt aus dem Linktext der gr0040-Zeile — derselbe Text,
    der ueber `store.upsert_gremium` in `gremien.json` landet. Der Kalender
    liefert seinen Namen aus dem `text=`-Parameter des yvcs-Exportlinks bzw. aus
    dem si0057-Linktext. Live gegengeprueft (90-Tage-Fenster, 2026-08-24): kein
    Genitiv, kein Sitzungszaehler, keine Klammerzusaetze — die Namen sind
    zeichengleich. Die EINZIGE Abweichung war der Oeffentlichkeits-Marker, den
    der Kalender anhaengt; den schneidet `adapter_session._gremium_name` ab.

    Aus welchem Mandanten-Listing eine Zeile kam, IST die Kommune ihres
    Gremiums — die einzige Stelle, an der SessionNet das hergibt. Aufgeloest
    wird ueber dieselbe Karte wie im Sitzungs-Pfad (`kommune_from_mandant`),
    damit `gremien.json` und `sitzungen.json` denselben String tragen. Die
    Amt-Sicht (ohne `__cpanr`) und Zweck-/Schulverbaende tragen keine Gemeinde
    -> `None`, und ein gefuellter Wert gewinnt gegen einen leeren (dasselbe
    „erste nicht-leere gewinnt" wie im Kalender).

    Ein einzelner Mandant, der nicht antwortet, kostet seine Gremien — nicht
    den ganzen Lauf."""
    base = cfg["base"]
    ziel = adapter_session.maske(cfg, "gr0040")
    urls = [(ziel, None)] + [(f"{ziel}?__cpanr={mid}", name)
                             for mid, name in adapter_session.list_mandanten(session, cfg)]
    muster = re.compile(rf"kp0040{adapter_session._EXT}\?__kgrnr=", re.I)
    ext = cfg.get("ext") or adapter_session.EXT_DEFAULT
    out = {}
    for i, (url, mandant) in enumerate(urls):
        # Die Pause steht VOR dem Abruf: hinter dem `continue` des Fehlerpfads
        # wuerde sie ausgerechnet dann uebersprungen, wenn das Portal unter
        # Last wirft und Entlastung braucht.
        if i:
            time.sleep(SESSION_PAUSE + random.uniform(0, 0.1))
        try:
            r = session.get(url, timeout=adapter_session._timeout(cfg))
            r.raise_for_status()
            r.encoding = "utf-8"
        except Exception as ex:  # noqa: BLE001
            if i == 0:
                raise
            print(f"[{cfg.get('stadt')}] Mandanten-Gremien {url} "
                  f"uebersprungen: {ex!r}", flush=True)
            continue
        kommune = (doktypen.kommune_from_mandant(mandant, cfg.get("mandanten"))
                   if mandant else None)
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=muster):
            m = re.search(r"__kgrnr=(\d+)", a["href"])
            if not m:
                continue
            kgrnr = m.group(1)
            name = _text(a)
            if not name:
                continue
            vorhanden = out.setdefault(kgrnr, {
                "source_id": kgrnr, "name": name, "kommune": kommune,
                "detail_url": base + f"kp0040.{ext}?__kgrnr={kgrnr}",
            })
            if kommune and not vorhanden.get("kommune"):
                vorhanden["kommune"] = kommune
    return list(out.values())


def session_parse_mitglieder(session, cfg, kgrnr, gremium_art=None):
    """kp0040.asp -> [{kpenr, name, fraktion, rolle, detail_url}].

    Tabelle: Spalten Name | Mitgliedschaft(=Fraktion) | Art der Mitarbeit | Funktion.
    Personen verlinken auf pe0051.asp?__kpenr=<N> (= source_id der Person).
    Steht in der Spalte nichts, gilt die Fraktion aus der Gruppen-Ueberschrift des
    Blocks (Bohmte fuellt die Spalte nie) — die Spalte hat immer Vorrang.

    Netz-Shell; das Parsen liegt rein und fixture-getestet in adapter_session."""
    r = session.get(adapter_session.maske(cfg, "kp0040") + f"?__kgrnr={kgrnr}",
                    timeout=adapter_session._timeout(cfg))
    r.raise_for_status()
    r.encoding = "utf-8"
    return adapter_session.parse_gremium_mitglieder(
        r.text, cfg["base"], clean_name=clean_person_name,
        ext=cfg.get("ext") or adapter_session.EXT_DEFAULT, gremium_art=gremium_art)


def _session_enrich(session, s3, cfg, kpenr, base):
    """pe0051-Detailseite je Person -> Anreicherung (Foto/Kontakt) + gecachtes Foto.

    Netz-Shell (nicht unit-getestet); parse_person_detail/apply_enrichment/cache_foto
    sind es. Fehler pro Person schlucken -> die Person bleibt mit Basisdaten erfasst."""
    try:
        time.sleep(SESSION_PAUSE + random.uniform(0, 0.1))
        r = session.get(adapter_session.maske(cfg, "pe0051") + f"?__kpenr={kpenr}",
                        timeout=adapter_session._timeout(cfg))
        r.raise_for_status()
        r.encoding = "utf-8"
        det = adapter_session.parse_person_detail(r.text, base)
    except Exception:
        return {}, None
    foto_key = None
    if det.get("foto_url") and s3 is not None:
        try:
            foto_key = cache_foto(session, s3, cfg["slug"], kpenr, det["foto_url"])
        except Exception:
            foto_key = None
    return det, foto_key


def scrape_gremien_session(cfg, workers=4, run_ts=None):
    """Ein Session-Stadt-Lauf: gr0040 -> je Gremium kp0040 -> Personen-Detailseite
    (pe0051: Foto/Kontakt) -> DB. Snapshot: last_seen + close_stale schliesst
    ausgeschiedene Mitglieder (bis=run_ts)."""
    slug, stadt, base = cfg["slug"], cfg["stadt"], cfg["base"]
    run_ts = run_ts or date.today().isoformat()
    session = make_session()
    print(f"[{stadt}] gr0040 Gremienliste ...", flush=True)
    gremien = session_list_gremien(session, cfg)
    print(f"[{stadt}] {len(gremien)} Gremien", flush=True)

    conn = store.connect()
    store.init_db(conn)
    tl = threading.local()

    def _sess():
        s = getattr(tl, "s", None)
        if s is None:
            s = tl.s = make_session()
        return s

    def fetch_one(g):
        time.sleep(SESSION_PAUSE + random.uniform(0, 0.1))
        try:
            return g, session_parse_mitglieder(_sess(), cfg, g["source_id"],
                                               gremium_art=classify_art(g["name"])), None
        except Exception as ex:
            return g, [], repr(ex)

    # Pass 1: Gremien + Mitglieder sammeln (eindeutige Personen je kpenr)
    errors, persons, memberships, n_g = [], {}, [], 0
    alle_zeilen = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fut in as_completed([ex.submit(fetch_one, g) for g in gremien]):
            g, members, err = fut.result()
            gid = store.upsert_gremium(conn, {
                "slug": slug, "stadt": stadt, "quelle": "session",
                "source_id": g["source_id"], "name": g["name"], "kurzname": None,
                "art": classify_art(g["name"]), "detail_url": g["detail_url"],
                "kommune": g.get("kommune")})
            n_g += 1
            if err:
                errors.append((g["name"], err))
            for mb in members:
                # `source_id` ist die kpenr, wo es eine gibt, sonst der sanitierte
                # Name (11,8 % der Zeilen tragen keinen Personenlink, s.
                # adapter_session.parse_gremium_mitglieder). Der Kompromiss ist
                # derselbe wie bei regisafe: die Id ist stabil, solange die
                # Quelle den Namen nicht umschreibt — eine geaenderte Schreibweise
                # erzeugt eine neue Person und laesst die alte verwaisen.
                persons.setdefault(mb["source_id"], {
                    "slug": slug, "stadt": stadt, "quelle": "session",
                    "source_id": mb["source_id"], "name": mb["name"],
                    "nachname": nachname_of(mb["name"]), "fraktion": mb["fraktion"],
                    "detail_url": mb["detail_url"], "kpenr": mb["kpenr"]})
                memberships.append((mb["source_id"], gid, mb["rolle"], mb["bis"],
                                    mb["beendet"]))
            alle_zeilen.append(members)
    conn.commit()
    # Die Fraktion über ALLE Gremien, nicht die der zuerst gesehenen Zeile.
    for sid, fraktion in adapter_session.fraktion_je_person(alle_zeilen).items():
        persons[sid]["fraktion"] = fraktion

    # Pass 2: Foto/Kontakt je eindeutiger Person (pe0051)
    s3 = None
    try:
        s3 = s3util.get_client()
    except Exception as ex:  # noqa: BLE001 - ohne GCS laeuft der Rest (nur kein Foto)
        print(f"[{stadt}] Foto-Cache aus (kein GCS: {ex!r})", flush=True)
    def enrich_one(kpenr):
        # _sess() IM Worker aufrufen -> je Thread eine eigene requests.Session
        # (requests.Session ist nicht fuer parallele Nutzung aus mehreren Threads).
        return _session_enrich(_sess(), s3, cfg, kpenr, base)

    # Nur wer eine kpenr hat, hat eine pe0051-Seite. Fuer eine linklose Zeile gibt
    # es keine — ein geratener Abruf laege bestenfalls leer, schlimmstenfalls auf
    # einer FREMDEN Person, deren Foto und Anschrift dann am falschen Namen haengen.
    anreicherbar = {sid: p["kpenr"] for sid, p in persons.items() if p.get("kpenr")}
    enrich = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(enrich_one, k): sid for sid, k in anreicherbar.items()}
        for fut in as_completed(futs):
            enrich[futs[fut]] = fut.result()

    # Personen + Mitgliedschaften schreiben (Anreicherung + Snapshot-Marker)
    for sid, prec in persons.items():
        det, foto_key = enrich.get(sid, ({}, None))
        prec = {k: v for k, v in prec.items() if k != "kpenr"}
        store.upsert_person(conn, {**apply_enrichment(prec, det, foto_key),
                                   "first_seen": run_ts, "last_seen": run_ts})
    seen = set()
    for sid, gid, rolle, bis, beendet in memberships:
        pid = store.make_id(slug, sid)
        if (pid, gid, rolle) in seen:
            continue
        seen.add((pid, gid, rolle))
        # Eine beendete Mitgliedschaft bringt ihr Ende aus der QUELLE mit. Auf
        # close_stale_mitgliedschaften ist hier kein Verlass: der Cloud-Job baut die
        # DB in jedem Lauf neu, es gibt also keinen Vorlauf, dem etwas fehlen
        # koennte — und die Zeile bleibt ja stehen, der Lauf sieht sie jedes Mal
        # wieder. Ohne Datum (an der Quelle bisher nie beobachtet) gilt das
        # Laufdatum, genau wie es close_stale_mitgliedschaften setzen wuerde.
        store.upsert_mitgliedschaft(conn, slug, pid, gid, rolle,
                                    bis=(bis or run_ts) if beendet else None,
                                    first_seen=run_ts, last_seen=run_ts)
    store.close_stale_mitgliedschaften(conn, slug, run_ts)
    conn.commit()
    print(f"[{stadt}] fertig: {n_g} Gremien, {len(persons)} Personen, {len(seen)} "
          f"Mitgliedschaften, {len(errors)} Fehler", flush=True)
    for name, e in errors[:10]:
        print(f"   FEHLER {name}: {e}", flush=True)
    conn.close()
    return errors


# ---------------------------------------------------------------------------
# OParl-Stammdaten (Struktur + Historie + gender/status)
# ---------------------------------------------------------------------------
def persist_oparl_stammdaten(conn, records, orgmap, run_ts, cfg=None, fraktionen=None):
    """Schreibt geparste OParl-Personen (adapter_oparl.person_to_records) als
    Gremien + Personen + DATIERTE Mitgliedschaften in die DB.

    Reine DB-Logik (kein Netz) -> unit-getestet. `run_ts` = ISO-Datum des Laufs
    (Snapshot-Marker first_seen/last_seen). `cfg` = OParl-Kommune (Pflicht);
    slug/stadt kommen daraus.
    Gremien werden aus allen bekannten Organisationen (orgmap) UND allen in
    Mitgliedschaften referenzierten Orgs angelegt, damit der Mitgliedschafts-Join
    immer ein Gremium findet."""
    if not cfg:
        raise ValueError("persist_oparl_stammdaten braucht die cfg der OParl-Kommune")
    slug, stadt = cfg["slug"], cfg["stadt"]
    org_urls = dict(orgmap or {})
    for rec in records:
        for m in rec["mitgliedschaften"]:
            if m.get("org_id") and m["org_id"] not in org_urls:
                org_urls[m["org_id"]] = m.get("gremium_name")
    for org_url, name in org_urls.items():
        sid = adapter_oparl._org_source_id(org_url)
        if not sid:
            continue
        store.upsert_gremium(conn, {"slug": slug, "stadt": stadt, "quelle": "oparl",
                                    "source_id": sid, "name": name or sid,
                                    "kurzname": None,
                                    # Der Typ der Quelle schlägt den Namen:
                                    # „Bündnis 90 / Die Grünen" ist eine Fraktion.
                                    "art": ("Fraktion/Gruppe" if org_url in (fraktionen or ())
                                            else classify_art(name or "")),
                                    "detail_url": org_url})
    n_p = n_m = 0
    for rec in records:
        prec = {**rec["person"], "first_seen": run_ts, "last_seen": run_ts}
        if not prec.get("nachname"):
            prec["nachname"] = nachname_of(prec.get("name", ""))
        pid = store.upsert_person(conn, prec)
        n_p += 1
        for m in rec["mitgliedschaften"]:
            gsid = m.get("gremium_source_id")
            if not gsid:
                continue
            store.upsert_mitgliedschaft(
                conn, slug, pid, store.make_id(slug, gsid), m.get("rolle") or "Mitglied",
                von=m.get("von"), bis=m.get("bis"), wahlperiode=m.get("wahlperiode"),
                stimmrecht=m.get("stimmrecht"), first_seen=run_ts, last_seen=run_ts)
            n_m += 1
    store.close_stale_mitgliedschaften(conn, slug, run_ts)
    return n_p, n_m


def _oparl_enrich(session, s3, source_id, detail_url, pause=0.2, slug="oparl"):
    """KP020-Kiosk-Seite je OParl-Person -> (Kontakt-Anreicherung, foto_key).

    Netz-Shell (parse_kiosk_person/apply_enrichment/cache_foto sind unit-getestet;
    Muster wie _session_enrich). Die Wicket-Bild-URL gilt nur in der Session, die
    die Seite gerendert hat -> Seite und Bild laufen über DIESELBE Session. Die
    Seite wird jede Woche neu geladen (Kontaktdaten ändern sich); das Bild dedupt
    cache_foto über die GCS-Objekt-Existenz. Fehler pro Person schlucken -> die
    Person bleibt mit den OParl-Basisdaten erfasst."""
    import adapter_oparl
    if not (source_id and detail_url):
        return {}, None
    try:
        time.sleep(pause + random.uniform(0, 0.1))
        r = session.get(detail_url, timeout=60)
        r.raise_for_status()
        det = adapter_oparl.parse_kiosk_person(r.text, detail_url)
    except Exception:  # noqa: BLE001 - Anreicherung ist nice-to-have
        return {}, None
    foto_key = None
    if det.get("foto_url") and s3 is not None:
        try:
            foto_key = cache_foto(session, s3, slug, source_id, det["foto_url"])
        except Exception:  # noqa: BLE001
            foto_key = None
    return det, foto_key


def _oparl_native_enrich(prec: dict) -> dict:
    """OParl ohne HTML-Kiosk: email/phone/formOfAddress stehen DIREKT am
    OParl-Objekt (kein Foto). Strippt die
    Anrede aus dem Anzeigenamen ('Herr Albert Lindemann' -> 'Albert Lindemann') und
    mergt email/telefon/anschrift aus dem raw_json in den Personen-Record. Reine
    Funktion (netzfrei). nachname bleibt der saubere OParl-familyName."""
    out = dict(prec)
    if out.get("name"):
        out["name"] = _strip_anrede(out["name"]) or out["name"]
    raw = prec.get("raw_json")
    if not raw:
        return out
    try:
        person = json.loads(raw)
    except (ValueError, TypeError):
        return out
    det = {}
    emails = person.get("email") or []
    phones = person.get("phone") or []
    if emails:
        det["email"] = emails[0]
    if phones:
        det["telefon"] = phones[0]
    loc = person.get("locationObject") or {}
    if loc.get("description"):
        # Sternberg baut die description als "Straße, PLZ Ort" — fehlt die
        # Straße, beginnt sie mit ", " -> leere Segmente rausfiltern
        teile = [t.strip() for t in loc["description"].split(",")]
        anschrift = ", ".join(t for t in teile if t)
        if anschrift:
            det["anschrift"] = anschrift
    return apply_enrichment(out, det)


def scrape_gremien_oparl(cfg, workers=4, enrich=True):
    """OParl-Stammdaten (Netz-Shell) fuer einen Body: Org-Namen + alle Personen mit
    Historie -> persist_oparl_stammdaten.

    `cfg` = OParl-Kommune. `enrich=True`: OParl traegt kein Foto/Kontakt -> je
    Person die ALLRIS-Publickiosk-Seite (_oparl_enrich, Foto+Kontakt).
    `enrich=False`: email/telefon kommen nativ aus dem OParl-Objekt
    (_oparl_native_enrich)."""
    stadt = cfg["stadt"]
    session = make_session()
    print(f"[{stadt}] OParl org_name_map ...", flush=True)
    orgmap, fraktionen = adapter_oparl.org_maps(session, cfg=cfg)
    print(f"[{stadt}] {len(orgmap)} Organisationen; lade Personen ...", flush=True)
    records = adapter_oparl.list_persons(session, orgmap, cfg=cfg, fraktionen=fraktionen)
    s3 = None
    if enrich:
        try:
            s3 = s3util.get_client()
        except Exception as ex:  # noqa: BLE001 - ohne GCS laeuft der Rest (nur kein Foto)
            print(f"[{stadt}] Foto-Cache aus (kein GCS: {ex!r})", flush=True)
    n_f = 0
    for rec in records:
        p = rec["person"]
        if enrich:
            det, foto_key = _oparl_enrich(session, s3, p.get("source_id"), p.get("detail_url"),
                                          slug=cfg["slug"])
            rec["person"] = apply_enrichment(p, det, foto_key)
            if foto_key:
                n_f += 1
        else:
            rec["person"] = _oparl_native_enrich(p)
    conn = store.connect()
    store.init_db(conn)
    n_p, n_m = persist_oparl_stammdaten(conn, records, orgmap,
                                        run_ts=date.today().isoformat(), cfg=cfg,
                                        fraktionen=fraktionen)
    conn.commit()
    conn.close()
    print(f"[{stadt}] fertig: {len(records)} Personen ({n_f} Fotos), "
          f"{n_m} Mitgliedschaften", flush=True)
    return []


# ---------------------------------------------------------------------------
# Gremien aus Mitgliedschaften ableiten (RIS ohne eigene Gremienliste: LKOS/regisafe)
# ---------------------------------------------------------------------------
def _derive_gremium(conn, cache, slug, stadt, quelle, name, kommune=None):
    """Leitet ein Gremium aus einem Mitgliedschafts-Namen ab (RIS ohne separate
    Gremienliste). source_id = sanitize(name), art aus dem Namen klassifiziert.
    `cache` (dict sid->gid) dedupt je Lauf. Rueckgabe: gremium_id oder None.

    `kommune` ist die Mitgliedsgemeinde eines Amtsportals. Wer sie nicht kennt
    (ALLRIS classic / Landkreis Osnabrueck: ein Portal, eine Koerperschaft),
    laesst sie weg — geraten wird nichts."""
    if not name:
        return None
    sid = sanitize(name)
    if sid in cache:
        return cache[sid]
    gid = store.upsert_gremium(conn, {
        "slug": slug, "stadt": stadt, "quelle": quelle, "source_id": sid,
        "name": name, "kurzname": None, "art": classify_art(name),
        "detail_url": None, "kommune": kommune})
    cache[sid] = gid
    return gid


# ---------------------------------------------------------------------------
# ALLRIS classic (adapter_allris): Landkreis Osnabrueck (lkos)
# ---------------------------------------------------------------------------
ALLRIS_CLASSIC_PAUSE = 0.25


def scrape_gremien_allris_classic(cfg, workers=4, run_ts=None):
    """LKOS (ALLRIS classic): kp041-Personenliste -> je Person kp020_r-Detail
    (Foto/Kontakt + DATIERTE Mitgliedschaften, echte Historie wie OParl) -> DB.

    ALLRIS classic hat keine gr0040-Gremienliste im Session-Sinn -> die Gremien
    werden aus den Mitgliedschaften der Personen abgeleitet (_derive_gremium), damit
    upsert_mitgliedschaft eine gremium_id findet. Fotos (images/kp/kp<n>.jpg) sind
    statisch (kein Token) -> cache_foto wie bei Session. Fehler pro Person werden
    geschluckt; eine unerreichbare Personenliste wirft (Slug gilt als Ausfall).
    Snapshot: last_seen + close_stale schliesst ausgeschiedene Mitglieder."""
    slug, stadt = cfg["slug"], cfg["stadt"]
    quelle = adapter_allris.QUELLE
    run_ts = run_ts or date.today().isoformat()
    session = make_session()
    print(f"[{stadt}] kp041 Personenliste ...", flush=True)
    personen = adapter_allris.list_personen(session, cfg)
    print(f"[{stadt}] {len(personen)} Personen", flush=True)

    conn = store.connect()
    store.init_db(conn)
    s3 = None
    try:
        s3 = s3util.get_client()
    except Exception as ex:  # noqa: BLE001 - ohne GCS laeuft der Rest (nur kein Foto)
        print(f"[{stadt}] Foto-Cache aus (kein GCS: {ex!r})", flush=True)

    tl = threading.local()

    def _sess():
        s = getattr(tl, "s", None)
        if s is None:
            s = tl.s = make_session()
        return s

    def detail_one(p):
        # Fehler pro Person schlucken -> Person bleibt mit Basisdaten erfasst.
        try:
            time.sleep(ALLRIS_CLASSIC_PAUSE + random.uniform(0, 0.1))
            det, err = adapter_allris.person_detail(_sess(), cfg, p["kplfdnr"])
            if det is None:
                return p, {}, None
        except Exception:  # noqa: BLE001
            return p, {}, None
        foto_key = None
        if det.get("foto_url") and s3 is not None:
            try:
                foto_key = cache_foto(_sess(), s3, slug, p["kplfdnr"], det["foto_url"])
            except Exception:  # noqa: BLE001
                foto_key = None
        return p, det, foto_key

    details = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(detail_one, p) for p in personen]
        for fut in as_completed(futs):
            p, det, foto_key = fut.result()
            details[p["kplfdnr"]] = (p, det, foto_key)

    gcache, n_p, n_m = {}, 0, 0
    for kplfdnr, (p, det, foto_key) in details.items():
        # kp041 listet 'Nachname, Vorname'; kp020_r liefert 'Vorname Nachname'.
        name = clean_person_name(_allris_display_name(det.get("name") or p.get("name")))
        prec = {"slug": slug, "stadt": stadt, "quelle": quelle,
                "source_id": kplfdnr, "name": name, "nachname": nachname_of(name),
                "fraktion": det.get("fraktion") or p.get("herkunft"),
                "detail_url": p.get("detail_url")}
        prec = apply_enrichment(prec, det, foto_key)
        prec.update({"first_seen": run_ts, "last_seen": run_ts})
        pid = store.upsert_person(conn, prec)
        n_p += 1
        seen = set()
        for m in det.get("mitgliedschaften", []):
            # Amtsportale: die Gemeinde nach derselben Regel wie an Sitzung und
            # Vorlage; ohne Mitgliedsgemeinden (lkos & Co.) bleibt es bei None.
            kommune = (adapter_allris.kommune_fuer_gremium(cfg, m.get("gremium"))
                       if cfg.get("kommune_namen") else None)
            gid = _derive_gremium(conn, gcache, slug, stadt, quelle, m.get("gremium"),
                                  kommune=kommune)
            if gid is None:
                continue
            rolle = m.get("rolle") or "Mitglied"
            if (gid, rolle) in seen:
                continue
            seen.add((gid, rolle))
            store.upsert_mitgliedschaft(conn, slug, pid, gid, rolle,
                                        von=m.get("von"), bis=m.get("bis"),
                                        perioden=m.get("perioden"),
                                        first_seen=run_ts, last_seen=run_ts)
            n_m += 1
        conn.commit()
    store.close_stale_mitgliedschaften(conn, slug, run_ts)
    conn.commit()
    print(f"[{stadt}] fertig: {len(gcache)} Gremien, {n_p} Personen, "
          f"{n_m} Mitgliedschaften", flush=True)
    conn.close()
    return []


def _allris_display_name(raw: str) -> str:
    """'Nachname, Vorname' (kp041) -> 'Vorname Nachname'; 'Vorname Nachname'
    (kp020_r) bleibt unveraendert."""
    n = re.sub(r"\s+", " ", (raw or "")).strip()
    if "," in n:
        nach, vor = (s.strip() for s in n.split(",", 1))
        return f"{vor} {nach}".strip()
    return n


# ---------------------------------------------------------------------------
# regisafe (adapter_regisafe, Liferay)
# ---------------------------------------------------------------------------
REGISAFE_PAUSE = 0.5


def scrape_gremien_regisafe(cfg, workers=2, run_ts=None):
    """regisafe/Liferay: Personenliste -> je Person Detailseite
    (Foto/Kontakt/Gremien) -> DB.

    Das Portrait ist eine TOKENISIERTE Liferay-URL (img_id_token), die NUR in
    DERSELBEN requests.Session gilt, die die Personenseite gerendert hat -> Seite
    UND Foto laufen deshalb ueber dieselbe (thread-lokale) Session. Gremien werden
    aus den Personen-Gremien abgeleitet (_derive_gremium; rolle default 'Mitglied',
    wenn None). Anonymisierte Eintraege ueberspringt der Adapter bereits. Fehler pro
    Person werden geschluckt; eine unerreichbare Personenliste wirft. Konservative
    Rate (robots verbietet Scraping): Pause >= 0.5s, <= 2 Worker. Snapshot:
    last_seen + close_stale."""
    slug, stadt = cfg["slug"], cfg["stadt"]
    quelle = adapter_regisafe.QUELLE
    run_ts = run_ts or date.today().isoformat()
    session = make_session()
    print(f"[{stadt}] regisafe Personenliste ...", flush=True)
    personen = adapter_regisafe.list_personen(session, cfg)
    print(f"[{stadt}] {len(personen)} Personen", flush=True)

    conn = store.connect()
    store.init_db(conn)
    s3 = None
    try:
        s3 = s3util.get_client()
    except Exception as ex:  # noqa: BLE001 - ohne GCS laeuft der Rest (nur kein Foto)
        print(f"[{stadt}] Foto-Cache aus (kein GCS: {ex!r})", flush=True)

    tl = threading.local()

    def _sess():
        s = getattr(tl, "s", None)
        if s is None:
            s = tl.s = make_session()
        return s

    def detail_one(p):
        # Personenseite UND Foto ueber DIESELBE Session (tokenisierte Bild-URL).
        sess = _sess()
        try:
            time.sleep(REGISAFE_PAUSE + random.uniform(0, 0.1))
            r = sess.get(p["detail_url"], timeout=60)
            r.raise_for_status()
            r.encoding = "utf-8"
            det = adapter_regisafe.parse_person_detail(r.text, r.url)
        except Exception:  # noqa: BLE001
            return p, {}, None
        foto_key = None
        if det.get("foto_url") and s3 is not None:
            try:
                foto_key = cache_foto(sess, s3, slug, p["person_id"], det["foto_url"])
            except Exception:  # noqa: BLE001
                foto_key = None
        return p, det, foto_key

    details = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(detail_one, p) for p in personen]
        for fut in as_completed(futs):
            p, det, foto_key = fut.result()
            details[p["person_id"]] = (p, det, foto_key)

    gcache, n_p, n_m = {}, 0, 0
    for psrc, (p, det, foto_key) in details.items():
        name = _regisafe_name(p, det)
        prec = {"slug": slug, "stadt": stadt, "quelle": quelle,
                "source_id": psrc, "name": name, "nachname": nachname_of(name),
                "fraktion": det.get("fraktion"), "detail_url": p.get("detail_url")}
        prec = apply_enrichment(prec, det, foto_key)
        prec.update({"first_seen": run_ts, "last_seen": run_ts})
        pid = store.upsert_person(conn, prec)
        n_p += 1
        seen = set()
        for m in det.get("gremien", []):
            # Die Mitgliedsgemeinde steckt im Gremiumnamen — dieselbe Ableitung
            # und derselbe Rueckfall wie im Sitzungs-Pfad des Adapters, damit
            # `gremien.json` und `sitzungen.json` denselben String tragen.
            gid = _derive_gremium(
                conn, gcache, slug, stadt, quelle, m.get("gremium"),
                kommune=adapter_regisafe.kommune_fuer_gremium(cfg, m.get("gremium")))
            if gid is None:
                continue
            rolle = _regisafe_rolle(m, det, p.get("funktion"))
            if (gid, rolle) in seen:
                continue
            seen.add((gid, rolle))
            store.upsert_mitgliedschaft(conn, slug, pid, gid, rolle,
                                        first_seen=run_ts, last_seen=run_ts)
            n_m += 1
        conn.commit()
    store.close_stale_mitgliedschaften(conn, slug, run_ts)
    conn.commit()
    print(f"[{stadt}] fertig: {len(gcache)} Gremien, {n_p} Personen, "
          f"{n_m} Mitgliedschaften", flush=True)
    conn.close()
    return []



# ---------------------------------------------------------------------------
# more! rubin (adapter_gremieninfo): Amt Landschaft Sylt, Gemeinde Sylt
# ---------------------------------------------------------------------------
RUBIN_PAUSE = 0.3


def scrape_gremien_rubin(cfg, workers=4, run_ts=None):
    """more! rubin (`*.gremien.info`): Koerperschaften -> Gremien -> Mitglieder -> DB.

    Gremium-first, und zwar nicht aus Geschmack: die API hat **keinen
    oeffentlichen Personen-Endpunkt** (`id=persons` antwortet „Requested class
    doesn't exist"). Personen entstehen hier also aus den Gremien-Besetzungen,
    nicht umgekehrt — dieselbe Richtung wie bei ALLRIS classic.

    Was die Quelle nicht fuehrt und deshalb hier fehlt: **Telefon, E-Mail,
    Anschrift und beendete Mitgliedschaften**. Ein Personendetail gibt es
    nicht, und die API kennt nur den Amtsstand. Fotos gibt es nur, wo das
    Portal sie pflegt: Papenburg setzt `hasImage` (36 von 38 im Rat), die
    Sylt-Portale durchgehend nicht. Dann laedt `cache_foto` das Bild ueber
    `adapter_gremieninfo.foto_url`, je Person einmal.

    Die Kommune kommt aus der Koerperschaft des Gremiums (ein Portal traegt
    mehrere Gemeinden, s. `adapter_gremieninfo.gremien_karte`).
    Snapshot: last_seen + close_stale.
    """
    slug, stadt = cfg["slug"], cfg["stadt"]
    quelle = adapter_gremieninfo.QUELLE
    run_ts = run_ts or date.today().isoformat()
    session = make_session()
    cfg = dict(cfg)                      # `_gremien`-Karte nicht in die Registry schreiben
    gremien = adapter_gremieninfo.list_gremien(session, cfg)
    print(f"[{stadt}] {len(gremien)} Gremien", flush=True)

    conn = store.connect()
    store.init_db(conn)
    s3, gecacht = None, set()
    try:
        s3 = s3util.get_client()
    except Exception as ex:                     # noqa: BLE001
        print(f"[{stadt}] Foto-Cache aus (kein GCS: {ex!r})", flush=True)
    if s3 is not None:
        gecacht = {b.name for b in s3.list_blobs(prefix=f"personen/foto/{slug}__")}
    n_g = n_m = n_f = n_weg = 0
    pid_cache = {}
    for g in gremien:
        gid = store.upsert_gremium(conn, {
            "slug": slug, "stadt": stadt, "quelle": quelle,
            "source_id": g["source_id"], "name": g["name"], "kurzname": None,
            "art": classify_art(g["name"] or ""),
            "detail_url": cfg["base"] + f"committee?id={g['source_id']}",
            # `list_gremien` hat die Koerperschaft bereits durch
            # `kommune_aus_koerperschaft` geschickt (ein Zweckverband ist keine
            # Kommune) — hier nur durchreichen, nicht zweitverwerten.
            "kommune": g.get("kommune")})
        n_g += 1
        for m in g.get("mitglieder", []):
            psrc = m["source_id"]
            if psrc not in pid_cache:
                name = clean_person_name(m.get("name") or "")
                prec = {
                    "slug": slug, "stadt": stadt, "quelle": quelle,
                    "source_id": psrc, "name": name, "nachname": nachname_of(name),
                    "fraktion": m.get("fraktion"), "detail_url": None,
                    "first_seen": run_ts, "last_seen": run_ts}
                if m.get("hat_foto") and s3 is not None:
                    url = adapter_gremieninfo.foto_url(cfg, psrc)
                    try:
                        time.sleep(RUBIN_PAUSE)
                        foto_key = cache_foto(session, s3, slug, psrc, url)
                    except Exception:           # noqa: BLE001
                        foto_key = None
                    if foto_key:
                        prec = apply_enrichment(prec, {"foto_url": url}, foto_key)
                        n_f += 1
                pid_cache[psrc] = store.upsert_person(conn, prec)
                # `hasImage: 0` ist ein Beleg, kein Ausfall: die Person hat ihr
                # Portrait zurückgezogen. Weg muss es an beiden Stellen: in der
                # DB (lokal lebt sie über Läufe, der COALESCE-Upsert hielte den
                # Key fest) und im öffentlichen Bucket. Dort wird nur gelöscht,
                # was das Listing kennt.
                if m.get("hat_foto") is False:
                    store.entferne_foto(conn, slug, psrc)
                    stamm = foto_key_stamm(slug, psrc)
                    for alt in (stamm + ".jpg", stamm + ".png"):
                        if alt not in gecacht:
                            continue
                        try:
                            s3util.delete_object(s3, alt)
                            n_weg += 1
                        except Exception as ex:  # noqa: BLE001
                            print(f"[{stadt}] WARN Foto {alt} nicht gelöscht: {ex!r}",
                                  flush=True)
            store.upsert_mitgliedschaft(conn, slug, pid_cache[psrc], gid,
                                        m.get("rolle") or "Mitglied",
                                        first_seen=run_ts, last_seen=run_ts)
            n_m += 1
        conn.commit()
    store.close_stale_mitgliedschaften(conn, slug, run_ts)
    conn.commit()
    print(f"[{stadt}] fertig: {n_g} Gremien, {len(pid_cache)} Personen "
          f"({n_f} Fotos, {n_weg} zurückgezogen), {n_m} Mitgliedschaften", flush=True)
    conn.close()
    return []


# ---------------------------------------------------------------------------
# ALLRIS net / Wicket (adapter_allrisnet)
# ---------------------------------------------------------------------------
ALLRISNET_PAUSE = 0.6


def scrape_gremien_allrisnet(cfg, workers=2, run_ts=None):
    """ALLRIS net / Wicket: gr010 -> gr020 -> kp020 -> DB.

    Gremium-first statt person-first, weil die Quelle dabei mehr hergibt:
    gr010 liefert echte Gremien-Ids (GRLFDNR), gr020 je Gremium Rolle,
    Fraktion UND die datierten Spalten „seit"/„bis". Die Mitgliedschafts-
    Historie kommt damit aus der QUELLE statt aus unseren Snapshots — deshalb
    braucht dieser Weg kein `_derive_gremium`.

    Die Wicket-Foto-URL (`kp020?<pageId>--adressPanel-picture`) gilt NUR in der
    Session, die die Seite gerendert hat (der pageId-Zaehler wandert je
    Render) -> Detailseite und Bild laufen ueber DIESELBE thread-lokale
    Session, wie bei regisafe/Liferay.
    Snapshot: last_seen + close_stale.
    """
    slug, stadt = cfg["slug"], cfg["stadt"]
    quelle = adapter_allrisnet.QUELLE
    run_ts = run_ts or date.today().isoformat()
    session = make_session()
    gremien = adapter_allrisnet.list_gremien(session, cfg)
    print(f"[{stadt}] {len(gremien)} Gremien", flush=True)

    conn = store.connect()
    store.init_db(conn)
    s3 = None
    try:
        s3 = s3util.get_client()
    except Exception as ex:                     # noqa: BLE001
        print(f"[{stadt}] Foto-Cache aus (kein GCS: {ex!r})", flush=True)

    tl = threading.local()

    def _sess():
        s = getattr(tl, "s", None)
        if s is None:
            s = tl.s = make_session()
        return s

    def hole(g):
        time.sleep(ALLRISNET_PAUSE + random.uniform(0, 0.1))
        try:
            return g, adapter_allrisnet.list_mitglieder(_sess(), cfg, g["source_id"]), None
        except adapter_allrisnet.PortalGesperrt:
            raise   # kein Einzelfehler: das Portal sperrt, die Kommune ist gescheitert
        except Exception as ex:                 # noqa: BLE001
            return g, [], repr(ex)

    besetzungen, errors = [], []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fut in as_completed([ex.submit(hole, g) for g in gremien]):
            g, mitglieder, err = fut.result()
            if err:
                errors.append((g["name"], err))
            besetzungen.append((g, mitglieder))

    # Je Person genau EIN kp020-Abruf, auch wenn sie in zehn Gremien sitzt.
    personen = {m["person_id"]: m for _, ms in besetzungen for m in ms}

    def detail(m):
        if not m.get("detail_url"):
            return m["person_id"], {}, None     # Zeile ohne Personenlink
        sess = _sess()
        try:
            time.sleep(ALLRISNET_PAUSE + random.uniform(0, 0.1))
            det = adapter_allrisnet.lade_person_detail(sess, cfg, m["detail_url"])
        except adapter_allrisnet.PortalGesperrt:
            raise   # wie in hole(): die Kommune ist gescheitert, kein leeres Detail
        except Exception:                       # noqa: BLE001
            return m["person_id"], {}, None
        foto_key = None
        if det.get("foto_url") and s3 is not None:
            try:
                foto_key = cache_foto(sess, s3, slug, m["person_id"], det["foto_url"])
            except Exception:                   # noqa: BLE001
                foto_key = None
        return m["person_id"], det, foto_key

    details = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for fut in as_completed([ex.submit(detail, m) for m in personen.values()]):
            pid, det, foto_key = fut.result()
            details[pid] = (det, foto_key)

    n_g = n_m = 0
    pid_cache = {}
    for g, mitglieder in besetzungen:
        gid = store.upsert_gremium(conn, {
            "slug": slug, "stadt": stadt, "quelle": quelle,
            "source_id": g["source_id"], "name": g["name"], "kurzname": None,
            "art": classify_art(g["name"] or ""), "detail_url": g.get("detail_url"),
            # Ein Amtsportal nennt die Gemeinde im Gremiumnamen. Dieselbe
            # Funktion (und derselbe Rueckfall aufs Amt) wie im Vorlagen-/
            # Sitzungs-Pfad — zwei Wahrheiten waeren zwei Namen.
            "kommune": adapter_allrisnet.kommune_aus_gremien(
                [g["name"]], adapter_allrisnet.kommune_default(cfg),
                adapter_allrisnet._namen(cfg), adapter_allrisnet._amtseigen(cfg))})
        n_g += 1
        for m in mitglieder:
            det, foto_key = details.get(m["person_id"], ({}, None))
            if m["person_id"] not in pid_cache:
                name = clean_person_name(det.get("name") or m["name"])
                prec = {"slug": slug, "stadt": stadt, "quelle": quelle,
                        "source_id": m["person_id"], "name": name,
                        "nachname": nachname_of(name),
                        "fraktion": m.get("fraktion") or det.get("fraktion"),
                        "detail_url": m["detail_url"]}
                prec = apply_enrichment(prec, det, foto_key)
                prec.update({"first_seen": run_ts, "last_seen": run_ts})
                pid_cache[m["person_id"]] = store.upsert_person(conn, prec)
            store.upsert_mitgliedschaft(
                conn, slug, pid_cache[m["person_id"]], gid, m["rolle"],
                von=m.get("von"), bis=m.get("bis"),
                first_seen=run_ts, last_seen=run_ts)
            n_m += 1
        conn.commit()
    store.close_stale_mitgliedschaften(conn, slug, run_ts)
    conn.commit()
    print(f"[{stadt}] fertig: {n_g} Gremien, {len(pid_cache)} Personen, "
          f"{n_m} Mitgliedschaften, {len(errors)} Fehler", flush=True)
    conn.close()
    return errors


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------
def scrape_slug(slug, workers=4):
    ergebnis = _scrape_slug(slug, workers)
    # Nach jeder Familie dieselbe Nachbesserung der Gremienart: der Name eines
    # Fraktions-Gremiums sagt es nicht immer („CDU Musterdorf"), die Rollen schon.
    conn = store.connect()
    try:
        store.init_db(conn)
        store.fraktionen_aus_rollen(conn, slug)
    finally:
        conn.close()
    return ergebnis


def _scrape_slug(slug, workers):
    if slug in adapter_oparl.CITIES:
        # OParl ist die Stammdatenquelle (Struktur + Historie). Foto/Kontakt aus
        # dem HTML-Kiosk nur, wo die cfg ihn nennt (`kiosk: True`) und die
        # robots.txt ihn erlaubt.
        cfg = adapter_oparl.CITIES[slug]
        return scrape_gremien_oparl(cfg=cfg, workers=workers,
                                    enrich=bool(cfg.get("kiosk")))
    if slug in adapter_allris.CITIES:
        return scrape_gremien_allris_classic(adapter_allris.CITIES[slug],
                                             workers=min(workers, 4))
    if slug in adapter_regisafe.CITIES:
        return scrape_gremien_regisafe(adapter_regisafe.CITIES[slug],
                                       workers=min(workers, 2))
    if slug in adapter_session.CITIES:
        return scrape_gremien_session(adapter_session.CITIES[slug], workers=workers)
    if slug in adapter_gremieninfo.CITIES:
        return scrape_gremien_rubin(adapter_gremieninfo.CITIES[slug],
                                    workers=min(workers, adapter_gremieninfo.WORKERS))
    if slug in adapter_allrisnet.CITIES:
        return scrape_gremien_allrisnet(adapter_allrisnet.CITIES[slug],
                                        workers=min(workers, 2))
    raise SystemExit(f"unbekannter slug: {slug}")


def weist_fraktionen_aus(slug: str) -> bool:
    """Fuehrt das RIS dieser Kommune ueberhaupt Fraktionen? (Default: ja.)

    Der eine Dispatcher fuer alle RIS-Familien. Er reicht die Frage an den
    zustaendigen Adapter weiter, damit `s3gremien`/`s3personen` (Core) keinen
    Adapter importieren muessen. Jede Familie kennt die Registry-Fahne
    `fraktionen_im_ris` (etwa Hilter); ohne sie gilt
    „ja", bis das Gegenteil gemessen ist.
    """
    for adapter in (adapter_session, adapter_oparl, adapter_allris,
                    adapter_regisafe, adapter_gremieninfo, adapter_allrisnet):
        if slug in adapter.CITIES:
            return bool(adapter.CITIES[slug].get("fraktionen_im_ris", True))
    return True


# Aus den Adapter-Registries gebaut (kein Literal) -> neue Kommunen laufen
# automatisch mit. Reihenfolge/Domaenen kollisionsfrei (verifiziert im Test).
ALL_SLUGS = (
    list(adapter_session.CITIES)
    + list(adapter_oparl.CITIES)
    + list(adapter_allris.CITIES)
    + list(adapter_regisafe.CITIES)
    + list(adapter_gremieninfo.CITIES)
    + list(adapter_allrisnet.CITIES)
)


def _strip_anrede(name: str) -> str:
    """'Herr'/'Frau' (+ Titel) vor dem Namen (OParl formOfAddress) -> entfernen."""
    n = re.sub(r"\s+", " ", html.unescape(name or "")).strip()
    n = re.sub(r"^(Herrn?|Frau)\s+", "", n, flags=re.I).strip()
    return clean_person_name(n)


def baue_gremien_subset(conn, slugs) -> dict:
    """Die Gremien der uebergebenen Slugs aus einer offenen DB — ohne S3.

    Traegt den Fraktionen-Resolver mit: sonst verlaere ausgerechnet der Weg,
    den ein normaler Stammdaten-Lauf nimmt, die Kennzeichnung wieder.
    """
    import s3gremien
    return {s: s3gremien.build_for_slug(conn, s, fraktionen_im_ris=weist_fraktionen_aus(s))
            for s in slugs}


def refresh_index_to_s3(slugs):
    """Baut data/gremien.json fuer die uebergebenen Slugs aus der DB und merged
    es nach S3 (read-merge-write). Trennt den seltenen Stammdaten-Refresh sauber
    vom stuendlichen Vorlagen-Lauf (explorer.json)."""
    import s3gremien
    import s3util
    conn = store.connect()
    store.init_db(conn)
    subset = baue_gremien_subset(conn, slugs)
    conn.close()
    s3 = s3util.get_client()
    s3gremien.merge_slugs(s3, subset)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--slug", help="eine Kommune (z.B. melle)")
    ap.add_argument("--all", action="store_true", help="alle 9 Kommunen")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--s3", action="store_true",
                    help="nach dem Scrapen data/gremien.json fuer die Slugs nach S3 mergen")
    a = ap.parse_args()
    if a.all:
        targets = ALL_SLUGS
    elif a.slug:
        targets = [a.slug]
    else:
        ap.error("entweder --slug <kommune> oder --all")
    done = []
    for s in targets:
        try:
            scrape_slug(s, workers=a.workers)
            done.append(s)
        except NotImplementedError:
            print(f"[{s}] Adapter noch nicht implementiert, uebersprungen", flush=True)
    if a.s3 and done:
        refresh_index_to_s3(done)
