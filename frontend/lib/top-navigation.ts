// TOP-Navigation zwischen den Vorlagen einer Sitzung.
//
// Anlass (PostHog, Sept. 2026): Stammnutzer hangeln sich Sitzung → Vorlage →
// zurück → nächste Vorlage, teils zehnmal in Folge. Die Vorlagenseite bekommt
// deshalb eine Leiste „voriger / nächster TOP", aber NUR, wenn man wirklich aus
// einer Sitzung kommt.
//
// **Warum sessionStorage + `?aus=` und keine Server-Daten:** Die Vorlagenseite
// ist ISR-gecacht und weiß nicht, woher jemand kommt; ein `searchParams` im
// Server-Teil machte sie still dynamisch (Routen-Wächter). Eine Vorlage steht
// zudem oft auf mehreren Tagesordnungen (Ausschuss, VA, Rat) — welche gemeint
// ist, weiß nur der Klick. Also legt die Sitzungsseite ihre geordnete
// TOP-Liste im Tab ab (klein, keine Anfrage), und der Link trägt `?aus=<id>`,
// damit die Vorlagenseite den richtigen Eintrag findet. Geschlüsselt je
// Sitzungs-Id: zwei Sitzungen in einem Tab überschreiben sich nicht.
//
// Ohne `?aus=` (Direktaufruf, Suche, Mail-Link) oder ohne gemerkten Eintrag
// erscheint keine Leiste: lieber schweigen als raten.

import { formatDatum } from "./format-date";
import { sitzungPfad } from "./sitzung-detail";
import type { SitzungsTop } from "./sitzungen";
import { vorlagePfad } from "./vorlage-detail";

/** Der Query-Parameter, der die Herkunfts-Sitzung trägt. */
export const AUS_PARAM = "aus";

const SCHLUESSEL_PRAEFIX = "ratsmonitor:top-nav:";

export type TopNavEintrag = {
  vorlageId: string;
  /** Pfad der Vorlagenseite, OHNE Kontext-Parameter. */
  href: string;
  nummer: string | null;
  betreff: string | null;
};

export type TopNavKontext = {
  v: 1;
  sitzungId: string;
  sitzungHref: string;
  gremium: string | null;
  datum: string | null;
  eintraege: TopNavEintrag[];
};

/** Ein Nachbar-TOP, sein `href` trägt den Kontext schon. */
export type TopNavNachbar = TopNavEintrag;

export type TopNavPosition = {
  /** 1-basiert, gezählt über die Vorlagen-TOPs. */
  nummer: number;
  gesamt: number;
  aktuell: TopNavEintrag;
  voriger: TopNavNachbar | null;
  naechster: TopNavNachbar | null;
  sitzungHref: string;
  gremium: string | null;
  datum: string | null;
};

type SitzungKopf = {
  id: string;
  gremium?: string | null;
  sitzungsdatum?: string | null;
};

/**
 * Die geordnete Liste der Vorlagen-TOPs einer Sitzung, so wie die Vorlagen-
 * seite sie braucht. `null`, wenn es nichts zu navigieren gibt.
 */
export function topNavKontext(
  sitzung: SitzungKopf,
  tops: readonly SitzungsTop[],
): TopNavKontext | null {
  const sitzungHref = sitzungPfad(sitzung.id);
  if (!sitzungHref) return null;
  const eintraege: TopNavEintrag[] = [];
  // Eine Vorlage zweimal auf derselben Tagesordnung (Wiedervorlage, geteilter
  // Punkt): die URL unterscheidet die beiden Stellen nicht, also zählt sie
  // einmal, am ersten TOP. Sonst sprang „nächster" im Kreis.
  const gesehen = new Set<string>();
  for (const t of tops) {
    const href = t.vorlage_id ? vorlagePfad(t.vorlage_id) : null;
    if (!t.vorlage_id || !href || gesehen.has(t.vorlage_id)) continue;
    gesehen.add(t.vorlage_id);
    eintraege.push({ vorlageId: t.vorlage_id, href, nummer: t.nummer, betreff: t.betreff });
  }
  if (eintraege.length === 0) return null;
  return {
    v: 1,
    sitzungId: sitzung.id,
    sitzungHref,
    gremium: sitzung.gremium ?? null,
    datum: sitzung.sitzungsdatum ?? null,
    eintraege,
  };
}

/** Hängt die Herkunfts-Sitzung an einen Vorlagen-Pfad. */
export function mitSitzungsKontext(href: string, sitzungId: string): string {
  return `${href}?${AUS_PARAM}=${encodeURIComponent(sitzungId)}`;
}

function schluessel(sitzungId: string): string {
  return SCHLUESSEL_PRAEFIX + sitzungId;
}

/** Legt den Kontext im Tab-Speicher ab (wirft, wenn der Speicher wirft). */
export function merkeTopNav(
  storage: Pick<Storage, "setItem">,
  kontext: TopNavKontext,
): void {
  storage.setItem(schluessel(kontext.sitzungId), JSON.stringify(kontext));
}

/** Nur die eigene, aktuelle Form gilt; alles andere wird nicht gedeutet. */
function istKontext(k: unknown): k is TopNavKontext {
  if (!k || typeof k !== "object") return false;
  const o = k as Partial<TopNavKontext>;
  return (
    o.v === 1 &&
    typeof o.sitzungId === "string" &&
    typeof o.sitzungHref === "string" &&
    Array.isArray(o.eintraege) &&
    o.eintraege.every(
      (e) => e && typeof e.vorlageId === "string" && typeof e.href === "string",
    )
  );
}

/**
 * Wo steht diese Vorlage in der Sitzung, aus der man kam?
 *
 * `null` heißt „keine Leiste". Wirft nur, wenn der Speicher selbst wirft oder
 * kaputtes JSON enthält; der Aufrufer meldet das.
 */
export function topNavFuerVorlage(
  storage: Pick<Storage, "getItem">,
  search: string,
  vorlageId: string,
): TopNavPosition | null {
  const sitzungId = new URLSearchParams(search).get(AUS_PARAM);
  if (!sitzungId) return null;
  const roh = storage.getItem(schluessel(sitzungId));
  if (!roh) return null;
  const k = JSON.parse(roh) as unknown;
  if (!istKontext(k)) return null;
  const i = k.eintraege.findIndex((e) => e.vorlageId === vorlageId);
  if (i < 0) return null;
  const nachbar = (e: TopNavEintrag | undefined): TopNavNachbar | null =>
    e ? { ...e, href: mitSitzungsKontext(e.href, sitzungId) } : null;
  return {
    nummer: i + 1,
    gesamt: k.eintraege.length,
    aktuell: k.eintraege[i],
    voriger: nachbar(k.eintraege[i - 1]),
    naechster: nachbar(k.eintraege[i + 1]),
    sitzungHref: k.sitzungHref,
    gremium: k.gremium,
    datum: k.datum,
  };
}

export type Taste = {
  key: string;
  altKey: boolean;
  ctrlKey: boolean;
  metaKey: boolean;
  shiftKey: boolean;
  defaultPrevented: boolean;
  /** Fokus liegt dort, wo Pfeile schon etwas tun (Eingabefeld, Radio, Reiter …). */
  zielTippt: boolean;
  /** Ein Dialog/Popover ist offen (Gremium, Feedback, Kalender …). */
  dialogOffen: boolean;
};

/**
 * Blättern per Pfeiltaste, aber nur, wenn die Taste sonst niemandem gehört:
 * nicht beim Tippen, nicht mit Modifier (Alt+Pfeil ist die Browser-History,
 * Shift+Pfeil erweitert eine Textauswahl) und nicht, wenn ein Dialog offen ist
 * oder ein anderer Handler die Taste schon genommen hat.
 */
export function pfeilRichtung(t: Taste): "voriger" | "naechster" | null {
  if (t.defaultPrevented || t.zielTippt || t.dialogOffen) return null;
  if (t.altKey || t.ctrlKey || t.metaKey || t.shiftKey) return null;
  if (t.key === "ArrowLeft") return "voriger";
  if (t.key === "ArrowRight") return "naechster";
  return null;
}

function topEtikett(e: TopNavEintrag): string {
  const betreff = e.betreff?.trim() || "Vorlage ohne Betreff";
  return e.nummer ? `TOP ${e.nummer}: ${betreff}` : betreff;
}

/**
 * Die Texte der Leiste.
 *
 * „Vorlage 2 von 3" zählt die Vorlagen-TOPs, nicht die Tagesordnung: ein
 * „TOP 2 von 3" läse sich wie die Nummer auf der Tagesordnung, die aber
 * „Ö 4" sein kann. Die echte Nummer steht deshalb davor, wenn die Quelle sie
 * hat.
 */
export function topNavTexte(p: TopNavPosition): {
  position: string;
  sitzung: string;
  voriger: string | null;
  naechster: string | null;
} {
  const stelle = `Vorlage ${p.nummer} von ${p.gesamt}`;
  const sitzung = [p.gremium, p.datum ? formatDatum(p.datum) : null]
    .filter(Boolean)
    .join(", ");
  return {
    position: p.aktuell.nummer ? `TOP ${p.aktuell.nummer} · ${stelle}` : stelle,
    sitzung: sitzung || "Sitzung",
    voriger: p.voriger ? topEtikett(p.voriger) : null,
    naechster: p.naechster ? topEtikett(p.naechster) : null,
  };
}
