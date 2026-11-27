// Prüfung des Mail-Klick-Tokens — die TS-Hälfte von
// `analytics_pseudonym.klick_token`. Signiert wird nur in Python (`abo_mail`),
// geprüft nur hier (`/api/klick`).
//
// **Warum das Token überhaupt signiert ist:** `/api/klick` liegt als einziger
// neuer Pfad VOR dem Login-Gate (sonst führte jeder Klick aus einer Alert-Mail
// über eine Anmeldeseite, die den Deep-Link verliert). Ohne Signatur könnte
// jeder die Statistik mit erfundenen Klicks füllen und die Route wäre ein Open
// Redirect. Die Signatur deckt Ziel, Pseudonym und Mail-Id ab; das Ziel wird
// zusätzlich mit `sicheresZiel` gehärtet — doppelter Boden.
//
// **Kein Ablauf-Feld, mit Absicht.** Redakteure klicken eine Alert-Mail auch
// Wochen später an; ein verfallenes Token wäre ein toter Link. Das Token
// schaltet nichts frei (das Ziel liegt hinter dem Login), es beglaubigt nur
// eine Zählung; Replay erzeugt höchstens Doppelklicks desselben Empfängers.

import { pruefeSigniert } from "./kennung";

/** Die Abo-Sorte, aus deren Mail der Klick kam. */
export type AboArt = "thema" | "person" | "gremium" | "storyalarm";

const ABO_ARTEN: readonly AboArt[] = ["thema", "person", "gremium", "storyalarm"];

export type KlickNutzlast = {
  /** Relativer Zielpfad samt Query, z.B. `/pdf?src=…&q=…&stelle=…`. */
  ziel: string;
  /** Pseudonym des Empfängers, oder null (ohne Secret verschickt `abo_mail`
   *  den ungewickelten Direktlink, dann gibt es gar kein Token). */
  nutzer: string | null;
  /** Mail-Kennung `<YYYYMMDD>-<abo_id[:8]>` — ordnet Klicks einer Aussendung zu. */
  mail: string;
  /** Abo-Sorte aus dem Feld `a`; null bei Tokens von vor der Aufteilung und
   *  bei jedem Wert ausser `thema`/`person`/`gremium`/`storyalarm`. Ein unbekannter Wert wird nicht
   *  geraten, sondern zählt in der Statistik als „unbekannt". */
  aboArt: AboArt | null;
};

/** Die geprüfte Nutzlast — oder null bei kaputt, gefälscht oder ohne Secret. */
export function pruefeKlickToken(
  token: string | null | undefined,
  secret: string,
): KlickNutzlast | null {
  const daten = pruefeSigniert(token, secret, "klick:");
  if (!daten || typeof daten !== "object") return null;
  const { z, n, m, a } = daten as { z?: unknown; n?: unknown; m?: unknown; a?: unknown };
  // Ohne relatives Ziel ist das Token wertlos. Gehärtet wird es anschliessend
  // ohnehin mit `sicheresZiel` (in `werteKlickAus`, dem einzigen Aufrufer im
  // Produktivpfad) — die Prüfung hier ist der zweite Boden, damit auch ein
  // KÜNFTIGER Aufrufer, der `pruefeKlickToken` direkt benutzt und die Härtung
  // vergisst, kein protokoll-relatives Ziel in die Hand bekommt:
  //   `//evil.example`  → gültiger Pfad-Anfang, führt aber auf eine fremde Domain
  //   `/\evil.example`  → mancher Browser liest den Backslash wie einen Slash
  // Ein automatischer Prüfer hat genau hier angeschlagen, weil er die Kette bis
  // `sicheresZiel` nicht sah. Der Befund war falsch, die Lücke im TYP aber echt.
  if (typeof z !== "string" || !z.startsWith("/")) return null;
  if (z.startsWith("//") || z.startsWith("/\\")) return null;
  return {
    ziel: z,
    nutzer: typeof n === "string" && n ? n : null,
    mail: typeof m === "string" ? m : "",
    aboArt: typeof a === "string" && (ABO_ARTEN as readonly string[]).includes(a) ? (a as AboArt) : null,
  };
}
