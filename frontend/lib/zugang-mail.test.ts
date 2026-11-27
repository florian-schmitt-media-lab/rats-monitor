import { describe, expect, it } from "vitest";
import { freischaltUrl, renderAnfrageMail, renderFreigabeMail } from "./zugang-mail";

const basis = {
  email: "m.muster@kreisblatt.example",
  name: "Max <Muster>",
  domain: "kreisblatt.example",
  freemail: false,
  wartend: 1,
  zeit: new Date("2026-10-15T12:32:00Z"),
  linkDomain: "https://ratsmonitor.example/zugang/freischalten?t=D",
  linkAdresse: "https://ratsmonitor.example/zugang/freischalten?t=A",
};

const OHNE_GEDANKENSTRICH = /\s[–—]\s/;

describe("Mail an den Betreiber bei abgewiesenem Login", () => {
  it("nennt Adresse, Domain, Zeit und beide Knöpfe", () => {
    const m = renderAnfrageMail(basis);
    expect(m.subject).toBe("Ratsmonitor: Zugang angefragt für kreisblatt.example");
    expect(m.text).toContain("m.muster@kreisblatt.example");
    expect(m.text).toContain("15.10.2026, 14:32 Uhr");
    expect(m.html).toContain(basis.linkDomain);
    expect(m.html).toContain(basis.linkAdresse);
    expect(m.html).toContain("Max &lt;Muster&gt;");
    expect(m.html).not.toContain("<Muster>");
    expect(m.replyTo).toBe("m.muster@kreisblatt.example");
  });

  it("bietet bei Freemail keine Domain-Freischaltung an", () => {
    const m = renderAnfrageMail({ ...basis, email: "x@gmail.com", domain: "gmail.com", freemail: true, linkDomain: null });
    expect(m.html).not.toContain("?t=D");
    expect(m.html).toContain("?t=A");
    expect(m.text).not.toMatch(/^gmail\.com freischalten/m);
  });

  it("nennt weitere Wartende derselben Domain", () => {
    expect(renderAnfrageMail({ ...basis, wartend: 3 }).text).toContain("3 Adressen");
  });

  it("schreibt ohne Gedankenstriche", () => {
    const m = renderAnfrageMail(basis);
    expect(m.text).not.toMatch(OHNE_GEDANKENSTRICH);
    expect(m.subject).not.toMatch(/[\r\n]/);
  });
});

describe("Mail an die Person nach der Freischaltung", () => {
  it("sagt, dass es geht, und verlinkt die Anmeldung", () => {
    const m = renderFreigabeMail({
      email: "m.muster@kreisblatt.example",
      art: "domain",
      domain: "kreisblatt.example",
      anmeldeUrl: "https://ratsmonitor.example/anmelden",
    });
    expect(m.subject).toBe("Dein Zugang zum Ratsmonitor ist freigeschaltet");
    expect(m.text).toContain("kreisblatt.example");
    expect(m.html).toContain('href="https://ratsmonitor.example/anmelden"');
    expect(m.text).not.toMatch(OHNE_GEDANKENSTRICH);
  });
});

describe("freischaltUrl", () => {
  it("baut den Link aus der festen App-Adresse", () => {
    expect(freischaltUrl("a.b", "https://x.example/")).toBe("https://x.example/zugang/freischalten?t=a.b");
    expect(freischaltUrl("a.b", undefined)).toBe("https://ratsmonitor.example.org/zugang/freischalten?t=a.b");
  });
});
