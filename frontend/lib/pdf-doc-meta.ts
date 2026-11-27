// Relativer Import (nicht "@/lib/…"): der Alias ist nur fuer den Typecheck
// verdrahtet, Vitest loest ihn nicht auf (Konvention wie text-sidecar.ts).
import type { Dokument, Vorlage } from "./explorer-data";
import type { Sitzung } from "./sitzungen";

// Rueckweg von einer PDF-URL zu ihren Metadaten.
//
// Die /pdf-Seite kennt nur `src` — mehr steht nicht in der URL. Fuer einen
// sprechenden Download-Namen ("Melle_VO-15479_Bebauungsplan-Lokviertel.pdf"
// statt "00_vorlage.pdf") und fuer die OCR-Textfassung braucht sie aber
// Stadt/Nummer/Betreff bzw. Gremium/Datum. Diese Funktion sucht sie in den
// beiden ohnehin geladenen Indexen.

export type DocMeta = {
  stadt: string | null;
  /** Der Kommune-SLUG („melle"), nicht der Anzeigename („Melle").
   *
   *  Getrennt von `stadt`, weil beide Werte gebraucht werden und ihre
   *  Verwechslung teuer ist: die Nutzungs-Analyse zählt Kommunen über den Slug
   *  (so melden es die Inline-Wege im Explorer), und ein Anzeigename daneben
   *  spaltete dieselbe Kommune in zwei Zähler — die Abdeckung „x von 28" käme
   *  dann rechnerisch über 100 %. */
  slug?: string | null;
  vorlagennummer?: string | null;
  betreff?: string | null;
  gremium?: string | null;
  sitzungsdatum?: string | null;
  rolle?: string | null;
  label?: string | null;
  /** Die Vorlage samt Dokument — Grundlage der Sidecar-URL (nur bei Vorlagen). */
  vorlage?: Vorlage;
  dokument?: Dokument;
};

export function findDocMeta(
  src: string,
  vorlagen: Vorlage[],
  sitzungen: Sitzung[],
): DocMeta | null {
  for (const v of vorlagen) {
    // pdf_view_url ist bei den meisten Vorlagen identisch mit dem
    // "vorlage"-Eintrag in dokumente[], bei Alt-Eintraegen aber die einzige
    // Quelle — deshalb beide pruefen.
    if (v.pdf_view_url === src) {
      const doc =
        v.dokumente?.find((d) => d.url === src) ??
        ({ rolle: "vorlage", label: null, url: src, reihenfolge: 0 } as Dokument);
      return {
        stadt: v.stadt,
        slug: v.slug,
        vorlagennummer: v.vorlagennummer,
        betreff: v.betreff,
        rolle: doc.rolle,
        label: doc.label,
        vorlage: v,
        dokument: doc,
      };
    }
    const doc = v.dokumente?.find((d) => d.url === src);
    if (doc) {
      return {
        stadt: v.stadt,
        slug: v.slug,
        vorlagennummer: v.vorlagennummer,
        betreff: v.betreff,
        rolle: doc.rolle,
        label: doc.label,
        vorlage: v,
        dokument: doc,
      };
    }
  }

  for (const s of sitzungen) {
    const doc = s.dokumente?.find((d) => d.url === src);
    if (doc) {
      // BEWUSST kein `betreff`: pdfFilename schaltet ueber
      // `vorlagennummer || betreff` ins Vorlagen-Schema. Ein Sitzungsdokument
      // bekaeme sonst den falschen Namensaufbau.
      return {
        stadt: s.stadt,
        slug: s.slug,
        gremium: s.gremium,
        sitzungsdatum: s.sitzungsdatum,
        rolle: doc.doktyp,
        label: doc.label,
      };
    }
  }

  return null;
}
