import { describe, it, expect } from "vitest";
import { readFileSync } from "node:fs";
import {
  klassifiziereFund,
  teileFunde,
  filtereNachKommunen,
  nachnameFuerSuche,
} from "./fundstellen";
import type { Hit } from "./fulltext-search";

// Minimaler Treffer wie ihn der Such-Service liefert; die Tests setzen nur die
// Felder, um die es geht.
function hit(teil: Partial<Hit>): Hit {
  return {
    id: 1,
    doc_id: null,
    slug: null,
    stadt: null,
    vorlagennummer: null,
    rolle: null,
    label: null,
    detail_url: null,
    pdf_view_url: null,
    gremium: null,
    sitzungsdatum: null,
    sitzung_id: null,
    snip: "",
    rank: -1,
    ...teil,
  };
}

describe("klassifiziereFund", () => {
  it("erkennt eine Anwesenheitsliste", () => {
    expect(
      klassifiziereFund("Anwesend: Meyer, Schulze, Probst …", "Probst")
    ).toBe("anwesenheit");
  });

  it("erkennt einen echten Satz als Inhalt", () => {
    expect(
      klassifiziereFund(
        "Frau Probst weist darauf hin, dass eine Verzögerung die Förderfähigkeit gefährden könne.",
        "Probst"
      )
    ).toBe("inhalt");
  });

  it("lässt ein finites Verb das Listen-Schlüsselwort schlagen", () => {
    expect(
      klassifiziereFund(
        "Herr Meyer bemängelt, dass die Anwesenheit nicht vollständig protokolliert wurde.",
        "Meyer"
      )
    ).toBe("inhalt");
  });

  // Snippet in der Form des Such-Service (Finanzausschuss): reine
  // Namensaufzählung ohne Schlüsselwort, mit den \x01/\x02-Markergrenzen.
  it("erkennt eine komma-getrennte Namensaufzählung ohne Schlüsselwort", () => {
    expect(
      klassifiziereFund(
        "…Seidel, Jens Kramer, Petra Kranz, Uwe Lorenzen, Doris Meyer zu Kampe…",
        "Meyer"
      )
    ).toBe("anwesenheit");
  });

  it("urteilt über den Text um den Namen herum, nicht über den ganzen Snippet", () => {
    const snippet =
      "Anwesend: Meyer, Schulze, Probst. Im weiteren Verlauf erläutert der " +
      "Bürgermeister ausführlich, dass die Sanierung der Schule in diesem Jahr nicht " +
      "mehr beginnen kann und die Mittel übertragen werden sollen.";
    expect(klassifiziereFund(snippet, "Meyer")).toBe("anwesenheit");
  });

  it("erkennt eine Entschuldigt-Zeile", () => {
    expect(
      klassifiziereFund("Entschuldigt: Frau Probst, Herr Meyer", "Probst")
    ).toBe("anwesenheit");
  });

  it("wertet einen kurzen Schnipsel im Zweifel als Inhalt", () => {
    expect(klassifiziereFund("…Neubau Meyer Straße…", "Meyer")).toBe("inhalt");
  });
});

describe("teileFunde", () => {
  it("trennt inhaltliche Treffer von Anwesenheitsnennungen und behält die Reihenfolge", () => {
    const treffer = [
      hit({ id: 1, snip: "Frau Probst berichtet über den Sachstand der Planung." }),
      hit({ id: 2, snip: "Anwesend: Meyer, Schulze, Probst, Kramer, Lange" }),
      hit({ id: 3, snip: "Die Vorsitzende Probst fragt nach dem Zeitplan." }),
    ];
    const { inhalt, anwesenheit } = teileFunde(treffer, "Probst");
    expect(inhalt.map((h) => h.id)).toEqual([1, 3]);
    expect(anwesenheit.map((h) => h.id)).toEqual([2]);
  });

  it("kommt mit einer leeren Trefferliste zurecht", () => {
    expect(teileFunde([], "Probst")).toEqual({ inhalt: [], anwesenheit: [] });
  });
});

describe("filtereNachKommunen", () => {
  const treffer = [
    hit({ id: 1, stadt: "Eichendorf" }),
    hit({ id: 2, stadt: "Melle" }),
    hit({ id: 3, stadt: "Samtgemeinde Lindental" }),
    hit({ id: 4, stadt: null }),
  ];

  it("behält nur Treffer aus den Kommunen der Person", () => {
    const raus = filtereNachKommunen(treffer, ["Eichendorf", "Samtgemeinde Lindental"]);
    expect(raus.map((h) => h.id)).toEqual([1, 3]);
  });

  it("lässt alles durch, wenn die Person keine Kommune führt", () => {
    expect(filtereNachKommunen(treffer, []).map((h) => h.id)).toEqual([1, 2, 3, 4]);
  });

  it("vergleicht unabhängig von Groß-/Kleinschreibung und Randleerzeichen", () => {
    expect(filtereNachKommunen(treffer, [" melle "]).map((h) => h.id)).toEqual([2]);
  });
});

describe("nachnameFuerSuche", () => {
  it("nimmt den gepflegten Nachnamen", () => {
    expect(nachnameFuerSuche("Probst", "Anja Probst")).toBe("Probst");
  });

  it("fällt auf das letzte Wort des Namens zurück", () => {
    expect(nachnameFuerSuche(null, "Anja Probst")).toBe("Probst");
  });

  it("liefert einen leeren Text, wenn nichts Verwertbares da ist", () => {
    expect(nachnameFuerSuche(null, "   ")).toBe("");
  });
});

// Die Heuristik existiert zweimal: hier und als fundstellen.py im Pipeline-Repo
// (der Abo-Dienst klassifiziert die Treffer eines Personen-Abos damit). Beide
// Seiten prüfen dieselbe Falldatei — sie ist der Wächter gegen ein stilles
// Auseinanderlaufen. Läuft ein Fall hier anders aus als drüben, meldete ein
// Personen-Abo per Mail, was das Dossier als bloße Anwesenheitsnennung
// einklappt (oder umgekehrt).
type Fall = {
  snippet: string;
  nachname: string;
  erwartet: "inhalt" | "anwesenheit";
  warum: string;
};

const faelle: Fall[] = JSON.parse(
  readFileSync(
    new URL("../../pipeline/tests/fixtures/fundstellen_faelle.json", import.meta.url),
    "utf8"
  )
);

describe("Gleichstand mit der Python-Seite", () => {
  it("kennt die geteilten Fälle", () => {
    expect(faelle.length).toBeGreaterThan(0);
  });

  for (const fall of faelle) {
    it(`${fall.snippet.slice(0, 40)} → ${fall.erwartet}`, () => {
      expect(
        klassifiziereFund(fall.snippet, fall.nachname),
        fall.warum
      ).toBe(fall.erwartet);
    });
  }
});
