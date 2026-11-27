// Nimmt den aktuell sichtbaren Seitenausschnitt (Viewport) als Bild auf.
// Dünner DOM-Adapter um html-to-image — die eigentliche Zeichen-/Geometrie-
// Logik liegt testbar in lib/annotate.ts, deshalb hier bewusst kein Vitest.
//
// Trick fürs Viewport-Cropping: html-to-image rendert einen ganzen Knoten. Wir
// klemmen die Ausgabe auf Viewport-Größe (width/height) und verschieben den
// geklonten Body per transform um die Scroll-Position → es landet genau das im
// Bild, was der Nutzer gerade sieht (nicht das komplette, ggf. riesige Dokument).

import { toCanvas } from "html-to-image";
import { stickyPinOffset } from "./sticky-pin";

// Elemente mit diesem data-Attribut (z.B. die schwebende Aufnahme-Leiste)
// werden aus dem Screenshot herausgefiltert.
export const SCREENSHOT_IGNORE_ATTR = "data-screenshot-ignore";

const MAX_WIDTH = 2000; // finale Bildbreite deckeln (Mail-/Speichergröße)
const CAPTURE_TIMEOUT_MS = 15000; // Notbremse, damit die Aufnahme nie hängen bleibt

export type CaptureResult = { dataUrl: string; width: number; height: number };

export async function captureViewport(): Promise<CaptureResult> {
  const vw = Math.floor(window.innerWidth);
  const vh = Math.floor(window.innerHeight);
  const scrollX = window.scrollX;
  const scrollY = window.scrollY;
  const pixelRatio = Math.min(window.devicePixelRatio || 1, 2);

  const bg =
    getComputedStyle(document.documentElement).backgroundColor ||
    getComputedStyle(document.body).backgroundColor ||
    "#ffffff";

  // WICHTIG: Die Trefferliste kann sehr lang sein (hunderte Karten, ~100.000px).
  // html-to-image klont den KOMPLETTEN Teilbaum des Body — bei der vollen Liste
  // hängt/dauert die Aufnahme ewig. Trick: Karten außerhalb des sichtbaren
  // Viewports vorübergehend auf eine leere Box GLEICHER HÖHE kollabieren (Höhe
  // fixieren, Inhalt im Klon weglassen). So bleibt das Layout — und damit der
  // Viewport-Crop per transform — exakt erhalten, aber der Klon wird schlank.
  const collapsed = collapseOffscreenCards(vh);
  // position:sticky (Sidebar, Kopf aufgeklappter Karten) rendert im Klon falsch:
  // html-to-image kennt keinen Scroll-Container, sticky fällt auf seine
  // Fluss-Position zurück und wird vom translate(-scrollY) aus dem Bild
  // geschoben. Vor der Aufnahme an die aktuelle visuelle Stelle pinnen.
  const unpinned = pinStickyElements(vw, vh);
  try {
    const render = toCanvas(document.body, {
      width: vw,
      height: vh,
      pixelRatio,
      backgroundColor: bg,
      // Keine Webfonts einbetten (App nutzt System-Fonts) → schneller, robuster.
      skipFonts: true,
      // Body-Klon so weit nach oben/links schieben, dass der sichtbare
      // Ausschnitt in den (vw × vh) großen Ausgabe-Rahmen fällt.
      style: {
        transform: `translate(${-scrollX}px, ${-scrollY}px)`,
        transformOrigin: "top left",
        margin: "0",
      },
      filter: (node) => {
        if (!(node instanceof HTMLElement)) return true;
        // Aufnahme-Leiste & explizit markierte Elemente auslassen.
        if (node.hasAttribute(SCREENSHOT_IGNORE_ATTR)) return false;
        // Kinder kollabierter Karten weglassen (O(1), kein Layout) → die Karte
        // bleibt als leere Box gleicher Höhe erhalten.
        const parent = node.parentElement;
        if (parent && parent.hasAttribute(COLLAPSE_ATTR)) return false;
        return true;
      },
    });

    const rendered = await withTimeout(render, CAPTURE_TIMEOUT_MS);
    const scaled = downscale(rendered, MAX_WIDTH);
    const dataUrl = encode(scaled);
    return { dataUrl, width: scaled.width, height: scaled.height };
  } finally {
    unpinned();
    collapsed();
  }
}

// Pinnt alle aktuell sichtbaren position:sticky-Elemente an ihre momentane
// visuelle (angeklebte) Stelle und liefert eine Restore-Funktion. Umgesetzt per
// position:relative + Offset (stuck - flow), NICHT per absolute: relative behält
// die Fluss-Position bei, sodass das Grid-/Geschwister-Layout unberührt bleibt
// (absolute würde die Sidebar aus dem Grid nehmen → der Hauptinhalt rutschte in
// die leergewordene 280px-Spalte und verschwände aus dem Bild). Der Offset ist
// transform-invariant, also im translatierten html-to-image-Klon korrekt.
function pinStickyElements(vw: number, vh: number): () => void {
  const sticky: { el: HTMLElement; stuck: DOMRect }[] = [];
  for (const el of Array.from(document.body.getElementsByTagName("*"))) {
    if (!(el instanceof HTMLElement)) continue;
    if (getComputedStyle(el).position !== "sticky") continue;
    const stuck = el.getBoundingClientRect();
    // Nur sichtbare, den Viewport schneidende Elemente sind fürs Bild relevant.
    if (stuck.width <= 0 || stuck.height <= 0) continue;
    if (stuck.bottom <= 0 || stuck.top >= vh || stuck.right <= 0 || stuck.left >= vw) continue;
    sticky.push({ el, stuck });
  }

  const touched = sticky.map(({ el, stuck }) => {
    const prev = { el, position: el.style.position, top: el.style.top, left: el.style.left };
    // Kurz auf relative/Null stellen → Fluss-Position messen, dann per Offset an
    // die angeklebte Position schieben. relative reserviert den Fluss-Platz.
    el.style.position = "relative";
    el.style.top = "0px";
    el.style.left = "0px";
    const flow = el.getBoundingClientRect();
    const off = stickyPinOffset(
      { top: stuck.top, left: stuck.left },
      { top: flow.top, left: flow.left }
    );
    el.style.top = `${off.top}px`;
    el.style.left = `${off.left}px`;
    return prev;
  });

  return () => {
    for (const p of touched) {
      p.el.style.position = p.position;
      p.el.style.top = p.top;
      p.el.style.left = p.left;
    }
  };
}

const COLLAPSE_ATTR = "data-screenshot-collapsed";

// Kollabiert alle Karten außerhalb des Viewports auf eine leere Box gleicher
// Höhe und liefert eine Restore-Funktion. Ein gebündelter Lese-Durchlauf (alle
// getBoundingClientRect zuerst), dann ein gebündelter Schreib-Durchlauf → kein
// Layout-Thrashing. Höhe = aktuelle Höhe → keine sichtbare Verschiebung.
function collapseOffscreenCards(vh: number): () => void {
  const cards = Array.from(document.querySelectorAll<HTMLElement>(".card"));
  const rects = cards.map((el) => el.getBoundingClientRect());
  const touched: { el: HTMLElement; height: string; minHeight: string }[] = [];
  cards.forEach((el, i) => {
    const rect = rects[i];
    if (rect.height > 0 && (rect.bottom < 0 || rect.top > vh)) {
      touched.push({ el, height: el.style.height, minHeight: el.style.minHeight });
      el.setAttribute(COLLAPSE_ATTR, "");
      el.style.height = `${rect.height}px`;
      el.style.minHeight = `${rect.height}px`;
    }
  });
  return () => {
    for (const { el, height, minHeight } of touched) {
      el.removeAttribute(COLLAPSE_ATTR);
      el.style.height = height;
      el.style.minHeight = minHeight;
    }
  };
}

function withTimeout<T>(p: Promise<T>, ms: number): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("screenshot-timeout")), ms);
    p.then(
      (v) => {
        clearTimeout(timer);
        resolve(v);
      },
      (e) => {
        clearTimeout(timer);
        reject(e);
      }
    );
  });
}

// Auf MAX_WIDTH herunterskalieren (nie hochskalieren), damit die annotierte
// Datei nicht unnötig groß in die Mail wandert.
function downscale(canvas: HTMLCanvasElement, maxWidth: number): HTMLCanvasElement {
  if (canvas.width <= maxWidth) return canvas;
  const scale = maxWidth / canvas.width;
  const out = document.createElement("canvas");
  out.width = Math.round(canvas.width * scale);
  out.height = Math.round(canvas.height * scale);
  const ctx = out.getContext("2d");
  if (!ctx) return canvas;
  ctx.imageSmoothingEnabled = true;
  ctx.imageSmoothingQuality = "high";
  ctx.drawImage(canvas, 0, 0, out.width, out.height);
  return out;
}

// WebP bevorzugen (kleiner), JPEG als Fallback für Browser ohne WebP-Encoding.
function encode(canvas: HTMLCanvasElement): string {
  try {
    const webp = canvas.toDataURL("image/webp", 0.85);
    if (webp.startsWith("data:image/webp")) return webp;
  } catch {
    // WebP nicht unterstützt → JPEG
  }
  return canvas.toDataURL("image/jpeg", 0.85);
}
