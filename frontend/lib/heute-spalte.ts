// Die Seitenspalte auf Heute: welche Kästen in welcher Reihenfolge stehen und
// welche ausgeblendet sind. Gespeichert wie die Ansicht (lib/darstellung) in
// drei Schichten:
//   1. im Konto (lib/preferences, Feld `heuteSpalte`),
//   2. auf dem Gerät in localStorage gespiegelt, nur als Flacker-Schutz,
//   3. vor dem ersten Paint als CSS-Variablen auf <html> (`heuteSpalteScript`),
//      bis React die echte Reihenfolge gerendert hat (s. Seitenspalte).
//
// `reihenfolge` führt IMMER alle bekannten Kästen, auch die ausgeblendeten:
// daran hängt, dass „Einblenden" einen Kasten an seinen alten Platz bringt.
//
// Bewusst DOM-frei; die zwei DOM-Helfer unten bekommen ihr Ziel übergeben.

import type { EinfacherSpeicher } from "./besuch";

export const KASTEN_IDS = ["themen", "personen", "sitzungen"] as const;
export type KastenId = (typeof KASTEN_IDS)[number];

/**
 * `offen` ist der Kasten, den das Akkordeon aufgeklappt zeigt (seit
 * 2026-10-12, mockups/heute-spalte-falz-varianten.html, Variante 1). Fehlt er
 * oder ist er ausgeblendet, gilt der erste sichtbare (`offenerKasten`).
 */
export type HeuteSpalte = { reihenfolge: KastenId[]; ausgeblendet: KastenId[]; offen?: KastenId };

export const SPALTE_STANDARD: HeuteSpalte = { reihenfolge: [...KASTEN_IDS], ausgeblendet: [] };

export function istKastenId(v: unknown): v is KastenId {
  return typeof v === "string" && (KASTEN_IDS as readonly string[]).includes(v);
}

function bekannteListe(v: unknown): KastenId[] {
  if (!Array.isArray(v)) return [];
  const out: KastenId[] = [];
  for (const x of v) if (istKastenId(x) && !out.includes(x)) out.push(x);
  return out;
}

/**
 * Macht aus einem gespeicherten (unsicheren) Stand eine gültige Spalte. Regel
 * „im Zweifel zeigen": Unbekanntes fällt weg, ein fehlender Kasten erscheint
 * sichtbar an seinem Standardplatz. So taucht ein neu dazugebauter Kasten bei
 * jedem auf, auch bei denen, die ihre Spalte schon angepasst haben.
 */
export function normalisiereSpalte(roh: unknown): HeuteSpalte {
  if (!roh || typeof roh !== "object") return SPALTE_STANDARD;
  const obj = roh as Record<string, unknown>;
  const reihenfolge = bekannteListe(obj.reihenfolge);
  KASTEN_IDS.forEach((id, standardPlatz) => {
    if (!reihenfolge.includes(id)) {
      reihenfolge.splice(Math.min(standardPlatz, reihenfolge.length), 0, id);
    }
  });
  const s: HeuteSpalte = { reihenfolge, ausgeblendet: bekannteListe(obj.ausgeblendet) };
  // Auch ein ausgeblendeter bleibt gemerkt: wird er wieder eingeblendet,
  // steht er offen wie vorher (additiv, nichts wegwerfen).
  if (istKastenId(obj.offen)) s.offen = obj.offen;
  return s;
}

/** Der aufgeklappte Kasten: der gemerkte, sonst der erste sichtbare, sonst keiner. */
export function offenerKasten(s: HeuteSpalte): KastenId | null {
  const sichtbar = sichtbareKaesten(s);
  if (s.offen && sichtbar.includes(s.offen)) return s.offen;
  return sichtbar[0] ?? null;
}

/** Klappt `id` auf; ist er schon offen oder ausgeblendet, kommt dasselbe Objekt zurück. */
export function oeffne(s: HeuteSpalte, id: KastenId): HeuteSpalte {
  if (s.ausgeblendet.includes(id) || offenerKasten(s) === id) return s;
  return { ...s, offen: id };
}

/**
 * Wohin eine Taste den Fokus zwischen den Kastenköpfen schickt (APG
 * Accordion): hoch und runter im Kreis, Pos1 und Ende an den Rand. `null`
 * heißt: diese Taste gehört nicht dem Akkordeon.
 */
export function naechsterKopf(ids: KastenId[], aktuell: KastenId, taste: string): KastenId | null {
  const i = ids.indexOf(aktuell);
  if (i < 0 || ids.length === 0) return null;
  if (taste === "ArrowDown") return ids[(i + 1) % ids.length];
  if (taste === "ArrowUp") return ids[(i - 1 + ids.length) % ids.length];
  if (taste === "Home") return ids[0];
  if (taste === "End") return ids[ids.length - 1];
  return null;
}

export type Richtung = "hoch" | "runter";

export function sichtbareKaesten(s: HeuteSpalte): KastenId[] {
  return s.reihenfolge.filter((id) => !s.ausgeblendet.includes(id));
}

/**
 * Ein Schritt unter den SICHTBAREN Kästen. Ein ausgeblendeter behält seinen
 * Platz in `reihenfolge`, die sichtbaren tauschen in ihre Plätze. Ist der
 * Schritt nicht möglich (Rand, ausgeblendet), kommt dasselbe Objekt zurück.
 */
export function verschiebe(s: HeuteSpalte, id: KastenId, richtung: Richtung): HeuteSpalte {
  const sichtbar = sichtbareKaesten(s);
  const i = sichtbar.indexOf(id);
  const j = richtung === "hoch" ? i - 1 : i + 1;
  if (i < 0 || j < 0 || j >= sichtbar.length) return s;
  [sichtbar[i], sichtbar[j]] = [sichtbar[j], sichtbar[i]];
  let k = 0;
  const reihenfolge = s.reihenfolge.map((x) => (s.ausgeblendet.includes(x) ? x : sichtbar[k++]));
  return { ...s, reihenfolge };
}

export function kannVerschieben(s: HeuteSpalte, id: KastenId, richtung: Richtung): boolean {
  return verschiebe(s, id, richtung) !== s;
}

export function blendeAus(s: HeuteSpalte, id: KastenId): HeuteSpalte {
  if (s.ausgeblendet.includes(id)) return s;
  return { ...s, ausgeblendet: [...s.ausgeblendet, id] };
}

/** Der alte Platz steht noch in `reihenfolge`, Einblenden nimmt nur die Marke weg. */
export function blendeEin(s: HeuteSpalte, id: KastenId): HeuteSpalte {
  if (!s.ausgeblendet.includes(id)) return s;
  return { ...s, ausgeblendet: s.ausgeblendet.filter((x) => x !== id) };
}

/** Fragt nur nach Reihenfolge und Ausblendung; welcher Kasten offen ist, zählt nicht. */
export function istStandard(s: HeuteSpalte): boolean {
  return (
    s.ausgeblendet.length === 0 &&
    s.reihenfolge.length === KASTEN_IDS.length &&
    s.reihenfolge.every((id, i) => id === KASTEN_IDS[i])
  );
}

/** „Stelle 2 von 3" unter den sichtbaren Kästen; `null` für einen ausgeblendeten. */
export function stelle(s: HeuteSpalte, id: KastenId): { nr: number; von: number } | null {
  const sichtbar = sichtbareKaesten(s);
  const i = sichtbar.indexOf(id);
  return i < 0 ? null : { nr: i + 1, von: sichtbar.length };
}

/**
 * Wer gewinnt, wenn Konto und Gerät verschiedene Spalten kennen? Dieselbe
 * Regel wie `gleicheDarstellungAb` (lib/darstellung), nur für einen Wert:
 * eine Wahl in DIESER Sitzung bleibt; sonst gewinnt das Konto; ist es leer,
 * gilt die Gerätewahl und wird hochgeladen (additiv: füllt nur ein leeres Feld).
 */
export function gleicheSpalteAb(
  konto: HeuteSpalte | null,
  lokal: HeuteSpalte | null,
  beruehrt: boolean,
  /** Nur aufgeklappt, nichts umgestellt: dann gilt das Konto, nur `offen` kommt vom Gerät. */
  nurOffenBeruehrt = false
): { wirksam: HeuteSpalte | null; hochladen: boolean } {
  if (beruehrt) return { wirksam: lokal, hochladen: false };
  if (nurOffenBeruehrt && konto && lokal?.offen) {
    return { wirksam: { ...konto, offen: lokal.offen }, hochladen: true };
  }
  if (konto) return { wirksam: konto, hochladen: false };
  return { wirksam: lokal, hochladen: lokal !== null };
}

/**
 * Darf eine Änderung der Spalte hochgehen, bevor das Konto abgeglichen ist?
 * Eine bewusste Umstellung ja (sie gewinnt ohnehin, `beruehrt`). Bloßes
 * Aufklappen nicht: der PUT schickte die ganze Spalte aus dem Gerätespiegel
 * und überschriebe eine Umsortierung von einem anderen Gerät. Es geht nach
 * dem Abgleich hoch (`gleicheSpalteAb`, `nurOffenBeruehrt`).
 */
export function speichernVorKonto(aktion: string): boolean {
  return aktion !== "offen";
}

// ---- Gerätespiegel und Flacker-Schutz ------------------------------------------

export const HEUTE_SPALTE_KEY = "ratsmonitor-heute-spalte";

/**
 * Der localStorage dieses Geräts, oder `null`, wenn er gesperrt ist. Safari
 * mit gesperrten Website-Daten wirft schon beim Lesen von `window.localStorage`;
 * ein ungeschützter Zugriff im Mount-Effekt von AppChrome hielte sonst die
 * ganze Anmeldung an.
 */
export function geraeteSpeicher(
  quelle: { readonly localStorage: Storage } | undefined = typeof window === "undefined" ? undefined : window
): EinfacherSpeicher | null {
  if (!quelle) return null;
  try {
    return quelle.localStorage;
  } catch {
    // Erwartete Umgebung, kein Fehler (s. liesLokaleSpalte).
    return null;
  }
}

/** Liest den Gerätespiegel; fehlend, kaputt oder gesperrt heißt `null`. */
export function liesLokaleSpalte(
  speicher: Pick<EinfacherSpeicher, "getItem"> | null | undefined
): HeuteSpalte | null {
  if (!speicher) return null;
  try {
    const roh = speicher.getItem(HEUTE_SPALTE_KEY);
    return roh ? normalisiereSpalte(JSON.parse(roh)) : null;
  } catch {
    // Gesperrter Speicher oder kaputtes JSON ist eine erwartete Umgebung
    // (s. lib/besuch), kein Fehler: dann entscheidet das Konto.
    return null;
  }
}

export function spiegleSpalte(
  speicher: Pick<EinfacherSpeicher, "setItem"> | null | undefined,
  s: HeuteSpalte
): void {
  if (!speicher) return;
  try {
    speicher.setItem(HEUTE_SPALTE_KEY, JSON.stringify(s));
  } catch {
    // Wie oben: ohne Spiegel springt die Spalte beim nächsten Aufruf höchstens
    // einmal, das Konto bleibt die Wahrheit.
  }
}

/** Am <html>: welcher Kasten vor dem Mount offen steht (CSS `.hs-bruecke`). */
export const OFFEN_ATTRIBUT = "data-hs-offen";

const platzVar = (id: KastenId) => `--hs-${id}-platz`;
const anzeigeVar = (id: KastenId) => `--hs-${id}-anzeige`;

/**
 * Das Kein-Flacker-Script für den <head> (app/layout.tsx), Muster wie
 * `kopfScript`: Es liest den Gerätespiegel und setzt für eine ANGEPASSTE
 * Spalte je Kasten Platz und Ausblendung als CSS-Variablen auf <html>. Die
 * Kästen lesen sie über `brueckenStil`, bis React die echte Reihenfolge
 * gerendert hat. Für den Standard und für alles, was nicht genau die
 * bekannten Kästen nennt, setzt es nichts: dann gilt das Server-HTML, und
 * höchstens nach dem Mount sortiert es sich einmal.
 *
 * Das leere `catch` ist dieselbe bewusste Ausnahme wie in `kopfScript`.
 */
export function heuteSpalteScript(): string {
  const ids = JSON.stringify(KASTEN_IDS);
  return (
    `(function(){try{var s=JSON.parse(localStorage.getItem(${JSON.stringify(HEUTE_SPALTE_KEY)})||"null");` +
    `var k=${ids};if(!s||!Array.isArray(s.reihenfolge)||!Array.isArray(s.ausgeblendet))return;` +
    `var r=s.reihenfolge,a=s.ausgeblendet,i;if(r.length!==k.length)return;` +
    `for(i=0;i<k.length;i++)if(r.indexOf(k[i])<0)return;` +
    `for(i=0;i<a.length;i++)if(k.indexOf(a[i])<0)return;` +
    // Der offene Kasten (wie offenerKasten), auch bei Standardreihenfolge.
    `var o=null;if(a.indexOf(s.offen)<0&&r.indexOf(s.offen)>=0)o=s.offen;` +
    `else for(i=0;i<r.length;i++)if(a.indexOf(r[i])<0){o=r[i];break;}` +
    `if(o)document.documentElement.setAttribute(${JSON.stringify(OFFEN_ATTRIBUT)},o);` +
    `var std=a.length===0;for(i=0;i<k.length;i++)if(r[i]!==k[i])std=false;if(std)return;` +
    `var st=document.documentElement.style,p=0;` +
    `for(i=0;i<r.length;i++){if(a.indexOf(r[i])>=0)st.setProperty("--hs-"+r[i]+"-anzeige","none");` +
    `else st.setProperty("--hs-"+r[i]+"-platz",String(++p));}` +
    `}catch(e){}})()`
  );
}

/** Inline-Stil eines Kastens, solange die Brücke gilt (vor dem Mount). Ein Kasten ist ein Flex-Stapel (Kopf, Körper). */
export function brueckenStil(id: KastenId): { order: string; display: string } {
  return { order: `var(${platzVar(id)}, 0)`, display: `var(${anzeigeVar(id)}, flex)` };
}

/** Nimmt die Variablen des Head-Scripts wieder von <html>. */
export function entferneBruecke(ziel: {
  style: { removeProperty(name: string): void };
  removeAttribute(name: string): void;
}): void {
  ziel.removeAttribute(OFFEN_ATTRIBUT);
  for (const id of KASTEN_IDS) {
    ziel.style.removeProperty(platzVar(id));
    ziel.style.removeProperty(anzeigeVar(id));
  }
}

// ---- Texte ------------------------------------------------------------------

const zahlwort = (n: number, eins: string, mehr: string) => `${n} ${n === 1 ? eins : mehr}`;

/**
 * Die Kurzzeile einer Leiste im Anpassen-Zustand: was im zusammengeklappten
 * Kasten steckt, damit man am Inhalt entscheidet, nicht aus der Erinnerung.
 * `anzahl` sind die Einträge, `zahl` die zweite Größe (Treffer, neue
 * Meldungen, Sitzungen mit Unterlagen). Solange geladen wird, keine Zahl:
 * lieber schweigen als raten.
 */
export function kurzzeile(z: {
  id: KastenId;
  zustand: "laedt" | "leer" | "gefuellt";
  anzahl: number;
  zahl: number;
}): string {
  if (z.zustand === "laedt") return "Wird geladen …";
  if (z.id === "themen") {
    if (z.zustand === "leer") return "Noch kein Thema";
    return zahlwort(z.anzahl, "Thema", "Themen") + (z.zahl > 0 ? ` · ${z.zahl} Treffer` : "");
  }
  if (z.id === "personen") {
    if (z.zustand === "leer") return "Noch niemand beobachtet";
    return (
      zahlwort(z.anzahl, "Person", "Personen") +
      (z.zahl > 0 ? ` · ${zahlwort(z.zahl, "neue Meldung", "neue Meldungen")}` : "")
    );
  }
  if (z.zustand === "leer") return "Kein Termin angekündigt";
  return zahlwort(z.anzahl, "Sitzung", "Sitzungen") + (z.zahl > 0 ? ` · ${z.zahl} mit Unterlagen` : "");
}

export type KurzzeileTeile = { vor: string; neu: number | null; nach: string };

/**
 * Die Kurzzeile im Kopf des Akkordeons: wie `kurzzeile`, aber die Zahl des
 * Neuen (Treffer, neue Meldungen) einzeln, damit sie als rote Pille steht.
 * Sitzungen nennen statt der Unterlagen den nächsten Termin (`naechste`,
 * fertig formatiert), wenn er feststeht; nach ihm plant man die Woche.
 */
export function kurzzeileTeile(z: Parameters<typeof kurzzeile>[0] & { naechste?: string }): KurzzeileTeile {
  const ganz = (vor: string): KurzzeileTeile => ({ vor, neu: null, nach: "" });
  if (z.zustand !== "gefuellt") return ganz(kurzzeile(z));
  if (z.id === "sitzungen") {
    return z.naechste
      ? ganz(`${zahlwort(z.anzahl, "Sitzung", "Sitzungen")} · nächste ${z.naechste}`)
      : ganz(kurzzeile(z));
  }
  const kopf = z.id === "themen" ? zahlwort(z.anzahl, "Thema", "Themen") : zahlwort(z.anzahl, "Person", "Personen");
  if (z.zahl <= 0) return ganz(kopf);
  const wort = z.id === "themen" ? " Treffer" : z.zahl === 1 ? " neue Meldung" : " neue Meldungen";
  return { vor: `${kopf} · `, neu: z.zahl, nach: wort };
}

const WOCHENTAGE = ["So", "Mo", "Di", "Mi", "Do", "Fr", "Sa"];
/** Monatskürzel für Kopfzeile und Datumsspalte der Sitzungen (eine Quelle für beide). */
export const MONATE_KURZ = ["Jan", "Feb", "Mär", "Apr", "Mai", "Jun", "Jul", "Aug", "Sep", "Okt", "Nov", "Dez"];

/** „2026-10-14" → „Di 14. Okt" (Kalendertag, in UTC gerechnet, damit keine Zeitzone ihn verschiebt). */
export function kurzDatum(iso: string): string | undefined {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso);
  if (!m) return undefined;
  const [j, mo, ta] = [Number(m[1]), Number(m[2]), Number(m[3])];
  const tag = new Date(Date.UTC(j, mo - 1, ta)).getUTCDay();
  return `${WOCHENTAGE[tag]} ${ta}. ${MONATE_KURZ[mo - 1]}`;
}

/** Was ein Screenreader nach einem Schritt hört. */
export function ansageNachSchritt(name: string, neu: { nr: number; von: number }): string {
  if (neu.nr === 1) return `${name} steht jetzt ganz oben.`;
  if (neu.nr === neu.von) return `${name} steht jetzt ganz unten.`;
  return `${name} steht jetzt an Stelle ${neu.nr} von ${neu.von}.`;
}
