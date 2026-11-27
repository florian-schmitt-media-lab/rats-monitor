"""Auslöser und Negativfilter der Stufe 1 des Storyalarms. Rein, ohne I/O.

Familie A: Abstimmungen aus `beschluss-status.json`; Familie B: Text der
Sidecars. Vertrag zwischen den Stufen: docs/storyalarm.md. Ein Treffer ist ein **Kandidat**, kein Fund: Stufe 2
prüft ihn, bevor irgendetwas ausgeliefert wird.

Kandidat:
    {id: "k-" + sha1(slug|docid|signal|fundstelle)[:12], signal, slug, docid,
     vorlage_id, sitzung_id, datum, fundstelle (≤ 600 Zeichen um den Treffer),
     ausloeser, erkannt_am, status: "offen", details: {…}}

`details` trägt, was Stufe 2 sonst neu ausrechnen müsste (Personen, Beträge,
Gruppe). Die Phrasenlisten stehen als Konstanten mit der Begründung, die sie
trägt; wer eine ändert, misst danach mit `storyalarm.py --messen`.
"""
import hashlib
import re

import storyalarm_beleg
import storyalarm_gruppen as reg

FUNDSTELLE_MAX = 600

# Dokumentrollen, die durchsucht werden. Einladungen und
# Tagesordnungen nie: sie tragen nur Titel, und jeder Titel stünde später im
# Protokoll noch einmal.
TEXT_ROLLEN = {"vorlage", "anlage", "protokoll", "protokollauszug", "beschlussuebersicht"}
PROTOKOLL_ROLLEN = {"protokoll", "protokollauszug", "beschlussuebersicht"}
# Bei der Dedup je Vorlage gewinnt die Rolle mit der kleineren Zahl.
ROLLEN_RANG = {"vorlage": 0, "protokollauszug": 1, "protokoll": 2, "beschlussuebersicht": 3, "anlage": 4}

VERWALTUNGSVORLAGE = "Beschlussvorlage"
VORLAGEN_ARTEN_TEXT = {"Beschlussvorlage", "Mitteilungsvorlage"}
ANTRAGS_ARTEN = {"Antrag", "Änderungsantrag"}


# ---------------------------------------------------------------------------
# Gemeinsames
# ---------------------------------------------------------------------------

def kandidat_id(slug, docid, signal, fundstelle):
    roh = f"{slug}|{docid}|{signal}|{fundstelle}".encode("utf-8")
    return "k-" + hashlib.sha1(roh).hexdigest()[:12]


def _kandidat(slug, docid, signal, fundstelle, *, vorlage_id, sitzung_id, datum,
              ausloeser, erkannt_am, details=None, id_basis=None):
    """`id_basis` ersetzt Docid und Fundstelle in der Id, wo der Kandidat über
    Läufe wächst (wiederholt_abgesetzt: eine dritte Station ändert die Fundstelle,
    nicht den Vorgang)."""
    fundstelle = (fundstelle or "")[:FUNDSTELLE_MAX]
    kid = (kandidat_id(slug, id_basis, signal, "") if id_basis
           else kandidat_id(slug, docid, signal, fundstelle))
    return {"id": kid, "signal": signal,
            "slug": slug, "docid": docid, "vorlage_id": vorlage_id,
            "sitzung_id": sitzung_id, "datum": datum, "fundstelle": fundstelle,
            "ausloeser": ausloeser, "erkannt_am": erkannt_am, "status": "offen",
            "details": details or {}}


def dedup(kandidaten):
    """Ein Kandidat je (Signal, Vorlage); bevorzugt die Vorlage vor Protokoll und
    Anlage (ein Vorgang liegt zwei- bis viermal im Bestand).
    Kandidaten ohne Vorlage bleiben einzeln stehen."""
    def rang(k):
        return (ROLLEN_RANG.get((k.get("details") or {}).get("rolle"), 9), k["datum"] or "", k["id"])
    out, gesehen = [], set()
    for k in sorted(kandidaten, key=rang):
        schluessel = (k["signal"], k["vorlage_id"]) if k["vorlage_id"] else (k["signal"], k["id"])
        if schluessel in gesehen:
            continue
        gesehen.add(schluessel)
        out.append(k)
    return out


def _sanitize(name):
    """Zwilling von build_fulltext_db._sanitize (Sidecar-Identität)."""
    name = (name or "").strip().replace("/", "_").replace("\\", "_")
    name = re.sub(r"\s+", "_", name)
    name = re.sub(r"[^A-Za-z0-9._-]", "", name)
    return name or "vorlage"


def docid_aus_pdf_url(url, slug):
    """Sidecar-Docid eines Sitzungs- oder Vorlagen-PDFs aus seiner öffentlichen URL
    (Zwilling von build_fulltext_db._session_docid/_docid_from_url)."""
    if not url:
        return None
    m = re.search(rf"/{re.escape(slug)}/(sitzungen|vorlagen)/(.+?)\.pdf$", url, re.I)
    if not m:
        return None
    rest = m.group(2).replace("/", "__")
    return _sanitize(("sitzung__" + rest) if m.group(1) == "sitzungen" else rest)


def vorlage_docid(rec):
    """Docid des Haupt-PDFs einer Vorlage (für Kandidaten ohne eigenes Dokument)."""
    url = rec.get("pdf_view_url") or next(
        (d.get("url") for d in rec.get("dokumente") or [] if d.get("url")), None)
    return docid_aus_pdf_url(url, rec.get("slug") or "") or _sanitize(str(rec.get("id")))


# ---------------------------------------------------------------------------
# Familie A: Abstimmungen
# ---------------------------------------------------------------------------

# A1/A2-Negativfilter im Belegtext: wer nicht mitstimmen durfte oder
# fehlte, ist kein Abweichler. Form: „Die Abstimmung erfolgt ohne
# Mitwirkung von Herrn X“.
BELEG_FILTER = re.compile(r"ohne Mitwirkung|bei Abwesenheit|Mitwirkungsverbot|nicht anwesend", re.I)
# Wahlen und Besetzungen: Personalentscheidungen, kein Sachdissens.
BETREFF_WAHL = re.compile(r"Neubesetzung|Umbesetzung|\bWahl\b|Wahlen\b|Bestellung|Ernennung|Entsendung")


def _personen_index(personen):
    """Nachname-Suffix → Liste (voller Name, Fraktion) aus dem Personen-Index."""
    return [(p.get("name") or "", p.get("fraktion")) for p in personen or []]


def _person_fraktion(slug, name, personen):
    """('ok', keys, fraktion) | ('einzel'|'unbekannt'|'mehrdeutig', None, None)."""
    treffer = [(n, f) for n, f in personen if n == name or n.endswith(" " + name)]
    mit = {f for n, f in treffer if f and f.strip().lower() not in ("ohne fraktion", "fraktionslos")}
    if not treffer:
        return "unbekannt", None, None
    if not mit:
        return ("einzel" if any(f for _, f in treffer) else "unbekannt"), None, None
    keysets = {frozenset(reg.fraktionen(slug, f)) for f in mit}
    keysets.discard(frozenset())
    if len(keysets) != 1:
        return "mehrdeutig", None, None
    return "ok", set(next(iter(keysets))), sorted(mit)[0]


def _hash(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


def beleg_hash(eintrag):
    """Inkrement-Schlüssel eines Status-Eintrags: Beleg und Ergebnis."""
    return _hash(f"{eintrag.get('beleg') or ''}|{eintrag.get('ergebnis')}|{eintrag.get('sitzungsdatum')}")


def _neue_stats():
    return {"belege": 0, "form_akteure": 0, "form_zahlen": 0, "form_keine": 0,
            "rest_unparsed": 0, "gremium_ohne_akteure": 0, "a1_aus": [],
            "koalitionsbruch_aenderungsantrag": 0, "verwaltungsspitze_antrag": 0,
            "personen_unbekannt": 0, "personen_mehrdeutig": 0, "personen_einzel": 0}


def kandidaten_aus_belegen(slug, status, records, personen, erkannt_am):
    """Familie A aus `beschluss-status.json`.

    status:   {vorlage_id: Status-Eintrag} (nur die neuen/geänderten)
    records:  {vorlage_id: explorer-Record}
    personen: [{name, fraktion}] der Kommune (personen-index, fraktion_je_kommune)
    Rückgabe: (kandidaten, abstimmungen, stats)
    """
    stats = _neue_stats()
    personen = _personen_index(personen)
    kandidaten, abstimmungen = [], []
    for vid, e in status.items():
        rec = records.get(vid) or {}
        art = rec.get("vorlagenart") or ""
        betreff = rec.get("betreff") or ""
        datum = e.get("sitzungsdatum")
        gremium = e.get("gremium") or ""
        beleg = e.get("beleg") or ""
        docid = docid_aus_pdf_url(e.get("pdf_url"), slug) or vorlage_docid(rec or {"id": vid, "slug": slug})
        sitzung = None
        m = re.search(r"/sitzungen/([^/]+)/", e.get("pdf_url") or "")
        if m:
            sitzung = f"{slug}:{m.group(1)}"

        def neu(signal, fundstelle, ausloeser, details=None):
            kandidaten.append(_kandidat(slug, docid, signal, fundstelle, vorlage_id=vid,
                                        sitzung_id=sitzung, datum=datum, ausloeser=ausloeser,
                                        erkannt_am=erkannt_am, details=details))

        signale = []
        # A5: abgelehnte Verwaltungsvorlage. Braucht keinen Beleg, auch die
        # Beratungsfolge-Stufe trägt es. Ein abgelehnter Antrag ist Alltag.
        if e.get("ergebnis") == "abgelehnt" and art == VERWALTUNGSVORLAGE:
            neu("verwaltungsvorlage_abgelehnt",
                beleg or f"{gremium} am {datum}: abgelehnt (Beratungsfolge)",
                f"Beschlussvorlage abgelehnt ({gremium}, {datum})")
            signale.append("verwaltungsvorlage_abgelehnt")

        if not beleg:
            continue
        stats["belege"] += 1
        p = storyalarm_beleg.parse(beleg)
        stats[f"form_{p['form']}"] += 1
        if p["rest_unparsed"]:
            stats["rest_unparsed"] += 1
        eintrag = {"vorlage_id": vid, "sitzungsdatum": datum, "gremium": gremium,
                   "form": p["form"], "beleg_hash": beleg_hash(e),
                   "segmente": [{"ziffer": s["ziffer"], "ergebnis": s["ergebnis"],
                                 "gegen": [a["text"] for a in s["gegen"]],
                                 "enthaltung": [a["text"] for a in s["enthaltung"]],
                                 "ja": s["ja"], "nein": s["nein"], "enth": s["enth"]}
                                for s in p["segmente"]],
                   "signale": signale}
        abstimmungen.append(eintrag)
        if p["form"] != "akteure":
            continue
        if not reg.nennt_akteure(slug, gremium):
            stats["gremium_ohne_akteure"] += 1
            continue
        if BELEG_FILTER.search(storyalarm_beleg.normalisiere(beleg)) or BETREFF_WAHL.search(betreff):
            continue
        fundstelle = storyalarm_beleg.normalisiere(beleg)
        aenderungsantrag = art == "Änderungsantrag" or bool(re.search(r"-\d{2}$", rec.get("vorlagennummer") or ""))

        # A1 Koalitionsbruch
        gruppen, grund = reg.gruppen_am(slug, datum)
        if grund and grund not in stats["a1_aus"]:
            stats["a1_aus"].append(grund)
        for g in gruppen:
            for s in p["segmente"]:
                minderheit = set()
                for a in s["gegen"] + s["enthaltung"]:
                    if a["art"] == "fraktion":
                        minderheit |= reg.fraktionen(slug, a["text"])
                teile = [sorted(t) for t in g["einheiten"] if t & minderheit]
                if 0 < len(teile) < len(g["einheiten"]):
                    if aenderungsantrag:
                        stats["koalitionsbruch_aenderungsantrag"] += 1
                        break
                    neu("koalitionsbruch", fundstelle,
                        f"Teil der Gruppe {g['name']} im Gegen-/Enthaltungsteil, der Rest nicht",
                        {"gruppe": g["name"], "ziffer": s["ziffer"],
                         "teile_abweichend": [k for t in teile for k in t if k in minderheit]})
                    signale.append("koalitionsbruch")
                    break

        # A2 Abweichler
        abw = []
        for s in p["segmente"]:
            for seite in ("gegen", "enthaltung"):
                teil = s[seite]
                fr = set()
                for a in teil:
                    if a["art"] == "fraktion":
                        fr |= reg.fraktionen(slug, a["text"])
                for a in teil:
                    if a["art"] != "person":
                        continue
                    lage, keys, fraktion = _person_fraktion(slug, a["name"], personen)
                    if lage != "ok":
                        stats[f"personen_{lage}"] += 1
                        continue
                    if keys & fr:
                        continue
                    if a["name"] not in [x["name"] for x in abw]:
                        abw.append({"name": a["name"], "fraktion": fraktion, "seite": seite,
                                    "ziffer": s["ziffer"]})
        if abw:
            neu("abweichler", fundstelle,
                "Ratsmitglied neben der eigenen Fraktion: " + ", ".join(
                    f"{x['name']} ({x['fraktion']})" for x in abw),
                {"personen": abw, "fraktion_quelle": "personen-index (aktuelle Fraktion)"})
            signale.append("abweichler")

        # A3 Verwaltungsspitze unterlegen: das Amt steht im Gegenteil, und der
        # Gegenteil ist in der Akteursform immer die unterlegene Seite (s. storyalarm_beleg).
        if reg.land(slug) == "NI":
            for s in p["segmente"]:
                if s["ergebnis"] in ("angenommen", "abgelehnt") and any(a["art"] == "amt" for a in s["gegen"]):
                    if art == VERWALTUNGSVORLAGE:
                        neu("verwaltungsspitze_unterlegen", fundstelle,
                            f"Verwaltungsspitze im unterlegenen Teil ({s['ergebnis']})",
                            {"ziffer": s["ziffer"]})
                        signale.append("verwaltungsspitze_unterlegen")
                    else:
                        stats["verwaltungsspitze_antrag"] += 1
                    break
    return dedup(kandidaten), abstimmungen, stats


# A6: Absetzungen aus der Beratungsfolge (explorer.json `beratungen[].beschluss`).
ABSETZUNG = re.compile(r"vertagt|zurückgezogen|abgesetzt|von der Tagesordnung", re.I)


def _familie(nummer):
    return re.sub(r"(-\d{2})+$", "", nummer or "")


def kandidaten_absetzungen(slug, records, erkannt_am):
    """A6 `wiederholt_abgesetzt`: dieselbe Vorlage oder ihre Familie (-01, -02)
    zum zweiten Mal vertagt oder zurückgezogen. Einmal ist Alltag."""
    familien, mitglieder = {}, {}
    for rec in records:
        if rec.get("slug") != slug:
            continue
        fam = _familie(rec.get("vorlagennummer"))
        for b in rec.get("beratungen") or []:
            text = f"{b.get('beschluss') or ''} {b.get('status') or ''}"
            if ABSETZUNG.search(text) and not re.search(r"zurückgestellt bis", text, re.I):
                familien.setdefault(fam, {})[(b.get("sitzungsdatum") or "", b.get("gremium") or "")] = (rec, b)
                mitglieder.setdefault(fam, [])
                if rec.get("id") not in mitglieder[fam]:
                    mitglieder[fam].append(rec.get("id"))
    out = []
    for fam, stationen in familien.items():
        if len(stationen) < 2 or not fam:
            continue
        reihe = sorted(stationen.items(), key=lambda kv: kv[0])
        erste = reihe[0][1][0]
        fundstelle = "; ".join(f"{b.get('gremium')} {d or 'ohne Datum'}: {b.get('beschluss') or b.get('status')}"
                               for (d, _), (_, b) in reihe)
        # Id und vorlage_id hängen an der Familie und ihrem ersten Mitglied, nicht
        # an den Stationen: eine dritte Absetzung oder ein neues -03 ist derselbe
        # Kandidat, das Journal zieht `anzahl` und `vorlage_ids` nach.
        out.append(_kandidat(slug, vorlage_docid(erste), "wiederholt_abgesetzt", fundstelle,
                             vorlage_id=erste.get("id"), sitzung_id=None,
                             datum=max(d for (d, _) in stationen) or None,
                             ausloeser=f"{len(stationen)} Absetzungen in der Vorlagenfamilie {fam}",
                             erkannt_am=erkannt_am, id_basis=f"familie:{fam}",
                             details={"familie": fam, "anzahl": len(stationen),
                                      "vorlage_ids": mitglieder[fam]}))
    return dedup(out)


# ---------------------------------------------------------------------------
# Familie B: Text
# ---------------------------------------------------------------------------

_TRENNUNG = re.compile(r"­\s*|(?<=[A-Za-zÄÖÜäöüß])-\s+(?!(?:und|oder|bzw|sowie|als|bis)\b)(?=[a-zäöüß])")


def _entbinde(text):
    """Text ohne weiche Trennstriche und Zeilenumbruch-Trennungen, dazu je Zeichen
    die Position im Original. So matchen die Phrasen über „fest- gestellt“ hinweg,
    und die Fundstelle bleibt trotzdem ein wörtlicher Ausschnitt des Sidecars."""
    teile, pos, i = [], [], 0
    for m in _TRENNUNG.finditer(text):
        teile.append(text[i:m.start()])
        pos.extend(range(i, m.start()))
        i = m.end()
    teile.append(text[i:])
    pos.extend(range(i, len(text)))
    return "".join(teile), pos


def _ausschnitt(orig, pos, start, ende):
    """≤ 600 Zeichen Original um den Treffer [start, ende) im entbundenen Text."""
    a = pos[start] if start < len(pos) else len(orig)
    b = pos[ende - 1] + 1 if 0 < ende <= len(pos) else a
    rest = max(0, FUNDSTELLE_MAX - (b - a))
    a2 = max(0, a - rest // 2)
    b2 = min(len(orig), b + (rest - (a - a2)))
    return re.sub(r"\s+", " ", orig[a2:b2]).strip()[:FUNDSTELLE_MAX]


_SATZENDE = re.compile(r"(?<=[a-zäöüß\)\"“”%])[.!?]\s+(?=[A-ZÄÖÜ„\"])")


def _satz(text, start, ende):
    """Der Satz um [start, ende) im entbundenen Text."""
    links = 0
    for m in _SATZENDE.finditer(text, max(0, start - 600), start):
        links = m.end()
    m = _SATZENDE.search(text, ende)
    rechts = m.start() + 1 if m and m.start() - ende < 600 else min(len(text), ende + 300)
    return text[links:rechts]


def _abschnitt(text, start_rx, ende_rx):
    """(start, ende) eines Formularabschnitts oder None."""
    m = re.search(start_rx, text)
    if not m:
        return None
    e = re.search(ende_rx, text[m.end():])
    return m.start(), (m.end() + e.start()) if e else len(text)


def _im_feld_f(slug, text, start):
    feld = reg.alternativen_feld(slug)
    if not feld:
        return False
    ab = _abschnitt(text, feld["start"], feld["ende"])
    return bool(ab and ab[0] <= start < ab[1])


def _beschluss_abschnitt(text):
    """Bereich „Beschluss: …“ bis zu den Formularfeldern A. bis G. (ein verbreitetes Vorlagenformular)."""
    return _abschnitt(text, r"Beschluss:", r"A\.\s*Finanzielle Auswirkungen|Sachverhalt:|Begründung:") or (0, min(len(text), 3000))


# --- B1 aufsichts_konflikt ---------------------------------------------------
# Formen, an denen sich Aufsicht und Prüfung zeigen: Haushaltsgenehmigungen mit
# „eingeschränkt genehmigt“, „ergeht unter der Auflage“ und „dauernde
# Leistungsfähigkeit … nicht festgestellt“; „Prüfungsmitteilung“/„überörtliche
# Kommunalprüfung“; „Ratsbeschluss … rechtswidrig war“; „kommunalaufsichtliche
# Bedenken“; „Prüfbericht des Rechnungsprüfungsamtes“.
AUFSICHT_FORMELN = [
    r"Prüfungsmitteilung",
    r"überörtliche[nr]? Kommunalprüfung",
    r"(?<![A-Za-zäöü])eingeschränkt genehmigt",      # nicht „uneingeschränkt genehmigt“
    r"ergeht unter der Auflage",
    # Abstand 160 statt 80: zwischen beiden Teilen kann ein Einschub wie „nach den
    # Kriterien des § 23 der Kommunalhaushalts- und -kassenverordnung (KomHKVO)“ stehen.
    r"dauernde Leistungsfähigkeit .{0,160}?nicht (?:mehr )?festgestellt",
    r"bei der Kommunalaufsicht beanstandet",
    r"kommunalaufsichtliche[rn]? (?:Bedenken|Stellungnahme)",
    r"für rechtswidrig erklärt",
    r"als materiell rechtswidrig",
    r"Ratsbeschluss .{0,80}?rechtswidrig war",
    r"Prüfbericht des Rechnungsprüfungsamt",
    r"Feststellungen? in den Prüfberichten",
    r"Nichtfreigabe",
    r"Einspruch de[sr] Oberbürgermeister",
    r"§ ?88 Abs\. ?1 Satz 2",
]
_AUFSICHT = re.compile("|".join(f"(?:{f})" for f in AUFSICHT_FORMELN), re.I)
# Fünf Filter. Verneinung: „Beanstandung“ steht in Vorlagen meist verneint,
# z. B. „keinen Anlass zu Beanstandungen“.
AUFSICHT_FILTER = re.compile(
    r"Beanstandungen durch die Urkundsbeamten|Beanstandungen müssen innerhalb von"   # Vertragsbaustein
    r"|nicht zu beanstanden|keine[nr]?\s+(?:\w+\s+){0,3}(?:Anlass zu (?:\w+ )?)?Beanstandung"  # Verneinung
    r"|keine Bedenken|keine Auflagen|nicht beanstandet|ohne Beanstandung"
    r"|völkerrechtswidrig|baurechtswidrig|rechtswidriges Parken"                       # Homonyme
    r"|§ ?53 HGrG|Bestätigungsvermerk|Prüfungsurteil ohne Modifizierung", re.I)         # Prüfvermerk-Routine
_RECHTSWIDRIG = re.compile(r"rechtswidrig", re.I)


def _b1(slug, text, meta, treffer):
    for m in _AUFSICHT.finditer(text):
        satz = _satz(text, m.start(), m.end())
        if AUFSICHT_FILTER.search(satz):
            continue
        # Rednerbehauptung im Beratungsverlauf eines Protokolls: „rechtswidrig“
        # ist dort Meinung, nicht Feststellung.
        if meta.get("rolle") in PROTOKOLL_ROLLEN and _RECHTSWIDRIG.search(m.group(0)):
            vor = text[max(0, m.start() - 3000):m.start()]
            b = vor.rfind("Beratungsverlauf")
            if b >= 0 and not re.search(r"Beschluss:|Abstimmungsergebnis", vor[b:]):
                continue
        # Paragraphen-Formeln sind Landesrecht Niedersachsen.
        if "§" in m.group(0) and reg.land(slug) != "NI":
            continue
        treffer("aufsichts_konflikt", m.start(), m.end(), m.group(0), {})
        return


# --- B2 vorhaben_aufgegeben ---------------------------------------------------
# Betreff-Typen: Streichliste („Bearbeitung von Ratsanträgen“), Sammelvorlagen
# („Einzustellende Verfahren der Bauleitplanung“). Andere Betreffe tragen zu viele Fehlalarme.
VORHABEN_BETREFF = re.compile(r"Einzustellende Verfahren der Bauleitplanung|Bearbeitung von Ratsanträgen"
                              r"|Aufhebung des Ratsbeschlusses")
# Die hochpräzisen Formeln.
VORHABEN_FORMELN = re.compile(
    r"Bauleitplanverfahren einzustellen|Die dazu vorliegenden Beschlüsse werden aufgehoben"
    r"|werden seitens der Verwaltung nicht weiter ?verfolgt|Abbruch des Verfahrens"
    r"|nicht weiterzuverfolgen|Aufstellungsbeschluss .{0,60}?(?:eingestellt|aufgehoben)"
    r"|das Verfahren (?:wird )?einzustellen|Verfahren wird eingestellt", re.I)
# Mittlere Auslöser nur mit Zusatzbedingung im Satz (Vorlagennummer oder
# „Ratsbeschluss vom“) und nur, wo das Formular bekannt ist.
VORHABEN_MITTEL = re.compile(r"nicht weiter ?verfolgt|wird aufgehoben|werden aufgehoben", re.I)
VORHABEN_ZUSATZ = re.compile(r"Ratsbeschlu(?:ss|ß)(?:es)? vom|Beschluss des Rates vom")
# Harte Filter (Satzebene).
VORHABEN_FILTER = re.compile(
    r"Neufassung|neu gefasst|ersetzt durch|tritt .{0,40}außer Kraft"   # Satzungs-/Richtlinien-Neufassung
    r"|Sperrvermerk"                                                   # Sperrvermerk
    r"|für unwirksam erklärt|Normenkontroll"                          # Reparatur nach Normverwerfung
    r"|Personal|Mehrweg|Haushalt", re.I)                               # Homonyme Einstellung/Rücknahme


def _b2(slug, text, meta, treffer):
    art = meta.get("vorlagenart") or ""
    if art in ANTRAGS_ARTEN and meta.get("ergebnis") != "angenommen":
        return
    betreff = meta.get("betreff") or ""
    if VORHABEN_BETREFF.search(betreff) and meta.get("rolle") == "vorlage":
        a, e = _beschluss_abschnitt(text)
        treffer("vorhaben_aufgegeben", a, min(e, a + 400), f"Betreff: {VORHABEN_BETREFF.search(betreff).group(0)}", {})
        return
    for m in VORHABEN_FORMELN.finditer(text):
        if _im_feld_f(slug, text, m.start()):
            continue
        treffer("vorhaben_aufgegeben", m.start(), m.end(), m.group(0), {})
        return
    if not reg.alternativen_feld(slug):
        return
    nummer = reg.nummer_regex(slug)
    for m in VORHABEN_MITTEL.finditer(text):
        if _im_feld_f(slug, text, m.start()):
            continue
        satz = _satz(text, m.start(), m.end())
        if not (VORHABEN_ZUSATZ.search(satz) or (nummer and re.search(nummer, satz))):
            continue
        # Die Neufassung steht oft im Folgesatz: „Die Beschlüsse zu 1., 2. und 3.
        # werden aufgehoben. Sie werden … neu gefasst.“
        if VORHABEN_FILTER.search(satz + text[m.end():m.end() + 250]):
            continue
        treffer("vorhaben_aufgegeben", m.start(), m.end(), m.group(0), {})
        return


# --- B3 kostensprung (früher: kostenfortschreibung) ------------------------------
# Betreff-Auslöser; dazu „Kostensteigerung“ (auch in „Baukostensteigerung“)
# und „Fortschreibung der … kosten“. „Nachtrag“ nur als ganzes Wort, sonst trüge jeder
# Nachtragshaushalt das Signal.
KOSTEN_BETREFF = re.compile(
    r"Mehrkosten|Kostenerhöhung|Kostenfortschreibung|Mehrbedarf|über- und außerplanmäßig"
    r"|außerplanmäßig|überplanmäßig|\bNachtrag\b|Kostenberechnung|Erhöhung des Zuschusses"
    r"|Kostensteigerung|Fortschreibung der .{0,60}?[Kk]osten", re.I)
_BETRAG = r"(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d+(?:,\d{1,2})?)\s?(Mio\.?|Millionen)?\s?(?:€|Euro|EUR)"
_PAAR_UM = re.compile(r"\bum " + _BETRAG + r" auf (?:dann |insgesamt |nunmehr )?" + _BETRAG)
_PAAR_VON = re.compile(r"\bvon (?:bisher |ursprünglich )?" + _BETRAG + r" auf (?:dann |insgesamt |nunmehr )?" + _BETRAG)
# „Mehrkosten bei der Baumaßnahme … in Höhe von insgesamt 1.240.000,00 €"
_MEHRBEDARF = re.compile(r"Mehr(?:bedarf|kosten|aufwand)\b[^.€]{0,100}?(?:in Höhe )?von (?:insgesamt |rd\. |rund |ca\. )?" + _BETRAG)
KOSTEN_SCHWELLE_FAKTOR = 1.10
KOSTEN_SCHWELLE_EURO = 100_000
# Abweichung vom ersten Entwurf: ein Textpaar ohne Geld-Betreff zählt erst ab 50.000 € alt,
# sonst meldete jede Gebührenerhöhung „von 2,50 € auf 3,00 €“ einen Sprung (+20 %).
KOSTEN_TEXT_MINDESTBASIS = 50_000


def _euro(zahl, mio):
    z = float(zahl.replace(".", "").replace(",", "."))
    return round(z * 1_000_000 if mio else z, 2)


def _schwelle(alt, neu):
    return neu >= alt * KOSTEN_SCHWELLE_FAKTOR or neu - alt >= KOSTEN_SCHWELLE_EURO


def _ganz(x):
    return int(x) if float(x).is_integer() else x


def _b3(slug, text, meta, treffer):
    if meta.get("rolle") != "vorlage":
        return              # Investitionsberichte (Anlagen) sind Reihen-Quelle, kein Ereignis
    art = meta.get("vorlagenart") or ""
    betreff_treffer = KOSTEN_BETREFF.search(meta.get("betreff") or "")
    if art not in VORLAGEN_ARTEN_TEXT and not betreff_treffer:
        return
    paare = []
    for m in _PAAR_UM.finditer(text):
        diff, neu = _euro(m.group(1), m.group(2)), _euro(m.group(3), m.group(4))
        paare.append((m, neu - diff, neu))
    for m in _PAAR_VON.finditer(text):
        paare.append((m, _euro(m.group(1), m.group(2)), _euro(m.group(3), m.group(4))))
    paare.sort(key=lambda p: p[0].start())
    for m, alt, neu in paare:
        if alt <= 0 or neu <= alt:
            continue
        if not _schwelle(alt, neu):
            continue
        if not betreff_treffer and alt < KOSTEN_TEXT_MINDESTBASIS:
            continue
        treffer("kostensprung", m.start(), m.end(), m.group(0),
                {"betrag_alt": _ganz(alt), "betrag_neu": _ganz(neu),
                 "prozent": round((neu / alt - 1) * 100, 1)})
        return
    for m in _MEHRBEDARF.finditer(text):
        betrag = _euro(m.group(1), m.group(2))
        if betrag >= KOSTEN_SCHWELLE_EURO:
            treffer("kostensprung", m.start(), m.end(), m.group(0), {"mehrbedarf": _ganz(betrag)})
            return
    if betreff_treffer and not paare:
        a, e = _beschluss_abschnitt(text)
        treffer("kostensprung", a, min(e, a + 400), f"Betreff: {betreff_treffer.group(0)}", {})


# --- B4 eilentscheidung -------------------------------------------------------
# Typische Formen: „im Wege der Eilentscheidung nach § 89“, „Eilentscheidung
# gem. § 89 NKomVG“.
EIL = re.compile(r"Eilentscheidung|§\s?89\s?(?:Satz \d\s?|S\. \d\s?)?NKomVG|Dringlichkeitsentscheidung")
# Dazu „Übersicht“: die Jahresübersicht der über- und außerplanmäßigen Ausgaben
# nennt in jeder Tabellenzeile „im Einvernehmen gem. § 89 NKomVG“.
EIL_FILTER_BETREFF = re.compile(r"Hauptsatzung|Geschäftsordnung|übersicht", re.I)
EIL_KOPF = 3000


def _b4(slug, text, meta, treffer):
    if reg.land(slug) != "NI" or meta.get("rolle") != "vorlage":
        return
    if (meta.get("vorlagenart") or "") not in VORLAGEN_ARTEN_TEXT:
        return
    betreff = meta.get("betreff") or ""
    if EIL_FILTER_BETREFF.search(betreff):
        return
    m = EIL.search(text[:EIL_KOPF])
    if not m and not EIL.search(betreff):
        return
    start, ende = (m.start(), m.end()) if m else (0, min(len(text), 200))
    fenster = text[max(0, start - 600):ende + 600]
    betraege = [_euro(b.group(1), b.group(2)) for b in re.finditer(_BETRAG, fenster)]
    treffer("eilentscheidung", start, ende, m.group(0) if m else f"Betreff: {EIL.search(betreff).group(0)}",
            {"betrag": _ganz(max(betraege))} if betraege else {})


# --- B5 kontrolle_abgegeben ---------------------------------------------------
# Typische Formen: Auflösung eines Vergabebeirats, höhere Wertgrenzen, ein
# Interpretationsbeschluss, der Zuständigkeiten verschiebt.
KONTROLLE_FORMELN = [
    (re.compile(r"Vergabebeirat"), re.compile(r"aufgelöst|Auflösung")),
    (re.compile(r"Geschäfte? der laufenden Verwaltung"), re.compile(r"erhöht|angehoben|heraufgesetzt")),
]
# Abweichung vom ersten Entwurf: „Wertgrenze + Betrag“ verlangt zusätzlich ein Änderungsverb
# im Satz; manche Vorlage nennt die KomHKVO-Wertgrenze nur als Rechtsgrundlage.
KONTROLLE_WERTGRENZE = re.compile(r"Wertgrenzen?")
KONTROLLE_AENDERUNG = re.compile(r"erhöh|anheb|angehoben|heraufgesetzt|verdoppel|neu festgesetzt")
# Nur im Beschlussteil: im Sachverhalt nennen viele Vorlagen den
# Interpretationsbeschluss als Zuständigkeitsquelle.
KONTROLLE_BESCHLUSS = re.compile(r"Interpretationsbeschluss|ohne erneute Beschlussfassung")


def _b5(slug, text, meta, treffer):
    if meta.get("rolle") != "vorlage":
        return
    hauptsatzung = bool(re.search(r"Hauptsatzung", meta.get("betreff") or ""))
    for wort, naehe in KONTROLLE_FORMELN:
        for m in wort.finditer(text):
            if naehe.search(text[max(0, m.start() - 150):m.end() + 150]):
                treffer("kontrolle_abgegeben", m.start(), m.end(), m.group(0), {})
                return
    for m in KONTROLLE_WERTGRENZE.finditer(text):
        satz = _satz(text, m.start(), m.end())
        if re.search(_BETRAG, satz) and KONTROLLE_AENDERUNG.search(satz):
            treffer("kontrolle_abgegeben", m.start(), m.end(), m.group(0), {})
            return
    a, e = _beschluss_abschnitt(text)
    im_beschluss = KONTROLLE_BESCHLUSS.search(text, a, e)
    im_betreff = KONTROLLE_BESCHLUSS.search(meta.get("betreff") or "")
    if not (im_beschluss or im_betreff):
        return
    if hauptsatzung and not im_betreff and not re.search(_BETRAG, text[a:e]):
        return              # reine Hauptsatzungs-Neufassung ohne Betragsänderung
    if im_beschluss:
        treffer("kontrolle_abgegeben", im_beschluss.start(), im_beschluss.end(), im_beschluss.group(0), {})
    else:
        treffer("kontrolle_abgegeben", a, min(e, a + 400), f"Betreff: {im_betreff.group(0)}", {})


# --- B8 fraktionswechsel ------------------------------------------------------
# Typische Form: Auflösung einer Fraktion oder Bildung einer Gruppe, im Betreff
# „Neubesetzung des Verwaltungsausschusses“, im Text „neue Sitzverteilung im Rat
# festgestellt“.
FRAKTIONSWECHSEL_BETREFF = re.compile(
    r"Neufeststellung der Sitzverteilung|Neubesetzung des Verwaltungsausschusses"
    r"|Auflösung der .{0,40}Fraktion|Bildung der Gruppe")
FRAKTIONSWECHSEL_TEXT = re.compile(r"neue Sitzverteilung im Rat festgestellt|Sitzverteilung im Rat (?:der Stadt \w+ )?festgestellt")


def _b8(slug, text, meta, treffer):
    betrieb = {"betrieb": "Gruppen-Registry prüfen"}
    m = FRAKTIONSWECHSEL_TEXT.search(text)
    if FRAKTIONSWECHSEL_BETREFF.search(meta.get("betreff") or "") and meta.get("rolle") == "vorlage":
        if m:
            treffer("fraktionswechsel", m.start(), m.end(), m.group(0), betrieb)
        else:
            a, e = _beschluss_abschnitt(text)
            treffer("fraktionswechsel", a, min(e, a + 400),
                    f"Betreff: {FRAKTIONSWECHSEL_BETREFF.search(meta['betreff']).group(0)}", betrieb)
        return
    if m and meta.get("rolle") in PROTOKOLL_ROLLEN:
        treffer("fraktionswechsel", m.start(), m.end(), m.group(0), betrieb)


# --- B9 mitwirkungsverbot -----------------------------------------------------
# Form „Die Beratung erfolgt ohne Mitwirkung von Herrn X“.
MITWIRKUNG = re.compile(r"ohne Mitwirkung (?:von|des|der)|Mitwirkungsverbot|§\s?41 NKomVG"
                        r"|nimm?t an (?:der )?Beratung und Abstimmung nicht teil"
                        r"|nehmen an (?:der )?Beratung und Abstimmung nicht teil")


def _b9(slug, text, meta, treffer):
    if meta.get("rolle") not in PROTOKOLL_ROLLEN:
        return
    for m in MITWIRKUNG.finditer(text):
        satz = _satz(text, m.start(), m.end())
        namen = re.findall(r"(?:Herrn?|Frau)\s+((?:Dr\.\s+)?[A-ZÄÖÜ][\wäöüß\-]+)", satz)
        treffer("mitwirkungsverbot", m.start(), m.end(), m.group(0), {"personen": namen})


DETEKTOREN = (_b1, _b2, _b3, _b4, _b5, _b8, _b9)


def _vorlage_im_protokoll(slug, text, start, nummer_zu_id):
    """Vorlagennummer des Tagesordnungspunkts, in dem der Treffer steht: die
    letzte Nummer davor (der TOP-Kopf trägt sie, „… DS/2022/0844 Ö Beratungsverlauf“)."""
    rx = reg.nummer_regex(slug)
    if not rx:
        return None, None
    letzte = None
    for m in re.finditer(rx, text[max(0, start - 4000):start]):
        letzte = m.group(0)
    return letzte, (nummer_zu_id or {}).get(letzte)


def kandidaten_aus_text(docid, text, meta):
    """Familie B auf einem Sidecar-Text.

    meta: {slug, vorlage_id, sitzung_id, datum, betreff, vorlagenart, rolle,
           vorlagennummer, erkannt_am, ergebnis, nummer_zu_id}
    """
    if (meta.get("rolle") or "") not in TEXT_ROLLEN or not text:
        return []
    slug = meta["slug"]
    norm, pos = _entbinde(text)
    out = []

    def treffer(signal, start, ende, ausloeser, details):
        vorlage_id = meta.get("vorlage_id")
        d = dict(details, rolle=meta.get("rolle"))
        if meta.get("rolle") in PROTOKOLL_ROLLEN and not vorlage_id:
            nummer, vorlage_id = _vorlage_im_protokoll(slug, norm, start, meta.get("nummer_zu_id"))
            if nummer:
                d["vorlagennummer"] = nummer
        out.append(_kandidat(slug, docid, signal, _ausschnitt(text, pos, start, ende),
                             vorlage_id=vorlage_id, sitzung_id=meta.get("sitzung_id"),
                             datum=meta.get("datum"), ausloeser=ausloeser,
                             erkannt_am=meta.get("erkannt_am"), details=d))

    for detektor in DETEKTOREN:
        detektor(slug, norm, meta, treffer)
    return dedup(out)
