import { NextRequest, NextResponse } from "next/server";
import {
  buildAuthUrl,
  callbackUri,
  randomToken,
  isOAuthConfigured,
  OAUTH_STATE_COOKIE,
  OAUTH_NONCE_COOKIE,
} from "@/lib/google-oauth";
import { packeZiel } from "@/lib/login-ziel";
import { apiServerError } from "@/lib/error-reporting/api-route";

// Startet den Google-Login: erzeugt state (CSRF) + nonce (Replay), legt sie in
// kurzlebige httpOnly-Cookies und leitet zur Google-Zustimmungsseite um.
//
// Der `state` traegt seit dem Login-Zwang ZWEI Dinge: den CSRF-Anteil und das
// Rücksprung-Ziel (`?next=`). Google reicht ihn unveraendert zurueck, ein
// zweites Cookie waere ueberfluessig. Verglichen wird beim Rueckweg nur der
// CSRF-Anteil — das Ziel wird dort erneut validiert (lib/login-ziel).
export async function GET(request: NextRequest) {
  try {
    if (!isOAuthConfigured()) {
      return NextResponse.json({ error: "Login nicht konfiguriert" }, { status: 503 });
    }

    const csrf = randomToken();
    const nonce = randomToken();
    const state = packeZiel(csrf, request.nextUrl.searchParams.get("next") ?? "/");
    const url = buildAuthUrl(callbackUri(request), state, nonce);

    const res = NextResponse.redirect(url);
    const cookieOpts = {
      httpOnly: true,
      secure: process.env.NODE_ENV === "production",
      sameSite: "lax" as const,
      path: "/",
      maxAge: 600, // 10 Minuten für den Hin- und Rückweg
    };
    // Im Cookie steht NUR der CSRF-Anteil, nicht das Ziel.
    res.cookies.set(OAUTH_STATE_COOKIE, csrf, cookieOpts);
    res.cookies.set(OAUTH_NONCE_COOKIE, nonce, cookieOpts);
    return res;
  } catch (err) {
    return apiServerError(err, request, { route: "auth-google-start" });
  }
}
