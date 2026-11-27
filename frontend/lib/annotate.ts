// Reine Zeichen- und Geometrie-Logik des Screenshot-Annotations-Editors.
// Bewusst OHNE React/DOM-State: die Annotationen werden in Bild-Koordinaten
// gehalten (unskaliert) und sowohl auf das kleiner skalierte Anzeige-Canvas
// als auch auf das volle Export-Canvas mit denselben Funktionen gezeichnet
// (nur `scale`/`strokeWidth` unterscheiden sich). Portiert und erweitert aus
// einem früheren Projekt, hier zusätzlich
// mit Rechteck ("Kasten") und mit Vitest getesteten Geometrie-Helfern.

export type Point = { x: number; y: number };

export type ArrowAnnotation = { type: "arrow"; id: string; start: Point; end: Point; color: string };
export type RectAnnotation = { type: "rect"; id: string; start: Point; end: Point; color: string };
export type CircleAnnotation = { type: "circle"; id: string; center: Point; radius: number; color: string };
export type FreehandAnnotation = { type: "freehand"; id: string; points: Point[]; color: string };
export type TextAnnotation = { type: "text"; id: string; position: Point; text: string; color: string };

export type Annotation =
  | ArrowAnnotation
  | RectAnnotation
  | CircleAnnotation
  | FreehandAnnotation
  | TextAnnotation;

export type Tool = "move" | "erase" | "rect" | "arrow" | "circle" | "freehand" | "text";

// Anzeige- vs. Export-Dimensionen: das Anzeige-Canvas ist gegenüber dem Original
// verkleinert, deshalb werden Strich/Schrift zur Laufzeit mit 1/scale hochskaliert;
// das Export-Canvas rendert im Originalmaßstab mit den festen Export-Werten.
export const STROKE_WIDTH_DISPLAY = 1;
export const STROKE_WIDTH_EXPORT = 8;
export const FONT_SIZE_DISPLAY = 20;
export const FONT_SIZE_EXPORT = 40;

// Mindestgrößen, damit ein versehentlicher Klick/Tap keine Mini-Form erzeugt.
const MIN_LEN = 10;
const MIN_RADIUS = 5;

// Senkrechter Abstand eines Punktes zu einem Segment a–b (mit korrekter
// Behandlung der Endpunkte und eines entarteten Punkt-Segments).
export function distanceToSegment(p: Point, a: Point, b: Point): number {
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const lengthSquared = dx * dx + dy * dy;
  if (lengthSquared === 0) return Math.hypot(p.x - a.x, p.y - a.y);
  const t = Math.max(0, Math.min(1, ((p.x - a.x) * dx + (p.y - a.y) * dy) / lengthSquared));
  return Math.hypot(p.x - (a.x + t * dx), p.y - (a.y + t * dy));
}

// Ist die frisch gezogene Form groß genug, um übernommen zu werden?
export function isCommittable(a: Annotation): boolean {
  switch (a.type) {
    case "arrow":
    case "rect":
      return Math.hypot(a.end.x - a.start.x, a.end.y - a.start.y) > MIN_LEN;
    case "circle":
      return a.radius > MIN_RADIUS;
    case "freehand":
      return a.points.length > 2;
    case "text":
      return a.text.trim().length > 0;
  }
}

// Verschiebt eine Annotation um dx/dy und liefert eine neue Kopie (rein).
export function moveAnnotation(a: Annotation, dx: number, dy: number): Annotation {
  const shift = (p: Point): Point => ({ x: p.x + dx, y: p.y + dy });
  switch (a.type) {
    case "arrow":
    case "rect":
      return { ...a, start: shift(a.start), end: shift(a.end) };
    case "circle":
      return { ...a, center: shift(a.center) };
    case "freehand":
      return { ...a, points: a.points.map(shift) };
    case "text":
      return { ...a, position: shift(a.position) };
  }
}

// Findet die oberste (zuletzt gezeichnete) Annotation unter/nahe `point`.
// `measureTextWidth` misst die Textbreite in Bild-Koordinaten (im Browser via
// ctx.measureText, in Tests injizierbar).
export function hitTest(
  annotations: Annotation[],
  point: Point,
  margin: number,
  measureTextWidth: (text: string) => number,
): Annotation | null {
  for (let i = annotations.length - 1; i >= 0; i--) {
    const a = annotations[i];
    if (isHit(a, point, margin, measureTextWidth)) return a;
  }
  return null;
}

function isHit(
  a: Annotation,
  point: Point,
  margin: number,
  measureTextWidth: (text: string) => number,
): boolean {
  switch (a.type) {
    case "arrow":
      return distanceToSegment(point, a.start, a.end) <= margin;
    case "freehand":
      for (let j = 1; j < a.points.length; j++) {
        if (distanceToSegment(point, a.points[j - 1], a.points[j]) <= margin) return true;
      }
      return false;
    case "circle":
      // Wie im Referenzprojekt als gefüllte Scheibe behandelt (angenehmer zu treffen).
      return Math.hypot(point.x - a.center.x, point.y - a.center.y) <= a.radius + margin;
    case "rect": {
      const minX = Math.min(a.start.x, a.end.x) - margin;
      const maxX = Math.max(a.start.x, a.end.x) + margin;
      const minY = Math.min(a.start.y, a.end.y) - margin;
      const maxY = Math.max(a.start.y, a.end.y) + margin;
      return point.x >= minX && point.x <= maxX && point.y >= minY && point.y <= maxY;
    }
    case "text": {
      const width = measureTextWidth(a.text);
      const x = a.position.x;
      const y = a.position.y - FONT_SIZE_EXPORT * 0.8;
      return (
        point.x >= x - margin &&
        point.x <= x + width + margin &&
        point.y >= y - margin &&
        point.y <= a.position.y + margin
      );
    }
  }
}

// ---- Zeichnen (immediate mode) -------------------------------------------

export function drawArrow(
  ctx: CanvasRenderingContext2D, start: Point, end: Point, scale: number, strokeWidth: number, color: string,
): void {
  const sx = start.x * scale, sy = start.y * scale, ex = end.x * scale, ey = end.y * scale;
  const headLength = Math.max(15, strokeWidth * 4);
  const angle = Math.atan2(ey - sy, ex - sx);
  const baseX = ex - headLength * Math.cos(angle);
  const baseY = ey - headLength * Math.sin(angle);

  ctx.strokeStyle = color;
  ctx.lineWidth = strokeWidth;
  ctx.beginPath();
  ctx.moveTo(sx, sy);
  ctx.lineTo(baseX, baseY);
  ctx.stroke();

  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.moveTo(ex, ey);
  ctx.lineTo(ex - headLength * Math.cos(angle - Math.PI / 6), ey - headLength * Math.sin(angle - Math.PI / 6));
  ctx.lineTo(baseX, baseY);
  ctx.lineTo(ex - headLength * Math.cos(angle + Math.PI / 6), ey - headLength * Math.sin(angle + Math.PI / 6));
  ctx.closePath();
  ctx.fill();
}

export function drawRect(
  ctx: CanvasRenderingContext2D, start: Point, end: Point, scale: number, strokeWidth: number, color: string,
): void {
  ctx.strokeStyle = color;
  ctx.lineWidth = strokeWidth;
  ctx.strokeRect(
    start.x * scale, start.y * scale,
    (end.x - start.x) * scale, (end.y - start.y) * scale,
  );
}

export function drawCircle(
  ctx: CanvasRenderingContext2D, center: Point, radius: number, scale: number, strokeWidth: number, color: string,
): void {
  ctx.strokeStyle = color;
  ctx.lineWidth = strokeWidth;
  ctx.beginPath();
  ctx.arc(center.x * scale, center.y * scale, radius * scale, 0, 2 * Math.PI);
  ctx.stroke();
}

export function drawFreehand(
  ctx: CanvasRenderingContext2D, points: Point[], scale: number, strokeWidth: number, color: string,
): void {
  if (points.length === 0) return;
  ctx.strokeStyle = color;
  ctx.lineWidth = strokeWidth;
  ctx.beginPath();
  ctx.moveTo(points[0].x * scale, points[0].y * scale);
  for (let i = 1; i < points.length; i++) ctx.lineTo(points[i].x * scale, points[i].y * scale);
  ctx.stroke();
}

export function drawText(
  ctx: CanvasRenderingContext2D, position: Point, text: string, scale: number, fontSize: number, color: string,
): void {
  ctx.font = `bold ${Math.max(12, fontSize * scale)}px sans-serif`;
  ctx.fillStyle = color;
  ctx.fillText(text, position.x * scale, position.y * scale);
}

// Zeichnet eine beliebige Annotation. `fontSize` ist die unskalierte Basisgröße
// (Display bzw. Export); `scale` skaliert alle Koordinaten aufs Ziel-Canvas.
export function drawAnnotation(
  ctx: CanvasRenderingContext2D, a: Annotation, scale: number, strokeWidth: number, fontSize: number,
): void {
  switch (a.type) {
    case "arrow": return drawArrow(ctx, a.start, a.end, scale, strokeWidth, a.color);
    case "rect": return drawRect(ctx, a.start, a.end, scale, strokeWidth, a.color);
    case "circle": return drawCircle(ctx, a.center, a.radius, scale, strokeWidth, a.color);
    case "freehand": return drawFreehand(ctx, a.points, scale, strokeWidth, a.color);
    case "text": return drawText(ctx, a.position, a.text, scale, fontSize, a.color);
  }
}
