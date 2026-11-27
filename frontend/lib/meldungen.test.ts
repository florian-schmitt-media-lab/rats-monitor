import { describe, expect, it } from "vitest";
import {
  KI_ETIKETT,
  istMeldungUngelesen,
  meldungsSchluessel,
  meldungsZiel,
  meldungsZusammenfassung,
} from "./meldungen";

describe("meldungsZiel", () => {
  it("führt bei einer Vorlage auf die Vorlagenseite", () => {
    expect(
      meldungsZiel({ id: "melle:VO/2026/118", art: "dokument" })
    ).toBe("/vorlage/melle/VO%2F2026%2F118");
  });

  it("führt bei einem Sitzungsdokument auf die Sitzungsseite", () => {
    // Der Zustell-Lauf hängt den Doktyp als Fragment an die Sitzungs-Id
    // (`fuerstenau:2573#einladung`) — im Pfad hat es nichts verloren.
    expect(
      meldungsZiel({ id: "fuerstenau:2573#einladung", art: "dokument" })
    ).toBe("/sitzung/fuerstenau/2573");
  });

  it("hat für eine Stammdaten-Meldung kein Ziel", () => {
    // Ein Fraktionswechsel ist kein Dokument; ein Link ins Leere wäre
    // schlimmer als gar keiner.
    expect(meldungsZiel({ id: null, art: "stammdaten" })).toBeNull();
    expect(meldungsZiel({ id: "kaputt", art: "dokument" })).toBeNull();
  });
});

describe("istMeldungUngelesen", () => {
  const M = { id: "melle:VO/2026/118", art: "dokument" as const, titel: "A",
              text: null, stadt: "Melle", gemeldet_am: "2026-08-24T07:00:00Z" };

  it("gilt als ungelesen, wenn sie am Tag des letzten Besuchs oder danach kam", () => {
    // Tagesgenau und mit >=, genau wie der Feed (lib/besuch.istUngelesen):
    // die Pipeline liefert kein Uhrzeit-Feld, und wer zweimal am Tag
    // hereinschaut, hätte mit > nie etwas Neues.
    expect(istMeldungUngelesen("a1", M, "2026-08-24T06:00:00Z", new Set())).toBe(true);
    expect(istMeldungUngelesen("a1", M, "2026-08-25T06:00:00Z", new Set())).toBe(false);
  });

  it("gilt als gelesen, sobald ihr Schlüssel gemerkt ist", () => {
    const gelesen = new Set([meldungsSchluessel("a1", M)]);
    expect(istMeldungUngelesen("a1", M, "2026-08-24T06:00:00Z", gelesen)).toBe(false);
    // Der Schlüssel trägt die Abo-Id: dasselbe Dokument kann zwei beobachtete
    // Personen nennen, und wer die eine gelesen hat, hat nicht die andere
    // gelesen.
    expect(istMeldungUngelesen("a2", M, "2026-08-24T06:00:00Z", gelesen)).toBe(true);
  });

  it("ist beim allerersten Besuch nichts", () => {
    // Sonst leuchtete beim ersten Aufruf der ganze Meldungsbestand rot.
    expect(istMeldungUngelesen("a1", M, null, new Set())).toBe(false);
  });
});

describe("meldungsZusammenfassung", () => {
  it("kennzeichnet die Zusammenfassung als KI-Text", () => {
    const z = meldungsZusammenfassung({
      zusammenfassung: "TOP 4 Freibad: Probst warnt vor Mehrkosten.",
    });
    expect(z).toBe(`${KI_ETIKETT}: TOP 4 Freibad: Probst warnt vor Mehrkosten.`);
    expect(KI_ETIKETT).toBe("KI-generierte Kurzzusammenfassung");
  });

  it("gibt ohne Zusammenfassung nichts zurück (Alt-Meldungen, Stammdaten)", () => {
    expect(meldungsZusammenfassung({})).toBeNull();
    expect(meldungsZusammenfassung({ zusammenfassung: "  " })).toBeNull();
  });

  it("führt die neue Kennung des Zustell-Laufs nicht auf eine kaputte Seite", () => {
    expect(
      meldungsZiel({ art: "dokument", id: "melle/text/sitzung__9__protokoll_9.txt" }),
    ).toBeNull();
  });

  it("springt mit PDF und Beleg in den Viewer an die Wortmeldung", () => {
    const ziel = meldungsZiel(
      {
        art: "dokument",
        id: "melle/text/sitzung__9__protokoll_9.txt",
        pdf_view_url: "https://storage.googleapis.com/b/melle/sitzungen/9/p.pdf",
        stelle: "…Frau \u0001Probst\u0002 weist darauf hin…",
      },
      "Probst",
    );
    expect(ziel).toContain("/pdf?src=");
    expect(ziel).toContain(encodeURIComponent("https://storage.googleapis.com/b/melle/sitzungen/9/p.pdf"));
    expect(ziel).toContain(`q=${encodeURIComponent("Probst")}`);
    expect(ziel).toContain(`stelle=${encodeURIComponent("Frau Probst weist darauf hin")}`);
  });

  it("zieht die Vorlagenseite dem Viewer vor, wenn die Id eine ist", () => {
    expect(
      meldungsZiel({
        art: "dokument",
        id: "melle:VO/2026/118",
        pdf_view_url: "https://storage.googleapis.com/b/x.pdf",
      }),
    ).toContain("/vorlage/melle/");
  });
});
