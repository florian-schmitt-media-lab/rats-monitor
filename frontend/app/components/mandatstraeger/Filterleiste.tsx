"use client";

// Die Filterleiste der Mandatsträger-Seite: dieselbe klebende Leiste wie im
// Explorer (FilterAufklapper, `.fl-*`), damit, wer den Explorer kennt, sie
// hier schon kann. Die Suche erkennt Kommune, Fraktion und Amt im Getippten
// und bietet sie als Filter an (lib/suche-erkennung), setzt aber nichts selbst.

import { useCallback, useMemo, useState } from "react";
import { Check, Search } from "lucide-react";
import FilterAufklapper from "@/app/components/FilterAufklapper";
import SuchListe from "@/app/components/SuchListe";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeMandFilter } from "@/lib/analytics/mandatstraeger-meldung";
import type { GremiumEintrag, Status } from "@/lib/mandatstraeger";
import {
  LEERER_FILTER,
  istGefiltert,
  type Facetten,
  type FilterZustand,
  type Merkmal,
} from "@/lib/mandatstraeger-filter";
import { AMT_LABEL, MERKMAL_LABEL } from "@/lib/mandatstraeger-konto";
import { erkenne, type Vorschlag } from "@/lib/suche-erkennung";
import { mitMehr } from "@/lib/filter-leiste";

type Rubrik = "kommune" | "fraktion" | "amt" | "gremium" | "status";

const STATUS_WAHL: { wert: Status; label: string }[] = [
  { wert: "amtierend", label: "Amtierend" },
  { wert: "gewaehlt", label: "Gewählt, Mandat beginnt später" },
  { wert: "ehemalig", label: "Ehemalig" },
];
const MERKMAL_WAHL: Merkmal[] = ["kontakt", "foto", "beobachtet"];

const umschalten = <T,>(liste: readonly T[], wert: T): T[] =>
  liste.includes(wert) ? liste.filter((x) => x !== wert) : [...liste, wert];

export default function Filterleiste({
  filter,
  setzeFilter,
  facetten,
  alleKommunen,
  alleFraktionen,
  gremien,
  treffer,
  beobachtetVerfuegbar,
  onGebietAendern,
  sucheFokussieren = false,
}: {
  filter: FilterZustand;
  setzeFilter: (f: FilterZustand, anlass: string) => void;
  facetten: Facetten;
  /** Alle Top-Facetten des Gebiets (auch die mit 0 Treffern unter dem Filter). */
  alleKommunen: string[];
  /** Alle Fraktionen des Gebiets, häufigste zuerst (Angebot der Erkennung). */
  alleFraktionen: string[];
  gremien: GremiumEintrag[];
  treffer: number;
  beobachtetVerfuegbar: boolean;
  /** Fehlt in der Gastansicht (fremdes Gebiet über einen Link): dann keine Gebietskarte. */
  onGebietAendern?: () => void;
  /** Cursor beim Erscheinen ins Suchfeld (Einstieg über „Person suchen"). */
  sucheFokussieren?: boolean;
}) {
  const [offen, setOffen] = useState<Rubrik | null>(null);
  const schliessen = useCallback(() => setOffen(null), []);
  const um = (r: Rubrik) => setOffen((o) => (o === r ? null : r));
  const setze = (teil: Partial<FilterZustand>, anlass: string) => {
    addBreadcrumb("action", "mandatstraeger-filter", { anlass });
    meldeMandFilter(anlass);
    setzeFilter({ ...filter, ...teil }, anlass);
  };

  const anzahl = <T,>(z: { wert: T; anzahl: number }[], wert: T) => z.find((x) => x.wert === wert)?.anzahl ?? 0;

  // Die Erkennung bietet nur an, was es im Gebiet gibt und noch nicht gesetzt ist.
  const vorschlaege = useMemo(() => {
    if (!filter.q.trim()) return [];
    return erkenne(filter.q, {
      kommunen: alleKommunen.filter((k) => !filter.kommunen.includes(k)),
      fraktionen: alleFraktionen.filter((f) => !filter.fraktionen.includes(f)),
    }).slice(0, 4);
  }, [filter.q, filter.kommunen, filter.fraktionen, alleKommunen, alleFraktionen]);

  function uebernimm(v: Vorschlag) {
    // Das erkannte Wort verlässt die Suche: sonst suchte „bram" weiter im Namen.
    const rest = filter.q
      .split(/\s+/)
      .filter((w) => w && w !== v.wort)
      .join(" ");
    if (v.rubrik === "kommune") setze({ q: rest, kommunen: [...filter.kommunen, v.wert] }, "erkannt-kommune");
    else if (v.rubrik === "fraktion") setze({ q: rest, fraktionen: [...filter.fraktionen, v.wert] }, "erkannt-fraktion");
    else setze({ q: rest, raenge: [...new Set([...filter.raenge, ...v.raenge])] }, "erkannt-amt");
  }

  const gremiumOptionen = useMemo(
    () =>
      gremien.map((g) => ({
        value: g.key,
        name: g.name,
        stadt: g.kommune,
        count: anzahl(facetten.gremien, g.key),
      })),
    [gremien, facetten.gremien],
  );
  const gewaehltesGremium = gremien.find((g) => g.key === filter.gremium) ?? null;

  const kommunenWert = filter.ganzesGebiet ? "ganzes Gebiet" : mitMehr(filter.kommunen);
  const statusTeile = [
    ...filter.status.map((s) => STATUS_WAHL.find((x) => x.wert === s)!.label),
    ...filter.merkmale.map((m) => MERKMAL_LABEL[m]),
  ];

  return (
    <>
      <div className="fl-anker" aria-hidden="true" />
      <div className="fl-zone mt-fl-zone">
        <div className="fl-leiste">
          <label className="fl-suche mt-suche">
            <Search className="ic" aria-hidden="true" />
            <input
              placeholder="Name, Kommune, Fraktion oder Amt"
              aria-label="Mandatsträger suchen: Name, Kommune, Fraktion oder Amt"
              autoComplete="off"
              autoFocus={sucheFokussieren}
              value={filter.q}
              onChange={(e) => {
                setzeFilter({ ...filter, q: e.target.value }, "suche");
                meldeMandFilter("suche");
              }}
            />
          </label>

          <FilterAufklapper
            label="Kommune"
            aktiv={filter.kommunen.length > 0 || filter.ganzesGebiet}
            wert={kommunenWert}
            offen={offen === "kommune"}
            onUmschalten={() => um("kommune")}
            onSchliessen={schliessen}
            onZuruecksetzen={() => setze({ kommunen: [], ganzesGebiet: false }, "kommune-zurueck")}
          >
            {onGebietAendern && (
              <div className="geb-karte">
                <div className="geb-karte-kopf">
                  <span className="geb-karte-titel">Dein Gebiet</span>
                  <button type="button" className="geb-aendern" onClick={onGebietAendern}>
                    ändern
                  </button>
                </div>
                <div className="geb-karte-sub">Ohne Auswahl zeigt die Liste dein Gebiet.</div>
              </div>
            )}
            <div className="chips mt-chips">
              <button
                type="button"
                className="chip"
                aria-pressed={filter.ganzesGebiet}
                onClick={() => setze({ ganzesGebiet: !filter.ganzesGebiet, kommunen: [] }, "ganzes-gebiet")}
              >
                Alle Kommunen, auch außerhalb deiner Auswahl
              </button>
            </div>
            <p className="fl-hinweis">Eingrenzen:</p>
            <div className="chips">
              {alleKommunen.map((k) => {
                const n = anzahl(facetten.kommunen, k);
                const an = filter.kommunen.includes(k);
                return (
                  <button
                    key={k}
                    type="button"
                    className={`chip${n === 0 && !an ? " is-empty" : ""}`}
                    aria-pressed={an}
                    disabled={n === 0 && !an}
                    onClick={() => setze({ kommunen: umschalten(filter.kommunen, k), ganzesGebiet: false }, "kommune")}
                  >
                    {k} <span className="cnt">{n}</span>
                  </button>
                );
              })}
            </div>
          </FilterAufklapper>

          <FilterAufklapper
            label="Fraktion"
            aktiv={filter.fraktionen.length > 0}
            wert={mitMehr(filter.fraktionen)}
            offen={offen === "fraktion"}
            onUmschalten={() => um("fraktion")}
            onSchliessen={schliessen}
            onZuruecksetzen={() => setze({ fraktionen: [] }, "fraktion-zurueck")}
            breit
          >
            <div className="chips">
              {[...new Set([...filter.fraktionen, ...facetten.fraktionen.map((f) => f.wert)])].map((f) => {
                const an = filter.fraktionen.includes(f);
                return (
                  <button
                    key={f}
                    type="button"
                    className="chip"
                    aria-pressed={an}
                    onClick={() => setze({ fraktionen: umschalten(filter.fraktionen, f) }, "fraktion")}
                  >
                    {f} <span className="cnt">{anzahl(facetten.fraktionen, f)}</span>
                  </button>
                );
              })}
            </div>
          </FilterAufklapper>

          <FilterAufklapper
            label="Amt"
            aktiv={filter.raenge.length > 0}
            wert={mitMehr(filter.raenge.map((r) => AMT_LABEL[r]))}
            offen={offen === "amt"}
            onUmschalten={() => um("amt")}
            onSchliessen={schliessen}
            onZuruecksetzen={() => setze({ raenge: [] }, "amt-zurueck")}
          >
            <div className="chips mt-chips-spalte">
              {[1, 2, 3, 4, 5].map((r) => {
                const n = anzahl(facetten.raenge, r);
                const an = filter.raenge.includes(r);
                return (
                  <button
                    key={r}
                    type="button"
                    className={`chip${n === 0 && !an ? " is-empty" : ""}`}
                    aria-pressed={an}
                    disabled={n === 0 && !an}
                    onClick={() => setze({ raenge: umschalten(filter.raenge, r) }, "amt")}
                  >
                    {AMT_LABEL[r]} <span className="cnt">{n}</span>
                  </button>
                );
              })}
            </div>
          </FilterAufklapper>

          <FilterAufklapper
            label="Gremium"
            aktiv={!!filter.gremium}
            wert={gewaehltesGremium?.name}
            offen={offen === "gremium"}
            onUmschalten={() => um("gremium")}
            onSchliessen={schliessen}
            onZuruecksetzen={() => setze({ gremium: null }, "gremium-zurueck")}
            breit
          >
            <SuchListe
              optionen={gremiumOptionen}
              gewaehlt={filter.gremium ?? ""}
              onWaehlen={(wert) => {
                setze({ gremium: wert || null }, "gremium");
                schliessen();
              }}
              alleLabel="Alle Gremien"
              platzhalter="Gremium suchen"
            />
          </FilterAufklapper>

          <FilterAufklapper
            label="Status"
            aktiv={statusTeile.length > 0}
            wert={mitMehr(statusTeile)}
            offen={offen === "status"}
            onUmschalten={() => um("status")}
            onSchliessen={schliessen}
            onZuruecksetzen={() => setze({ status: [], merkmale: [] }, "status-zurueck")}
            rechtsbuendig
          >
            <p className="fl-hinweis">Ohne Auswahl: amtierend und gewählt.</p>
            <div className="chips mt-chips-spalte">
              {STATUS_WAHL.map((s) => (
                <button
                  key={s.wert}
                  type="button"
                  className="chip"
                  aria-pressed={filter.status.includes(s.wert)}
                  onClick={() => setze({ status: umschalten(filter.status, s.wert) }, "status")}
                >
                  {s.label} <span className="cnt">{anzahl(facetten.status, s.wert)}</span>
                </button>
              ))}
            </div>
            <p className="fl-hinweis">Merkmale:</p>
            <div className="chips">
              {MERKMAL_WAHL.filter((m) => m !== "beobachtet" || beobachtetVerfuegbar).map((m) => (
                <button
                  key={m}
                  type="button"
                  className="chip"
                  aria-pressed={filter.merkmale.includes(m)}
                  onClick={() => setze({ merkmale: umschalten(filter.merkmale, m) }, "merkmal")}
                >
                  {MERKMAL_LABEL[m]} <span className="cnt">{anzahl(facetten.merkmale, m)}</span>
                </button>
              ))}
            </div>
          </FilterAufklapper>

          <div className="fl-rest">
            <span className="fl-zahl">
              <b>{treffer.toLocaleString("de-DE")}</b> {treffer === 1 ? "Person" : "Personen"}
            </span>
            {istGefiltert(filter) && (
              <button type="button" className="fl-link" onClick={() => setze(LEERER_FILTER, "zuruecksetzen")}>
                zurücksetzen
              </button>
            )}
          </div>
        </div>

        {vorschlaege.length > 0 && (
          <div className="mt-erkannt" role="status">
            {vorschlaege.map((v) => (
              <button key={`${v.rubrik}-${v.label}`} type="button" className="mt-erkannt-knopf" onClick={() => uebernimm(v)}>
                <Check className="ic" aria-hidden="true" />
                <span>
                  „{v.wort}“ als {v.rubrik === "kommune" ? "Kommune" : v.rubrik === "fraktion" ? "Fraktion" : "Amt"}:{" "}
                  <b>{v.label}</b>
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    </>
  );
}
