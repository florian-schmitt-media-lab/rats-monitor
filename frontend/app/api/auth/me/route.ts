import { NextRequest } from "next/server";
import { getUserSession } from "@/lib/user-session";
import { isOAuthConfigured } from "@/lib/google-oauth";
import { apiServerError } from "@/lib/error-reporting/api-route";
import { themenUiUnlockedForRequest } from "@/lib/themen-access";
import { promptLoopUnlockedForRequest } from "@/lib/prompt-loop-access";
import { getSummaryPromptArtifact } from "@/lib/summary-prompt-data";
import { zusammenfassbareArten } from "@/lib/summary-prompt-artifact";
import { nutzungFuerClient } from "@/lib/analytics/nutzung-client";

// Wer ist eingeloggt? Liefert { user, loginConfigured, themenUi, promptLoopUi,
// promptLoopUrl, zusammenfassbareArten }. Der Client entscheidet daran, ob
// überhaupt ein Login-Button und ob Login- oder Logout-UI gezeigt wird.
//
// **Warum die Vorlagenarten hier hängen.** Der Erstellen-Knopf für fehlende
// Kurzzusammenfassungen darf nur bei Arten erscheinen, für die die Pipeline
// einen Prompt hat. Diese Liste steht in Python (`summary_prompt.PROMPTS`) und
// kommt als Artefakt; eine TS-Kopie würde beim nächsten Eintrag still
// auseinanderlaufen. Den Artefakt-Loader stattdessen in `/explorer/page.tsx`
// und `/vorlage/.../page.tsx` zu rufen, hätte beiden Seiten das Vorrendern
// genommen (er liest mit `cache: "no-store"`) — hier kostet er nichts, weil ein
// Route-Handler ohnehin dynamisch ist. Genau der Grund, aus dem schon die zwei
// Beta-Freigaben hier liegen.
//
// **Warum die zwei Beta-Freigaben hier hängen und nicht mehr in
// `app/explorer/page.tsx`:** Sie lesen das `rm_user`-Cookie. Ein `cookies()`
// irgendwo im Render-Baum macht die ganze Route dynamisch — damit war /explorer
// von ISR ausgeschlossen und rendert seine ~10 MB pro Request neu. Ein
// Route-Handler ist ohnehin dynamisch, hier kostet der Cookie-Zugriff also
// nichts. `AppChrome` holt diese Antwort ohnehin schon genau einmal pro
// Seitenaufruf, es kommt kein zusätzlicher Roundtrip dazu.
//
// Sichtbare Folge: Themen-Register-Knopf, Prompt-Loop-Knopf und Themen-Chips
// erscheinen für Beta-Nutzer erst nach dieser Antwort statt schon im
// Server-HTML — dasselbe Verhalten wie der Anmeldezustand in der Kopfleiste.
export async function GET(request: NextRequest) {
  try {
    // Bewusst AUCH ohne konfigurierten Login berechnen: die globalen Schalter
    // (localhost, THEMEN_UI=1) brauchen keine Session (s. lib/themen-access.ts).
    const [themenUi, promptLoopUi, promptArtefakt] = await Promise.all([
      themenUiUnlockedForRequest(),
      promptLoopUnlockedForRequest(),
      getSummaryPromptArtifact(),
    ]);
    const beta = {
      themenUi,
      promptLoopUi,
      promptLoopUrl: process.env.PROMPT_LOOP_URL ?? null,
      // Leer, wenn das Artefakt ausfällt: dann bietet keine Karte das Erstellen
      // an, statt einen Knopf zu zeigen, der am Server scheitern müsste.
      zusammenfassbareArten: zusammenfassbareArten(promptArtefakt),
    };

    const loginConfigured = isOAuthConfigured() && Boolean(process.env.USER_SESSION_SECRET);
    if (!loginConfigured) {
      return Response.json({ user: null, loginConfigured: false, nutzung: null, ...beta });
    }
    const user = await getUserSession();
    // Pseudonym + Ausschluss für das PostHog-Browser-Skript (PosthogTracker).
    const nutzung = user ? nutzungFuerClient(user.email) : null;
    return Response.json({ user, loginConfigured: true, nutzung, ...beta });
  } catch (err) {
    return apiServerError(err, request, { route: "auth-me" });
  }
}
