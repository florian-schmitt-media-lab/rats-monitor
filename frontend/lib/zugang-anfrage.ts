// Zugangsanfragen: wer sich mit einer nicht freigeschalteten Adresse anmelden
// wollte. Der Login-Callback vermerkt jeden abgewiesenen Versuch hier, der Betreiber
// bekommt beim ersten eine Mail mit Freischalt-Knopf, und die Freischaltung
// benachrichtigt alle Wartenden (app/api/zugang/freischalten/route.ts).
//
// Reine Logik ohne I/O. Der Stand liegt als EIN Objekt im privaten Bucket
// (zugang/anfragen.json, lib/zugang-store.ts): Dedupe je Adresse, Drossel je
// Domain und „alle Wartenden dieser Domain" sind dann ein einziger Read.

export type Anfrage = {
  domain: string;
  /** Google-Anzeigename, nur für die Mail an den Betreiber. */
  name: string;
  freemail: boolean;
  erster: string;
  letzter: string;
  versuche: number;
  /** Mail an den Betreiber ist raus (bzw. reserviert: der Write ist die Sperre). */
  gemeldet_am?: string;
  /** Freischalt-Mail an die Person ist raus. */
  benachrichtigt_am?: string;
  /** Ein Lauf versendet gerade die Freischalt-Mail (Sperre gegen Doppelversand, verfällt). */
  benachrichtigung_laeuft?: string;
};

export type Anfragen = { v: 1; adressen: Record<string, Anfrage> };

export const LEER: Anfragen = { v: 1, adressen: {} };

/** Missbrauchsbremse: darüber kommt keine neue Adresse mehr dazu. */
export const MAX_ANFRAGEN = 2_000;

const TAG_MS = 24 * 60 * 60 * 1000;
/** So lange gilt der Freischalt-Link; danach meldet ein neuer Versuch erneut. */
export const ERNEUT_MELDEN_NACH_MS = 30 * TAG_MS;

/** Private Postfächer: eine Domain-Freischaltung gibt es für sie nie. */
const FREEMAIL = new Set([
  "gmail.com", "googlemail.com", "web.de", "gmx.de", "gmx.net", "gmx.at", "gmx.ch",
  "t-online.de", "outlook.com", "outlook.de", "hotmail.com", "hotmail.de", "live.de",
  "live.com", "icloud.com", "me.com", "mac.com", "yahoo.de", "yahoo.com", "freenet.de",
  "posteo.de", "mailbox.org", "mail.de", "aol.com", "aol.de", "proton.me", "protonmail.com",
  "arcor.de", "online.de", "vodafone.de",
]);

export function istFreemail(domain: string): boolean {
  return FREEMAIL.has(domain);
}

const DOMAIN_RE = /^(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$/;

/** Eine kleingeschriebene ASCII-Domain mit mindestens einem Punkt. */
export function istDomain(s: unknown): s is string {
  return typeof s === "string" && DOMAIN_RE.test(s);
}

export function normiere(email: string): string {
  return email.trim().toLowerCase();
}

export function domainVon(email: string): string {
  const e = normiere(email);
  const at = e.lastIndexOf("@");
  return at < 0 ? "" : e.slice(at + 1);
}

/** Liest den gespeicherten Stand. Fehlt er, leer; eine fremde Form wirft (nie still überschreiben). */
export function parseAnfragen(raw: unknown): Anfragen {
  if (raw == null) return LEER;
  const r = raw as { v?: unknown; adressen?: unknown };
  if (r.v !== 1 || !r.adressen || typeof r.adressen !== "object" || Array.isArray(r.adressen)) {
    throw new Error("zugang/anfragen.json: unbekannte Form");
  }
  return { v: 1, adressen: r.adressen as Record<string, Anfrage> };
}

export type Versuch = {
  stand: Anfragen;
  /** Soll der Betreiber jetzt eine Mail bekommen? */
  mailen: boolean;
  grund: "erste" | "erneut" | "schon_gemeldet";
};

/**
 * Vermerkt einen abgewiesenen Login. Gemailt wird beim ersten Versuch einer
 * Adresse und wieder, wenn die letzte Meldung länger als 30 Tage zurückliegt.
 * Bewusst ohne Drossel je Domain: eine gedrosselte Adresse wartete unsichtbar,
 * obwohl ihr die Anmeldeseite eine Mail verspricht; Flut verhindert schon, dass
 * jede Adresse ein echtes Google-Konto braucht. `gemeldet_am` steht sofort im Stand:
 * der Write ist die Sperre gegen eine doppelte Mail. null = nichts zu
 * schreiben (keine Adresse, oder die Obergrenze ist erreicht).
 */
export function vermerkeVersuch(
  stand: Anfragen,
  v: { email: string; name: string; jetzt: string },
): Versuch | null {
  const email = normiere(v.email);
  const domain = domainVon(email);
  if (!domain) return null;
  const alt = stand.adressen[email];
  if (!alt && Object.keys(stand.adressen).length >= MAX_ANFRAGEN) return null;

  const jetztMs = Date.parse(v.jetzt);
  const vor = (iso: string | undefined) => (iso ? jetztMs - Date.parse(iso) : Infinity);

  const grund: Versuch["grund"] =
    vor(alt?.gemeldet_am) < ERNEUT_MELDEN_NACH_MS ? "schon_gemeldet" : alt?.gemeldet_am ? "erneut" : "erste";
  const mailen = grund !== "schon_gemeldet";

  const neu: Anfrage = {
    domain,
    name: v.name || alt?.name || "",
    freemail: istFreemail(domain),
    erster: alt?.erster ?? v.jetzt,
    letzter: v.jetzt,
    versuche: (alt?.versuche ?? 0) + 1,
    ...(alt?.gemeldet_am ? { gemeldet_am: alt.gemeldet_am } : {}),
    ...(alt?.benachrichtigt_am ? { benachrichtigt_am: alt.benachrichtigt_am } : {}),
    ...(mailen ? { gemeldet_am: v.jetzt } : {}),
  };
  return { stand: { v: 1, adressen: { ...stand.adressen, [email]: neu } }, mailen, grund };
}

export type FreigabeArt = "domain" | "adresse";
export type Wartend = Anfrage & { email: string };

/**
 * So lange sperrt ein laufender Versand die Adresse. Bricht der Lauf ab
 * (Instanz eingefroren, Zeitlimit), wartet die Person danach wieder: lieber
 * eine verspätete Mail als eine verlorene.
 */
export const VERSAND_SPERRE_MS = 10 * 60 * 1000;

/** Wer auf diese Freigabe wartet und noch keine Freischalt-Mail bekommen hat. */
export function wartende(
  stand: Anfragen,
  f: { art: FreigabeArt; wert: string },
  jetztMs: number = Date.now(),
): Wartend[] {
  const wert = normiere(f.wert);
  const gesperrt = (a: Anfrage) =>
    Boolean(a.benachrichtigung_laeuft) && jetztMs - Date.parse(a.benachrichtigung_laeuft!) < VERSAND_SPERRE_MS;
  return Object.entries(stand.adressen)
    .filter(
      ([e, a]) =>
        !a.benachrichtigt_am && !gesperrt(a) && (f.art === "domain" ? a.domain === wert : e === wert),
    )
    .map(([email, a]) => ({ ...a, email }))
    .sort((a, b) => a.email.localeCompare(b.email));
}

/** Sperrt die Adressen für den laufenden Versand. */
export function reserviereVersand(stand: Anfragen, emails: string[], jetzt: string): Anfragen {
  const adressen = { ...stand.adressen };
  for (const e of emails.map(normiere)) {
    if (adressen[e]) adressen[e] = { ...adressen[e], benachrichtigung_laeuft: jetzt };
  }
  return { v: 1, adressen };
}

/** Schließt den Versand ab: Erreichte gelten als benachrichtigt, die Sperre dieses Laufs fällt für alle. */
export function schliesseVersandAb(stand: Anfragen, lauf: string, erreicht: string[], jetzt: string): Anfragen {
  const adressen = { ...stand.adressen };
  const ok = new Set(erreicht.map(normiere));
  for (const [e, a] of Object.entries(adressen)) {
    if (a.benachrichtigung_laeuft !== lauf) continue;
    const { benachrichtigung_laeuft: _weg, ...rest } = a;
    adressen[e] = ok.has(e) ? { ...rest, benachrichtigt_am: jetzt } : rest;
  }
  return { v: 1, adressen };
}

/** Setzt `benachrichtigt_am` für die genannten Adressen, sonst unverändert. */
export function markiereBenachrichtigt(stand: Anfragen, emails: string[], jetzt: string): Anfragen {
  const adressen = { ...stand.adressen };
  for (const e of emails.map(normiere)) {
    if (adressen[e]) adressen[e] = { ...adressen[e], benachrichtigt_am: jetzt };
  }
  return { v: 1, adressen };
}

// --- Cookie für die Anmeldeseite --------------------------------------------
// Der Callback gibt der Anmeldeseite die Domain mit, damit sie sagen kann,
// WELCHE nicht freigeschaltet ist. Nur die Domain, nie die Adresse (PII); sie
// steuert lediglich den Text, den die Person über ihre eigene Domain liest.

export const ABGELEHNT_COOKIE = "rm_abgelehnt";

export function abgelehntCookieWert(domain: string): string {
  return domain;
}

export function parseAbgelehntCookie(
  wert: string | undefined | null,
): { domain: string; freemail: boolean } | null {
  if (!istDomain(wert)) return null;
  return { domain: wert, freemail: istFreemail(wert) };
}
