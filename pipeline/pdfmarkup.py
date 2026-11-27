"""Layout-bewusste PDF-Extraktion: Fettungen und Durchstreichungen als Markup.

Warum es dieses Modul neben `pdftext` gibt: `pdfminer.high_level.extract_text`
liefert reinen Text ohne Font- und Geometrie-Information, `normalize_text`
plättet danach auch noch die Zeilenstruktur. Für die Volltextsuche ist das genau
richtig — für **Änderungsanträge** ist es fatal: die arbeiten mit
durchgestrichenem Alt-Text und fett gesetztem Neu-Text, und ohne diese
Unterscheidung kann kein Modell den Unterschied zum Ursprungsantrag
herausarbeiten. Es liest den gestrichenen Absatz als Forderung mit.

Das Ergebnis geht in ein EIGENES Artefakt (`<slug>/markup/<docid>.txt`), nicht
in das Klartext-Sidecar. Das Klartext-Sidecar speist FTS5-Suche, Snippets,
Protokollauszüge, Entitäten und die Abo-Regeln; Markup-Zeichen darin würden die
TOP-Segmentierung in `protokollauszug` und die wörtliche Beleg-Prüfung in
`beschluss_prompt` still brechen. Ein Feld tritt neben das alte, es ersetzt es
nicht.

**Woran Fett und Durchstreichung erkannt werden.** Fett steht im Font: PyMuPDF
setzt Bit 4 der Span-Flags (und der Fontname trägt es meist mit). Durchstreichung
steht NICHT im Font — Word und LibreOffice exportieren sie als gezeichneten
Pfad, einen flachen Balken über der Zeile. Unterstreichung ist derselbe Balken,
nur tiefer. Das einzige Unterscheidungsmerkmal ist deshalb die Höhenlage relativ
zur Zeile (`_STRICH_BAND`). An 300 echten Dokumenten gemessen: 73 % der
Änderungsanträge tragen eine erkannte Streichung gegenüber 6 % im Querschnitt
aller übrigen Vorlagen, unterstrichene Abschnitts-Überschriften ("Beschluss:",
"Sachverhalt:") fallen nicht darauf herein.

Extrahiert wird — wie in `pdftext` — im Kindprozess mit hartem Timeout. PyMuPDF
ist C-Code: ein pathologisches PDF hängt oder stirbt dort, wo ein `except` nicht
mehr hilft, und darf den Index-Lauf weder blockieren noch abbrechen.
`markup_aus_pdf` wirft nie und liefert im Zweifel "".
"""
import os
import re

import pdftext

# Kennung der Erkennungsregeln. Sie steht als Objekt-Metadatum an jedem
# Markup-Sidecar; ein Bump zieht den Bestand über den stündlichen Pass
# automatisch nach (build_markup.kandidaten). Hochzählen, sobald sich die Tags,
# das Höhenband oder die Renderregeln ändern — sonst bleibt der Bestand still
# auf der alten Auslegung stehen, während neue Dokumente die neue tragen.
FORMAT_VERSION = 1

# Tags bewusst NICHT `**`/`~~`: SUMMARY_PROMPT Regel 5 verlangt in der AUSGABE
# genau EINE `**`-Fettung, und `frontend/lib/parse-bold.ts` rendert jedes `**`
# als <strong>. Ein Input voller `**` verleitet das Modell zum Echo und damit zu
# einem Regelverstoß, den niemand mehr dem Input zuordnet.
FETT_AUF, FETT_ZU = "[fett]", "[/fett]"
STRICH_AUF, STRICH_ZU = "[gestrichen]", "[/gestrichen]"
_MARKUP = re.compile(r"\[/?(?:fett|gestrichen)\]")

# Höhenlage des Balkens, gemessen vom Zeilenoberrand als Anteil der Zeilenhöhe.
# Eine Durchstreichung sitzt auf der x-Höhe (rund 0,5), eine Unterstreichung
# unterhalb der Grundlinie (rund 0,9 bis 1,1). Das Band ist nach oben knapp
# gehalten, damit der Oberrand einer Tabellenzelle nicht hineinragt.
_STRICH_BAND = (0.35, 0.72)
# Ein Balken über 3 pt Höhe ist keine Streichung, sondern eine Farbfläche
# (Hervorhebung, Tabellen-Hintergrund); unter 3 pt Breite ist er ein Artefakt.
_MAX_BALKENHOEHE = 3.0
_MIN_BALKENBREITE = 3.0
# Wie viel des Zeichens der Balken überdecken muss. Unter 1.0, weil Balken oft
# an der Wortgrenze enden und das letzte Zeichen nur teilweise treffen.
_MIN_UEBERDECKUNG = 0.6
_FETT_FLAG = 1 << 4

# Silbentrennung am Zeilenende zusammenziehen — gleiche Regel wie
# `pdftext.normalize_text`, nur OHNE das anschließende Whitespace-Kollabieren:
# das Markup-Artefakt behält seine Zeilen- und Absatzstruktur, weil genau die
# dem Modell zeigt, welcher Block gestrichen und welcher neu ist.
_TRENNUNG = re.compile(r"([A-Za-zÄÖÜäöüß])-[ \t]*\n[ \t]*([A-Za-zÄÖÜäöüß])")


def _balken(seite):
    """Waagerechte, flache Striche der Seite als (x0, x1, y_mitte).

    Sammelt Rechtecke und Linien aus den Zeichenpfaden. Word setzt die
    Durchstreichung als gefülltes Rechteck, LibreOffice und die RIS-Exporte
    meist als Linie — beides muss rein, sonst fehlt je nach Hauskonvention die
    halbe Erkennung.
    """
    raus = []
    for pfad in seite.get_drawings():
        for stueck in pfad["items"]:
            art = stueck[0]
            if art == "re":
                r = stueck[1]
                x0, y0, x1, y1 = r.x0, r.y0, r.x1, r.y1
            elif art == "l":
                p1, p2 = stueck[1], stueck[2]
                if abs(p1.y - p2.y) > 1.2:
                    continue  # schräg oder senkrecht -> kein Strich durch Text
                x0, x1 = min(p1.x, p2.x), max(p1.x, p2.x)
                y0 = y1 = (p1.y + p2.y) / 2
            else:
                continue
            if (y1 - y0) > _MAX_BALKENHOEHE or (x1 - x0) < _MIN_BALKENBREITE:
                continue
            raus.append((x0, x1, (y0 + y1) / 2))
    return raus


def _zeichen_der_zeile(zeile, balken):
    """(Zeichen, fett, gestrichen) je Zeichen einer Textzeile.

    Die Kandidaten-Balken werden EINMAL je Zeile über das Höhenband gefiltert;
    je Zeichen bleibt nur noch der waagerechte Überlappungstest. Ohne diese
    Vorauswahl wäre eine Seite mit Lageplan (über tausend Pfade) ein
    Kreuzprodukt aus Zeichen und Pfaden.
    """
    spans = zeile.get("spans") or []
    if not spans:
        return []
    # Nur waagerechte Zeilen: bei gedrehtem Text (Stempel, Seitenrand) sagt die
    # Höhenlage eines Balkens nichts über Streichung aus.
    waagerecht = abs((zeile.get("dir") or (1, 0))[1]) < 0.01
    oben = min(s["bbox"][1] for s in spans)
    unten = max(s["bbox"][3] for s in spans)
    hoehe = max(unten - oben, 1.0)
    von, bis = oben + _STRICH_BAND[0] * hoehe, oben + _STRICH_BAND[1] * hoehe
    kandidaten = [b for b in balken if von <= b[2] <= bis] if waagerecht else []

    raus = []
    for span in spans:
        fett = bool(span["flags"] & _FETT_FLAG) or "bold" in span["font"].lower()
        for ch in span["chars"]:
            zeichen = ch["c"]
            gestrichen = False
            if zeichen.strip() and kandidaten:
                x0, x1 = ch["bbox"][0], ch["bbox"][2]
                breite = max(x1 - x0, 0.1)
                for bx0, bx1, _ in kandidaten:
                    if min(bx1, x1) - max(bx0, x0) >= _MIN_UEBERDECKUNG * breite:
                        gestrichen = True
                        break
            raus.append((zeichen, fett, gestrichen))
    return raus


def _luecken_erben(zeichen):
    """Auszeichnung je Zeichen, Whitespace erbt sie von seinen Nachbarn.

    Die Durchstreichung wird je WORT gezeichnet, die Leerzeichen dazwischen
    bleiben unberührt. Ohne diese Regel zerfiele ein gestrichener Satz in ein
    Dutzend Einzel-Tags ("[gestrichen]Die[/gestrichen] [gestrichen]Stadt…").
    Ein Leerzeichen erbt nur, wenn links UND rechts dasselbe steht — sonst
    schöbe sich ein Tag über eine echte Grenze hinweg.
    """
    n = len(zeichen)
    flags = [(f, s) for _, f, s in zeichen]
    for i, (c, _, _) in enumerate(zeichen):
        if c.strip():
            continue
        links = i - 1
        while links >= 0 and not zeichen[links][0].strip():
            links -= 1
        rechts = i + 1
        while rechts < n and not zeichen[rechts][0].strip():
            rechts += 1
        passt = links >= 0 and rechts < n and flags[links] == flags[rechts]
        flags[i] = flags[links] if passt else (False, False)
    return flags


def _entschaerfe(text: str) -> str:
    """Eine Marke, die WÖRTLICH im PDF steht, verliert ihre Marken-Wirkung.

    Die PDFs kommen aus fremden Ratsinformationssystemen, sind also nicht
    vertrauenswürdig. Stünde `[gestrichen]` als Zeichenfolge im Dokument, läse
    das Modell eine Auszeichnung, die niemand gesetzt hat — im Zweifel um die
    eigentliche Forderung herum, damit sie als „gestrichen" durchfällt. Nach
    dieser Stelle gilt die Zusage: JEDE Marke im Markup-Sidecar stammt von uns.

    Der Inhalt bleibt lesbar (`[fett]` → `[ fett ]`), es verschwindet nur die
    Wirkung. Löschen wäre schlechter: dann verschwiegen wir dem Leser, dass im
    Dokument etwas stand.
    """
    return _MARKUP.sub(lambda m: "[ " + m.group(0)[1:-1] + " ]", text)


def _zeile_als_text(zeichen):
    """Eine Zeichenfolge zu Text mit Tags; Tags stehen immer wortaußen.

    Ein Tag mitten im Wort wäre für jeden Leser Gift: der FTS5-Tokenizer zerlegt
    "Aender[fett]ungsantrag" in zwei Tokens, und eine Fundstelle fände das Wort
    nicht mehr. Deshalb wandert führender und folgender Whitespace eines Laufs
    vor bzw. hinter das Tag.
    """
    if not zeichen:
        return ""
    teile, lauf, aktuell = [], [], None
    for (c, _, _), flag in zip(zeichen, _luecken_erben(zeichen)):
        if flag != aktuell:
            if lauf:
                teile.append(("".join(lauf), aktuell))
            lauf, aktuell = [], flag
        lauf.append(c)
    if lauf:
        teile.append(("".join(lauf), aktuell))

    raus = []
    for text, (fett, gestrichen) in teile:
        text = _entschaerfe(text)
        kern = text.strip()
        if not kern or not (fett or gestrichen):
            raus.append(text)
            continue
        vor = text[:len(text) - len(text.lstrip())]
        nach = text[len(text.rstrip()):]
        auf = (FETT_AUF if fett else "") + (STRICH_AUF if gestrichen else "")
        zu = (STRICH_ZU if gestrichen else "") + (FETT_ZU if fett else "")
        raus.append(vor + auf + kern + zu + nach)
    return "".join(raus).rstrip()


def _zusammenziehen(text: str) -> str:
    """Absätze lesbar machen: Silbentrennung auflösen, gleiche Läufe verbinden.

    Ein durchgestrichener Absatz kommt zeilenweise ausgezeichnet aus dem
    Renderer. `[/gestrichen]\\n[gestrichen]` an jedem Zeilenende bläht den Input
    auf und zerhackt für das Modell den Block, der gerade als EINE Einheit
    gelesen werden soll.
    """
    text = _TRENNUNG.sub(r"\1\2", text)
    for auf, zu in ((FETT_AUF, FETT_ZU), (STRICH_AUF, STRICH_ZU)):
        text = re.sub(re.escape(zu) + r"\n" + re.escape(auf), "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _pymupdf():
    """Das PyMuPDF-Modul, unter seinem heutigen UND seinem alten Namen.

    Seit 1.25 heisst es `pymupdf`; `fitz` ist ein Alias, das beim Import eine
    Deprecation-Warnung AUF STDOUT schreibt. Stdout ist hier der Rueckkanal des
    Kindprozesses — die Warnung stuende sonst als erste Zeile in jedem
    Markup-Sidecar (`_NUTZTEXT_AB` faengt sie zusaetzlich ab, aber gar nicht
    erst erzeugen ist besser).
    """
    try:
        import pymupdf
        return pymupdf
    except ImportError:  # PyMuPDF < 1.25
        import fitz
        return fitz


def markup_lokal(pdf_bytes: bytes, maxpages: int = pdftext.DEFAULT_MAXPAGES) -> str:
    """Die eigentliche Extraktion, IM AUFRUFENDEN PROZESS.

    Öffentlich, weil der Kindprozess von `markup_aus_pdf` genau sie aufruft —
    so bleibt der Algorithmus normaler, testbarer Python-Code und muss nicht als
    String im Kindprozess-Code stehen (anders als `pdftext._EXTRACT_CODE`, der
    mit vier Zeilen auskommt). Für den Regelbetrieb `markup_aus_pdf` nehmen:
    diese Funktion hat keinen Timeout-Schutz.
    """
    fitz = _pymupdf()

    with fitz.open(stream=pdf_bytes, filetype="pdf") as doc:
        zeilen = []
        for nr in range(min(doc.page_count, maxpages)):
            seite = doc[nr]
            balken = _balken(seite)
            for block in seite.get_text("rawdict", sort=True)["blocks"]:
                for zeile in block.get("lines") or ():
                    zeilen.append(_zeile_als_text(_zeichen_der_zeile(zeile, balken)))
                zeilen.append("")  # Blockende ist eine Absatzgrenze
    return _zusammenziehen("\n".join(zeilen))


# Trennmarke zwischen fremdem Stdout-Geschwaetz und dem Nutztext. Der
# Kindprozess liefert ueber stdout, und dorthin schreiben Bibliotheken
# ungefragt mit: PyMuPDF >= 1.25 meldet beim `fitz`-Import eine
# Deprecation-Warnung, andere koennten morgen etwas anderes melden. Ohne die
# Marke stuende jede solche Zeile im Sidecar und damit im Modell-Input — der
# erste CI-Lauf ist genau daran gescheitert, waehrend es lokal gruen war.
# Alles VOR der Marke wird verworfen, alles danach ist Nutztext.
_NUTZTEXT_AB = "\x00\x00MARKUP\x00\x00"

# Kindprozess: PDF von stdin, Markup-Text nach stdout. argv[1] = maxpages,
# argv[2] = Verzeichnis dieses Moduls (der Kindprozess erbt das
# Arbeitsverzeichnis des Aufrufers, nicht zwingend das Repo).
_MARKUP_CODE = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[2])\n"
    "import pdfmarkup\n"
    f"mp = int(sys.argv[1]) if len(sys.argv) > 1 else {pdftext.DEFAULT_MAXPAGES}\n"
    "txt = pdfmarkup.markup_lokal(sys.stdin.buffer.read(), mp) or ''\n"
    "sys.stdout.write(pdfmarkup._NUTZTEXT_AB)\n"
    "sys.stdout.flush()\n"
    "sys.stdout.buffer.write(txt.encode('utf-8', 'replace'))\n"
)


def markup_aus_pdf(pdf_bytes: bytes, maxpages: int = pdftext.DEFAULT_MAXPAGES,
                   timeout: int = 60) -> str:
    """Text der ersten `maxpages` Seiten mit Fett-/Streichungs-Markup.

    "" bei leerem Input, kaputtem PDF, Timeout oder jedem anderen Fehler —
    wirft nie. Der Seitendeckel ist derselbe wie beim Klartext-Sidecar
    (`pdftext.DEFAULT_MAXPAGES`), damit beide Artefakte eines Dokuments
    denselben Ausschnitt beschreiben; ein Modell, das den Markup-Text liest,
    darf nicht weniger sehen als die Suche.
    """
    if not pdf_bytes:
        return ""
    roh = pdftext._run_python_subprocess(
        _MARKUP_CODE, pdf_bytes, timeout,
        extra_args=[str(maxpages), os.path.dirname(os.path.abspath(__file__))])
    # Ohne Marke ist der Lauf gescheitert (Timeout, Kill, Import-Fehler) — dann
    # gilt dieselbe Zusage wie bei pdftext: "" statt halber Wahrheit.
    if _NUTZTEXT_AB not in roh:
        return ""
    return roh.split(_NUTZTEXT_AB, 1)[1]


def strip_markup(text: str) -> str:
    """Die Tags wieder entfernen — der Klartext, Zeichen für Zeichen.

    Für jeden Leser, der den Markup-Text gegen etwas Ungetaggtes hält: ein
    Modell zitiert seinen Beleg ohne Tags, eine Fundstelle sucht das blanke
    Wort. Ohne diesen Baustein baut sich jeder Aufrufer seine eigene, driftende
    Fassung der Regel.
    """
    return _MARKUP.sub("", text or "")


def hat_markup(text: str) -> bool:
    """Ob im Text überhaupt eine Auszeichnung steckt.

    Unterscheidet "Dokument ohne Fett und ohne Streichung" von "kein
    Markup-Artefakt vorhanden" — nur die zweite Lage ist ein Rückfall auf das
    Klartext-Sidecar wert.
    """
    return bool(text) and bool(_MARKUP.search(text))
