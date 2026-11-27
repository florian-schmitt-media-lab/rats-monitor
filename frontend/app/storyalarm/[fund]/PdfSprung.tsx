"use client";

// „Im PDF zeigen“ an einem Beleg: öffnet den Viewer in einem neuen Tab an der
// Stelle des Zitats (lib/storyalarm.ts `pdfHref`) und meldet `pdf_opened` mit
// dem Weg `storyalarm`.

import { FileText } from "lucide-react";
import { meldePdfGeoeffnet } from "@/lib/analytics/call-sites";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { pdfHref } from "@/lib/storyalarm";

export default function PdfSprung({
  pdfUrl,
  zitat,
  kommune,
}: {
  pdfUrl: string;
  zitat: string;
  /** Slug des Funds, für die Meldung `pdf_opened`. */
  kommune: string;
}) {
  const href = pdfHref({ pdf_url: pdfUrl, zitat });
  if (!href) return null;
  return (
    <a
      className="lnk sa-pdf-sprung"
      href={href}
      target="_blank"
      rel="noopener"
      title="Öffnet das PDF an der Stelle des Zitats"
      onClick={() => {
        addBreadcrumb("action", "storyalarm-pdf", { pdf: pdfUrl });
        meldePdfGeoeffnet(pdfUrl, "storyalarm", kommune);
      }}
    >
      <FileText className="ic" aria-hidden="true" />
      Im PDF zeigen
    </a>
  );
}
