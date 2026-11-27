import { ArrowLeft, ExternalLink } from "lucide-react";
import PdfViewer, { type PdfEntity } from "@/app/components/PdfViewer";
import ExplorerBackLink from "@/app/components/ExplorerBackLink";
import { resolvePdfSrc } from "@/lib/pdf-src";
import TrackeEreignis from "@/app/components/TrackeEreignis";
import { wasOpenedInNewTab, NEW_TAB_PARAM } from "@/lib/pdf-nav";
import { PUBLIC_BASE } from "@/lib/explorer-data";
import { getEntitiesByDoc, getEntitiesIndex } from "@/lib/entities-data";
import { entityInDoc, isValidEntityId, pdfKeyFromUrl } from "@/lib/entities";
import { themenUiUnlockedForRequest } from "@/lib/themen-access";
import { getExplorerData } from "@/lib/explorer-data";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { findDocMeta } from "@/lib/pdf-doc-meta";
import { pdfFilename } from "@/lib/pdf-filename";
import { sidecarTextUrl } from "@/lib/text-sidecar";

// Eigenstaendige Viewer-Seite, Ziel des "neuer Tab"-Buttons aus dem Explorer.
// `src` (Objekt-Key oder volle GCS-URL) + `q` (Suchbegriff) kommen aus der URL —
// `src` wird gegen den vertrauenswuerdigen Bucket geprueft (SSRF-Schutz).
// Zusaetzlich laedt der Server die Entitaeten dieses Dokuments (entities-bydoc)
// fuer die klickbaren Themen-Highlights; `entity` (von /themen/<id>) markiert,
// zu welchem Thema der Viewer initial scrollen soll. Fehlen die Themen-Daten,
// rendert der Viewer schlicht ohne Entity-Highlights (stille Degradierung).
export const dynamic = "force-dynamic";

function first(v: string | string[] | undefined): string | undefined {
  return Array.isArray(v) ? v[0] : v;
}

export default async function PdfPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const src = resolvePdfSrc(first(sp.src), PUBLIC_BASE);
  const q = first(sp.q)?.trim() || "";
  const terms = q ? [q] : [];
  // Nur über den "neuer Tab"-Button geöffnete Tabs dürfen sich beim "← Explorer"-
  // Klick schließen; direkt aufgerufene /pdf-Links navigieren wie bisher.
  const closeTab = wasOpenedInNewTab(first(sp[NEW_TAB_PARAM]));
  // Snippet der angeklickten Fundstelle (Dossier „Wo der Name im Volltext
  // auftaucht"). Der Viewer springt damit an DIE Stelle statt an die erste
  // Namensnennung im Dokument.
  const stelle = first(sp.stelle)?.trim() || "";

  if (!src) {
    return (
      <main className="pdfstage">
        <p>Ungültige oder nicht erlaubte PDF-Quelle.</p>
        <p>
          <a href="/explorer">
            <ArrowLeft className="ic" aria-hidden="true" /> Zurück zum Explorer
          </a>
        </p>
      </main>
    );
  }

  const entityParam = first(sp.entity) || "";
  const focusEntityId = isValidEntityId(entityParam) ? entityParam : undefined;

  // Entitaeten dieses Dokuments (bydoc keyt per unquoted GCS-Objekt-Key) +
  // n_docs aus dem Index fuer das Klick-Popover ("X Dokumente"). Solange die
  // Themen-UI versteckt ist (s. lib/themen-access.ts), sehen nur die Beta-
  // Berechtigten (localhost, THEMEN_UI=1, THEMEN_UI_EMAILS) die Highlights beim
  // normalen PDF-Aufruf; fuer alle anderen gibt es sie weiterhin nur auf den
  // Deep-Links von den Themenseiten (&entity=...).
  //
  // Der Deep-Link zaehlt aber NUR, wenn die Id wirklich in diesem Dokument
  // vorkommt (entityInDoc) — `isValidEntityId` prueft bloss das Format, ein
  // geratenes &entity=e-000000000000 wuerde sonst das Gate aushebeln. Dafuer
  // muessen wir die bydoc-Daten vorher laden.
  const unlocked = await themenUiUnlockedForRequest();
  let entities: PdfEntity[] = [];
  if (unlocked || focusEntityId) {
    const key = pdfKeyFromUrl(src, PUBLIC_BASE);
    const [bydoc, index] = await Promise.all([getEntitiesByDoc(), getEntitiesIndex()]);
    const docEntities = (key ? bydoc[key] : undefined) ?? [];
    if (unlocked || entityInDoc(docEntities, focusEntityId)) {
      const nDocsById = new Map(index.map((e) => [e.id, e.n_docs]));
      entities = docEntities.map((e) => ({
        id: e.id,
        typ: e.typ,
        name: e.name,
        mentions: e.mentions,
        person_id: e.person_id,
        n_docs: nDocsById.get(e.id) ?? null,
      }));
    }
  }

  // Rueckweg von der URL zu den Metadaten: fuer den sprechenden Download-Namen
  // und die OCR-Textfassung (Notloesung bei gescannten PDFs). Findet der Lookup
  // nichts (unbekannte, aber erlaubte Bucket-URL), faellt pdfFilename auf den
  // Basename zurueck und die Textfassung entfaellt still.
  const [vorlagen, sitzungen] = await Promise.all([getExplorerData(), getSitzungenData()]);
  const meta = findDocMeta(src, vorlagen, sitzungen);
  const filename = pdfFilename({
    stadt: meta?.stadt,
    vorlagennummer: meta?.vorlagennummer,
    betreff: meta?.betreff,
    gremium: meta?.gremium,
    sitzungsdatum: meta?.sitzungsdatum,
    rolle: meta?.rolle,
    label: meta?.label,
    fallback: src,
  });
  const textUrl =
    meta?.vorlage && meta.dokument ? sidecarTextUrl(meta.vorlage, meta.dokument) : undefined;

  return (
    <main className="pdfstage">
      {/* Zählt „PDF geöffnet" für den Weg „eigener Tab". Muss HIER stehen und
          nicht im Tracker: nur die Server-Seite kennt `src` — der Tracker sieht
          die Query grundsätzlich nie (Recherchegeheimnis, s.
          lib/analytics/tracker.ts). Der Dokument-Key ist die Grundlage der
          Archiv-Tiefe: der nächtliche Rollup joint ihn gegen den Index und
          rechnet aus, wie alt das gelesene Dokument war. */}
      <TrackeEreignis
        name="pdf_opened"
        detail={{
          dokument: pdfKeyFromUrl(src, PUBLIC_BASE) || src,
          weg: "tab",
          // Der SLUG, nicht der Anzeigename: die Inline-Wege im Explorer melden
          // ebenfalls den Slug, und zwei Schreibweisen derselben Kommune
          // spalteten die Kommunen-Abdeckung in zwei Zähler.
          ...(meta?.slug ? { kommune: meta.slug } : {}),
        }}
      />
      <PdfViewer
        src={src}
        terms={terms}
        entities={entities}
        focusEntityId={focusEntityId}
        stelle={stelle}
        showFindbar
        downloadFilename={filename}
        textUrl={textUrl}
        toolbarLinks={
          <>
            <ExplorerBackLink closeTab={closeTab} />
            <a href={src} target="_blank" rel="noopener">
              Original-PDF
              <ExternalLink className="ic" aria-hidden="true" />
            </a>
          </>
        }
      />
    </main>
  );
}
