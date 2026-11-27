import { describe, it, expect } from "vitest";
import { leseFeedbackParam, ohneFeedbackParam } from "./param";

describe("leseFeedbackParam", () => {
  it("liest das Token des Feedback-Knopfs", () => {
    expect(leseFeedbackParam("?feedback-mail=abc.def")).toBe("abc.def");
  });

  it("ein leerer Parameter öffnet den Dialog ohne Bezug", () => {
    // So kommt der Knopf aus einer Mail, die ohne Secret verschickt wurde.
    expect(leseFeedbackParam("?feedback-mail=")).toBe("");
  });

  it("ohne Parameter bleibt der Dialog zu", () => {
    expect(leseFeedbackParam("?q=Windpark")).toBeNull();
    expect(leseFeedbackParam("")).toBeNull();
  });
});

describe("ohneFeedbackParam", () => {
  it("entfernt nur den Feedback-Parameter, Pfad, Rest und Anker bleiben", () => {
    expect(ohneFeedbackParam("/explorer?q=Wind&feedback-mail=abc#x")).toBe(
      "/explorer?q=Wind#x",
    );
    expect(ohneFeedbackParam("/?feedback-mail=abc")).toBe("/");
  });
});
