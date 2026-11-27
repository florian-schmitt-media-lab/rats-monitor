import { describe, expect, it } from "vitest";
import {
  LEER,
  MAX_ANFRAGEN,
  istDomain,
  istFreemail,
  markiereBenachrichtigt,
  parseAbgelehntCookie,
  abgelehntCookieWert,
  parseAnfragen,
  vermerkeVersuch,
  wartende,
  type Anfragen,
} from "./zugang-anfrage";

const TAG = 24 * 60 * 60 * 1000;
const jetzt = Date.now();
const iso = (ms: number) => new Date(ms).toISOString();

function versuch(stand: Anfragen, email: string, ms = jetzt) {
  return vermerkeVersuch(stand, { email, name: "Max Muster", jetzt: iso(ms) });
}

describe("vermerkeVersuch", () => {
  it("meldet den ersten Versuch einer Adresse an den Betreiber", () => {
    const r = versuch(LEER, " M.Muster@Kreisblatt.Example ");
    expect(r?.mailen).toBe(true);
    expect(r?.stand.adressen["m.muster@kreisblatt.example"]).toMatchObject({
      domain: "kreisblatt.example",
      name: "Max Muster",
      freemail: false,
      versuche: 1,
      gemeldet_am: iso(jetzt),
    });
  });

  it("meldet weitere Versuche derselben Adresse binnen 30 Tagen nicht noch einmal", () => {
    const erster = versuch(LEER, "m@kreisblatt.example", jetzt - 2 * TAG)!.stand;
    const r = versuch(erster, "m@kreisblatt.example");
    expect(r?.mailen).toBe(false);
    const a = r!.stand.adressen["m@kreisblatt.example"];
    expect(a.versuche).toBe(2);
    expect(a.erster).toBe(iso(jetzt - 2 * TAG));
    expect(a.letzter).toBe(iso(jetzt));
  });

  it("meldet nach 30 Tagen erneut, weil der alte Freischalt-Link dann abgelaufen ist", () => {
    const erster = versuch(LEER, "m@kreisblatt.example", jetzt - 31 * TAG)!.stand;
    expect(versuch(erster, "m@kreisblatt.example")?.mailen).toBe(true);
  });

  it("meldet jede neue Adresse derselben Domain, damit keine unsichtbar wartet", () => {
    const erster = versuch(LEER, "a@kreisblatt.example", jetzt - 10 * 60_000)!.stand;
    const r = versuch(erster, "b@kreisblatt.example");
    expect(r?.mailen).toBe(true);
    expect(r?.stand.adressen["b@kreisblatt.example"]?.gemeldet_am).toBe(iso(jetzt));
  });

  it("erkennt Freemail", () => {
    expect(versuch(LEER, "x@gmail.com")?.stand.adressen["x@gmail.com"].freemail).toBe(true);
  });

  it("schreibt über der Obergrenze nichts mehr dazu", () => {
    const adressen: Anfragen["adressen"] = {};
    for (let i = 0; i < MAX_ANFRAGEN; i++) {
      adressen[`p${i}@d${i}.example`] = {
        domain: `d${i}.example`, name: "", freemail: false,
        erster: iso(jetzt), letzter: iso(jetzt), versuche: 1,
      };
    }
    expect(versuch({ v: 1, adressen }, "neu@neu.example")).toBeNull();
  });

  it("nimmt keine Adresse ohne Domain", () => {
    expect(versuch(LEER, "kaputt")).toBeNull();
  });
});

describe("wartende und markiereBenachrichtigt", () => {
  const stand = [
    "a@kreisblatt.example",
    "b@kreisblatt.example",
    "c@anders.example",
  ].reduce((s, e) => versuch(s, e)!.stand, LEER);

  it("liefert alle noch nicht benachrichtigten Adressen einer Domain", () => {
    expect(wartende(stand, { art: "domain", wert: "kreisblatt.example" }).map((w) => w.email))
      .toEqual(["a@kreisblatt.example", "b@kreisblatt.example"]);
  });

  it("liefert bei einer Einzelfreigabe genau die eine Adresse", () => {
    expect(wartende(stand, { art: "adresse", wert: "C@anders.example" }).map((w) => w.email))
      .toEqual(["c@anders.example"]);
  });

  it("lässt Benachrichtigte weg und ändert sonst nichts", () => {
    const neu = markiereBenachrichtigt(stand, ["a@kreisblatt.example"], iso(jetzt));
    expect(neu.adressen["a@kreisblatt.example"].benachrichtigt_am).toBe(iso(jetzt));
    expect(wartende(neu, { art: "domain", wert: "kreisblatt.example" }).map((w) => w.email))
      .toEqual(["b@kreisblatt.example"]);
    expect(neu.adressen["c@anders.example"]).toEqual(stand.adressen["c@anders.example"]);
  });
});

describe("parseAnfragen", () => {
  it("liest einen leeren oder fehlenden Stand als leer", () => {
    expect(parseAnfragen(undefined)).toEqual(LEER);
  });
  it("wirft bei einer fremden Form, statt sie still zu überschreiben", () => {
    expect(() => parseAnfragen({ v: 1, adressen: [] })).toThrow();
  });
});

describe("istDomain / istFreemail", () => {
  it("prüft die Form einer Domain", () => {
    expect(istDomain("kreisblatt.example")).toBe(true);
    expect(istDomain("kurier-beispiel.de")).toBe(true);
    expect(istDomain("Verlag.de")).toBe(false);
    expect(istDomain("verlag")).toBe(false);
    expect(istDomain("<b>x</b>.de")).toBe(false);
    expect(istDomain(`${"a".repeat(250)}.de`)).toBe(false);
  });
  it("kennt die gängigen Freemail-Anbieter", () => {
    expect(istFreemail("gmail.com")).toBe(true);
    expect(istFreemail("web.de")).toBe(true);
    expect(istFreemail("redaktion.example")).toBe(false);
  });
});

describe("Cookie der Ablehnung", () => {
  it("überträgt Domain und Freemail-Merkmal", () => {
    expect(parseAbgelehntCookie(abgelehntCookieWert("kreisblatt.example"))).toEqual({
      domain: "kreisblatt.example",
      freemail: false,
    });
    expect(parseAbgelehntCookie(abgelehntCookieWert("gmail.com"))).toEqual({
      domain: "gmail.com",
      freemail: true,
    });
  });
  it("verwirft einen manipulierten Wert", () => {
    expect(parseAbgelehntCookie("<script>.de")).toBeNull();
    expect(parseAbgelehntCookie(undefined)).toBeNull();
  });
});
