"use client";
// analytics: PDF-Öffnen meldet /pdf (pdf_opened), Download PdfDownloadButton, Beratungsfolge BeratungsSpalte, übrige Links sind Navigation

// Die Vorlagen-Karte: Kopfdaten, Themen-Chips, Kurzzusammenfassung, Vorlage-PDF
// links, rechts daneben dauerhaft Beratungsfolge und Anlagen (BeratungsSpalte,
// seit 2026-10; Entwurf mockups/src/explorer-rechte-spalte/variante-1.html).
//
// Lag bis 2026-08-12 in app/explorer/explorer-client.tsx und ist von dort
// UNVERÄNDERT herausgelöst (Muster wie Summary.tsx), weil die neue Vorlagen-
// Detailseite `/vorlage/<slug>/<sourceId>` dieselbe Karte zeigt. Eine Kopie
// liefe beim nächsten Karten-Feature auseinander.
//
// Die Karte kennt keinen Explorer-Zustand: alles kommt als Prop herein. `q` ist
// im Explorer der Suchbegriff (Hervorhebung + PDF-Highlight), auf der
// Detailseite schlicht leer.

import { useMemo } from "react";
import Link from "next/link";
import { ExternalLink } from "lucide-react";
import type { Vorlage } from "@/lib/explorer-data";
import type { SummarySegment } from "@/lib/summary-person-links";
import type { Hit } from "@/lib/fulltext-search";
import type { Gremium, GremiumLookup } from "@/lib/gremien";
import type { SitzungenIndex, SitzungsLookup } from "@/lib/sitzungs-lookup";
import { kalenderTermineAusIndex, type KalenderEingabe } from "@/lib/kalender-eintrag";
import { baueStationen } from "@/lib/beratungs-spalte";
import LinkLaedt from "@/app/components/LinkLaedt";
import { TYP_LABELS, type EntityChip } from "@/lib/entities";
import { buildPdfHref } from "@/lib/pdf-nav";
import { titelDarstellung } from "@/lib/vorlage-detail";
import { pdfFilename } from "@/lib/pdf-filename";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import Summary from "@/app/components/Summary";
import DokumentLeiste, { Caret, useDokumentLeiste } from "@/app/components/DokumentLeiste";
import { ProtokollBeleg, anlagenVon, fmtDate } from "@/app/components/VorlageExtra";
import BeratungsSpalte from "@/app/components/BeratungsSpalte";
import { badgeText, type BeschlussDetail } from "@/lib/beschluss-status";
import Snippet from "@/app/components/Snippet";
import { type Session } from "@/app/components/AppChrome";
import { anzeigeArt, farbKlasse } from "@/lib/vorlagenart";

// Weiter von hier exportiert: explorer-client importiert beide aus der Karte.
export { Caret, fmtDate };


// Treffer im Betreff hervorheben (entspricht <mark> im alten Explorer).
// split() mit Capturing-Group legt die Treffer auf die ungeraden Indizes.
export function highlight(text: string, q: string) {
  const t = q.trim();
  if (!t) return text;
  let re: RegExp;
  try {
    re = new RegExp("(" + t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + ")", "ig");
  } catch {
    return text;
  }
  return text.split(re).map((p, i) =>
    i % 2 === 1 ? <mark key={i}>{p}</mark> : <span key={i}>{p}</span>
  );
}

export default function VorlageCard({
  d,
  q,
  col,
  stadtLabel,
  lookup,
  sitzungsLookup,
  sitzungenIndex,
  kalenderTermine,
  heuteIso,
  onOpenGremium,
  hit,
  chips,
  summarySegments,
  session,
  beschluss,
  alsSeitentitel = false,
}: {
  d: Vorlage;
  q: string;
  col: string;
  stadtLabel: string;
  lookup: GremiumLookup;
  // Beratungstermin -> Sitzung im Ratsmonitor (lib/sitzungs-lookup). undefined,
  // wenn der Sitzungs-Index fehlt -> die Termine bleiben unverlinkter Text, wie
  // vor dem Feature. Gilt genauso fuer jeden einzelnen Termin ohne Treffer.
  sitzungsLookup?: SitzungsLookup;
  // Kalendertermine der anstehenden Beratungen, Schlüssel wie oben
  // (lib/kalender-eintrag). Genau eins von beiden: die Detailseite reicht die
  // fertigen Termine vom Server durch (`kalenderTermine`), der Explorer den
  // Index über seine ohnehin geladenen Sitzungen (`sitzungenIndex`); die Karte
  // fragt daraus nur ihre eigenen Stationen ab.
  kalenderTermine?: Record<string, KalenderEingabe>;
  sitzungenIndex?: SitzungenIndex;
  // „Heute" in Berliner Zeit (Explorer und Detailseite ziehen es nach dem
  // Mount aus der Browser-Uhr nach): trennt erledigte Stationen vom nächsten Termin.
  heuteIso: string;
  onOpenGremium: (g: Gremium, datum?: string | null) => void;
  // Im Volltextmodus: der beste FTS-Treffer dieser Vorlage (Snippet aus dem PDF-
  // Volltext). undefined im Metadaten-Modus -> Verhalten wie bisher.
  hit?: Hit;
  // Themen-Chips des Haupt-PDFs (max 3, server-seitig abgeleitet). undefined/
  // leer, wenn das Entitaeten-Register fehlt -> Karte ohne Chips, wie bisher.
  chips?: EntityChip[];
  // Serverseitig annotierte Segmente der Kurzzusammenfassung (Namen verlinkt +
  // Fraktions-Zusatz). undefined, wenn der Personen-Index fehlt -> Summary faellt
  // still auf parseBold zurueck.
  summarySegments?: SummarySegment[];
  // Login-Status fuer das Regenerate-UI der Kurzzusammenfassung (s. Summary).
  session: Session | null;
  // Ist diese Karte DIE SEITE (Detailseite /vorlage/<slug>/<sourceId>)? Dann
  // traegt ihr Titel die h1 und verlinkt nicht auf sich selbst. In der
  // Explorer-Trefferliste (Default) ist er eine h3 mit Weg auf die Detailseite.
  // Regel + Warum: lib/vorlage-detail.titelDarstellung.
  alsSeitentitel?: boolean;
  // Der festgestellte Beschluss-Status (data/beschluss-status.json). Im
  // Explorer nur {ergebnis, mehrheit}; die Detailseite reicht zusaetzlich
  // `beleg`/`pdf_url` durch und macht das Urteil damit nachpruefbar.
  // undefined = kein belegtes Ergebnis -> kein Etikett (s. badgeText).
  beschluss?: BeschlussDetail;
}) {
  const leiste = useDokumentLeiste({ id: d.id, slug: d.slug });
  const { openSrc, toggleInline } = leiste;
  const vorlagePdf = d.pdf_view_url;
  const anlagen = useMemo(() => anlagenVon(d.dokumente), [d.dokumente]);
  const termine = useMemo(
    () =>
      kalenderTermine ??
      (sitzungenIndex ? kalenderTermineAusIndex({ index: sitzungenIndex, vorlage: d, heuteIso }) : undefined),
    [kalenderTermine, sitzungenIndex, d, heuteIso],
  );
  const stationen = useMemo(
    () =>
      baueStationen({
        vorlage: { slug: d.slug, stadt: d.stadt, kommune: d.kommune },
        beratungen: d.beratungen,
        heuteIso,
        lookup,
        kalenderTermine: termine,
        zurueckgezogen: beschluss?.ergebnis === "zurueckgezogen",
      }),
    [d.slug, d.stadt, d.kommune, d.beratungen, heuteIso, lookup, termine, beschluss?.ergebnis],
  );
  const mitSpalte = stationen.length > 0 || anlagen.length > 0;
  // Anlagen und Beratungsfolge stehen rechts; hinter dem Leisten-Knopf bleibt
  // nur der Protokoll-Beleg der Detailseite (die Nachprüfbarkeit des Etiketts).
  const extraKnopf = beschluss?.beleg ? "Protokoll-Beleg" : null;
  // Ein Element, zwei Auspraegungen (s. titelDarstellung): h3 mit Link in
  // der Trefferliste, h1 ohne Link auf der Detailseite. Dasselbe `href` traegt
  // der Kurzfassungstext; auf der Detailseite bleibt er damit passiv.
  const titel = titelDarstellung({ id: d.id, alsSeitentitel });
  return (
    <div
      className={`card vorlage-karte${mitSpalte ? "" : " karte-ohne-spalte"}${leiste.pdfOpen ? " karte-pdf-offen" : ""}`}
    >
      <div className="karte-grid">
      <div className={`karte-links${leiste.klassen}`}>
      <div className="card-head" ref={leiste.kopfRef}>
      <div className="meta">
        <span className="city" style={{ color: col }}>{stadtLabel}</span>
        <span className="vnr">{d.vorlagennummer || "–"}</span>
        {d.vorlagenart && (
          // Etikett: der RIS-Name. Farbe: die Anzeige-Art, wie die Gruppe darüber.
          <span className={`art ${farbKlasse(anzeigeArt(d.slug, d.vorlagenart))}`}>{d.vorlagenart}</span>
        )}
        {(() => {
          // Etikett nur bei belegtem Ergebnis. Der Tooltip nennt Station und
          // Herkunft — der Status ist abgeleitet, nicht vom RIS geliefert, und
          // das soll man sehen koennen, ohne dass es die Karte zumuellt.
          const text = badgeText(beschluss);
          if (!text) return null;
          const station = [beschluss?.gremium, fmtDate(beschluss?.sitzungsdatum ?? null)]
            .filter(Boolean)
            .join(", ");
          const herkunft =
            beschluss?.stufe === "beratungsfolge"
              ? "laut Ergebnis-Vermerk des Ratsinformationssystems"
              : "automatisch aus dem Sitzungsprotokoll gelesen";
          return (
            <span
              className={`bstatus-badge bst-${beschluss?.ergebnis}`}
              title={[station, herkunft].filter(Boolean).join(" — ")}
            >
              {text}
            </span>
          );
        })()}
        <span className="date">{fmtDate(d.freigabedatum)}</span>
      </div>
      {(() => {
        const { ebene, href } = titel;
        const Titel = ebene;
        const text = highlight(d.betreff || "(ohne Betreff)", q);
        return (
          <Titel>
            {href ? (
              // prefetch={false}: Der Explorer zeigt bis zu 400 Karten
              // gleichzeitig, und Next prefetcht Links beim Eintritt ins
              // Sichtfeld — das waeren hunderte RSC-Anfragen fuer Seiten, von
              // denen fast keine geoeffnet wird.
              <Link
                className="card-titel-link"
                href={href}
                prefetch={false}
                onClick={() => addBreadcrumb("action", "vorlage-titel", { id: d.id })}
              >
                {text}
                <LinkLaedt />
              </Link>
            ) : (
              text
            )}
          </Titel>
        );
      })()}
      {d.dienststelle && <div className="dst">{d.dienststelle}</div>}
      {/* Themen-Chips: erkannte Entitaeten des Haupt-PDFs, Klick fuehrt zur
          Themen-Detailseite (alle Dokumente zum Thema, kommunenuebergreifend). */}
      {chips && chips.length > 0 && (
        <div className="entity-chips">
          {chips.map((c) => (
            <Link
              key={c.id}
              href={`/themen/${c.id}`}
              className={`entity-chip etyp-${c.typ}`}
              title={`Thema (${TYP_LABELS[c.typ]}): alle Dokumente ansehen`}
              onClick={() =>
                addBreadcrumb("action", "entity-chip", { id: c.id, name: c.name })
              }
            >
              {c.name}
            </Link>
          ))}
        </div>
      )}
      {/* Kurz-Zusammenfassung, sofern fuer die Vorlage schon eine generiert
          wurde; sonst zeigt Summary nichts (kein Blindtext mehr). */}
      <Summary
        d={d}
        session={session}
        segments={summarySegments}
        ziel={titel.href ? { href: titel.href, neuerTab: false } : null}
      />
      {hit && (
        // Volltext-Treffer: zusätzlich zur Zusammenfassung die Fundstelle aus dem
        // PDF-Volltext (sicher gerendert, Treffer als <mark>). Bei Anlagen-Treffern
        // zeigt das Label die Quelle. Deep-Link auf den PDF-Viewer des GETROFFENEN
        // Dokuments (Vorlage oder Anlage), springt dank &q= direkt zur Fundstelle.
        (() => {
          const ftPdf = hit.pdf_view_url || d.pdf_view_url;
          const ftHref = ftPdf ? buildPdfHref(ftPdf, q, { newTab: true }) : null;
          return (
            <div className="ft-snippet">
              {hit.label && hit.rolle === "anlage" && (
                <span className="ft-source">Fundstelle in Anlage: {hit.label}</span>
              )}
              <p className="ft-text">
                …<Snippet text={hit.snip} />…
              </p>
              {ftPdf && (
                <span className="ft-jump-row">
                  <button
                    type="button"
                    className="ft-jump"
                    aria-expanded={openSrc === ftPdf}
                    onClick={() => toggleInline(ftPdf)}
                  >
                    <Caret open={openSrc === ftPdf} /> zur Fundstelle im PDF
                  </button>
                  {ftHref && (
                    <a
                      className="ft-jump"
                      href={ftHref}
                      target="_blank"
                      rel="noopener"
                      title="Öffnet die große PDF-Ansicht mit Suche und Download in einem neuen Tab"
                    >
                      PDF in neuem Tab öffnen <ExternalLink className="ic" aria-hidden="true" />
                    </a>
                  )}
                </span>
              )}
            </div>
          );
        })()
      )}
      </div>
      <DokumentLeiste
        leiste={leiste}
        pdfUrl={vorlagePdf}
        pdfLabel="Vorlage (PDF)"
        q={q}
        titel={d.betreff || "(ohne Betreff)"}
        nummer={d.vorlagennummer}
        kurztext={d.kurzzusammenfassung?.trim() || ""}
        summarySegments={summarySegments}
        detailUrl={d.detail_url}
        extraLabel={extraKnopf}
        extraInhalt={<ProtokollBeleg beschluss={beschluss} />}
        // Dateiname aus den Metadaten der Karte — der Inline-Viewer kennt sie
        // ohnehin, der Server-Lookup der /pdf-Seite entfaellt hier.
        downloadFilename={(src) =>
          pdfFilename({
            stadt: d.stadt,
            vorlagennummer: d.vorlagennummer,
            betreff: d.betreff,
            rolle: src === vorlagePdf ? "vorlage" : null,
            label: d.dokumente?.find((doc) => doc.url === src)?.label,
            fallback: src,
          })
        }
      />
      </div>
      {mitSpalte && (
        <BeratungsSpalte
          id={d.id}
          slug={d.slug}
          stationen={stationen}
          anlagen={anlagen}
          sitzungsLookup={sitzungsLookup}
          onOpenGremium={onOpenGremium}
          kalenderQuelle={alsSeitentitel ? "vorlage" : "explorer"}
          aboWeg={alsSeitentitel ? "vorlage" : "explorer"}
        />
      )}
      </div>
    </div>
  );
}
