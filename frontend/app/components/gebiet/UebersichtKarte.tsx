"use client";
// analytics: reine Kartenhülle, die Wahl meldet der Aufrufer (gebiet_geaendert)

// Nordwestdeutschland mit den Gebieten des Ratsmonitors: klein als Gebiets-Umschalter im
// Fenster „Mein Gebiet", groß in der einmaligen Frage auf Heute. Die Karte ist
// ein zusätzlicher Weg; die Knöpfe bzw. die Namensliste daneben bleiben der
// Tastatur- und Screenreader-Weg, deshalb ist das SVG `aria-hidden`.

import { useEffect, useState } from "react";
import type { KartenUebersicht } from "@/lib/karten";
import { gemerkteUebersicht, ladeUebersicht } from "@/lib/karten-laden";
import { GEBIETS_KURZLABEL, istGebietKey, type GebietKey } from "@/lib/regionen";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";

/** Lädt die Übersicht einmal je Sitzung; `null`, solange sie fehlt. */
export function useUebersicht(): KartenUebersicht | null {
  return useUebersichtWenn(true);
}

/** Wie `useUebersicht`, lädt aber erst, wenn `aktiv` (die Heute-Frage wird gestellt). */
export function useUebersichtWenn(aktiv: boolean): KartenUebersicht | null {
  const [karte, setKarte] = useState<KartenUebersicht | null>(gemerkteUebersicht);
  useEffect(() => {
    if (karte || !aktiv) return;
    let weg = false;
    ladeUebersicht()
      .then((k) => {
        if (!weg) setKarte(k);
      })
      .catch((err) => {
        // Ohne Karte bleiben Knöpfe und Namensliste: kein sichtbarer Fehler nötig.
        if (!isTransientNetworkError(err)) reportError(err, { action: "lade-uebersichtskarte" });
      });
    return () => {
      weg = true;
    };
  }, [karte, aktiv]);
  return karte;
}

export default function UebersichtKarte({
  karte,
  eigen,
  hover,
  treffer = [],
  gross = false,
  onHover,
  onKlick,
}: {
  karte: KartenUebersicht;
  eigen: GebietKey | null;
  hover: GebietKey | null;
  treffer?: readonly GebietKey[];
  /** Mit Namen und Orientierungsorten (Heute-Frage). */
  gross?: boolean;
  onHover: (g: GebietKey | null) => void;
  onKlick: (g: GebietKey) => void;
}) {
  const [x, y, w, h] = karte.ausschnitt;
  // Die Quellenangabe der Geodaten steht wie bei der Gebietskarte sichtbar in
  // der Ecke; absolut gesetzt, damit sie die Höhe des Rahmens nicht ändert.
  return (
    <div className="gk-ue-rahmen">
      <svg
        className={`gk-ue${gross ? " gk-ue-gross" : ""}`}
        viewBox={`${x} ${y} ${w} ${h}`}
        aria-hidden="true"
        focusable="false"
      >
        <rect className="gk-ue-meer" x={x} y={y} width={w} height={h} />
        {karte.land.map((d, i) => (
          <path key={i} className="gk-ue-land" d={d} />
        ))}
        {karte.gebiete.map((g) => {
          if (!istGebietKey(g.gebiet)) return null;
          const key = g.gebiet;
          const klasse = [
            "gk-ue-geb",
            key === eigen && "is-eigen",
            key === hover && "is-hover",
            treffer.includes(key) && "is-treffer",
          ]
            .filter(Boolean)
            .join(" ");
          return (
            <g key={key}>
              <path className={klasse} d={g.d} />
              {/* Die Klickfläche liegt obenauf und ist unsichtbar: der ganze
                  Kreis des Gebiets, nicht nur die erfassten Kommunen. */}
              <path
                className="gk-ue-hit"
                d={g.hit}
                onPointerEnter={() => onHover(key)}
                onPointerLeave={() => onHover(null)}
                onClick={() => onKlick(key)}
              />
            </g>
          );
        })}
        {gross &&
          karte.orte.map((o) => {
            // Nahe am rechten Rand steht der Name links vom Punkt (Hamburg).
            const links = o.punkt[0] > x + w * 0.75;
            return (
              <g key={o.name}>
                <circle className="gk-ue-ort" cx={o.punkt[0]} cy={o.punkt[1]} r={w / 110} />
                <text
                  className="gk-ue-ortname"
                  x={o.punkt[0] + (links ? -w / 60 : w / 60)}
                  y={o.punkt[1] - w / 80}
                  fontSize={w / 22}
                  textAnchor={links ? "end" : "start"}
                >
                  {o.name}
                </text>
              </g>
            );
          })}
        {gross &&
          karte.gebiete.map((g) =>
            istGebietKey(g.gebiet) ? (
              <text
                key={g.gebiet}
                className={`gk-ue-lab${g.gebiet === hover ? " is-hover" : ""}`}
                x={g.label[0]}
                y={g.label[1]}
                textAnchor="middle"
                fontSize={w / 19}
                strokeWidth={w / 70}
              >
                {GEBIETS_KURZLABEL[g.gebiet]}
              </text>
            ) : null
          )}
      </svg>
      <p className="gk-quelle">{karte.quelle || "© GeoBasis-DE / BKG (2026), Daten verändert"}</p>
    </div>
  );
}
