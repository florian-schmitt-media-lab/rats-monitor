// DELETE /api/feedback-admin/<id> — hartes Löschen eines Feedbacks (JSON +
// Screenshot).
// PATCH  /api/feedback-admin/<id> — Body {handled: boolean}: als behandelt
// markieren bzw. wieder öffnen.
// Liegt hinter dem Passwort-Gate (proxy.ts schützt /api/feedback-admin).

import { NextRequest, NextResponse } from "next/server";
import { deleteFeedback, setFeedbackHandled } from "@/lib/feedback-store";
import { isValidFeedbackId } from "@/lib/feedback-record";
import { apiServerError } from "@/lib/error-reporting/api-route";

export async function DELETE(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  try {
    const { id } = await params;
    if (!isValidFeedbackId(id)) {
      return NextResponse.json({ ok: false, reason: "invalid-id" }, { status: 400 });
    }
    await deleteFeedback(id);
    return NextResponse.json({ ok: true });
  } catch (err) {
    return apiServerError(err, request, { route: "feedback-admin-delete" });
  }
}

export async function PATCH(
  request: NextRequest,
  { params }: { params: Promise<{ id: string }> },
) {
  try {
    const { id } = await params;
    if (!isValidFeedbackId(id)) {
      return NextResponse.json({ ok: false, reason: "invalid-id" }, { status: 400 });
    }
    const body = (await request.json().catch(() => null)) as { handled?: unknown } | null;
    if (typeof body?.handled !== "boolean") {
      return NextResponse.json({ ok: false, reason: "invalid-body" }, { status: 400 });
    }
    const record = await setFeedbackHandled(id, body.handled, new Date().toISOString());
    if (!record) {
      return NextResponse.json({ ok: false, reason: "not-found" }, { status: 404 });
    }
    return NextResponse.json({ ok: true, handledAt: record.handledAt ?? null });
  } catch (err) {
    return apiServerError(err, request, { route: "feedback-admin-handled" });
  }
}
