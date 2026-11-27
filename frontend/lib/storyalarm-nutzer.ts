// Persönlicher Storyalarm-Zustand: Merkliste, Urteile, zuletzt besucht.
// Datei `storyalarm/nutzer/<HMAC-Schlüssel der Adresse>.json` im privaten Bucket
// (docs/storyalarm.md § Nutzerzustand). Reine Logik: lesen und härten, eine
// Änderung anwenden, den Body der Route prüfen. Ohne Node-Module, damit die
// Ansicht dieselbe Regel für ihre sofortige Anzeige nutzt. Schreiben mit CAS
// und der Objekt-Key stehen in lib/storyalarm-nutzer-store.ts.
//
// Es gibt keinen gemeinsamen Redaktionsstatus: ein Urteil dimmt den Fund nur
// für diese Person (designziel.md, „Merken“ und „Rückmeldung“).

import { isValidFundId } from "./storyalarm-id";
import type { UrteilWert } from "./storyalarm";
import { istGebietKey, type GebietKey } from "./regionen";

export type UrteilWeg = "ansicht" | "mail";
export type Urteil = { wert: UrteilWert; am: string; weg: UrteilWeg };
export type FundZustand = { gemerkt?: true; urteil?: Urteil };
/** Ein Wunsch „sag Bescheid, wenn es den Storyalarm hier gibt“, je Gebiet. */
export type Wunsch = { am: string; bescheid: boolean };
export type NutzerZustand = {
  v: 1;
  zuletzt_besucht: string | null;
  funde: Record<string, FundZustand>;
  /** Fehlt, solange es keinen Wunsch gibt. Entsteht nur in /api/kommune-wunsch, nach dem Versand. */
  wuensche?: Partial<Record<GebietKey, Wunsch>>;
};

export const LEER: NutzerZustand = { v: 1, zuletzt_besucht: null, funde: {} };

export type Aenderung =
  | { art: "merken"; fund: string; an: boolean }
  | { art: "urteil"; fund: string; wert: UrteilWert | null; weg: UrteilWeg }
  | { art: "besucht" }
  | { art: "wunsch"; gebiete: GebietKey[]; bescheid: boolean };

const URTEILE: readonly UrteilWert[] = ["trifft_zu", "kein_fund", "bekannt"];

export function istUrteil(w: unknown): w is UrteilWert {
  return typeof w === "string" && (URTEILE as readonly string[]).includes(w);
}

function istZeit(w: unknown): w is string {
  return typeof w === "string" && w.length <= 40 && !Number.isNaN(Date.parse(w));
}

/** Härtet den (nicht vertrauenswürdigen) Inhalt; Unbekanntes fällt weg. */
export function parseNutzerZustand(roh: unknown): NutzerZustand {
  if (!roh || typeof roh !== "object") return LEER;
  const r = roh as Record<string, unknown>;
  const funde: Record<string, FundZustand> = {};
  if (r.funde && typeof r.funde === "object") {
    for (const [id, wert] of Object.entries(r.funde as Record<string, unknown>)) {
      if (!isValidFundId(id) || !wert || typeof wert !== "object") continue;
      const w = wert as Record<string, unknown>;
      const z: FundZustand = {};
      if (w.gemerkt === true) z.gemerkt = true;
      const u = w.urteil as Record<string, unknown> | undefined;
      if (u && istUrteil(u.wert)) {
        z.urteil = {
          wert: u.wert,
          am: istZeit(u.am) ? u.am : "",
          weg: u.weg === "mail" ? "mail" : "ansicht",
        };
      }
      if (z.gemerkt || z.urteil) funde[id] = z;
    }
  }
  const zustand: NutzerZustand = { v: 1, zuletzt_besucht: istZeit(r.zuletzt_besucht) ? r.zuletzt_besucht : null, funde };
  const wuensche: Partial<Record<GebietKey, Wunsch>> = {};
  if (r.wuensche && typeof r.wuensche === "object") {
    for (const [g, wert] of Object.entries(r.wuensche as Record<string, unknown>)) {
      if (!istGebietKey(g) || !wert || typeof wert !== "object") continue;
      const w = wert as Record<string, unknown>;
      wuensche[g] = { am: istZeit(w.am) ? w.am : "", bescheid: w.bescheid === true };
    }
  }
  if (Object.keys(wuensche).length) zustand.wuensche = wuensche;
  return zustand;
}

/** Wendet eine Änderung an; leere Einträge verschwinden. Unveränderlich. */
export function wendeAn(z: NutzerZustand, a: Aenderung, jetzt: string): NutzerZustand {
  if (a.art === "besucht") return { ...z, zuletzt_besucht: jetzt };
  if (a.art === "wunsch") {
    // Additiv: ein Wunsch bleibt mit seinem ersten Datum, ein Bescheid wird nie zurückgenommen.
    const wuensche = { ...(z.wuensche ?? {}) };
    for (const g of a.gebiete) {
      const alt = wuensche[g];
      wuensche[g] = { am: alt?.am || jetzt, bescheid: Boolean(alt?.bescheid) || a.bescheid };
    }
    return a.gebiete.length ? { ...z, wuensche } : z;
  }
  const funde = { ...z.funde };
  const alt: FundZustand = { ...(funde[a.fund] ?? {}) };
  if (a.art === "merken") {
    if (a.an) alt.gemerkt = true;
    else delete alt.gemerkt;
  } else if (a.wert) {
    alt.urteil = { wert: a.wert, am: jetzt, weg: a.weg };
  } else {
    delete alt.urteil;
  }
  if (alt.gemerkt || alt.urteil) funde[a.fund] = alt;
  else delete funde[a.fund];
  return { ...z, funde };
}

/** Prüft den Body von POST /api/storyalarm/mein. Der Weg ist `ansicht`, außer die Fundseite bestätigt eine Mail-Einschätzung. */
export function aenderungAusBody(roh: unknown): Aenderung | null {
  if (!roh || typeof roh !== "object") return null;
  const b = roh as Record<string, unknown>;
  if (b.art === "besucht") return { art: "besucht" };
  if (typeof b.fund !== "string" || !isValidFundId(b.fund)) return null;
  if (b.art === "merken") {
    return typeof b.an === "boolean" ? { art: "merken", fund: b.fund, an: b.an } : null;
  }
  if (b.art === "urteil") {
    if (b.wert !== null && !istUrteil(b.wert)) return null;
    // `mail`: die Fundseite bestätigt eine Einschätzung, die ein Link-Scanner
    // aus der Mail nicht speichern durfte (lib/storyalarm-token.ts).
    return { art: "urteil", fund: b.fund, wert: b.wert, weg: b.weg === "mail" ? "mail" : "ansicht" };
  }
  return null;
}
