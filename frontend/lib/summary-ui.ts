// Auf-/Zuklapp-Regel des "Neue Zusammenfassung erstellen"-Panels und die
// Entscheidung, welches Dokument ueberhaupt eine Zusammenfassung bekommt.
// Genutzt von app/components/Summary.tsx (Explorer-Karte + Heute-Feed).
//
// Warum ueberhaupt eingeklappt: Der Block (Textarea + Button) war fuer jeden
// eingeloggten Nutzer auf JEDER Karte mit Kurzzusammenfassung dauerhaft offen
// und hat die Trefferliste massiv aufgeblaeht. Default ist deshalb ein dezenter
// Link-Trigger.
//
// Reine Funktion (kein React), damit die eine Regel testbar ist, die man leicht
// falsch macht — siehe unten.

export function shouldShowRegenPanel(open: boolean, error: string | null): boolean {
  // Ein Fehler zwingt das Panel auf: die Fehlermeldung wird IM Panel gerendert.
  // Ohne diese Regel scheiterte eine Regenerierung fuer den Nutzer voellig
  // unsichtbar, sobald das Panel (etwa nach einem versehentlichen Klick auf den
  // Trigger) zu ist.
  return open || Boolean(error);
}

/**
 * Das Minimum, das die Summary-Komponente braucht: die Vorlage-Id (fuer
 * /api/regenerate-summary) und den Text. Eine volle `Vorlage` passt dazu
 * strukturell, ein Feed-Eintrag muss uebersetzt werden (s. unten).
 */
export type SummaryDoc = {
  id: string;
  kurzzusammenfassung?: string | null;
  /**
   * Die Vorlagenart entscheidet, ob eine FEHLENDE Zusammenfassung on demand
   * erzeugt werden darf (s. `summaryAnsicht`). Eine volle `Vorlage` traegt sie
   * schon, der Heute-Feed reicht sie seit 2026-09-23 durch (fuer "Neu
   * erstellen", s. `neuErstellbar`); erstellbar ist dort trotzdem nichts, weil
   * `zusammenfassungsDoc` ohne Text gar kein Dokument liefert. Die Sitzungsseite
   * laesst sie weg.
   */
  vorlagenart?: string | null;
  /**
   * Womit wir es zu tun haben. Fehlt = Vorlage (der Normalfall, und so bleibt
   * jede `Vorlage` strukturell passend). `"sitzung"` heisst: `id` ist eine
   * SITZUNGS-Id, der Text stammt aus `data/sitzungs-summaries.json`, und ein
   * "Neu erstellen" laeuft auf /api/regenerate-sitzungs-summary statt auf die
   * Vorlagen-Route.
   */
  art?: "sitzung";
};

/** Die Zustaende der Summary-Sektion. */
export type SummaryAnsicht = "nichts" | "text" | "erstellbar" | "vorbehalt";

/**
 * Uebersetzt einen Eintrag der Heute-Ansicht in ein Summary-Dokument — oder
 * `null`, wenn dort keine Zusammenfassung hingehoert.
 *
 * Die eine Regel, die man leicht falsch macht: bei einem Sitzungsdokument ist
 * `quellId` die SITZUNGS-Id, nicht die Vorlage-Id (s. `FeedEintrag` in
 * lib/heute.ts). Ein "Neu erstellen" auf der Vorlagen-Route liefe damit auf
 * ein fremdes Dokument — deshalb traegt das Ergebnis `art: "sitzung"`, und die
 * Ansicht waehlt danach ihre Route. Frueher gab diese Funktion fuer
 * Sitzungsdokumente schlicht `null` zurueck; der Vorschautext aus der
 * Einladung fiel damit im Feed unter den Tisch.
 */
export function zusammenfassungsDoc(eintrag: {
  art: "vorlage" | "sitzungsdokument";
  quellId: string;
  vorlagenart?: string | null;
  zusammenfassung?: string | null;
}): SummaryDoc | null {
  const text = eintrag.zusammenfassung ?? "";
  if (!text.trim()) return null;
  return {
    id: eintrag.quellId,
    kurzzusammenfassung: text,
    ...(eintrag.vorlagenart ? { vorlagenart: eintrag.vorlagenart } : {}),
    ...(eintrag.art === "sitzungsdokument" ? { art: "sitzung" as const } : {}),
  };
}

/**
 * Was die Summary-Sektion einer Vorlage zeigt. Die EINE Regel vor beiden
 * Ausgabewegen, die sie brauchen (Explorer-Trefferliste und Detailseite, beide
 * ueber VorlageCard) — nicht in der Ansicht, damit die dritte Ansicht sie erbt
 * statt sie nachzubauen.
 *
 * - `text`: es gibt eine Zusammenfassung. Sie wird immer gezeigt, auch wenn ihre
 *   Vorlagenart heute keinen Prompt mehr haette.
 * - `erstellbar`: keine Zusammenfassung, aber sie liesse sich erzeugen. Das ist
 *   praktisch immer eine Archiv-Vorlage: der stuendliche Lauf laesst alles aelter
 *   als `SUMMARY_MAX_ALTER_TAGE` aus (bewusste Kostenentscheidung), und genau
 *   diese Luecke schliesst der Knopf auf Zuruf, eine Vorlage auf einmal.
 * - `nichts`: wie bisher gar keine Sektion.
 * - `vorbehalt`: Anmeldung und Artenliste stehen noch nicht fest
 *   (`stehtFest`), die Vorlage hat aber eine Art und keinen Text. Die Ansicht
 *   hält dann den Platz des Knopfs unsichtbar frei: kam er erst nach
 *   /api/auth/me dazu, schob er alles darunter nach unten (Layout Shift,
 *   gemessen 2026-10-01). Die Art ist fast immer eine mit Prompt; fehlt sie
 *   in der Liste, fällt der Platz einmal weg.
 *
 * `arten` kommt aus dem publizierten Prompt-Artefakt (`zusammenfassbareArten`),
 * nie aus einer TS-Liste. Fehlt sie oder ist sie leer (Artefakt ausgefallen),
 * wird nichts angeboten — lieber schweigen als einen Knopf zeigen, der am
 * Server in einen 400er laeuft.
 */
export function summaryAnsicht(
  d: SummaryDoc,
  arten: readonly string[] | undefined,
  eingeloggt: boolean,
  stehtFest = true,
): SummaryAnsicht {
  if ((d.kurzzusammenfassung ?? "").trim()) return "text";
  // Eine Sitzung ohne Vorschau bekommt keinen Erstellen-Knopf. Anders als bei
  // einer Archiv-Vorlage gibt es hier nichts nachzuholen: der stuendliche Lauf
  // deckt das Sitzungsfenster ab, und ohne bestehenden Eintrag kennt die Route
  // den `fingerprint` nicht, den der naechste Lauf gegenpruefen wuerde.
  if (d.art === "sitzung") return "nichts";
  if (!stehtFest) return (d.vorlagenart ?? "").trim() ? "vorbehalt" : "nichts";
  if (!eingeloggt || !arten?.length) return "nichts";
  // Getrimmt und dann exakt verglichen — dieselbe Regel wie
  // summary_prompt.prompt_for (`PROMPTS.get(art.strip())`).
  const art = (d.vorlagenart ?? "").trim();
  return art && arten.includes(art) ? "erstellbar" : "nichts";
}

/**
 * Der Code, mit dem die Route den einen Fehlschlag markiert, der sich durch
 * Nachklicken nie bessert. Geteilte Schreibweise Server/Client.
 */
export const FEHLER_KEIN_VOLLTEXT = "kein_volltext";

/**
 * Der Code fuer eine Vorlagenart ohne Prompt im Artefakt (z. B.
 * Personalvorlage). Auch das bessert kein Nachklicken.
 */
export const FEHLER_KEIN_PROMPT = "kein_prompt";

/**
 * Darf zu einer vorhandenen Zusammenfassung "Neu erstellen" angeboten werden?
 *
 * Nein nur dann, wenn die Vorlagenart bekannt ist, die Artenliste geladen ist
 * und die Art darin fehlt. Heute-Feed und Sitzungsseite reichen keine
 * Vorlagenart durch; dort faengt die Route den Fall mit FEHLER_KEIN_PROMPT ab.
 */
export function neuErstellbar(
  vorlagenart: string | null | undefined,
  arten: readonly string[] | undefined,
): boolean {
  const art = (vorlagenart ?? "").trim();
  if (!art || !arten?.length) return true;
  return arten.includes(art);
}

/**
 * Uebersetzt eine Fehlerantwort der Erzeugungs-Route in das, was die Ansicht
 * wissen muss: den anzuzeigenden Satz und ob sich ein zweiter Versuch lohnt.
 *
 * `dauerhaft` gibt es wegen der gescannten Archiv-PDFs: fuer sie hat die
 * OCR-Bremse (`OCR_MAX_ALTER_TAGE`) nie einen Text-Sidecar erzeugt, und daran
 * aendert auch der zehnte Klick nichts. Der Knopf verschwindet dann und laesst
 * nur den Hinweis stehen, statt weiter Rate-Limit-Slots zu verbrauchen.
 */
export function deuteErstellungsFehler(
  status: number,
  body: { error?: unknown; code?: unknown } | null,
): { dauerhaft: boolean; text: string } {
  const text = typeof body?.error === "string" && body.error.trim()
    ? body.error
    : `Fehler ${status}`;
  const dauerhaft = body?.code === FEHLER_KEIN_VOLLTEXT || body?.code === FEHLER_KEIN_PROMPT;
  return { dauerhaft, text };
}
