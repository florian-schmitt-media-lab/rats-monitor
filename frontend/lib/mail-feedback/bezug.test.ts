// Golden-Vektor: das Token steht Zeichen für Zeichen in
// `test_analytics_pseudonym.py` (MAILFB_GOLDEN). Python signiert es in
// `abo_mail.feedback_knopf`, hier wird es geprüft.
import { describe, it, expect } from "vitest";
import { ermittleMailBezug, pruefeMailFeedbackToken, istMailId } from "./bezug";

const SECRET = "testgeheimnis-0123456789abcdef";
const MAIL_ID = "20261009-a1b2c3d4-0f1e2d3c";
const GOLDEN =
  "eyJtIjoiMjAyNjEwMDktYTFiMmMzZDQtMGYxZTJkM2MifQ" +
  ".GdWk51jBNzSR9OmzV-Xi0NDe_GmR6iI2ITRUibuFHpg";
// Klick-Token aus klick-token.test.ts: gültig signiert, aber andere Verwendung.
const KLICK =
  "eyJ6IjoiL3BkZj9zcmM9bWVsbGUlMkZhLnBkZiZxPVdpbmRwYXJrIiwibiI6IjBjYzdlMzliZDUzOThhOTMiLCJtIjoiMjAyNjA4MjQtYTFiMmMzZDQifQ.6YFbMbGvW2RIpzn4NQ9oXv9UC0eKbE6lnFWzQ5dGrC8";

const ABZUG = {
  mail_id: MAIL_ID,
  art: "gremium",
  takt: "taeglich",
  abos: [{ abo_id: "g1", titel: "Bauausschuss Melle" }],
  empfaenger: "t.beispiel@redaktion.example",
  betreff: "Täglich: 3 Neuigkeiten aus 1 Gremium",
  html: "<p>x</p>",
  text: "x",
  resend_id: "r1",
  gesendet: "2026-10-09T05:00:00Z",
};

describe("pruefeMailFeedbackToken", () => {
  it("liest die Mail-Id aus dem von Python signierten Token", () => {
    expect(pruefeMailFeedbackToken(GOLDEN, SECRET)).toBe(MAIL_ID);
  });

  it("nimmt kein Klick-Token, kein gefälschtes und keines ohne Secret", () => {
    expect(pruefeMailFeedbackToken(KLICK, SECRET)).toBeNull();
    expect(pruefeMailFeedbackToken(GOLDEN.slice(0, -2) + "AA", SECRET)).toBeNull();
    expect(pruefeMailFeedbackToken(GOLDEN, "")).toBeNull();
    expect(pruefeMailFeedbackToken("", SECRET)).toBeNull();
  });
});

describe("istMailId", () => {
  it("lässt nur das Format aus mail_archiv.MAIL_ID_RE durch", () => {
    expect(istMailId(MAIL_ID)).toBe(true);
    expect(istMailId("20261009--0f1e2d3c")).toBe(true);
    expect(istMailId("../../feedback/x")).toBe(false);
    expect(istMailId("20261009-a1b2c3d4-0f1e2d3c/../x")).toBe(false);
  });
});

describe("ermittleMailBezug", () => {
  it("kennt die Storyalarm-Mail als eigene Art", async () => {
    const bezug = await ermittleMailBezug(GOLDEN, {
      secret: SECRET,
      lese: async () => ({ ...ABZUG, art: "storyalarm", takt: "sofort" }),
    });
    expect(bezug?.art).toBe("storyalarm");
  });

  it("nennt Betreff, Art, Abos, Empfänger und wer angemeldet war", async () => {
    const bezug = await ermittleMailBezug(GOLDEN, {
      secret: SECRET,
      lese: async (id) => (id === MAIL_ID ? ABZUG : null),
      angemeldetAls: "a.muster@redaktion.example",
    });
    expect(bezug).toEqual({
      mailId: MAIL_ID,
      art: "gremium",
      takt: "taeglich",
      betreff: "Täglich: 3 Neuigkeiten aus 1 Gremium",
      gesendet: "2026-10-09T05:00:00Z",
      empfaenger: "t.beispiel@redaktion.example",
      abos: [{ aboId: "g1", titel: "Bauausschuss Melle" }],
      angemeldetAls: "a.muster@redaktion.example",
    });
  });

  it("ohne gültiges Token gibt es keinen Bezug und keinen Lesezugriff", async () => {
    let gelesen = false;
    const bezug = await ermittleMailBezug(KLICK, {
      secret: SECRET,
      lese: async () => {
        gelesen = true;
        return ABZUG;
      },
    });
    expect(bezug).toBeNull();
    expect(gelesen).toBe(false);
  });

  it("fehlt der Abzug oder scheitert das Lesen, bleibt die Mail-Id stehen", async () => {
    expect(
      await ermittleMailBezug(GOLDEN, { secret: SECRET, lese: async () => null }),
    ).toEqual({ mailId: MAIL_ID, abzugFehlt: true });
    expect(
      await ermittleMailBezug(GOLDEN, {
        secret: SECRET,
        lese: async () => {
          throw new Error("GCS weg");
        },
      }),
    ).toEqual({ mailId: MAIL_ID, abzugFehlt: true });
  });

  it("übernimmt aus dem Abzug nur Zeichenketten und bekannte Arten", async () => {
    const bezug = await ermittleMailBezug(GOLDEN, {
      secret: SECRET,
      lese: async () => ({ art: "<script>", betreff: 42, abos: [{ abo_id: 1 }, "x"] }),
    });
    expect(bezug).toEqual({ mailId: MAIL_ID, abos: [] });
  });
});
