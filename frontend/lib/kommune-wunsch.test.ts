import { describe, expect, it } from "vitest";
import { buildKommuneWunschRecord, parseKommuneWunschBody, renderKommuneWunschMail } from "./kommune-wunsch";

describe("parseKommuneWunschBody", () => {
  it("lehnt einen Wunsch ohne Kommunen ab", () => {
    expect(parseKommuneWunschBody({ text: "   ", benachrichtigen: true, gebiet: "Emsland" })).toEqual({
      ok: false,
      reason: "text-fehlt",
    });
  });
});

describe("parseKommuneWunschBody – gültige Eingabe", () => {
  it("übernimmt Text, Häkchen und Gebiet, ohne Steuerzeichen, Zeilenumbrüche bleiben", () => {
    expect(
      parseKommuneWunschBody({ text: " Haselünne\u0007\nHaren ", benachrichtigen: false, gebiet: "Emsland" }),
    ).toEqual({ ok: true, text: "Haselünne\nHaren", benachrichtigen: false, gebiet: "Emsland" });
  });

  it("kappt überlange Eingaben", () => {
    const r = parseKommuneWunschBody({ text: "x".repeat(5_000), benachrichtigen: true, gebiet: "g".repeat(500) });
    expect(r.ok && r.text.length).toBe(2_000);
    expect(r.ok && r.gebiet.length).toBe(80);
  });

  it("verlangt ein echtes Ja/Nein für die Benachrichtigung", () => {
    expect(parseKommuneWunschBody({ text: "Haselünne", benachrichtigen: "ja", gebiet: "Emsland" })).toEqual({
      ok: false,
      reason: "benachrichtigen-fehlt",
    });
  });
});

describe("buildKommuneWunschRecord", () => {
  const session = { name: "Alex Muster", email: "a.muster@redaktion.example" };
  const ctx = { url: "https://example.test/gebiet", timestamp: "2026-09-23T10:00:00.000Z" };

  it("hängt Name und E-Mail aus der Session an, wenn benachrichtigt werden soll", () => {
    const r = buildKommuneWunschRecord({ text: "Haselünne", benachrichtigen: true, gebiet: "Emsland" }, session, ctx);
    expect(r).toMatchObject({
      type: "kommune-wunsch",
      name: "Alex Muster",
      email: "a.muster@redaktion.example",
      url: "https://example.test/gebiet",
      timestamp: "2026-09-23T10:00:00.000Z",
    });
    expect(r.message).toBe(
      "Kommunen-Wunsch (Reiter: Emsland)\n\nHaselünne\n\nBenachrichtigen, wenn verfügbar: ja",
    );
  });

  it("lässt Name und E-Mail ganz weg, wenn niemand benachrichtigt werden will", () => {
    const r = buildKommuneWunschRecord({ text: "Haselünne", benachrichtigen: false, gebiet: "" }, session, ctx);
    expect("name" in r).toBe(false);
    expect("email" in r).toBe(false);
    expect(r.message).toBe("Kommunen-Wunsch\n\nHaselünne\n\nBenachrichtigen, wenn verfügbar: nein");
  });
});

describe("renderKommuneWunschMail", () => {
  const session = { name: "Alex Muster", email: "a.muster@redaktion.example" };

  it("nennt die Kommunen im Betreff, einzeilig", () => {
    const m = renderKommuneWunschMail({ text: "Haselünne\r\nHaren", benachrichtigen: false, gebiet: "Emsland" }, session);
    expect(m.subject).toBe("[Ratsmonitor] Kommunen-Wunsch: Haselünne Haren");
  });

  it("setzt Reply-To und nennt den Absender nur bei gewünschter Benachrichtigung", () => {
    const mit = renderKommuneWunschMail({ text: "Haselünne", benachrichtigen: true, gebiet: "Emsland" }, session);
    expect(mit.replyTo).toBe("a.muster@redaktion.example");
    expect(mit.text).toContain("Alex Muster <a.muster@redaktion.example>");

    const ohne = renderKommuneWunschMail({ text: "Haselünne", benachrichtigen: false, gebiet: "Emsland" }, session);
    expect(ohne.replyTo).toBeUndefined();
    expect(ohne.text).not.toContain("a.muster@redaktion.example");
    expect(ohne.html).not.toContain("a.muster@redaktion.example");
  });

  it("escapt die Eingabe im HTML", () => {
    const m = renderKommuneWunschMail({ text: "<img src=x onerror=alert(1)>", benachrichtigen: false, gebiet: "<script>" }, session);
    expect(m.html).not.toContain("<img");
    expect(m.html).toContain("&lt;img src=x onerror=alert(1)&gt;");
    expect(m.html).not.toContain("<script>");
    expect(m.html).toContain("&lt;script&gt;");
  });
});

describe("Wunsch aus dem Storyalarm", () => {
  const session = { name: "Alex Muster", email: "a.muster@redaktion.example" };
  const ctx = { timestamp: "2026-10-12T10:00:00.000Z" };

  it("nimmt Quelle und Gebiete an; mit Gebieten darf der Text fehlen", () => {
    expect(
      parseKommuneWunschBody({
        text: "",
        benachrichtigen: true,
        gebiet: "Emsland",
        quelle: "storyalarm",
        gebiete: ["emsland", "quatsch", "osnabrueck", "emsland"],
      }),
    ).toEqual({
      ok: true,
      text: "",
      benachrichtigen: true,
      gebiet: "Emsland",
      quelle: "storyalarm",
      gebiete: ["emsland", "osnabrueck"],
    });
  });

  it("verlangt weiter Text, wenn kein gültiges Gebiet dabei ist", () => {
    expect(
      parseKommuneWunschBody({ text: "", benachrichtigen: true, gebiet: "", quelle: "storyalarm", gebiete: ["x"] }),
    ).toEqual({ ok: false, reason: "text-fehlt" });
    // Eine unbekannte Quelle wird nicht übernommen.
    const r = parseKommuneWunschBody({ text: "Melle", benachrichtigen: false, gebiet: "", quelle: "irgendwas" });
    expect(r).toEqual({ ok: true, text: "Melle", benachrichtigen: false, gebiet: "" });
  });

  it("nennt Storyalarm und die Gebiete in Eintrag und Mail", () => {
    const w = {
      text: "Melle",
      benachrichtigen: true,
      gebiet: "Osnabrück",
      quelle: "storyalarm" as const,
      gebiete: ["osnabrueck" as const, "emsland" as const],
    };
    const r = buildKommuneWunschRecord(w, session, ctx);
    expect(r.message.split("\n")[0]).toBe("Storyalarm-Wunsch für Landkreis Osnabrück, Emsland (Reiter: Osnabrück)");
    const m = renderKommuneWunschMail(w, session);
    expect(m.subject).toBe("[Ratsmonitor] Storyalarm-Wunsch: Landkreis Osnabrück, Emsland");
    expect(m.text).toContain("Storyalarm gewünscht für: Landkreis Osnabrück, Emsland");
    expect(m.text).toContain("Melle");
  });
});

import { wunschVermerk } from "./kommune-wunsch";

describe("wunschVermerk", () => {
  it("vermerkt einen Storyalarm-Wunsch für die gewählten Gebiete am Nutzerzustand", () => {
    expect(
      wunschVermerk({ text: "", benachrichtigen: true, gebiet: "Kreis Steinburg", quelle: "storyalarm", gebiete: ["steinburg"] }),
    ).toEqual({ art: "wunsch", gebiete: ["steinburg"], bescheid: true });
  });

  it("vermerkt nichts für den Kommunen-Wunsch aus dem Gebiets-Fenster oder ohne Gebiet", () => {
    expect(wunschVermerk({ text: "Bad Musterquell", benachrichtigen: true, gebiet: "Osnabrück" })).toBeNull();
    expect(
      wunschVermerk({ text: "Bad Musterquell", benachrichtigen: false, gebiet: "Osnabrück", quelle: "storyalarm", gebiete: [] }),
    ).toBeNull();
  });
});
