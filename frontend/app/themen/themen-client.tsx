"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  TYP_LABELS,
  DEFAULT_THEMEN_FILTER,
  applyHiddenStaedteToIndex,
  chipListWithActive,
  stadtFilterAfterHidden,
  filterEntities,
  typFacetCounts,
  stadtFacetCounts,
  encodeThemenFilter,
  parseThemenFilter,
  type EntityIndexEntry,
  type EntityTyp,
} from "@/lib/entities";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeThemenFilter, meldeThemenSuche } from "@/lib/analytics/oberflaeche-meldung";
import { reportError } from "@/lib/error-reporting/reporter";
import type { Gebiet } from "@/lib/gebiet";
import { useAppChrome } from "@/app/components/AppChrome";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";

// Anzeige-Obergrenze der Liste (wie CAP im Explorer): darueber hinaus hilft
// nur Verfeinern, nicht Scrollen.
const CAP = 300;

function fmtDate(d: string | null): string {
  if (!d) return "";
  const [y, m, da] = d.split("-");
  return `${da}.${m}.${y}`;
}

// Client-Teil der Themen-Uebersicht: Facetten (Typ mit Zählern, Stadt),
// Suche, sortierte Liste. Die reine Logik (Zaehlung/Filter/Sortierung/URL)
// liegt getestet in lib/entities.ts; hier nur State + Rendering.
export default function ThemenClient({ index: fullIndex }: { index: EntityIndexEntry[] }) {
  const [q, setQ] = useState(DEFAULT_THEMEN_FILTER.q);
  const [typen, setTypen] = useState<string[]>(DEFAULT_THEMEN_FILTER.typen);
  const [stadt, setStadt] = useState(DEFAULT_THEMEN_FILTER.stadt);

  // Das persönliche Gebiet gilt auch hier: Kommunen außerhalb verschwinden
  // komplett aus der Themen-Sicht (Liste, Facetten, Zähler). `null` = nie
  // gewählt = alles sichtbar.
  const [gebiet, setGebiet] = useState<Gebiet>(null);
  // Das aktive GEBIET (Osnabrück / Schleswig-Holstein) kommt aus der App-Schale
  // — dieselbe Quelle wie überall sonst. Es wirkt UNABHÄNGIG vom persönlichen
  // Gebiet: was außerhalb der Landkarte liegt, gibt es hier gar nicht.
  const { region, profilGeladen } = useAppChrome();
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const meRes = await fetch("/api/auth/me");
        if (!meRes.ok) return;
        const me = await meRes.json();
        if (cancelled || !me.user) return;
        const prefRes = await fetch("/api/preferences");
        if (prefRes.ok) {
          const prefs = await prefRes.json();
          if (!cancelled) {
            setGebiet(Array.isArray(prefs.gebiet) ? new Set<string>(prefs.gebiet) : null);
          }
        }
      } catch (err) {
        if (!isTransientNetworkError(err)) reportError(err, { action: "themen-load-preferences" });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  const index = useMemo(
    () => applyHiddenStaedteToIndex(fullIndex, gebiet, region),
    [fullIndex, gebiet, region]
  );

  // URL-Sync wie im Explorer (lib/url-state-Muster): erst NACH dem Mount aus
  // der URL lesen (SSR rendert Defaults -> kein Hydration-Mismatch), danach
  // jede Aenderung per replaceState spiegeln. Bewusst ohne useSearchParams.
  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    const init = parseThemenFilter(window.location.search);
    setQ(init.q);
    setTypen(init.typen);
    setStadt(init.stadt);
    setHydrated(true);
  }, []);
  useEffect(() => {
    if (!hydrated) return;
    const query = encodeThemenFilter({ q, typen, stadt });
    window.history.replaceState(
      null,
      "",
      query ? `?${query}` : window.location.pathname
    );
  }, [hydrated, q, typen, stadt]);

  // Liegt die aktuell GEWÄHLTE Stadt außerhalb des Gebiets, ihre Auswahl
  // fallen lassen — sonst bliebe ein unsichtbarer Stadtfilter aktiv und die
  // Liste dauerhaft bei "0 Themen".
  useEffect(() => {
    // `profilGeladen` aus demselben Grund wie im Explorer: vor der Antwort
    // meldet die Schale das Standard-Gebiet, und ein Stadt-Filter aus einem
    // anderen Gebiet waere weg, bevor sein Gebiet ueberhaupt bekannt ist.
    if (!hydrated || !profilGeladen) return;
    setStadt((prev) => stadtFilterAfterHidden(prev, gebiet, region));
  }, [hydrated, profilGeladen, gebiet, region]);

  const filter = { q, typen, stadt };
  const typCounts = useMemo(() => typFacetCounts(index, filter), [index, q, typen, stadt]);
  const stadtCounts = useMemo(() => stadtFacetCounts(index, filter), [index, q, typen, stadt]);
  const gefiltert = useMemo(() => filterEntities(index, filter), [index, q, typen, stadt]);

  // Staedte-Liste stabil aus dem Gesamtindex (die ZAHL je Stadt ist kontextuell).
  const staedte = useMemo(
    () =>
      [...new Set(index.flatMap((e) => e.staedte))].sort((a, b) =>
        a.localeCompare(b, "de")
      ),
    [index]
  );
  // Typ-Facette in der Reihenfolge von TYP_LABELS, nur im Index vorkommende Typen.
  const verfuegbareTypen = useMemo(() => {
    const present = new Set(index.map((e) => e.typ));
    return (Object.keys(TYP_LABELS) as EntityTyp[]).filter((t) => present.has(t));
  }, [index]);

  // Aktive Werte, die in der abgeleiteten Liste fehlen (geteilter Link mit
  // unbekannter Stadt, Typ ohne Index-Treffer), trotzdem als aktiven Chip
  // (Zähler 0) rendern — sonst wären sie nirgends abwählbar.
  const typChips = useMemo(
    () => chipListWithActive(verfuegbareTypen, typen as EntityTyp[]),
    [verfuegbareTypen, typen]
  );
  const stadtChips = useMemo(
    () => chipListWithActive(staedte, stadt ? [stadt] : []),
    [staedte, stadt]
  );

  function toggleTyp(t: string) {
    addBreadcrumb("action", "themen-filter-typ", { typ: t, an: !typen.includes(t) });
    meldeThemenFilter("typ", !typen.includes(t));
    setTypen((prev) => (prev.includes(t) ? prev.filter((x) => x !== t) : [...prev, t]));
  }
  function toggleStadt(s: string) {
    addBreadcrumb("action", "themen-filter-stadt", { stadt: s, an: stadt !== s });
    meldeThemenFilter("kommune", stadt !== s);
    setStadt((prev) => (prev === s ? "" : s));
  }

  // Register (noch) leer: still degradiert — Hinweis statt Fehler. (Bewusst am
  // UNgefilterten Index: wer alle Kommunen ausblendet, sieht unten "0 Themen".)
  if (fullIndex.length === 0) {
    return (
      <div className="themen-leer">
        Noch keine Themen-Daten vorhanden. Das Register wird automatisch
        aufgebaut, sobald die Pipeline Entitäten aus den Dokumenten extrahiert
        hat. Danach erscheinen die Themen hier von selbst.
      </div>
    );
  }

  const shown = gefiltert.slice(0, CAP);

  return (
    <div className="themen">
      <label className="personen-suche-label" htmlFor="themen-q">
        Suche
      </label>
      <input
        id="themen-q"
        className="personen-suche-input"
        placeholder="Thema suchen, z.B. Grundschule, Bebauungsplan, Feuerwehr …"
        autoComplete="off"
        value={q}
        onChange={(e) => {
          setQ(e.target.value);
          meldeThemenSuche(e.target.value);
        }}
      />

      <h2 className="themen-facette-titel">Typ</h2>
      <div className="chips">
        {typChips.map((t) => {
          const n = typCounts.get(t) ?? 0;
          const active = typen.includes(t);
          return (
            <button
              key={t}
              className={`chip${n === 0 && !active ? " is-empty" : ""}`}
              aria-pressed={active}
              disabled={n === 0 && !active}
              onClick={() => toggleTyp(t)}
            >
              {TYP_LABELS[t]} <span className="cnt">{n}</span>
            </button>
          );
        })}
      </div>

      <h2 className="themen-facette-titel">Stadt</h2>
      <div className="chips">
        {stadtChips.map((s) => {
          const n = stadtCounts.get(s) ?? 0;
          const active = stadt === s;
          return (
            <button
              key={s}
              className={`chip${n === 0 && !active ? " is-empty" : ""}`}
              aria-pressed={active}
              disabled={n === 0 && !active}
              onClick={() => toggleStadt(s)}
            >
              {s} <span className="cnt">{n}</span>
            </button>
          );
        })}
      </div>

      <p className="themen-count" role="status">
        <b>{gefiltert.length}</b> {gefiltert.length === 1 ? "Thema" : "Themen"}
      </p>

      {gefiltert.length === 0 ? (
        <div className="empty">Keine Themen für diese Filter.</div>
      ) : (
        <ul className="themen-liste">
          {shown.map((e) => (
            <li key={e.id}>
              <Link href={`/themen/${e.id}`} className="themen-item">
                <span className="themen-item-head">
                  <span className={`etyp etyp-${e.typ}`}>{TYP_LABELS[e.typ]}</span>
                  <span className="themen-item-name">{e.name}</span>
                </span>
                <span className="themen-item-meta">
                  {e.staedte.join(", ")}
                  {" · "}
                  {e.n_docs} {e.n_docs === 1 ? "Dokument" : "Dokumente"}
                  {e.letztes_datum && <> · zuletzt {fmtDate(e.letztes_datum)}</>}
                </span>
              </Link>
            </li>
          ))}
          {gefiltert.length > CAP && (
            <li className="empty">
              … und {gefiltert.length - CAP} weitere. Suche/Filter verfeinern.
            </li>
          )}
        </ul>
      )}
    </div>
  );
}
