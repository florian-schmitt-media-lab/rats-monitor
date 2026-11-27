import { NextRequest } from "next/server";
import { getUserSession } from "@/lib/user-session";
import { parsePreferences, type UserPreferences } from "@/lib/preferences";
import { loadPreferences, savePreferences } from "@/lib/preferences-store";
import { migriereHiddenZuGebiet } from "@/lib/gebiet";
import { kommunenAus } from "@/lib/kommunen-liste";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { getExplorerData } from "@/lib/explorer-data";
import { apiServerError } from "@/lib/error-reporting/api-route";

/**
 * Übersetzt ein Bestandsprofil (Ausblend-Liste) beim LESEN in das neue Schema.
 *
 * Bewusst hier und nicht beim Schreiben: ein Nutzer, der die App nach der
 * Umstellung nie öffnet, soll sein Alt-Profil unangetastet behalten. Wer sie
 * öffnet, bekommt sofort das neue Schema geliefert; geschrieben wird es erst bei
 * der nächsten echten Änderung.
 */
async function mitMigration(prefs: UserPreferences): Promise<UserPreferences> {
  if (prefs.gebiet !== null) return prefs;
  if (prefs.hiddenStaedte.length === 0) return prefs;
  // Beide Indexe (s. lib/kommunen-liste): eine Kommune, die nur Sitzungen
  // liefert, wuerde bei der Migration sonst still aus dem Gebiet fallen.
  const [vorlagen, sitzungen] = await Promise.all([
    getExplorerData(),
    getSitzungenData(),
  ]);
  const kommunen = kommunenAus([...vorlagen, ...sitzungen]);
  return { ...prefs, gebiet: migriereHiddenZuGebiet(prefs.hiddenStaedte, kommunen) };
}

// Per-Nutzer-Einstellungen (das persönliche Gebiet). Immer an eine gültige
// Session gebunden — ohne Login: 401.
export async function GET(request: NextRequest) {
  try {
    const session = await getUserSession();
    if (!session) {
      return Response.json({ error: "Nicht angemeldet" }, { status: 401 });
    }
    const prefs = await loadPreferences(session.email);
    return Response.json(await mitMigration(prefs));
  } catch (err) {
    return apiServerError(err, request, { route: "preferences-get" });
  }
}

export async function PUT(request: NextRequest) {
  try {
    const session = await getUserSession();
    if (!session) {
      return Response.json({ error: "Nicht angemeldet" }, { status: 401 });
    }
    let body: unknown;
    try {
      body = await request.json();
    } catch (err) {
      // Kaputter/abgeschnittener Body: NICHT still als leeres Objekt behandeln
      // (das würde die gespeicherte Auswahl mit einer leeren Liste überschreiben).
      return apiServerError(err, request, {
        route: "preferences-put",
        user_message: "Ungültiger Request-Body",
      });
    }
    const clean = parsePreferences(body);
    // Nur die mitgeschickten Felder ändern sich (lib/preferences.mergePreferences).
    const gesendet = body && typeof body === "object" ? Object.keys(body) : [];
    const saved = await savePreferences(session.email, clean, gesendet);
    return Response.json(saved);
  } catch (err) {
    return apiServerError(err, request, { route: "preferences-put" });
  }
}
