import { describe, expect, it, vi } from "vitest";
import { freischalten, vermerkeAblehnung, type AblaufDeps } from "./zugang-ablauf";
import { LEER as KEINE_ANFRAGEN, type Anfragen } from "./zugang-anfrage";
import { LEER as KEINE_FREIGABEN, freigabeFuer, type Freigaben } from "./zugang-freigaben";
import { anfrageSchluessel, pruefeZugangToken } from "./zugang-token";

const SECRET = "test-secret";

/** Beide Stände im Speicher, Mails als Liste; `scheitertAn` lässt den Versand an diese Adressen scheitern. */
function welt(scheitertAn: string[] = []) {
  let anfragen: Anfragen = KEINE_ANFRAGEN;
  let freigaben: Freigaben = KEINE_FREIGABEN;
  const mails: { to: string; subject: string; html: string }[] = [];
  const melden = vi.fn();
  const deps: AblaufDeps = {
    secret: SECRET,
    jetzt: () => new Date(),
    basis: "https://rm.example",
    betreiber: ["absender@example.org"],
    async ladeAnfragen() { return anfragen; },
    async aendereAnfragen(f) { const n = f(anfragen); if (n) anfragen = n; return anfragen; },
    async aendereFreigaben(f) { const n = f(freigaben); if (n) freigaben = n; return freigaben; },
    async sende(m) {
      if (scheitertAn.includes(m.to)) throw new Error("resend down");
      mails.push({ to: m.to, subject: m.subject, html: m.html });
    },
    melden,
  };
  return { deps, mails, melden, anfragen: () => anfragen, freigaben: () => freigaben };
}

function tokenAus(html: string, nr = 0): string {
  const t = [...html.matchAll(/\?t=([^"&]+)/g)].map((m) => decodeURIComponent(m[1]));
  return [...new Set(t)][nr];
}

describe("abgewiesener Login", () => {
  it("mailt den Betreiber genau einmal, nur an ihn", async () => {
    const w = welt();
    await vermerkeAblehnung({ email: "m@kreisblatt.example", name: "M" }, w.deps);
    await vermerkeAblehnung({ email: "m@kreisblatt.example", name: "M" }, w.deps);
    expect(w.mails.map((m) => m.to)).toEqual(["absender@example.org"]);
    expect(w.anfragen().adressen["m@kreisblatt.example"].versuche).toBe(2);
  });

  it("versucht es beim nächsten Login erneut, wenn die Mail an den Betreiber scheiterte", async () => {
    const w = welt(["absender@example.org"]);
    await vermerkeAblehnung({ email: "m@kreisblatt.example", name: "M" }, w.deps);
    expect(w.melden).toHaveBeenCalledOnce();
    expect(w.anfragen().adressen["m@kreisblatt.example"].gemeldet_am).toBeUndefined();
  });
});

describe("Freischalten aus der Mail", () => {
  it("schaltet die Domain frei und benachrichtigt alle Wartenden", async () => {
    const w = welt();
    await vermerkeAblehnung({ email: "a@kreisblatt.example", name: "A" }, w.deps);
    await vermerkeAblehnung({ email: "b@kreisblatt.example", name: "B" }, w.deps);
    const ziel = pruefeZugangToken(tokenAus(w.mails[0].html, 0), SECRET, Date.now())!;
    expect(ziel).toEqual({ art: "domain", wert: "kreisblatt.example" });

    const r = await freischalten(ziel, "admin@example.org", w.deps);
    expect(r).toMatchObject({ status: "erledigt", wert: "kreisblatt.example", wartend: 2, benachrichtigt: 2 });
    expect(freigabeFuer(w.freigaben(), "neu@kreisblatt.example")).toBe("domain");
    // Je Adresse eine Mail an den Betreiber, danach je wartender Person eine.
    expect(w.mails.map((m) => m.to)).toEqual([
      "absender@example.org", "absender@example.org", "a@kreisblatt.example", "b@kreisblatt.example",
    ]);

    // Ein zweiter Klick ändert nichts und mailt niemanden doppelt.
    expect(await freischalten(ziel, "admin@example.org", w.deps)).toMatchObject({ status: "schon", benachrichtigt: 0 });
    expect(w.mails).toHaveLength(4);
  });

  it("schaltet über den Adress-Knopf nur die eine Adresse frei", async () => {
    const w = welt();
    await vermerkeAblehnung({ email: "x@gmail.com", name: "X" }, w.deps);
    const token = tokenAus(w.mails[0].html, 0);
    const ziel = pruefeZugangToken(token, SECRET, Date.now())!;
    expect(ziel).toEqual({ art: "adresse", wert: anfrageSchluessel("x@gmail.com", SECRET) });

    const r = await freischalten(ziel, "admin@example.org", w.deps);
    expect(r).toMatchObject({ status: "erledigt", art: "adresse", wert: "x@gmail.com", benachrichtigt: 1 });
    expect(freigabeFuer(w.freigaben(), "y@gmail.com")).toBeNull();
  });

  it("holt gescheiterte Benachrichtigungen beim zweiten Klick nach", async () => {
    const w = welt(["b@kreisblatt.example"]);
    await vermerkeAblehnung({ email: "a@kreisblatt.example", name: "A" }, w.deps);
    await vermerkeAblehnung({ email: "b@kreisblatt.example", name: "B" }, w.deps);
    const ziel = { art: "domain" as const, wert: "kreisblatt.example" };
    expect(await freischalten(ziel, "f", w.deps)).toMatchObject({ wartend: 2, benachrichtigt: 1 });
    expect(w.melden).toHaveBeenCalledOnce();
    expect(w.anfragen().adressen["b@kreisblatt.example"].benachrichtigt_am).toBeUndefined();
  });

  it("mailt niemanden doppelt, auch wenn ein Klick mittendrin scheitert", async () => {
    const w = welt();
    await vermerkeAblehnung({ email: "a@kreisblatt.example", name: "A" }, w.deps);
    const ziel = { art: "domain" as const, wert: "kreisblatt.example" };
    // Der Vermerk wird VOR dem Versand geschrieben: scheitert danach etwas,
    // findet der zweite Klick niemanden mehr, der noch wartet.
    const echt = w.deps.aendereAnfragen;
    // Jeder Schreibversuch NACH der ersten Freischalt-Mail scheitert.
    w.deps.aendereAnfragen = async (f) => {
      if (w.mails.some((m) => m.to === "a@kreisblatt.example")) throw new Error("gcs weg");
      return echt(f);
    };
    await freischalten(ziel, "f", w.deps).catch(() => null);
    w.deps.aendereAnfragen = echt;
    await freischalten(ziel, "f", w.deps);
    expect(w.mails.filter((m) => m.to === "a@kreisblatt.example")).toHaveLength(1);
  });

  it("verliert keine Freischalt-Mail, wenn der Versand mittendrin abbricht", async () => {
    const w = welt();
    await vermerkeAblehnung({ email: "a@kreisblatt.example", name: "A" }, w.deps);
    const ziel = { art: "domain" as const, wert: "kreisblatt.example" };
    // Abbruch mitten im Versand (Instanz eingefroren, Zeitlimit): nichts ging raus.
    const echt = { sende: w.deps.sende, melden: w.deps.melden, jetzt: w.deps.jetzt };
    w.deps.sende = async () => { throw new Error("abgebrochen"); };
    w.deps.melden = () => { throw new Error("Instanz weg"); };
    await expect(freischalten(ziel, "f", w.deps)).rejects.toThrow();
    // Später klickt der Betreiber noch einmal: die Person bekommt ihre Mail doch.
    Object.assign(w.deps, echt, { jetzt: () => new Date(Date.now() + 11 * 60_000) });
    expect(await freischalten(ziel, "f", w.deps)).toMatchObject({ benachrichtigt: 1 });
    expect(w.mails.filter((m) => m.to === "a@kreisblatt.example")).toHaveLength(1);
  });

  it("kennt einen Adress-Schlüssel ohne Anfrage nicht", async () => {
    const w = welt();
    const r = await freischalten({ art: "adresse", wert: "0".repeat(64) }, "f", w.deps);
    expect(r.status).toBe("unbekannt");
    expect(w.freigaben()).toEqual(KEINE_FREIGABEN);
  });
});
