// Das Token im Freischalt-Knopf der Mail an den Betreiber. Es sagt, WAS
// freigeschaltet werden soll; WER es darf, prüft die Seite über die
// Google-Session (lib/zugang-pruefung.ts, istZugangAdmin). Format wie die
// übrigen signierten Links: base64url(JSON).HMAC, Präfix `zugang:` als
// Domain-Separation, Secret USER_SESSION_SECRET.
//
// Eine Adresse steht nie im Klartext darin (Links landen in Scanner-Logs),
// sondern als HMAC-Schlüssel; die Route löst ihn über zugang/anfragen.json auf.
// Replay ist harmlos: die Freischaltung ist idempotent und nur additiv.

import { createHmac } from "crypto";
import { pruefeSigniert } from "./analytics/kennung";
import { istDomain, istFreemail, normiere, type FreigabeArt } from "./zugang-anfrage";

export const ZUGANG_TOKEN_GUELTIG_MS = 30 * 24 * 60 * 60 * 1000;
const PRAEFIX = "zugang:";

export type ZugangZiel = { art: FreigabeArt; wert: string };

function hmacB64(daten: string, secret: string): string {
  return createHmac("sha256", secret).update(daten).digest("base64url");
}

/** Der Schlüssel, unter dem eine Adresse im Token steht. */
export function anfrageSchluessel(email: string, secret: string): string {
  return createHmac("sha256", secret).update(`zugang-anfrage:${normiere(email)}`).digest("hex");
}

function zielGueltig(z: ZugangZiel): boolean {
  return z.art === "domain"
    ? istDomain(z.wert) && !istFreemail(z.wert)
    : z.art === "adresse" && /^[0-9a-f]{64}$/.test(z.wert);
}

export function signiereZugangToken(ziel: ZugangZiel, secret: string, jetztMs: number): string {
  if (!secret) throw new Error("zugang-token: kein Secret");
  if (!zielGueltig(ziel)) throw new Error(`zugang-token: ungültiges Ziel (${ziel.art})`);
  const nutzlast = Buffer.from(
    JSON.stringify({ a: ziel.art, w: ziel.wert, exp: Math.floor((jetztMs + ZUGANG_TOKEN_GUELTIG_MS) / 1000) }),
  ).toString("base64url");
  return `${nutzlast}.${hmacB64(`${PRAEFIX}${nutzlast}`, secret)}`;
}

/** Das Ziel eines gültigen Tokens, sonst null. Wirft nie. */
export function pruefeZugangToken(token: string | null | undefined, secret: string, jetztMs: number): ZugangZiel | null {
  const d = pruefeSigniert(token, secret, PRAEFIX) as { a?: unknown; w?: unknown; exp?: unknown } | null;
  if (!d || typeof d !== "object" || typeof d.exp !== "number" || typeof d.w !== "string") return null;
  if (d.exp * 1000 < jetztMs) return null;
  const ziel = { art: d.a as FreigabeArt, wert: d.w };
  return zielGueltig(ziel) ? ziel : null;
}
