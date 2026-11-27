import { describe, it, expect } from "vitest";
import { entschaerfeLinks, mailAnsehenUrl } from "./ansicht";

describe("entschaerfeLinks", () => {
  it("nimmt jedem Link das Ziel, Text und Stil bleiben", () => {
    // Die Links einer Abo-Mail tragen Klick-Token mit dem Pseudonym der
    // Empfängerin; ein Klick in der Admin-Ansicht zählte als ihrer.
    const html =
      '<a href="https://r.example/api/klick?t=abc" style="color:#0f6fae;">Titel</a> ' +
      "<A HREF='https://x'>Zwei</A>";
    const aus = entschaerfeLinks(html);
    expect(aus).not.toMatch(/href/i);
    expect(aus).toContain('style="color:#0f6fae;">Titel</a>');
    expect(aus).toContain(">Zwei</A>");
  });
});

describe("mailAnsehenUrl", () => {
  it("baut den Link aus der festen App-Adresse, nie aus dem Host der Anfrage", () => {
    expect(mailAnsehenUrl("mv0r83xf-a4dad36d", undefined)).toBe(
      "https://ratsmonitor.example.org/api/feedback-admin/mv0r83xf-a4dad36d/mail",
    );
    expect(mailAnsehenUrl("x", "http://localhost:3106/")).toBe(
      "http://localhost:3106/api/feedback-admin/x/mail",
    );
  });
});
