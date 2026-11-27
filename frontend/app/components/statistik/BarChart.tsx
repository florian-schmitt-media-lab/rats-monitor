// Balkendiagramm als Server-Component. Zwei Formen:
//  - orientation="vertical": Tagesreihe. SVG in FESTEN Pixeln (width/height-
//    Attribute, viewBox 1:1) -> Text/Balken skalieren NICHT mit der
//    Containerbreite; ist der Inhalt breiter als die Karte, scrollt er
//    horizontal. Geometrie rein aus charts.ts.
//  - orientation="horizontal": HTML-Zeilen (Label links, Balken, Wert rechts) für
//    kategoriale Reihen mit langen deutschen Labels -> keine kollidierenden
//    Achsenbeschriftungen. Balkenanteil rein aus barFraction.
//
// **Ein Wert je Balken, kein Stapel mehr.** Bis v2 stapelte jeder Balken
// „anonym" und „eingeloggt". Seit dem Login-Zwang gibt es keine anonymen
// Zugriffe; das untere Segment war dauerhaft null, und die Legende behauptete
// eine Unterscheidung, die es nicht mehr gibt.
//
// Die Balkenfarbe steht hier als Rollen-Variable am Element statt als eigene
// CSS-Klasse: `globals.css` bekommt für diesen Umbau bewusst keine neue Klasse.

import { computeBars, barFraction, type VBarDims } from "@/lib/analytics/charts";

export type BarRow = { label: string; value: number };

// Vertikal (Tagesreihe): feste Maße, damit 1 Tag genauso lesbar ist wie 90.
const CHART_H = 150;
const BAR_W = 26;
const GAP = 10;
const PAD_X = 6;
const VALUE_H = 16;
const LABEL_H = 34;
const MAX_LABELS = 14;

function thinLabels(n: number): number {
  return Math.max(1, Math.ceil(n / MAX_LABELS));
}

export default function BarChart({
  title,
  rows,
  orientation = "horizontal",
  emptyHint = "Keine Daten im Zeitraum.",
  hint,
}: {
  title: string;
  rows: BarRow[];
  orientation?: "vertical" | "horizontal";
  emptyHint?: string;
  /** Kurze Einordnung unter der Überschrift, z.B. die Lesart einer Kurve. */
  hint?: string;
}) {
  const hasData = rows.some((r) => r.value > 0);

  return (
    <section className="stx-chart">
      <h3 className="stx-chart-title">{title}</h3>
      {hint && <p className="stx-sub">{hint}</p>}
      {!hasData ? (
        <p className="stx-empty">{emptyHint}</p>
      ) : orientation === "vertical" ? (
        <VerticalBars title={title} rows={rows} />
      ) : (
        <HorizontalBars rows={rows} />
      )}
    </section>
  );
}

function VerticalBars({ title, rows }: { title: string; rows: BarRow[] }) {
  const dims: VBarDims = { height: CHART_H, barWidth: BAR_W, gap: GAP };
  const { bars, contentWidth } = computeBars(
    rows.map((r) => r.value),
    dims,
  );
  const svgW = contentWidth + PAD_X * 2;
  const svgH = CHART_H + VALUE_H + LABEL_H;
  const labelStep = thinLabels(rows.length);

  return (
    <div className="stx-chart-scroll">
      <svg
        className="stx-svg"
        width={svgW}
        height={svgH}
        viewBox={`0 0 ${svgW} ${svgH}`}
        role="img"
        aria-label={title}
      >
        <g transform={`translate(${PAD_X},0)`}>
          {bars.map((b, i) => {
            const wert = rows[i].value;
            return (
              <g key={i}>
                <rect
                  className="stx-bar"
                  fill="var(--accent)"
                  x={b.x}
                  y={b.y + VALUE_H}
                  width={b.width}
                  height={b.height}
                />
                {wert > 0 && (
                  <text
                    className="stx-val"
                    x={b.x + b.width / 2}
                    y={b.y + VALUE_H - 4}
                    textAnchor="middle"
                  >
                    {wert.toLocaleString("de-DE")}
                  </text>
                )}
                {i % labelStep === 0 && (
                  <text
                    className="stx-lbl"
                    x={b.x + b.width / 2}
                    y={CHART_H + VALUE_H + 14}
                    textAnchor="middle"
                  >
                    {rows[i].label}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </svg>
    </div>
  );
}

function HorizontalBars({ rows }: { rows: BarRow[] }) {
  const max = rows.reduce((m, r) => Math.max(m, r.value), 0);
  return (
    <div className="stx-hbars">
      {rows.map((r) => {
        const pct = Math.round(barFraction(r.value, max) * 100);
        return (
          <div className="stx-hrow" key={r.label}>
            <div className="stx-hlabel">{r.label}</div>
            <div className="stx-htrack">
              {r.value > 0 && <div className="stx-hfill" style={{ width: `${pct}%` }} />}
            </div>
            <div className="stx-hval">{r.value.toLocaleString("de-DE")}</div>
          </div>
        );
      })}
    </div>
  );
}
