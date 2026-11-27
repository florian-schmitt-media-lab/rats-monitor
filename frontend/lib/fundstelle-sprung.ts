// Springt im PDF an DIE Stelle, die im Dossier angeklickt wurde — nicht an die
// erste Namensnennung im Dokument.
//
// **Das Problem:** Eine Fundstelle im Personendossier verlinkt auf
// `/pdf?src=…&q=<Nachname>`. Der Viewer markiert dann jede Nennung des Namens
// und springt auf die erste in Dokumentreihenfolge. Bei einem Protokoll ist das
// fast immer die Anwesenheitsliste auf Seite 1 — also ausgerechnet die Stelle,
// die im Dossier als „reine Anwesenheitsnennung" einsortiert und
// weggeklappt wurde. Wer auf ein Zitat von Seite 14 klickt, landet auf Seite 1.
//
// **Die Lösung:** Der Link trägt zusätzlich das Snippet mit (`stelle=`). Der
// Viewer sucht daraus die charakteristischen Wörter und springt auf die
// Namensnennung, in deren Umfeld die meisten davon stehen. Bewusst keine
// exakte Textsuche: das Snippet der Volltextsuche ist bereits umgebrochen,
// gekürzt und trägt Trennstriche aus dem PDF-Layout („Tagesord- nungspunkt") —
// ein Wortvergleich überlebt das, ein Zeichenkettenvergleich nicht.

/** Zeichen, mit denen der Such-Service die Trefferstelle im Snippet klammert. */
const MARKER = /[]/g;

/**
 * Snippet -> die Wörter, an denen sich die Stelle wiedererkennen lässt.
 *
 * Der Name selbst fliegt raus: er steht an JEDER Kandidatenstelle und
 * unterscheidet deshalb nichts. Kurze Wörter ebenfalls — „der", „und", „in"
 * kommen auf jeder Seite vor und würden das Zählen verwässern.
 */
export function ankerWoerter(snippet: string, nachname = ""): string[] {
  const name = nachname.trim().toLowerCase();
  const roh = (snippet || "").replace(MARKER, " ").toLowerCase();
  const out: string[] = [];
  const gesehen = new Set<string>();
  for (const wort of roh.split(/[^\p{L}\p{N}]+/u)) {
    if (wort.length < 4) continue;
    if (name && (wort === name || name.startsWith(wort) || wort.startsWith(name))) {
      continue;
    }
    if (gesehen.has(wort)) continue;
    gesehen.add(wort);
    out.push(wort);
  }
  return out;
}

/** Der Text einer Seite als eine Zeichenkette (Items durch Leerzeichen getrennt). */
export function seitenText(items: readonly { str: string }[]): string {
  return items.map((i) => i.str).join(" ").toLowerCase();
}

/**
 * Wie viele Ankerwörter stehen im Umfeld dieser Textstelle?
 *
 * `fenster` ist bewusst großzügig: die Trefferstelle liegt irgendwo in einem
 * Absatz, und das Snippet der Suche deckt nur einen Ausschnitt davon ab.
 */
export function ankerPunkte(
  text: string,
  position: number,
  anker: readonly string[],
  fenster = 300
): number {
  if (!anker.length) return 0;
  const von = Math.max(0, position - fenster);
  const umfeld = text.slice(von, position + fenster);
  let punkte = 0;
  for (const wort of anker) if (umfeld.includes(wort)) punkte += 1;
  return punkte;
}

export type SprungTreffer = { pageIndex: number; itemIndex: number; start: number };

/**
 * Der Treffer, der am besten zum Snippet passt — oder 0, wenn nichts spricht.
 *
 * Gleichstand geht an den FRÜHEREN Treffer: ohne verwertbaren Anker soll sich
 * die Seite genau so verhalten wie vorher (erster Treffer), und ein Sprung
 * weiter hinten muss verdient sein.
 */
export function besterTreffer(
  matches: readonly SprungTreffer[],
  pagesText: readonly (readonly { str: string }[])[],
  anker: readonly string[]
): number {
  if (!matches.length || !anker.length) return 0;
  const texte = new Map<number, string>();
  const textVon = (seite: number) => {
    let t = texte.get(seite);
    if (t === undefined) texte.set(seite, (t = seitenText(pagesText[seite] ?? [])));
    return t;
  };

  let besterIndex = 0;
  let bestePunkte = -1;
  matches.forEach((m, i) => {
    const items = pagesText[m.pageIndex] ?? [];
    // Position der Trefferstelle im zusammengesetzten Seitentext: die Länge
    // aller vorherigen Items plus je ein Trennzeichen, plus der Offset im Item.
    let position = 0;
    for (let k = 0; k < m.itemIndex && k < items.length; k++) {
      position += items[k].str.length + 1;
    }
    position += m.start;
    const punkte = ankerPunkte(textVon(m.pageIndex), position, anker);
    if (punkte > bestePunkte) {
      bestePunkte = punkte;
      besterIndex = i;
    }
  });
  return bestePunkte > 0 ? besterIndex : 0;
}

/**
 * Das Snippet, wie es in den Link geht: ohne Marker, ohne Auslassungspunkte,
 * auf eine URL-verträgliche Länge gekürzt.
 *
 * Gekürzt wird an einer Wortgrenze — ein abgeschnittenes Wort wäre als Anker
 * schlimmer als keines (es fände nirgends etwas).
 */
export function stelleFuerLink(snippet: string, maxLaenge = 180): string {
  const roh = (snippet || "")
    .replace(MARKER, " ")
    .replace(/[…]+/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (roh.length <= maxLaenge) return roh;
  const kurz = roh.slice(0, maxLaenge);
  const luecke = kurz.lastIndexOf(" ");
  return (luecke > 40 ? kurz.slice(0, luecke) : kurz).trim();
}
