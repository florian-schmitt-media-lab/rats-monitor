// Reine Logik der Gremien-Detailseite (/gremium/<slug>/<source_id>).
//
// Die Seite gibt es, weil das Gremium bis dahin die letzte Entität ohne eigene
// URL war: Vorlage, Sitzung, Person und Thema hatten längst Detailseiten, ein
// Gremium war nur als Popover über einer Vorlagenkarte erreichbar. Damit ließ
// es sich weder verlinken noch aus einem Personendossier heraus öffnen — die
// Gremien in der Dossier-Tabelle waren blanker Text.
//
// Der zweite Grund ist der Zeitbezug. Das Popover zeigt den heutigen Stand und
// sagt daneben, dass das Gremium damals anders besetzt war; wohin man von da
// aus springt, gab es bis jetzt nicht. `?stand=YYYY-MM-DD` ist dieser Sprung.
//
// Id-Kodierung s. lib/id-pfad.ts (geteilt mit Vorlagen- und Sitzungsseite).

import { idAusPfad, idZuPfad } from "./id-pfad";
import { matchGremium, type Gremium, type GremiumLookup } from "./gremien";

/**
 * Ist das ein voller, im Kalender existierender ISO-Tag?
 *
 * Streng, weil der Wert eine Besetzung auswählt: ein halbes Datum („2021-06")
 * oder ein unmöglicher Tag („2021-02-31") schickt die Seite auf einen Stand,
 * den niemand gemeint hat. Dann lieber gar keinen Stand — das ist der heutige,
 * und der ist nie falsch, nur allgemeiner.
 */
export function istIsoTag(wert: string | null | undefined): wert is string {
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(wert ?? "");
  if (!m) return false;
  const [, j, mo, t] = m;
  const d = new Date(`${wert}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return false;
  // Der Rückweg über das Date-Objekt entlarvt den 31. Februar: JS rollt ihn
  // auf den 3. März weiter, die Zahlen stimmen dann nicht mehr überein.
  return (
    d.getUTCFullYear() === Number(j) &&
    d.getUTCMonth() + 1 === Number(mo) &&
    d.getUTCDate() === Number(t)
  );
}

/**
 * `<slug>:<source_id>` → `/gremium/<slug>/<source_id>`; null bei kaputter Id.
 *
 * `stand` hängt den Stichtag an, aber nur als voller ISO-Tag (s. `istIsoTag`).
 * Ohne Stand zeigt die Seite den heutigen — dieselbe Voreinstellung wie im
 * Popover.
 */
export function gremiumPfad(id: string, stand?: string | null): string | null {
  const pfad = idZuPfad("/gremium", id);
  if (!pfad) return null;
  return istIsoTag(stand) ? `${pfad}?stand=${stand}` : pfad;
}

/** Der Rückweg: die beiden Segmente wieder zur Id. */
export function gremiumAusPfad(slug: string, sourceId: string): string {
  return idAusPfad(slug, sourceId);
}

/**
 * Der Stichtag aus `?stand=` — oder `null` für „heutiger Stand".
 *
 * Ein unbrauchbarer Parameter fällt still auf den heutigen Stand zurück, statt
 * die Seite zu verweigern: der Wert kommt aus Lesezeichen, Mails und
 * Copy-Paste, und eine Fehlerseite wäre dort die schlechtere Antwort als die
 * Gremienseite, die man sehen wollte. Bei mehrfachem Parameter gewinnt der
 * erste brauchbare Wert (Next reicht ihn dann als Array herein).
 */
export function standAusQuery(roh: string | string[] | undefined): string | null {
  for (const wert of Array.isArray(roh) ? roh : [roh]) {
    if (istIsoTag(wert)) return wert;
  }
  return null;
}

/** Der Rückweg von der Gremienseite zu den Vorlagen dieses Gremiums. */
export function explorerHrefFuerGremium(id: string): string {
  return `/explorer?gremium=${encodeURIComponent(id)}`;
}

/** Eine Vorlage, so schlank wie die Kachel auf der Gremienseite sie braucht. */
export type GremiumVorlage = {
  id: string;
  betreff: string | null;
  vorlagennummer: string | null;
  /** Der Termin, an dem DIESES Gremium beriet — null, wenn die Quelle keinen nennt. */
  sitzungsdatum: string | null;
};

//: So viele Vorlagen zeigt die Kachel, bevor der Weg in den Explorer kommt.
export const VORLAGEN_DECKEL = 10;

/**
 * Die Vorlagen, die durch DIESES Gremium laufen — jüngste Beratung zuerst.
 *
 * **Warum über die aufgelöste Id und nicht über den Namen.** In einem
 * Amtsportal ist der Gremiumsname nicht eindeutig: Amt Beispielheide führt mehrere
 * Gremien namens „Gemeindevertretung", eines je Mitgliedsgemeinde. Ein
 * Namensvergleich (`beratungenIncludeGremium`) zeigte hier die Vorlagen einer
 * FREMDEN Gemeinde — und das sähe richtig aus. `matchGremium` kennt die
 * Kommune und entscheidet bei Mehrdeutigkeit gar nicht.
 *
 * **Warum zuerst nach Slug.** Ein Gremium gehört genau einem Portal, und
 * `matchGremium` prüft die Kommune nur, wenn BEIDE Seiten eine nennen. Ohne den
 * Filter landeten die Vorlagen eines großen Portals auf jeder Seite eines
 * gleichnamigen Gremiums ohne Kommune (beim „Verwaltungsausschuss" einer kleinen
 * Stadt: über 2.000 fremde Treffer).
 * Nebenbei prüft die Schleife so nur die Vorlagen eines Portals statt aller.
 *
 * Gekappt wird mit Ansage: `gesamt` gehört zur Liste dazu, sonst schneidet die
 * Kachel still ab.
 */
export function vorlagenDesGremiums(
  vorlagen: readonly {
    id: string;
    slug: string;
    betreff?: string | null;
    vorlagennummer?: string | null;
    kommune?: string | null;
    beratungen?: readonly { gremium: string | null; sitzungsdatum: string | null }[];
  }[],
  gremium: Gremium,
  lookup: GremiumLookup,
  deckel: number = VORLAGEN_DECKEL,
): { vorlagen: GremiumVorlage[]; gesamt: number } {
  const slug = gremium.id.slice(0, gremium.id.indexOf(":"));
  const treffer: (GremiumVorlage & { _sortier: string })[] = [];
  for (const v of vorlagen) {
    if (v.slug !== slug) continue;
    let datum: string | null = null;
    let gefunden = false;
    for (const b of v.beratungen ?? []) {
      if (matchGremium(lookup, b.gremium, v.kommune)?.id !== gremium.id) continue;
      gefunden = true;
      // Mehrere Stationen desselben Gremiums: die jüngste zählt.
      if (b.sitzungsdatum && (!datum || b.sitzungsdatum > datum)) datum = b.sitzungsdatum;
    }
    if (!gefunden) continue;
    treffer.push({
      id: v.id,
      betreff: v.betreff ?? null,
      vorlagennummer: v.vorlagennummer ?? null,
      sitzungsdatum: datum,
      // Undatierte Stationen ans Ende, nicht an den Anfang: ein leerer String
      // sortierte vor jedem Datum.
      _sortier: datum ?? "",
    });
  }
  treffer.sort((a, b) => b._sortier.localeCompare(a._sortier) || a.id.localeCompare(b.id));
  return {
    gesamt: treffer.length,
    vorlagen: treffer.slice(0, deckel).map(({ _sortier, ...v }) => v),
  };
}
