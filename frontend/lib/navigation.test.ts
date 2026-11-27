import { describe, expect, it } from "vitest";
import { istAktiv, NAV_BEREICHE, zeigtKopfleiste } from "./navigation";

describe("NAV_BEREICHE", () => {
  it("führt die fünf Bereiche in der Reihenfolge des Entwurfs", () => {
    // „Frag den Ratsmonitor" ist seit 2026-09-29 raus: ein Eintrag, der
    // nirgendwohin führt, drängte die echten Bereiche zusammen
    // (mockups/heute-luft-varianten.html, Variante A).
    expect(NAV_BEREICHE.map((b) => b.label)).toEqual([
      "Heute",
      "Explorer",
      "Storyalarm",
      "Abos",
      "Mandatsträger",
    ]);
  });

  it("führt den Storyalarm mit der Sirene zwischen Explorer und Abos", () => {
    // mockups/src/storyalarm/designziel.md: Reiter oben, Icon Lucide `siren`.
    const sa = NAV_BEREICHE.find((b) => b.label === "Storyalarm");
    expect(sa?.href).toBe("/storyalarm");
    expect(sa?.icon).toBe("siren");
  });

  it("führt „Abos“ auf /abos mit der Glocke, „Meine Themen“ ist darin aufgegangen", () => {
    // Hick, Occam: ein Reiter für Gremien, Themen und Personen statt eines
    // fünften Bereichs neben „Meine Themen" (mockups/src/gremien-abos/variante-G.html).
    const abos = NAV_BEREICHE.find((b) => b.label === "Abos");
    expect(abos?.href).toBe("/abos");
    expect(abos?.icon).toBe("bell-ring");
  });
});

describe("istAktiv", () => {
  it("markiert Heute nur auf der Startseite, nicht auf jeder Unterseite", () => {
    expect(istAktiv("/", "/")).toBe(true);
    expect(istAktiv("/", "/explorer")).toBe(false);
    expect(istAktiv("/", "/personen")).toBe(false);
  });

  it("hält Mandatsträger auch im Personendossier hervorgehoben", () => {
    expect(istAktiv("/personen", "/personen")).toBe(true);
    expect(istAktiv("/personen", "/person/p-4711")).toBe(true);
    // Das Gremienprofil haengt am selben Bereich: man kommt aus der
    // Dossier-Tabelle dorthin, nicht aus dem Explorer.
    expect(istAktiv("/personen", "/gremium/musterstadt/gr_1")).toBe(true);
  });

  it("hält Abos auf dem Anlege-Bildschirm eines Themas hervorgehoben", () => {
    // Der Anlege-Flow liegt seit 2026-08-13 auf einer eigenen Adresse, seit
    // 2026-10 unter dem Bereich „Abos". Ohne diesen Fall verlöre die
    // Kopfleiste dort ihre Markierung, obwohl man den Bereich nicht verlassen hat.
    expect(istAktiv("/abos", "/abos")).toBe(true);
    expect(istAktiv("/abos", "/themen-monitoring/neu")).toBe(true);
    expect(istAktiv("/abos", "/explorer")).toBe(false);
  });

  it("hält den Explorer auf der Vorlagen-Detailseite hervorgehoben", () => {
    // Der Einstieg kommt oft aus einer Abo-Mail, also ohne History. Die
    // Kopfleiste muss von sich aus zeigen, wo man gelandet ist.
    expect(istAktiv("/explorer", "/vorlage/bersenbrueck/6389")).toBe(true);
    expect(istAktiv("/explorer", "/sitzung/melle/123")).toBe(true);
  });
});

describe("istAktiv – Storyalarm", () => {
  it("hält den Storyalarm auf der Fundseite hervorgehoben", () => {
    expect(istAktiv("/storyalarm", "/storyalarm")).toBe(true);
    expect(istAktiv("/storyalarm", "/storyalarm/f-3a9c1e0b7d42")).toBe(true);
    expect(istAktiv("/explorer", "/storyalarm/f-3a9c1e0b7d42")).toBe(false);
  });
});

describe("zeigtKopfleiste", () => {
  it("trägt die Bereichs-Navigation auf den vier Bereichen", () => {
    expect(zeigtKopfleiste("/")).toBe(true);
    expect(zeigtKopfleiste("/explorer")).toBe(true);
    expect(zeigtKopfleiste("/abos")).toBe(true);
    expect(zeigtKopfleiste("/personen")).toBe(true);
    expect(zeigtKopfleiste("/person/p-1")).toBe(true);
    expect(zeigtKopfleiste("/vorlage/bersenbrueck/6389")).toBe(true);
  });

  it("lässt sie weg, wo eine eigene Werkzeugleiste oder ein Gate steht", () => {
    // Der PDF-Viewer hat seine eigene klebende Leiste; Login, Feedback-Admin
    // und Statistik liegen hinter dem Passwort-Gate und sind kein Bereich.
    expect(zeigtKopfleiste("/pdf")).toBe(false);
    expect(zeigtKopfleiste("/login")).toBe(false);
    expect(zeigtKopfleiste("/feedback")).toBe(false);
    expect(zeigtKopfleiste("/statistik")).toBe(false);
  });

  it("lässt sie auf der Anmeldeseite weg", () => {
    // /anmelden ist die einzige Seite ohne Konto — eine Navigation in Bereiche,
    // die man von dort aus gar nicht betreten kann, wäre eine Sackgasse.
    expect(zeigtKopfleiste("/anmelden")).toBe(false);
  });
});

describe("Bearbeiten-Bildschirm eines Themas", () => {
  it("markiert „Abos“", () => {
    // `istAktiv` vergleicht ausdrücklich kein Präfix, die Markierung hängt
    // allein an NEBENPFADE.
    expect(istAktiv("/abos", "/themen-monitoring/abo_k3f9/bearbeiten")).toBe(true);
  });
});
