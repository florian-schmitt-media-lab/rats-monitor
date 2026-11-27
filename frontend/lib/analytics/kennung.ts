// Pseudonyme und Such-Kennungen — die TS-Hälfte von `analytics_pseudonym.py`.
//
// **ZWILLINGS-IMPLEMENTIERUNG.** Format, Normalisierung und Domain-Präfixe
// müssen exakt zur Python-Seite passen; wer hier etwas ändert, zieht sie nach
// (und umgekehrt). Ein Golden-Vektor in `kennung.test.ts` und
// `test_analytics_pseudonym.py` hält beide deckungsgleich.
//
// **Warum es das gibt:** Die Statistik soll „wie viele Redakteure, wie oft, wie
// lange" beantworten, ohne dass irgendwo eine Adresse neben einer Nutzungszahl
// steht. Also wandert überall ein Pseudonym hin, wo bisher die E-Mail hinginge.
// Es gibt keine gespeicherte Zuordnungstabelle: wer das Secret nicht hat, kann
// nicht auflösen, und aufgelöst wird ausschließlich lokal per CLI
// (`analytics_aufloesung.py`).
//
// **NODE-ONLY.** Diese Datei importiert `crypto` und darf NIE aus einer
// Client-Komponente importiert werden — das Secret erscheint nie im Bundle.
// Der Browser bekommt sein eigenes Pseudonym nur als signierte Such-Kennung
// (`/api/nutzung/kennung`), die nichts freischaltet, sondern eine Zählung
// beglaubigt.

import { createHmac, timingSafeEqual } from "crypto";

/** 16 Hex-Zeichen = 64 Bit: für eine Redaktion um Größenordnungen
 *  kollisionsfrei und in der Protokoll-Ansicht noch lesbar. */
export const PSEUDONYM_LEN = 16;

/** 24 h. Die Kennung schaltet nichts frei, sie beglaubigt nur eine Zählung —
 *  deshalb großzügiger als das 15-Minuten-Abo-Token. */
export const KENNUNG_GUELTIG_MS = 24 * 60 * 60 * 1000;

/** Dieselbe Vergleichsform wie `abo_auth.normiere` und `normiereEmail`.
 *  Ohne sie wäre `A.Muster@redaktion.example` ein anderer Nutzer als `a.muster@redaktion.example`
 *  — zwei Zeilen in jeder Kohorte, für dieselbe Person. */
export function normiere(email: string | null | undefined): string {
  return (email ?? "").trim().toLowerCase();
}

function hmacB64(nachricht: string, secret: string): string {
  return createHmac("sha256", secret).update(nachricht).digest("base64url");
}

/** Das Pseudonym zu einer Adresse — oder null ohne Adresse oder ohne Secret.
 *
 *  Es gibt KEINEN Rückfall auf die Klartext-Adresse: läge die Env-Var nicht an,
 *  schriebe ein solcher Rückfall genau dann Klartext, wenn die Konfiguration
 *  schiefliegt. */
export function pseudonym(
  email: string | null | undefined,
  secret: string,
): string | null {
  const adr = normiere(email);
  if (!secret || !adr) return null;
  return createHmac("sha256", secret)
    .update(`pseudonym:${adr}`)
    .digest("hex")
    .slice(0, PSEUDONYM_LEN);
}

/** Signierte Such-Kennung `base64url({p,exp}).base64url(HMAC)`.
 *
 *  Der Volltext-Dienst läuft `--allow-unauthenticated` und wird direkt aus dem
 *  Browser gerufen; ein nacktes Pseudonym im Query-Parameter könnte jeder
 *  fälschen. Deshalb beglaubigt Next die Zählung hier, und der Dienst prüft. */
export function signiereKennung(
  pseudo: string,
  ablaufMs: number,
  secret: string,
): string {
  const nutzlast = Buffer.from(
    JSON.stringify({ p: pseudo, exp: Math.floor(ablaufMs / 1000) }),
  ).toString("base64url");
  return `${nutzlast}.${hmacB64(`kennung:${nutzlast}`, secret)}`;
}

/** Der geprüfte Nutzlast-Inhalt eines signierten Artefakts — oder null.
 *
 *  Gemeinsamer Kern von `pruefeKennung` und `pruefeKlickToken`. Das
 *  `praefix`-Argument ist die Domain-Separation: EIN Secret trägt Pseudonym,
 *  Such-Kennung und Klick-Token, und die Präfixe verhindern, dass ein Artefakt
 *  der einen Verwendung in der anderen gültig ist. Wirft nie — eine kaputte
 *  Eingabe von außen ist kein Serverfehler. */
export function pruefeSigniert(
  artefakt: string | null | undefined,
  secret: string,
  praefix: string,
): unknown {
  if (!secret || !artefakt || typeof artefakt !== "string") return null;
  const punkt = artefakt.indexOf(".");
  if (punkt <= 0 || punkt === artefakt.length - 1) return null;
  if (artefakt.indexOf(".", punkt + 1) !== -1) return null;

  const nutzlastB64 = artefakt.slice(0, punkt);
  const sig = artefakt.slice(punkt + 1);
  let erwartet: string;
  try {
    erwartet = hmacB64(`${praefix}${nutzlastB64}`, secret);
  } catch {
    return null;
  }
  // Timing-sicherer Vergleich; unterschiedliche Längen sofort raus.
  const a = Buffer.from(sig);
  const b = Buffer.from(erwartet);
  if (a.length !== b.length || !timingSafeEqual(a, b)) return null;

  try {
    return JSON.parse(Buffer.from(nutzlastB64, "base64url").toString("utf8"));
  } catch {
    return null;
  }
}

/** Das Pseudonym aus einer Such-Kennung — oder null bei kaputt, gefälscht,
 *  abgelaufen oder ohne Secret. */
export function pruefeKennung(
  kennung: string | null | undefined,
  secret: string,
  jetztMs: number = Date.now(),
): string | null {
  const daten = pruefeSigniert(kennung, secret, "kennung:");
  if (!daten || typeof daten !== "object") return null;
  const { p, exp } = daten as { p?: unknown; exp?: unknown };
  if (typeof p !== "string" || !p) return null;
  if (typeof exp !== "number" || !Number.isFinite(exp)) return null;
  if (jetztMs / 1000 > exp) return null;
  return p;
}

/** Das Pseudonym des angemeldeten Nutzers aus der Env — oder null.
 *
 *  Der einzige Weg, auf dem Server-Code an ein Pseudonym kommt. Fehlt das
 *  Secret, wird anonym gezählt statt mit Klartext. */
export function pseudonymAusEnv(email: string | null | undefined): string | null {
  return pseudonym(email, (process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim());
}
