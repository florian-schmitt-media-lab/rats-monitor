// GET /api/feedback-admin/<id>/screenshot?ext=<png|jpeg|webp> — streamt den
// Screenshot eines Feedbacks aus dem PRIVATEN Bucket. Liegt hinter dem
// Passwort-Gate (proxy.ts schützt /api/feedback-admin) → das Bild existiert
// nie an einer öffentlichen URL (keine Signed URLs, keine public objects).

import { NextRequest, NextResponse } from "next/server";
import { readScreenshot } from "@/lib/feedback-store";
import { apiServerError } from "@/lib/error-reporting/api-route";

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  try {
    const { id } = await params;
    const ext = request.nextUrl.searchParams.get("ext") ?? "";
    const shot = await readScreenshot(id, ext);
    if (!shot) {
      return NextResponse.json({ ok: false, reason: "not-found" }, { status: 404 });
    }
    return new NextResponse(new Uint8Array(shot.buffer), {
      status: 200,
      headers: {
        "Content-Type": shot.contentType,
        "Content-Length": String(shot.buffer.length),
        // Privat: nur im Browser des eingeloggten Admins zwischenspeichern.
        "Cache-Control": "private, max-age=300",
      },
    });
  } catch (err) {
    return apiServerError(err, request, { route: "feedback-admin-screenshot" });
  }
}
