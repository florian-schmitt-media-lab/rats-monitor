"use client";

// Die Liste des Storyalarms (Variante 6, Bildschirme 1, 2, 2b, 5, 6): Kopf mit
// Abo, Leiste „nur in Gebiet X“, Kacheln je Kategorie, Filter, Liste und
// die von dir aussortierten Funde. Ist der Storyalarm in keinem Gebiet
// eingerichtet (Abdeckung im Katalog leer), steht statt Kacheln und Liste nur
// der Leerzustand. Was ein Fund ist und wie er heißt, steht in
// lib/storyalarm.ts; hier steht nur, wie es aussieht und was ein Klick tut.

import { useCallback, useEffect, useMemo, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import { Bookmark, ChevronDown, Clock4, Euro, Eye, Hourglass, Layers, Scale, Vote, X } from "lucide-react";
import {
  AUSSORTIERT_KOPF,
  FILTER_STANDARD,
  KATEGORIEN,
  SORTIER_HINWEIS,
  UNTERTITEL,
  URTEIL_LABEL,
  filterAusUrl,
  filterZuQuery,
  fundHref,
  gefundenAm,
  datumDe,
  istNeu,
  kachelZaehler,
  kategorieKurz,
  kategorieName,
  leerText,
  listeOrdnen,
  neuSeitBesuchSatz,
  signalLabel,
  standSatz,
  storyalarmEingerichtet,
  trefferZahl,
  type Filter,
  type IndexEintrag,
  type KatWahl,
  type Persoenlich,
  type Staerke,
} from "@/lib/storyalarm";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeStoryalarmFilter, meldeStoryalarmGemerkt } from "@/lib/analytics/storyalarm-meldung";
import { useStoryalarmNutzer } from "./components/useStoryalarmNutzer";
import AbdeckungsLeiste from "./components/AbdeckungsLeiste";
import StoryalarmAboKnopf from "./components/StoryalarmAboKnopf";
import StaerkeAnzeige from "./components/StaerkeAnzeige";

/** So viele Funde zeigt die Liste, bevor „Weitere zeigen“ kommt. */
const LIMIT = 12;

const KAT_ICON = { alle: Layers, geld: Euro, aufsicht: Scale, vorhaben: Hourglass, abstimmungen: Vote, personen: Eye };

export default function StoryalarmListe({
  funde,
  stand,
  ladeFehler,
}: {
  funde: IndexEintrag[];
  stand: string | null;
  ladeFehler: boolean;
}) {
  const [filter, setFilter] = useState<Filter>(FILTER_STANDARD);
  const [mehr, setMehr] = useState(false);
  const { zustand, besuchVorher, ladeFehler: nutzerFehler, aendere } = useStoryalarmNutzer({ besuchVermerken: true });
  const persoenlich: Persoenlich = zustand?.funde ?? {};
  const geladen = zustand !== null;

  // Filter aus der URL erst nach dem Mount: die Seite ist vorgerendert (ISR),
  // die Query kennt nur der Browser (Muster explorer-client).
  useEffect(() => {
    setFilter(filterAusUrl(window.location.search));
  }, []);

  const setzeFilter = useCallback((neu: Filter) => {
    setFilter(neu);
    setMehr(false);
    window.history.replaceState(null, "", `/storyalarm${filterZuQuery(neu)}`);
  }, []);

  const zaehler = useMemo(() => kachelZaehler(funde, besuchVorher), [funde, besuchVorher]);
  const { liste, aussortiert } = useMemo(() => listeOrdnen(funde, filter, persoenlich), [funde, filter, persoenlich]);
  const gesamtInKat = filter.kat === "alle" ? funde.length : zaehler[filter.kat].anzahl;
  const treffer = liste.length + aussortiert.length;
  const sichtbar = mehr ? liste : liste.slice(0, LIMIT);
  const neuSatz = neuSeitBesuchSatz(zaehler.alle.neu, besuchVorher);

  const waehleKat = (kat: KatWahl) => {
    addBreadcrumb("action", "storyalarm-kachel", { kat });
    setzeFilter({ ...filter, kat, signal: null });
    meldeStoryalarmFilter("kategorie", kat);
  };
  const kachelTaste = (e: KeyboardEvent<HTMLButtonElement>, i: number) => {
    const s = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!s) return;
    e.preventDefault();
    const alle: KatWahl[] = ["alle", ...KATEGORIEN];
    const ziel = alle[(i + s + alle.length) % alle.length];
    waehleKat(ziel);
    document.querySelector<HTMLButtonElement>(`[data-sa-kat="${ziel}"]`)?.focus();
  };
  const waehleSignal = (signal: string | null) => {
    addBreadcrumb("action", "storyalarm-signal", { signal });
    setzeFilter({ ...filter, kat: "alle", signal });
    if (signal) meldeStoryalarmFilter("signal", signal);
  };
  const merken = async (id: string, an: boolean) => {
    addBreadcrumb("action", "storyalarm-merken", { fund: id, an });
    if (await aendere({ art: "merken", fund: id, an })) meldeStoryalarmGemerkt(an, "liste");
  };

  const ohneGemerkt = useMemo(
    () => listeOrdnen(funde, { ...filter, gemerkt: false }, persoenlich),
    [funde, filter, persoenlich],
  );

  return (
    <main className="ga-seite sa-seite">
      <div className="ga-kopf sa-kopf">
        <div className="ga-kopf-text">
          <h1 className="ga-titel">Storyalarm</h1>
          <p className="sa-unter">{UNTERTITEL}</p>
          <p className="sa-stand" aria-live="polite">
            {neuSatz ? (
              <>
                <span className="sa-punkt" aria-hidden="true" />
                <span>
                  <b>{neuSatz.fett}</b>
                  {neuSatz.rest}
                </span>
              </>
            ) : null}
          </p>
        </div>
        <div className="ga-abo sa-abo">
          <StoryalarmAboKnopf
            quelle="liste"
            zaehler={Object.fromEntries(KATEGORIEN.map((k) => [k, zaehler[k].anzahl]))}
          />
        </div>
      </div>

      {storyalarmEingerichtet() ? (
        <>
          <AbdeckungsLeiste wuensche={zustand === null ? null : zustand.wuensche} />

          <div className="ga-kacheln sa-kacheln" role="group" aria-label="Kategorien">
            {(["alle", ...KATEGORIEN] as KatWahl[]).map((kat, i) => {
              const Icon = KAT_ICON[kat];
              const z = zaehler[kat];
              return (
                <button
                  key={kat}
                  type="button"
                  className="ga-kachel sa-kachel"
                  data-sa-kat={kat}
                  aria-pressed={filter.kat === kat}
                  tabIndex={filter.kat === kat ? 0 : -1}
                  onClick={() => waehleKat(kat)}
                  onKeyDown={(e) => kachelTaste(e, i)}
                >
                  <span className="ga-k-kopf">
                    <span className="ga-k-ic">
                      <Icon className="ic" aria-hidden="true" />
                    </span>
                    <span className="ga-k-name">{kategorieName(kat)}</span>
                  </span>
                  <span className="ga-k-zahl">
                    <b>{z.anzahl}</b>
                    <span>{z.anzahl === 1 ? "Fund" : "Funde"}</span>
                    {z.neu > 0 ? (
                      <span className="sa-neu sa-k-neu">{z.neu} neu</span>
                    ) : (
                      <span className="sa-k-neu-platz" aria-hidden="true" />
                    )}
                  </span>
                  {kat === "alle" && stand ? (
                    <span className="ga-k-status">
                      <span className="ga-k-zeile ga-k-naechste">
                        <Clock4 className="ic" aria-hidden="true" />
                        {standSatz(stand)}
                      </span>
                    </span>
                  ) : null}
                </button>
              );
            })}
          </div>

          <section className={`kachel ga-tafel sa-tafel${filter.kat !== "alle" ? " is-kat" : ""}`} aria-label="Funde">
            <div className="kachel-kopf ga-tafel-kopf sa-tafel-kopf">
              <h2 className="sa-tafel-titel">{kategorieName(filter.kat)}</h2>
              <span className="sa-zahl" aria-live="polite">
                {ladeFehler ? "" : trefferZahl(treffer, gesamtInKat, filter)}
              </span>
              <span className="rechts sa-filter">
                <span className="sa-filter-gruppe">
                  <span className="sa-filter-label" id="sa-staerke-label">
                    Stärke
                  </span>
                  <span className="ansicht-wahl sa-staerke-wahl" role="radiogroup" aria-labelledby="sa-staerke-label">
                    {(["alle", "stark", "mittel"] as const).map((s) => (
                      <label key={s}>
                        <input
                          type="radio"
                          name="sa-staerke"
                          value={s}
                          checked={filter.staerke === s}
                          onChange={() => {
                            setzeFilter({ ...filter, staerke: s });
                            meldeStoryalarmFilter("staerke", s);
                          }}
                        />
                        <span>{s === "alle" ? "Alle" : s === "stark" ? "Stark" : "Mittel"}</span>
                      </label>
                    ))}
                  </span>
                </span>
                <button
                  type="button"
                  role="switch"
                  aria-checked={filter.gemerkt}
                  className={`beob-schalter sa-nur-gemerkt${filter.gemerkt ? " an" : ""}`}
                  onClick={() => {
                    setzeFilter({ ...filter, gemerkt: !filter.gemerkt });
                    meldeStoryalarmFilter("gemerkt", filter.gemerkt ? "aus" : "an");
                  }}
                >
                  <span className="beob-schalter-bahn" aria-hidden="true">
                    <span className="beob-schalter-knopf" />
                  </span>
                  <span>Nur gemerkte</span>
                </button>
              </span>
            </div>

            {filter.signal ? (
              <p className="sa-signalzeile">
                <span>Ähnliche Funde:</span>
                <button
                  type="button"
                  className="chip sa-signal-chip"
                  aria-pressed="true"
                  aria-label={`Filter „${signalLabel(filter.signal)}“ entfernen`}
                  onClick={() => waehleSignal(null)}
                >
                  {signalLabel(filter.signal)}
                  <X className="ic" aria-hidden="true" />
                </button>
                <span>in allen Kategorien</span>
              </p>
            ) : null}

            {nutzerFehler ? (
              <p className="sa-hinweis-zeile" role="status">
                Deine Merkliste und Einschätzungen ließen sich gerade nicht laden.
              </p>
            ) : null}

            {ladeFehler || funde.length === 0 || treffer === 0 ? (
              <Leer
                art={ladeFehler ? "fehler" : funde.length === 0 ? "nichts" : "filter"}
                filter={filter}
                ohneGemerkt={ohneGemerkt.liste.length + ohneGemerkt.aussortiert.length}
                onOhneGemerkt={() => setzeFilter({ ...filter, gemerkt: false })}
                onZuruecksetzen={() => {
                  setzeFilter({ ...FILTER_STANDARD, kat: filter.kat });
                  meldeStoryalarmFilter("zuruecksetzen");
                }}
              />
            ) : (
              <>
                <p className="sa-sortiert">{SORTIER_HINWEIS}</p>
                <ul className="sa-liste">
                  {sichtbar.map((f) => (
                    <FundZeile
                      key={f.id}
                      f={f}
                      neu={istNeu(f, besuchVorher)}
                      gemerkt={Boolean(persoenlich[f.id]?.gemerkt)}
                      geladen={geladen}
                      onMerken={merken}
                      onSignal={waehleSignal}
                    />
                  ))}
                </ul>
                {liste.length > sichtbar.length ? (
                  <div className="sa-mehr-zeile">
                    <button type="button" className="btn btn-sm sa-mehr" onClick={() => setMehr(true)}>
                      <ChevronDown className="ic" aria-hidden="true" />
                      <span>Weitere {liste.length - sichtbar.length} Funde zeigen</span>
                    </button>
                  </div>
                ) : null}
                {aussortiert.length > 0 ? (
                  <div className="sa-aus-gruppe">
                    <p className="sa-aus-kopf">
                      {AUSSORTIERT_KOPF} <span className="sa-aus-zahl">({aussortiert.length})</span>
                    </p>
                    <ul className="sa-liste">
                      {aussortiert.map((f) => (
                        <FundZeile
                          key={f.id}
                          f={f}
                          neu={false}
                          gemerkt={Boolean(persoenlich[f.id]?.gemerkt)}
                          geladen={geladen}
                          urteil={persoenlich[f.id]?.urteil?.wert ?? null}
                          onMerken={merken}
                          onSignal={waehleSignal}
                        />
                      ))}
                    </ul>
                  </div>
                ) : null}
              </>
            )}
          </section>
        </>
      ) : (
        <section className="kachel ga-tafel sa-tafel" aria-label="Funde">
          <div className="leerraum sa-leer">
            <b>{leerText({ art: "aus" }).titel}</b>
          </div>
        </section>
      )}
    </main>
  );
}

function FundZeile({
  f,
  neu,
  gemerkt,
  geladen,
  urteil,
  onMerken,
  onSignal,
}: {
  f: IndexEintrag;
  neu: boolean;
  gemerkt: boolean;
  geladen: boolean;
  urteil?: keyof typeof URTEIL_LABEL | null;
  onMerken: (id: string, an: boolean) => void;
  onSignal: (signal: string) => void;
}) {
  const href = fundHref(f.id);
  return (
    <li className={`sa-zeile${neu ? " is-neu" : ""}${urteil ? " is-aussortiert" : ""}`}>
      <div className="sa-z-b">
        <div className="sa-z-titel">
          {neu ? <span className="sa-neu">neu</span> : null}
          <Link href={href} prefetch={false}>
            {f.titel}
          </Link>
        </div>
        {f.satz ? <p className="sa-z-satz">{f.satz}</p> : null}
        <p className="sa-z-meta">
          {f.signale[0] ? (
            <button
              type="button"
              className="sa-signal"
              title="Ähnliche Funde zeigen"
              onClick={() => onSignal(f.signale[0])}
            >
              {signalLabel(f.signale[0])}
            </button>
          ) : null}
          <StaerkeAnzeige staerke={f.staerke as Staerke} />
          <span className="sa-z-kat">{kategorieKurz(f.kategorie)}</span>
          {f.ereignis_am ? <span>letzte Akte vom {datumDe(f.ereignis_am)}</span> : null}
          <span className="sa-z-gef">{gefundenAm(f.gefunden_am)}</span>
        </p>
        {urteil ? (
          <p className="sa-z-bewertung">
            Deine Bewertung: <b>{URTEIL_LABEL[urteil]}</b>. Nur du siehst das.{" "}
            <Link className="abo-linkbtn" href={`${href}#aktionen`} prefetch={false}>
              ändern
            </Link>
          </p>
        ) : null}
      </div>
      <button
        type="button"
        className="sa-merken"
        aria-pressed={gemerkt}
        aria-label={gemerkt ? `„${f.titel}“ nicht mehr merken` : `„${f.titel}“ merken`}
        title={gemerkt ? "Gemerkt" : "Merken"}
        disabled={!geladen}
        onClick={() => onMerken(f.id, !gemerkt)}
      >
        <Bookmark className="ic" aria-hidden="true" />
      </button>
    </li>
  );
}

function Leer({
  art,
  filter,
  ohneGemerkt,
  onOhneGemerkt,
  onZuruecksetzen,
}: {
  art: "nichts" | "filter" | "fehler";
  filter: Filter;
  ohneGemerkt: number;
  onOhneGemerkt: () => void;
  onZuruecksetzen: () => void;
}) {
  const t = leerText(art === "filter" ? { art, filter, ohneGemerkt } : { art });
  return (
    <div className="leerraum sa-leer" role={art === "fehler" ? "alert" : undefined}>
      <b>{t.titel}</b>
      {t.text ? <span>{t.text}</span> : null}
      {art === "filter" ? (
        <span className="sa-leer-knoepfe">
          {filter.gemerkt ? (
            <button type="button" className="btn btn-sm btn-primary" onClick={onOhneGemerkt}>
              Nur gemerkte ausschalten
            </button>
          ) : null}
          <button type="button" className="btn btn-sm" onClick={onZuruecksetzen}>
            Alle Filter zurücksetzen
          </button>
        </span>
      ) : null}
      {art === "fehler" ? (
        <span className="sa-leer-knoepfe">
          <button type="button" className="btn btn-sm btn-primary" onClick={() => window.location.reload()}>
            Neu laden
          </button>
        </span>
      ) : null}
    </div>
  );
}
