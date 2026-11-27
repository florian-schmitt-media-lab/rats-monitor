// Sprechender Download-Dateiname fuer ein PDF aus dem Explorer.
// Ohne das hier heisst jede zweite Datei im Download-Ordner "00_vorlage.pdf".

export type PdfFilenameMeta = {
  stadt?: string | null;
  vorlagennummer?: string | null;
  betreff?: string | null;
  /** Sitzungsdokument: Gremium + Sitzungstermin statt Vorlagennummer. */
  gremium?: string | null;
  sitzungsdatum?: string | null;
  /** Dokument innerhalb der Vorlage: "vorlage" | "anlage" | … */
  rolle?: string | null;
  /** Beschriftung des Dokuments (Anlagen-Titel bzw. Doktyp der Sitzung). */
  label?: string | null;
  /** PDF-URL (oder Basename) als Rueckfallebene, wenn Metadaten fehlen. */
  fallback?: string | null;
};

const GENERISCH = "dokument.pdf";

// Obergrenze inkl. ".pdf". 120 liegt weit unter dem, was Dateisysteme koennen
// (255 Bytes), haelt den Namen aber in Downloadlisten noch lesbar.
export const MAX_FILENAME_LEN = 120;

// Kuerzt NUR den Stamm, die Endung bleibt immer erhalten; ein durch den Schnitt
// freigelegter Trenner am Ende faellt weg ("…-.pdf" saehe kaputt aus).
function limitLength(name: string): string {
  if (name.length <= MAX_FILENAME_LEN) return name;
  const stamm = name
    .slice(0, -4)
    .slice(0, MAX_FILENAME_LEN - 4)
    .replace(/[-_]+$/, "");
  return stamm ? `${stamm}.pdf` : GENERISCH;
}

// Deutsche Umlaute werden AUSGESCHRIEBEN, nicht nur entdiakritisiert:
// "Osnabrueck" ist als Dateiname lesbar, "Osnabruck" waere falsch geschrieben.
// Alles uebrige Diakritische (é, ç, ł …) faellt danach per NFD auf den
// Grundbuchstaben zurueck.
const UMLAUTE: Record<string, string> = {
  ä: "ae",
  ö: "oe",
  ü: "ue",
  ß: "ss",
  Ä: "Ae",
  Ö: "Oe",
  Ü: "Ue",
};

function transliterate(raw: string): string {
  let out = "";
  for (const ch of raw) out += UMLAUTE[ch] ?? ch;
  return out.normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}

// Ein Namens-Segment ASCII-sicher machen: Umlaute transliterieren, alles
// uebrige Sonderzeichen zu "-", keine doppelten/aeusseren Trenner.
function segment(raw: string): string {
  return transliterate(raw)
    .replace(/[^A-Za-z0-9]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^-|-$/g, "");
}

export function pdfFilename(meta: PdfFilenameMeta): string {
  const istVorlage = Boolean(meta.vorlagennummer || meta.betreff);
  // Nur ANLAGEN tragen ihr Label im Namen; das Label des Hauptdokuments ist
  // stumpf "Vorlage" und wuerde den Namen nur verlaengern.
  const anlage = istVorlage && meta.rolle && meta.rolle !== "vorlage"
    ? meta.label
    : null;
  // Die Stadt allein identifiziert nichts ("Melle.pdf" sagt im Download-Ordner
  // weniger als der Original-Basename); mindestens eine der identifizierenden
  // Angaben muss dazukommen, sonst greift die Rueckfallebene.
  const ident = (
    istVorlage
      ? [meta.vorlagennummer, meta.betreff, anlage]
      : [meta.gremium, meta.sitzungsdatum, meta.label]
  )
    .map((p) => segment(String(p ?? "")))
    .filter(Boolean);
  if (!ident.length) return fallbackName(meta.fallback);
  const parts = [segment(String(meta.stadt ?? "")), ...ident].filter(Boolean);
  return limitLength(`${parts.join("_")}.pdf`);
}

// Prozent-Sequenzen aufloesen; bei kaputter Kodierung bleibt der Rohtext
// stehen (er wird danach ohnehin gesaeubert) — kein Fehlerfall, nur Rueckfall.
function safeDecode(s: string): string {
  try {
    return decodeURIComponent(s);
  } catch {
    return s;
  }
}

// Basename aus der PDF-URL: Query-String ab, Pfad ab, ASCII-sicher machen.
// Unterstriche bleiben hier stehen (anders als in den Namens-Segmenten): der
// Basename ist bereits ein Dateiname, "00_vorlage" soll so wiedererkennbar sein.
function fallbackName(fallback?: string | null): string {
  const roh = String(fallback ?? "").split(/[?#]/)[0];
  const basis = safeDecode(roh.split("/").pop() ?? "").replace(/\.pdf$/i, "");
  const name = transliterate(basis)
    .replace(/[^A-Za-z0-9_]+/g, "-")
    .replace(/-+/g, "-")
    .replace(/^[-_]+|[-_]+$/g, "");
  return name ? limitLength(`${name}.pdf`) : GENERISCH;
}

// Kennzeichen der markierten Fassung. Unterstrich als Trenner, weil auch die
// Namens-Segmente mit Unterstrich verkettet werden ("Melle_VO-15479_…").
const MARKIERT_SUFFIX = "_markiert";

/**
 * Der Dateiname der Fassung MIT eingezeichneten Suchtreffern.
 *
 * Bewusst ein eigener Name: im Download-Ordner müssen Original und markierte
 * Fassung nebeneinander liegen können, ohne dass der Browser "(1)" anhängt und
 * niemand mehr weiß, welche welche ist. Gekürzt wird wie überall am Stamm, das
 * Kennzeichen und die Endung bleiben stehen.
 */
export function markiertFilename(name: string): string {
  const stamm = name.replace(/\.pdf$/i, "");
  const platz = MAX_FILENAME_LEN - MARKIERT_SUFFIX.length - 4;
  const gekuerzt = stamm.length > platz ? stamm.slice(0, platz).replace(/[-_]+$/, "") : stamm;
  return `${gekuerzt || "dokument"}${MARKIERT_SUFFIX}.pdf`;
}
