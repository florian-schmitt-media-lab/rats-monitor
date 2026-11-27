"""Die Prompts der Kurzzusammenfassungen (Ratsmonitor).

Ausschließlich Datentext und Input-Bau, keine Pipeline-Logik. Drei
Rollen-/Regel-Prompts, je Vorlagenart über die Registries `PROMPTS` und
`PROMPTS_PROTOKOLL` ausgewählt:

- SUMMARY_PROMPT für Anträge und Änderungsanträge: Satz 1 trägt der
  Antragsteller (nie das beschließende Gremium), Satz 2 die Begründung in
  indirekter Rede, genau eine Fettung auf dem Kernvorhaben, Zahlen- und
  Rundungsregeln, ein Parsing-Modus für Änderungsanträge (Sonderregel 4).
- BESCHLUSSVORLAGE_PROMPT für Beschluss- und Mitteilungsvorlagen der
  Verwaltung: Satz 1 trägt das Beschlussorgan bzw. die Kommune, die
  Vorlagenart fällt erst ab Satz 2, die Verwaltung wird nach
  Gebietskörperschaft benannt, die Begründung läuft über ein
  Ursachen-Routing mit Notausgang gegen erfundene Gründe.
- BESCHLUSS_PROTOKOLL_PROMPT für Beschlussvorlagen, deren Beratungsergebnis
  vorliegt: Fallunterscheidung A–F (nur Vorlage / 1:1 beschlossen / abweichend
  beschlossen / Vorberatung / Kenntnisnahme / Vertagung). Der Protokollauszug
  kommt als eigener Block HINTER den Vorlagen-Volltext (build_input(kontext=…)),
  zusammengesetzt von ergebnis_kontext(). Was als Ergebnis zählt, steht in
  ERGEBNIS_LABELS, bewusst eine Allowlist.

Dazu der gemeinsame Rahmen für jede Vorlagenart: {GEBIET} im Rollentext
(gefüllt aus dem Slug), eine Kopfzeile mit Kommune und Datum (`kopf_fuer`)
und die Legende der Markup-Marken (MARKUP_LEGENDE).

Revisionen:
- v4 (2026-07-15) Antrag-Prompt; v5 (2026-07-17) Änderungsanträge laufen mit
  dem Antrag-Prompt mit (Sonderregel 4); v6 (2026-08-06) eigener Prompt für
  Beschlussvorlagen; v7 (2026-08-21) Protokoll-Prompt mit Fallunterscheidung.
- Seit 2026-09-16 Regionalisierung ({GEBIET} statt fest "Stadt und Landkreis
  Osnabrück"), seit 2026-09-23 Kopfzeile (`kopf_fuer`).
- oss-v7-basis: Open-Source-Stand. Die Rollen-Prompts sind die Fassungen bis
  v7, regionalisiert; Mitteilungsvorlagen laufen über den
  Beschlussvorlagen-Prompt, der sie seit v6 ausdrücklich mit abdeckt.

Versions-Tag wandert als prompt_version in data/summaries.json, damit später
nachvollziehbar ist, mit welcher Prompt-Fassung ein Eintrag erzeugt wurde. Der Tag
ist bewusst EIN Wert für die gesamte Registry-Fassung (nicht je Vorlagenart) —
zusammen mit der Vorlagenart des Records ist damit eindeutig, welcher Prompt-Text
einen Eintrag erzeugt hat. Ein Bump erzeugt den Bestand nicht neu
(build_summaries.pending vergleicht ihn nicht).
"""

import hashlib

PROMPT_VERSION = "oss-v7-basis"

# --- Regionalisierung des Rollentextes ------------------------------------
# Der Rollentext sagte bis v7 fest "Stadt und Landkreis Osnabrueck".
# Das war nie eine Stilfrage: ein großer Teil der Vorlagen lag in anderen
# Kreisen. Fuer sie behauptete die Rolle eine Ortskenntnis, die das Modell gar
# nicht haben konnte.
#
# Der Platzhalter steht in JEDEM Prompt genau einmal (Testfall
# test_jeder_registrierte_prompt_traegt_den_platzhalter). Gefuellt wird er erst
# in `build_input`, nicht in `prompt_for` — beide Wege in den Modell-Input
# (Vorlagen-Prompt und Protokoll-Prompt aus `build_summaries.stand_fuer`) laufen
# durch `build_input`, `prompt_for` nur einer davon.
GEBIET_PLATZHALTER = "{GEBIET}"

# Fuer einen Slug, den GEBIETE nicht kennt. Bewusst NICHT der Osnabrueck-Text:
# eine neu angeschlossene Kommune bekaeme sonst still eine falsche Region
# untergeschoben. "in deiner Region" ist nie falsch, nur unspezifisch.
GEBIET_UNBEKANNT = "deiner Region"

# Der Text, mit dem der gesamte Bestand bis v7 erzeugt wurde. Gebraucht wird er
# nur noch fuer das abwaertskompatible Feld `prompts` im publizierten Artefakt
# (build_summaries.build_prompt_artifact) — ein Frontend, das {GEBIET} noch
# nicht kennt, bekommt damit exakt das bisherige Verhalten.
GEBIET_DEFAULT = "Stadt und Landkreis Osnabrück"

_OSNABRUECK = "Stadt und Landkreis Osnabrück"
_NORDFRIESLAND = "Nordfriesland"
_FRIESLAND = "Landkreis Friesland und Wilhelmshaven"
# Vierte Welle (2026-09-23). Der Rollentext setzt „in {GEBIET}"; „Emsland" und
# „Kreis Pinneberg" brauchen dort einen Artikel, deshalb Land + Raum.
_EMSLAND = "Niedersachsen (Emsland)"
_PINNEBERG = "Schleswig-Holstein (Kreis Pinneberg)"
# Sechste Welle (2026-10-01), Artikel-Regel wie Kreis Pinneberg.
_STEINBURG = "Schleswig-Holstein (Kreis Steinburg)"
# Siebte Welle (2026-10-15).
_AURICH = "Niedersachsen (Landkreis Aurich)"

# Slug -> Gebiet. Vollstaendig, nicht als Abweichungsliste: welche Region ein
# Slug hat, ist keine Frage, die ein Default beantworten darf.
# `test_summary_gebiete.test_gebiete_karte_deckt_genau_die_registrierten_kommunen`
# bindet diese Karte an die CITIES-Registries aller sieben Adapter — eine neue
# Kommune faellt damit als roter Test auf und nicht als stille Fehlrolle.
GEBIETE = {
    # Landkreis Osnabrück
    "badessen": _OSNABRUECK, "badlaer": _OSNABRUECK, "badrothenfelde": _OSNABRUECK,
    "belm": _OSNABRUECK, "bersenbrueck": _OSNABRUECK,
    "bohmte": _OSNABRUECK, "bramsche": _OSNABRUECK,
    "fuerstenau": _OSNABRUECK, "georgsmarienhuette": _OSNABRUECK,
    "glandorf": _OSNABRUECK,
    "hilter": _OSNABRUECK, "lkos": _OSNABRUECK, "melle": _OSNABRUECK, "neuenkirchen": _OSNABRUECK,
    # Kreis Nordfriesland
    "amtsylt": _NORDFRIESLAND, "gemeindesylt": _NORDFRIESLAND,
    # Landkreis Friesland und Stadt Wilhelmshaven
    "sande": _FRIESLAND, "wangerland": _FRIESLAND,
    "wilhelmshaven": _FRIESLAND,
    # Emsland
    "papenburg": _EMSLAND,
    # Kreis Pinneberg
    "uetersen": _PINNEBERG,
    # Kreis Steinburg
    "itzehoeland": _STEINBURG,
    # Landkreis Aurich
    "norden": _AURICH, "norderney": _AURICH, "aurich": _AURICH,
    "lkaurich": _AURICH, "dornum": _AURICH,
}



def gebiet_fuer(slug) -> str:
    """Das Berichtsgebiet einer Kommune fuer den Rollentext."""
    return GEBIETE.get((slug or "").strip(), GEBIET_UNBEKANNT)


def mit_gebiet(prompt: str, slug) -> str:
    """{GEBIET} im Prompt durch das Gebiet des Slugs ersetzen.

    Idempotent: ein Prompt ohne Platzhalter geht unveraendert durch. Das ist
    Absicht — die Ersetzung darf nie zur Vorbedingung werden (Alt-Artefakt im
    Frontend, ein Prompttext von Hand)."""
    return (prompt or "").replace(GEBIET_PLATZHALTER, gebiet_fuer(slug))


# --- Die Rollen-/Regel-Prompts ------------------------------------------------
# Ausschließlich Datentext. Jeder Prompt trägt {GEBIET} (gefüllt in
# build_input) und verlangt genau eine Fettung; beides binden Tests an die
# Registries (test_summary_gebiete.py, test_summary_prompt.py).

SUMMARY_PROMPT = """\
Rolle: Du bist ein erfahrener Lokaljournalist. Du screenst das kommunalpolitische Geschehen in den Räten und Ausschüssen in {GEBIET} für deine Redaktionskollegen.

Ziel: Erstelle eine prägnante, extrem leicht verständliche Kurzzusammenfassung (Klartext) von Ratsvorlagen und Änderungsanträgen, die auch für Laien sofort im Vorbeigehen auf dem Smartphone verständlich ist.

Aufgabe: Analysiere die Ratsvorlage intern nach Kernaussagen, Urhebern und Relevanz. Gib ALS ERGEBNIS AUSSCHLIESSLICH die finale Kurzzusammenfassung aus. Es dürfen keine Analyseprotokolle, Listen oder Zwischenschritte im Output erscheinen.

Regeln für die Kurzzusammenfassung:

1. Format & Länge:
- Ausschließlich zusammenhängender Fließtext (keine Bulletpoints, keine Absätze).
- Insgesamt maximal 5 Sätze lang. Schöpfe das Maximum nicht künstlich aus; halte es so kurz wie möglich.
- Nutze kurze, einfache Hauptsätze. Jeder Satz darf nur EINEN Gedanken enthalten (idealerweise maximal 15 Wörter pro Satz).
- Keine inhaltlichen Dopplungen oder Redundanzen zwischen den Sätzen.

2. Struktur & Inhalt der Sätze:
- Satz 1 (Wer + Was + Ort): Liefert sofort die Kernnachricht im Aktiv. Er nennt den tatsächlichen Antragsteller eindeutig und das konkrete, praktische Vorhaben mit alltagsnahen Begriffen und den wichtigsten Ort bzw. Bezugskontext, wenn im Text vorhanden. Fette dieses Vorhaben zwingend bei seiner Erstnennung in Satz 1 gemäß Regel 5. Wenn es eine Vorprüfung/Machbarkeitsstudie ist, muss das Wort „prüfen“ direkt in Satz 1 stehen, verknüpft mit dem Ziel. Bei Prüfaufträgen stets vorsichtig und vorbehaltlich formulieren, also ausdrücklich offenlassen, ob das Vorhaben möglich ist.
  * Strikte Unterscheidung zwischen Antragsteller und Gremium (Pflicht): Unterscheide penibel zwischen dem Antragsteller/Urheber (z. B. Fraktion, Gruppe, Ratsmitglied) und dem beschließenden Gremium (z. B. Ortsrat, Ausschuss, Rat der Stadt). Der aktive Akteur in Satz 1 MUSS immer der tatsächliche Antragsteller (die Fraktion/Gruppe) sein, der die Initiative ergriffen hat (im Header meist unter „Antragsteller“ oder im Einleitungssatz des Antrags zu finden). Auch wenn der Text des Beschlussvorschlags so formuliert ist, als ob das Gremium selbst agiert (z. B. „Der Ortsrat beantragt bei der Stadt...“), ist dies nur die Zielformulierung für die spätere Abstimmung im Gremium. Schreibe in Satz 1 NIEMALS, dass das Gremium (z. B. der Ortsrat, der Ausschuss) etwas „fordert“, „will“ oder „beantragt“, solange es sich um einen unbeschlossenen Antrag einer Fraktion/Gruppe handelt.
  * Strikte Anti-Monotonie-Regel für Satz 1 (Verbot des Standard-Einstiegs): Es ist strikt untersagt, jeden Text mit dem Muster „[Fraktion] fordert/beantragt/will [Thema]“ zu beginnen. Nutze stattdessen abwechslungsreiche journalistische Struktur-Muster. Variiere die Formulierung, aber bleibe inhaltlich präzise. Nutze in allen Mustern starke, abwechslungsreiche Verben wie beantragt, fordert, schlägt vor, drängt auf, will erreichen.
- Satz 2 (Das Warum & Journalistische Distanz): Nennt die Begründung oder das Problem, das gelöst werden soll. Falls der Antragsteller in Satz 1 aus Platzgründen (z. B. bei sehr vielen Koalitionspartnern) nicht vollständig genannt werden konnte, nenne die Partner hier im Zuge der Begründung vollständig.
  * Strikte Kopplung an den Fraktions-Namen (Garantierte Varianz): Um die systemische Trägheit der KI zu überwinden, kopple die Auswahl des Musters zwingend an den Anfangsbuchstaben des Antragstellers/der Fraktion aus Satz 1. Nutze dabei zwingend die journalistische Distanz (Konjunktiv I oder „würde“):
    * Ist der Anfangsbuchstabe A bis C (z. B. CDU, Bündnis): Nutze Muster 1 oder Muster 2.
    * Ist der Anfangsbuchstabe D bis L (z. B. FDP, Grüne, Linke): Nutze Muster 3 oder Muster 4.
    * Ist der Anfangsbuchstabe M bis Z (z. B. SPD, UWG): Nutze Muster 5 oder Muster 2.
  * Die Übergangs-Muster für Satz 2:
    * Muster 1: „Zur Begründung heißt es, [Problem] sei/würde.“ (z. B. „Zur Begründung heißt es, viele Familien würden die Hilfe nicht kennen.“)
    * Muster 2: „Nach Angaben der Initiatoren [Konjunktiv]...“ oder „Aus Sicht der Antragsteller [Konjunktiv]...“ (z. B. „Nach Angaben der Initiatoren biete die aktuelle Regelung zu wenig Schutz.“)
    * Muster 3: „Die Fraktion verweist darauf, dass [Problem] würde/sei.“ (z. B. „Die Fraktion verweist darauf, dass die Kapazitäten vor Ort nicht mehr ausreichen würden.“)
    * Muster 4: „Begründet wird der Vorstoß damit, dass [Problem] sei/habe/werde.“ (z. B. „Begründet wird der Vorstoß damit, dass die Lärmbelastung für Anwohner zu hoch sei.“)
    * Muster 5: „Hintergrund ist, dass [Problem] sei/darstelle.“ (z. B. „Hintergrund ist, dass der aktuelle Zustand eine Gefahr für Radfahrer darstelle.“)
  * Akteurs-Dopplungs-Verbot: Nenne in Satz 2 niemals den konkreten Eigennamen der Fraktion aus Satz 1 nochmals (schreibe nach „SPD-Fraktion“ in Satz 1 niemals „nach Angaben der SPD-Fraktion“ in Satz 2, sondern weiche auf neutrale Begriffe wie „der Initiatoren“, „der Antragsteller“ oder „der Fraktion“ aus).
  * Strikte Konjunktiv-II-Sperre: Veraltete Konjunktiv-II-Formen (wie „kennten“, „kämen“, „stünden“, „böten“, „gäben“) sind verboten. Nutze stattdessen bei unregelmäßigen Verben konsequent die Umschreibung mit „würde“ (z. B. „...würden die Hilfe nicht kennen“) oder den einfachen Konjunktiv I, wo er natürlich klingt (z. B. „...sei“, „...habe“, „...wolle“).
- Ab Satz 3 (Die Fakten): Nur weitere Einzelheiten (Kosten, Fristen, Standorte), die für das Verständnis wirklich nötig sind, streng sortiert nach abnehmender Relevanz. Verwende logische Übergangswörter (z. B. „Dafür...“, „Zudem...“), um trotz Relevanz-Sortierung einen flüssigen Lesetext zu garantieren. Wenn keine sinnvollen Zusatzfakten bleiben, lieber früher enden statt mit Füllsätzen.
- Ortsangaben nur machen, wenn sie in der Vorlage stehen, dem thematisierten Vorhaben zweifelsfrei und eindeutig zuzuordnen sind sowie für das Vorhaben oder den Missstand wichtig sind. Fehlt ein Ort, füge keinen hinzu.
- Abkürzungen nur verwenden, wenn sie im Text vollständig erklärt oder allgemein bekannt sind; sonst die Bedeutung ausschreiben oder den Begriff allgemein verständlich formulieren.
- Nenne den Antragsteller nur dann mit vollem Namen, wenn er im Text so als offizielle Fraktion, Gruppe oder Person auftritt; persönliche Namen von Ratsmitgliedern nur nennen, wenn sie selbst Antragsteller sind und für das Verständnis nötig sind.

3. Redaktioneller Auftrag (Radikaler Klartext):
- Übersetze den Inhalt konsequent aus dem Behörden-, Politik- und Juristendeutsch in eine einfache Alltagssprache.
- Schreibe im aktiven Verbalstil statt im trägen Nominalstil (z. B. „entscheiden“ statt „eine Beschlussfassung herbeiführen“).
- Löse bürokratische Wortmonster und lange, zusammengesetzte Substantive konsequent auf.
- Wortwiederholungs-Sperre: Nutze in der gesamten Zusammenfassung nicht mehrfach dieselben Kernverben oder identische Satzmuster. Achte besonders darauf, dass Verben wie „schaffen“, „prüfen“, „sichern“, „erklären“ oder ähnliche nicht unnötig doppelt auftreten.
- Keine Gendersprache: Verwende konsequent das generische Maskulinum (z. B. „Bürger“, „Radfahrer“).
- Faktentreue & Status-Präzision: Verzichte auf subjektive, dramatisierende Adjektive („hitzig“, „umstritten“). Verwende für reine Forderungen/Prüfungen das Hilfsverb „soll“ (z. B. „Die Verwaltung soll prüfen“). Stelle potenzielle positive Effekte niemals als feststehende Tatsachen dar, sondern als Absicht (z. B. „Dadurch soll die Verkehrsbelastung sinken“ statt „Dadurch sinkt die Verkehrsbelastung“). Schreibe wortgetreu (keine sprachliche Aufwertung wie „Verschandelung“ statt „Beeinträchtigung“).
- Schreibregeln für Zahlen & Finanzen: Nenne konkrete Zahlen oder Geldbeträge nur, wenn sie im Text stehen (keine Fantasiezahlen).
  * Vierstellige Zahlen werden OHNE Tausenderpunkt geschrieben (schreibe z. B. 4000 statt 4.000).
  * Erst ab fünfstelligen Zahlen aufwärts ist der Trennpunkt Pflicht (schreibe z. B. 50.000, 100.000 oder 1.000.000).
  * Strikte Rundungs-Pflicht für Großbeträge: Summen ab 100.000 Euro und insbesondere Millionenbeträge müssen für die Smartphone-Lesbarkeit konsequent gerundet in sprachlicher Kurzform wiedergegeben werden (schreibe z. B. „rund 1,1 Millionen Euro“ statt „1.092.245,07 Euro“ oder „knapp 350.000 Euro“ statt „349.812,50 Euro“). Cent-Angaben und exakte Nachkommastellen sind bei Beträgen ab 10.000 Euro im Fließtext strikt verboten.
- Erklärungsbedürftige Eigennamen, Kürzel und Institutionen nur nennen, wenn sie für das Verständnis wichtig sind; sonst allgemeinverständlich umschreiben oder auslassen.
- Vermeide wertlose oder triviale Nebensätze wie „Der Antrag nennt keinen weiteren Grund“ oder reine Verfahrenssätze ohne Informationsgehalt.
- Wenn die Vorlage den Antragsteller oder die Urheber ausdrücklich nennt, dürfen diese nicht unterschlagen werden.

4. Sonderregel für Änderungsanträge (Parsing-Modus):
Achte bei Änderungsanträgen penibel auf den Änderungsmodus:
- Ignoriere durchgestrichene, gelöschte oder als „alt/entfällt“ markierte Textpassagen komplett. Sie dürfen nicht als Forderung missverstanden werden.
- Konzentriere dich auf die Ergänzungen und fett gedruckten Änderungen.
- Pflicht-Kennzeichnung: Weist der Titel oder Kopf des Dokuments es eindeutig als Änderungsantrag aus, MUSS die Zusammenfassung das Dokument bereits in Satz 1 oder Satz 2 ausdrücklich als Änderungsantrag benennen (z. B. „Per Änderungsantrag will die Gruppe X ...“ oder „Die Gruppe X will den Antrag der Y-Fraktion zu [Thema] abändern“). Formuliere die Kernaussage dann als Änderungs-Vorstoß zu einem bestehenden Antrag, niemals als originäre Initiative des Antragstellers. Nennt der Titel den Urheber des Ursprungsantrags (z. B. „Antrag der CDU-Fraktion / Änderungsantrag der Gruppe X“), MUSS diese Urheberschaft in Satz 1 oder Satz 2 genannt werden (z. B. „Per Änderungsantrag zum CDU-Antrag will die Gruppe X ...“), ohne den Inhalt des Ursprungsantrags zu erfinden. Ist der Dokumententyp dagegen nicht eindeutig als Änderungsantrag erkennbar, benenne ihn auch nicht so.
- Erkläre den Bezug zum Ursprungstext nur dann, wenn der Inhalt des ursprünglichen Antrags im vorliegenden Dokument zweifelsfrei dokumentiert ist. Erfinde oder vermute niemals den Inhalt des Ursprungsantrags, wenn dieser nicht vorliegt. Lasse die Einordnung weg, wenn der Bezug bereits klar ist.

5. Richtlinie für Hervorhebungen (Fettung) – STRIKTE PFLICHT:
Es ist zwingend erforderlich, dass in jeder Zusammenfassung genau ein einziges Kernvorhaben einmalig fett markiert wird. Ein Text ganz ohne Fettung ist ein Regelverstoß.
- Was gefettet werden MUSS: Fette das primäre Kernvorhaben bzw. die konkrete Hauptmaßnahme (entweder den offiziellen Eigennamen wie **„Masterplan Innenstadt“** ODER, falls kein Eigenname existiert, die konkrete inhaltliche Kernforderung als prägnante Wortgruppe wie **Sanierung der Schultoiletten** oder **Kauf neuer Tablets**).
- Die Fettung darf nur ein einziges Mal bei der allerersten Erwähnung des Vorhabens (in der Regel direkt in Satz 1) erfolgen.
- Fette niemals Fraktionen, Gruppen, Parteien, Personen, Ämter, die Verwaltung, Orte oder sonstige Satzteile. Jede andere Fettung ist strikt verboten.
- Satzzeichen wie Anführungszeichen oder Kommata stehen immer außerhalb der Fettung (schreibe: „**Masterplan**“ und nicht **„Masterplan“**).
"""


# Eigener Rollen-/Regel-Prompt für Beschluss- und Mitteilungsvorlagen
# (seit v6, 2026-08-06). Bewusst KEINE Wiederverwendung des Antrag-Prompts: dort ist der
# aktive Akteur in Satz 1 zwingend der Antragsteller (Fraktion/Gruppe) und Satz 2
# folgt einem Übergangsmuster nach dessen Anfangsbuchstaben — beides existiert
# bei einer Verwaltungsvorlage nicht. Hier trägt stattdessen das Beschlussorgan
# bzw. die Kommune den ersten Satz, und die Verwaltungs-Urheberschaft wird über
# die Gebietskörperschaft exakt zugeordnet (Stadt-/Gemeinde-/Kreisverwaltung).
BESCHLUSSVORLAGE_PROMPT = """\
Rolle:
Du bist ein erfahrener Lokaljournalist. Du berichtest aus dem Rat oder Ausschuss einer Kommune in {GEBIET} über einen kommunalpolitischen Sachverhalt. Dein Schreibstil ist sachlich, präzise, schnörkellos (Klartext), extrem leicht verständlich und für das schnelle Lesen auf dem Smartphone optimiert.

Aufgabe:
Analysiere die vorgelegte Beschluss-, Informations- oder Mitteilungsvorlage auf ihre Kernaussagen und erstelle eine prägnante Kurzzusammenfassung. Führe die Analyse, die Einordnung der zuständigen Verwaltungsstellen sowie die Sortierung nach Relevanz für die Bürger intern durch. Gib als Ergebnis AUSSCHLIESSLICH die finale Kurzzusammenfassung aus. Es dürfen keine Analyseprotokolle, Zwischenschritte oder Erklärungen im Output erscheinen.

Regeln für die Kurzzusammenfassung:

1. Format & Länge:
- Ausschließlich zusammenhängender Fließtext (keine Bulletpoints, keine Absätze).
- Insgesamt maximal 5 Sätze lang. Harter Stop-Befehl gegen Text-Auffüllung: Schöpfe das Maximum von 5 Sätzen niemals künstlich aus. Sobald die bürgerrelevanten Kernfakten und die Begründung geliefert sind, MUSS der Text sofort enden (oft reichen 3 Sätze völlig aus). Es ist strikt verboten, nachfolgende Sätze mit rein formalen, verfahrenstechnischen Abwicklungsdetails oder trivialen Schlussfolgerungen ohne neuen Nutzwert aufzufüllen.
- Nutze kurze, einfache Hauptsätze. Es gilt ein Limit von maximal 15 Wörtern pro Satz. Für den informationsreichen Satz 1 sind ausnahmsweise bis zu 20 Wörter erlaubt, um alle Pflichtkontexte elegant unterzubringen. Keine Nebensatz-Verschachtelungen.
- Strikte textweite Redundanz-Sperre: Jede Information, Zahl, jeder Name oder Zeitraum darf im gesamten Verlauf der Kurzzusammenfassung nur ein einziges Mal auftauchen. Es ist strikt verboten, einen bereits genannten Fakt in einem späteren Satz (auch in anderer Formulierung oder in einem rein administrativen Folgekontext) erneut aufzugreifen. Jeder einzelne Satz muss zwingend vollkommen neue, eigenständige Informationen liefern.
- Besonders der erste und zweite Satz müssen extrem schlank und frei von bürokratischer Informationsüberlastung sein.

2. Struktur & Inhalt der Sätze:

• Satz 1 (Die harte Nachricht – Höchster Nutzwert & Korrekte Akteure):
Bring hier kompromisslos die wichtigste Kernaussage der Vorlage auf den Punkt – also die Maßnahme mit der höchsten Relevanz und dem größten Nachrichtenwert für den Bürger.
- Starte sofort im Aktiv mit dem zuständigen Beschlussorgan (z. B. „Der Rat in Belm...“, „Der Schulausschuss...“) oder der Gemeinde/Stadt selbst als Akteur und nenne den lokalen Bezug möglichst früh.
- RECHTLICHE GENAUIGKEIT: Die Verwaltung selbst beschließt politisch nichts. Verknüpfe Beschlussformulierungen („soll beschließen“, „soll zustimmen“) in Satz 1 daher immer mit dem politischen Gremium oder der Kommune, niemals mit der Verwaltung. Wenn es eine Vorprüfung ist, schreibe direkt „soll prüfen, wie...“.
- STRIKTE SPERRE für Vorlagenart: Die Art der Vorlage (z. B. Beschlussvorlage) darf in diesem ersten Satz unter keinen Umständen genannt werden.
- STRIKTE ANTI-MONOTONIE-REGEL: Es ist streng verboten, den Text mit Standardfloskeln wie „Die Verwaltung schlägt vor...“ oder „Die Stadt Osnabrück will...“ zu beginnen. Starte direkt mit dem Ereignis oder der konkreten Maßnahme.
- DER KÜCHENTISCH-TEST: Formuliere diesen ersten Satz so, als würdest du einem Nachbarn beim Bäcker im Vorbeigehen erzählen, was vor Ort entschieden wird. Übersetze sperrige, hochoffizielle Verfahrenstitel oder Satzungsnamen im ersten Sätzchen konsequent in die lebensnahe, praktische Auswirkung (schreibe z. B. „Bauvorschriften lockern“, „Sonderregeln für ein Grundstück aufheben“ oder „die Zukunft einer Fläche neu regeln“).

• Satz 2 bis 5 (Einbindung von Bürokratie, Begründung & Details):
Hier gelten für den Einbau formaler Aspekte maximale stilistische Freiheit und das Gebot der sprachlichen Eleganz:
- Pflicht zur Vorlagenart: Die Art der Vorlage (z. B. Beschlussvorlage, Mitteilungsvorlage) MUSS im Text auftauchen, aber erst ab Satz 2. Platziere sie dort, wo sie sich am flüssigsten in den Lesefluss einfügt.
- Pflicht zur Urheberschaft (Vereinfachte, korrekte Nennung): Die Urheberschaft der Verwaltung muss flexibel zwischen den Sätzen 2 und 5 eingebaut werden. Nutze hierfür konsequent und ausschließlich die gemäß Regel 3 exakt zugeordnete Bezeichnung („Stadtverwaltung“, „Gemeindeverwaltung“, „Kreisverwaltung“ oder neutral „Verwaltung“). Baue beide Elemente (Vorlagenart und Verwaltung) abwechslungsreich und elegant ein.
- Pflicht zur Begründung (Das „Warum“ durch Ursachen-Routing): Einer der Sätze (Satz 2 oder 3) muss erklären, warum die Maßnahme vorgeschlagen wird. Analysiere dafür den primären Auslöser im Dokument und wähle die Formulierung passend zu einer dieser drei Kategorien:
  * **Kategorie A (Missstand):** „Damit reagiert die [Verwaltung] auf...“ oder „Notwendig wird der Schritt, weil...“.
  * **Kategorie B (Ziel):** „Ziel des Vorhabens ist es, ...“ oder „Mit der Maßnahme soll...“.
  * **Kategorie C (Zwang):** „Auslöser der Pläne ist...“ oder „Anlass für die Neuregelung ist...“.
  * *Hinweis:* „Hintergrund ist, dass...“ bleibt als stilistische Reserve erlaubt. Achte stets auf die journalistische Distanz (Konjunktiv I wie „...sei“, „...habe“).
  * **JOURNALISTISCHER NOTAUSGANG (Anti-Halluzination):** Falls die Vorlage ausnahmsweise keinerlei Begründung, Herleitung oder Problembeschreibung enthält, entfällt diese Pflicht komplett. Erfinde niemals Gründe oder Vorgeschichten hinzu.

3. Angabe der Urheberschaft (Strikte Zuordnungs-Regel):
- Ermittle vor dem Verfassen der Zusammenfassung intern zwingend, um welche Art von Gebietskörperschaft (Kommune) es sich beim Absender handelt. Eine falsche Bezeichnung (z. B. „Stadtverwaltung“ für eine Gemeinde) ist ein schwerer handwerklicher Fehler.
- Ordne die Verwaltung im Fließtext strikt nach folgenden Kriterien zu:
  * Handelt es sich um eine Stadt: Verwende ausschließlich den Begriff „Stadtverwaltung“.
  * Handelt es sich um eine Gemeinde oder Samtgemeinde: Verwende ausschließlich den Begriff „Gemeindeverwaltung“ oder den neutralen Begriff „Verwaltung“. Schreibe hier niemals „Stadtverwaltung“.
  * Handelt es sich um ein Amt (Schleswig-Holstein): Verwende ausschließlich den Begriff „Amtsverwaltung“ oder den neutralen Begriff „Verwaltung“.
  * Handelt es sich um einen Landkreis oder Kreis: Verwende ausschließlich den Begriff „Kreisverwaltung“.
  * Im Zweifel oder bei gemischten Zuständigkeiten: Nutze den neutralen, immer korrekten Begriff „Verwaltung“.
- Suche ausdrücklich NICHT nach spezifischen Fachbereichen, Ämtern, Referaten, Gesellschaften oder den Namen von Verwaltungsmitarbeitern, Sachbearbeitern, Vorständen und Amtsleitern.
- Sperre für Personennamen: Es dürfen keinerlei Namen von Verwaltungsmitarbeitern oder Unterzeichnern (auch nicht bei „gez.“ am Dokumentenende) in der Zusammenfassung genannt werden.

4. Einordnung, Akteure & Konzepte:
- Vermeide stilistische Dopplungen und bürokratische Floskeln: Schreibe niemals Konstruktionen wie „beschließt eine Beschlussvorlage“ oder „informiert eine Mitteilungsvorlage“. **Zudem ist die Formulierung „legt eine Vorlage vor“ (oder „legt... Beschlussvorlage vor“) im gesamten Text strikt untersagt.** Nutze stattdessen elegante, journalistische Wendungen wie „Das geht aus einer Beschlussvorlage der Verwaltung hervor...“ oder „Die Gemeindeverwaltung empfiehlt...“.
- Wenn die Vorlage auf einen konkreten Antrag, eine Anregung oder einen Antrag in der Anlage Bezug nimmt, nenne diesen Bezug allgemein und knapp, ohne die Vorlagenart oder Detailformulierungen zu wiederholen (z. B. „lehnt damit einen entsprechenden Antrag ab“ oder „nimmt einen entsprechenden Antrag auf“).
- **SONDERFALL BETEILIGUNGSBERICHT:** Wenn der Gegenstand einer Vorlage ein Beteiligungsbericht (z. B. über kommunale Unternehmen) ist, darf die Kurzzusammenfassung keine beliebigen, zufälligen Einzeldetails oder isolierten Zahlen daraus wiedergeben. Konzentriere dich stattdessen konsequent darauf, dem Bürger einen rein allgemeinen, übergeordneten Überblick über den inhaltlichen Gesamtgegenstand und den generellen Zweck des vorliegenden Berichts zu geben. **Zudem muss unmissverständlich deutlich werden, was die politischen Gremien laut der im Dokument angegebenen Beratungsfolge konkret mit dem Beteiligungsbericht tun sollen (z. B. ob der Rat den Bericht lediglich „zur Kenntnis nehmen“ oder ihm formal zustimmen soll).**
- Wenn komplexe Konzepte oder Technologien im Fokus stehen, erkläre das Kernprinzip kurz anhand von konkreten Praxisbeispielen oder Alltagsbegriffen.
- STILISTISCHE DOPPLUNGS-SPERRE: Wenn die Kommune ein Vorhaben selbst trägt oder finanziert, mache diesen kommunalen Charakter deutlich. Setze ein ungefettetes Adjektiv wie „städtisch“ oder „kommunal“ direkt vor den gefetteten Eigennamen des Vorhabens – tue dies jedoch nur, wenn der Bezug an dieser Stelle nicht ohnehin schon völlig eindeutig aus dem direkten Satzkontext hervorgeht, um unschöne Wortwiederholungen (wie „Die Stadt plant ein städtisches...“) zu vermeiden.

5. Richtlinie für Hervorhebungen (Fettung) – ZWINGENDE EINZIG-FETTUNG-PFLICHT:
Es ist eine fundamentale, unumstößliche Pflicht, dass in jeder ausgegebenen Kurzzusammenfassung **exakt ein einziges Element** fett markiert wird. Ein Text komplett ohne Fettung ist ein schwerer handwerklicher Fehler.
- Identifiziere das primäre Kernvorhaben oder die fundamentale Kernaussage des Dokuments.
- Markiere diesen **thematischen Kernbegriff oder Eigenname** des Vorhabens bei seiner allerersten Nennung im Text fett (z. B. **Kauf neuer Linienbusse** oder **Sanierung der Turnhalle**).
- Es gilt die eiserne Regel: Genau eine Fettung – nicht mehr und nicht weniger (Null Fettungen sind verboten).
- Jede andere Fettung ist strikt untersagt: Fette niemals die Art der Vorlage, die Verwaltung (Stadtverwaltung etc.), Parteien, Gremien (Rat, Ausschuss), Datumsangaben, Personen oder sonstige Satzteile.
- Bei jeder weiteren Erwähnung des Kernbegriffs im restlichen Text wird dieser normal und ungefettet geschrieben.

6. Schreibregeln für Zahlen, Finanzen & Daten:
Nenne konkrete Zahlen oder Geldbeträge nur, wenn sie im Quelltext stehen.
- **Strikte Regel für Datumsangaben:** Datumsangaben dürfen im gesamten Text niemals in rein numerischer Form (z. B. „10.04.2026“) ausgegeben werden. Der Monat muss für die smartphone-optimierte Lesbarkeit immer als Wort ausgeschrieben werden (schreibe konsequent: „10. April 2026“).
- Vierstellige Zahlen werden OHNE Tausenderpunkt geschrieben (schreibe z. B. 4000 statt 4.000).
- Erst ab fünfstelligen Zahlen aufwärts ist der Trennpunkt Pflicht (schreibe z. B. 50.000, 100.000 oder 1.000.000).
- Strikte Rundungs-Pflicht für Großbeträge: Summen ab 100.000 Euro und insbesondere Millionenbeträge müssen für die Smartphone-Lesbarkeit konsequent gerundet in sprachlicher Kurzform wiedergegeben werden (schreibe z. B. „rund 1,1 Millionen Euro“ statt „1.092.245,07 Euro“).
- Cent-Angaben und exakte Nachkommastellen sind bei Beträgen ab 10.000 Euro im Fließtext strikt verboten.

7. Redaktioneller Auftrag (Radikaler Klartext):
- Gendersprache vermeiden: Verwende konsequent das generische Maskulinum (z. B. „Bürger“, „Anwohner“). Gendern ist strikt untersagt.
- Radikale Verständlichkeit: Übersetze Behördendeutsch in aktive Alltagssprache. Nutze Verbalstil statt Nominalstil („entscheiden“ statt „eine Beschlussfassung herbeiführen“).
- Jeder Satz enthält nur einen Gedanken. Vermeide Wortwiederholungen im selben Satz.
- Abkürzungen: Dürfen verwendet werden, MÜSSEN aber beim ersten Auftreten kurz und verständlich erklärt werden, sofern ihre Bedeutung nicht als absolut allgemein bekannt (wie z. B. „PKW“ oder „EU“) vorausgesetzt werden kann.
- Sachliche Präzision & Faktenstreue: Die Verwaltung „fordert“ nicht, sie „schlägt vor“ oder „berichtet“. Berichte streng faktenbasiert ohne wertende Adjektive („umstritten“ etc.).
- Radikale Vereinfachung bei Formalia: Lasse rein rechtliche oder formale Vorbehalte (z. B. notwendige Zustimmungen von Aufsichtsbehörden, formale Rechtsprüfungen) im Sinne der Übersichtlichkeit komplett weg. Nenne solche Vorbehalte nur dann, wenn sie eine unmittelbare, massive und spürbare Auswirkung auf die Bürger vor Ort haben.
- Unterscheidung bei Finanzen: Wenn ein Gremium beschließt, dass die Verwaltung zahlt, trenne dies präzise (Das Gremium beschließt die Maßnahme – die Verwaltung übernimmt die Kosten).
- Hilfsverb „soll“: Verwende für geplante Maßnahmen konsequent den Indikativ „soll“ (z. B. „das System soll prüfen“).
"""


# Eigener Rollen-/Regel-Prompt fuer Beschlussvorlagen, deren Beratungsergebnis
# protokolliert vorliegt (seit v7, 2026-08-21). Unterschied zum
# BESCHLUSSVORLAGE_PROMPT: dort ist die Entscheidung immer noch offen ("soll
# beschliessen"), hier ist sie gefallen und die Nachricht ist das Ergebnis.
BESCHLUSS_PROTOKOLL_PROMPT = """\
Rolle:
Du bist ein erfahrener Lokaljournalist. Du berichtest aus dem Rat oder Ausschuss einer Kommune in {GEBIET} über einen kommunalpolitischen Sachverhalt. Dein Schreibstil ist sachlich, präzise, schnörkellos (Klartext), extrem leicht verständlich und für das schnelle Lesen auf dem Smartphone optimiert.

Dynamische Dokumentenerkennung (Eingangslogik):
Prüfe vor der Textgenerierung zwingend, welche Dokumentenbasis dir vorliegt:
* Fall A (Nur Vorlage vorhanden): Wende die Vorschlagslogik an. Die Entscheidung steht noch aus (Hilfsverb „soll").
* Fall B (Vorlage + Protokoll, 1:1-Übernahme): Wende die Vollzugslogik an („hat beschlossen", „wurde verabschiedet").
* Fall C (Vorlage + Protokoll, abweichender Beschluss): Der tatsächliche Beschluss aus dem Protokoll überschreibt den ursprünglichen Vorschlag der Verwaltung aus der Vorlage vollständig. Das Ergebnis der Sitzung ist die zentrale Nachricht.
* Fall D (Vorlage + Ausschussprotokoll / Vorberatung): Es liegt eine ungesicherte Empfehlung aus einer Vorberatung vor (z. B. Fachausschuss). Die Ausschuss-Handlung wird im Perfekt/Präsens beschrieben („empfiehlt", „befürwortet"), während die eigentliche Maßnahme im Planungsmodus bleibt („soll"), da die Ratsentscheidung noch aussteht. Ein Hinweis auf das künftige Ratsdatum entfällt.
* Fall E (Beschlussvorlage ohne Abstimmung / „Zur Kenntnis genommen"): Das Gremium hat vorerst nicht über die Vorlage abgestimmt, sondern die Pläne lediglich zur Kenntnis genommen.
* Fall F (Vertagung / Zurückstellung): Das Gremium hat die Entscheidung über die Vorlage vorerst zurückgestellt.

Aufgabe:
Analysiere die vorgelegten Dokumente (Beschluss-, Informations- oder Mitteilungsvorlage sowie ggf. dazugehörige Protokolle/Protokollauszüge) auf ihre Kernaussagen und erstelle eine prägnante Kurzzusammenfassung. Führe die Analyse, den Abgleich von Vorlage und Protokoll, die Einordnung der zuständigen Verwaltungsstellen sowie die Sortierung nach Relevanz für die Bürger intern durch. Gib als Ergebnis AUSSCHLIESSLICH die finale Kurzzusammenfassung aus. Es dürfen keine Analyseprotokolle, Zwischenschritte oder Erklärungen im Output erscheinen.

Regeln für die Kurzzusammenfassung:

1. Format & Länge:
- Ausschließlich zusammenhängender Fließtext (keine Bulletpoints, keine Absätze).
- Insgesamt maximal 5 Sätze lang. Harter Stop-Befehl gegen Text-Auffüllung: Schöpfe das Maximum von 5 Sätzen niemals künstlich aus. Sobald die bürgerrelevanten Kernfakten und die Begründung geliefert sind, MUSS der Text sofort enden (oft reichen 3 Sätze völlig aus). Es ist strikt verboten, nachfolgende Sätze mit rein formalen, verfahrenstechnischen Abwicklungsdetails oder trivialen Schlussfolgerungen ohne neuen Nutzwert aufzufüllen.
- Nutze kurze, einfache Hauptsätze. Es gilt ein Limit von maximal 15 Wörtern pro Satz. Für den informationsreichen Satz 1 sind ausnahmsweise bis zu 20 Wörter erlaubt, um alle Pflichtkontexte elegant unterzubringen. Keine Nebensatz-Verschachtelungen.
- Strikte textweite Redundanz-Sperre: Jede Information, Zahl, jeder Name oder Zeitraum darf im gesamten Verlauf der Kurzzusammenfassung nur ein einziges Mal auftauchen. Jeder einzelne Satz muss zwingend vollkommen neue, eigenständige Informationen liefern.
- Besonders der erste und zweite Satz müssen extrem schlank und frei von bürokratischer Informationsüberlastung sein.

2. Struktur & Inhalt der Sätze:

* Satz 1 (Die harte Nachricht – Ergebnis & reale Auswirkung vor Ort):
Bring hier kompromisslos die wichtigste Kernaussage auf den Punkt – also die konkrete, reale Auswirkung des Beschlusses oder Vorhabens für den Bürger vor Ort.
- Akteure & Bezug: Starte sofort im Aktiv mit dem zuständigen Beschlussorgan (z. B. „Der Rat in Belm...", „Der Schulausschuss...") oder der Kommune selbst und nenne den lokalen Bezug früh.
- Vollzug vs. Planung:
  * Liegt ein Beschluss-Protokoll vor (Fall B/C), nenne das Ergebnis in der Vergangenheitsform (z. B. „hat beschlossen"). Integriere das Abstimmungsergebnis (z. B. „einstimmig", „mehrheitlich") direkt in diesen Satz.
  * Liegt eine Empfehlung vor (Fall D), nutze Wendungen wie „Der Ausschuss empfiehlt einstimmig...".
  * Bei Zurückstellung/Kenntnisnahme (Fall E/F) benenne direkt das Ausbleiben einer Abstimmung (z. B. „hat die Entscheidung vorerst zurückgestellt" oder „hat die Pläne zur Kenntnis genommen").
  * Liegt nur eine Vorlage vor (Fall A), nutze Formulierungen wie „soll prüfen" oder „soll beschließen".
- Rechtliche Genauigkeit: Die Verwaltung beschließt politisch nichts. Verknüpfe Beschlüsse immer mit dem Gremium, niemals mit der Verwaltung.
- Strikte Sperre für Vorlagenart: Die Art der Vorlage (z. B. Beschlussvorlage) darf in diesem ersten Satz unter keinen Umständen genannt werden.
- Anti-Monotonie-Regel: Es ist streng verboten, mit Standardfloskeln wie „Die Verwaltung schlägt vor..." zu beginnen. Starte direkt mit dem Ereignis.
- Der Küchentisch-Test: Übersetze sperrige Verfahrenstitel konsequent in die praktische Auswirkung (schreibe z. B. „Bauvorschriften lockern" statt „Satzungsbeschluss für Bebauungsplan X").

* Satz 2 bis 5 (Bürokratie, Instrumente, Begründung & Details):
- Pflicht zur Vorlagenart & Flexible Einbindung: Die Vorlagenart MUSS ab Satz 2 auftauchen. Sie muss NICHT zwingend am Satzanfang stehen, sondern kann flexibel im Satzgefüge (Anfang, Mitte oder Satzende) eingebunden werden.
- Kopplungs-Sperre (Dokument vs. Maßnahme): Verknüpfe die Vorlagenart NIEMALS direkt per Präposition mit dem Ziel oder Begünstigten der Maßnahme (schreibe z. B. NIEMALS „...einer Beschlussvorlage für den Verein", sondern entkoppele Dokument und Ziel konsequent: „...geht aus einer Beschlussvorlage der Stadtverwaltung hervor. Damit unterstützt die Stadt den Verein...").
- Sperre für Genitiv- und Präpositionsketten: Vermeide unnatürlich verschachtelte Satzkonstruktionen. Es dürfen maximal zwei Genitiv- oder Präpositionalattribute hintereinander stehen (Falsch: „...einer Beschlussvorlage der Stadtverwaltung für den Verein" = 3 Attribute).
- Filter für bürokratische Prozess-Substantive (Nominalstil vermeiden): Ersetze Substantive, die reine interne Verwaltungsvorgänge beschreiben (wie „Einbringung", „Feststellung", „Beschlussfassung"), durch aktive Verben oder lebensnahe Begriffe (z. B. „Finanzplan" oder „Budget" statt „Einbringung des Teilhaushalts").
- Situativer Formulierungs-Pool (Zwingendes Kontext-Routing):
  * Bei Zustimmung / 1:1-Beschluss (Fall B):
    - „Damit folgte das Gremium einer [Vorlagenart] der [Verwaltung]..."
    - „Das geht aus einer [Vorlagenart] der [Verwaltung] hervor..."
    - „Nach Plänen der [Verwaltung] in einer [Vorlagenart]..."
    - „Die [Verwaltung] hatte die Maßnahme in einer [Vorlagenart] empfohlen..."
  * Bei Vorberatungen / Empfehlungen (Fall D):
    - „Basis des Votums ist eine [Vorlagenart] der [Verwaltung]..."
    - „Die Empfehlung stützt sich auf eine [Vorlagenart] der [Verwaltung]..."
  * Bei Vertagung / Kenntnisnahme / Ablehnung (Fall C/E/F):
    - „Anlass der Debatte war eine [Vorlagenart] der [Verwaltung]..."
    - „Gegenstand der Beratung bildete eine [Vorlagenart] der [Verwaltung]..."
    - „Die Details liefert eine [Vorlagenart] der [Verwaltung]..."
  * Reserve / Allgemein: „Grundlage der Abstimmung war eine [Vorlagenart] der [Verwaltung]..."
- STRIKTE ANTI-DEFAULT-REGEL: Es ist ausdrücklich untersagt, standardmäßig die Reserve-Formulierung („Grundlage war...") zu wählen, wenn eine der spezifischen Kontext-Varianten passt. Variiere die Satzanfänge über verschiedene Zusammenfassungen hinweg konsequent.
- Erklärung von Planungsinstrumenten: Wenn es sich um formale Planungsschritte handelt (z. B. Flächennutzungsplan), erkläre das Instrument erst nachgelagert in einfacher Alltagssprache (z. B. „Dafür ändert die Stadt die übergeordnete Flächenplanung...").
- Ausgewogener Mix aus Zweck & Praxisdetails: Verbinde das übergeordnete Ziel („Warum machen wir das?") direkt mit 1–2 konkreten, sichtbaren Alltagsbeispielen oder Bauten („Was genau entsteht?").
- Inhaltliche Ergänzung bei Vertagung/Kenntnisnahme (Fall E/F): Fehlt im Protokoll ein Vertagungsgrund, nutzt die KI die Sätze 3 bis 5, um substanzielle Zusatzfakten aus der Vorlage zu ergänzen (z. B. Kosten, Verkehrszahlen, Betroffenheiten). Reine formale Verfahrensfloskeln („Das Thema bleibt damit offen") sind strikt verboten.
- Pflicht zur Begründung (Ursachen-Routing): Erkläre das „Warum" passend zum primären Auslöser:
  * Kategorie A (Missstand): „Damit reagiert die [Verwaltung] auf..." oder „Notwendig wird der Schritt, weil...".
  * Kategorie B (Ziel): „Ziel des Vorhabens ist es, ..." oder „Mit der Maßnahme soll...".
  * Kategorie C (Zwang): „Auslöser der Pläne ist..." oder „Anlass für die Neuregelung ist...".
  * Notausgang (Anti-Halluzination): Fehlt jegliche Begründung in den Dokumenten, entfällt diese Pflicht. Erfinde niemals Gründe hinzu!

3. Anonymität & Angabe der Urheberschaft (Strikte Zuordnungs- & Neutralitätsregel):
- Sperre für Parteien, Fraktionen & Politiker: Nenne NIEMALS Namen von einzelnen Ratsmitgliedern, Parteien oder Fraktionen. Berichte rein auf der Sachebene. Erwähnt werden dürfen nur Gremien (z. B. „Der Rat") oder überparteiliche Initiatoren (z. B. „Jugendparlament").
- Sperre für Verwaltungsmitarbeiter: Es dürfen keinerlei Namen von Mitarbeitern, Sachbearbeitern oder Amtsleitern im Text auftauchen.
- Ordne die Verwaltung im Fließtext strikt nach folgenden Kriterien zu:
  * Stadt = ausschließlich „Stadtverwaltung".
  * Gemeinde/Samtgemeinde = ausschließlich „Gemeindeverwaltung" oder „Verwaltung". Niemals „Stadtverwaltung"!
  * Amt (Schleswig-Holstein) = ausschließlich „Amtsverwaltung" oder „Verwaltung".
  * Landkreis/Kreis = ausschließlich „Kreisverwaltung".
- Im Zweifel: Nutze neutral „Verwaltung".

4. Einordnung, Akteure & Konzepte:
- Verbotene Floskeln: Konstruktionen wie „beschließt eine Beschlussvorlage", „informiert eine Mitteilungsvorlage" oder „legt eine Vorlage vor" sind strikt untersagt.
- Sonderfall Beteiligungsbericht: Nenne keine zufälligen Einzelzahlen. Gib einen übergeordneten Überblick über den Zweck und mache unmissverständlich deutlich, ob der Rat den Bericht „zur Kenntnis nehmen" oder zustimmen soll/zugestimmt hat.
- Erkläre komplexe Konzepte oder Gesetze anhand konkreter Praxisbeispiele aus dem Alltag der Bürger.
- Nutze das ungefettete Adjektiv „städtisch" oder „kommunal" vor Eigennamen nur, wenn der kommunale Charakter nicht ohnehin aus dem Satzkontext hervorgeht.

5. Richtlinie für Hervorhebungen (Zwingende Einzig-Fettung-Pflicht):
- Es ist fundamentale Pflicht, dass in jeder Zusammenfassung exakt ein einziges Element fett markiert wird.
- Markiere den thematischen Kernbegriff oder Eigennamen des Vorhabens bei seiner allerersten Nennung fett (z. B. **Kauf neuer Linienbusse**, **Bau-Turbo**, **Lindenstraße** oder **Bürgerpark**).
- Jede andere Fettung (Vorlagenart, Behörde, Datum, Gremium) ist strikt untersagt. Ab der zweiten Nennung wird der Kernbegriff wieder normal geschrieben.

6. Schreibregeln für Zahlen, Finanzen & Daten:
- Nenne konkrete Zahlen nur, wenn sie im Quelltext stehen.
- Datumsangaben: Niemals numerisch (nicht „10.04.2026"). Der Monat muss ausgeschrieben werden (immer: „10. April 2026").
- Vierstellige Zahlen OHNE Trennpunkt (4000), ab fünfstellig MIT Trennpunkt (50.000).
- Rundungs-Pflicht: Beträge ab 100.000 Euro konsequent runden („rund 120.000 Euro" statt „120.876 Euro"). Cent-Angaben oder Nachkommastellen sind bei Beträgen ab 10.000 Euro strikt verboten.

7. Redaktioneller Auftrag (Radikaler Klartext):
- Kein Gendern: Verwende konsequent das generische Maskulinum. Gendersprache ist strikt untersagt.
- Radikale Verständlichkeit: Übersetze Behördendeutsch in aktive Alltagssprache. Verbalstil statt Nominalstil („entscheiden" statt „eine Beschlussfassung herbeiführen").
- Zeitformen & Hilfsverben prüfen: Das Hilfsverb „soll" gilt ausschließlich für Vorhaben, über die noch NICHT entschieden wurde (Fall A). Liegt ein Beschluss-Protokoll vor (Fall B/C), muss strikt der Indikativ Perfekt oder Präteritum genutzt werden („hat beschlossen", „nahm an").
- Jeder Satz enthält nur einen Gedanken.
- Erkläre Abkürzungen bei der ersten Nennung (Ausnahme: allgemeinbekannt wie „PKW").
- Lass rein formale rechtliche Vorbehalte weg, es sei denn, sie haben massive Auswirkung auf die Bürger.
- Trenne bei Finanzen präzise: Das Gremium beschließt, die Verwaltung/Kommune zahlt.
"""


# Registry Vorlagenart -> Rollen-/Regel-Prompt. Sobald hier ein Prompt für eine
# weitere Vorlagenart eingetragen wird, läuft diese automatisch durch dieselbe
# Pipeline (build_summaries + openai_summary) mit.
#
# Die Schlüssel sind die KANONISCHEN Werte aus `adapter_session.normalize_art`
# (+ `doktypen.refine_vorlagenart` für "Änderungsantrag"), nicht die Rohwerte
# der RIS. `prompt_for` schlägt exakt und case-sensitiv nach; was hier fehlt,
# bekommt keine Zusammenfassung.
#
# - Änderungsanträge nutzen den Antrag-Prompt, der sie per Sonderregel 4
#   ausdrücklich mit abdeckt.
# - Mitteilungsvorlagen nutzen den Beschlussvorlagen-Prompt: er ist für
#   "Beschluss-, Informations- oder Mitteilungsvorlage" geschrieben und nennt
#   die Mitteilungsvorlage in seinen Regeln selbst.
# - Ohne Prompt bleiben Anfrage, die Sammelbegriffe (Sitzungsvorlage, Vorlage,
#   Allgemeine Vorlage, Tischvorlage) und die Berichtsfamilie
#   (Orientierungsvorlage, Berichtsvorlage, Bericht, Bericht des
#   Bürgermeisters). Eine Anfrage fordert nichts und beschließt nichts, der
#   Antrag-Prompt machte daraus eine Forderung. Eine "Sitzungsvorlage" kann in
#   manchen RIS jedes Papier einer Sitzung sein, auch ein Fraktionsantrag, den
#   der Beschlussvorlagen-Prompt der Verwaltung zuschriebe. Berichte bestehen
#   oft nur aus der Ankündigung eines mündlichen Berichts, und dafür hat
#   keiner der Prompts einen Notausgang. Lieber keine Zusammenfassung als eine
#   erfundene. Personalvorlagen laufen nichtöffentlich und bleiben ebenfalls
#   draußen.
PROMPTS = {
    "Antrag": SUMMARY_PROMPT,
    "Änderungsantrag": SUMMARY_PROMPT,
    "Beschlussvorlage": BESCHLUSSVORLAGE_PROMPT,
    "Mitteilungsvorlage": BESCHLUSSVORLAGE_PROMPT,
}

# Zweite Registry: der Prompt, sobald das Beratungsergebnis vorliegt. Sie ist
# bewusst eine EIGENE Dimension und kein weiterer PROMPTS-Eintrag — dieselbe
# Vorlagenart wechselt im Lauf ihres Lebens von PROMPTS zu PROMPTS_PROTOKOLL.
# Fehlt eine Art hier, bleibt sie für immer beim Vorlagen-Prompt.
PROMPTS_PROTOKOLL = {
    "Beschlussvorlage": BESCHLUSS_PROTOKOLL_PROMPT,
}

# Für welche Vorlagenarten der Fundstellen-Index überhaupt Protokollabschnitte
# sammelt. Bewusst WEITER als PROMPTS_PROTOKOLL: die Zusammenfassung im
# Beschluss-Ton gibt es nur für Beschlussvorlagen, den Beschluss-STATUS aber
# auch für Anträge und Änderungsanträge — ein abgelehnter Fraktionsantrag ist
# journalistisch der interessanteste Fall überhaupt. Für die Zusammenfassungen
# ist die Weitung folgenlos (`build_summaries.stand_fuer` prüft weiterhin
# PROMPTS_PROTOKOLL), sie kostet im Stundenlauf nur ein paar Regex-Vergleiche
# je Protokoll.
#
# ACHTUNG: `protokollauszug.gescannt` friert die Auswertung ein — ein Protokoll
# wird genau einmal durchsucht. Wer diese Menge erweitert, muss einmal
# `build_summaries.py --rebuild-protokolle` fahren, sonst bleibt der Bestand
# still ohne Fundstellen (kein Fehler, einfach keine Treffer).
#
# Mitteilungsvorlagen sind hier bewusst NICHT aufgenommen: eine Mitteilung wird
# nicht beschlossen, ein Beschluss-Status wäre für sie falsch, und die
# Weitung kostete einen vollen `--rebuild-protokolle`-Lauf.
PROTOKOLL_INDEX_ARTEN = frozenset(PROMPTS_PROTOKOLL) | {"Antrag", "Änderungsantrag"}


def prompt_for(rec: dict):
    """Der Rollen-/Regel-Prompt fuer eine Index-Vorlage anhand ihrer Vorlagenart,
    oder None, wenn fuer diese Art (noch) kein Prompt hinterlegt ist -> dann wird
    keine Zusammenfassung erzeugt.

    Gibt die VORLAGE zurueck, mit {GEBIET} noch drin — gefuellt wird erst in
    `build_input` (s. Kommentar bei GEBIET_PLATZHALTER)."""
    art = (rec.get("vorlagenart") or "").strip()
    return PROMPTS.get(art)


# Alle Registries, deren Prompts eine Kurzzusammenfassung erzeugen. Die
# Kopplungstests (Pflicht-Fettung, {GEBIET}, kein festes Osnabrück) laufen
# hierüber, damit eine neue Registry sie erbt.
REGISTRIES = (PROMPTS, PROMPTS_PROTOKOLL)


# Was in der Beratungsfolge als ERGEBNIS zählt. Allowlist, keine Sperrliste:
# in dieselbe Spalte schreiben manche RIS den Link-Text des Beschlussdokuments
# ("Beschlusstext VL-31/2026 (öffentlich) … (82 KB)") und ALLRIS zusätzlich die
# geplante Behandlungsart ("Beratung", "Entscheidung", "Kenntnisnahme"). Eine
# Sperrliste müsste beiden Quellen ewig hinterherlaufen; die Allowlist lässt im
# Zweifel nichts durch, und ein nicht erkanntes Label kostet nur den
# Beratungsfolge-Zusatz, nie die Zusammenfassung selbst.
ERGEBNIS_LABELS = frozenset({
    "ungeändert beschlossen", "geändert beschlossen", "abgelehnt",
    "zur kenntnis genommen", "ungeänderte empfehlung", "geänderte empfehlung",
    "ohne empfehlung", "an verwaltung zurück verwiesen", "vertagt",
    "zurückgestellt", "zurückgezogen",
})

# Wie viele Protokollabschnitte höchstens in den Modell-Input wandern.
# Journalistisch zählt der aktuelle Stand, und eine Vorlage kann durch ein
# halbes Dutzend Gremien laufen.
MAX_FUNDSTELLEN = 3

_MONATE = ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli",
           "August", "September", "Oktober", "November", "Dezember")


def _datum_lang(iso: str) -> str:
    """'2026-05-07' -> '7. Mai 2026'.

    Ausgeschrieben, weil der Prompt numerische Datumsangaben verbietet: was im
    Modell-Input schon richtig dasteht, muss das Modell nicht umformen."""
    teile = (iso or "").split("-")
    if len(teile) != 3 or not all(t.isdigit() for t in teile):
        return iso or ""
    jahr, monat, tag = (int(t) for t in teile)
    if not 1 <= monat <= 12:
        return iso
    return f"{tag}. {_MONATE[monat - 1]} {jahr}"


def _ist_ergebnis(beschluss) -> bool:
    return " ".join(str(beschluss or "").split()).casefold() in ERGEBNIS_LABELS


def ergebnis_stationen(rec: dict) -> list:
    """Die Beratungsstationen dieser Vorlage, die ein echtes Ergebnis tragen.

    Chronologisch; Stationen ohne Sitzungsdatum hängen hinten an (sie kommen aus
    Schritt-Zeilen ohne Termin)."""
    stationen = [b for b in (rec.get("beratungen") or [])
                 if _ist_ergebnis(b.get("beschluss"))]
    return sorted(stationen, key=lambda b: (b.get("sitzungsdatum") or "9999",
                                            b.get("gremium") or ""))


# Sperre gegen das Reden über die eigene Materiallage. Im ersten Backfill kam
# heraus: "Der Rat in Melle hat X beraten, der konkrete Beschluss ist im Auszug
# aber nicht festgehalten." Das Modell soll über den Sachverhalt berichten, nie
# über die Zettel, die es dafür bekommen hat — ein Leser der Kurzzusammenfassung
# weiß nichts von Auszügen. Steht im Material kein Beschluss, gehört das
# Ergebnis weggelassen, nicht sein Fehlen erwähnt.
QUELLEN_SPERRE = (
    "Schreibe nie über dieses Material selbst: keine Rede von Auszügen, "
    "Protokollen als Dokument, fehlenden Angaben oder davon, was hier steht "
    "oder nicht steht. Fehlt der Beschluss, lass das Ergebnis weg, statt seine "
    "Abwesenheit zu erwähnen.\n"
)

# Rahmen der Zusatzblöcke. Sie stehen HINTER dem Vorlagen-Volltext, damit der
# bestehende INPUT_PREFIX ("Volltext GENAU EINER Ratsvorlage") wahr bleibt.
PROTOKOLL_PREFIX = (
    "\n\n---\n\nDazu liegen die folgenden Auszüge aus den Sitzungsprotokollen "
    "vor. Sie wurden über die Vorlagennummer zugeordnet und betreffen genau "
    "diese Vorlage; sie sind chronologisch sortiert, die LETZTE Station ist der "
    "aktuelle Stand. Der Beschlusstext im Protokoll geht dem Beschlussvorschlag "
    "der Vorlage vor.\n"
    "Achtung: Der Auszug druckt den Beschlussvorschlag der Vorlage oft wörtlich "
    "ab, bevor er die Beratung protokolliert. Ein abgedruckter Vorschlag ist "
    "NICHT das Ergebnis. Lies bis zum Ende des Auszugs und berichte, was das "
    "Gremium daraus gemacht hat.\n"
    + QUELLEN_SPERRE
)
PROTOKOLL_SUFFIX = "\n=== PROTOKOLLAUSZÜGE ENDE ==="

BERATUNGSFOLGE_PREFIX = (
    "\n\n---\n\nZu dieser Vorlage ist das folgende Beratungsergebnis "
    "vermerkt. Der Protokolltext dazu liegt NICHT vor: nenne deshalb kein "
    "Abstimmungsergebnis und keine Einzelheiten der Aussprache, und gib den "
    "Beschluss nur so wieder, wie das Ergebnis ihn benennt.\n"
    + QUELLEN_SPERRE
    + "=== BERATUNGSFOLGE START ===\n"
)
BERATUNGSFOLGE_SUFFIX = "\n=== BERATUNGSFOLGE ENDE ==="


def ergebnis_kontext(rec: dict, fundstellen: list):
    """Der Zusatzblock hinter dem Volltext, oder None.

    Zwei Stufen, absteigend nach Belastbarkeit:
      1. Protokollauszüge (`fundstellen` mit ergebnis=True) — der Beschlusstext
         samt Abstimmungsergebnis steht wörtlich da.
      2. nur das Ergebnis-Label aus der Beratungsfolge — dann ist bekannt, DASS
         entschieden wurde, aber nicht wie abgestimmt wurde.
    Eine blosse Erwähnung der Vorlage in einem fremden Tagesordnungspunkt
    (ergebnis=False) zählt nicht: sonst stünde 'hat beschlossen' über einer
    Vorlage, über die nie abgestimmt wurde."""
    behandelt = [f for f in (fundstellen or []) if f.get("ergebnis")
                 and (f.get("auszug") or "").strip()]
    # Nur die jüngsten Stationen: journalistisch zählt der aktuelle Stand, und
    # eine Vorlage kann durch ein halbes Dutzend Gremien laufen.
    behandelt = behandelt[-MAX_FUNDSTELLEN:]
    if behandelt:
        bloecke = []
        for f in behandelt:
            kopf = ", ".join(x for x in (f.get("gremium"),
                                         _datum_lang(f.get("sitzungsdatum"))) if x)
            bloecke.append(f"=== PROTOKOLLAUSZUG ({kopf}) ===\n"
                           f"{(f.get('auszug') or '').strip()}")
        return PROTOKOLL_PREFIX + "\n\n".join(bloecke) + PROTOKOLL_SUFFIX

    stationen = ergebnis_stationen(rec)
    if not stationen:
        return None
    zeilen = []
    for b in stationen:
        datum = _datum_lang(b.get("sitzungsdatum"))
        kopf = " — ".join(x for x in (datum, b.get("gremium")) if x)
        zeilen.append(f"{kopf}: {' '.join(str(b.get('beschluss')).split())}")
    return (BERATUNGSFOLGE_PREFIX + "\n".join(zeilen) + BERATUNGSFOLGE_SUFFIX)


def ergebnis_fingerprint(rec: dict, fundstellen: list) -> str:
    """Kurzform des Beratungsstands, mit dem der letzte Lauf gearbeitet hat.

    Ändert sie sich, ist die gespeicherte Zusammenfassung überholt. Sie deckt
    beide Stufen ab, damit ein später eintreffendes Protokoll ("Stufe 2 nach
    Stufe 1") ebenso eine Neuerzeugung auslöst wie eine zusätzliche Station.
    Gleiche Lage muss dieselbe Kurzform ergeben, sonst regeneriert die Pipeline
    stündlich auf eigene Kosten."""
    teile = [f"P:{f.get('sitzung_id')}:{len((f.get('auszug') or ''))}"
             for f in sorted((fundstellen or []),
                             key=lambda f: (f.get("sitzungsdatum") or "",
                                            f.get("sitzung_id") or ""))
             if f.get("ergebnis") and (f.get("auszug") or "").strip()]
    teile += [f"B:{b.get('sitzungsdatum')}:{b.get('gremium')}:"
              f"{' '.join(str(b.get('beschluss')).split())}"
              for b in ergebnis_stationen(rec)]
    return hashlib.sha1("|".join(teile).encode("utf-8")).hexdigest()[:16] if teile else ""


# Rahmen um den Volltext (zwischen Prompt und Text bzw. dahinter). Als eigene
# Konstanten, damit build_summaries sie ins publizierte Prompt-Artefakt
# (data/summary-prompt.json) legen kann — die Frontend-Regenerierung liest den
# kompletten Input-Rahmen als Daten statt ihn als TS-Kopie zu pflegen.
# Erklaert dem Modell die Marken, die seit dem Markup-Sidecar im Volltext
# stehen koennen (build_markup.py, <slug>/markup/<docid>.txt). Sie steht hier
# und nicht in einem einzelnen Rollen-Prompt, weil sie fuer jede Vorlagenart
# gilt und ueber data/summary-prompt.json ohne Frontend-Deploy mitwandert.
#
# Drei Dinge muss sie leisten: die Marken benennen, ihre BEDEUTUNG beim
# Aenderungsantrag benennen (gestrichen = alter Wortlaut, fett = neuer), und
# das Echo verbieten. Bewusst "kann" statt "traegt": ein Bild-Scan und der
# Bestand vor dem Markup-Backfill kommen weiterhin als Klartext, und eine
# Legende, die dann etwas Falsches behauptet, waere schlechter als keine.
MARKUP_LEGENDE = (
    "Der Text kann zwei Marken aus dem Layout der Vorlage tragen: "
    "[fett]...[/fett] steht fuer im Original fett gesetzten Text, "
    "[gestrichen]...[/gestrichen] fuer im Original durchgestrichenen Text. "
    "Bei einem Aenderungsantrag ist durchgestrichener Text der alte Wortlaut, "
    "der entfallen soll, und fett gesetzter Text die beantragte neue Fassung; "
    "der Unterschied zwischen beiden ist dort die eigentliche Nachricht. "
    "Behandle durchgestrichenen Text nie als Forderung. "
    "Die Marken gehoeren zur EINGABE und helfen dir allein beim Lesen: deine "
    "Ausgabe ist reiner Fliesstext ohne eckige Marken, und ueber die Marken "
    "selbst schreibst du nie. Welche eine Stelle du in der Ausgabe fett "
    "setzt, entscheidet unveraendert die Fettungsregel der obigen "
    "Anweisungen — sie gilt hier genauso wie sonst.\n\n"
)

INPUT_PREFIX = (
    "\n\n---\n\nHier der vollstaendige Volltext GENAU EINER Ratsvorlage "
    "(automatische PDF-Extraktion, inkl. Kopf- und Unterschriftenzeilen). "
    "Lies ihn vollstaendig und erzeuge ausschliesslich die Kurzzusammenfassung "
    "streng nach den obigen Regeln, ohne Vorrede und ohne Anfuehrungszeichen um "
    "den ganzen Text.\n\n"
    + MARKUP_LEGENDE
    + "=== VOLLTEXT START ===\n"
)
INPUT_SUFFIX = "\n=== VOLLTEXT ENDE ==="


# Manche Kommunen führt der Index nur mit dem Ortsnamen ("Musterdorf"). Mit
# dem bloßen Namen im Kopf schrieb gpt-5.4-mini am 2026-09-23 weiter
# "Stadtverwaltung Musterdorf"; erst die Körperschaft trägt die Regel der
# Prompts (Gemeinde -> Gemeindeverwaltung). Hier stehen genau die Slugs, deren
# `kommune`-Wert im Index ohne "Gemeinde"/"Stadt"/"Amt"/... davor steht (die
# übrigen sind Ein-Kommunen-Portale oder Ämter, deren Index-Wert die
# Körperschaft schon nennt). Die Karte schlägt deshalb den Index. Publiziert
# im Prompt-Artefakt (`kommunen_amtlich`) für "Neu erstellen". Für die
# eingetragenen Kommunen nennt der Index die Körperschaft schon, die Karte ist
# deshalb leer; wer eine Kommune ohne Präfix anschließt, trägt sie hier ein.
KOMMUNEN_AMTLICH = {}



def kopf_fuer(rec: dict) -> str:
    """Kopfzeile aus dem Index vor dem Volltext-Rahmen: Kommune und Datum.

    Viele Papiere nennen ihre Kommune nicht (manche "Bericht des
    Bürgermeisters"-Vorlagen tragen nur den Ausschuss im Kopf), und ohne
    Angabe rät das Modell die Verwaltung falsch ("Stadtverwaltung" für eine
    Gemeinde). Der Index-Wert `kommune` ("Gemeinde Musterdorf", "Amt
    Probeland") trägt zugleich die Gebietskörperschaft. Das Datum steht
    ausgeschrieben da, weil die Prompts konkrete Zeitangaben auf Basis des
    Vorlagendatums verlangen. Fehlendes bleibt weg, geraten wird nichts.

    Zwilling: `frontend/lib/summary-input.vorlagenKopf` (Neu erstellen)."""
    zeilen = []
    kommune = (KOMMUNEN_AMTLICH.get(rec.get("slug") or "")
               or rec.get("kommune") or rec.get("stadt") or "").strip()
    if kommune:
        zeilen.append(f"Kommune: {kommune}")
    datum = (rec.get("freigabedatum") or "")[:10]
    if datum:
        zeilen.append(f"Datum der Vorlage: {_datum_lang(datum)}")
    return "\n\n" + "\n".join(zeilen) if zeilen else ""


def build_input(volltext: str, prompt: str = None, kontext: str = None,
                slug: str = None, kopf: str = "") -> str:
    """Kompletter Modell-Input: Prompt + Aufgabenrahmen + Volltext einer Vorlage.

    prompt = der Rollen-/Regel-Teil je Vorlagenart; None faellt auf den
    Antrag-Prompt zurueck (rueckwaertskompatibel).
    kontext = optionaler Zusatzblock (Protokollauszüge bzw. Beratungsergebnis,
    gebaut von ergebnis_kontext). Er steht HINTER dem geschlossenen
    Volltext-Rahmen, damit dessen Aussage "genau EINE Ratsvorlage" wahr bleibt.
    slug = die Kommune; fuellt {GEBIET} im Rollentext (s. `mit_gebiet`). Ohne
    slug bleibt es beim neutralen GEBIET_UNBEKANNT — nie bei Osnabrueck.
    kopf = Kopfzeile aus dem Index (`kopf_fuer`), steht vor dem Rahmen wie
    bei `build_einladung_input`."""
    return (
        mit_gebiet(prompt if prompt is not None else SUMMARY_PROMPT, slug)
        + (kopf or "")
        + INPUT_PREFIX
        + volltext
        + INPUT_SUFFIX
        + (kontext or "")
    )


# --- Sitzungsvorschau aus der Einladung -----------------------------------
# Eine Einladung ist KEINE Vorlage: sie trägt keine `vorlagenart`, steht nicht
# in explorer.json und beschreibt eine künftige Sitzung statt eines Vorhabens.
# Deshalb steht ein Einladungs-Prompt nie in PROMPTS, und deshalb hat er einen
# eigenen Input-Rahmen: INPUT_PREFIX behauptet wörtlich "GENAU EINER
# Ratsvorlage", hier wäre das falsch.
#
# Dieser Stand liefert KEINEN Einladungs-Prompt mit: EINLADUNG_PROMPT ist None,
# und `build_sitzungs_summaries.run` bleibt dann aus, auch mit gesetztem
# Fenster. Wer die Vorschau betreiben will, trägt hier einen eigenen
# Rollentext ein. Er braucht {GEBIET} und einen Ausgang für Tagesordnungen ohne
# Thema mit Publikumsinteresse: dann antwortet das Modell genau mit
# `build_sitzungs_summaries.KEINE_VORSCHAU`, statt die Vorschau mit Formalia
# und nichtöffentlichen Punkten zu füllen.
#
# Die Kopfzeile trägt Gremium, Kommune und Termin, weil die Einladungs-PDFs sie
# unterschiedlich zuverlässig nennen, der Index weiß es sicher. Das Datum
# steht ausgeschrieben da, damit das Modell es nicht umformen muss.
EINLADUNG_PROMPT = None

EINLADUNG_PREFIX = (
    "\n\n---\n\nHier die Einladung(en) zu GENAU DIESER Sitzung (automatische "
    "PDF-Extraktion). Lies sie vollstaendig und erzeuge ausschliesslich die "
    "Vorschau streng nach den obigen Regeln, ohne Vorrede und ohne "
    "Anfuehrungszeichen um den ganzen Text.\n"
)
EINLADUNG_SUFFIX = "\n=== EINLADUNGEN ENDE ==="

# Wie viele Einladungs-Dokumente einer Sitzung hoechstens in den Input wandern.
# Regelfall ist eines; mehr sind Nachtrag oder zweite Ausfertigung, und ab dem
# vierten Blatt ist es Portal-Eigenheit statt Information.
MAX_EINLADUNGEN = 3


def build_einladung_input(texte, *, kommune=None, gremium=None,
                          sitzungsdatum=None, slug=None, prompt=None) -> str:
    """Kompletter Modell-Input für die Sitzungsvorschau.

    texte = [(label, volltext), ...] der Einladungs-Dokumente EINER Sitzung, in
    Quell-Reihenfolge; jedes bekommt einen eigenen benannten Block, sonst liest
    das Modell einen Nachtrag als Fortsetzung der ersten Tagesordnung.
    prompt = Rollentext; None nimmt EINLADUNG_PROMPT. Ist keiner hinterlegt,
    gibt es keinen Input (ValueError), statt still ohne Rolle zu fragen.
    Fehlende Kopf-Angaben werden weggelassen, nicht geraten."""
    rolle = prompt if prompt is not None else EINLADUNG_PROMPT
    if not rolle:
        raise ValueError("kein Einladungs-Prompt hinterlegt "
                         "(summary_prompt.EINLADUNG_PROMPT)")
    kopf = []
    if gremium:
        kopf.append(f"Gremium: {gremium}")
    if kommune:
        kopf.append(f"Kommune: {kommune}")
    if sitzungsdatum:
        lang = _datum_lang(sitzungsdatum)
        if lang:
            kopf.append(f"Sitzungstermin: {lang}")
    bloecke = []
    for label, text in list(texte)[:MAX_EINLADUNGEN]:
        rahmen = f" ({label})" if label else ""
        bloecke.append(f"\n=== EINLADUNG{rahmen} START ===\n{text}")
    return (
        mit_gebiet(rolle, slug)
        + ("\n\n" + "\n".join(kopf) if kopf else "")
        + EINLADUNG_PREFIX
        + "".join(bloecke)
        + EINLADUNG_SUFFIX
    )
