// Direkt zur Vorlage, wenn jemand ihre Nummer in die Suche tippt.
//
// PostHog 2026-09: fünf Redakteure suchten eine Vorlagennummer („VO/2026/191",
// „26-PL-004/A" …) und bekamen 1 bis 6 Treffer, darunter die gesuchte
// irgendwo. Das ist eine Navigations-, keine Recherchesuche: gemeint ist genau
// EINE Vorlage. Die Trefferliste bleibt, darüber steht dann „Vorlage öffnen".
//
// Datenquelle ist der Explorer-Bestand, den der Browser ohnehin hat
// (`vorlagennummer` steht längst in explorer.json); kein neues Feld, keine
// Anfrage (Projektregel: jedes Indexfeld kostet jeden Besucher).
//
// Die Regeln, alle aus „lieber schweigen als raten":
// * Nur eine EXAKTE Nummer zählt (Groß/Klein und Leerzeichen egal). Ein Teil
//   („VO/2026") oder eine nackte Zahl („5136") ist keine Nummer, sondern eine
//   Suche.
// * Führende Nullen werden nur verziehen, wenn exakt nichts passt
//   („VO/2026/284" für „VO/2026/0284"): sonst könnte die verziehene Form eine
//   andere, echte Vorlage verdrängen.
// * Je Kommune höchstens eine Vorlage. Führt eine Kommune die Nummer doppelt
//   (manche Portale veröffentlichen eine Drucksache zweimal), ist das mehrdeutig,
//   und diese Kommune bekommt keinen Knopf.
// * Eine Ergänzung („AV 58/2026 Nachtrag") ist eine eigene Nummer.

export type MitNummer = { id: string; slug: string; vorlagennummer: string | null };

export type NummernIndex<V extends MitNummer> = {
  exakt: Map<string, V[]>;
  ohneNullen: Map<string, V[]>;
};

function kompakt(nummer: string): string {
  return nummer.replace(/\s+/g, "").toLowerCase();
}

function nullenfrei(k: string): string {
  return k.replace(/\d+/g, (z) => z.replace(/^0+(?=\d)/, ""));
}

/** Sieht die Eingabe überhaupt wie eine Vorlagennummer aus? Ziffern UND ein
 *  Trennzeichen (/ . -), kurz, höchstens ein paar Teile. Nur Vorfilter: ob es
 *  die Nummer gibt, entscheidet der Index. */
export function siehtWieNummerAus(eingabe: string): boolean {
  const t = eingabe.trim();
  if (!t || t.length > 40) return false;
  if (t.split(/\s+/).length > 5) return false;
  const k = kompakt(t);
  return /\d/.test(k) && /[/.\-]/.test(k);
}

function merke<V>(map: Map<string, V[]>, key: string, v: V) {
  const liste = map.get(key);
  if (liste) liste.push(v);
  else map.set(key, [v]);
}

export function baueNummernIndex<V extends MitNummer>(vorlagen: readonly V[]): NummernIndex<V> {
  const exakt = new Map<string, V[]>();
  const ohneNullen = new Map<string, V[]>();
  for (const v of vorlagen) {
    if (!v.vorlagennummer) continue;
    const k = kompakt(v.vorlagennummer);
    if (!k) continue;
    merke(exakt, k, v);
    merke(ohneNullen, nullenfrei(k), v);
  }
  return { exakt, ohneNullen };
}

/** Je Kommune genau eine Vorlage; eine Kommune mit zwei Kandidaten fällt raus. */
function jeKommuneEine<V extends MitNummer>(kandidaten: readonly V[]): V[] {
  const jeSlug = new Map<string, V[]>();
  for (const v of kandidaten) merke(jeSlug, v.slug, v);
  const out: V[] = [];
  for (const liste of jeSlug.values()) {
    // Dieselbe Vorlage kann doppelt im Bestand stehen (Archiv + Aktuell
    // überlappen); das ist keine Mehrdeutigkeit.
    const ids = new Set(liste.map((v) => v.id));
    if (ids.size === 1) out.push(liste[0]);
  }
  return out;
}

export function vorlagenZurNummer<V extends MitNummer>(
  index: NummernIndex<V>,
  eingabe: string,
): V[] {
  if (!siehtWieNummerAus(eingabe)) return [];
  const k = kompakt(eingabe);
  const exakt = index.exakt.get(k);
  if (exakt?.length) return jeKommuneEine(exakt);
  return jeKommuneEine(index.ohneNullen.get(nullenfrei(k)) ?? []);
}
