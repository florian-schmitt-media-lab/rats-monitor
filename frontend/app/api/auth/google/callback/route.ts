import { NextRequest, NextResponse } from "next/server";
import {
  callbackUri,
  exchangeCodeForIdToken,
  verifyGoogleIdToken,
  OAUTH_STATE_COOKIE,
  OAUTH_NONCE_COOKIE,
} from "@/lib/google-oauth";
import { setUserSessionCookie } from "@/lib/user-session";
import { schreibeJournalEvent } from "@/lib/analytics/journal-store";
import { pseudonymAusEnv } from "@/lib/analytics/kennung";
import { istAusgeschlossen } from "@/lib/analytics/ausschluss";
import { sicheresZiel, teileState } from "@/lib/login-ziel";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { getAllowRules } from "@/lib/auth-rules";
import { pruefeZugang } from "@/lib/zugang-pruefung";
import { ladeFreigaben, zugangDeps } from "@/lib/zugang-store";
import { vermerkeAblehnung } from "@/lib/zugang-ablauf";
import { ABGELEHNT_COOKIE, abgelehntCookieWert } from "@/lib/zugang-anfrage";
import { nachDerAntwort } from "@/lib/nach-der-antwort";

// Rücksprung von Google: Code gegen ID-Token tauschen, state+nonce prüfen,
// Allowlist checken, Session-Cookie setzen.
//
// Bei Erfolg geht es auf das Ziel aus dem `state` (die Adresse, die der Nutzer
// eigentlich wollte). Bei Ablehnung auf `/anmelden?abgelehnt=1` — die Seite
// nennt dort die Domain (Cookie rm_abgelehnt), und der Betreiber bekommt eine Mail
// mit Freischalt-Knopf (lib/zugang-ablauf.ts). Vor dem
// Login-Zwang ging beides auf die Startseite; die wäre jetzt selbst gesperrt.
function zielRedirect(request: NextRequest, ziel: string): NextResponse {
  const res = NextResponse.redirect(new URL(sicheresZiel(ziel), request.url));
  // Flow-Cookies in jedem Fall aufräumen.
  res.cookies.delete(OAUTH_STATE_COOKIE);
  res.cookies.delete(OAUTH_NONCE_COOKIE);
  return res;
}

function anmeldenRedirect(request: NextRequest, status: "abgelehnt" | "fehler"): NextResponse {
  const url = new URL("/anmelden", request.url);
  url.searchParams.set(status, "1");
  const res = NextResponse.redirect(url);
  res.cookies.delete(OAUTH_STATE_COOKIE);
  res.cookies.delete(OAUTH_NONCE_COOKIE);
  // Eine ältere Ablehnung darf den Text eines späteren Abbruchs nicht färben.
  res.cookies.delete({ name: ABGELEHNT_COOKIE, path: "/anmelden" });
  return res;
}

export async function GET(request: NextRequest) {
  const params = request.nextUrl.searchParams;

  // Nutzer hat bei Google abgebrochen/abgelehnt.
  if (params.get("error")) return anmeldenRedirect(request, "abgelehnt");

  const code = params.get("code");
  const state = params.get("state");
  const savedCsrf = request.cookies.get(OAUTH_STATE_COOKIE)?.value;
  const nonce = request.cookies.get(OAUTH_NONCE_COOKIE)?.value;

  // Der state trägt CSRF-Anteil UND Rücksprung-Ziel (s. start/route.ts).
  const { csrf, ziel } = teileState(state ?? "");

  // CSRF-Schutz: der CSRF-Anteil aus der URL muss dem Cookie entsprechen.
  if (!code || !state || !savedCsrf || csrf !== savedCsrf || !nonce) {
    return anmeldenRedirect(request, "fehler");
  }

  try {
    const idToken = await exchangeCodeForIdToken(code, callbackUri(request));
    const identity = await verifyGoogleIdToken(idToken, nonce);

    const zugang = await pruefeZugang(identity.email, {
      rules: getAllowRules(),
      ladeFreigaben,
      melden: (err) =>
        void reportServerError(err, {
          source: "server-api",
          url: request.url,
          custom_context: { route: "auth-google-callback", step: "freigaben-lesen" },
        }),
    });

    if (!zugang.erlaubt) {
      // Keine Fehler-Mail (erwarteter Fall), aber eine Anfrage-Mail an den Betreiber,
      // nach der Antwort: die Person wartet nicht auf GCS und Resend.
      const res = anmeldenRedirect(request, "abgelehnt");
      res.cookies.set(ABGELEHNT_COOKIE, abgelehntCookieWert(zugang.domain), {
        httpOnly: true,
        sameSite: "lax",
        secure: process.env.NODE_ENV === "production",
        path: "/anmelden",
        maxAge: 600,
      });
      nachDerAntwort(async () => {
        try {
          const grund = await vermerkeAblehnung(
            { email: identity.email, name: identity.name },
            zugangDeps({ route: "auth-google-callback", url: request.url }),
          );
          if (grund === "voll") {
            // Die Person liest „… ist informiert"; das muss dann auch stimmen.
            await reportServerError(new Error("zugang/anfragen.json ist voll, Anfrage nicht vermerkt"), {
              source: "server-api",
              url: request.url,
              custom_context: { route: "auth-google-callback", step: "anfragen-voll", domain: zugang.domain },
            });
          }
          await schreibeJournalEvent({
            quelle: "web",
            nutzer: null,
            events: [{
              art: "feature",
              zeit: new Date().toISOString(),
              name: "login_abgelehnt",
              detail: { mail: grund },
            }],
          });
        } catch (err) {
          await reportServerError(err, {
            source: "server-api",
            url: request.url,
            custom_context: { route: "auth-google-callback", step: "anfrage-vermerken" },
          });
        }
      });
      return res;
    }

    await setUserSessionCookie(identity, { frei: zugang.frei });
    // Anmeldung zählen. Das Ereignis ist der Anker der Erstlogin-Kurve
    // („bisher haben sich N verschiedene Personen je eingeloggt") und stellt
    // sicher, dass auch jemand zählt, der sich anmeldet und dann nichts tut.
    // `schreibeJournalEvent` wirft nie — eine Anmeldung darf niemals daran
    // scheitern, dass GCS gerade schlecht gelaunt ist.
    //
    // GEWARTET wird trotzdem: ein `void` ohne await überlebt auf Vercel den
    // Response nicht zuverlässig (die Funktion darf danach einfrieren), und
    // verloren ginge ausgerechnet das Ereignis, dessen einziger Zweck der
    // Nutzer ist, „der sich anmeldet und dann nichts tut". Der Redirect darf
    // die ~100 ms warten; er kommt in JEDEM Fall, weil der Aufruf nie wirft.
    if (!istAusgeschlossen(identity.email)) {
      await schreibeJournalEvent({
        quelle: "web",
        nutzer: pseudonymAusEnv(identity.email),
        events: [{ art: "feature", zeit: new Date().toISOString(), name: "login", detail: { weg: "google" } }],
      });
    }
    return zielRedirect(request, ziel);
  } catch (err) {
    // Unerwarteter Fehler im Token-Tausch/Verify: still reporten (kein sichtbarer
    // 500, der Nutzer bekommt den ?login=error-Hinweis), damit wir es mitkriegen.
    void reportServerError(err, {
      source: "server-api",
      url: request.url,
      custom_context: { route: "auth-google-callback" },
    });
    return anmeldenRedirect(request, "fehler");
  }
}
