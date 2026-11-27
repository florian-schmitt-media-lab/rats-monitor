import { NextRequest } from "next/server";
import { getUserSession } from "@/lib/user-session";
import { getPerson } from "@/lib/personen-data";
import { apiServerError } from "@/lib/error-reporting/api-route";
import {
  applyCurationAction,
  curationStatus,
  pairForMerge,
  pairsForSplit,
  type CurationStatus,
  type OverridesDoc,
} from "@/lib/person-merge-curation";
import {
  isMergeStoreConfigured,
  loadOverrides,
  saveOverrides,
} from "@/lib/person-merge-store";
import type { PersonProfil } from "@/lib/personen";

// Redaktionelle Merge-Kuratierung: der Klick speichert NUR einen Override im
// privaten Bucket (Audit: wer/wann); die Live-Daten ändert erst der wöchentliche
// Personen-Job. GET liefert den Vormerk-Status (öffentlich, OHNE die
// Audit-Felder — PII!); POST (nur mit Session) merkt Zusammenführung/Trennung vor.

const quelleIds = (p: PersonProfil) => p.quellen.map((q) => `${q.slug}:${q.source_id}`);

/** Vormerk-Status eines Profils inkl. Kandidaten-Auflösung (lädt deren Profile). */
async function statusFor(profil: PersonProfil, vorab?: OverridesDoc): Promise<CurationStatus> {
  const doc = vorab ?? (await loadOverrides());
  const partner: Record<string, string[]> = {};
  for (const pm of profil.merge.possible_matches) {
    const kandidat = await getPerson(pm.canonical_id);
    if (kandidat) partner[pm.canonical_id] = quelleIds(kandidat);
  }
  return curationStatus(quelleIds(profil), partner, doc);
}

export async function GET(request: NextRequest) {
  try {
    const profilId = request.nextUrl.searchParams.get("profil") || "";
    const profil = profilId ? await getPerson(profilId) : null;
    if (!profil) {
      return Response.json({ error: "Profil unbekannt" }, { status: 404 });
    }
    const session = await getUserSession();
    if (!isMergeStoreConfigured()) {
      return Response.json({ angemeldet: false, pendingMergeWith: [], pendingSplit: false });
    }
    const status = await statusFor(profil);
    return Response.json({ angemeldet: Boolean(session), ...status });
  } catch (err) {
    return apiServerError(err, request, { route: "person-merge-get" });
  }
}

export async function POST(request: NextRequest) {
  try {
    const session = await getUserSession();
    if (!session) {
      return Response.json({ error: "Nicht angemeldet" }, { status: 401 });
    }
    if (!isMergeStoreConfigured()) {
      return Response.json({ error: "Store nicht konfiguriert" }, { status: 503 });
    }
    let body: { action?: unknown; profil?: unknown; partner?: unknown };
    try {
      body = await request.json();
    } catch (err) {
      return apiServerError(err, request, {
        route: "person-merge-post",
        user_message: "Ungültiger Request-Body",
      });
    }
    const action =
      body.action === "merge" || body.action === "split" || body.action === "undo"
        ? body.action
        : null;
    const profilId = typeof body.profil === "string" ? body.profil : "";
    if (!action || !profilId) {
      return Response.json({ error: "action/profil fehlt" }, { status: 400 });
    }
    const profil = await getPerson(profilId);
    if (!profil) {
      return Response.json({ error: "Profil unbekannt" }, { status: 404 });
    }
    const partnerId = typeof body.partner === "string" ? body.partner : "";
    // Nur Kandidaten aus dem possible-match-Hinweis zulassen — kein beliebiges
    // Zusammenführen fremder IDs über die offene API.
    const kandidat = profil.merge.possible_matches.some((m) => m.canonical_id === partnerId)
      ? await getPerson(partnerId)
      : null;
    const vorher = await loadOverrides();

    let pairs: [string, string][];
    if (action === "undo") {
      // Rückgängig nur, solange der Wochenlauf die Vormerkung noch nicht angewandt
      // hat. Danach ist der Status nicht mehr pending und das Zurücknehmen wäre
      // ein echtes Un-Mergen — das geht bewusst nur über "Zusammenführung aufheben".
      const status = await statusFor(profil, vorher);
      if (partnerId) {
        if (!kandidat || !status.pendingMergeWith.includes(partnerId)) {
          return Response.json({ error: "Keine offene Vormerkung" }, { status: 409 });
        }
        pairs = [pairForMerge(profil, kandidat)];
      } else {
        if (!status.pendingSplit) {
          return Response.json({ error: "Keine offene Vormerkung" }, { status: 409 });
        }
        pairs = pairsForSplit(profil);
      }
    } else if (action === "merge") {
      if (!kandidat) {
        return Response.json({ error: "Partner ist kein Kandidat dieses Profils" }, { status: 400 });
      }
      pairs = [pairForMerge(profil, kandidat)];
    } else {
      if (profil.quellen.length < 2) {
        return Response.json({ error: "Profil ist nicht zusammengeführt" }, { status: 400 });
      }
      pairs = pairsForSplit(profil);
    }

    const doc = applyCurationAction(
      vorher, action, pairs, session.email, new Date().toISOString(),
    );
    await saveOverrides(doc);
    const status = await statusFor(profil);
    return Response.json({ angemeldet: true, ...status });
  } catch (err) {
    return apiServerError(err, request, { route: "person-merge-post" });
  }
}
