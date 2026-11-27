// Die EINE Regel, unter welcher Art eine Vorlage im Explorer ANGEZEIGT wird.
//
// Die RIS benennen ihre Vorlagenarten jede für sich, und derselbe Name heißt
// nicht überall dasselbe: „Sitzungsvorlage" ist in Papenburg eine
// Beschlussvorlage, in Wangerland die einzige Art überhaupt, unter der
// Beschlüsse, Berichte und Fraktionsanträge gemeinsam laufen. Die
// Zuordnung gilt deshalb je (Kommune, RIS-Name), nie je Name allein.
//
// Belegt am 2026-09-25 über den Volltext ALLER Vorlagen außerhalb der
// Kernarten (Frage: trägt die Vorlage einen Beschlussvorschlag oder dient sie
// nur zur Kenntnis?). Eine neue Kommune mit eigenem Namen läuft ungemappt unter
// ihrem RIS-Namen weiter — geraten wird nichts; eintragen gehört zum Einbau
// (docs/kommune-einbauen.md).
//
// Bewusst nur Anzeige: `vorlagenart` im Index bleibt der RIS-Wert. Die Karte
// zeigt ihn weiter als Etikett (`dokumentLabel`), und die Prompt-Auswahl der
// Kurzzusammenfassungen und der Beschluss-Status hängen am RIS-Wert.
//
// Leser: die Vorlagenart-Pillen und Facetten-Zahlen im Explorer, die Gruppen
// der Trefferliste (lib/treffer-gruppen.ts, auch im Personen-Dossier) und die
// Farbe des Art-Etiketts auf der Karte.

export const BESCHLUSS = "Beschlussvorlage";
export const MITTEILUNG = "Mitteilung / Bericht";
export const UNGETRENNT = "Vorlage (allgemein)";

// Frühere Anzeige-Namen, die noch in geteilten Links stehen können.
const ALTE_NAMEN: Readonly<Record<string, string>> = {
  "Vorlage (Art nicht unterschieden)": UNGETRENNT, // bis 2026-09-25
};

// Anzeige-Arten, deren Name allein nicht sagt, was darunter liegt. Der Text
// erscheint als Tooltip an Pille und Gruppenkopf.
const ERKLAERUNG: Readonly<Record<string, string>> = {
  [UNGETRENNT]:
    "Diese Kommunen trennen in ihrem Ratsinformationssystem Beschlussvorlagen und Mitteilungen nicht. Meist sind es Beschlussvorlagen, vereinzelt auch Berichte oder Fraktionsanträge.",
};

/** Tooltip-Text zu einer Anzeige-Art, `undefined`, wo der Name für sich spricht. */
export function artErklaerung(anzeige: string | null | undefined): string | undefined {
  return ERKLAERUNG[anzeige ?? ""];
}

// Die Kurzfassung steht SICHTBAR im Gruppenkopf: ein Tooltip allein wird
// übersehen und fehlt auf Touch-Geräten ganz.
const HINWEIS: Readonly<Record<string, string>> = {
  [UNGETRENNT]: "Kommune trennt Beschluss und Mitteilung nicht",
};

/** Kurzer sichtbarer Hinweis im Gruppenkopf, `undefined`, wo keiner nötig ist. */
export function artHinweis(anzeige: string | null | undefined): string | undefined {
  return HINWEIS[anzeige ?? ""];
}

// Gilt in jeder Kommune: eine Mitteilungsvorlage ist nie ein Beschluss.
const UEBERALL: Readonly<Record<string, string>> = {
  Mitteilungsvorlage: MITTEILUNG,
};

// slug -> RIS-Name -> Anzeige-Art. In Klammern der Anteil mit
// Beschlussvorschlag im Volltext.
const JE_KOMMUNE: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  // Eine Sammelart, die immer ein Beschluss ist (Papenburg), deutet seit 2026-10-07 schon die Pipeline
  // um (`doktypen.vorlagenart_nach_karte`), damit auch der Beschluss-Status
  // greift. Hier stehen nur noch gemischte Sammelarten und reine Berichtsarten.

  // Die einzige Art der Kommune: überwiegend Beschlüsse, aber mit Berichten und
  // Fraktionsanträgen gemischt. Sie als Beschlussvorlage zu führen wäre in 1-6 %
  // der Fälle eine falsche Behauptung.
  wangerland: { Sitzungsvorlage: UNGETRENNT }, // 97 %
  uetersen: { Vorlage: UNGETRENNT },
  // Kreis Steinburg (2026-10-01): Die Quelle nennt auch Mitteilungen
  // „Beschlussvorlage“.
  itzehoeland: { Beschlussvorlage: UNGETRENNT }, // 95 %
  // Landkreis Aurich (2026-10-15): Dornums „Sitzungsvorlage" neben der
  // Beschluss- und Mitteilungsvorlage trägt Bekanntgaben, Belehrungen und eine
  // Feststellung (1 von 4 mit Beschlussvorschlag).
  dornum: { Sitzungsvorlage: UNGETRENNT }, // 25 %

  // Berichte ohne Beschluss.
  gemeindesylt: { Berichtsvorlage: MITTEILUNG }, // 0 %
  sande: { Berichtsvorlage: MITTEILUNG }, // 0 %
  amtsylt: { Bericht: MITTEILUNG, Tischvorlage: BESCHLUSS }, // Bericht 4 %

  // Tisch- und Sondervorlagen mit Beschlussvorschlag. Das Etikett auf der
  // Karte sagt weiter „Tischvorlage".
  bohmte: { Tischvorlage: BESCHLUSS },
  fuerstenau: { "Tischvorlage Fürstenau": BESCHLUSS, Personalvorlage: BESCHLUSS },
};

/**
 * Die Art, unter der eine Vorlage in Pillen und Gruppen erscheint.
 *
 * `null`/`undefined` gehen unverändert durch: „der Index führt keine Art" und
 * „nicht ermittelt" sind in treffer-gruppen.ts zwei verschiedene Gruppen.
 */
export function anzeigeArt<T extends string | null | undefined>(
  slug: string | null | undefined,
  vorlagenart: T
): T | string {
  if (vorlagenart == null) return vorlagenart;
  const roh = vorlagenart.trim();
  return JE_KOMMUNE[slug ?? ""]?.[roh] ?? UEBERALL[roh] ?? roh;
}

/**
 * Filterwerte aus einer URL in Anzeige-Arten übersetzen.
 *
 * Links von vor der Zusammenlegung tragen RIS-Namen (`?art=Sitzungsvorlage`).
 * Ohne Kommune lässt sich so ein Name nicht eindeutig lesen, deshalb wählt er
 * JEDE Anzeige-Art, auf die er irgendwo zeigt — lieber etwas weiter als still
 * leer. Der Wert selbst bleibt zusätzlich stehen: eine ungemappte Kommune
 * führt ihn weiter als eigene Art, und ein Wert ohne Pille filtert nichts weg
 * (die Arten-Auswahl verknüpft mit ODER).
 */
export function artenAusUrl(werte: readonly string[]): string[] {
  const ziele = new Set<string>();
  for (const wert of werte) {
    const roh = wert.trim();
    if (!roh) continue;
    if (ALTE_NAMEN[roh]) {
      ziele.add(ALTE_NAMEN[roh]);
      continue;
    }
    // „Mitteilungsvorlage" ist überall gemappt, der Rohwert kommt nie mehr vor.
    if (UEBERALL[roh]) {
      ziele.add(UEBERALL[roh]);
      continue;
    }
    ziele.add(roh);
    // Eine Anzeige-Art bleibt, was sie ist: „Beschlussvorlage“ ist zugleich
    // der Sammel-Rohname von Itzehoe-Land und darf den Filter nicht um „Vorlage
    // (allgemein)“ erweitern.
    if (roh === BESCHLUSS || roh === MITTEILUNG || roh === UNGETRENNT) continue;
    for (const namen of Object.values(JE_KOMMUNE)) {
      if (namen[roh]) ziele.add(namen[roh]);
    }
  }
  return [...ziele];
}

// Die fünf Arten mit eigener Farbe; der Wert ist der CSS-Klassenname in
// app/globals.css (`.art.<Klasse>`, `.tg:has(...)`). Die Anzeige-Art
// „Mitteilung / Bericht" taugt nicht als Klassenname, sie behält deshalb die
// Klasse der Mitteilungsvorlage.
const FARBKLASSE: Readonly<Record<string, string>> = {
  [BESCHLUSS]: "Beschlussvorlage",
  [MITTEILUNG]: "Mitteilungsvorlage",
  Antrag: "Antrag",
  Anfrage: "Anfrage",
  Änderungsantrag: "Änderungsantrag",
};

/** CSS-Klasse zur ANZEIGE-Art, leer für alle Arten ohne eigene Farbe. */
export function farbKlasse(anzeige: string | null | undefined): string {
  return FARBKLASSE[anzeige ?? ""] ?? "";
}
