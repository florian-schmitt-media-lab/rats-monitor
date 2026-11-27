// Session Replay zeichnet den sichtbaren Text der Seite auf. Stehen dort Name
// oder Adresse des Angemeldeten, liegen sie bei PostHog neben dem Pseudonym,
// und das Pseudonym ist wertlos (Gegenlesen 2026-09-23). `maskAllInputs` deckt
// nur Eingabefelder ab; alles andere trägt die Klasse `PRIVAT`
// (`ph-no-capture`), die Replay UND Autocapture ausblenden.
import { describe, it, expect } from "vitest";
import { readFileSync, readdirSync, statSync } from "fs";
import { join } from "path";
import { PRIVAT } from "./posthog-config";

const APP = join(__dirname, "..", "..", "app");

function tsxDateien(dir: string): string[] {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    if (statSync(p).isDirectory()) return n === "api" ? [] : tsxDateien(p);
    return p.endsWith(".tsx") ? [p] : [];
  });
}

// JSX, das Name oder Adresse des Angemeldeten als Text oder Attribut ausgibt.
// `value={email}` fehlt bewusst: Eingabefelder maskiert `maskAllInputs`.
const MUSTER = /\{session\??\.(email|name)\}|\{email\}|title=\{`\$\{session|begruessung\([^)]*session/;

describe("Replay-Privatsphäre", () => {
  it("PRIVAT ist die Klasse, die posthog-js ausblendet", () => {
    expect(PRIVAT).toBe("ph-no-capture");
  });

  it("jede Ausgabe von Name oder Adresse trägt PRIVAT", () => {
    const offen: string[] = [];
    for (const datei of tsxDateien(APP)) {
      const zeilen = readFileSync(datei, "utf8").split("\n");
      zeilen.forEach((z, i) => {
        if (!MUSTER.test(z) || /value=\{email\}/.test(z)) return;
        const umfeld = zeilen.slice(Math.max(0, i - 2), i + 1).join("\n");
        if (!umfeld.includes("PRIVAT")) offen.push(`${datei.split("/app/")[1]}:${i + 1}`);
      });
    }
    expect(offen).toEqual([]);
  });

  // Der Kalender-Link trägt die Mailadresse im href (`authuser`, damit der
  // Termin im Redaktionskonto landet). Autocapture nimmt href-Attribute mit,
  // deshalb muss der Link PRIVAT tragen, auch wenn keine Zeile oben die
  // Adresse als Text ausgibt.
  it("jeder Link mit authuser trägt PRIVAT", () => {
    const offen = tsxDateien(APP)
      .filter((d) => {
        const text = readFileSync(d, "utf8");
        return /authuser/.test(text) && !text.includes("PRIVAT");
      })
      .map((d) => d.split("/app/")[1]);
    expect(offen).toEqual([]);
  });
});
