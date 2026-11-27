"use client";
// analytics: die Auswahl meldet der Aufrufer (explorer-client, filter_used kommune)

// Chips des Kommunen-Aufklappers in der Explorer-Filterleiste, ab einer
// gewissen Menge mit Suchfeld darüber: Bei 24 Chips im Landkreis Osnabrück war
// das Finden einer Kommune Suchbild-Arbeit. Das Suchfeld blendet nur Chips aus,
// an der Auswahl ändert es nichts (lib/filter-leiste.sucheKommunen). Der
// Suchbegriff lebt im Fenster und ist beim nächsten Öffnen wieder leer.

import { useMemo, useState } from "react";
import { Search } from "lucide-react";
import { mitMehr, sucheKommunen } from "@/lib/filter-leiste";

/** Ab so vielen Chips lohnt das Suchfeld; darunter ist es nur Ballast. */
const SUCHE_AB = 9;

export default function KommunenChips({
  chips,
  anzahl,
  istAktiv,
  membersOf,
  onUmschalten,
}: {
  chips: readonly string[];
  anzahl: (kommune: string) => number;
  istAktiv: (kommune: string) => boolean;
  membersOf: (kommune: string) => string[];
  onUmschalten: (kommune: string) => void;
}) {
  const [suche, setSuche] = useState("");
  const mitSuche = chips.length >= SUCHE_AB;
  const treffer = useMemo(
    () => sucheKommunen(chips, mitSuche ? suche : "", membersOf),
    [chips, mitSuche, suche, membersOf],
  );
  return (
    <>
      {mitSuche && (
        <label className="sl-suche kommunen-suche">
          <Search className="ic" aria-hidden="true" />
          <input
            type="search"
            value={suche}
            placeholder="Kommune suchen"
            aria-label="Kommune suchen"
            autoComplete="off"
            // Das Fenster öffnet auf Klick; das Suchfeld ist dann der nächste Griff.
            autoFocus
            onChange={(e) => setSuche(e.target.value)}
          />
        </label>
      )}
      {treffer.length > 0 && (
        <div className="chips kommunen-chips">
          {treffer.map(({ kommune, ueber }) => {
            const active = istAktiv(kommune);
            return (
              <button
                key={kommune}
                className={`chip${active ? "" : " chip-aus"}`}
                aria-pressed={active}
                onClick={() => onUmschalten(kommune)}
              >
                {kommune}
                {ueber.length > 0 && (
                  <span className="chip-ueber">mit {mitMehr(ueber)}</span>
                )}{" "}
                <span className="cnt">{anzahl(kommune)}</span>
              </button>
            );
          })}
        </div>
      )}
      {suche.trim() && !treffer.length && (
        <p className="sl-leer">
          Keine Kommune in deinem Gebiet passt zu „{suche.trim()}“.
        </p>
      )}
    </>
  );
}
