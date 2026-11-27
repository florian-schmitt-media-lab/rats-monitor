import { describe, it, expect } from "vitest";
import { MAX_URLS, metaAusIndex, urlsAusBody, type IndexVorlage } from "./vorlagen-meta";

const B = "https://storage.googleapis.com/bucket";

function v(teil: Partial<IndexVorlage>): IndexVorlage {
  return {
    vorlagenart: null,
    freigabedatum: null,
    pdf_view_url: null,
    dokumente: [],
    ...teil,
  };
}

describe("urlsAusBody", () => {
  it("nimmt eine Liste von URLs entgegen", () => {
    expect(urlsAusBody({ urls: [`${B}/a.pdf`, `${B}/b.pdf`] })).toEqual({
      urls: [`${B}/a.pdf`, `${B}/b.pdf`],
    });
  });

  it("dedupliziert und trimmt", () => {
    expect(urlsAusBody({ urls: [` ${B}/a.pdf `, `${B}/a.pdf`] })).toEqual({
      urls: [`${B}/a.pdf`],
    });
  });

  it("wirft alles weg, was keine nicht-leere Zeichenkette ist", () => {
    expect(urlsAusBody({ urls: [`${B}/a.pdf`, 42, null, "", "   ", { u: 1 }] })).toEqual({
      urls: [`${B}/a.pdf`],
    });
  });

  it("nimmt eine leere Liste an, statt sie als Fehler zu behandeln", () => {
    // Eine Person ohne Vorlagen-Treffer ist der Normalfall, kein Fehler.
    expect(urlsAusBody({ urls: [] })).toEqual({ urls: [] });
  });

  it("weist einen Body ohne urls-Liste zurück", () => {
    for (const body of [null, undefined, {}, { urls: "a" }, { urls: 1 }, []]) {
      expect(urlsAusBody(body)).toHaveProperty("fehler");
    }
  });

  it("weist zu viele URLs zurück, statt still zu kürzen", () => {
    // Der Client baut die Liste selbst; mehr als MAX_URLS ist ein Fehler bei
    // ihm, kein Grund, ihm heimlich eine halbe Antwort zu geben.
    const zuviel = Array.from({ length: MAX_URLS + 1 }, (_, i) => `${B}/${i}.pdf`);
    expect(urlsAusBody({ urls: zuviel })).toHaveProperty("fehler");
    const grenze = Array.from({ length: MAX_URLS }, (_, i) => `${B}/${i}.pdf`);
    expect(urlsAusBody({ urls: grenze })).toEqual({ urls: grenze });
  });
});

describe("metaAusIndex", () => {
  const index: IndexVorlage[] = [
    v({
      vorlagenart: "Beschlussvorlage",
      freigabedatum: "2026-03-03",
      pdf_view_url: `${B}/melle/v1.pdf`,
      dokumente: [
        { url: `${B}/melle/v1.pdf` },
        { url: `${B}/melle/v1-anlage.pdf` },
      ],
    }),
    v({
      vorlagenart: null,
      freigabedatum: "2026-01-01",
      pdf_view_url: `${B}/probewalde/o1.pdf`,
    }),
  ];

  it("findet die Vorlage über die Haupt-URL", () => {
    expect(metaAusIndex(index, [`${B}/melle/v1.pdf`])).toEqual({
      [`${B}/melle/v1.pdf`]: {
        vorlagenart: "Beschlussvorlage",
        freigabedatum: "2026-03-03",
      },
    });
  });

  it("findet die Eltern-Vorlage auch über eine Anlagen-URL", () => {
    // Die Volltextsuche trifft auf Dokumentebene; eine Anlage gehört zur Art
    // und zum Datum ihrer Vorlage.
    expect(metaAusIndex(index, [`${B}/melle/v1-anlage.pdf`])).toEqual({
      [`${B}/melle/v1-anlage.pdf`]: {
        vorlagenart: "Beschlussvorlage",
        freigabedatum: "2026-03-03",
      },
    });
  });

  it("liefert „der Index führt keine Art\" als null, nicht als Fehlen", () => {
    // Fehlen heißt im Frontend „nicht ermittelt" — das ist etwas anderes.
    expect(metaAusIndex(index, [`${B}/probewalde/o1.pdf`])).toEqual({
      [`${B}/probewalde/o1.pdf`]: { vorlagenart: null, freigabedatum: "2026-01-01" },
    });
  });

  it("lässt eine unbekannte URL weg, statt zu raten", () => {
    expect(metaAusIndex(index, [`${B}/gibtsnicht.pdf`])).toEqual({});
  });

  it("unterscheidet zwei Vorlagen ohne Vorlagennummer sauber", () => {
    // Der Join läuft über die URL, nicht über slug|vorlagennummer — sonst
    // teilten sich alle nummernlosen Vorlagen eines Slugs einen Schlüssel.
    const ohneNummer: IndexVorlage[] = [
      v({ vorlagenart: "Antrag", freigabedatum: "2026-02-02", pdf_view_url: `${B}/o/a.pdf` }),
      v({ vorlagenart: "Anfrage", freigabedatum: "2026-04-04", pdf_view_url: `${B}/o/b.pdf` }),
    ];
    expect(metaAusIndex(ohneNummer, [`${B}/o/a.pdf`, `${B}/o/b.pdf`])).toEqual({
      [`${B}/o/a.pdf`]: { vorlagenart: "Antrag", freigabedatum: "2026-02-02" },
      [`${B}/o/b.pdf`]: { vorlagenart: "Anfrage", freigabedatum: "2026-04-04" },
    });
  });

  it("schweigt bei Mehrdeutigkeit", () => {
    // Zwei Vorlagen, dieselbe PDF-URL, verschiedene Art: lieber keine Angabe
    // als die falsche. Eine falsche Zuordnung sieht richtig aus.
    const doppelt: IndexVorlage[] = [
      v({ vorlagenart: "Antrag", freigabedatum: "2026-02-02", pdf_view_url: `${B}/x.pdf` }),
      v({ vorlagenart: "Anfrage", freigabedatum: "2026-02-02", pdf_view_url: `${B}/x.pdf` }),
    ];
    expect(metaAusIndex(doppelt, [`${B}/x.pdf`])).toEqual({});
  });

  it("stört sich nicht an einer identischen Dublette", () => {
    const gleich: IndexVorlage[] = [
      v({ vorlagenart: "Antrag", freigabedatum: "2026-02-02", pdf_view_url: `${B}/x.pdf` }),
      v({ vorlagenart: "Antrag", freigabedatum: "2026-02-02", pdf_view_url: `${B}/x.pdf` }),
    ];
    expect(metaAusIndex(gleich, [`${B}/x.pdf`])).toEqual({
      [`${B}/x.pdf`]: { vorlagenart: "Antrag", freigabedatum: "2026-02-02" },
    });
  });

  it("fragt nur nach den angefragten URLs", () => {
    expect(Object.keys(metaAusIndex(index, []))).toEqual([]);
  });
});
