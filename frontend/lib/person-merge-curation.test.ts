import { describe, it, expect } from "vitest";
import {
  applyCurationAction,
  curationStatus,
  naechsterAbgleich,
  pairForMerge,
  pairsForSplit,
  type OverridesDoc,
} from "./person-merge-curation";
import type { PersonProfil, PersonQuelle } from "./personen";

const VON = "redakteur@redaktion.example";
const AM = "2026-07-09T18:00:00Z";

function doc(over: Partial<OverridesDoc> = {}): OverridesDoc {
  return { force_same: [], force_split: [], ...over };
}

function quelle(slug: string, sourceId: string): PersonQuelle {
  return { slug, stadt: slug, quelle: "test", source_id: sourceId, detail_url: null };
}

// Nur die fuer die Curation relevanten Felder; Rest per Defaults.
function profil(quellen: PersonQuelle[], over: Partial<PersonProfil> = {}): PersonProfil {
  return {
    canonical_id: "p-aaaaaa",
    name: "Anna Weber",
    vorname: null, nachname: null, titel: null, gender: null, foto: null,
    fraktionen: [], kommunen: [],
    kontakt: { email: null, telefon: null, mobil: null, anschrift: null },
    geburtsdatum: null, beruf: null, status: null,
    quellen,
    merge: { confidence: null, basis: "", merged_from: quellen, possible_matches: [] },
    mitgliedschaften: [], eingebracht: [], behandelt: [],
    ...over,
  };
}

describe("applyCurationAction", () => {
  it("merge: nimmt das Paar mit Audit-Feldern in force_same auf", () => {
    const out = applyCurationAction(doc(), "merge", [["melle:430", "musterstadt:9100148"]], VON, AM);
    expect(out.force_same).toEqual([
      { pair: ["melle:430", "musterstadt:9100148"], von: VON, am: AM },
    ]);
    expect(out.force_split).toEqual([]);
  });

  it("merge: dedupt als ungeordnetes Paar und entfernt das Paar aus force_split", () => {
    const before = doc({
      force_same: [{ pair: ["a:1", "b:2"], von: "alt@redaktion.example", am: "2026-01-01T00:00:00Z" }],
      force_split: [
        { pair: ["c:3", "a:1"], von: "alt@redaktion.example", am: "2026-01-01T00:00:00Z" },
        { pair: ["x:9", "y:8"], von: "alt@redaktion.example", am: "2026-01-01T00:00:00Z" },
      ],
    });
    const out = applyCurationAction(
      before,
      "merge",
      [
        ["b:2", "a:1"], // schon in force_same (umgekehrte Reihenfolge) -> kein Duplikat
        ["a:1", "c:3"], // in force_split (umgekehrt) -> dort entfernen, hier aufnehmen
      ],
      VON,
      AM,
    );
    expect(out.force_same).toEqual([
      { pair: ["a:1", "b:2"], von: "alt@redaktion.example", am: "2026-01-01T00:00:00Z" },
      { pair: ["a:1", "c:3"], von: VON, am: AM },
    ]);
    expect(out.force_split).toEqual([
      { pair: ["x:9", "y:8"], von: "alt@redaktion.example", am: "2026-01-01T00:00:00Z" },
    ]);
    // Eingabe-Dokument bleibt unangetastet
    expect(before.force_same).toHaveLength(1);
    expect(before.force_split).toHaveLength(2);
  });

  it("split: nimmt Paare in force_split auf und entfernt sie aus force_same", () => {
    const before = doc({
      force_same: [{ pair: ["a:1", "b:2"], von: "alt@redaktion.example", am: "2026-01-01T00:00:00Z" }],
    });
    const out = applyCurationAction(before, "split", [["b:2", "a:1"]], VON, AM);
    expect(out.force_same).toEqual([]);
    expect(out.force_split).toEqual([{ pair: ["b:2", "a:1"], von: VON, am: AM }]);
    // nochmal dasselbe Paar (andere Reihenfolge) -> kein Duplikat
    const again = applyCurationAction(out, "split", [["a:1", "b:2"]], VON, AM);
    expect(again.force_split).toHaveLength(1);
  });

  it("undo: entfernt die Paare aus beiden Listen (ungeordnet) und laesst fremde stehen", () => {
    const fremd = { pair: ["x:9", "y:8"] as [string, string], von: "alt@redaktion.example", am: AM };
    const before = doc({
      force_same: [{ pair: ["a:1", "b:2"], von: "alt@redaktion.example", am: AM }, fremd],
      force_split: [{ pair: ["c:3", "d:4"], von: "alt@redaktion.example", am: AM }],
    });
    const out = applyCurationAction(before, "undo", [["b:2", "a:1"], ["d:4", "c:3"]], VON, AM);
    expect(out.force_same).toEqual([fremd]);
    expect(out.force_split).toEqual([]);
  });
});

describe("pairForMerge", () => {
  it("bildet das Paar aus der jeweils ersten Quelle beider Profile", () => {
    const a = profil([quelle("melle", "430"), quelle("melle", "999")]);
    const b = profil([quelle("musterstadt", "9100148")]);
    expect(pairForMerge(a, b)).toEqual(["melle:430", "musterstadt:9100148"]);
  });
});

describe("pairsForSplit", () => {
  it("liefert alle paarweisen Kombinationen der Quellen des Profils", () => {
    const p = profil([quelle("a", "1"), quelle("b", "2"), quelle("c", "3")]);
    expect(pairsForSplit(p)).toEqual([
      ["a:1", "b:2"],
      ["a:1", "c:3"],
      ["b:2", "c:3"],
    ]);
  });

  it("bei zwei Quellen genau ein Paar, bei einer keins", () => {
    expect(pairsForSplit(profil([quelle("a", "1"), quelle("b", "2")]))).toEqual([["a:1", "b:2"]]);
    expect(pairsForSplit(profil([quelle("a", "1")]))).toEqual([]);
  });
});

describe("curationStatus", () => {
  const profilIds = ["melle:430", "melle:999"];
  const partner = { "p-kandidat": ["musterstadt:9100148"] };

  it("force_same mit genau einer Seite im Profil und der anderen im Kandidaten -> pendingMergeWith", () => {
    const d = doc({ force_same: [{ pair: ["melle:430", "musterstadt:9100148"], von: VON, am: AM }] });
    const s = curationStatus(profilIds, partner, d);
    expect(s.pendingMergeWith).toEqual(["p-kandidat"]);
    expect(s.pendingSplit).toBe(false);
  });

  it("force_same mit BEIDEN Seiten im Profil ist angewandt -> kein pending", () => {
    const d = doc({ force_same: [{ pair: ["melle:430", "melle:999"], von: VON, am: AM }] });
    expect(curationStatus(profilIds, partner, d).pendingMergeWith).toEqual([]);
  });

  it("force_split mit beiden Seiten im Profil -> pendingSplit true", () => {
    const d = doc({ force_split: [{ pair: ["melle:999", "melle:430"], von: VON, am: AM }] });
    expect(curationStatus(profilIds, partner, d).pendingSplit).toBe(true);
  });

  it("force_split mit getrennten Seiten ist angewandt -> pendingSplit false", () => {
    const d = doc({ force_split: [{ pair: ["melle:430", "musterstadt:9100148"], von: VON, am: AM }] });
    expect(curationStatus(profilIds, partner, d).pendingSplit).toBe(false);
  });

  it("fremde Paare ohne Bezug zum Profil sind egal", () => {
    const d = doc({
      force_same: [{ pair: ["x:1", "y:2"], von: VON, am: AM }],
      force_split: [{ pair: ["x:1", "z:3"], von: VON, am: AM }],
    });
    const s = curationStatus(profilIds, partner, d);
    expect(s.pendingMergeWith).toEqual([]);
    expect(s.pendingSplit).toBe(false);
  });
});

describe("naechsterAbgleich", () => {
  // Der Wochenjob laeuft montags 05:00 Europe/Berlin (setup_personen_job.sh).
  it("mitten in der Woche -> kommender Montag", () => {
    // Donnerstag, 09.07.2026 18:00 Berlin (16:00 UTC, Sommerzeit)
    expect(naechsterAbgleich(new Date("2026-07-09T16:00:00Z"))).toBe("Montag, 13.07.2026, 5 Uhr");
  });

  it("Montag VOR 5 Uhr Berlin -> noch derselbe Tag", () => {
    // Montag, 13.07.2026 04:30 Berlin = 02:30 UTC
    expect(naechsterAbgleich(new Date("2026-07-13T02:30:00Z"))).toBe("Montag, 13.07.2026, 5 Uhr");
  });

  it("Montag AB 5 Uhr Berlin -> naechste Woche", () => {
    // Montag, 13.07.2026 05:00 Berlin = 03:00 UTC
    expect(naechsterAbgleich(new Date("2026-07-13T03:00:00Z"))).toBe("Montag, 20.07.2026, 5 Uhr");
  });

  it("funktioniert ueber Monats-/Jahresgrenzen (Winterzeit)", () => {
    // Mittwoch, 30.12.2026 12:00 Berlin = 11:00 UTC -> Montag 04.01.2027
    expect(naechsterAbgleich(new Date("2026-12-30T11:00:00Z"))).toBe("Montag, 04.01.2027, 5 Uhr");
  });
});
