"use server";

// Die Freischaltung hinter dem Knopf der Bestätigungsseite. Server Action
// statt API-Route: Next prüft dabei selbst, dass der POST von der eigenen
// Seite kommt (Origin), und der Knopf kann seinen Ladezustand zeigen.
// Wer es darf, entscheidet die Session (istZugangAdmin), was, das Token.

import { headers } from "next/headers";
import { getUserSession } from "@/lib/user-session";
import { istZugangAdmin } from "@/lib/zugang-pruefung";
import { pruefeZugangToken } from "@/lib/zugang-token";
import { freischalten, type FreischaltErgebnis } from "@/lib/zugang-ablauf";
import { zugangDeps } from "@/lib/zugang-store";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { schreibeJournalEvent } from "@/lib/analytics/journal-store";

export type AktionsStand = FreischaltErgebnis | { status: "start" | "verboten" | "fehler" };

export async function freischaltenAktion(_vorher: AktionsStand, form: FormData): Promise<AktionsStand> {
  const url = `${(await headers()).get("origin") ?? ""}/zugang/freischalten`;
  try {
    const session = await getUserSession();
    if (!session || !istZugangAdmin(session.email, process.env.ZUGANG_ADMIN_EMAILS)) {
      return { status: "verboten" };
    }
    const ziel = pruefeZugangToken(String(form.get("t") ?? ""), process.env.USER_SESSION_SECRET ?? "", Date.now());
    if (!ziel) return { status: "unbekannt" };

    const ergebnis = await freischalten(ziel, session.email, zugangDeps({ route: "zugang-freischalten", url }));
    if (ergebnis.status !== "unbekannt") {
      await schreibeJournalEvent({
        quelle: "web",
        // Ohne Person: das ist Betreuung, keine Nutzung der Redaktion.
        nutzer: null,
        events: [{
          art: "feature",
          zeit: new Date().toISOString(),
          name: "zugang_freigeschaltet",
          detail: { art: ergebnis.art, wartend: ergebnis.wartend, benachrichtigt: ergebnis.benachrichtigt },
        }],
      });
    }
    return ergebnis;
  } catch (err) {
    await reportServerError(err, {
      source: "server-api",
      url,
      custom_context: { route: "zugang-freischalten" },
    });
    return { status: "fehler" };
  }
}
