"use client";
// analytics: Auswahlliste, die Aufrufer melden den Filter (explorer-client, Filterleiste)

// Durchsuchbare Auswahlliste für Gremium und Dienststelle in der Explorer-
// Filterleiste. Ersetzt die nativen <select>: bei 150 Gremien über ein ganzes
// Gebiet war das Auswahlfeld eine Scroll-Übung; hier grenzt ein Suchfeld ein
// (lib/filter-leiste.sucheOptionen), gruppiert bleibt nach Kommune wie vorher.

import { useState } from "react";
import { Search } from "lucide-react";
import { groupByCity, type FilterOption } from "@/lib/filter-sort";
import { sucheOptionen } from "@/lib/filter-leiste";

export default function SuchListe({
  optionen,
  gewaehlt,
  onWaehlen,
  alleLabel,
  platzhalter,
}: {
  optionen: FilterOption[];
  gewaehlt: string;
  /** Leerer String heißt „alle“. */
  onWaehlen: (wert: string) => void;
  alleLabel: string;
  platzhalter: string;
}) {
  const [suche, setSuche] = useState("");
  const gruppen = groupByCity(sucheOptionen(optionen, suche));
  return (
    <div className="sl">
      <label className="sl-suche">
        <Search className="ic" aria-hidden="true" />
        <input
          type="search"
          value={suche}
          placeholder={platzhalter}
          autoComplete="off"
          // Das Fenster öffnet auf Klick; das Suchfeld ist dann der nächste Griff.
          autoFocus
          onChange={(e) => setSuche(e.target.value)}
        />
      </label>
      <ul className="sl-liste" aria-label={platzhalter}>
        {!suche.trim() && (
          <li>
            <button
              type="button"
              aria-pressed={!gewaehlt}
              className="sl-option"
              onClick={() => onWaehlen("")}
            >
              <span>{alleLabel}</span>
            </button>
          </li>
        )}
        {gruppen.map((g) => (
          <li key={g.stadt}>
            <div className="sl-stadt">{g.stadt}</div>
            <ul>
              {g.options.map((o) => {
                const an = o.value === gewaehlt;
                // Kontextuell 0 Treffer: ausgegraut, außer es ist die Auswahl.
                const leer = o.count === 0 && !an;
                return (
                  <li key={o.value}>
                    <button
                      type="button"
                      aria-pressed={an}
                      disabled={leer}
                      className="sl-option"
                      onClick={() => onWaehlen(an ? "" : o.value)}
                    >
                      <span>{o.name}</span>
                      <span className="cnt">{o.count}</span>
                    </button>
                  </li>
                );
              })}
            </ul>
          </li>
        ))}
        {suche.trim() && !gruppen.length && (
          <li className="sl-leer">Nichts gefunden für „{suche.trim()}“.</li>
        )}
      </ul>
    </div>
  );
}
