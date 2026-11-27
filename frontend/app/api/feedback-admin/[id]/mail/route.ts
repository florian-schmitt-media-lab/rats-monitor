// GET /api/feedback-admin/<feedback-id>/mail — die Abo-Mail, zu der ein
// Feedback gegeben wurde, so wie sie verschickt wurde (HTML aus dem Abzug im
// privaten Bucket). Hinter dem Passwort-Gate (proxy.ts schützt
// /api/feedback-admin). Adressiert über die Feedback-Id, nie über eine frei
// wählbare Mail-Id: nur Mails, zu denen es ein Feedback gibt, sind abrufbar.
//
// Das HTML ist unser eigenes Mail-Rendering, enthält aber Fremdtext aus den
// RIS (escaped). Zweiter Boden: CSP `sandbox` ohne Skripte, kein Nachladen.
// Die Links sind entschärft (lib/mail-feedback/ansicht.ts): angesehen, nicht bedient.

import { NextRequest, NextResponse } from "next/server";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { readFeedback } from "@/lib/feedback-store";
import { leseMailAbzug } from "@/lib/mail-feedback/abzug-store";
import { entschaerfeLinks } from "@/lib/mail-feedback/ansicht";

export const dynamic = "force-dynamic";

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  try {
    const { id } = await params;
    const mailId = (await readFeedback(id))?.mail?.mailId;
    const abzug = mailId ? await leseMailAbzug(mailId) : null;
    const html = typeof abzug?.html === "string" ? abzug.html : null;
    if (!html) {
      return new NextResponse("Der Abzug dieser Mail ist nicht (mehr) vorhanden.", {
        status: 404,
        headers: { "Content-Type": "text/plain; charset=utf-8" },
      });
    }
    return new NextResponse(entschaerfeLinks(html), {
      status: 200,
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Content-Security-Policy":
          "sandbox; default-src 'none'; style-src 'unsafe-inline'; img-src data:",
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, no-store",
      },
    });
  } catch (err) {
    return apiServerError(err, request, { route: "feedback-admin-mail" });
  }
}
