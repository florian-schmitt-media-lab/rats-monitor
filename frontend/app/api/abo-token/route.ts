import { NextRequest } from "next/server";
import { getUserSession } from "@/lib/user-session";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { signiereAboToken, ABO_TOKEN_GUELTIG_MS } from "@/lib/abo-token";

// Stellt dem angemeldeten Browser ein kurzlebiges Token für den Abo-Dienst aus.
//
// Der Dienst (Cloud Run, Python) wird direkt aus dem Browser gerufen, weil eine
// Vorschau 40 bis 90 Sekunden dauert und damit in das Zeitlimit einer
// Vercel-Funktion liefe. Er kann die Anmeldung also nicht selbst sehen. Dieses
// Token ist die Brücke: Next kennt die Adresse aus dem Session-Cookie und
// beglaubigt sie mit dem gemeinsamen Geheimnis ABO_AUTH_SECRET.
//
// Die Route liegt hinter dem Login-Zwang (proxy.ts) — der zusätzliche
// getUserSession-Aufruf ist trotzdem kein doppelter Boden, sondern die Quelle
// der Adresse.

export const dynamic = "force-dynamic";

export async function GET(request: NextRequest) {
  try {
    const secret = process.env.ABO_AUTH_SECRET?.trim();
    const user = await getUserSession();
    if (!user?.email) {
      return Response.json({ error: "nicht angemeldet" }, { status: 401 });
    }
    // Ohne Secret gibt es kein Token — und der Client fällt auf den alten,
    // ungehärteten Weg zurück. Bewusst kein Fehler: eine fehlende Env-Var soll
    // die Themen-Seite nicht unbenutzbar machen, sie soll nur nicht so tun,
    // als wäre sie geschützt.
    if (!secret) {
      return Response.json({ token: null, email: user.email, konfiguriert: false });
    }
    const ablauf = Date.now() + ABO_TOKEN_GUELTIG_MS;
    return Response.json(
      {
        token: signiereAboToken(user.email, ablauf, secret),
        email: user.email,
        ablauf,
        konfiguriert: true,
      },
      { headers: { "Cache-Control": "no-store" } }
    );
  } catch (err) {
    return apiServerError(err, request, { route: "abo-token" });
  }
}
