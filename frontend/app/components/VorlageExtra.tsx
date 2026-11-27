"use client";
// analytics: Beschluss-PDF meldet /pdf, Kalender KalenderEintragLink, der Sitzungslink ist Navigation

// Der aufgeklappte Block unter der Knopfleiste: Protokoll-Beleg des
// Beschluss-Status, Anlagen und Beratungsfolge (mit Gremien-Popover,
// Sitzungs- und Kalender-Links). Lag bis 2026-09-24 in VorlageCard; Explorer
// und /vorlage/… füttern ihn aus der Vorlage, die Heute-Ansicht aus
// `GET /api/vorlage-extra` (lib/vorlage-extra.ts).

import Link from "next/link";
import { CalendarDays, ExternalLink } from "lucide-react";
import type { Beratung, Dokument } from "@/lib/explorer-data";
import { type Gremium, type GremiumLookup, matchGremium } from "@/lib/gremien";
import { sortiereBeratungen } from "@/lib/beratungsfolge";
import { stationsErgebnis } from "@/lib/beratungsergebnis";
import {
  sitzungPfadFuerBeratung,
  sitzungsSchluessel,
  type SitzungsLookup,
} from "@/lib/sitzungs-lookup";
import type { KalenderEingabe } from "@/lib/kalender-eintrag";
import type { BeschlussDetail } from "@/lib/beschluss-status";
import { buildPdfHref } from "@/lib/pdf-nav";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import KalenderEintragLink from "@/app/components/KalenderEintragLink";

/** ISO-Datum „2026-09-29" → „29.09.2026"; leer bleibt leer. */
export function fmtDate(d: string | null): string {
  if (!d) return "";
  const [y, m, da] = d.split("-");
  return `${da}.${m}.${y}`;
}

/** Die Anlagen einer Vorlage (das erste Dokument ist die Vorlage selbst). */
export function anlagenVon(dokumente: Dokument[] | undefined): Dokument[] {
  return (dokumente ?? []).filter((x) => x.rolle === "anlage");
}

/**
 * Die Nachpruefbarkeit des Beschluss-Etiketts: das woertliche Zitat aus dem
 * Protokoll, auf dem es beruht, plus der Sprung ins PDF. Nur auf der
 * Detailseite, im Explorer traegt der Eintrag kein `beleg`. Die Vorlagen-Karte
 * zeigt ihn hinter dem Leisten-Knopf „Protokoll-Beleg", Heute im Aufklapper.
 */
export function ProtokollBeleg({ beschluss }: { beschluss?: BeschlussDetail }) {
  if (!beschluss?.beleg) return null;
  return (
    <div className="bstatus-beleg">
      <div className="exhead">Im Protokoll steht</div>
      <blockquote>{beschluss.beleg}</blockquote>
      {beschluss.pdf_url && (
        <a href={buildPdfHref(beschluss.pdf_url, "", { newTab: true })} target="_blank" rel="noopener">
          Protokoll öffnen <ExternalLink className="ic" aria-hidden="true" />
        </a>
      )}
    </div>
  );
}

export default function VorlageExtra({
  slug,
  kommune,
  dokumente,
  beratungen: beratungenRoh,
  lookup,
  sitzungsLookup,
  kalenderTermine,
  onOpenGremium,
  beschluss,
}: {
  slug: string;
  kommune?: string | null;
  dokumente?: Dokument[];
  beratungen?: Beratung[];
  lookup: GremiumLookup;
  sitzungsLookup?: SitzungsLookup;
  kalenderTermine?: Record<string, KalenderEingabe>;
  onOpenGremium: (g: Gremium, datum?: string | null) => void;
  beschluss?: BeschlussDetail;
}) {
  const anlagen = anlagenVon(dokumente);
  const beratungen = sortiereBeratungen(beratungenRoh || []);
  return (
    <>

      <ProtokollBeleg beschluss={beschluss} />
      {anlagen.length > 0 && (
        <div className="anlagen">
          <div className="exhead">Anlagen</div>
          <ol>
            {anlagen.map((a, i) => (
              <li key={i}>
                {a.url ? (
                  <a href={a.url} target="_blank" rel="noopener">
                    {a.label || `Anlage ${i + 1}`} <ExternalLink className="ic" aria-hidden="true" />
                  </a>
                ) : (
                  <span>{a.label || `Anlage ${i + 1}`}</span>
                )}
              </li>
            ))}
          </ol>
        </div>
      )}
      {beratungen.length > 0 && (
        <div className="beratungen">
          <div className="exhead">Beratungsfolge</div>
          <ul>
            {beratungen.map((b, i) => {
              const g = matchGremium(lookup, b.gremium, kommune);
              // Weg zur Tagesordnung dieser Sitzung — null, wenn keine
              // erfasst ist (der haeufigere Fall, s. lib/sitzungs-lookup).
              // Dann bleibt der Termin schlichter Text statt eines Links auf
              // eine Seite ohne Tagesordnung.
              const sPfad = sitzungsLookup
                ? sitzungPfadFuerBeratung(sitzungsLookup, slug, b)
                : null;
              const kalSchluessel = kalenderTermine
                ? sitzungsSchluessel(slug, b.gremium, b.sitzungsdatum)
                : null;
              const kal = kalSchluessel ? kalenderTermine?.[kalSchluessel] : undefined;
              return (
              <li key={i}>
                {g ? (
                  <button
                    type="button"
                    className="bgremium bgremium-link"
                    title="Gremien-Profil anzeigen"
                    // Das Datum DIESER Station wandert mit ins Popover:
                    // nur damit kann es erkennen, dass es fuer eine
                    // Beratung von 2021 die heutige Besetzung zeigt.
                    onClick={() => onOpenGremium(g, b.sitzungsdatum)}
                  >
                    {b.gremium}
                  </button>
                ) : (
                  <span className="bgremium">{b.gremium || "—"}</span>
                )}
                {b.sitzungsdatum &&
                  (sPfad ? (
                    <Link className="bdatum bdatum-link" href={sPfad}
                          prefetch={false}
                          title="Tagesordnung dieser Sitzung im Ratsmonitor"
                          onClick={() =>
                            addBreadcrumb("action", "beratungstermin", { ziel: sPfad })
                          }>
                      {fmtDate(b.sitzungsdatum)}
                      <CalendarDays className="ic" aria-hidden="true" />
                    </Link>
                  ) : (
                    <span className="bdatum">{fmtDate(b.sitzungsdatum)}</span>
                  ))}
                {kal && <KalenderEintragLink eingabe={kal} variant="icon" quelle="vorlage" />}
                {b.status && <span className="bstatus">{b.status}</span>}
                {b.oeffentlich === 0 && <span className="bnoeff">nicht öffentlich</span>}
                {b.beschluss && (() => {
                  // Ergebnis-Vermerk des RIS als eigene Pille, eingefärbt wie
                  // das Etikett im Kartenkopf — sonst stehen zwei Stationen
                  // desselben Gremiums als zweimal „Entscheidung" da.
                  // Freitext außerhalb der Allowlist bleibt schlichter Text.
                  const erg = stationsErgebnis(b.beschluss);
                  return erg ? (
                    <span className={`bergebnis bst-${erg}`}
                          title="Ergebnis laut Ratsinformationssystem">
                      {b.beschluss}
                    </span>
                  ) : (
                    <span className="bbeschluss">{b.beschluss}</span>
                  );
                })()}
              </li>
              );
            })}
          </ul>
        </div>
      )}
        </>
  );
}
