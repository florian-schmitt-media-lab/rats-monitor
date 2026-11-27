// Reine, mit Vitest getestete Helfer für die Fundstellen im Personen-Dossier
// („Wo der Name im Volltext auftaucht"). Kein React, kein fetch — die Suche
// selbst macht lib/fulltext-worker.ts, die Anzeige app/components/PersonFundstellen.tsx.
//
// ACHTUNG: klassifiziereFund/teileFunde sind eine Zwillings-Implementierung —
// dieselbe Heuristik liegt als fundstellen.py im Pipeline-Repo-Root und
// entscheidet dort, ob ein Personen-Abo eine Mail auslöst. Änderungen hier
// müssen dort nachgezogen werden (und umgekehrt), sonst sortiert der Abo-Dienst
// anders ein als diese Seite. Wächter ist die geteilte Falldatei
// ../../pipeline/tests/fixtures/fundstellen_faelle.json, die BEIDE Testsuiten prüfen
// (hier: describe „Gleichstand mit der Python-Seite" in fundstellen.test.ts).
// filtereNachKommunen/nachnameFuerSuche sind bewusst NICHT portiert.

import type { Hit } from "./fulltext-search";

// Ein Treffer ist entweder eine echte inhaltliche Nennung oder nur ein Name in
// einer Anwesenheits-/Teilnehmerliste. Die Trennung ist bewusst unscharf; die
// Oberfläche sagt das auch offen.
export type FundArt = "inhalt" | "anwesenheit";

// Schlüsselwörter, die eine Anwesenheits-/Teilnehmerliste anzeigen.
const LISTEN_WOERTER = [
  "anwesend",
  "anwesende",
  "anwesenheit",
  "entschuldigt",
  "teilnehmer",
  "es fehlen",
];

// Rollen- und Funktionsbezeichnungen, die es PRAKTISCH NUR in Sitzungslisten
// gibt. Sie schließen die Lücke, die reine Zeichen-Statistik offen lässt:
// „Karin Weber Ortsratsmitglied SPD Lukas Brandt Ortsratsmitglied Grüne"
// ist ohne jedes Komma und ohne Schlüsselwort wie „anwesend"
// gebaut, blieb damit unter der Schwelle und landete fälschlich bei „inhalt".
// Bewusst NICHT dabei: „bürgermeister", „verwaltung", „vorsitzende" — die
// stehen genauso in Fließtext („der Bürgermeister berichtet …").
const ROLLEN_WOERTER = [
  "ortsratsmitglied",
  "ratsmitglied",
  "ratsmitglieder",
  "ausschussmitglied",
  "ausschussmitglieder",
  "kreistagsmitglied",
  "schriftführer",
  "protokollführer",
  "sitzungsleitung",
  "stimmberechtigt",
  "gast/gäste",
  "abwesend",
  "vertretung für",
];

// Indiz für einen echten Satz statt einer Aufzählung. Kurze finite Verben stehen
// als Liste; alles Weitere fängt eine Endungs-Regel: deutsche Substantive sind
// großgeschrieben, ein KLEIN geschriebenes Wort auf -t/-te/-ten ist deshalb fast
// immer eine Verbform („berichtet", „bemängelt", „erklärte"). In einer
// Namensliste kommen kleingeschriebene Wörter praktisch nur als Namenszusatz vor
// („Meyer zu Altenhof") und sind dafür zu kurz.
const VERB_LISTE = new Set([
  "ist", "sind", "war", "waren", "wird", "werden", "wurde", "wurden",
  "hat", "haben", "hatte", "kann", "könne", "können", "soll", "sollen",
  "muss", "müsse", "müssen", "sei", "seien", "gibt", "gab", "bleibt",
  "weist", "schlägt", "nimmt", "sagt", "regt", "greift", "trägt", "hält",
  "sieht", "gilt", "spricht", "beschließt", "verweist", "heißt",
]);

// Kleingeschriebene Wörter auf -t/-te/-ten, die keine Verben sind.
const KEINE_VERBEN = new Set([
  "nicht", "jetzt", "zuletzt", "insgesamt", "gesamt", "bereit", "direkt",
  "exakt", "konkret", "sofort", "damit", "somit", "seit", "statt", "erste",
  "beste", "letzte", "gute", "heute", "ehemalige", "weitere", "meiste",
]);

// ACHTUNG: braucht den Text in ORIGINAL-Schreibung. Die Endungs-Regel lebt
// davon, dass Substantive großgeschrieben sind — auf kleingeschriebenem Text
// hielte sie jeden Namen auf -t („Probst") für ein Verb.
function hatSatzIndiz(text: string): boolean {
  return text
    .split(/[^\p{L}\p{M}]+/u)
    .filter(Boolean)
    .some(
      (w) =>
        VERB_LISTE.has(w.toLowerCase()) ||
        (/^[a-zäöüß]{4,}(t|te|ten)$/.test(w) && !KEINE_VERBEN.has(w))
    );
}

// Klassifiziert einen Treffer-Snippet als inhaltliche Nennung oder als reine
// Anwesenheitsnennung. Im Zweifel „inhalt" — der Inhalts-Bereich ist der
// prominentere, ein zu Unrecht eingeklappter Fund wäre der teurere Fehler.
export function klassifiziereFund(snippet: string, nachname: string): FundArt {
  const roh = fenster(bereinige(snippet), nachname);
  const text = roh.toLowerCase();
  let punkte = 0;
  if (LISTEN_WOERTER.some((w) => text.includes(w))) punkte += 2;
  if (ROLLEN_WOERTER.some((w) => text.includes(w))) punkte += 2;
  if (hatSatzIndiz(roh)) punkte -= 2;
  punkte += namensdichtePunkte(roh);
  return punkte >= 2 ? "anwesenheit" : "inhalt";
}

// Teilt die Trefferliste in inhaltliche Nennungen und Anwesenheitsnennungen.
// Die Reihenfolge (Relevanz-Sortierung des Such-Service) bleibt in beiden
// Listen erhalten.
export function teileFunde(
  hits: Hit[],
  nachname: string
): { inhalt: Hit[]; anwesenheit: Hit[] } {
  const inhalt: Hit[] = [];
  const anwesenheit: Hit[] = [];
  for (const h of hits) {
    (klassifiziereFund(h.snip || "", nachname) === "anwesenheit"
      ? anwesenheit
      : inhalt
    ).push(h);
  }
  return { inhalt, anwesenheit };
}

/**
 * Begrenzt die Treffer auf die Kommunen der Person.
 *
 * Beide Seiten führen denselben Namensraum: Der Personen-Index nennt Kommunen
 * als reine Namen („Stadt Eichendorf", „Samtgemeinde Lindental"), und der Such-Service
 * liefert in `stadt` genau dieselben Namen (an echten Daten geprüft). Ein
 * Mapping über den Slug ist deshalb nicht nötig.
 *
 * Eine leere Kommunenliste filtert NICHT — sonst bliebe das Dossier einer
 * Person ohne erfasste Kommune stumm, obwohl es Treffer gibt.
 */
export function filtereNachKommunen(hits: Hit[], kommunen: string[]): Hit[] {
  const erlaubt = new Set(
    kommunen.map((k) => k.trim().toLowerCase()).filter(Boolean)
  );
  if (erlaubt.size === 0) return hits;
  return hits.filter((h) => erlaubt.has((h.stadt || "").trim().toLowerCase()));
}

// Der Suchbegriff für das Dossier: der gepflegte Nachname, sonst das letzte Wort
// des Namens. Der Personen-Index führt `nachname` nicht überall.
export function nachnameFuerSuche(
  nachname: string | null | undefined,
  name: string
): string {
  const gepflegt = (nachname || "").trim();
  if (gepflegt) return gepflegt;
  const teile = (name || "").trim().split(/\s+/).filter(Boolean);
  return teile.length > 0 ? teile[teile.length - 1] : "";
}

// Marker-Steuerzeichen (\x01/\x02 aus snippet()) und die Auslassungspunkte am
// Snippet-Rand entfernen. Beides gehört nicht zum Text und würde beim Zählen
// der Wörter mitlaufen.
function bereinige(snippet: string): string {
  return snippet.replace(/[]/g, "").replace(/…/g, " ").trim();
}

// Der Text UM den Namen herum. Entscheidend ist die nächste Umgebung: In einem
// Protokoll folgt auf die Anwesenheitsliste sofort der Fließtext, und dessen
// Verben dürfen den Namen in der Liste nicht zur inhaltlichen Nennung machen.
// Ohne Fundstelle bleibt der ganze Text stehen.
function fenster(text: string, nachname: string): string {
  const name = nachname.trim().toLowerCase();
  const woerter = text.split(/\s+/).filter(Boolean);
  if (!name) return text;
  const i = woerter.findIndex((w) => w.toLowerCase().includes(name));
  if (i < 0) return text;
  return woerter.slice(Math.max(0, i - FENSTER), i + FENSTER + 1).join(" ");
}

// Der Such-Service schneidet seine Snippets mit 12 Token Breite (snippet(...,12)) —
// ein Fenster von 6 Wörtern je Seite entspricht dieser Größenordnung.
const FENSTER = 6;

// Punkte für „sieht aus wie eine Namensliste": viele großgeschriebene Wörter,
// wenig Kleingeschriebenes. Kommas verstärken das Signal, weil eine Aufzählung
// die Namen typischerweise trennt.
function namensdichtePunkte(text: string): number {
  const woerter = text.split(/\s+/).filter((w) => /\p{L}/u.test(w));
  if (woerter.length < MIN_WOERTER) return 0;
  const gross = woerter.filter((w) => /^[^\p{L}]*\p{Lu}/u.test(w)).length;
  const anteil = gross / woerter.length;
  const kommas = (text.match(/,/g) || []).length;
  if (anteil >= DICHTE_HOCH && kommas >= 2) return 2;
  if (anteil >= DICHTE_SEHR_HOCH) return 2;
  if (anteil >= DICHTE_HOCH) return 1;
  return 0;
}

// Unter dieser Wortzahl ist die Dichte nicht aussagekräftig (ein Zwei-Wort-
// Fragment ist kein Beleg für eine Liste).
const MIN_WOERTER = 5;
const DICHTE_HOCH = 0.6;
const DICHTE_SEHR_HOCH = 0.85;
