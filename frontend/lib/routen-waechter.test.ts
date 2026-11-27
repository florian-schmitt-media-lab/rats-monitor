import { describe, expect, it } from "vitest";
import { klassifiziere, pruefe, type Prerender } from "./routen-waechter";

// Mini-Manifeste nach dem Muster von .next/ unter Next 16.2.9 (Stand 2026-09-24).
const APP_PFADE = {
  "/page": "/",
  "/explorer/page": "/explorer",
  "/vorlage/[slug]/[sourceId]/page": "/vorlage/[slug]/[sourceId]",
  "/api/explorer-aktuell/[gebiet]/[teil]/route": "/api/explorer-aktuell/[gebiet]/[teil]",
  "/api/gebiet-daten/route": "/api/gebiet-daten",
  "/api/klick/route": "/api/klick",
  "/personen/page": "/personen",
  "/_not-found/page": "/_not-found",
  "/favicon.ico/route": "/favicon.ico",
  "/@modal/(.)person/[id]/page": "/(.)person/[id]",
  "/@modal/[...catchAll]/page": "/[...catchAll]",
};

const PRERENDER: Prerender = {
  routes: {
    "/": { initialRevalidateSeconds: 300, srcRoute: "/" },
    "/explorer": { initialRevalidateSeconds: false, srcRoute: "/explorer" },
    "/api/gebiet-daten": { initialRevalidateSeconds: 300, srcRoute: "/api/gebiet-daten" },
    "/api/explorer-aktuell/osnabrueck/0": {
      initialRevalidateSeconds: 300,
      srcRoute: "/api/explorer-aktuell/[gebiet]/[teil]",
    },
    "/_not-found": { initialRevalidateSeconds: false, srcRoute: "/_not-found" },
  },
  dynamicRoutes: {
    "/vorlage/[slug]/[sourceId]": { fallback: null },
    "/api/explorer-aktuell/[gebiet]/[teil]": { fallback: false },
  },
};

const ERWARTUNG = {
  erwartetIsr: ["/", "/explorer", "/vorlage/[slug]/[sourceId]", "/api/gebiet-daten"],
  erlaubtDynamisch: { "/personen": "liest ?p=" },
};

describe("klassifiziere", () => {
  const k = klassifiziere(APP_PFADE, PRERENDER);

  it("erkennt statisch (○), ISR (●) und dynamisch (ƒ) wie der Build-Log", () => {
    expect(k.get("/explorer")).toBe("statisch");
    expect(k.get("/")).toBe("isr");
    expect(k.get("/api/gebiet-daten")).toBe("isr");
    expect(k.get("/personen")).toBe("dynamisch");
    expect(k.get("/api/klick")).toBe("dynamisch");
  });

  it("zählt ein Segment in dynamicRoutes als ISR auf Abruf", () => {
    expect(k.get("/vorlage/[slug]/[sourceId]")).toBe("isr");
  });

  it("ordnet vorgerenderte Teile über srcRoute ihrem Template zu", () => {
    expect(k.get("/api/explorer-aktuell/[gebiet]/[teil]")).toBe("isr");
  });

  it("prüft eine echte Catch-all-Seite, ignoriert nur die des Parallel-Slots", () => {
    const mit = klassifiziere({ ...APP_PFADE, "/[...slug]/page": "/[...slug]" }, PRERENDER);
    expect(mit.get("/[...slug]")).toBe("dynamisch");
  });

  it("lässt interne Routen, Favicon, Intercepts und Catch-all weg", () => {
    expect([...k.keys()].sort()).toEqual(
      ["/", "/api/explorer-aktuell/[gebiet]/[teil]", "/api/gebiet-daten", "/api/klick", "/explorer", "/personen", "/vorlage/[slug]/[sourceId]"].sort(),
    );
  });
});

describe("pruefe", () => {
  it("ist still, wenn alles stimmt", () => {
    expect(pruefe(klassifiziere(APP_PFADE, PRERENDER), ERWARTUNG).verstoesse).toEqual([]);
  });

  it("meldet eine erwartete ISR-Seite, die still dynamisch wurde (cookies() im Baum)", () => {
    const ohneStart = { ...PRERENDER, routes: { ...PRERENDER.routes } };
    delete ohneStart.routes["/"];
    const { verstoesse } = pruefe(klassifiziere(APP_PFADE, ohneStart), ERWARTUNG);
    expect(verstoesse).toHaveLength(1);
    expect(verstoesse[0]).toContain("/");
    expect(verstoesse[0]).toContain("dynamisch");
  });

  it("meldet eine erwartete Route, die es im Build nicht gibt", () => {
    const { verstoesse } = pruefe(klassifiziere(APP_PFADE, PRERENDER), {
      ...ERWARTUNG,
      erwartetIsr: [...ERWARTUNG.erwartetIsr, "/gibtsnicht"],
    });
    expect(verstoesse).toEqual([expect.stringContaining("/gibtsnicht")]);
  });

  it("meldet eine neue dynamische Seite, die nicht auf der Allowlist steht", () => {
    const { verstoesse } = pruefe(
      klassifiziere({ ...APP_PFADE, "/neu/page": "/neu" }, PRERENDER),
      ERWARTUNG,
    );
    expect(verstoesse).toEqual([expect.stringContaining("/neu")]);
  });

  it("lässt dynamische API-Routen durch, außer sie sind als ISR erwartet", () => {
    const { verstoesse } = pruefe(klassifiziere(APP_PFADE, PRERENDER), ERWARTUNG);
    expect(verstoesse.join("\n")).not.toContain("/api/klick");
  });

  it("meldet einen Allowlist-Eintrag, der inzwischen vorgerendert wird (veraltet)", () => {
    const { verstoesse } = pruefe(klassifiziere(APP_PFADE, PRERENDER), {
      ...ERWARTUNG,
      erlaubtDynamisch: { ...ERWARTUNG.erlaubtDynamisch, "/explorer": "früher dynamisch" },
    });
    expect(verstoesse).toEqual([expect.stringContaining("/explorer")]);
  });

  it("druckt je Route eine Zeile mit Build-Symbol", () => {
    const { zeilen } = pruefe(klassifiziere(APP_PFADE, PRERENDER), ERWARTUNG);
    expect(zeilen).toContain("○ /explorer");
    expect(zeilen).toContain("● /vorlage/[slug]/[sourceId]");
    expect(zeilen).toContain("ƒ /personen");
  });
});
