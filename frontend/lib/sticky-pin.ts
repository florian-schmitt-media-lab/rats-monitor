// Reine Geometrie der sticky-Anpinnung für die Viewport-Aufnahme (lib/screenshot.ts).
// Siehe sticky-pin.test.ts für den Kontext: sticky-Elemente müssen vor dem
// html-to-image-Klon an ihre aktuelle visuelle (angeklebte) Stelle gepinnt
// werden, sonst fehlen sie im Screenshot, sobald gescrollt wurde.

export type XY = { top: number; left: number };

// Offset, um ein sticky-Element von seiner Fluss-Position an seine aktuelle
// visuelle (angeklebte) Position zu schieben. Angewandt per position:relative,
// damit die Fluss-Position (und damit das Grid-/Geschwister-Layout) erhalten
// bleibt — position:absolute würde das Element aus dem Fluss nehmen und z.B. den
// Hauptinhalt in die leergewordene Grid-Spalte rutschen lassen. Der Offset ist
// transform-invariant, also im translatierten html-to-image-Klon identisch korrekt.
export function stickyPinOffset(stuck: XY, flow: XY): XY {
  return { top: stuck.top - flow.top, left: stuck.left - flow.left };
}
