// „Gremium öffnen" über der Trefferliste, wenn jemand ein Gremium sucht.
//
// PostHog 2026-09: „Sozialausschuss", „Sozialausschuss Tagesordnung". Wer so
// sucht, will meist das Gremium selbst (Besetzung, nächste Sitzung), nicht
// jedes PDF, in dem das Wort vorkommt. Die Gremien des Gebiets hat der
// Explorer ohnehin (gremien.json), die Trefferliste bleibt unverändert.
//
// Die Schwierigkeit: dasselbe Gremium heißt in jeder Kommune anders. Der
// „Sozialausschuss" ist in Georgsmarienhütte der „Sozial- und
// Gesundheitsausschuss", in Melle der „Ausschuss für Soziales, Sport und
// ehrenamtliches Engagement". Verglichen wird deshalb nicht der Name, sondern
// Paare aus (Stamm des Themas, Gremienart):
//
//   „Sozialausschuss"                         → (sozial, ausschuss)
//   „Sozial- und Gesundheitsausschuss"        → (sozial, ausschuss), (gesundheit, ausschuss)
//   „Ausschuss für Soziales, Sport und …"     → (sozial, ausschuss), (sport, ausschuss), …
//
// Lieber kein Vorschlag als ein falscher, daher:
// * Ein Suchwort zählt nur, wenn es selbst nach Gremium aussieht: Thema UND
//   Gremienart („Bau", „Sozial", „Ausschuss", „Rat" allein: nichts).
// * Stämme müssen GLEICH sein, nicht nur ähnlich beginnen: „Sozialdemokratische
//   Partei" ist kein Sozialausschuss. Gekürzt wird nur eine Endung (-en, -es,
//   -e, -s, -n) und nur, solange vier Zeichen stehen bleiben.
// * Nur Namen, die mit der Gremienart BEGINNEN („Ausschuss für …"), werden in
//   ihre Themen zerlegt: „Fachbereich Soziales" ist kein Ausschuss.
// * Steht der volle Name eines Gremiums im Suchbegriff („Ortsrat Buer"), gilt
//   nur er; bloße Verwandtschaft („alle Ortsräte") tritt dahinter zurück.
// * Nennt der Suchbegriff eine Kommune, bleiben nur deren Gremien.
// * Zwei gleichnamige Gremien derselben Kommune sind mehrdeutig: kein
//   Vorschlag. (Im Amtsportal unterscheidet die Mitgliedsgemeinde.) Aufgelöste Gremien werden nie vorgeschlagen.
// * Höchstens drei, und die Zahl der übrigen wird genannt, nicht verschwiegen.

import { normalizeGremiumName } from "./gremien";

export type GremiumKandidat = {
  gremium: { id: string; name: string; aufgeloest?: boolean };
  slug: string;
  /** Anzeigename der Kommune („Melle", „Stadt Bramsche"). */
  kommune: string;
  /** Vorlagen im Bestand, die über das Gremium beraten werden (Rangfolge). */
  vorlagen: number;
};

export type GremienVorschlag = {
  vorschlaege: GremiumKandidat[];
  weitere: number;
};

export const MAX_VORSCHLAEGE = 3;

// Gremienarten, längste zuerst: „Seniorenbeirat" endet auf „beirat", nicht
// auf „rat" mit dem Thema „seniorenbei".
const ARTEN = [
  "versammlung",
  "vertretung",
  "kommission",
  "kuratorium",
  "konferenz",
  "parlament",
  "ausschuss",
  "beirat",
  "forum",
  "rat",
  "tag",
];

// Füllwörter zwischen Gremienart und Themen („Ausschuss für … und …").
const FUELL = new Set(["für", "fuer", "und", "u.", "&", "der", "des", "die", "das", "mit"]);

// Verwaltungswörter in Kommunennamen, die nichts über die Kommune sagen.
const KOMMUNE_FUELL = new Set(["stadt", "gemeinde", "samtgemeinde", "landkreis", "kreis", "amt"]);

type Paar = string; // "stamm|art"

function stamm(wort: string): string {
  for (const endung of ["en", "es", "e", "s", "n"]) {
    if (wort.endsWith(endung) && wort.length - endung.length >= 4) {
      return wort.slice(0, -endung.length);
    }
  }
  return wort;
}

/** Zerlegt ein Kompositum „<Thema><Gremienart>" — oder null. */
function kompositum(wort: string): { thema: string; art: string } | null {
  for (const art of ARTEN) {
    if (!wort.endsWith(art)) continue;
    const thema = wort.slice(0, -art.length);
    return thema.length >= 3 ? { thema, art } : null;
  }
  return null;
}

function woerter(text: string): string[] {
  return text
    .toLowerCase()
    .split(/[\s,;:()"„“]+/)
    .filter(Boolean);
}

/** Paare eines Gremiennamens. */
function gremiumPaare(name: string): Set<Paar> {
  const paare = new Set<Paar>();
  const w = woerter(name);
  // „Ausschuss für Soziales, Sport und …": jedes Themenwort mit der Art.
  if (w.length > 1 && ARTEN.includes(w[0])) {
    for (const t of w.slice(1)) {
      if (FUELL.has(t) || t.length < 4) continue;
      paare.add(`${stamm(t.replace(/-$/, ""))}|${w[0]}`);
    }
  }
  // Komposita, samt Ergänzungsstrich: „Schul-, Jugend- und Sozialausschuss"
  // steht für Schul-, Jugend- und Sozialausschuss.
  let offen: string[] = [];
  for (const roh of w) {
    if (roh.endsWith("-") && roh.length > 1) {
      offen.push(roh.slice(0, -1));
      continue;
    }
    const k = kompositum(roh.replace(/-/g, ""));
    if (k) {
      paare.add(`${stamm(k.thema)}|${k.art}`);
      for (const o of offen) if (o.length >= 3) paare.add(`${stamm(o)}|${k.art}`);
    }
    // Ein Ergänzungsstrich gilt nur bis zum nächsten vollen Wort.
    if (!FUELL.has(roh)) offen = [];
  }
  return paare;
}

/** Paare eines Suchbegriffs: Komposita („Sozialausschuss", „Sozial-Ausschuss")
 *  und die Form „Ausschuss für Stadtentwicklung". */
function suchPaare(q: string[]): Set<Paar> {
  const paare = new Set<Paar>();
  for (let i = 0; i < q.length; i++) {
    const k = kompositum(q[i].replace(/-/g, ""));
    if (k) paare.add(`${stamm(k.thema)}|${k.art}`);
    if (ARTEN.includes(q[i])) {
      let j = i + 1;
      while (j < q.length && FUELL.has(q[j])) j++;
      if (j > i + 1 && j < q.length && q[j].length >= 4) paare.add(`${stamm(q[j])}|${q[i]}`);
    }
  }
  return paare;
}

function enthaeltFolge(heu: string[], nadel: string[]): boolean {
  outer: for (let i = 0; i + nadel.length <= heu.length; i++) {
    for (let j = 0; j < nadel.length; j++) if (heu[i + j] !== nadel[j]) continue outer;
    return true;
  }
  return false;
}

/** Steht der Name im Suchbegriff? „komplett" (ab zwei Wörtern), „anfang"
 *  (seine ersten drei Wörter: „Ausschuss für Stadtentwicklung") oder nicht. */
function vollerName(q: string[], name: string): "komplett" | "anfang" | null {
  const g = woerter(normalizeGremiumName(name));
  if (g.length < 2) return null;
  if (enthaeltFolge(q, g)) return "komplett";
  return g.length > 3 && enthaeltFolge(q, g.slice(0, 3)) ? "anfang" : null;
}

function nenntKommune(q: Set<string>, kommune: string): boolean {
  return woerter(kommune).some((w) => w.length >= 4 && !KOMMUNE_FUELL.has(w) && q.has(w));
}

// Gleichnamige Gremien sind nur dann mehrdeutig, wenn auch die Kommune gleich
// ist: im Amtsportal trägt jede Mitgliedsgemeinde ihren eigenen
// „Finanzausschuss", und der Vorschlag nennt die Gemeinde dazu.
function mehrdeutigKey(c: GremiumKandidat): string {
  return `${c.slug}|${c.kommune}|${normalizeGremiumName(c.gremium.name)}`;
}

export function gremienVorschlaege(
  eingabe: string,
  kandidaten: readonly GremiumKandidat[],
  max = MAX_VORSCHLAEGE,
): GremienVorschlag {
  const q = woerter(eingabe);
  if (!q.length) return { vorschlaege: [], weitere: 0 };
  const qPaare = suchPaare(q);

  // Mehrdeutig: derselbe Name zweimal in einer Kommune.
  const jeName = new Map<string, number>();
  for (const c of kandidaten) {
    if (c.gremium.aufgeloest) continue;
    const key = mehrdeutigKey(c);
    jeName.set(key, (jeName.get(key) ?? 0) + 1);
  }

  // Drei Stufen, die stärkste gewinnt: der komplette Name („Rat der Stadt
  // Bramsche") schlägt den bloßen Anfang, den alle „Rat der Stadt …" teilen,
  // und der schlägt die Wortverwandtschaft.
  const komplett: GremiumKandidat[] = [];
  const anfang: GremiumKandidat[] = [];
  const verwandt: GremiumKandidat[] = [];
  for (const c of kandidaten) {
    if (c.gremium.aufgeloest) continue;
    if ((jeName.get(mehrdeutigKey(c)) ?? 0) > 1) continue;
    const name = vollerName(q, c.gremium.name);
    if (name === "komplett") {
      komplett.push(c);
      continue;
    }
    if (name === "anfang") {
      anfang.push(c);
      continue;
    }
    if (!qPaare.size) continue;
    for (const p of gremiumPaare(c.gremium.name)) {
      if (qPaare.has(p)) {
        verwandt.push(c);
        break;
      }
    }
  }

  let treffer = komplett.length ? komplett : anfang.length ? anfang : verwandt;
  // Nennt der Suchbegriff eine Kommune des Gebiets, gelten nur deren Gremien.
  // Bei bloßer Verwandtschaft auch dann, wenn dort keines passt: „Bauausschuss
  // Melle" soll nicht still auf den Bauausschuss einer anderen Kommune zeigen.
  // Ein Name im Suchbegriff wird dagegen nur eingegrenzt, wenn die genannte
  // Kommune ihn hat: „Ortsrat Neuenkirchen" (Melle) nennt zugleich die
  // Samtgemeinde Neuenkirchen.
  const qSet = new Set(q);
  const genannt = new Set(
    kandidaten.filter((c) => nenntKommune(qSet, c.kommune)).map((c) => c.kommune),
  );
  if (genannt.size) {
    const dort = treffer.filter((c) => genannt.has(c.kommune));
    if (dort.length || treffer === verwandt) treffer = dort;
  }

  const sortiert = [...treffer].sort(
    (a, b) => b.vorlagen - a.vorlagen || a.gremium.name.localeCompare(b.gremium.name, "de"),
  );
  return { vorschlaege: sortiert.slice(0, max), weitere: Math.max(0, sortiert.length - max) };
}

/** Die nächste Sitzung ab heute (eine heutige eingeschlossen: wer morgens
 *  sucht, will die Sitzung am Abend sehen) — oder null. Die Zuordnung Sitzung →
 *  Gremium kommt aus `sitzungenDesGremiums`, dieselbe wie im Steckbrief. */
export function naechsteSitzung<S extends { datum: string }>(
  sitzungen: readonly S[],
  heute: string,
): S | null {
  let beste: S | null = null;
  for (const s of sitzungen) {
    if (s.datum.slice(0, 10) < heute) continue;
    if (!beste || s.datum < beste.datum) beste = s;
  }
  return beste;
}
