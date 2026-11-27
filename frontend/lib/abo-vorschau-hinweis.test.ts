import { describe, it, expect } from "vitest";
import { normalisiereEntwurf, type EntwurfAntwort } from "./abo";
import { vorschauEinordnung } from "./abo-vorschau-hinweis";

// Ein Treffer genügt als Platzhalter: gezählt wird nur die Länge der Liste.
function treffer(n: number) {
  return Array.from({ length: n }, (_, i) => ({ id: `t${i}`, betreff: `Dokument ${i}` }));
}

function entwurf(teil: {
  treffer: number;
  gefiltert: number;
  geprueft: number;
  satz?: string;
  any_of?: string[][];
  orte?: string[];
  slugs?: string[];
}): EntwurfAntwort {
  return normalisiereEntwurf({
    regel: {
      titel: "Thema",
      satz: teil.satz ?? "Radwege",
      any_of: teil.any_of ?? [["radweg", "radverkehr"]],
      orte: teil.orte ?? [],
      slugs: teil.slugs ?? [],
    },
    vorschau: treffer(teil.treffer),
    knapp_daneben: [],
    kandidaten: teil.gefiltert,
    gefiltert: teil.gefiltert,
    geprueft: teil.geprueft,
    dauer_ms: 1000,
  });
}

describe("vorschauEinordnung: breites Thema", () => {
  it("nennt bei vollem Deckel „mindestens 20“ statt einer scheinbar exakten 20", () => {
    // „Radwege“: 395 Dokumente nach der Regel, die 20 geprüften passen alle.
    const e = vorschauEinordnung(entwurf({ treffer: 20, gefiltert: 395, geprueft: 20 }));
    expect(e.ueberschrift).toBe("Vorschau: mindestens 20 Treffer");
    expect(e.hinweis?.art).toBe("breit");
    expect(e.hinweis?.text).toContain("sehr breit");
    expect(e.hinweis?.text).toContain("395");
  });

  it("schlägt ohne Ortsbezug einen Ort zum Eingrenzen vor", () => {
    const e = vorschauEinordnung(entwurf({ treffer: 20, gefiltert: 395, geprueft: 20 }));
    expect(e.hinweis?.text).toMatch(/mit einem Ort oder einem zweiten Begriff/);
  });

  it("schlägt mit schon gesetztem Ort nur noch einen zweiten Begriff vor", () => {
    // „Soziales Musterstadt“: Ort steht schon in der Regel, das Thema ist trotzdem zu breit.
    const e = vorschauEinordnung(
      entwurf({ treffer: 20, gefiltert: 322, geprueft: 20, orte: ["musterstadt"], slugs: ["musterstadt"] })
    );
    expect(e.hinweis?.text).not.toMatch(/mit einem Ort/);
    expect(e.hinweis?.text).toMatch(/zweiten Begriff/);
  });

  it("gilt auch als breit, wenn fast alle geprüften passen und viele ungeprüft bleiben", () => {
    // „Grünzüge in Musterstadt“: 16 von 20 geprüften, 282 nach der Regel.
    const e = vorschauEinordnung(entwurf({ treffer: 16, gefiltert: 282, geprueft: 20 }));
    expect(e.ueberschrift).toBe("Vorschau: 16 Treffer unter den 20 relevantesten");
    expect(e.hinweis?.art).toBe("breit");
    expect(e.hinweis?.text).toContain("nur die 20 relevantesten");
  });

  it("gilt als breit, wenn wenige der geprüften passen, hochgerechnet aber über hundert", () => {
    // Browser-Abnahme „Radwege“: 8 von 20 geprüften, 399 nach der Regel,
    // hochgerechnet rund 160 passende Dokumente.
    const e = vorschauEinordnung(entwurf({ treffer: 8, gefiltert: 399, geprueft: 20 }));
    expect(e.ueberschrift).toBe("Vorschau: 8 Treffer unter den 20 relevantesten");
    expect(e.hinweis?.art).toBe("breit");
    expect(e.hinweis?.text).toContain(
      "Die Regel findet 399 Dokumente, geprüft wurden nur die 20 relevantesten, davon passen 8."
    );
    expect(e.hinweis?.text).toMatch(/mit einem Ort oder einem zweiten Begriff/);
  });

  it("nennt einen einzelnen passenden Treffer im Singular", () => {
    const e = vorschauEinordnung(entwurf({ treffer: 1, gefiltert: 2400, geprueft: 20 }));
    expect(e.hinweis?.text).toContain("davon passt 1.");
  });

  it("ist ohne Deckel nicht breit, auch bei vielen Treffern", () => {
    // Alle Dokumente der Regel sind geprüft: die Zahl ist vollständig.
    const e = vorschauEinordnung(entwurf({ treffer: 18, gefiltert: 18, geprueft: 18 }));
    expect(e.ueberschrift).toBe("Vorschau: 18 Treffer");
    expect(e.hinweis).toBeNull();
  });

  it("ist bei wenigen passenden unter vielen geprüften nicht breit", () => {
    const e = vorschauEinordnung(entwurf({ treffer: 7, gefiltert: 90, geprueft: 20 }));
    expect(e.hinweis).toBeNull();
  });
});

describe("vorschauEinordnung: enges oder leeres Ergebnis", () => {
  it("gibt bei einem Treffer einen Hinweis zum Umformulieren", () => {
    const e = vorschauEinordnung(entwurf({ treffer: 1, gefiltert: 299, geprueft: 20 }));
    expect(e.ueberschrift).toBe("Vorschau: 1 Treffer unter den 20 relevantesten");
    expect(e.hinweis?.art).toBe("eng");
    expect(e.hinweis?.text).toMatch(/weniger oder anderen Worten/);
  });

  it("gibt auch bei null Treffern den Hinweis", () => {
    const e = vorschauEinordnung(entwurf({ treffer: 0, gefiltert: 251, geprueft: 20 }));
    expect(e.hinweis?.art).toBe("eng");
  });

  it("gibt bei drei Treffern keinen Hinweis", () => {
    const e = vorschauEinordnung(entwurf({ treffer: 3, gefiltert: 3, geprueft: 3 }));
    expect(e.hinweis).toBeNull();
    expect(e.explorer).toBeNull();
  });

  it("verweist auf die Explorer-Suche mit dem Wort des Redakteurs, nicht mit dem Wortstamm", () => {
    const e = vorschauEinordnung(
      entwurf({
        treffer: 2,
        gefiltert: 27,
        geprueft: 20,
        satz: "Alles zum geplanten Lindenviertel in Ahornfeld.",
        any_of: [["quartier", "stadtteil", "lindenviert", "bebauungsplan"]],
      })
    );
    expect(e.explorer?.begriff).toBe("Lindenviertel");
    expect(e.explorer?.href).toBe("/explorer?q=Lindenviertel");
  });

  it("nimmt bei einer Frage den Gegenstand, nicht das Satzzeichen", () => {
    const e = vorschauEinordnung(
      entwurf({
        treffer: 0,
        gefiltert: 251,
        geprueft: 20,
        satz: "was passiert mit dem jugend-freizeit-haus in ahornfeld?",
        any_of: [["gebäud", "nutzun", "abriss", "freizeit-haus", "jugend-freizeit"]],
      })
    );
    expect(e.explorer?.begriff).toBe("jugend-freizeit-haus");
    expect(e.explorer?.href).toBe("/explorer?q=jugend-freizeit-haus");
  });

  it("nimmt unter mehreren Begriffen aus dem Satz den längsten", () => {
    const e = vorschauEinordnung(
      entwurf({
        treffer: 1,
        gefiltert: 40,
        geprueft: 20,
        satz: "Sanierung der Grundschule Am Lindenhain",
        any_of: [["sanier", "grundschul"]],
      })
    );
    expect(e.explorer?.begriff).toBe("Grundschule");
  });

  it("verlinkt nichts, wenn kein Suchbegriff im Satz steht", () => {
    // Lieber kein Link als ein geratener Oberbegriff.
    const e = vorschauEinordnung(
      entwurf({
        treffer: 1,
        gefiltert: 40,
        geprueft: 20,
        satz: "Was macht die Stadt gegen Hitze?",
        any_of: [["klimaanpass", "hitzeschutz"]],
      })
    );
    expect(e.explorer).toBeNull();
    expect(e.hinweis?.art).toBe("eng");
  });
});
