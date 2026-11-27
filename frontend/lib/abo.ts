// Themen-Abo (Closed Beta, Seite /themen-monitoring): Typen, Normalisierung
// und reine Anzeige-/Zustands-Logik.
//
// WICHTIG ZUR ARCHITEKTUR: Die gesamte Fachlogik (Regel-Erzeugung aus dem
// Themensatz, Kandidatensuche, LLM-Urteil, Mailversand) liegt in Python im
// Cloud-Run-Dienst `ratsmonitor-abo`. Dieses Modul baut davon NICHTS nach.
// Es kennt nur die Form der Antworten und formt sie fuer die Anzeige.
//
// Der Dienst wird bewusst DIREKT aus dem Browser gerufen (wie der Such-Service
// ueber NEXT_PUBLIC_SEARCH_URL), nicht ueber eine Next-API-Route: eine Vorschau
// braucht bis zu 90 Sekunden und liefe in das Zeitlimit einer Vercel-Funktion.

// NEXT_PUBLIC_ -> zur Build-Zeit ins Client-Bundle inlined. Ohne gesetzte
// Var zeigt die Seite einen sauberen Hinweis statt eines Fehlers; deshalb hier
// bewusst KEIN hartkodierter Fallback auf eine Dienst-URL.
import {
  normalisiereMeldungen,
  normalisierePersonDaten,
  type Meldung,
  type PersonAboDaten,
} from "./abo-person";
import { entzitiert } from "./abo-treffer";
import { normalisiereGremienDaten, type GremienAboDaten } from "./abo-gremien";
import { normalisiereStoryalarmDaten, type StoryalarmAboDaten } from "./abo-storyalarm";

export const ABO_SERVICE_URL = process.env.NEXT_PUBLIC_ABO_SERVICE_URL || "";

/** True, wenn eine brauchbare Dienst-URL konfiguriert ist. */
export function dienstKonfiguriert(url: string | undefined | null): boolean {
  return /^https?:\/\/\S+$/i.test((url ?? "").trim());
}

/** Basis-URL ohne Schrägstrich am Ende (damit `${base}/entwurf` immer stimmt). */
export function basisUrl(url: string): string {
  return url.trim().replace(/\/+$/, "");
}

// ---------------------------------------------------------------- Typen

export type AboRegel = {
  titel: string;
  slugs: string[];
  orte: string[];
  /** UND zwischen den Gruppen, ODER innerhalb einer Gruppe. */
  any_of: string[][];
  not: string[];
  begruendung: string;
  rueckfrage: string;
  satz: string;
};

export type AboTreffer = {
  id: string;
  betreff: string;
  kommune: string;
  gremium: string;
  doktyp: string;
  datum: string;
  pdf_view_url: string;
  detail_url: string;
  begruendung: string;
  /** Wörtliches Zitat aus dem Dokument, ohne umschließende Anführungszeichen. */
  fundstelle: string;
  konfidenz: number | null;
  // Seit 2026-09 liefert der Dienst die folgenden Felder zusätzlich. Alt-Treffer
  // tragen sie nicht: dann steht hier "" bzw. null, und die Helfer in
  // lib/abo-treffer.ts fallen auf betreff/doktyp/begruendung/fundstelle zurück.
  /** Sprechender Titel, bei Sitzungsdokumenten „Protokoll: Rat der Stadt, 03.08.2026". */
  titel: string;
  /** Lesbarer Doktyp („Protokoll", bei Vorlagen die Vorlagenart). */
  doktyp_label: string;
  vorlagenart: string;
  sitzungsdatum: string;
  /** false: das Zitat steht nicht wörtlich im Dokument. null: ungeprüft (Altbestand). */
  fundstelle_geprueft: boolean | null;
  /** KI-Inhaltsauszug je Tagesordnungspunkt bzw. Vorlage. */
  inhalt: AboInhalt | null;
};

/** Eine Stelle des KI-Inhaltsauszugs. `top` leer bei Vorlagen, `zitat` leer = nicht belegt. */
export type AboStelle = {
  top: string;
  zusammenfassung: string;
  zitat: string;
  /** false: Zitat nicht gegen das Dokument geprüft (Rückfall-Stelle). Fehlt = geprüft. */
  geprueft?: boolean;
};

export type AboInhalt = {
  version: number;
  stellen: AboStelle[];
};

export type EntwurfAntwort = {
  regel: AboRegel;
  vorschau: AboTreffer[];
  knapp_daneben: AboTreffer[];
  kandidaten: number;
  gefiltert: number;
  geprueft: number;
  dauer_ms: number;
};

/**
 * Vier Sorten Abo in EINER Liste (`GET /abos`): das Themen-Abo, das
 * Personen-Abo aus dem Dossier („Person beobachten") und seit 2026-10 das
 * Gremien- und das Sitzungs-Abo (lib/abo-gremien.ts), dazu der Storyalarm
 * (lib/abo-storyalarm.ts, ein Abo je Adresse). Alt-Abos tragen das Feld nicht
 * und sind Themen-Abos.
 */
export type AboTyp = "thema" | "person" | "gremium" | "sitzung" | "storyalarm";

export type Abo = {
  id: string;
  typ: AboTyp;
  /** Nur bei `typ === "person"` gefüllt (s. lib/abo-person.ts). */
  person: PersonAboDaten | null;
  /** Nur bei `typ === "gremium" | "sitzung"` gefüllt (s. lib/abo-gremien.ts). */
  gremien: GremienAboDaten | null;
  /** Nur bei `typ === "storyalarm"` gefüllt (s. lib/abo-storyalarm.ts). */
  storyalarm: StoryalarmAboDaten | null;
  titel: string;
  email: string;
  rhythmus: string;
  /** ISO-Zeitstempel. Der Dienst nennt das Feld `erstellt`, ältere Spec `erstellt_am`. */
  erstellt: string;
  aktiv: boolean;
  regel: AboRegel | null;
  /** Am Abo persistierter letzter Rückblick (null, solange keiner lief). */
  rueckblick: Rueckblick | null;
  /**
   * Kuratiertes Beispiel-Abo. Es gehört niemandem, trägt einen fest
   * hinterlegten Rückblick und ist im Dienst schreibgeschützt (403 auf Löschen,
   * Rückblick, Testmail).
   */
  beispiel: boolean;
  /**
   * Für die Redaktion sichtbar (Paket C4). Ein FEHLENDES Feld heißt privat —
   * Alt-Abos wurden ohne Sichtbarkeitsfrage angelegt.
   */
  geteilt: boolean;
  /**
   * Gebiets-Schnappschuss vom Anlegen, im Format des Nutzerprofils
   * (`null` = alle, `[]` = keine, sonst die Auswahl; s. lib/abo-teilen.ts).
   */
  gebiet: string[] | null;
  /**
   * Nur bei Personen-Abos: die zuletzt verschickten Meldungen, gedeckelt vom
   * Dienst (`abo_person.MELDUNGEN_MAX`). Daraus baut die Mandatsträger-
   * Übersicht ihre Bänder („3 neue Nennungen, zuletzt am 11.08.").
   */
  meldungen: Meldung[];
};

export type Rueckblick = {
  /** Derzeit immer "fertig" (der Dienst antwortet synchron). */
  status: string;
  tage: number;
  kandidaten: number;
  geprueft: number;
  treffer: AboTreffer[];
  stand: string;
};

export type Testmail = {
  ok: boolean;
  empfaenger: string;
  dokumente: number;
};

// ------------------------------------------------- Normalisierung (defensiv)
//
// Der Dienst ist ein Prototyp und wird parallel weitergebaut. Ein fehlendes
// Feld darf die Seite NICHT weissbluten lassen — deshalb wird jede Antwort
// hier auf die erwartete Form gezogen, statt im JSX ueberall `?.` zu streuen.

function alsText(v: unknown): string {
  if (typeof v === "string") return v;
  if (typeof v === "number" && Number.isFinite(v)) return String(v);
  return "";
}

function alsTextListe(v: unknown): string[] {
  if (!Array.isArray(v)) return [];
  return v.map(alsText).filter((s) => s.length > 0);
}

function alsZahl(v: unknown): number {
  return typeof v === "number" && Number.isFinite(v) ? v : 0;
}

export function normalisiereRegel(raw: unknown): AboRegel {
  const r = (raw ?? {}) as Record<string, unknown>;
  const anyOf = Array.isArray(r.any_of)
    ? r.any_of.map((g) => (Array.isArray(g) ? alsTextListe(g) : alsTextListe([g]))).filter((g) => g.length > 0)
    : [];
  return {
    titel: alsText(r.titel),
    slugs: alsTextListe(r.slugs),
    orte: alsTextListe(r.orte),
    any_of: anyOf,
    not: alsTextListe(r.not),
    begruendung: alsText(r.begruendung),
    rueckfrage: alsText(r.rueckfrage),
    satz: alsText(r.satz),
  };
}

function normalisiereStelle(raw: unknown): AboStelle | null {
  if (!raw || typeof raw !== "object") return null;
  const s = raw as Record<string, unknown>;
  const stelle = {
    top: alsText(s.top).trim(),
    zusammenfassung: alsText(s.zusammenfassung).trim(),
    zitat: entzitiert(alsText(s.zitat)),
  };
  return stelle.zusammenfassung || stelle.zitat ? stelle : null;
}

/** Der KI-Inhaltsauszug, oder null. Kaputte Stellen fallen einzeln raus. */
function normalisiereInhalt(raw: unknown): AboInhalt | null {
  if (!raw || typeof raw !== "object") return null;
  const i = raw as Record<string, unknown>;
  if (!Array.isArray(i.stellen)) return null;
  return {
    version: alsZahl(i.version),
    stellen: i.stellen.map(normalisiereStelle).filter((s): s is AboStelle => s !== null),
  };
}

export function normalisiereTreffer(raw: unknown): AboTreffer {
  const t = (raw ?? {}) as Record<string, unknown>;
  const k = t.konfidenz;
  return {
    id: alsText(t.id),
    betreff: alsText(t.betreff),
    kommune: alsText(t.kommune),
    gremium: alsText(t.gremium),
    doktyp: alsText(t.doktyp),
    datum: alsText(t.datum),
    pdf_view_url: alsText(t.pdf_view_url),
    detail_url: alsText(t.detail_url),
    begruendung: alsText(t.begruendung),
    fundstelle: entzitiert(alsText(t.fundstelle)),
    konfidenz: typeof k === "number" && Number.isFinite(k) ? k : null,
    titel: alsText(t.titel).trim(),
    doktyp_label: alsText(t.doktyp_label).trim(),
    vorlagenart: alsText(t.vorlagenart).trim(),
    sitzungsdatum: alsText(t.sitzungsdatum).trim(),
    fundstelle_geprueft: typeof t.fundstelle_geprueft === "boolean" ? t.fundstelle_geprueft : null,
    inhalt: normalisiereInhalt(t.inhalt),
  };
}

function trefferListe(raw: unknown): AboTreffer[] {
  return Array.isArray(raw) ? raw.map(normalisiereTreffer) : [];
}

export function normalisiereEntwurf(raw: unknown): EntwurfAntwort {
  const d = (raw ?? {}) as Record<string, unknown>;
  return {
    regel: normalisiereRegel(d.regel),
    vorschau: trefferListe(d.vorschau),
    knapp_daneben: trefferListe(d.knapp_daneben),
    kandidaten: alsZahl(d.kandidaten),
    gefiltert: alsZahl(d.gefiltert),
    geprueft: alsZahl(d.geprueft),
    dauer_ms: alsZahl(d.dauer_ms),
  };
}

export function normalisiereAbo(raw: unknown): Abo {
  const a = (raw ?? {}) as Record<string, unknown>;
  const regel = a.regel ? normalisiereRegel(a.regel) : null;
  const person = a.typ === "person" ? normalisierePersonDaten(a) : null;
  const istGremien = a.typ === "gremium" || a.typ === "sitzung";
  const gremien = istGremien ? normalisiereGremienDaten(a) : null;
  const istStoryalarm = a.typ === "storyalarm";
  return {
    id: alsText(a.id),
    // Ohne Feld ist es ein Themen-Abo: so schrieb der Dienst alle Abos, bevor
    // es den zweiten Typ gab. Die zwei Gremien-Typen bleiben, was sie sind:
    // als „thema" gelesen stünden sie ohne Regel unter den Themen.
    typ: a.typ === "person" || istGremien || istStoryalarm ? (a.typ as AboTyp) : "thema",
    person,
    gremien,
    storyalarm: istStoryalarm ? normalisiereStoryalarmDaten(a) : null,
    // Fällt der Titel aus, hilft die Regel weiter (dort steht derselbe Titel);
    // bei einem Personen-Abo ist der Name der Person der Titel, bei einem
    // Gremien-Abo der Name des Gremiums.
    titel:
      alsText(a.titel) || regel?.titel || person?.name || gremien?.gremium.name || "Ohne Titel",
    email: alsText(a.email),
    rhythmus: alsText(a.rhythmus),
    // Der Dienst schickt `erstellt`; `erstellt_am` steht in einer älteren
    // Fassung der Schnittstellen-Beschreibung. Beides annehmen kostet nichts.
    erstellt: alsText(a.erstellt) || alsText(a.erstellt_am),
    aktiv: a.aktiv !== false,
    regel,
    rueckblick: a.rueckblick ? normalisiereRueckblick(a.rueckblick) : null,
    beispiel: a.beispiel === true,
    geteilt: a.geteilt === true,
    gebiet: Array.isArray(a.gebiet)
      ? a.gebiet.filter((g): g is string => typeof g === "string" && g.length > 0)
      : null,
    meldungen: normalisiereMeldungen(a.meldungen),
  };
}

/**
 * Kuratierte Beispiele von den eigenen Abos trennen. Sie stehen in zwei
 * Abschnitten: die Beispiele zeigen ungefragt, was das Werkzeug leistet, die
 * eigenen gehören der eingetippten Adresse.
 */
export function teileAbos(abos: Abo[]): { beispiele: Abo[]; eigene: Abo[] } {
  return {
    beispiele: abos.filter((a) => a.beispiel),
    eigene: abos.filter((a) => !a.beispiel),
  };
}

/**
 * Einzeiler über einen fertigen Rückblick, der auch eingeklappt schon den
 * Nutzen zeigt: so viele Dokumente wären per Mail gekommen.
 */
export function rueckblickZusammenfassung(rb: Rueckblick): string {
  const n = rb.treffer.length;
  const tage = rb.tage || 90;
  const kopf =
    n === 0
      ? "kein passendes Dokument"
      : n === 1
        ? "1 passendes Dokument"
        : `${n} passende Dokumente`;
  return `${kopf} in ${tage} Tagen, aus ${rb.geprueft} geprüften`;
}

export function normalisiereAbos(raw: unknown): Abo[] {
  const d = (raw ?? {}) as Record<string, unknown>;
  const liste = Array.isArray(d.abos) ? d.abos : Array.isArray(raw) ? raw : [];
  return liste.map(normalisiereAbo).filter((a) => a.id.length > 0);
}

export function normalisiereRueckblick(raw: unknown): Rueckblick {
  const d = (raw ?? {}) as Record<string, unknown>;
  const r = (d.rueckblick ?? d) as Record<string, unknown>;
  return {
    status: alsText(r.status),
    tage: alsZahl(r.tage),
    kandidaten: alsZahl(r.kandidaten),
    geprueft: alsZahl(r.geprueft),
    treffer: trefferListe(r.treffer),
    stand: alsText(r.stand),
  };
}

// ------------------------------------------------------------- Anzeige

/**
 * Rhythmus-Auswahl im Formular. Die Werte sind exakt die zwei Schlüssel, die
 * `abo_zustellung.RHYTHMEN` im Dienst kennt.
 *
 * „Sofort" ist seit 2026-08-11 raus (bewusste Entscheidung): Der Zustell-Lauf
 * geht einmal täglich um 6:30. Ein Abo, das „sofort" verspricht und frühestens
 * am nächsten Morgen meldet, wäre ein falsches Versprechen. Alt-Abos mit dem
 * Wert laufen weiter — der Dienst übersetzt ihn nach „täglich"
 * (`abo_zustellung.normiere_rhythmus`), `rhythmusLabel` zeigt dasselbe.
 */
export const RHYTHMEN = [
  { wert: "taeglich", label: "Täglich", hinweis: "Eine Sammelmail pro Tag." },
  { wert: "woechentlich", label: "Wöchentlich", hinweis: "Eine Sammelmail pro Woche." },
] as const;

export const DEFAULT_RHYTHMUS = "woechentlich";

export function rhythmusLabel(wert: string): string {
  // Alt-Abos tragen „sofort" weiter im Speicher; der Dienst behandelt sie
  // täglich. Die Anzeige darf davon nicht abweichen, sonst steht in der Liste
  // ein Versprechen, das niemand mehr einlöst.
  const schluessel = wert === "sofort" ? "taeglich" : wert;
  const treffer = RHYTHMEN.find((r) => r.wert === schluessel);
  return treffer ? treffer.label : wert || "unbekannt";
}

/**
 * Slug lesbar machen (`bad-rothenfelde` -> `Bad Rothenfelde`). Es gibt im Frontend keine
 * Slug-zu-Name-Tabelle, und eine eigene wäre eine zweite Wahrheit neben der
 * Pipeline. Für die Beta reicht die mechanische Verschönerung.
 */
export function slugLabel(slug: string): string {
  return slug
    .split(/[-_]/)
    .filter(Boolean)
    .map((teil) => teil.charAt(0).toUpperCase() + teil.slice(1))
    .join(" ");
}

/**
 * Der anzuzeigende Portal-Name. Die Tabelle kommt aus dem Index
 * (lib/portal-namen.ts) und ist die Wahrheit der Pipeline; `slugLabel` bleibt
 * der Notnagel für ein Portal, das noch keine Vorlage im Bestand hat.
 */
export function portalLabel(slug: string, namen?: Record<string, string>): string {
  const name = (namen?.[slug] ?? "").trim();
  return name || slugLabel(slug);
}

/** Marke für einen Wortstamm — ein einzelnes Auslassungszeichen. */
const STAMM_MARKE = "…";

/**
 * Die Chip-Beschriftung eines Suchbegriffs.
 *
 * Die Regel sucht mit WORTSTÄMMEN (abo_prompts.REGEL_SYSTEM): "modernis"
 * findet Modernisierung, modernisieren und Modernisierungskonzept,
 * "bürgerinitiativ" auch die Bürgerinitiativen. Roh angezeigt sieht genau das
 * aber nach einem abgeschnittenen Wort aus — nach einem Fehler in der Anzeige,
 * über den Testleser prompt gestolpert sind. Das Auslassungszeichen macht die
 * Absicht sichtbar; erklärt wird sie einmal unter den Gruppen.
 *
 * Die Marke gilt für Suchbegriffe und Ausschlüsse, NICHT für den Ortsbezug:
 * Orte werden als ganze Namen gesucht (kurze sogar mit Wortgrenze auf beiden
 * Seiten, s. abo_regel.ort_trifft), ein "…" verspräche dort das Falsche.
 */
export function begriffLabel(term: string): string {
  const t = (term ?? "").trim();
  if (!t) return "";
  return t.endsWith(STAMM_MARKE) ? t : `${t}${STAMM_MARKE}`;
}

export type ChipGruppe = { schluessel: string; begriffe: string[] };

/**
 * Die `any_of`-Gruppen der Regel als Chip-Reihen. Innerhalb einer Gruppe gilt
 * ODER, zwischen den Gruppen UND, deshalb bleibt die Gruppierung erhalten
 * statt alles zu einer flachen Chip-Wolke zu verschmelzen (die würde die
 * Bedeutung der Regel verfälschen). Leere Gruppen fallen raus, Dubletten
 * innerhalb einer Gruppe ebenso.
 */
export function chipGruppen(regel: AboRegel | null): ChipGruppe[] {
  if (!regel) return [];
  const gruppen: ChipGruppe[] = [];
  regel.any_of.forEach((gruppe, i) => {
    const begriffe: string[] = [];
    for (const b of gruppe) {
      const t = b.trim();
      if (t && !begriffe.some((x) => x.toLowerCase() === t.toLowerCase())) begriffe.push(t);
    }
    if (begriffe.length > 0) gruppen.push({ schluessel: `g${i}`, begriffe });
  });
  return gruppen;
}

/**
 * Kurzer Satz, der die Regel in Worten zusammenfasst (über der Chip-Liste).
 * Die Aufzählung steht im Dativ ("Gesucht wird mit …") und verbindet das
 * letzte Glied mit "und" statt mit Komma, sonst liest sich der Satz falsch.
 */
export function regelKurzfassung(regel: AboRegel | null): string {
  const gruppen = chipGruppen(regel);
  if (gruppen.length === 0) return "Diese Regel hat noch keine Suchbegriffe.";
  const teile = [
    gruppen.length === 1
      ? "einer Begriffsgruppe"
      : `${gruppen.length} Begriffsgruppen, die alle zutreffen müssen`,
  ];
  if (regel && regel.orte.length > 0) {
    teile.push(regel.orte.length === 1 ? "einem Ortsbezug" : `${regel.orte.length} Ortsbezügen`);
  }
  if (regel && regel.not.length > 0) {
    teile.push(regel.not.length === 1 ? "einem Ausschluss" : `${regel.not.length} Ausschlüssen`);
  }
  return `Gesucht wird mit ${aufzaehlung(teile)}.`;
}

/** "a", "a und b", "a, b und c". */
export function aufzaehlung(teile: string[]): string {
  if (teile.length === 0) return "";
  if (teile.length === 1) return teile[0];
  return `${teile.slice(0, -1).join(", ")} und ${teile[teile.length - 1]}`;
}

// --------------------------------------------------------- Adresse und Liste
//
// **Seit dem Login-Zwang kommt die Adresse aus der Anmeldung** (Paket C3). Bis
// dahin merkte der Browser sie in `localStorage` (`rm_abo_email`), weil diese
// Seite als einzige keinen Login hatte; die Abo-Liste hing allein daran, dass
// jemand die richtige Adresse eintippte, und der Dienst maskierte sie in der
// Antwort. Das war Bequemlichkeit mit dem Anschein von Schutz. Beides ist weg:
// `lib/abo-token.ts` + `GET /api/abo-token` beglaubigen die Session-Adresse
// gegenüber dem Dienst, und der gibt daraufhin genau ihre Abos heraus.
//
// Alt-Abos brauchen keine Migration: sie tragen dieselbe Adresse und tauchen
// auf, sobald sich ihr Besitzer anmeldet.


/**
 * Pfad für `GET /abos`.
 *
 * Ohne Adresse liefert der Dienst die Beispiel-Abos, an denen ein neuer
 * Besucher sofort sieht, was das Werkzeug kann. Mit Adresse zusätzlich deren
 * eigene. Wer ein gültiges Token mitschickt, bekommt seine Liste ohnehin —
 * der Dienst ignoriert den Parameter dann (sonst käme man mit dem eigenen
 * Token an fremde Listen).
 */
export function abosPfad(email: string): string {
  const wert = (email ?? "").trim();
  if (!emailPlausibel(wert)) return "/abos";
  return `/abos?email=${encodeURIComponent(wert)}`;
}

/**
 * Text für die leere Abo-Liste. Mit dem Login gibt es nur noch EINEN Fall:
 * angemeldet, aber nichts abonniert. Der frühere Zustand „wir wissen noch
 * nicht, wer du bist" kann nicht mehr eintreten.
 */
export function leereListeText(email: string): string {
  const wert = (email ?? "").trim();
  if (!emailPlausibel(wert)) {
    return "Sobald du ein Thema abonniert hast, erscheint es hier.";
  }
  return `Für ${wert} ist derzeit kein Thema abonniert.`;
}

/** Konfidenz als Prozenttext. Der Dienst liefert 0..1 oder 0..100. */
export function konfidenzLabel(k: number | null): string {
  if (k === null) return "";
  const prozent = k <= 1 ? Math.round(k * 100) : Math.round(k);
  return `${Math.max(0, Math.min(100, prozent))} % Konfidenz`;
}

/** Sekundenzähler: unter einer Minute "42 s", darüber "1:07 min". */
export function sekundenText(sekunden: number): string {
  const s = Math.max(0, Math.floor(sekunden));
  if (s < 60) return `${s} s`;
  const min = Math.floor(s / 60);
  const rest = s % 60;
  return `${min}:${String(rest).padStart(2, "0")} min`;
}

// --------------------------------------------------------- Ladezustände

export type LaufAktion = "entwurf" | "abo" | "rueckblick" | "testmail";
export type Laufend = { aktion: LaufAktion; id?: string } | null;

/**
 * Was gerade passiert, in Worten. Die Vorschau dauert 40 bis 90 Sekunden;
 * ohne erzählenden Zwischenstand hält die Testperson die Seite für kaputt.
 * Die Schwellen sind Anzeige-Kosmetik, keine echten Fortschrittsmeldungen des
 * Dienstes (der liefert erst am Ende), deshalb bewusst vage formuliert.
 */
export function laufHinweis(aktion: LaufAktion, sekunden: number): string {
  if (aktion === "abo") return "Das Abo wird gespeichert.";
  if (aktion === "testmail") return "Die Beispielmail wird erzeugt und verschickt.";
  if (aktion === "rueckblick") {
    if (sekunden < 10) return "Die Dokumente der letzten 90 Tage werden zusammengesucht.";
    if (sekunden < 35) return "Die Kandidaten werden gefiltert.";
    return "Jeder Kandidat wird einzeln geprüft. Das ist der langsame Teil.";
  }
  if (sekunden < 8) return "Aus deinem Satz wird eine Suchregel gebaut.";
  if (sekunden < 25) return "Die Regel läuft gegen den Dokumentenbestand.";
  if (sekunden < 60) return "Die Kandidaten werden einzeln auf Passung geprüft.";
  return "Fast fertig. Die letzten Kandidaten werden geprüft.";
}

/** Solange irgendetwas läuft, sind alle Buttons gesperrt (ein Dienst, ein Kontingent). */
export function istGesperrt(laufend: Laufend): boolean {
  return laufend !== null;
}

/** Grobe Plausibilität, kein RFC-Parser: Tippfehler sollen früh auffallen. */
export function emailPlausibel(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email.trim());
}

export function abonnierenMoeglich(opts: {
  regel: AboRegel | null;
  email: string;
  laufend: Laufend;
}): boolean {
  if (istGesperrt(opts.laufend)) return false;
  if (!opts.regel) return false;
  return emailPlausibel(opts.email);
}

// ------------------------------------------------------------- Fehler

/**
 * Wählt die Meldung, die der Testperson gezeigt wird. Reihenfolge:
 * 1. Tageskontingent (429) bekommt einen eigenen, erklärenden Text, weil
 *    "HTTP 429" niemandem sagt, dass morgen wieder etwas geht.
 * 2. Das `fehler`-Feld des Dienstes, wenn vorhanden (Python weiß mehr).
 * 3. Fallback mit Status, damit die Meldung nie leer ist.
 */
export function fehlerText(status: number, body: unknown, fallback: string): string {
  const feld = (body ?? {}) as Record<string, unknown>;
  const vomDienst = typeof feld.fehler === "string" ? feld.fehler.trim() : "";
  if (status === 429) {
    return (
      vomDienst ||
      "Das Tageskontingent ist aufgebraucht. Der Dienst prüft pro Tag nur eine begrenzte Zahl an Dokumenten, morgen geht es weiter."
    );
  }
  if (vomDienst) return vomDienst;
  return `${fallback} (HTTP ${status})`;
}

/**
 * Meldung für den Fall, dass gar keine Antwort kam (Netzabbruch, Dienst aus,
 * CORS). Bewusst getrennt von `fehlerText`: hier gibt es keinen Status und
 * keine Dienst-Nachricht, und der wahrscheinlichste Grund ist ein anderer.
 */
export function netzFehlerText(fallback: string): string {
  return `${fallback} Der Dienst war nicht erreichbar. Läuft er gerade, und stimmt die konfigurierte Adresse?`;
}

/**
 * Antwort-Body als JSON, oder null. Ein nicht-JSON-Body ist hier ein
 * ERWARTETER Fall (Fehlerseite eines Proxys, leerer 204-Body), kein
 * verschluckter App-Fehler: der HTTP-Status trägt die Information, und der
 * Aufrufer baut daraus über `fehlerText` trotzdem eine sinnvolle Meldung.
 * Liegt hier statt im Client, damit im Komponenten-Code kein leerer
 * catch-Block steht (siehe frontend/CLAUDE.md, Error-Reporting).
 */
export function parseJsonSicher(text: string): unknown {
  const t = text.trim();
  if (!t) return null;
  try {
    return JSON.parse(t);
  } catch {
    return null;
  }
}

/**
 * Fehler mit fertiger, für die Testperson lesbarer Meldung plus HTTP-Status.
 * Wird geworfen, wenn der Dienst geantwortet hat, aber mit einem Fehlerstatus.
 */
export class AboFehler extends Error {
  readonly status: number;
  readonly body: unknown;
  constructor(message: string, status: number, body: unknown) {
    super(message);
    this.name = "AboFehler";
    this.status = status;
    this.body = body;
  }
}

/**
 * Die Dokument-Id eines Abo-Treffers — der Schlüssel, unter dem dasselbe
 * Dokument auch im Vorlagen- bzw. Sitzungsindex steht.
 *
 * Der Abo-Dienst reicht die Id aus `explorer.json`/`sitzungen.json` unverändert
 * durch (`abo_korpus.kandidat_aus_vorlage`); für Sitzungen hängt er ein
 * `#<doktyp>` an, weil ein Treffer dort ein einzelnes Dokument der Sitzung
 * meint. Für die Frage „gehört dieser Eintrag zu einem meiner Themen?" zählt
 * die Sitzung, nicht welches ihrer Dokumente — deshalb der Schnitt am `#`.
 *
 * `null` bei fehlender Id: `normalisiereTreffer` macht aus einem fehlenden Feld
 * einen Leerstring, und der würde sonst als gültige Id durchgehen und jeden
 * Eintrag ohne Id mit jedem anderen zusammenbringen.
 */
export function trefferDokumentId(treffer: { id: string }): string | null {
  const roh = (treffer.id ?? "").trim();
  if (!roh) return null;
  const ohneDoktyp = roh.split("#")[0];
  return ohneDoktyp || null;
}
