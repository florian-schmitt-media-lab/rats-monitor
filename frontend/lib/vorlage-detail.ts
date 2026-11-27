// Reine Logik der Vorlagen-Detailseite (/vorlage/<slug>/<source_id>).
//
// Die Seite gibt es, weil die Vorlage bis dahin die einzige Entität ohne eigene
// URL war: Sitzung, Person und Thema hatten längst Detailseiten, eine Vorlage
// war nur als Karte in einer gefilterten Explorer-Liste erreichbar. Damit ließ
// sie sich weder verlinken noch aus einer Abo-Benachrichtigung heraus öffnen —
// die Mail zeigte deshalb aufs rohe PDF im Bucket, und der Klick lud herunter,
// statt in den Ratsmonitor zu führen.
//
// Id-Kodierung s. lib/id-pfad.ts (geteilt mit der Sitzungsseite).

import { idAusPfad, idZuPfad } from "./id-pfad";

/** `<slug>:<source_id>` → `/vorlage/<slug>/<source_id>`; null bei kaputter Id. */
export function vorlagePfad(id: string): string | null {
  return idZuPfad("/vorlage", id);
}

/** Der Rückweg: die beiden Segmente wieder zur Id. */
export function vorlageAusPfad(slug: string, sourceId: string): string {
  return idAusPfad(slug, sourceId);
}

/**
 * Wie der Vorlagentitel in der (geteilten) Karte dargestellt wird.
 *
 * Die Karte steckt an zwei Orten — in der Explorer-Trefferliste und auf der
 * Detailseite. Genau zwei Dinge unterscheiden sich, und beide hängen daran, ob
 * sie gerade DIE SEITE ist:
 *
 * 1. **Überschriftenebene.** In der Liste ist der Titel eine Karte unter
 *    vielen (`h3` unter der `h1` „Explorer"). Auf der Detailseite ist er die
 *    Überschrift des Dokuments — dort muss er `h1` sein, sonst hat die Seite
 *    gar keine (`/person` und `/sitzung` haben längst eine).
 * 2. **Klickziel.** In der Liste führt der Titel auf die Detailseite; auf der
 *    Detailseite führte er auf sich selbst — ein Link ins Nichts.
 *
 * `href: null` heißt „kein Link" (Detailseite oder kaputte Id).
 */
export function titelDarstellung(v: {
  id: string;
  alsSeitentitel: boolean;
}): { ebene: "h1" | "h3"; href: string | null } {
  if (v.alsSeitentitel) return { ebene: "h1", href: null };
  return { ebene: "h3", href: vorlagePfad(v.id) };
}

/**
 * Der Weg von der Detailseite zurück in den Explorer, mit der Vorlage im
 * Kontext ihrer Kommune.
 *
 * Gesucht wird nach der VORLAGENNUMMER, nicht nach der internen Id: der
 * Metadaten-Haystack des Explorers besteht aus Betreff, Vorlagennummer und
 * Kommune (`recordMatchesText` in lib/filter-sort.ts). Ein Link mit der Id
 * liefe in null Treffer.
 */
export function zumExplorerHref(v: { vorlagennummer: string | null }): string {
  const vnr = (v.vorlagennummer || "").trim();
  return vnr ? `/explorer?q=${encodeURIComponent(vnr)}` : "/explorer";
}
