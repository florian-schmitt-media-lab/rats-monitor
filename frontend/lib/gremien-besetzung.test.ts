// Neben einem Objekt aus einer früheren Wahlperiode darf die heutige
// Besetzung nicht als die damalige durchgehen.
//
// `gremien.json` führt den Amtsstand (`bis IS NULL`). Solange der Bestand
// zwölf Monate zurückreichte, war das unstrittig — in diesem Fenster lag
// keine Kommunalwahl. Mit dem Musterstädter Archiv ab 2021-06-01 liegt die
// niedersächsische Kommunalwahl vom 12.09.2021 IM Bestand: das Popover an
// der Beratungsfolge einer Vorlage von 2021 zeigte kommentarlos den Rat von
// heute, und die Seitenspalte einer Sitzung von 2021 ebenso (immerhin mit der
// Überschrift „Mitglieder (heutiger Stand)").
//
// `besetzung_seit` (aus s3gremien._besetzung_seit, Median der Eintritte)
// erlaubt die Unterscheidung. Der Satz nennt bewusst nur das, was der Median
// wirklich hergibt: liegt ein Datum davor, gehörte MINDESTENS DIE HAELFTE
// der heute aufgeführten Mitglieder dem Gremium damals noch nicht an.
import { describe, it, expect } from "vitest";
import { besetzungHinweis } from "./gremien-besetzung";
import { type Gremium } from "./gremien";

const rat = (extra: Partial<Gremium> = {}): Gremium => ({
  id: "musterstadt:g1",
  name: "Rat der Stadt Musterstadt",
  art: "Rat",
  detail_url: null,
  vorsitz: null,
  mitglieder: [],
  fraktionen: {},
  besetzung_seit: "2021-11",
  ...extra,
});

describe("besetzungHinweis", () => {
  it("warnt bei einem Datum vor der heutigen Besetzung", () => {
    expect(besetzungHinweis(rat(), "2021-06-15")).toBe(
      "Zu diesem Zeitpunkt war das Gremium anders besetzt: mindestens die " +
        "Hälfte der hier aufgeführten Mitglieder gehörte ihm erst ab " +
        "November 2021 an."
    );
  });

  it("schweigt bei einem Datum aus der laufenden Besetzung", () => {
    expect(besetzungHinweis(rat(), "2026-08-01")).toBeNull();
  });

  it("schweigt im Monat der Besetzung selbst", () => {
    // Der Median steht auf Monatsgenauigkeit. Innerhalb dieses Monats laesst
    // sich nichts belegen — dann lieber schweigen als eine Warnung raten.
    expect(besetzungHinweis(rat(), "2021-11-02")).toBeNull();
  });

  it("schweigt ohne Datum am Objekt", () => {
    expect(besetzungHinweis(rat(), null)).toBeNull();
    expect(besetzungHinweis(rat(), undefined)).toBeNull();
    expect(besetzungHinweis(rat(), "")).toBeNull();
  });

  it("schweigt, wenn der Index das Feld nicht traegt", () => {
    // Alt-Stand aus GCS: das Feld kommt erst mit dem nächsten Lauf des
    // wöchentlichen Personen-Jobs. Bis dahin verhält sich die Ansicht wie
    // vorher — dieselbe Regel wie bei `aktuell` in der Mandatstraegerliste.
    expect(besetzungHinweis(rat({ besetzung_seit: undefined }), "2021-06-15"))
      .toBeNull();
  });

  it("schweigt bei einem unbrauchbaren Datum", () => {
    expect(besetzungHinweis(rat(), "irgendwann")).toBeNull();
  });

  it("schweigt bei einem aufgeloesten Gremium", () => {
    // Dort steht bereits der staerkere Satz („Dieses Gremium ist aufgelöst").
    // Zwei Hinweise nebeneinander widersprechen sich nicht, aber der zweite
    // sagt nichts mehr dazu.
    expect(
      besetzungHinweis(rat({ mitglieder: [], aufgeloest: true }), "2021-06-15")
    ).toBeNull();
  });
});
