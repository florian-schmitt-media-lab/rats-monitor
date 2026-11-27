import { describe, it, expect } from "vitest";
import { renderFeedbackEmail, type FeedbackPayload } from "./feedback-email";

const opts = { appName: "Ratsmonitor Explorer" };

const payload = (over: Partial<FeedbackPayload> = {}): FeedbackPayload => ({
  message: "Das ist ein Test-Feedback.",
  ...over,
});

describe("renderFeedbackEmail — Subject", () => {
  it("enthält den App-Namen und die (gekürzte) Nachricht", () => {
    const { subject } = renderFeedbackEmail(payload({ message: "Toll gemacht" }), opts);
    expect(subject).toContain("Ratsmonitor Explorer");
    expect(subject).toContain("Toll gemacht");
    expect(subject).toContain("[Feedback]");
  });

  it("kürzt eine lange Nachricht im Subject auf ~80 Zeichen", () => {
    const long = "A".repeat(200);
    const { subject } = renderFeedbackEmail(payload({ message: long }), opts);
    expect(subject.length).toBeLessThan(120);
    expect(subject).toContain("…");
  });

  it("entfernt Zeilenumbrüche aus dem Subject (kein Header-Injection)", () => {
    const { subject } = renderFeedbackEmail(
      payload({ message: "Zeile1\r\nBcc: evil@example.com" }),
      opts,
    );
    expect(subject).not.toMatch(/[\r\n]/);
  });
});

describe("renderFeedbackEmail — HTML", () => {
  it("enthält die Feedback-Nachricht (escaped)", () => {
    const { html } = renderFeedbackEmail(payload({ message: "Sehr hilfreich!" }), opts);
    expect(html).toContain("Sehr hilfreich!");
  });

  it("zeigt 'anonym' wenn weder Name noch E-Mail vorhanden sind", () => {
    const { html } = renderFeedbackEmail(payload(), opts);
    expect(html).toContain("anonym");
  });

  it("zeigt Name und E-Mail wenn vorhanden", () => {
    const { html } = renderFeedbackEmail(
      payload({ name: "Erika Musterfrau", email: "erika@example.com" }),
      opts,
    );
    expect(html).toContain("Erika Musterfrau");
    expect(html).toContain("erika@example.com");
    expect(html).not.toContain(">anonym<");
  });

  it("rendert die Filter-Zeilen", () => {
    const { html } = renderFeedbackEmail(
      payload({ filters: ["Stadt: Melle", "Vorlagenart: Antrag"] }),
      opts,
    );
    expect(html).toContain("Stadt: Melle");
    expect(html).toContain("Vorlagenart: Antrag");
  });

  it("zeigt 'Keine Filter aktiv' wenn keine Filter gesetzt sind", () => {
    expect(renderFeedbackEmail(payload({ filters: [] }), opts).html).toContain(
      "Keine Filter aktiv",
    );
    expect(renderFeedbackEmail(payload(), opts).html).toContain("Keine Filter aktiv");
  });

  it("rendert die counts als 'X von Y'", () => {
    const { html } = renderFeedbackEmail(
      payload({ counts: { shown: 12, total: 340 } }),
      opts,
    );
    expect(html).toContain("12 von 340");
  });

  it("nennt die Sitzungstreffer zusaetzlich, wenn welche dabei sind", () => {
    const { html, text } = renderFeedbackEmail(
      payload({ counts: { shown: 27, total: 3940, sitzungen: 11 } }),
      opts,
    );
    expect(html).toContain("27 von 3940");
    expect(html).toContain("11 Protokolle");
    expect(text).toContain("11 Protokolle");
  });

  it("nennt keine Protokolle, wenn es keine Sitzungstreffer gibt", () => {
    const { html } = renderFeedbackEmail(
      payload({ counts: { shown: 27, total: 3940, sitzungen: 0 } }),
      opts,
    );
    expect(html).not.toContain("Protokolle");
  });

  it("zeigt den Screenshot-Hinweis nur wenn hasScreenshot true ist", () => {
    expect(renderFeedbackEmail(payload({ hasScreenshot: true }), opts).html).toContain(
      "Screenshot",
    );
    expect(renderFeedbackEmail(payload({ hasScreenshot: false }), opts).html).not.toContain(
      "Screenshot im Anhang",
    );
  });

  it("rendert Breadcrumbs", () => {
    const { html } = renderFeedbackEmail(
      payload({
        breadcrumbs: [
          { t: Date.now(), type: "click", message: "Filter geöffnet" },
          { t: Date.now(), type: "navigation", message: "/pdf aufgerufen" },
        ],
      }),
      opts,
    );
    expect(html).toContain("Filter geöffnet");
    expect(html).toContain("/pdf aufgerufen");
  });

  it("escaped eine bösartige Nachricht (kein HTML-Injection)", () => {
    const { html } = renderFeedbackEmail(
      payload({ message: "<script>alert('xss')</script>" }),
      opts,
    );
    expect(html).not.toContain("<script>alert");
    expect(html).toContain("&lt;script&gt;");
  });

  it("verlinkt url und shareUrl klickbar", () => {
    const { html } = renderFeedbackEmail(
      payload({
        url: "https://ratsmonitor.example/?stadt=Melle",
        shareUrl: "https://ratsmonitor.example/?stadt=Melle&art=Antrag",
      }),
      opts,
    );
    expect(html).toContain('href="https://ratsmonitor.example/?stadt=Melle"');
    expect(html).toContain("art=Antrag");
  });
});

describe("renderFeedbackEmail — Text", () => {
  it("enthält die Nachricht und die Filter-Zeilen", () => {
    const { text } = renderFeedbackEmail(
      payload({ message: "Klartext-Feedback", filters: ["Stadt: Melle"] }),
      opts,
    );
    expect(text).toContain("Klartext-Feedback");
    expect(text).toContain("Stadt: Melle");
  });
});

describe("renderFeedbackEmail — Feedback zu einer Abo-Mail", () => {
  const mail = {
    mailId: "20261009-a1b2c3d4-0f1e2d3c",
    art: "gremium" as const,
    takt: "taeglich",
    betreff: "Täglich: 3 Neuigkeiten aus 1 Gremium",
    gesendet: "2026-10-09T05:00:00Z",
    empfaenger: "t.beispiel@redaktion.example",
    abos: [{ aboId: "g1", titel: "Bauausschuss <Melle>" }],
    angemeldetAls: "a.muster@redaktion.example",
  };

  it("nennt die Mail: Betreff, Art, Versandzeit, Empfänger, Abos und den Link zum Abzug", () => {
    const { subject, html, text } = renderFeedbackEmail(
      payload({ type: "mail-feedback", mail }),
      { ...opts, mailAnsehenUrl: "https://r.example/api/feedback-admin/x/mail" },
    );
    expect(subject).toContain("[Feedback zur Mail]");
    for (const teil of [html, text]) {
      expect(teil).toContain("Täglich: 3 Neuigkeiten aus 1 Gremium");
      expect(teil).toContain("Gremien-Abo");
      expect(teil).toContain("09.10.2026, 07:00");
      expect(teil).toContain("t.beispiel@redaktion.example");
      expect(teil).toContain("a.muster@redaktion.example");
      expect(teil).toContain("20261009-a1b2c3d4-0f1e2d3c");
      expect(teil).toContain("https://r.example/api/feedback-admin/x/mail");
    }
    expect(html).toContain("Bauausschuss &lt;Melle&gt;");
  });

  it("sagt, wenn der Abzug der Mail fehlt", () => {
    const { html } = renderFeedbackEmail(
      payload({ type: "mail-feedback", mail: { mailId: mail.mailId, abzugFehlt: true } }),
      opts,
    );
    expect(html).toContain("Abzug der Mail nicht gefunden");
  });

  it("ohne Mail-Bezug keine Mail-Sektion", () => {
    const { html } = renderFeedbackEmail(payload(), opts);
    expect(html).not.toContain("Abo-Mail");
  });
});

describe("renderFeedbackEmail — Knopf ohne gültigen Bezug", () => {
  it("sagt, dass das Feedback aus einer Mail kam, auch ohne Token", () => {
    const { subject, html, text } = renderFeedbackEmail(
      payload({ type: "mail-feedback", mail: { mailId: "", ohneBezug: true } }),
      opts,
    );
    expect(subject).toContain("[Feedback zur Mail]");
    for (const teil of [html, text]) {
      expect(teil).toContain("ohne gültigen Bezug");
      expect(teil).not.toContain("Mail-Id");
    }
  });
});
