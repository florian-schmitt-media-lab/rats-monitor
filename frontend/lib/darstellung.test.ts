import { describe, it, expect } from "vitest";
import { THEME_STORAGE_KEY } from "./theme";
import { TEXTGROESSE_STORAGE_KEY } from "./textgroesse";
import { gleicheDarstellungAb, kopfScript, type DarstellungTeil } from "./darstellung";

/**
 * Führt das Head-Script so aus, wie der Browser es beim HTML-Parsen tut — nur
 * mit gestubbtem localStorage und <html>. Liefert die gesetzten Attribute.
 */
function fuehreKopfScriptAus(gespeichert: Record<string, string> | "wirft") {
  const attribute: Record<string, string> = {};
  const localStorage = {
    getItem(key: string) {
      if (gespeichert === "wirft") throw new Error("SecurityError");
      return gespeichert[key] ?? null;
    },
  };
  const document = {
    documentElement: {
      setAttribute(name: string, value: string) {
        attribute[name] = value;
      },
    },
  };
  new Function("localStorage", "document", kopfScript())(localStorage, document);
  return attribute;
}

describe("kopfScript — Ansicht vor dem ersten Paint", () => {
  it("setzt gespeichertes Farbschema und gespeicherte Textgröße", () => {
    expect(
      fuehreKopfScriptAus({
        [THEME_STORAGE_KEY]: "dark",
        [TEXTGROESSE_STORAGE_KEY]: "sehr-gross",
      })
    ).toEqual({ "data-theme": "dark", "data-textgroesse": "sehr-gross" });
  });

  it("setzt für die Standardwerte kein Attribut", () => {
    expect(
      fuehreKopfScriptAus({
        [THEME_STORAGE_KEY]: "auto",
        [TEXTGROESSE_STORAGE_KEY]: "normal",
      })
    ).toEqual({});
  });

  it("übernimmt keine unbekannten Werte ins DOM", () => {
    expect(
      fuehreKopfScriptAus({
        [THEME_STORAGE_KEY]: "neon",
        [TEXTGROESSE_STORAGE_KEY]: "riesig",
      })
    ).toEqual({});
  });

  it("bricht nicht ab, wenn localStorage wirft (Privatmodus)", () => {
    expect(fuehreKopfScriptAus("wirft")).toEqual({});
  });
});

describe("gleicheDarstellungAb — Konto gegen Gerät", () => {
  const leer: DarstellungTeil = { theme: null, textgroesse: null };
  const nieBeruehrt = { theme: false, textgroesse: false };

  it("das Konto gewinnt gegen einen abweichenden Gerätewert", () => {
    expect(
      gleicheDarstellungAb(
        { theme: "dark", textgroesse: "gross" },
        { theme: "light", textgroesse: "kleiner" },
        nieBeruehrt
      )
    ).toEqual({ wirksam: { theme: "dark", textgroesse: "gross" }, hochladen: false });
  });

  it("ein leeres Konto übernimmt die Gerätewahl und lädt sie hoch", () => {
    expect(
      gleicheDarstellungAb(leer, { theme: "dark", textgroesse: null }, nieBeruehrt)
    ).toEqual({ wirksam: { theme: "dark", textgroesse: null }, hochladen: true });
  });

  it("ohne Wahl auf beiden Seiten bleibt alles leer und nichts wird geschrieben", () => {
    expect(gleicheDarstellungAb(leer, leer, nieBeruehrt)).toEqual({
      wirksam: leer,
      hochladen: false,
    });
  });

  it("eine Wahl aus dieser Sitzung schlägt den später eintreffenden Kontowert", () => {
    // Wer vor der Antwort von /api/preferences schon „Sehr groß" geklickt hat,
    // darf nicht auf den alten Kontowert zurückspringen.
    expect(
      gleicheDarstellungAb(
        { theme: "light", textgroesse: "normal" },
        { theme: "light", textgroesse: "sehr-gross" },
        { theme: false, textgroesse: true }
      )
    ).toEqual({ wirksam: { theme: "light", textgroesse: "sehr-gross" }, hochladen: false });
  });

  it("gleicht die beiden Achsen unabhängig voneinander ab", () => {
    expect(
      gleicheDarstellungAb(
        { theme: "dark", textgroesse: null },
        { theme: "light", textgroesse: "gross" },
        nieBeruehrt
      )
    ).toEqual({ wirksam: { theme: "dark", textgroesse: "gross" }, hochladen: true });
  });
});
