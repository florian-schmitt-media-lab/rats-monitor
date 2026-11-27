"use client";
// analytics: derzeit von keiner Seite eingebunden; wer sie wieder einbaut, meldet die Suche

import { useMemo, useState } from "react";
import Link from "next/link";
import { anzeigeName, searchPersonIndex, type PersonIndexEntry } from "@/lib/personen";

// Clientseitige Personensuche. Der Index kommt bereits vom Server als Prop rein
// (kein Fetch im Client -> keine ungeschuetzte Fehlerquelle). Die reine
// Filterlogik liegt getestet in lib/personen.searchPersonIndex; leere Query ->
// keine Treffer (die Seite zeigt erst bei Eingabe etwas an).
export function PersonenSuche({ index }: { index: PersonIndexEntry[] }) {
  const [query, setQuery] = useState("");
  const treffer = useMemo(() => searchPersonIndex(index, query), [index, query]);
  const hasQuery = query.trim().length > 0;

  return (
    <div className="personen-suche">
      <label className="personen-suche-label" htmlFor="personen-q">
        Mandatsträger suchen
      </label>
      <input
        id="personen-q"
        type="search"
        className="personen-suche-input"
        placeholder="Name, Fraktion oder Kommune"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        autoComplete="off"
        autoFocus
      />

      {hasQuery && (
        <p className="personen-suche-count">
          {treffer.length === 0 ? "Keine Treffer" : `${treffer.length} Treffer`}
        </p>
      )}

      <ul className="personen-suche-liste">
        {treffer.map((e) => (
          <li key={e.canonical_id}>
            <Link href={`/person/${e.canonical_id}`} className="personen-suche-item">
              <span className="personen-suche-name">{anzeigeName(e)}</span>
              <span className="personen-suche-chips">
                {e.fraktionen.map((f) => (
                  <span key={f} className="person-chip person-chip--fraktion">{f}</span>
                ))}
                {(e.parteien ?? []).map((p) => (
                  <span key={p} className="person-chip person-chip--partei">{p}</span>
                ))}
                {e.kommunen.map((k) => (
                  <span key={k} className="person-chip">{k}</span>
                ))}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
