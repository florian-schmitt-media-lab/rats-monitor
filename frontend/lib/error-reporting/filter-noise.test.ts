import { describe, it, expect } from "vitest";
import { extractMessage, isTransientNetworkError } from "./filter-noise";

describe("extractMessage", () => {
  it("liest die Message aus einer Error-Instanz", () => {
    expect(extractMessage(new Error("kaputt"))).toBe("kaputt");
  });

  it("liest die Message aus einem Plain-Object mit .message", () => {
    expect(extractMessage({ message: "auch kaputt" })).toBe("auch kaputt");
  });

  it("gibt einen Bare-String unverändert zurück", () => {
    expect(extractMessage("Failed to fetch")).toBe("Failed to fetch");
  });

  it("ist null-/undefined-sicher und liefert dann einen leeren String", () => {
    expect(extractMessage(null)).toBe("");
    expect(extractMessage(undefined)).toBe("");
    expect(extractMessage({})).toBe("");
    expect(extractMessage(42)).toBe("");
  });
});

describe("isTransientNetworkError", () => {
  // Positiv: die genau beobachtete Signatur aus der Warmup-Mail (Chrome) ...
  it("erkennt Chrome-'Failed to fetch'", () => {
    expect(isTransientNetworkError(new TypeError("Failed to fetch"))).toBe(true);
  });

  // ... und die browsertypischen Varianten derselben Transport-Klasse.
  it("erkennt Safari-'Load failed'", () => {
    expect(isTransientNetworkError(new TypeError("Load failed"))).toBe(true);
  });

  it("erkennt Firefox-'NetworkError when attempting to fetch resource.'", () => {
    expect(
      isTransientNetworkError(
        new TypeError("NetworkError when attempting to fetch resource."),
      ),
    ).toBe(true);
  });

  it("erkennt iOS-'The network connection was lost.'", () => {
    expect(
      isTransientNetworkError(new Error("The network connection was lost.")),
    ).toBe(true);
  });

  it("erkennt einen AbortError anhand seines Namens (auch ohne passende Message)", () => {
    const err = new Error("signal is aborted without reason");
    err.name = "AbortError";
    expect(isTransientNetworkError(err)).toBe(true);
  });

  it("greift auch bei Bare-String- und Plain-Object-Reasons (Promise-Rejections)", () => {
    expect(isTransientNetworkError("Failed to fetch")).toBe(true);
    expect(isTransientNetworkError({ message: "Load failed" })).toBe(true);
  });

  // Negativ: ein echter Service-Fehler kommt als "HTTP <status>" und MUSS
  // meldepflichtig bleiben — sonst maskiert der Filter einen kaputten Dienst.
  it("filtert NICHT den echten HTTP-Status-Fehler des Such-Service", () => {
    expect(isTransientNetworkError(new Error("Volltextsuche HTTP 500"))).toBe(
      false,
    );
    expect(
      isTransientNetworkError(new Error("Suchindex-Warmup HTTP 503")),
    ).toBe(false);
  });

  it("filtert NICHT einen echten App-Bug (z.B. TypeError im eigenen Code)", () => {
    expect(
      isTransientNetworkError(
        new TypeError("Cannot read properties of undefined (reading 'slug')"),
      ),
    ).toBe(false);
  });

  it("ist null-/undefined-/leer-sicher", () => {
    expect(isTransientNetworkError(null)).toBe(false);
    expect(isTransientNetworkError(undefined)).toBe(false);
    expect(isTransientNetworkError({})).toBe(false);
    expect(isTransientNetworkError("")).toBe(false);
  });
});
