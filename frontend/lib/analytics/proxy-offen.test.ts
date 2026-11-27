// Hält fest, welche Pfade ohne Anmeldung erreichbar sind.
//
// Der Test liest `proxy.ts` als QUELLTEXT, statt die Liste zu importieren:
// `proxy.ts` ist eine Next-Proxy-Datei und zieht `next/server` mit, und die
// OFFEN-Liste ist bewusst nicht exportiert (sie ist eine interne Entscheidung
// dieser einen Datei). Ein Quelltext-Abgleich ist hier die kleinere Kopplung
// als ein Umbau der Datei, die den gesamten Zugang der App bewacht.
import { describe, it, expect } from "vitest";
import { readFileSync } from "fs";
import { join } from "path";

const PROXY = readFileSync(join(__dirname, "..", "..", "proxy.ts"), "utf8");
const roh = PROXY.slice(
  PROXY.indexOf("const OFFEN = ["),
  PROXY.indexOf("]", PROXY.indexOf("const OFFEN = [")),
);
// Kommentarzeilen abziehen: im Block steht ausdrücklich, was dort NICHT
// hingehört, und ein reiner Textvergleich würde genau daran hängenbleiben.
const OFFEN_BLOCK = roh
  .split("\n")
  .filter((z) => !z.trim().startsWith("//"))
  .join("\n");

describe("OFFEN-Liste des Proxys", () => {
  it("lässt /api/klick ohne Anmeldung durch", () => {
    // Der Klick aus einer Alert-Mail muss den Zwischenstopp erreichen; erst
    // sein Redirect-Ziel läuft dann in die Anmeldung samt next=-Rücksprung.
    expect(OFFEN_BLOCK).toContain("'/api/klick'");
  });

  it("lässt die Rückmeldung aus der Storyalarm-Mail ohne Anmeldung durch, aber nicht den Zustand", () => {
    // Die Mail antwortet ohne Login; der persönliche Zustand selbst
    // (/api/storyalarm/mein) und die Fundseite bleiben hinter dem Gate.
    expect(OFFEN_BLOCK).toContain("'/api/storyalarm/rueckmeldung'");
    expect(OFFEN_BLOCK).not.toContain("/api/storyalarm/mein");
    expect(OFFEN_BLOCK).not.toContain("'/storyalarm");
  });

  it("lässt /api/nutzung/kennung NICHT ohne Anmeldung durch", () => {
    // Die Route gibt das Pseudonym des Angemeldeten heraus. Ohne Session gibt
    // es niemanden, dessen Pseudonym sie ausstellen könnte.
    expect(OFFEN_BLOCK).not.toContain("kennung");
    expect(OFFEN_BLOCK).not.toContain("/api/nutzung");
  });

  it("hält /statistik weiterhin hinter dem Passwort-Gate", () => {
    expect(PROXY).toContain("const NUR_MIT_PASSWORT = ['/feedback', '/statistik'");
    // Prefix-Match: /statistik/protokoll erbt das Gate, ohne eigenen Eintrag.
    expect(PROXY).toContain("pathname.startsWith(`${p}/`)");
  });
});

describe("Abweisungen des Proxys", () => {
  it("gibt JEDER Abweisung ein no-store mit", () => {
    // Eine Abweisung hängt am Cookie, trägt aber kein `Vary: Cookie`. Ohne
    // no-store kann ein Browser-, CDN- oder Firmen-Proxy-Cache sie für die URL
    // merken und danach auch Angemeldeten die Umleitung auf /anmelden
    // vorsetzen. Aufgefallen ist das erst, als `/explorer` eine
    // Cache-Control-Regel bekam (next.config.ts): `headers()` kennt den
    // Statuscode nicht und beschriftete auch die 307 mit `public, max-age=300`.
    expect(PROXY).toContain("res.headers.set('Cache-Control', 'no-store')");
    // Alle vier Abweisungen (2 Redirects, 2 × 401) müssen durch den Helfer.
    const abweisungen = PROXY.match(/nichtSpeichern\(/g) ?? [];
    expect(abweisungen.length).toBe(4); // 2 Redirects + 2 × 401
  });

  it("beschriftet den Durchlass NICHT — der gehört der Seite", () => {
    // `NextResponse.next()` darf keine Frist bekommen, sonst überschriebe der
    // Proxy die Cache-Regeln aller Seiten.
    expect(PROXY).toContain("return NextResponse.next()");
    expect(PROXY).not.toContain("nichtSpeichern(NextResponse.next())");
  });
});
