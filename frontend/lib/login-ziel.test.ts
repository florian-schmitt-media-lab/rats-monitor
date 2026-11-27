import { describe, it, expect } from "vitest";
import { packeZiel, sicheresZiel, teileState } from "./login-ziel";

describe("sicheresZiel", () => {
  it("behält einen relativen Pfad samt Query", () => {
    expect(sicheresZiel("/explorer?stadt=Melle&q=Bauhof")).toBe(
      "/explorer?stadt=Melle&q=Bauhof"
    );
  });

  it("behält einen Pfad mit Hash", () => {
    expect(sicheresZiel("/pdf?src=abc#seite-3")).toBe("/pdf?src=abc#seite-3");
  });

  it("weist eine protokoll-relative Adresse ab", () => {
    // //evil.example sieht wie ein Pfad aus, führt aber auf eine fremde Domain.
    expect(sicheresZiel("//evil.example")).toBe("/");
    expect(sicheresZiel("//evil.example/pfad")).toBe("/");
  });

  it("weist absolute Adressen ab", () => {
    expect(sicheresZiel("https://evil.example/")).toBe("/");
    expect(sicheresZiel("http://evil.example/")).toBe("/");
  });

  it("weist javascript: und data: ab", () => {
    expect(sicheresZiel("javascript:alert(1)")).toBe("/");
    expect(sicheresZiel("data:text/html,<h1>x")).toBe("/");
  });

  it("weist Backslash-Tricks ab", () => {
    // Manche Browser lesen \\ wie // — das Ziel wäre dann eine fremde Domain.
    expect(sicheresZiel("/\\evil.example")).toBe("/");
    expect(sicheresZiel("\\\\evil.example")).toBe("/");
  });

  it("weist encodete Doppel-Slashes ab", () => {
    expect(sicheresZiel("/%2F%2Fevil.example")).toBe("/");
    expect(sicheresZiel("%2f%2fevil.example")).toBe("/");
  });

  it("liefert für Leeres und Fehlendes die Startseite", () => {
    expect(sicheresZiel(null)).toBe("/");
    expect(sicheresZiel("")).toBe("/");
    expect(sicheresZiel("   ")).toBe("/");
  });

  it("weist einen Pfad ohne führenden Slash ab", () => {
    expect(sicheresZiel("explorer")).toBe("/");
  });

  it("weist die Anmelde-Seite selbst ab", () => {
    // Sonst landete man nach dem Login wieder auf der Anmeldeseite.
    expect(sicheresZiel("/anmelden")).toBe("/");
    expect(sicheresZiel("/anmelden?next=/explorer")).toBe("/");
  });

  it("weist Steuerzeichen ab", () => {
    expect(sicheresZiel("/explorer\nSet-Cookie: x=1")).toBe("/");
  });
});

describe("packeZiel / teileState", () => {
  it("packt CSRF-Anteil und Ziel zusammen und wieder auseinander", () => {
    const state = packeZiel("abc123", "/explorer?stadt=Melle");
    expect(teileState(state)).toEqual({
      csrf: "abc123",
      ziel: "/explorer?stadt=Melle",
    });
  });

  it("verträgt ein Ziel mit Trennzeichen im Pfad", () => {
    const state = packeZiel("abc123", "/pdf?src=a|b&q=x");
    expect(teileState(state).ziel).toBe("/pdf?src=a|b&q=x");
  });

  it("liefert ohne Ziel die Startseite", () => {
    expect(teileState(packeZiel("abc123", "/"))).toEqual({ csrf: "abc123", ziel: "/" });
  });

  it("validiert das Ziel beim Auspacken erneut", () => {
    // Der state kommt vom Client zurück — die Prüfung beim Packen allein reicht
    // nicht, ein manipulierter state käme sonst durch.
    const boese = packeZiel("abc123", "/") .replace(/\|.*/, "|https://evil.example");
    expect(teileState(boese).ziel).toBe("/");
  });

  it("verträgt einen state ohne Trennzeichen (Alt-Flow)", () => {
    expect(teileState("nur-csrf")).toEqual({ csrf: "nur-csrf", ziel: "/" });
  });

  it("verträgt einen leeren state", () => {
    expect(teileState("")).toEqual({ csrf: "", ziel: "/" });
  });
});
