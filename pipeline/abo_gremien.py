"""Gremien- und Sitzungs-Abos: die reinen Regeln (kein Netz, kein Speicher).

Ein Themen-Abo beobachtet einen Sachverhalt, ein Personen-Abo einen Menschen,
ein Gremien-Abo ein Gremium („Bau- und Umweltausschuss Melle") und ein
Sitzungs-Abo eine einzelne Sitzung. Alle vier liegen in `abos/abos.json` und
unterscheiden sich am Feld `typ`. Anders als Themen- und Personen-Abos kosten
Gremien-Abos kein Modell: was neu ist, ergibt ein Vergleich zweier
Schnappschüsse der öffentlichen Indexe (`data/sitzungen*.json`,
`data/explorer*.json`).

**Warum Schnappschuss-Diff und kein Delta-Journal der Pipeline.** Die Indexe
tragen kein `first_seen`, und ein Journal in `s3sitzungen`/`s3index` hieße,
fünf Schreibwege der Pipeline anzufassen, damit ein Abo-Lauf etwas sieht. Der
Diff liegt ganz auf der Abo-Seite: der Zustand je Abo
(`abos/gremien-stand/<id>.json`, `abo_gremien_stand`) hält fest, welche
Sitzungen, Dokumente, Tagesordnungs-Fingerabdrücke und Vorlagen das Abo schon
kennt. Neu ist, was im Index steht und im Zustand fehlt.

**Erststand still.** Beim Anlegen (Dienst) bzw. beim ersten Sehen (Lauf) wird
der Bestand nur vermerkt und nichts gemeldet. Sonst schickte ein frisch
angelegtes Abo als erste Mail das Protokoll von vor drei Monaten.

**Der Zustand wächst additiv.** Ein Lauf ergänzt Dokumente, er streicht keine:
fehlt ein Dokument vorübergehend im Index (Rebuild, halber Upload), käme es
sonst beim Wiederauftauchen ein zweites Mal als „neu". Gestrichen wird nur,
was das Beobachtungsfenster verlassen hat. Zusätzlich verhindert `gemeldet`
(je Ereignis und Adresse) eine zweite Mail.

**120 Tage.** Jede Sitzung wird bis 120 Tage nach dem Sitzungstag auf
Nachzügler beobachtet (Protokollauszüge kamen gemessen 6 bis 68 Tage nach dem
Protokoll). Ein Sitzungs-Abo endet 120 Tage nach dem Sitzungstag; das ist eine
reine Funktion (`ende`), kein Statusfeld, das jemand nachziehen müsste.

**Auslöser filtern die Meldung, nicht den Zustand.** Der Zustand vermerkt
immer alles. Wer „Anlagen" später einschaltet, bekommt die Anlagen ab dann,
nicht den Stapel der letzten Wochen.
"""
import datetime
import hashlib
import json
import os
import posixpath
import re
import urllib.parse
import uuid

import gremien_namen

TAKTE = ("sofort", "taeglich", "woechentlich", "2wochen", "3wochen", "4wochen")
AUSLOESER = ("sitzung", "vorlagen", "anlagen", "tagesordnung", "protokoll")
TYPEN = ("gremium", "sitzung")
BEOBACHTUNG_TAGE = 120

# Welcher Auslöser ein Sitzungsdokument meldet. „Protokoll" umfasst bewusst
# Protokollauszug und Beschlussübersicht: für die Redaktion ist das alles „das
# Ergebnis der Sitzung ist da". Ein unbekannter Doktyp meldet nichts (lieber
# schweigen als raten), wird aber im Zustand vermerkt.
DOKTYP_AUSLOESER = {
    "tagesordnung": "tagesordnung",
    "einladung": "tagesordnung",
    "protokoll": "protokoll",
    "protokollauszug": "protokoll",
    "beschlussuebersicht": "protokoll",
    "anlage": "anlagen",
}

# Deckel im Zustandsobjekt. Es wird bei jedem Lauf ganz gelesen und
# geschrieben; ohne Deckel wüchse es über Jahre mit.
GEMELDET_MAX = 500
ZUSTELLUNGEN_MAX = 30


def _iso(jetzt) -> str:
    return jetzt.isoformat(timespec="seconds")


def _datum(wert):
    try:
        return datetime.date.fromisoformat(str(wert or "")[:10])
    except ValueError:
        return None


# ---------------------------------------------------------------------------
# Abo-Grunddaten
# ---------------------------------------------------------------------------
def ist_gremien_abo(abo) -> bool:
    """Gremien- ODER Sitzungs-Abo. Positiv gefragt: Alt-Abos ohne `typ` sind
    Themen-Abos."""
    return (abo or {}).get("typ") in TYPEN


def standard_ausloeser(typ: str) -> dict:
    """Gremium: alles außer Anlagen (die kommen in Massen und sind selten die
    Nachricht). Sitzung: dasselbe ohne „neue Sitzung", die gibt es dort nicht."""
    return {"sitzung": typ == "gremium", "vorlagen": True, "anlagen": False,
            "tagesordnung": True, "protokoll": True}


def standard_takt(typ: str) -> str:
    """Eine einzelne Sitzung ist zeitkritisch: eine geänderte Tagesordnung
    kurz vor dem Termin käme in einer Tagesmail zu spät."""
    return "sofort" if typ == "sitzung" else "taeglich"


def ende(abo):
    """Bis wann läuft ein Sitzungs-Abo? None beim Gremien-Abo (unbegrenzt)."""
    if (abo or {}).get("typ") != "sitzung":
        return None
    d = _datum(((abo or {}).get("sitzung") or {}).get("sitzungsdatum"))
    return d + datetime.timedelta(days=BEOBACHTUNG_TAGE) if d else None


def ist_abgeschlossen(abo, heute) -> bool:
    e = ende(abo)
    return bool(e and heute > e)


def im_fenster(sitzungsdatum, heute) -> bool:
    d = _datum(sitzungsdatum)
    return bool(d and d >= heute - datetime.timedelta(days=BEOBACHTUNG_TAGE))


# ---------------------------------------------------------------------------
# Kennungen
# ---------------------------------------------------------------------------
def doc_id_aus_url(url: str, doktyp: str = None) -> str:
    """Die doc_id aus `…/<doktyp>_<doc_id>.pdf`.

    NICHT die URL: die wechselt mit der Basis-Domain (GCS_PUBLIC_BASE), das
    Dokument nicht. Ohne das Muster (RIS-Original statt GCS-Kopie) bleibt der
    Dateiname ohne Endung, und ohne Dateinamen ein Hash des Pfades.
    """
    pfad = urllib.parse.urlsplit(str(url or "")).path
    name = posixpath.basename(pfad)
    stamm = name[:-4] if name.lower().endswith(".pdf") else name
    if doktyp and stamm.startswith(f"{doktyp}_"):
        return stamm[len(doktyp) + 1:]
    if stamm:
        return stamm
    return hashlib.sha256(pfad.encode("utf-8")).hexdigest()[:12]


def tops_fp(tops) -> str:
    """Fingerabdruck einer Tagesordnung über Nummer, Betreff, Öffentlichkeit
    und Reihenfolge. Ohne vorlage_id, vorlagennummer, bemerkung und tops_stand:
    die ändern sich, wenn die Pipeline nachträglich verknüpft oder nur neu
    nachsieht, und das ist für die Redaktion keine geänderte Tagesordnung."""
    roh = [[t.get("nummer"), t.get("betreff"), t.get("oeffentlich"),
            t.get("reihenfolge")] for t in (tops or []) if isinstance(t, dict)]
    return hashlib.sha256(json.dumps(roh, ensure_ascii=False).encode("utf-8")
                          ).hexdigest()[:16]


def _anlagen(vorlage: dict) -> list:
    out = []
    for d in (vorlage or {}).get("dokumente") or []:
        if (d or {}).get("rolle") == "vorlage":
            continue
        label = (d.get("label") or "").strip() or doc_id_aus_url(d.get("url"))
        if label not in out:
            out.append(label)
    return out


def _dokumente(sitzung: dict) -> dict:
    out = {}
    for d in (sitzung or {}).get("dokumente") or []:
        doktyp = (d or {}).get("doktyp") or "dokument"
        did = doc_id_aus_url(d.get("url"), doktyp)
        liste = out.setdefault(doktyp, [])
        if did not in liste:
            liste.append(did)
    return out


# ---------------------------------------------------------------------------
# Schnappschuss
# ---------------------------------------------------------------------------
def leerer_stand(abo_id: str) -> dict:
    return {"v": 1, "abo_id": abo_id, "erststand": None, "sitzungen": {},
            "vorlagen": {}, "gemeldet": {}, "offen": {},
            "letzte_zustellung": None, "letzter_lauf": None,
            "zustellungen": [], "letzte_meldung": None}


def fortgeschrieben(stand: dict, sitzungen, vorlagen, jetzt) -> dict:
    """Den Zustand um den aktuellen Bestand ergänzen (additiv, s. Modul).

    Gestrichen werden nur Sitzungen, die das 120-Tage-Fenster verlassen
    haben, und Vorlagen, die im Bestand fehlen UND seit 120 Tagen nicht mehr
    gesehen wurden."""
    heute = jetzt.date()
    neu = json.loads(json.dumps(stand or leerer_stand("")))
    neu.setdefault("sitzungen", {})
    neu.setdefault("vorlagen", {})
    stempel = _iso(jetzt)
    for s in sitzungen or ():
        sid = s.get("id")
        if not sid or not im_fenster(s.get("sitzungsdatum"), heute):
            continue
        alt = neu["sitzungen"].get(sid) or {"gesehen": stempel, "dokumente": {},
                                            "tops_fp": None, "tops_vorhanden": False}
        alt["sitzungsdatum"] = s.get("sitzungsdatum")
        doks = alt.setdefault("dokumente", {})
        for doktyp, liste in _dokumente(s).items():
            bisher = doks.setdefault(doktyp, [])
            bisher.extend(d for d in liste if d not in bisher)
        # Ein FEHLENDES `tops` heißt „weiß ich nicht" (stündlicher
        # Dokumenten-Lauf), eine leere Liste „nachgesehen, nichts da".
        if s.get("tops") is not None:
            if s["tops"]:
                alt["tops_fp"] = tops_fp(s["tops"])
                alt["tops_vorhanden"] = True
        neu["sitzungen"][sid] = alt
    for sid in list(neu["sitzungen"]):
        if not im_fenster(neu["sitzungen"][sid].get("sitzungsdatum"), heute):
            del neu["sitzungen"][sid]
    aktuell = set()
    for v in vorlagen or ():
        vid = v.get("id")
        if not vid:
            continue
        aktuell.add(vid)
        alt = neu["vorlagen"].get(vid) or {"anlagen": []}
        alt["gesehen"] = stempel
        bisher = alt.setdefault("anlagen", [])
        bisher.extend(a for a in _anlagen(v) if a not in bisher)
        neu["vorlagen"][vid] = alt
    grenze = jetzt - datetime.timedelta(days=BEOBACHTUNG_TAGE)
    for vid in list(neu["vorlagen"]):
        if vid in aktuell:
            continue
        gesehen = neu["vorlagen"][vid].get("gesehen")
        try:
            alt_genug = datetime.datetime.fromisoformat(gesehen) < grenze
        except (TypeError, ValueError):
            alt_genug = True
        if alt_genug:
            del neu["vorlagen"][vid]
    return neu


def erststand(abo_id: str, sitzungen, vorlagen, jetzt) -> dict:
    """Der stille erste Zustand: alles Vorhandene gilt als bekannt."""
    stand = fortgeschrieben(leerer_stand(abo_id), sitzungen, vorlagen, jetzt)
    stand["abo_id"] = abo_id
    stand["erststand"] = _iso(jetzt)
    # Der Takt zählt ab dem Anlegen: ein wöchentliches Abo schickt seine erste
    # Mail eine Woche später, nicht am nächsten Morgen.
    stand["letzter_lauf"] = _iso(jetzt)
    return stand


# ---------------------------------------------------------------------------
# Ereignisse
# ---------------------------------------------------------------------------
_ART_TEXT = {
    "sitzung_neu": "Neue Sitzung angesetzt",
    "vorlage_neu": "Neue Vorlage",
    "anlage_neu": "Neue Anlage",
    "tagesordnung_neu": "Tagesordnung veröffentlicht",
    "tagesordnung_geaendert": "Tagesordnung geändert",
    "tagesordnung": "Tagesordnung veröffentlicht",
    "einladung": "Einladung veröffentlicht",
    "protokoll": "Protokoll veröffentlicht",
    "protokollauszug": "Protokollauszug veröffentlicht",
    "beschlussuebersicht": "Beschlussübersicht veröffentlicht",
    "anlage": "Neue Anlage zur Sitzung",
}


def art_text(art: str) -> str:
    """Die Zeile, mit der eine Meldung in Mail und Übersicht beginnt."""
    return _ART_TEXT.get(art, "Neu")


def _sitzungs_kontext(s: dict) -> dict:
    return {"sid": s.get("id"), "slug": s.get("slug"), "stadt": s.get("stadt"),
            "gremium": s.get("gremium"), "sitzungsdatum": s.get("sitzungsdatum"),
            "uhrzeit": s.get("uhrzeit"), "ort": s.get("ort")}


def ereignisse(abo: dict, stand: dict, sitzungen, vorlagen, heute) -> list:
    """Alles, was gegenüber `stand` neu ist UND dessen Auslöser an ist.

    `sitzungen`/`vorlagen` sind die schon diesem Abo zugeordneten Einträge
    (`abo_gremien_quelle`). Reihenfolge: je Sitzung (nach Datum) erst die
    Sitzung selbst, dann ihre Dokumente; danach die Vorlagen.
    """
    abo = abo or {}
    an = {k: bool(v) for k, v in (abo.get("ausloeser") or {}).items()}
    if abo.get("typ") == "sitzung":
        an["sitzung"] = False
    bekannt_s = (stand or {}).get("sitzungen") or {}
    bekannt_v = (stand or {}).get("vorlagen") or {}
    out = []
    for s in sorted(sitzungen or (), key=lambda x: (x.get("sitzungsdatum") or "",
                                                    x.get("id") or "")):
        sid = s.get("id")
        if not sid or not im_fenster(s.get("sitzungsdatum"), heute):
            continue
        alt = bekannt_s.get(sid)
        kontext = _sitzungs_kontext(s)
        kuenftig = (_datum(s.get("sitzungsdatum")) or heute) >= heute
        if alt is None and kuenftig and an.get("sitzung"):
            out.append({"id": f"sitzung:{sid}", "art": "sitzung_neu",
                        "titel": s.get("gremium"), **kontext})
        alt_doks = (alt or {}).get("dokumente") or {}
        for d in s.get("dokumente") or []:
            doktyp = (d or {}).get("doktyp") or "dokument"
            did = doc_id_aus_url(d.get("url"), doktyp)
            if did in (alt_doks.get(doktyp) or []):
                continue
            ausloeser = DOKTYP_AUSLOESER.get(doktyp)
            if not ausloeser or not an.get(ausloeser):
                continue
            out.append({"id": f"sitzdok:{sid}#{doktyp}#{did}", "art": doktyp,
                        "titel": (d.get("label") or "").strip() or art_text(doktyp),
                        "url": d.get("url"), "doktyp": doktyp, **kontext})
        tops = s.get("tops")
        if tops and kuenftig and an.get("tagesordnung"):
            fp = tops_fp(tops)
            if fp != (alt or {}).get("tops_fp"):
                art = ("tagesordnung_geaendert" if (alt or {}).get("tops_vorhanden")
                       else "tagesordnung_neu")
                out.append({"id": f"tops:{sid}#{fp}", "art": art,
                            "titel": art_text(art), "tops_n": len(tops), **kontext})
    for v in vorlagen or ():
        vid = v.get("id")
        if not vid:
            continue
        termin = v.get("_termin") or {}
        kontext = {"vid": vid, "slug": v.get("slug"), "stadt": v.get("stadt"),
                   "sitzungsdatum": termin.get("sitzungsdatum"),
                   "gremium": termin.get("gremium"), "sid": termin.get("sid"),
                   "uhrzeit": termin.get("uhrzeit"),
                   "url": v.get("pdf_view_url"),
                   "vorlagennummer": v.get("vorlagennummer")}
        alt = bekannt_v.get(vid)
        if alt is None and an.get("vorlagen"):
            # Die Meldung der neuen Vorlage nennt ihre Anlagen mit.
            out.append({"id": f"vorlage:{vid}", "art": "vorlage_neu",
                        "titel": v.get("betreff") or "Vorlage", **kontext})
            continue
        if not an.get("anlagen"):
            continue
        # Nur Anlagen abonniert: eine neu auftauchende Vorlage bringt ihre
        # Anlagen als neue Anlagen mit, sonst vermerkte sie der Schnappschuss
        # still als bekannt.
        bekannte_anlagen = (alt or {}).get("anlagen") or []
        for label in _anlagen(v):
            if label in bekannte_anlagen:
                continue
            out.append({"id": f"anlage:{vid}#{label}", "art": "anlage_neu",
                        "titel": label, "vorlage": v.get("betreff"), **kontext})
    return out


# ---------------------------------------------------------------------------
# Wann ist ein Abo dran
# ---------------------------------------------------------------------------
# Abstand je Takt in Tagen. Gemessen wird ab dem letzten LAUF über dieses Abo,
# nicht ab der letzten Mail: sonst mailte ein wöchentliches Abo, das eine
# Woche nichts hatte, beim ersten Fund sofort und eine Woche später wieder.
_TAKT_TAGE = {"taeglich": 1, "woechentlich": 7, "2wochen": 14, "3wochen": 21,
              "4wochen": 28}
# Toleranz gegen Startzeit-Schwankung des Morgenlaufs (Scheduler, Kaltstart):
# ein Lauf, der zwei Minuten früher startet als vor einer Woche, soll nicht
# eine ganze weitere Woche warten. Täglich reichen 12 Stunden, damit ein am
# Nachmittag angelegtes Abo am nächsten Morgen dran ist.
_TOLERANZ_STUNDEN = 12


def normiere_takt(wert, typ: str = "gremium") -> str:
    wert = (wert or "").strip() if isinstance(wert, str) else ""
    return wert if wert in TAKTE else standard_takt(typ)


def faellig(abo: dict, stand, modus: str, jetzt) -> bool:
    """Ist das Abo in diesem Lauf dran? `modus`: "stunde" (nur sofort) oder
    "morgen" (alle Takte, sofort holt dort die Nacht nach)."""
    abo = abo or {}
    if not abo.get("aktiv", True) or ist_abgeschlossen(abo, jetzt.date()):
        return False
    takt = normiere_takt(abo.get("takt"), abo.get("typ"))
    if takt == "sofort":
        return True
    if modus != "morgen":
        return False
    letzter = (stand or {}).get("letzter_lauf")
    if not letzter:
        return True
    try:
        vorher = datetime.datetime.fromisoformat(str(letzter).replace("Z", "+00:00"))
    except ValueError:
        return True
    stunden = (jetzt - vorher).total_seconds() / 3600
    return stunden >= _TAKT_TAGE[takt] * 24 - _TOLERANZ_STUNDEN


# ---------------------------------------------------------------------------
# Empfänger und Vermerk
# ---------------------------------------------------------------------------
def normiere_adresse(email) -> str:
    """Dieselbe Regel wie `abo_auth.normiere`/`abo_service._normiert`."""
    return " ".join(str(email or "").split()).lower()


def empfaenger_adressen(abo: dict) -> list:
    """Besitzerin zuerst, dann die aktiven Zusatz-Adressen; ohne Dubletten."""
    out = []
    for roh in [abo.get("email")] + [e.get("email") for e in abo.get("empfaenger") or []
                                     if (e or {}).get("status", "aktiv") == "aktiv"]:
        a = normiere_adresse(roh)
        if a and a not in out:
            out.append(a)
    return out


def offen_fuer(stand: dict, ereignisse, adresse: str) -> list:
    """Die Ereignisse, die `adresse` noch nicht bekommen hat."""
    gemeldet = (stand or {}).get("gemeldet") or {}
    return [e for e in ereignisse or ()
            if adresse not in ((gemeldet.get(e["id"]) or {}).get("an") or [])]


def vermerke(stand: dict, ereignisse, zugestellt: dict, adressen, jetzt, *,
             mails: int = 0) -> dict:
    """Nach dem Versand: wer hat was bekommen, was bleibt offen.

    `zugestellt` = {ereignis_id: [adressen mit erfolgreichem Versand]}. Ein
    Ereignis bleibt in `offen`, solange eine der aktuellen `adressen` es nicht
    bekommen hat; so holt der nächste Lauf genau diese Adresse nach, statt es
    allen erneut zu schicken oder es der einen still zu verschweigen.
    """
    neu = json.loads(json.dumps(stand or leerer_stand("")))
    stempel = _iso(jetzt)
    gemeldet = neu.setdefault("gemeldet", {})
    offen = neu.setdefault("offen", {})
    adressen = list(adressen or ())
    letzte = None
    for e in ereignisse or ():
        eid = e["id"]
        neu_an = [a for a in (zugestellt or {}).get(eid) or [] if a]
        eintrag = gemeldet.get(eid) or {"ts": stempel, "an": []}
        for a in neu_an:
            if a not in eintrag["an"]:
                eintrag["an"].append(a)
        if neu_an:
            eintrag["ts"] = stempel
            gemeldet[eid] = eintrag
            letzte = e
        if all(a in eintrag["an"] for a in adressen):
            offen.pop(eid, None)
        else:
            offen[eid] = e
    # Gekappt werden die ältesten: ein eben gemeldetes Ereignis darf nie
    # wieder als neu erscheinen, ein Jahre altes braucht den Platz nicht mehr.
    if len(gemeldet) > GEMELDET_MAX:
        juengste = sorted(gemeldet.items(), key=lambda kv: kv[1].get("ts") or "")
        neu["gemeldet"] = dict(juengste[-GEMELDET_MAX:])
    # `offen` wird nie gekappt: der Schnappschuss ist schon fortgeschrieben,
    # ein hier verworfenes Ereignis käme nie wieder. Wächst es, weil der Versand
    # dauerhaft scheitert, meldet das der Deadman (Lauf ungesund), nicht der Deckel.
    neu["letzter_lauf"] = stempel
    if mails:
        neu["letzte_zustellung"] = stempel
        zust = list(neu.get("zustellungen") or [])
        zust.append({"ts": stempel, "mails": int(mails),
                     "ereignisse": sum(1 for e in ereignisse or ()
                                       if (zugestellt or {}).get(e["id"]))})
        neu["zustellungen"] = zust[-ZUSTELLUNGEN_MAX:]
    if letzte:
        neu["letzte_meldung"] = {"art": letzte.get("art"),
                                 "datum": jetzt.date().isoformat(),
                                 "titel": letzte.get("titel")}
    return neu


# ---------------------------------------------------------------------------
# Anlegen, Ändern, Abmelden (die Regeln hinter den Endpunkten des Dienstes)
# ---------------------------------------------------------------------------
# Zusatz-Empfänger brauchen keine Bestätigung (Florians Entscheidung). Damit
# sind diese Grenzen die einzige Bremse gegen ein Konto, das fremde Postfächer
# mit Ratsmonitor-Mails flutet.
MAX_EMPFAENGER = 10
MAX_NEUE_EMPFAENGER_TAG = int(os.environ.get("ABO_MAX_NEUE_EMPFAENGER_TAG") or "30")
EMPFAENGER_KONTINGENT_KEY = "abos/empfaenger-kontingent.json"
MELDUNG_KONTINGENT = ("Heute wurden schon viele neue Empfänger eingetragen. "
                      "Morgen geht es weiter.")

_ADRESSE = re.compile(r"^[^@\s<>,;\"']+@[^@\s<>,;\"']+\.[^@\s<>,;\"'.]{2,}$")
_SPITZ = re.compile(r"<([^<>]+)>")


def adresse_aus(roh) -> str:
    """„Mia Beispiel <m.beispiel@redaktion.example>" -> m.beispiel@redaktion.example, normiert."""
    s = str(roh or "")
    m = _SPITZ.search(s)
    return normiere_adresse(m.group(1) if m else s)


def adresse_gueltig(adresse: str) -> bool:
    return bool(_ADRESSE.match(adresse or ""))


def _erlaubte_domains() -> set:
    roh = os.environ.get("ABO_EMPFAENGER_DOMAINS") or ""
    return {d.strip().lower().lstrip("@") for d in roh.split(",") if d.strip()}


def pruefe_empfaenger(roh_liste, besitzer: str) -> tuple:
    """(adressen, fehler). Normiert, ohne Dubletten, die Besitzerin still
    entfernt (sie bekommt die Mail ohnehin)."""
    if roh_liste is None:
        return [], ""
    if not isinstance(roh_liste, list):
        return [], "Die Empfänger müssen als Liste von Adressen kommen."
    erlaubt = _erlaubte_domains()
    besitzer = normiere_adresse(besitzer)
    out = []
    for roh in roh_liste:
        a = adresse_aus(roh)
        if not a or a == besitzer or a in out:
            continue
        if not adresse_gueltig(a):
            return [], f"„{str(roh)[:80]}\" ist keine gültige E-Mail-Adresse."
        if erlaubt and a.split("@", 1)[1] not in erlaubt:
            return [], (f"An {a} kann der Ratsmonitor keine Mails schicken. "
                        f"Erlaubt sind Adressen bei {', '.join(sorted(erlaubt))}.")
        out.append(a)
    if len(out) > MAX_EMPFAENGER:
        return [], (f"Höchstens {MAX_EMPFAENGER} weitere Empfänger je Abo. "
                    f"Für mehr Leute eignet sich ein Team-Postfach.")
    return out, ""


def _normiere_ausloeser(roh, typ: str) -> dict:
    basis = standard_ausloeser(typ)
    if isinstance(roh, dict):
        for k in AUSLOESER:
            if k in roh:
                basis[k] = bool(roh[k])
    if typ == "sitzung":
        basis["sitzung"] = False
    return basis


FELD_MAX = 200
AUSLOESER_FORM_FEHLER = "Die Auslöser kamen in einer unerwarteten Form an."


def pruefe_eingaben(daten) -> tuple:
    """(normiert, fehler). Fehlertexte gehen wörtlich in die Oberfläche."""
    daten = daten if isinstance(daten, dict) else {}
    typ = daten.get("typ") or "gremium"
    if typ not in TYPEN:
        return None, "Abonnieren lassen sich ein Gremium oder eine Sitzung."
    g = daten.get("gremium") if isinstance(daten.get("gremium"), dict) else {}
    slug, name = str(g.get("slug") or "").strip(), " ".join(str(g.get("name") or "").split())
    if not slug or not name:
        return None, "Es fehlt das Gremium, das abonniert werden soll."
    # Die Felder stammen aus dem Index; was länger ist, kommt nicht von dort
    # und landet sonst wörtlich in Betreff und Mailtext.
    felder = [slug, name, g.get("stadt"), g.get("id"), g.get("kommune")]
    s_roh = daten.get("sitzung") if isinstance(daten.get("sitzung"), dict) else {}
    felder += [s_roh.get("id"), s_roh.get("uhrzeit"), s_roh.get("ort")]
    if any(len(str(f or "")) > FELD_MAX for f in felder):
        return None, "Eine Angabe zum Gremium oder zur Sitzung ist zu lang."
    gremium = {"slug": slug, "stadt": (str(g.get("stadt") or "").strip() or None),
               "id": (str(g.get("id") or "").strip() or None), "name": name,
               "kommune": (str(g.get("kommune") or "").strip() or None)}
    sitzung = None
    if typ == "sitzung":
        s = daten.get("sitzung") if isinstance(daten.get("sitzung"), dict) else {}
        sid = str(s.get("id") or "").strip()
        if not sid or not _datum(s.get("sitzungsdatum")):
            return None, "Es fehlt die Sitzung mit ihrem Datum."
        sitzung = {"id": sid, "sitzungsdatum": str(s["sitzungsdatum"])[:10],
                   "uhrzeit": (str(s.get("uhrzeit") or "").strip() or None),
                   "ort": (str(s.get("ort") or "").strip() or None)}
    takt = daten.get("takt")
    if takt is not None and takt not in TAKTE:
        return None, "Diesen Takt gibt es nicht. Möglich sind sofort, täglich oder alle 1 bis 4 Wochen."
    if daten.get("ausloeser") is not None and not isinstance(daten.get("ausloeser"), dict):
        return None, AUSLOESER_FORM_FEHLER
    ausloeser = _normiere_ausloeser(daten.get("ausloeser"), typ)
    if not any(ausloeser.values()):
        return None, "Mindestens ein Auslöser muss an bleiben, sonst meldet das Abo nie etwas."
    return {"typ": typ, "gremium": gremium, "sitzung": sitzung,
            "takt": takt or standard_takt(typ), "ausloeser": ausloeser}, ""


def neues_abo(normiert: dict, email: str, empfaenger, jetzt) -> dict:
    stempel = _iso(jetzt)
    return {
        "id": uuid.uuid4().hex[:12],
        "typ": normiert["typ"],
        "titel": normiert["gremium"]["name"][:80],
        "email": email,
        "erstellt": stempel,
        "aktiv": True,
        "gremium": normiert["gremium"],
        "sitzung": normiert["sitzung"],
        "takt": normiert["takt"],
        "ausloeser": normiert["ausloeser"],
        "empfaenger": [{"email": a, "status": "aktiv", "seit": stempel}
                       for a in empfaenger or ()],
    }


def gleiches_abo(a: dict, b: dict) -> bool:
    """Dieselbe Besitzerin, derselbe Gegenstand (für 409). Gremium: gleiche Id,
    sonst Slug, normalisierter Name und Kommune. Sitzung: gleiche Sitzungs-Id."""
    if a.get("typ") != b.get("typ"):
        return False
    if normiere_adresse(a.get("email")) != normiere_adresse(b.get("email")):
        return False
    if a.get("typ") == "sitzung":
        return (a.get("sitzung") or {}).get("id") == (b.get("sitzung") or {}).get("id")
    ga, gb = a.get("gremium") or {}, b.get("gremium") or {}
    if ga.get("id") or gb.get("id"):
        return ga.get("id") == gb.get("id")
    return (ga.get("slug") == gb.get("slug")
            and gremien_namen.normalize(ga.get("name")) == gremien_namen.normalize(gb.get("name"))
            and normiere_adresse(ga.get("kommune")) == normiere_adresse(gb.get("kommune")))


def empfaenger_zusammenfuehren(bestand, wunsch, jetzt) -> tuple:
    """Die gewünschte Vollliste auf den Bestand legen: (liste, neue, gesperrt).

    Bestehende Einträge behalten `seit` und `status`. Eine abgemeldete Adresse
    bleibt abgemeldet und in der Liste, auch wenn sie im Wunsch fehlt: sonst
    hebelte ein Entfernen und Wieder-Eintragen die Abmeldung der Kollegin aus.
    """
    alt = {normiere_adresse(e.get("email")): e for e in bestand or () if e.get("email")}
    liste, neue, gesperrt = [], [], []
    for a in wunsch:
        e = alt.get(a)
        if e is None:
            liste.append({"email": a, "status": "aktiv", "seit": _iso(jetzt)})
            neue.append(a)
        else:
            liste.append(e)
            if e.get("status") == "abgemeldet":
                gesperrt.append(a)
    for a, e in alt.items():
        if a not in wunsch and e.get("status") == "abgemeldet":
            liste.append(e)
    return liste, neue, gesperrt


def empfaenger_kontingent_pruefen(stand: dict, besitzer: str, anzahl: int, jetzt,
                                  max_tag: int = None) -> tuple:
    """(neuer Stand, Meldung) wie `abo_store.kontingent_pruefen`: leere
    Meldung = erlaubt und hochgezählt. Tag in UTC, Besitzerin gehasht (der
    Zähler braucht keine Adresse)."""
    max_tag = MAX_NEUE_EMPFAENGER_TAG if max_tag is None else int(max_tag)
    tag = jetzt.strftime("%Y-%m-%d")
    wer = hashlib.sha256(normiere_adresse(besitzer).encode("utf-8")).hexdigest()[:16]
    zaehler = {k: int(v) for k, v in ((stand or {}).get("tag") or {}).items()
               if k.startswith(f"{tag}|")}
    schluessel = f"{tag}|{wer}"
    if zaehler.get(schluessel, 0) + int(anzahl) > max_tag:
        return {"tag": zaehler}, MELDUNG_KONTINGENT
    zaehler[schluessel] = zaehler.get(schluessel, 0) + int(anzahl)
    return {"tag": zaehler}, ""


def abmelden(abo: dict, email: str, jetzt) -> str:
    """Adresse aus diesem Abo austragen. Rückgabe: "besitzerin", "empfaenger"
    oder "" (Adresse gehört nicht zum Abo). Die Besitzerin pausiert ihr Abo
    (`aktiv: false`); eine Zusatz-Adresse wird `abgemeldet`, die Besitzerin
    sieht das in der Übersicht, bis sie es quittiert."""
    a = normiere_adresse(email)
    if a and a == normiere_adresse(abo.get("email")):
        abo["aktiv"] = False
        return "besitzerin"
    for e in abo.get("empfaenger") or []:
        if normiere_adresse(e.get("email")) == a:
            if e.get("status") != "abgemeldet":
                e.update(status="abgemeldet", abgemeldet_am=_iso(jetzt), quittiert=False)
            return "empfaenger"
    return ""


def quittieren(abo: dict, email: str) -> bool:
    a = normiere_adresse(email)
    for e in abo.get("empfaenger") or []:
        if normiere_adresse(e.get("email")) == a and e.get("status") == "abgemeldet":
            e["quittiert"] = True
            return True
    return False


_PROTOKOLL_ARTEN = ("protokoll", "protokollauszug", "beschlussuebersicht")
_TAGESORDNUNG_ARTEN = ("tagesordnung", "einladung")


def schlanker_stand(abo: dict, stand, heute, jetzt=None) -> dict:
    """Was die Übersicht vom Zustand braucht, ohne Dokument-Kennungen.

    `naechste_sitzung` ist die früheste ab heute. `tagesordnung_da` bezieht
    sich auf sie, `protokoll_da` auf die jüngste vergangene; beim
    Sitzungs-Abo beides auf seine eine Sitzung.
    """
    if not stand:
        return None
    jetzt = jetzt or datetime.datetime.now(datetime.timezone.utc)
    sitzungen = stand.get("sitzungen") or {}

    def hat(sid, arten):
        s = sitzungen.get(sid) or {}
        doks = s.get("dokumente") or {}
        return any(doks.get(a) for a in arten) or (
            arten is _TAGESORDNUNG_ARTEN and bool(s.get("tops_vorhanden")))

    kommend = sorted((s.get("sitzungsdatum") or "", sid) for sid, s in sitzungen.items()
                     if (_datum(s.get("sitzungsdatum")) or heute) >= heute)
    vergangen = sorted((s.get("sitzungsdatum") or "", sid) for sid, s in sitzungen.items()
                       if (_datum(s.get("sitzungsdatum")) or heute) < heute)
    naechste = {"id": kommend[0][1], "sitzungsdatum": kommend[0][0]} if kommend else None
    if abo.get("typ") == "sitzung":
        sid = (abo.get("sitzung") or {}).get("id")
        to_sid = pr_sid = sid
    else:
        to_sid = kommend[0][1] if kommend else None
        pr_sid = vergangen[-1][1] if vergangen else None
    grenze = jetzt - datetime.timedelta(days=7)
    mails = 0
    for z in stand.get("zustellungen") or []:
        try:
            if datetime.datetime.fromisoformat(str(z.get("ts"))) >= grenze:
                mails += int(z.get("mails") or 0)
        except ValueError:
            continue
    return {"erststand": stand.get("erststand"),
            "letzte_zustellung": stand.get("letzte_zustellung"),
            "letzter_lauf": stand.get("letzter_lauf"),
            "letzte_meldung": stand.get("letzte_meldung"),
            "mails_7_tage": mails, "sitzungen_n": len(sitzungen),
            "naechste_sitzung": naechste,
            "protokoll_da": bool(pr_sid and hat(pr_sid, _PROTOKOLL_ARTEN)),
            "tagesordnung_da": bool(to_sid and hat(to_sid, _TAGESORDNUNG_ARTEN))}
