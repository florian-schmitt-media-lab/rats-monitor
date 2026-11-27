// Die Checkliste der Ausgabewege einer Kurzzusammenfassung. Der Test IST die
// Liste: wer eine Ansicht dazubaut, die Zusammenfassungen rendert, merkt hier,
// dass er sie enumerieren muss.
import { describe, expect, it } from "vitest";
import { zuInvalidierendePfade } from "./summaries-invalidierung";
import { archivTeilVon } from "./explorer-archiv";
import { AKTUELL_TEILE, teilVon } from "./explorer-teile";
import { GEBIETE } from "./regionen";

describe("zuInvalidierendePfade", () => {
  // Die Trefferliste kommt seit 2026-09-23 aus Teilen je Gebiet, nicht mehr
  // aus dem HTML von /explorer; frisch werden muss der Teil der Vorlage. Das
  // Gebiet ist an der Id nicht abzulesen (es haengt an der Kommune, nicht am
  // Slug), also in jedem Gebiet derselbe Teil — die fremden sind nur ein
  // Neubau ohne Wirkung.
  it("nennt den Aktuell-Teil der Vorlage in jedem Gebiet", () => {
    const id = "musterstadt:9100185";
    const pfade = zuInvalidierendePfade(id);
    for (const g of GEBIETE) {
      expect(pfade).toContain(`/api/explorer-aktuell/${g}/${teilVon(id, AKTUELL_TEILE)}`);
    }
  });

  // Der Hauptfall des On-Demand-Knopfs: eine Archiv-Vorlage steht NICHT in
  // explorer-aktuell.json, sondern kommt über diesen Route-Handler. Ohne ihn
  // zeigt ein Reload bis zu fünf Minuten lang wieder den Erstellen-Knopf,
  // obwohl die Zusammenfassung längst geschrieben ist.
  // Der Endpunkt ist in Teile zerlegt (Vercel-Grenze 19,07 MB je
  // vorgerenderter Antwort); frisch werden muss genau der Teil der Vorlage.
  it("nennt den Archiv-Teil der Vorlage in jedem Gebiet", () => {
    const id = "musterstadt:9100185";
    const pfade = zuInvalidierendePfade(id);
    for (const g of GEBIETE) {
      expect(pfade).toContain(`/api/explorer-archiv/${g}/${archivTeilVon(id)}`);
    }
  });

  it("nennt den Heute-Feed", () => {
    expect(zuInvalidierendePfade("musterstadt:9100185")).toContain("/");
  });

  it("nennt den konkreten Detailpfad der Vorlage", () => {
    expect(zuInvalidierendePfade("musterstadt:9100185")).toContain(
      "/vorlage/musterstadt/9100185"
    );
  });

  // Eine Id ohne Doppelpunkt ergibt keinen Detailpfad. Dann lieber einen Pfad
  // weniger als revalidatePath("null").
  it("lässt den Detailpfad weg, wenn die Id nicht zerlegbar ist", () => {
    const pfade = zuInvalidierendePfade("kaputt");
    expect(pfade).toContain("/");
    expect(pfade.some((p) => p.startsWith("/vorlage"))).toBe(false);
  });

  it("nennt jeden Pfad nur einmal", () => {
    const pfade = zuInvalidierendePfade("musterstadt:9100185");
    expect(new Set(pfade).size).toBe(pfade.length);
  });
});
