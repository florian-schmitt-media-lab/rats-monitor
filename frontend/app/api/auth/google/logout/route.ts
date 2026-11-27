import { NextRequest } from "next/server";
import { clearUserSessionCookie } from "@/lib/user-session";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Logout: löscht das Nutzer-Session-Cookie (rm_user).
export async function POST(request: NextRequest) {
  try {
    await clearUserSessionCookie();
    return Response.json({ success: true });
  } catch (err) {
    return apiServerError(err, request, { route: "auth-google-logout" });
  }
}
