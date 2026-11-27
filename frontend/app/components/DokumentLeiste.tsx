"use client";

// Die Knopfleiste unter einem Dokument: PDF inline auf-/zuklappen, PDF in
// neuem Tab, Anlagen/Beratungsfolge, RIS-Detailseite — samt klebender Leiste
// und Kompaktzeile, solange das PDF offen ist.
//
// Lag bis 2026-09-24 in VorlageCard und ist herausgelöst, weil die
// Heute-Ansicht dieselbe Leiste bekommt (Explorer, /vorlage/… und Heute teilen
// damit EINE Umsetzung, s. frontend/docs/seiten-und-navigation.md). Zustand und
// Refs liegen im Hook `useDokumentLeiste`, weil der Aufrufer sie mitbenutzt:
// Karte und Kopf brauchen die Refs für die Klebe-Messung, und die Volltext-
// Fundstelle im Kartenkopf öffnet ihr PDF über denselben `toggleInline`.
//
// Aufbau beim Aufrufer (die Leiste muss DIREKTES Kind des Elements mit
// `leiste.klassen` sein: daran haengt das CSS `.is-expanded > .card-leiste`).
// In der Vorlagen-Karte ist das die linke Spalte (`.karte-links`), sonst die
// Karte selbst; der Sprung an den Kartenanfang sucht die Karte (`.card`/`.hit`):
//   <div className={"card" + leiste.klassen}>
//     <div className="card-head" ref={leiste.kopfRef}>…</div>
//     <DokumentLeiste leiste={leiste} … />
//   </div>

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ChevronDown, ChevronRight, ExternalLink } from "lucide-react";
import { meldePdfGeoeffnet } from "@/lib/analytics/call-sites";
import { starteMessung, verwirfMessung } from "@/lib/analytics/ladezeit";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { buildPdfHref } from "@/lib/pdf-nav";
import { leisteKlassen, leisteKlebt } from "@/lib/karten-leiste";
import type { SummarySegment } from "@/lib/summary-person-links";
import PdfViewer from "@/app/components/PdfViewer";
import { SummaryKurztext } from "@/app/components/Summary";

// Auf-/Zuklapp-Pfeil der Toggle-Buttons (Vorlage-/Sitzungs-PDF, Anlagen,
// "zur Fundstelle"). Groesse/Strichstaerke kommen aus `.ic`, `.caret` ist nur
// noch der Farb-Hook fuer den Auf-/Zu-Zustand (s. globals.css).
export function Caret({ open }: { open: boolean }) {
  const Icon = open ? ChevronDown : ChevronRight;
  return <Icon className="ic caret" aria-hidden="true" />;
}

export type DokumentLeisteZustand = ReturnType<typeof useDokumentLeiste>;

export function useDokumentLeiste({
  id,
  slug,
  extraOffenInitial = false,
}: {
  /** Dokument-Id, nur für Breadcrumbs. */
  id: string;
  /** Kommunen-Slug für die Nutzungsstatistik (`meldePdfGeoeffnet`). */
  slug: string;
  extraOffenInitial?: boolean;
}) {
  const [extraOffen, setExtraOffen] = useState(extraOffenInitial);
  // Welches PDF ist inline aufgeklappt? Das Hauptdokument oder das getroffene
  // Dokument einer Volltext-Fundstelle (kann eine Anlage sein). null = zu.
  // Beide Toggles teilen sich denselben Inline-Viewer-Slot.
  const [openSrc, setOpenSrc] = useState<string | null>(null);
  const pdfOpen = openSrc !== null;
  const kopfRef = useRef<HTMLDivElement>(null);
  const leisteRef = useRef<HTMLDivElement>(null);
  const linksRef = useRef<HTMLDivElement>(null);
  const kompaktRef = useRef<HTMLDivElement>(null);
  const kompaktPdfRef = useRef<HTMLButtonElement>(null);
  const kurzKnopfRef = useRef<HTMLButtonElement>(null);
  const kurzPanelRef = useRef<HTMLDivElement>(null);
  // Klebt die Knopfleiste gerade unter der Kopfleiste (s. lib/karten-leiste)?
  // Gemessen wird nur, solange die Leiste sticky ist (PDF oder Anlagen/
  // Beratungsfolge offen); die Kompaktzeile (`kompakt`) gibt es nur bei offenem PDF.
  const [klebt, setKlebt] = useState(false);
  const kompakt = pdfOpen && klebt;
  const [kurzOffen, setKurzOffen] = useState(false);
  const kurzSichtbar = kompakt && kurzOffen;

  // Die Karte (s. Aufbau oben). Nicht das Elternelement: die linke Spalte der
  // Vorlagen-Karte hat in schmalen Karten `display:contents` und damit keine
  // Box, an die ein `scrollIntoView` springen könnte.
  const karte = () =>
    leisteRef.current?.closest<HTMLElement>(".card, .hit") ?? leisteRef.current?.parentElement ?? null;

  // Ein PDF inline auf-/zuklappen. Beim Aufklappen (oder Umschalten auf ein
  // anderes Dokument) die Karte oben an den Bildschirmrand scrollen, damit
  // Kopfdaten + Titel sichtbar bleiben und moeglichst viel des Dokuments im
  // Blick ist. Nur beim Oeffnen, nicht beim Zuklappen. Das Ausklappen liegt
  // UNTER der Karte und verschiebt deren Oberkante nicht.
  const toggleInline = (src: string) => {
    const next = openSrc === src ? null : src;
    setOpenSrc(next);
    // Klebe- und Popover-Zustand gehoeren zum offenen PDF: beim naechsten
    // Oeffnen stuende sonst fuer einen Frame die alte Kompaktzeile da (und der
    // Fokus sprang mit), die Kurzfassung ginge ungefragt wieder auf.
    setKlebt(false);
    setKurzOffen(false);
    if (next) meldePdfGeoeffnet(next, "inline", slug);
    // Ladezeit bis zur ersten Seite; das Ende meldet der PdfViewer. Zugeklappt
    // vor der ersten Seite: keine Ladezeit.
    if (next) starteMessung("pdf_erste_seite", next, { weg: "inline" });
    if (openSrc && openSrc !== next) verwirfMessung("pdf_erste_seite", openSrc);
    // Das PDF bekommt den Platz: eine offene Beratungsfolge dockte sonst in die
    // klebende Leiste und belegte dort wieder bis zu 40 % der Hoehe. Wer sie
    // braucht, klappt sie aus der Leiste heraus wieder auf.
    if (next) setExtraOffen(false);
    if (next) karte()?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  // Aus der Kompaktzeile schliessen: dort steckt man tief im PDF. Ohne den
  // Sprung faellt die Karte zusammen und die Scroll-Verankerung setzt einen
  // irgendwo weiter unten in der Liste ab.
  const schliessenAusLeiste = () => {
    if (openSrc) verwirfMessung("pdf_erste_seite", openSrc);
    setOpenSrc(null);
    setKlebt(false);
    setKurzOffen(false);
    addBreadcrumb("action", "pdf-zu-aus-leiste", { id });
    karte()?.scrollIntoView({ block: "start" });
    // Der gedrueckte Knopf verschwindet mit der Kompaktzeile; der Fokus geht
    // auf den PDF-Knopf der wieder sichtbaren Leiste statt auf <body>.
    requestAnimationFrame(() =>
      linksRef.current?.querySelector<HTMLElement>("button, a")?.focus({ preventScroll: true })
    );
  };

  // Klebe-Messung: Kopf-Unterkante gegen Leisten-Oberkante, bei jedem Scroll
  // (einmal je Frame) und bei Groessenaenderung. Nur solange die Leiste sticky
  // ist — im Explorer stehen bis zu 400 Karten, die sonst alle mitlauschten.
  const sticky = pdfOpen || extraOffen;
  useEffect(() => {
    if (!sticky) return;
    let frame = 0;
    const pruefe = () => {
      frame = 0;
      const kopf = kopfRef.current;
      const leiste = leisteRef.current;
      if (!kopf || !leiste) return;
      setKlebt(
        leisteKlebt({
          markeUnten: kopf.getBoundingClientRect().bottom,
          leisteOben: leiste.getBoundingClientRect().top,
        })
      );
    };
    const plane = () => {
      if (!frame) frame = requestAnimationFrame(pruefe);
    };
    plane();
    window.addEventListener("scroll", plane, { passive: true });
    window.addEventListener("resize", plane);
    return () => {
      window.removeEventListener("scroll", plane);
      window.removeEventListener("resize", plane);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [sticky]);

  // Fokus wandert mit: Wer per Tastatur "PDF aufklappen" drückt, steht auf
  // einem Knopf, der beim Kleben unsichtbar wird — ohne das fiele der Fokus
  // auf <body>. Umgekehrt genauso.
  useEffect(() => {
    // Die Kurzfassung gehoert zur Kompaktzeile: loest sich die Leiste (Hoch-
    // scrollen), geht sie zu, statt beim naechsten Kleben ungefragt wieder
    // aufzuspringen.
    if (!kompakt) setKurzOffen(false);
    const aktiv = document.activeElement;
    if (!aktiv) return;
    if (kompakt && linksRef.current?.contains(aktiv)) {
      kompaktPdfRef.current?.focus({ preventScroll: true });
    } else if (!kompakt && kompaktRef.current?.contains(aktiv)) {
      linksRef.current?.querySelector<HTMLElement>("button, a")?.focus({ preventScroll: true });
    }
  }, [kompakt]);

  // Kurzfassungs-Popover der Kompaktzeile: zu bei Klick daneben und Escape.
  useEffect(() => {
    if (!kurzSichtbar) return;
    const draussen = (e: PointerEvent) => {
      const ziel = e.target as Node;
      if (!kurzPanelRef.current?.contains(ziel) && !kurzKnopfRef.current?.contains(ziel)) {
        setKurzOffen(false);
      }
    };
    const taste = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setKurzOffen(false);
      kurzKnopfRef.current?.focus();
    };
    document.addEventListener("pointerdown", draussen);
    document.addEventListener("keydown", taste);
    return () => {
      document.removeEventListener("pointerdown", draussen);
      document.removeEventListener("keydown", taste);
    };
  }, [kurzSichtbar]);

  // Ist die Karte aufgeklappt (PDF oder Anlagen/Beratungsfolge), klebt die
  // Knopfleiste unter der Kopfleiste. Titel und Kurzzusammenfassung scrollen
  // dagegen weg: bis 2026-09-24 klebte der ganze Kopf mit und belegte ueber dem
  // PDF rund ein Drittel der Bildschirmhoehe (mockups/vorlage-pdf-platz-
  // varianten.html, Variante B). Sticky bindet an die Karte -> loest sich,
  // sobald die naechste kommt.
  const klassen = leisteKlassen({ pdfOpen, extraOffen, klebt });

  return {
    id,
    openSrc,
    pdfOpen,
    toggleInline,
    schliessenAusLeiste,
    extraOffen,
    setExtraOffen,
    kompakt,
    kurzOffen,
    setKurzOffen,
    kurzSichtbar,
    klassen,
    kopfRef,
    leisteRef,
    linksRef,
    kompaktRef,
    kompaktPdfRef,
    kurzKnopfRef,
    kurzPanelRef,
  };
}

export default function DokumentLeiste({
  leiste,
  pdfUrl,
  pdfLabel,
  q = "",
  titel,
  nummer,
  kurztext,
  summarySegments,
  detailUrl,
  extraLabel,
  extraInhalt,
  onExtraOeffnen,
  zusatzLinks,
  downloadFilename,
}: {
  leiste: DokumentLeisteZustand;
  /**
   * Das Hauptdokument; ohne PDF gibt es keinen PDF-Knopf in der Leiste (die
   * Sitzungs-Karte oeffnet ihr PDF ueber die Fundstelle im Kopf).
   */
  pdfUrl: string | null;
  /**
   * Was das Hauptdokument ist, „Vorlage (PDF)", „Niederschrift (PDF)" …
   * (lib/karten-leiste.pdfKnopfLabel). Der Knopf selbst heißt „PDF aufklappen"
   * bzw. „PDF zuklappen" (seit 0d50640); das Label benennt nur den
   * Schließen-Knopf der Kompaktzeile für Screenreader.
   */
  pdfLabel: string;
  /** Suchbegriff: Hervorhebung im PDF und im Tab-Link. */
  q?: string;
  titel: string;
  nummer?: string | null;
  kurztext?: string;
  summarySegments?: SummarySegment[];
  detailUrl?: string | null;
  /** Beschriftung des Anlagen-/Beratungsfolge-Knopfs; null = kein Knopf. */
  extraLabel: string | null;
  /** Inhalt des aufgeklappten Anlagen-Blocks (auch Lade-/Fehlerzustand). */
  extraInhalt: ReactNode;
  /** Wird beim Aufklappen des Anlagen-Blocks gerufen (Heute lädt dann nach). */
  onExtraOeffnen?: () => void;
  /** Weitere Links hinter den PDF-Knöpfen (Heute: „Zur Sitzung"). */
  zusatzLinks?: ReactNode;
  downloadFilename: (src: string) => string;
}) {
  const {
    openSrc,
    pdfOpen,
    toggleInline,
    schliessenAusLeiste,
    extraOffen,
    setExtraOffen,
    kurzOffen,
    setKurzOffen,
    kurzSichtbar,
  } = leiste;
  const pdfTerms = useMemo(() => {
    const t = q.trim();
    return t ? [t] : [];
  }, [q]);
  const toggleExtra = () => {
    const neu = !extraOffen;
    setExtraOffen(neu);
    if (neu) onExtraOeffnen?.();
  };
  const extra = extraOffen && extraLabel ? extraInhalt : null;

  return (
    <>
      <div className="card-leiste" ref={leiste.leisteRef}>
        <div className="leiste-zeile">
          <div className="links" ref={leiste.linksRef}>
            {pdfUrl && (
              <>
                <button
                  className="lnk toggle"
                  aria-expanded={openSrc === pdfUrl}
                  onClick={() => toggleInline(pdfUrl)}
                >
                  <Caret open={openSrc === pdfUrl} />{" "}
                  {openSrc === pdfUrl ? "PDF zuklappen" : "PDF aufklappen"}
                </button>
                <a
                  className="lnk"
                  href={buildPdfHref(pdfUrl, q, { newTab: true })}
                  target="_blank"
                  rel="noopener"
                  title="Öffnet die große PDF-Ansicht mit Suche und Download in einem neuen Tab"
                >
                  PDF in neuem Tab öffnen <ExternalLink className="ic" aria-hidden="true" />
                </a>
              </>
            )}
            {zusatzLinks}
            {extraLabel && (
              <button className="lnk toggle" aria-expanded={extraOffen} onClick={toggleExtra}>
                <Caret open={extraOffen} /> {extraLabel}
              </button>
            )}
            {detailUrl && (
              <a className="lnk" href={detailUrl} target="_blank" rel="noopener">
                RIS-Detailseite <ExternalLink className="ic" aria-hidden="true" />
              </a>
            )}
          </div>
          {/* Kompaktzeile: liegt deckungsgleich ueber den Knoepfen und wird nur
              sichtbar, solange die Leiste klebt (s. CSS). Die Leiste aendert
              ihre Hoehe dadurch nie — ein Hoehensprung beim Umschalten brächte
              die Scroll-Verankerung ins Pendeln. Alles hier haengt am OFFENEN
              PDF (`openSrc`): bei einer Volltext-Fundstelle kann das eine
              Anlage sein. */}
          {pdfOpen && openSrc && (
            <div className="leiste-kompakt" ref={leiste.kompaktRef}>
              <button
                type="button"
                className="lnk toggle"
                aria-expanded="true"
                ref={leiste.kompaktPdfRef}
                onClick={schliessenAusLeiste}
                aria-label={`${pdfUrl && openSrc !== pdfUrl ? "Anlage (PDF)" : pdfLabel} schließen`}
              >
                <Caret open /> PDF
              </button>
              {nummer && <span className="vnr">{nummer}</span>}
              <span className="leiste-titel" title={titel}>
                {titel}
              </span>
              {kurztext && (
                <button
                  type="button"
                  className="lnk toggle"
                  aria-expanded={kurzSichtbar}
                  aria-haspopup="dialog"
                  ref={leiste.kurzKnopfRef}
                  onClick={() => {
                    if (!kurzOffen) addBreadcrumb("action", "kurzfassung-aus-leiste", { id: leiste.id });
                    setKurzOffen((o) => !o);
                  }}
                >
                  Kurzfassung <ChevronDown className="ic" aria-hidden="true" />
                </button>
              )}
              {extraLabel && (
                <button className="lnk toggle" aria-expanded={extraOffen} onClick={toggleExtra}>
                  <Caret open={extraOffen} /> {extraLabel}
                </button>
              )}
              <a
                className="lnk"
                href={buildPdfHref(openSrc, q, { newTab: true })}
                target="_blank"
                rel="noopener"
                title="PDF in neuem Tab öffnen (große Ansicht mit Suche und Download)"
                aria-label="PDF in neuem Tab öffnen"
              >
                <ExternalLink className="ic" aria-hidden="true" />
              </a>
            </div>
          )}
          {kurzSichtbar && kurztext && (
            <div
              className="leiste-kurz-panel"
              role="dialog"
              aria-label="Kurzzusammenfassung"
              ref={leiste.kurzPanelRef}
            >
              <SummaryKurztext text={kurztext} segments={summarySegments} />
            </div>
          )}
        </div>
        {/* PDF offen: Anlagen/Beratungsfolge in der klebenden Leiste andocken
            (hoehenbegrenzt mit eigenem Scroll, s. CSS), damit man nicht am
            ganzen PDF vorbeischeiben muss und beides oben sichtbar bleibt. */}
        {pdfOpen && extra && <div className="expand extra-docked">{extra}</div>}
      </div>
      {openSrc && (
        <div className="expand">
          <PdfViewer
            src={openSrc}
            terms={pdfTerms}
            maxWidth={760}
            downloadFilename={downloadFilename(openSrc)}
          />
        </div>
      )}
      {/* PDF zu: Anlagen/Beratungsfolge wie gehabt im normalen Fluss unter dem Kopf. */}
      {!pdfOpen && extra && <div className="expand">{extra}</div>}
    </>
  );
}
