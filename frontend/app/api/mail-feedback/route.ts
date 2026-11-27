// GET /api/mail-feedback?t=<token> — Betreff und Versandzeit der Abo-Mail, aus
// der der Feedback-Dialog geöffnet wurde. Der Dialog zeigt damit, auf welche
// Mail sich das Feedback bezieht. Liegt hinter dem Login (proxy.ts) und gibt
// bewusst weder Empfänger noch Inhalt heraus: das Token steht in einer URL,
// die weitergeleitet werden kann.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { ermittleMailBezug } from "@/lib/mail-feedback/bezug";
import { leseMailAbzug } from "@/lib/mail-feedback/abzug-store";

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  try {
    const bezug = await ermittleMailBezug(request.nextUrl.searchParams.get("t"), {
      secret: (process.env.ANALYTICS_PSEUDONYM_SECRET ?? "").trim(),
      lese: leseMailAbzug,
    });
    if (!bezug) {
      return NextResponse.json({ ok: false, reason: "invalid-token" }, { status: 400 });
    }
    return NextResponse.json(
      {
        ok: true,
        betreff: bezug.betreff ?? null,
        gesendet: bezug.gesendet ?? null,
        art: bezug.art ?? null,
      },
      { headers: { "Cache-Control": "private, no-store" } },
    );
  } catch (err) {
    return apiServerError(err, request, { route: "mail-feedback" });
  }
}
