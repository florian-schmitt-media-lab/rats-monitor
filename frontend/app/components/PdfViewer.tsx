"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { ExternalLink } from "lucide-react";
// Polyfills fuer pdfjs-dist >= 6 im MAIN-Thread installieren, bevor pdf.js
// (dynamisch im Effekt) geladen wird — sonst wirft iOS < 26 Safari
// `getOrInsertComputed is not a function`. Der Worker wird separat gepatcht
// (siehe workerSrc unten -> lib/pdf-worker.ts).
import "@/lib/pdf-polyfills";
import { findEntityHighlights, highlightRect, type TextItem } from "@/lib/pdf-highlight";
import { markierungsRechtecke, type SeitenMarkierung } from "@/lib/pdf-annotate";
import { messeText } from "@/lib/pdf-text-measure";
import { collectMatches, pagesWithMatches, splitQuery, stepMatch, selectEffectiveTerms } from "@/lib/pdf-find";
import { pagesToRender } from "@/lib/pdf-lazy";
import { registerTextLayer, tagSoftLineBreaks } from "@/lib/pdf-text-selection";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldePdfSuche } from "@/lib/analytics/oberflaeche-meldung";
import { ankerWoerter, besterTreffer } from "@/lib/fundstelle-sprung";
import { reportError } from "@/lib/error-reporting/reporter";
import { beendeMessung, meldeLadezeit, seitDokumentStart } from "@/lib/analytics/ladezeit";
import { pdfEtappen, type PdfMarken } from "@/lib/analytics/ladezeit-regeln";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { TYP_LABELS, type EntityTyp } from "@/lib/entities";
import Popover from "@/app/components/Popover";
import PdfFindbar from "@/app/components/PdfFindbar";
import PdfDownloadButton from "@/app/components/PdfDownloadButton";
import PdfScanHinweis from "@/app/components/PdfScanHinweis";
import { fetchHighlightTerms } from "@/lib/highlight-terms";

// Eine im angezeigten Dokument erkannte Entitaet (aus entities-bydoc.json,
// server-seitig in app/pdf/page.tsx angereichert um n_docs aus dem Index).
// Ihre mentions + name werden im Textlayer markiert; Klick oeffnet das Popover.
export type PdfEntity = {
  id: string;
  typ: EntityTyp;
  name: string;
  mentions: string[];
  person_id: string | null;
  n_docs: number | null;
};

// Wieviele Seiten vor/hinter der sichtbaren gerendert werden. Der Plan nennt
// "rootMargin: 1200px" — als Seitenzahl ausgedrueckt ist das bei A4-Breite
// ungefaehr eine Seite in jede Richtung; wir nehmen 2, damit zuegiges Scrollen
// nicht auf leere Rahmen laeuft.
const RENDER_MARGIN_SEITEN = 2;
// Entprellung der Findbar-Eingabe: unter ~150ms flackert das Neuzeichnen der
// Highlight-Ebene bei jedem Tastendruck.
const FIND_DEBOUNCE_MS = 150;

// Eine Seite des Dokuments. Phase 1 legt Wrap + Viewport an (Scrollhoehe stimmt
// sofort), Phase 2 fuellt Canvas/TextLayer nach, sobald die Seite in die Naehe
// des Viewports kommt.
type PageSlot = {
  nummer: number; // 1-basiert
  wrap: HTMLDivElement;
  viewport: import("pdfjs-dist").PageViewport;
  scale: number;
  page: import("pdfjs-dist/types/src/display/api").PDFPageProxy;
  gerendert: boolean;
  laeuft: boolean;
  /** Volle Text-Items mit Geometrie (transform/width/Schrift) — fuer die Rechtecke. */
  items: Array<{ str: string; transform: number[]; width: number; fontFamily: string }>;
  hlLayer: HTMLDivElement | null;
  entLayer: HTMLDivElement | null;
};

// pdf.js-Worker als GEBUNDELTER Modul-Worker (Turbopack erkennt das
// `new Worker(new URL(...))`-Muster und bundelt das Shim inkl. Polyfill-Import).
// Wir uebergeben ihn pdf.js per `workerPort` statt per `workerSrc`, denn
// `new URL(".ts", import.meta.url)` allein kopiert die Datei nur unbundled
// (bare imports -> im Worker nicht aufloesbar). Lazy + Singleton, weil `new
// Worker` nur im Browser existiert (nicht bei SSR der Client-Component) und ein
// Worker fuer alle PDF-Aufrufe wiederverwendet wird.
//
// WICHTIG: Wir kapseln den rohen Worker EINMALIG in einen `PDFWorker` und geben
// diesen jedem `getDocument({ worker })` explizit mit — statt pdf.js den Worker
// pro Ladevorgang per `GlobalWorkerOptions.workerPort` selbst greifen zu lassen.
// Grund: Bekommt getDocument keinen expliziten Worker, setzt pdf.js
// `loadingTask._worker` auf den geteilten Worker, und `loadingTask.destroy()`
// reisst dann den GETEILTEN Worker mit ab (setzt kurz `_pendingDestroy`, ruft
// `worker.destroy()`). Beim schnellen PDF-Wechsel startet React den neuen Effekt
// synchron waehrend das alte `destroy()` noch laeuft -> der neue getDocument
// trifft auf `_pendingDestroy` und wirft „PDFWorker.create - the worker is being
// destroyed". Ebenso killt das Schliessen eines PDFs sonst den Worker eines
// zweiten, gleichzeitig offenen Viewers. Mit explizitem `worker` bleibt
// `_worker` am Task null -> `destroy()` raeumt nur DIESES Dokument ab, der
// geteilte Worker lebt weiter.
let pdfWorker: Worker | null = null;
let sharedPdfWorker: import("pdfjs-dist").PDFWorker | null = null;
function getPdfWorker(pdfjs: typeof import("pdfjs-dist")): import("pdfjs-dist").PDFWorker {
  pdfWorker ??= new Worker(
    new URL("../../lib/pdf-worker.ts", import.meta.url),
    { type: "module" }
  );
  // `.create()` statt `new PDFWorker(...)`: nutzt den korrekten
  // `PDFWorkerParameters`-Typ (`port?: Worker`); der inferierte Konstruktor-Typ
  // engt `port` faelschlich auf `null` ein.
  sharedPdfWorker ??= pdfjs.PDFWorker.create({ port: pdfWorker });
  return sharedPdfWorker;
}

// Inline-PDF-Viewer mit dynamischem Highlight. `src` ist eine bereits gepruefte,
// vertrauenswuerdige URL (siehe lib/pdf-src.ts). `terms` sind die aktuell zu
// markierenden Begriffe (z.B. der Suchbegriff aus dem Explorer) — je nach Kontext
// andere Begriffe, ohne dass die PDF-Bytes angefasst werden.
export default function PdfViewer({
  src,
  terms,
  entities,
  focusEntityId,
  stelle,
  maxWidth = 1000,
  toolbarLinks,
  showFindbar = false,
  downloadFilename,
  textUrl,
}: {
  src: string;
  terms: string[];
  // Entitaeten dieses Dokuments (Themen-Feature). Optional: ohne/leer rendert
  // der Viewer wie bisher nur die Suchbegriff-Highlights.
  entities?: PdfEntity[];
  // Von /themen/<id> verlinkt: zu welchem Thema initial gescrollt werden soll
  // (nur wenn kein Suchbegriff-Treffer vorgeht).
  focusEntityId?: string;
  // Snippet der angeklickten Fundstelle (Personendossier). Damit springt der
  // erste Sprung auf DIE Stelle statt auf die erste Namensnennung.
  stelle?: string;
  maxWidth?: number;
  // Server-gerenderte Links der Toolbar ("← Explorer", "Original-PDF"). Kommen
  // als ReactNode herein, damit die sticky Leiste EIN Element bleibt und die
  // Findbar-Zustaende trotzdem hier im Client liegen koennen.
  toolbarLinks?: ReactNode;
  // Findbar nur in der Grossansicht (/pdf), nicht im Inline-Viewer der Karte.
  showFindbar?: boolean;
  // Sprechender Dateiname; gesetzt => Download-Button erscheint.
  downloadFilename?: string;
  // Public-read Text-Sidecar (OCR-Fassung) — Notloesung fuer gescannte PDFs.
  textUrl?: string;
}) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  const [activeEntity, setActiveEntity] = useState<PdfEntity | null>(null);
  const findInputRef = useRef<HTMLInputElement>(null);

  // Array-Prop stabilisieren, damit der Effekt nicht bei jedem Render neu laeuft.
  const termsKey = terms.filter((t) => t.trim()).join("\n");
  const entitiesKey = JSON.stringify(entities ?? []);
  const stableEntities = useMemo<PdfEntity[]>(
    () => (entitiesKey === "[]" ? [] : (JSON.parse(entitiesKey) as PdfEntity[])),
    [entitiesKey]
  );
  // Der Begriff, mit dem der Nutzer aus dem Explorer kam — Ausgangswert der
  // Findbar und Ziel des Zuruecksetzen-Knopfes.
  const ursprungsbegriff = useMemo(() => terms.filter((t) => t.trim())[0] ?? "", [termsKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // === Zustand, der NICHT am PDF-Rendering haengt =========================
  // Schreibvarianten von /terms (asynchron nachgereicht, s. Effekt unten).
  const [variantenTerms, setVariantenTerms] = useState<string[] | null>(null);
  // Findbar-Eingabe + entprellte Fassung.
  const [findEingabe, setFindEingabe] = useState(ursprungsbegriff);
  const [findAktiv, setFindAktiv] = useState(ursprungsbegriff);
  // Text-Items aller Seiten — unabhaengig vom Canvas-Rendering, damit die
  // Findbar ab Sekunde eins die vollstaendige Trefferliste ueber ALLE Seiten
  // hat (auch ueber noch nicht gerenderte).
  const [pagesText, setPagesText] = useState<TextItem[][]>([]);
  const [aktiverTreffer, setAktiverTreffer] = useState(0);

  const slotsRef = useRef<PageSlot[]>([]);
  const observerRef = useRef<IntersectionObserver | null>(null);
  // Auf welchen Treffer soll gesprungen werden, sobald seine Seite gerendert
  // ist? (Sprung auf eine noch nicht gerenderte Seite, Plan B4.4.)
  const wartendeSprungSeiteRef = useRef<number | null>(null);
  const ersterSprungGemachtRef = useRef(false);

  // === Terme, die tatsaechlich markiert werden ============================
  // Ohne Findbar: die (verifizierten) Varianten aus /terms. Mit Findbar: was
  // der Nutzer tippt, in Einzelwoerter zerlegt (konsistent zur Hauptsuche, die
  // mit AND arbeitet).
  const basisTerms = useMemo(() => {
    if (showFindbar) return splitQuery(findAktiv);
    return variantenTerms ?? terms.filter((t) => t.trim());
  }, [showFindbar, findAktiv, variantenTerms, termsKey]); // eslint-disable-line react-hooks/exhaustive-deps

  // Verifikations-Regel (Plan B3.3): nur Varianten markieren, die auf mindestens
  // einer Seite wirklich treffen — Unsinns-Varianten fallen so von selbst raus.
  // Nur fuer die /terms-Varianten sinnvoll; die Findbar-Eingabe ist die des
  // Nutzers und wird nicht wegverifiziert (sonst verschwaende "Keine Treffer").
  const aktiveTerms = useMemo(() => {
    if (showFindbar || !pagesText.length || !basisTerms.length) return basisTerms;
    const wirksam = selectEffectiveTerms(pagesText, basisTerms);
    return wirksam.length ? wirksam : basisTerms;
  }, [showFindbar, pagesText, basisTerms]);

  const matches = useMemo(
    () => (pagesText.length ? collectMatches(pagesText, aktiveTerms) : []),
    [pagesText, aktiveTerms]
  );
  const trefferSeiten = useMemo(() => pagesWithMatches(matches), [matches]);
  const matchesRef = useRef(matches);
  matchesRef.current = matches;
  const aktiverTrefferRef = useRef(aktiverTreffer);
  aktiverTrefferRef.current = aktiverTreffer;

  // Gesamtlaenge des Textlayers — Grundlage der Scan-Erkennung (Plan B6).
  const textZeichen = useMemo(
    () => pagesText.reduce((n, seite) => n + seite.reduce((m, it) => m + it.str.length, 0), 0),
    [pagesText]
  );

  // === /terms: Schreibvarianten nachladen ================================
  // Bewusst NACH dem Mount und ohne den Render zu blockieren: der erste
  // Durchgang markiert bereits [q], die Varianten kommen nach.
  useEffect(() => {
    if (showFindbar) return; // Findbar-Modus nutzt die Nutzereingabe
    const q = terms.filter((t) => t.trim())[0];
    if (!q) return;
    let abgebrochen = false;
    fetchHighlightTerms(q).then((t) => {
      if (!abgebrochen && t.length) setVariantenTerms(t);
    });
    return () => {
      abgebrochen = true;
    };
  }, [termsKey, showFindbar]); // eslint-disable-line react-hooks/exhaustive-deps

  // Im Findbar-Modus dieselben Varianten nutzen, solange der Nutzer den
  // Ausgangsbegriff nicht angetastet hat — sonst waere die Grossansicht
  // schlechter als der Inline-Viewer.
  useEffect(() => {
    if (!showFindbar || !ursprungsbegriff) return;
    let abgebrochen = false;
    fetchHighlightTerms(ursprungsbegriff).then((t) => {
      if (!abgebrochen && t.length) setVariantenTerms(t);
    });
    return () => {
      abgebrochen = true;
    };
  }, [ursprungsbegriff, showFindbar]);

  // === Findbar-Entprellung ===============================================
  useEffect(() => {
    if (!showFindbar) return;
    const id = window.setTimeout(() => setFindAktiv(findEingabe), FIND_DEBOUNCE_MS);
    return () => window.clearTimeout(id);
  }, [findEingabe, showFindbar]);

  // Neue Trefferliste -> zurueck auf den ersten Treffer.
  useEffect(() => {
    setAktiverTreffer(0);
  }, [aktiveTerms]);

  // === Geometrie-Helfer ==================================================
  const zeichneHighlights = useCallback(
    (slot: PageSlot, pdfjs: typeof import("pdfjs-dist")) => {
      if (!slot.gerendert) return;
      slot.hlLayer?.remove();
      slot.hlLayer = null;
      const eigene = matchesRef.current
        .map((m, i) => ({ m, i }))
        .filter(({ m }) => m.pageIndex === slot.nummer - 1);
      if (!eigene.length) return;

      const overlay = document.createElement("div");
      overlay.className = "pdfhl-layer";
      for (const { m, i } of eigene) {
        const item = slot.items[m.itemIndex];
        if (!item) continue;
        const tx = pdfjs.Util.transform(slot.viewport.transform, item.transform);
        const r = highlightRect(tx, item.width * slot.scale, item.str, m, (t) =>
          messeText(t, item.fontFamily)
        );
        const mark = document.createElement("div");
        mark.className = i === aktiverTrefferRef.current ? "pdfhl pdfhl-active" : "pdfhl";
        mark.dataset.treffer = String(i);
        mark.style.left = `${r.left}px`;
        mark.style.top = `${r.top}px`;
        mark.style.width = `${r.width}px`;
        mark.style.height = `${r.height}px`;
        overlay.appendChild(mark);
      }
      slot.wrap.appendChild(overlay);
      slot.hlLayer = overlay;
    },
    []
  );

  // Wartender Sprung (s. springeZu): steht der Treffer jetzt auf seiner Seite,
  // dorthin scrollen. Zwei Ausloeser, weil zwei Dinge fehlen koennen: die
  // gerenderte Seite (Render-Callback) ODER nur ihre Treffer-Ebene. Letzteres
  // ist der Normalfall beim ersten Sprung: die Seiten rund um den Anfang sind
  // schon gerendert, ihre Markierungen zeichnet der Highlight-Effekt aber erst
  // asynchron nach. Ohne den zweiten Ausloeser blieb die Seite auf der Mitte
  // der Zielseite stehen, das Zitat oft ausserhalb des Bildes.
  const loeseWartendenSprung = useCallback(() => {
    const nummer = wartendeSprungSeiteRef.current;
    if (nummer == null) return;
    const mark = slotsRef.current[nummer - 1]?.hlLayer?.querySelector<HTMLElement>(
      `[data-treffer="${aktiverTrefferRef.current}"]`
    );
    if (!mark) return;
    wartendeSprungSeiteRef.current = null;
    mark.scrollIntoView({ block: "center" });
  }, []);

  // === Der eine grosse Lade-Effekt (Phase 1 + Textextraktion) ============
  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    let cancelled = false;
    let ersteSeiteGemeldet = false;
    // Teilzeiten bis zur ersten Seite (pdfEtappen), fuer `pdf_erste_seite`.
    const marken: PdfMarken = {
      start: performance.now(), pdfjs: NaN, dokument: NaN, seiten: NaN, gerendert: NaN,
    };
    let fortschritt: { loaded: number; total: number } | null = null;
    let workerNeu = false;
    let destroy: (() => void) | undefined;
    const textLayerCleanups: Array<() => void> = [];

    container.replaceChildren();
    slotsRef.current = [];
    observerRef.current?.disconnect();
    setStatus("loading");
    setPagesText([]);
    ersterSprungGemachtRef.current = false;

    (async () => {
      try {
        const pdfjs = await import("pdfjs-dist");
        if (cancelled) return;
        marken.pdfjs = performance.now();
        workerNeu = sharedPdfWorker == null;
        const worker = getPdfWorker(pdfjs);

        addBreadcrumb("action", "pdf-open", {
          src,
          terms: termsKey ? termsKey.split("\n") : [],
          entities: stableEntities.length,
        });

        const loadingTask = pdfjs.getDocument({ url: src, worker });
        loadingTask.onProgress = ({ loaded, total }: { loaded: number; total: number }) => {
          fortschritt = { loaded, total };
        };
        destroy = () => {
          loadingTask
            .destroy()
            .catch((err) => reportError(err, { context: "PdfViewer:destroy", src }));
        };
        const pdf = await loadingTask.promise;
        if (cancelled) return;
        marken.dokument = performance.now();

        const cssWidth = Math.min(container.clientWidth || 800, maxWidth);
        const dpr = window.devicePixelRatio || 1;
        const entityById = new Map(stableEntities.map((e) => [e.id, e]));

        // ---- Phase 1: Platzhalter mit korrekter Hoehe ------------------
        // Damit stimmt die Scrollhoehe von Anfang an und ein scrollIntoView
        // auf eine noch nicht gerenderte Seite landet an der richtigen Stelle.
        for (let n = 1; n <= pdf.numPages; n++) {
          const page = await pdf.getPage(n);
          if (cancelled) return;
          const scale = cssWidth / page.getViewport({ scale: 1 }).width;
          const viewport = page.getViewport({ scale });
          const wrap = document.createElement("div");
          wrap.className = "pdfpage pdfpage-leer";
          wrap.style.width = `${viewport.width}px`;
          wrap.style.height = `${viewport.height}px`;
          wrap.dataset.seite = String(n);
          container.appendChild(wrap);
          slotsRef.current.push({
            nummer: n,
            wrap,
            viewport,
            scale,
            page,
            gerendert: false,
            laeuft: false,
            items: [],
            hlLayer: null,
            entLayer: null,
          });
        }
        if (cancelled) return;
        marken.seiten = performance.now();
        setStatus("ready");

        // ---- Phase 2: rendern, sobald eine Seite in die Naehe kommt ----
        const zeichneEntities = (slot: PageSlot, pj: typeof import("pdfjs-dist")) => {
          if (!stableEntities.length || !slot.items.length) return;
          slot.entLayer?.remove();
          slot.entLayer = null;
          const hits = findEntityHighlights(
            slot.items.map((it) => ({ str: it.str })),
            stableEntities.map((e) => ({ entityId: e.id, terms: [e.name, ...e.mentions] }))
          );
          if (!hits.length) return;
          const overlay = document.createElement("div");
          overlay.className = "pdfhl-layer";
          for (const h of hits) {
            const ent = entityById.get(h.entityId);
            const item = slot.items[h.itemIndex];
            if (!ent || !item) continue;
            const tx = pj.Util.transform(slot.viewport.transform, item.transform);
            const r = highlightRect(tx, item.width * slot.scale, item.str, h, (t) =>
              messeText(t, item.fontFamily)
            );
            const mark = document.createElement("button");
            mark.type = "button";
            mark.className = "pdfhl pdfhl-entity";
            mark.setAttribute("aria-label", `Thema anzeigen: ${ent.name}`);
            mark.title = `Thema: ${ent.name}`;
            mark.style.left = `${r.left}px`;
            mark.style.top = `${r.top}px`;
            mark.style.width = `${r.width}px`;
            mark.style.height = `${r.height}px`;
            mark.addEventListener("click", () => {
              addBreadcrumb("action", "entity-popover", { id: ent.id, name: ent.name, src });
              setActiveEntity(ent);
            });
            overlay.appendChild(mark);
          }
          slot.wrap.appendChild(overlay);
          slot.entLayer = overlay;
          // Ein Suchbegriff-Treffer geht vor (wie bisher `firstHighlight ??
          // firstEntityFocus`): liegt ein Begriff an, springt der eigene
          // Treffer-Effekt, und das Thema bleibt nur markiert.
          if (focusEntityId && !termsKey && !ersterSprungGemachtRef.current) {
            const treffer = hits.findIndex((h) => h.entityId === focusEntityId);
            if (treffer >= 0) {
              ersterSprungGemachtRef.current = true;
              overlay.children[treffer]?.scrollIntoView({ block: "center" });
            }
          }
        };

        const rendere = async (slot: PageSlot) => {
          if (slot.gerendert || slot.laeuft || cancelled) return;
          slot.laeuft = true;
          try {
            const canvas = document.createElement("canvas");
            canvas.width = Math.floor(slot.viewport.width * dpr);
            canvas.height = Math.floor(slot.viewport.height * dpr);
            canvas.style.width = `${slot.viewport.width}px`;
            canvas.style.height = `${slot.viewport.height}px`;
            const ctx = canvas.getContext("2d");
            if (!ctx) throw new Error("2d-Canvas-Kontext nicht verfuegbar");
            ctx.scale(dpr, dpr);
            await slot.page.render({ canvasContext: ctx, viewport: slot.viewport, canvas })
              .promise;
            if (cancelled) return;
            slot.wrap.classList.remove("pdfpage-leer");
            slot.wrap.appendChild(canvas);
            if (!ersteSeiteGemeldet) {
              // Ladezeit bis zur ersten sichtbaren Seite (lib/analytics/ladezeit.ts):
              // gestartet beim Aufklappen (DokumentLeiste), auf der PDF-Seite
              // ab dem Seitenaufruf.
              ersteSeiteGemeldet = true;
              marken.gerendert = performance.now();
              const etappen = pdfEtappen(marken, { seiten: pdf.numPages, fortschritt, workerNeu });
              const abStart = seitDokumentStart();
              if (!beendeMessung("pdf_erste_seite", src, etappen) && abStart != null
                  && window.location.pathname.startsWith("/pdf")) {
                meldeLadezeit("pdf_erste_seite", abStart, { ...etappen, weg: "seite" });
              }
            }

            // Text-Layer: unsichtbare, exakt positionierte Spans ueber dem
            // Canvas, damit der Browser den PDF-Text markieren + kopieren kann
            // (Redakteur zitiert direkt). Bild-Scans ohne Textebene liefern
            // hier nichts — dafuer gibt es den Scan-Hinweis (Plan B6).
            const tc = await slot.page.getTextContent();
            if (cancelled) return;
            const textLayerDiv = document.createElement("div");
            textLayerDiv.className = "textLayer";
            textLayerDiv.style.setProperty("--scale-factor", String(slot.scale));
            await new pdfjs.TextLayer({
              textContentSource: tc,
              container: textLayerDiv,
              viewport: slot.viewport,
            }).render();
            if (cancelled) return;
            slot.wrap.appendChild(textLayerDiv);
            textLayerCleanups.push(registerTextLayer(textLayerDiv));
            tagSoftLineBreaks(textLayerDiv);

            slot.gerendert = true;
            zeichneHighlights(slot, pdfjs);
            zeichneEntities(slot, pdfjs);

            // Wartete jemand auf genau diese Seite? (Sprung auf eine noch
            // nicht gerenderte Seite — der Callback ersetzt einen Timeout.)
            loeseWartendenSprung();
          } catch (err) {
            if (!cancelled && !isTransientNetworkError(err)) {
              reportError(err, { context: "PdfViewer:render", src, seite: slot.nummer });
            }
          } finally {
            slot.laeuft = false;
          }
        };

        const observer = new IntersectionObserver(
          (eintraege) => {
            for (const e of eintraege) {
              if (!e.isIntersecting) continue;
              const n = Number((e.target as HTMLElement).dataset.seite);
              const slots = slotsRef.current;
              for (const idx of pagesToRender(n - 1, slots.length, RENDER_MARGIN_SEITEN)) {
                void rendere(slots[idx]);
              }
            }
          },
          { rootMargin: "1200px 0px" }
        );
        observerRef.current = observer;
        for (const slot of slotsRef.current) observer.observe(slot.wrap);

        // ---- Phase 3: Text ALLER Seiten, unabhaengig vom Canvas --------
        // Billig (kein Canvas noetig) und die Voraussetzung dafuer, dass die
        // Findbar sofort ueber das ganze Dokument zaehlt.
        const alleTexte: TextItem[][] = [];
        for (const slot of slotsRef.current) {
          const tc = await slot.page.getTextContent();
          if (cancelled) return;
          slot.items = tc.items
            .filter((it): it is Extract<typeof it, { str: string }> => "str" in it)
            .map((it) => ({
              str: it.str,
              transform: it.transform,
              width: it.width,
              fontFamily: tc.styles[it.fontName]?.fontFamily ?? "sans-serif",
            }));
          alleTexte.push(slot.items.map((it) => ({ str: it.str })));
        }
        if (cancelled) return;
        setPagesText(alleTexte);
        // Entity-Ebenen der bereits gerenderten Seiten nachziehen (sie brauchten
        // die Items, die es zum Renderzeitpunkt evtl. noch nicht gab).
        for (const slot of slotsRef.current) if (slot.gerendert) zeichneEntities(slot, pdfjs);
      } catch (err) {
        if (cancelled) return;
        setStatus("error");
        reportError(err, { context: "PdfViewer", src });
      }
    })();

    return () => {
      cancelled = true;
      observerRef.current?.disconnect();
      destroy?.();
      for (const cleanup of textLayerCleanups) cleanup();
    };
    // Bewusst NICHT von `matches`/`aktiveTerms` abhaengig: eine Termaenderung
    // darf niemals das ganze Dokument neu rendern (mit Findbar waere das
    // unbenutzbar). Die Highlights zieht der eigene Effekt unten nach.
  }, [src, stableEntities, focusEntityId, maxWidth]); // eslint-disable-line react-hooks/exhaustive-deps

  // === Highlight-Ebene, entkoppelt vom Canvas-Rendering ==================
  useEffect(() => {
    let abgebrochen = false;
    (async () => {
      const pdfjs = await import("pdfjs-dist");
      if (abgebrochen) return;
      for (const slot of slotsRef.current) zeichneHighlights(slot, pdfjs);
      loeseWartendenSprung();
    })();
    return () => {
      abgebrochen = true;
    };
  }, [matches, aktiverTreffer, zeichneHighlights, loeseWartendenSprung]);

  // === Sprung auf den aktiven Treffer ====================================
  const springeZu = useCallback((index: number) => {
    const m = matchesRef.current[index];
    if (!m) return;
    const slot = slotsRef.current[m.pageIndex];
    if (!slot) return;
    const mark = slot.hlLayer?.querySelector<HTMLElement>(`[data-treffer="${index}"]`);
    if (mark) {
      mark.scrollIntoView({ block: "center" });
      return;
    }
    // Seite noch nicht gerendert: auf den Platzhalter scrollen (Hoehe stimmt
    // ab Phase 1), der Observer rendert nach und der Render-Callback setzt das
    // Highlight — kein Timeout-Raten.
    wartendeSprungSeiteRef.current = slot.nummer;
    slot.wrap.scrollIntoView({ block: "center" });
  }, []);

  // Ankerwoerter der angeklickten Fundstelle. Der Name selbst faellt raus: er
  // steht an JEDER Kandidatenstelle und unterscheidet deshalb nichts.
  const anker = useMemo(
    () => (stelle ? ankerWoerter(stelle, terms[0] ?? "") : []),
    [stelle, termsKey] // eslint-disable-line react-hooks/exhaustive-deps
  );

  // Erster Sprung: OHNE Snippet der erste Treffer in Dokumentreihenfolge (wie
  // bisher), MIT Snippet die Stelle, in deren Umfeld die meisten Ankerwoerter
  // stehen. Bei einem Protokoll ist der erste Treffer sonst fast immer die
  // Anwesenheitsliste auf Seite 1 — also ausgerechnet das, was das Dossier
  // weggeklappt hat.
  useEffect(() => {
    if (ersterSprungGemachtRef.current || !matches.length) return;
    ersterSprungGemachtRef.current = true;
    const ziel = besterTreffer(matches, pagesText, anker);
    // Den aktiven Treffer mitziehen, sonst zeigt die Findbar „1/12", waehrend
    // die Seite auf Treffer 7 steht — und der naechste Klick auf „weiter"
    // spraenge zurueck auf 2.
    aktiverTrefferRef.current = ziel;
    setAktiverTreffer(ziel);
    springeZu(ziel);
  }, [matches, pagesText, anker, springeZu]);

  // Trefferwechsel an EINER Stelle. Der Ref wird SOFORT nachgezogen, nicht erst
  // beim naechsten Render: zwei Klicks (oder gehaltenes Enter) innerhalb
  // desselben Ticks laesen sonst beide denselben alten Stand und der zweite
  // Schritt ginge verloren — in der Abnahme reproduziert (3× zurueck von 3/12
  // landete auf 2/12 statt 12/12).
  const setzeTreffer = useCallback(
    (index: number) => {
      aktiverTrefferRef.current = index;
      setAktiverTreffer(index);
      springeZu(index);
    },
    [springeZu]
  );

  const schritt = useCallback(
    (dir: 1 | -1) => {
      setzeTreffer(stepMatch(aktiverTrefferRef.current, matchesRef.current.length, dir));
    },
    [setzeTreffer]
  );

  // ⌘F/Strg+F fokussiert die Findbar statt der Browser-Suche. Im PDF-Viewer ist
  // das die bessere Suche: die Browser-Suche findet auf noch nicht gerenderten
  // Seiten ohnehin nichts.
  useEffect(() => {
    if (!showFindbar) return;
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        findInputRef.current?.focus();
        findInputRef.current?.select();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [showFindbar]);

  // Die Suchtreffer in PDF-Koordinaten — Grundlage des Downloads MIT
  // Markierungen. Bewusst eine Funktion und kein Memo: sie wird erst im Moment
  // des Klicks ausgewertet und liest dann den aktuellen Stand aus den Refs,
  // damit die gespeicherte Datei zeigt, was gerade auf dem Schirm steht.
  // `slot.items` traegt die Geometrie ALLER Seiten (Phase 3 laeuft unabhaengig
  // vom Canvas), der Download umfasst also auch nie gerenderte Seiten.
  const sammleMarkierungen = useCallback(
    (): SeitenMarkierung[] =>
      markierungsRechtecke(
        slotsRef.current.map((slot) => slot.items),
        matchesRef.current,
        messeText
      ),
    []
  );

  const zeigeLeiste = Boolean(toolbarLinks || showFindbar || downloadFilename);

  return (
    <div className="pdfviewer">
      {zeigeLeiste && (
        <div className="bar pdfbar">
          {toolbarLinks}
          {showFindbar && (
            <PdfFindbar
              value={findEingabe}
              onChange={(v) => {
                if (v.trim() && v !== findEingabe) {
                  addBreadcrumb("action", "pdf-findbar", { src, laenge: v.length });
                  meldePdfSuche("eingabe", src);
                }
                setFindEingabe(v);
              }}
              matchCount={matches.length}
              activeIndex={aktiverTreffer}
              pages={trefferSeiten}
              ursprungsbegriff={
                ursprungsbegriff && findEingabe !== ursprungsbegriff ? ursprungsbegriff : null
              }
              onStep={(dir) => {
                schritt(dir);
                meldePdfSuche("springen", src);
              }}
              onZuruecksetzen={() => {
                setFindEingabe(ursprungsbegriff);
                meldePdfSuche("zuruecksetzen", src);
              }}
              onSeite={(seite) => {
                meldePdfSuche("seite", src);
                const idx = matchesRef.current.findIndex((m) => m.pageIndex === seite - 1);
                if (idx >= 0) setzeTreffer(idx);
              }}
              inputRef={findInputRef}
            />
          )}
          {downloadFilename && (
            <PdfDownloadButton
              src={src}
              filename={downloadFilename}
              variant={showFindbar ? "text" : "icon"}
            />
          )}
          {/* Zweiter Knopf, nur wenn es wirklich etwas zu markieren gibt: der
              erste bleibt damit der Weg zur unveraenderten Originaldatei. */}
          {downloadFilename && matches.length > 0 && (
            <PdfDownloadButton
              src={src}
              filename={downloadFilename}
              variant={showFindbar ? "text" : "icon"}
              markierungen={sammleMarkierungen}
            />
          )}
        </div>
      )}

      {status === "loading" && <div className="pdf-status">PDF wird geladen …</div>}
      {status === "error" && (
        <div className="pdf-status error">
          PDF konnte nicht geladen werden.{" "}
          <a href={src} target="_blank" rel="noopener">
            Original öffnen <ExternalLink className="ic" aria-hidden="true" />
          </a>
        </div>
      )}

      {/* Ehrlicher Hinweis, wenn ein Begriff aktiv ist, aber nichts markiert
          werden kann — mit Textfassung, falls das Dokument ein Scan ist. */}
      {status === "ready" && pagesText.length > 0 && (
        <PdfScanHinweis
          totalChars={textZeichen}
          matchCount={matches.length}
          term={aktiveTerms[0] ?? ""}
          terms={aktiveTerms}
          textUrl={textUrl}
        />
      )}

      <div ref={containerRef} className="pdf-pages" />

      {/* Themen-Popover (Klick auf ein Entity-Highlight): Name, Typ, Anzahl
          Dokumente -> /themen/<id>; bei Personen zusaetzlich das Profil. */}
      {activeEntity && (
        <Popover
          onClose={() => setActiveEntity(null)}
          ariaLabel={`Thema ${activeEntity.name}`}
          className="popover-narrow popover-entity"
        >
          <div className="popover-head">
            <span className="popover-art">{TYP_LABELS[activeEntity.typ]}</span>
            <h3>{activeEntity.name}</h3>
            {activeEntity.n_docs != null && (
              <div className="popover-sub">
                in <b>{activeEntity.n_docs}</b>{" "}
                {activeEntity.n_docs === 1 ? "Dokument" : "Dokumenten"} erwähnt
              </div>
            )}
          </div>
          <div className="entity-pop-links">
            <Link href={`/themen/${activeEntity.id}`} className="lnk primary">
              Alle Dokumente zum Thema →
            </Link>
            {activeEntity.person_id && (
              <Link href={`/person/${activeEntity.person_id}`} className="lnk">
                Zum Personenprofil →
              </Link>
            )}
          </div>
        </Popover>
      )}
    </div>
  );
}
