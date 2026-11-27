// Draht-Schema der Nutzungs-Analyse (v2) — was der Browser an `/api/nutzung`
// schickt.
//
// **Was sich gegenüber v1 geändert hat und warum.** v1 kannte drei geschlossene
// Enums (`PAGE_KEYS`, `FEATURE_EVENTS`, `DURATION_BUCKETS`) und validierte
// dagegen. Das war sauber und hat sich als die falsche Sparsamkeit erwiesen:
// jede neue Seite und jedes neue Feature brauchte einen Enum-Eintrag, einen
// Deploy und einen Tag Vorlauf, sonst zählte es gar nicht — und was einmal
// nicht gezählt wurde, ist für immer weg. Seit v2 ist die Welt OFFEN: der
// Server nimmt unbekannte `art`- und `name`-Werte an, das Journal speichert sie
// roh, und der Rollup weist sie als „unbekannt" aus. Die Registry
// (`registry.ts`) ist nur noch Anzeige-Wahrheit, nicht mehr Türsteher; ein Test
// erinnert daran, sie nachzuziehen.
//
// **Validiert wird nur noch die STRUKTUR** (`validate.ts`): Größen, Tiefe,
// Typen. Das ist der Missbrauchsschutz; die Bedeutung ist Sache des Rollups.

/**
 * Ein einzelnes Roh-Event.
 *
 * `art` ist eine offene Welt: `"seite"`, `"dauer"`, `"feature"`, `"versand"`
 * und alles, was künftig dazukommt.
 */
export type NutzungsEvent = {
  /** Ereignis-Gattung, z.B. `"seite"`, `"dauer"`, `"feature"`. */
  art: string;
  /** Client-Zeit (ISO). NUR ein Detail — die Wahrheit ist die Server-Empfangszeit. */
  zeit: string;
  /** Roher `pathname` OHNE Query, z.B. `/vorlage/melle/2026-123`. */
  pfad?: string;
  /** Bei `art:"feature"`: der Registry-Name, z.B. `pdf_opened`. */
  name?: string;
  /** Bei `art:"dauer"`: sichtbare Millisekunden des Segments, roh. */
  dauerMs?: number;
  /** Volle IDs: `kommune`, `dokument`, `person`, `weg`, … — NIE Freitext. */
  detail?: Record<string, string | number | boolean>;
  /** PostHog-Sitzung des Browser-Skripts (UUID), sobald es läuft. Der Export
   *  macht daraus `$session_id`, damit Seitenaufrufe an Sitzung und Replay hängen. */
  sitzung?: string;
};

export type WireBatch = {
  /** UUID des Batches — der Idempotenz-Schlüssel im Objektnamen. */
  batch: string;
  /** Client-Zeit des Flushes (ISO). */
  erstellt: string;
  events: NutzungsEvent[];
};

/** Ein Flush trägt höchstens so viele Events; darüber flusht der Tracker
 *  zwischendurch. */
export const MAX_EVENTS_PER_BATCH = 100;

/** `detail` bleibt flach und klein. Wer mehr braucht, will das Protokoll. */
export const MAX_DETAIL_KEYS = 12;

/** Strings werden GEKÜRZT, nicht verworfen — ein zu langer Pfad soll ein
 *  gezähltes Ereignis bleiben (dieselbe Regel wie `lib/protokoll/suche.ts`). */
export const MAX_STRING = 300;

/** 24 h. Alles darüber ist Unfug (schlafender Laptop, kaputte Uhr) und wird
 *  gekappt; der Rollup deckelt zusätzlich auf 60 min je Segment. */
export const MAX_DAUER_MS = 24 * 60 * 60 * 1000;

/** Quellen, aus denen Journal-Objekte entstehen. Auch das ist eine offene Welt
 *  — der Rollup zählt unbekannte Quellen mit. */
export type JournalQuelle = "web" | "search" | "mail" | "abo-dienst" | "abo-lauf";

/** Das Journal-Objekt, wie es in GCS liegt (SPEC §4.4). Geschrieben immer vom
 *  Server, nie vom Client durchgereicht. */
export type JournalObjekt = {
  v: 1;
  batch: string;
  /** Server-Empfangszeit (ISO, `Z`-Form) — die Wahrheit. */
  empfangen: string;
  quelle: JournalQuelle | string;
  /** Pseudonym oder null. */
  nutzer: string | null;
  events: NutzungsEvent[];
};
