"use client";
// analytics: Zeichenwerkzeug im Feedback-Dialog, das Absenden meldet FeedbackModal (feedback_sent)

// Screenshot-Annotations-Editor: seitenfüllendes Overlay mit einem <canvas>,
// auf dem der Nutzer den aufgenommenen Viewport markieren kann (Kasten, Pfeil,
// Kreis, Freihand, Text) — plus Verschieben/Löschen, Farbwahl und Rückgängig.
// Die reine Zeichen-/Geometrie-Logik liegt getestet in lib/annotate.ts; hier
// nur React-State, Eingabe-Events und der Export. Portiert und an den App-Stil
// (handgeschriebenes CSS, kein Radix/Tailwind) angepasst aus einem früheren
// Projekt.

import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowUpRight,
  Circle,
  Eraser,
  type LucideIcon,
  Move,
  Pencil,
  Square,
  Type,
  Undo2,
} from "lucide-react";
import {
  type Annotation,
  type Point,
  type Tool,
  FONT_SIZE_EXPORT,
  STROKE_WIDTH_EXPORT,
  drawAnnotation,
  hitTest,
  isCommittable,
  moveAnnotation,
} from "@/lib/annotate";
import { aktuellerZoom } from "@/lib/darstellung";

const COLORS = [
  { color: "#CC081D", label: "Rot" },
  { color: "#0066FF", label: "Blau" },
  { color: "#00AA44", label: "Grün" },
  { color: "#F5A623", label: "Orange" },
  { color: "#111111", label: "Schwarz" },
  { color: "#FFFFFF", label: "Weiß" },
];
const COLOR_STORAGE_KEY = "ratsmonitor-annotation-color";

const TOOLS: { id: Tool; label: string; Icon: LucideIcon }[] = [
  { id: "rect", label: "Kasten", Icon: Square },
  { id: "arrow", label: "Pfeil", Icon: ArrowUpRight },
  { id: "circle", label: "Kreis", Icon: Circle },
  { id: "freehand", label: "Freihand", Icon: Pencil },
  { id: "text", label: "Text", Icon: Type },
  { id: "move", label: "Verschieben", Icon: Move },
  { id: "erase", label: "Löschen", Icon: Eraser },
];

interface Props {
  /** Aufgenommener Screenshot als Data-URL. */
  dataUrl: string;
  onCancel: () => void;
  onSave: (annotatedDataUrl: string) => void;
}

export default function AnnotationCanvas({ dataUrl, onCancel, onSave }: Props) {
  const [tool, setTool] = useState<Tool>("rect");
  const [color, setColor] = useState<string>(COLORS[0].color);
  const [annotations, setAnnotations] = useState<Annotation[]>([]);
  const [current, setCurrent] = useState<Annotation | null>(null);
  const [history, setHistory] = useState<Annotation[][]>([]);
  const [dims, setDims] = useState({ width: 0, height: 0 });
  const [loaded, setLoaded] = useState(false);
  const [textPos, setTextPos] = useState<Point | null>(null);
  const [textInput, setTextInput] = useState("");
  const [colorOpen, setColorOpen] = useState(false);

  const canvasRef = useRef<HTMLCanvasElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const imageRef = useRef<HTMLImageElement | null>(null);
  const drawingRef = useRef(false);
  const movingIdRef = useRef<string | null>(null);
  const lastMoveRef = useRef<Point | null>(null);
  const movedThisGestureRef = useRef(false);
  const measureRef = useRef<((t: string) => number) | null>(null);
  // Monoton steigender Zähler für stabile, kollisionsfreie Annotation-IDs.
  // NICHT aus annotations.length ableiten — die schrumpft bei Löschen/Undo und
  // würde dann eine bereits vergebene ID neu vergeben (falsche Form bei move/erase).
  const idCounterRef = useRef(0);
  const nextId = () => `a${++idCounterRef.current}`;

  // Gemerkte Farbe laden.
  useEffect(() => {
    try {
      const saved = localStorage.getItem(COLOR_STORAGE_KEY);
      if (saved && COLORS.some((c) => c.color === saved)) setColor(saved);
    } catch {
      // localStorage nicht verfügbar → Default-Farbe behalten.
    }
  }, []);

  // Bild laden.
  useEffect(() => {
    const img = new Image();
    img.onload = () => {
      imageRef.current = img;
      setDims({ width: img.naturalWidth, height: img.naturalHeight });
      setLoaded(true);
    };
    img.src = dataUrl;
  }, [dataUrl]);

  // Scroll-Lock + Escape (wie GremiumPopover).
  useEffect(() => {
    const scrollY = window.scrollY;
    document.documentElement.style.overflow = "hidden";
    document.body.style.overflow = "hidden";
    document.body.style.position = "fixed";
    // Layout-Pixel, nicht Fensterpixel: sonst springt der Inhalt um den
    // Seiten-Zoom (Textgröße) versetzt, s. Popover.tsx.
    document.body.style.top = `-${scrollY / aktuellerZoom()}px`;
    document.body.style.width = "100%";
    return () => {
      document.documentElement.style.overflow = "";
      document.body.style.overflow = "";
      document.body.style.position = "";
      document.body.style.top = "";
      document.body.style.width = "";
      window.scrollTo(0, scrollY);
    };
  }, []);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        if (textPos) setTextPos(null);
        else onCancel();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onCancel, textPos]);

  // Textbreite in Bild-Koordinaten (für den Hit-Test des Verschieben/Löschen-Tools).
  const measureText = useCallback((text: string): number => {
    if (!measureRef.current) {
      const c = document.createElement("canvas").getContext("2d");
      measureRef.current = (t: string) => {
        if (!c) return t.length * FONT_SIZE_EXPORT * 0.5;
        c.font = `bold ${FONT_SIZE_EXPORT}px sans-serif`;
        return c.measureText(t).width;
      };
    }
    return measureRef.current(text);
  }, []);

  // Anzeige-Maße: Bild in den Container einpassen (nie hochskalieren).
  const displayDims = useCallback(() => {
    const el = containerRef.current;
    if (!el || !dims.width) return { width: 0, height: 0, scale: 1 };
    const availW = el.clientWidth;
    const availH = el.clientHeight;
    const scale = Math.min(availW / dims.width, availH / dims.height, 1);
    return { width: dims.width * scale, height: dims.height * scale, scale };
  }, [dims]);

  const render = useCallback(() => {
    const canvas = canvasRef.current;
    const img = imageRef.current;
    if (!canvas || !img || !loaded) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const { width, height, scale } = displayDims();
    if (!width || !height) return;
    canvas.width = width;
    canvas.height = height;

    ctx.drawImage(img, 0, 0, width, height);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";

    const stroke = STROKE_WIDTH_EXPORT * scale;
    for (const a of annotations) drawAnnotation(ctx, a, scale, stroke, FONT_SIZE_EXPORT);
    if (current) drawAnnotation(ctx, current, scale, stroke, FONT_SIZE_EXPORT);
  }, [annotations, current, loaded, displayDims]);

  useEffect(() => {
    render();
  }, [render]);
  // Bei Größenänderung des Fensters neu einpassen.
  useEffect(() => {
    const onResize = () => render();
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, [render]);

  // Event-Koordinaten → Bild-Koordinaten (robust gegen CSS-Skalierung des Canvas).
  function toImagePoint(e: React.MouseEvent | React.TouchEvent): Point | null {
    const canvas = canvasRef.current;
    if (!canvas) return null;
    const rect = canvas.getBoundingClientRect();
    let clientX: number, clientY: number;
    if ("touches" in e) {
      if (e.touches.length === 0) return null;
      clientX = e.touches[0].clientX;
      clientY = e.touches[0].clientY;
    } else {
      clientX = e.clientX;
      clientY = e.clientY;
    }
    const canvasX = ((clientX - rect.left) * canvas.width) / rect.width;
    const canvasY = ((clientY - rect.top) * canvas.height) / rect.height;
    const { scale } = displayDims();
    if (!scale) return null;
    return { x: canvasX / scale, y: canvasY / scale };
  }

  function pushHistory() {
    setHistory((prev) => [...prev, annotations]);
  }

  function onDown(e: React.MouseEvent | React.TouchEvent) {
    e.preventDefault();
    const p = toImagePoint(e);
    if (!p) return;
    const margin = 24;

    if (tool === "move") {
      const target = hitTest(annotations, p, margin, measureText);
      if (target) {
        movingIdRef.current = target.id;
        lastMoveRef.current = p;
        movedThisGestureRef.current = false;
        drawingRef.current = true;
      }
      return;
    }
    if (tool === "erase") {
      const target = hitTest(annotations, p, margin, measureText);
      if (target) {
        pushHistory();
        setAnnotations((prev) => prev.filter((a) => a.id !== target.id));
      }
      return;
    }
    if (tool === "text") {
      setTextPos(p);
      setTextInput("");
      return;
    }

    drawingRef.current = true;
    const id = nextId();
    if (tool === "arrow") setCurrent({ type: "arrow", id, start: p, end: p, color });
    else if (tool === "rect") setCurrent({ type: "rect", id, start: p, end: p, color });
    else if (tool === "circle") setCurrent({ type: "circle", id, center: p, radius: 0, color });
    else if (tool === "freehand") setCurrent({ type: "freehand", id, points: [p], color });
  }

  function onMove(e: React.MouseEvent | React.TouchEvent) {
    if (!drawingRef.current) return;
    e.preventDefault();
    const p = toImagePoint(e);
    if (!p) return;

    const movingId = movingIdRef.current;
    if (movingId) {
      const last = lastMoveRef.current;
      if (!last) {
        lastMoveRef.current = p;
        return;
      }
      const dx = p.x - last.x;
      const dy = p.y - last.y;
      if (dx === 0 && dy === 0) return;
      if (!movedThisGestureRef.current) {
        pushHistory();
        movedThisGestureRef.current = true;
      }
      setAnnotations((prev) => prev.map((a) => (a.id === movingId ? moveAnnotation(a, dx, dy) : a)));
      lastMoveRef.current = p;
      return;
    }

    setCurrent((cur) => {
      if (!cur) return cur;
      if (cur.type === "arrow" || cur.type === "rect") return { ...cur, end: p };
      if (cur.type === "circle") {
        return { ...cur, radius: Math.hypot(p.x - cur.center.x, p.y - cur.center.y) };
      }
      if (cur.type === "freehand") return { ...cur, points: [...cur.points, p] };
      return cur;
    });
  }

  function onUp() {
    if (movingIdRef.current) {
      movingIdRef.current = null;
      lastMoveRef.current = null;
      drawingRef.current = false;
      return;
    }
    if (current) {
      if (isCommittable(current)) {
        pushHistory();
        setAnnotations((prev) => [...prev, current]);
      }
      setCurrent(null);
    }
    drawingRef.current = false;
  }

  function addText() {
    if (!textPos || !textInput.trim()) {
      setTextPos(null);
      return;
    }
    const ann: Annotation = { type: "text", id: nextId(), position: textPos, text: textInput.trim(), color };
    pushHistory();
    setAnnotations((prev) => [...prev, ann]);
    setTextInput("");
    setTextPos(null);
  }

  function undo() {
    setHistory((prev) => {
      if (prev.length === 0) return prev;
      setAnnotations(prev[prev.length - 1]);
      return prev.slice(0, -1);
    });
  }

  function pickColor(c: string) {
    setColor(c);
    setColorOpen(false);
    try {
      localStorage.setItem(COLOR_STORAGE_KEY, c);
    } catch {
      // localStorage nicht verfügbar → Farbe nur für diese Sitzung.
    }
  }

  // Export: annotiertes Bild in Originalauflösung flach rendern → Data-URL.
  function save() {
    const img = imageRef.current;
    if (!img) return;
    const out = document.createElement("canvas");
    out.width = dims.width;
    out.height = dims.height;
    const ctx = out.getContext("2d");
    if (!ctx) return;
    ctx.drawImage(img, 0, 0);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (const a of annotations) drawAnnotation(ctx, a, 1, STROKE_WIDTH_EXPORT, FONT_SIZE_EXPORT);

    let url: string;
    try {
      url = out.toDataURL("image/webp", 0.85);
      if (!url.startsWith("data:image/webp")) url = out.toDataURL("image/jpeg", 0.85);
    } catch {
      url = out.toDataURL("image/jpeg", 0.85);
    }
    onSave(url);
  }

  return (
    <div className="annot-backdrop" role="dialog" aria-modal="true" aria-label="Screenshot markieren">
      <div className="annot-shell">
        <div className="annot-head">
          <span className="annot-title">Screenshot markieren</span>
          <span className="annot-hint">Zeichne einen Kasten, Pfeil oder Text auf die Stelle, die du meinst.</span>
        </div>

        <div ref={containerRef} className="annot-stage">
          {loaded ? (
            <canvas
              ref={canvasRef}
              className={`annot-canvas ${tool === "move" ? "is-move" : "is-draw"}`}
              onMouseDown={onDown}
              onMouseMove={onMove}
              onMouseUp={onUp}
              onMouseLeave={onUp}
              onTouchStart={onDown}
              onTouchMove={onMove}
              onTouchEnd={onUp}
            />
          ) : (
            <div className="annot-loading">lade Screenshot…</div>
          )}

          {textPos && (
            <div className="annot-textbox">
              <div className="annot-textbox-card">
                <input
                  autoFocus
                  value={textInput}
                  onChange={(e) => setTextInput(e.target.value)}
                  placeholder="Text eingeben…"
                  onKeyDown={(e) => {
                    if (e.key === "Enter") addText();
                    if (e.key === "Escape") setTextPos(null);
                  }}
                />
                <div className="annot-textbox-row">
                  <button type="button" className="annot-btn" onClick={() => setTextPos(null)}>
                    Abbrechen
                  </button>
                  <button type="button" className="annot-btn is-primary" onClick={addText} disabled={!textInput.trim()}>
                    Hinzufügen
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="annot-toolbar">
          <div className="annot-tools">
            {TOOLS.map((t) => (
              <button
                key={t.id}
                type="button"
                className={`annot-tool ${tool === t.id ? "is-active" : ""}`}
                title={t.label}
                aria-label={t.label}
                aria-pressed={tool === t.id}
                onClick={() => setTool(t.id)}
              >
                <t.Icon className="ic" aria-hidden="true" />
              </button>
            ))}
          </div>

          <div className="annot-tools">
            <div className="annot-colorwrap">
              <button
                type="button"
                className="annot-tool"
                title="Farbe wählen"
                aria-label="Farbe wählen"
                onClick={() => setColorOpen((o) => !o)}
              >
                <span className="annot-swatch" style={{ background: color }} aria-hidden="true" />
              </button>
              {colorOpen && (
                <div className="annot-colors">
                  {COLORS.map((c) => (
                    <button
                      key={c.color}
                      type="button"
                      className={`annot-color ${color === c.color ? "is-active" : ""}`}
                      style={{ background: c.color }}
                      title={c.label}
                      aria-label={c.label}
                      onClick={() => pickColor(c.color)}
                    />
                  ))}
                </div>
              )}
            </div>
            <button
              type="button"
              className="annot-tool"
              title="Rückgängig"
              aria-label="Rückgängig"
              onClick={undo}
              disabled={history.length === 0}
            >
              <Undo2 className="ic" aria-hidden="true" />
            </button>
          </div>
        </div>

        <div className="annot-foot">
          <button type="button" className="annot-btn" onClick={onCancel}>
            Abbrechen
          </button>
          <button type="button" className="annot-btn is-primary" onClick={save} disabled={!loaded}>
            Übernehmen
          </button>
        </div>
      </div>
    </div>
  );
}
