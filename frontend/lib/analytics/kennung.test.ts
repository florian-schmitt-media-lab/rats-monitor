// Golden-Vektor-Test der Zwillings-Implementierung. DIESELBEN Werte stehen in
// `test_analytics_pseudonym.py` (Repo-Root). Wer eine Seite ändert, sieht die
// andere rot werden — das ist der einzige Mechanismus, der die beiden Sprachen
// deckungsgleich hält (Muster: Golden-Token-Test `abo-token`).
import { describe, it, expect } from "vitest";
import { pseudonym, signiereKennung, pruefeKennung } from "./kennung";

const SECRET = "testgeheimnis-0123456789abcdef";
const EMAIL = "a.muster@redaktion.example";

describe("pseudonym", () => {
  it("liefert den Golden-Hash der Python-Seite", () => {
    expect(pseudonym(EMAIL, SECRET)).toBe("0cc7e39bd5398a93");
  });

  it("normiert wie abo_auth.normiere", () => {
    expect(pseudonym("  A.Muster@redaktion.example ", SECRET)).toBe(pseudonym(EMAIL, SECRET));
  });

  it("gibt ohne Secret oder ohne Adresse null — nie die Klartext-Adresse", () => {
    expect(pseudonym(EMAIL, "")).toBeNull();
    expect(pseudonym("", SECRET)).toBeNull();
  });
});

describe("Such-Kennung", () => {
  it("übersteht Signieren und Prüfen", () => {
    const p = pseudonym(EMAIL, SECRET)!;
    const k = signiereKennung(p, 2_000_000_000_000, SECRET);
    expect(pruefeKennung(k, SECRET, 1_000_000_000_000)).toBe(p);
  });

  it("gilt nach Ablauf nicht mehr", () => {
    const k = signiereKennung("abc", 1_000_000, SECRET);
    expect(pruefeKennung(k, SECRET, 1_000_001)).toBeNull();
  });

  it("gilt ohne Secret nicht", () => {
    const k = signiereKennung("abc", 2_000_000_000_000, SECRET);
    expect(pruefeKennung(k, "", 1)).toBeNull();
  });

  it("nimmt kein Klick-Token an — die Domain-Präfixe trennen die Verwendungen", () => {
    // Von der Python-Seite signiertes Klick-Token (Golden aus klick-token.test.ts).
    const klick =
      "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzliZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQifQ.6YFbMbGvW2RIpzn4NQ9oXv9UC0eKbE6lnFWzQ5dGrC8";
    expect(pruefeKennung(klick, SECRET, 1)).toBeNull();
  });
});
