"use client";

// Die Arbeitsfläche im Fenster „Mein Gebiet": Leiste (Suche, Schnellauswahl,
// Ansicht), darunter Liste und Karte verbunden, unten „Was das bewirkt".
// Die AUSWAHL selbst gehört gebiet-client (setzeGebiet in der App-Schale);
// hier liegt nur, was die Ansicht braucht: Überfahren, Zoom, Suche, Ansicht,
// der Vorschlags-Dialog.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Columns2, List, Map as KarteIcon, Search, ChevronDown } from "lucide-react";
import GebietKarte from "@/app/components/gebiet/GebietKarte";
import GebietListe from "@/app/components/gebiet/GebietListe";
import KommuneVorschlagDialog from "@/app/components/gebiet/KommuneVorschlagDialog";
import { useAppChrome } from "@/app/components/AppChrome";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import {
  meldeGebietKarte,
  meldeGebietSuche,
  type GebietWeg,
  type KommuneWunschWeg,
} from "@/lib/analytics/oberflaeche-meldung";
import { gemerkteKarte, ladeKarte } from "@/lib/karten-laden";
import { verbindeKarte, type KartenGebiet, type VorschlagZiel } from "@/lib/karten";
import { sucheFremd, sucheImGebiet, type FremdTreffer } from "@/lib/gebiet-suche";
import { kommuneZustandAuswahl, staedteWort, type Gebiet, type KommuneMitMitgliedern } from "@/lib/gebiet";
import { gemeindeSchluessel } from "@/lib/preferences";
import { startAnsicht, type GebietAnsicht } from "@/lib/gebiet-ansicht";
import type { WirkungsIndex, WirkungsSumme } from "@/lib/gebiet-wirkung";
import { ohneVorlagenSatz } from "@/lib/gebiet-wirkung";
import { GEBIETS_LABEL, type GebietKey, type RegionGruppe, type SchnellauswahlGruppe } from "@/lib/regionen";

type Ansicht = GebietAnsicht;
const VORGESCHLAGEN_SCHLUESSEL = "ratsmonitor-kommune-vorgeschlagen";
/** Unter dieser Breite (Layout-Pixel) stehen Karte und Liste nicht mehr nebeneinander. */
const SCHMAL_PX = 700;

/** Was dieser Browser schon vorgeschlagen hat: nur zur Anzeige „vorgeschlagen". */
function leseVorgeschlagen(): Set<string> {
  try {
    const roh = JSON.parse(window.localStorage.getItem(VORGESCHLAGEN_SCHLUESSEL) ?? "[]");
    return new Set(Array.isArray(roh) ? roh.filter((x): x is string => typeof x === "string") : []);
  } catch {
    return new Set();
  }
}
function merkeVorgeschlagen(s: Set<string>) {
  try {
    window.localStorage.setItem(VORGESCHLAGEN_SCHLUESSEL, JSON.stringify([...s]));
  } catch (err) {
    reportError(err, { action: "kommune-vorgeschlagen-merken" });
  }
}

/** Lädt die Kartendatei des Gebiets; `fehler`, wenn sie nicht kommt. */
function useKarte(gebiet: GebietKey) {
  const [stand, setStand] = useState<{ gebiet: GebietKey; karte: KartenGebiet | null; fehler: boolean }>(() => ({
    gebiet,
    karte: gemerkteKarte(gebiet),
    fehler: false,
  }));
  const [versuch, setVersuch] = useState(0);
  const aktuell = stand.gebiet === gebiet ? stand : { gebiet, karte: gemerkteKarte(gebiet), fehler: false };
  useEffect(() => {
    if (aktuell.karte) return;
    let weg = false;
    ladeKarte(gebiet)
      .then((karte) => {
        if (!weg) setStand({ gebiet, karte, fehler: false });
      })
      .catch((err) => {
        if (!weg) setStand({ gebiet, karte: null, fehler: true });
        if (!isTransientNetworkError(err)) reportError(err, { action: "lade-gebietskarte", gebiet });
      });
    return () => {
      weg = true;
    };
  }, [gebiet, versuch]);
  return { ...aktuell, nochmal: () => setVersuch((v) => v + 1) };
}

export type WerkbankProps = {
  region: GebietKey;
  /** Kommunen des aktiven Gebiets. */
  kommunen: KommuneMitMitgliedern[];
  /** Alle Kommunen aller Gebiete, für Treffer in anderen Gebieten. */
  alleKommunen: readonly KommuneMitMitgliedern[];
  mitgliederVon: (top: string) => readonly string[];
  gebiet: Gebiet;
  wirkung: WirkungsIndex;
  gruppen: RegionGruppe[];
  schnellauswahl: SchnellauswahlGruppe[];
  archivText: (top: string) => string | null;
  summe: WirkungsSumme;
  gesamt: WirkungsSumme;
  leer: boolean;
  onKommune: (top: string, weg: GebietWeg) => void;
  onGemeinde: (top: string, m: string, weg: GebietWeg) => void;
  onNur: (top: string) => void;
  onGruppe: (titel: string, an: boolean) => void;
  onSchnell: (auswahl: string[] | "alle") => void;
  onKeine: () => void;
  /** Eine Kommune eines anderen Gebiets wurde gesucht: Wechsel erfragen. */
  onFremdGebiet: (g: GebietKey) => void;
  /** Gebiete, in denen die Suche gerade trifft (Übersichtskarte). */
  onFremdTreffer: (g: GebietKey[]) => void;
};

const zahl = (n: number) => n.toLocaleString("de-DE");
const schnitt = (n: number) => n.toLocaleString("de-DE", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

export default function GebietWerkbank(p: WerkbankProps) {
  const { region, kommunen, gebiet, mitgliederVon } = p;
  const { karte, fehler: karteFehlt, nochmal } = useKarte(region);
  const modell = useMemo(() => (karte ? verbindeKarte(karte, kommunen) : null), [karte, kommunen]);

  // Die Ansicht hängt am Konto, ohne Wahl ist es die Liste. Bis das Profil da
  // ist, steht nur der Platz: sonst zeigte ein Konto mit „Karte" kurz die Liste.
  const { gebietAnsicht, setzeGebietAnsicht, profilGeladen } = useAppChrome();
  const ansichtWahl = startAnsicht(gebietAnsicht);
  const wurzel = useRef<HTMLDivElement>(null);
  const listeRef = useRef<HTMLDivElement>(null);
  const [schmal, setSchmal] = useState(false);
  useEffect(() => {
    const el = wurzel.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSchmal(el.clientWidth > 0 && el.clientWidth < SCHMAL_PX));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const ansicht: Ansicht = schmal && ansichtWahl === "beides" ? "karte" : ansichtWahl;

  const [hover, setHoverRoh] = useState<{ k: string | null; quelle: "karte" | "liste" }>({ k: null, quelle: "liste" });
  const setHoverKarte = useCallback((k: string | null) => setHoverRoh({ k, quelle: "karte" }), []);
  const setHoverListe = useCallback((k: string | null) => setHoverRoh({ k, quelle: "liste" }), []);
  const [fokusWahl, setFokusWahl] = useState<string | null>(null);
  const [suche, setSuche] = useState("");
  const [schnellOffen, setSchnellOffen] = useState(false);
  const [dialog, setDialog] = useState<{ ziel: VorschlagZiel | null; weg: KommuneWunschWeg; vorname?: string } | null>(null);
  const [vorgeschlagen, setVorgeschlagen] = useState<Set<string>>(new Set());
  useEffect(() => setVorgeschlagen(leseVorgeschlagen()), []);

  // Gebiet gewechselt: Zoom, Suche und Überfahren gehören zum alten.
  useEffect(() => {
    setFokusWahl(null);
    setSuche("");
    setHoverRoh({ k: null, quelle: "liste" });
  }, [region]);

  // ---------------------------------------------------------------- Suche
  const ergebnis = useMemo(
    () => sucheImGebiet(suche, kommunen, modell?.vorschlag ?? []),
    [suche, kommunen, modell]
  );
  const fremd = useMemo<FremdTreffer[]>(() => sucheFremd(suche, p.alleKommunen, region), [suche, p.alleKommunen, region]);
  const { onFremdTreffer } = p;
  useEffect(() => {
    onFremdTreffer([...new Set(fremd.map((f) => f.gebiet))]);
  }, [fremd, onFremdTreffer]);
  const fokus = ergebnis.aktiv && ergebnis.fokus ? ergebnis.fokus : fokusWahl;
  const treffer = ergebnis.aktiv ? ergebnis.treffer : null;

  const sucheGeaendert = (q: string) => {
    setSuche(q);
    const e = sucheImGebiet(q, kommunen, modell?.vorschlag ?? []);
    const f = sucheFremd(q, p.alleKommunen, region);
    meldeGebietSuche(
      q,
      !q.trim() ? "geleert" : e.eigeneZahl > 0 ? "eigen" : e.vorschlag.length > 0 ? "nah" : f.length > 0 ? "fremd" : "keine"
    );
  };

  // ---------------------------------------------------------------- Zustand
  const zustand = useCallback(
    (top: string) => kommuneZustandAuswahl(top, mitgliederVon(top), gebiet),
    [mitgliederVon, gebiet]
  );
  const mitgliedAn = useCallback(
    (top: string, m: string) => gebiet === null || gebiet.has(top) || gebiet.has(gemeindeSchluessel(m)),
    [gebiet]
  );
  const dokumente = useCallback((k: string) => p.wirkung[k]?.dokumente ?? 0, [p.wirkung]);
  const topVon = useCallback(
    (k: string) => {
      if (!k.startsWith("gemeinde:")) return null;
      const name = k.slice("gemeinde:".length);
      return kommunen.find((x) => x.mitglieder.includes(name))?.top ?? null;
    },
    [kommunen]
  );

  const klick = (k: string, weg: GebietWeg) => {
    const top = topVon(k);
    if (top) p.onGemeinde(top, k.slice("gemeinde:".length), weg);
    else p.onKommune(k, weg);
  };
  const setzeFokus = (top: string | null) => {
    addBreadcrumb("action", "gebiet-karte-zoom", { kommune: top });
    setFokusWahl(top);
    if (ergebnis.aktiv && ergebnis.fokus) setSuche("");
    meldeGebietKarte(top ? "zoom" : "zoom_zurueck");
  };
  const oeffneVorschlag = (ziel: VorschlagZiel | null, weg: KommuneWunschWeg, vorname?: string) => {
    addBreadcrumb("action", "kommune-vorschlag-oeffnen", { weg, kommune: ziel?.name ?? null });
    setDialog({ ziel, weg, vorname });
  };

  // Überfahren auf der Karte holt die Zeile in den sichtbaren Teil der Liste.
  useEffect(() => {
    if (hover.quelle !== "karte" || !hover.k) return;
    const liste = listeRef.current;
    if (!liste || liste.scrollHeight <= liste.clientHeight) return;
    const zeile = liste.querySelector<HTMLElement>(`[data-k="${CSS.escape(hover.k)}"]`);
    if (!zeile) return;
    const lr = liste.getBoundingClientRect();
    const zr = zeile.getBoundingClientRect();
    if (zr.top < lr.top || zr.bottom > lr.bottom) liste.scrollTop += zr.top - lr.top - lr.height / 2;
  }, [hover]);

  // Schnellauswahl: außen klicken oder Esc schließt.
  const schnellRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!schnellOffen) return;
    const zu = (e: PointerEvent) => {
      if (!schnellRef.current?.contains(e.target as Node)) setSchnellOffen(false);
    };
    document.addEventListener("pointerdown", zu);
    return () => document.removeEventListener("pointerdown", zu);
  }, [schnellOffen]);

  const kreise = modell
    ? modell.kreise.map((k) => k.facette)
    : kommunen.map((k) => k.top).filter((t) => /^(Landkreis|Kreis) /.test(t));
  const gruppenOhneKreis = p.gruppen
    .map((g) => ({ ...g, kommunen: g.kommunen.filter((k) => !kreise.includes(k)) }))
    .filter((g) => g.kommunen.length > 0);

  const listenProps = {
    kreise,
    gruppen: gruppenOhneKreis,
    mitgliederVon,
    zustand,
    mitgliedAn,
    dokumente,
    hinweis: (top: string) => ohneVorlagenSatz(p.wirkung[top]) ?? null,
    archiv: p.archivText,
    hover: hover.k,
    onHover: setHoverListe,
    offen: fokus,
    onAufklappen: setzeFokus,
    treffer,
    einheitenMitTreffer: ergebnis.aktiv ? ergebnis.einheitenMitTreffer : null,
    onKommune: (top: string) => p.onKommune(top, "liste"),
    onGemeinde: (top: string, m: string) => p.onGemeinde(top, m, "liste"),
    onNur: p.onNur,
    onGruppe: p.onGruppe,
    vorschlag: modell?.vorschlag ?? [],
    vorgeschlagen,
    onVorschlag: (v: VorschlagZiel) => oeffneVorschlag(v, "liste"),
  };

  const ansichtWaehlen = (a: Ansicht) => {
    setzeGebietAnsicht(a);
    meldeGebietKarte("ansicht", { ansicht: a });
  };

  const sucheStatus = ergebnis.aktiv ? (
    <>
      {ergebnis.eigeneZahl > 0 ? (
        <>
          <b>{ergebnis.eigeneZahl} Treffer</b> in {GEBIETS_LABEL[region]}
        </>
      ) : (
        <>Kein Treffer in {GEBIETS_LABEL[region]}</>
      )}
      {ergebnis.vorschlag.length > 0 &&
        (ergebnis.vorschlag.length === 1
          ? `. ${ergebnis.vorschlag[0].name} ist noch nicht erfasst, du kannst es vorschlagen.`
          : `. ${ergebnis.vorschlag.length} noch nicht erfasst, zum Vorschlagen in der Liste.`)}
      {fremd.length === 1 && (
        <>
          . {fremd[0].name} liegt im Gebiet {GEBIETS_LABEL[fremd[0].gebiet]}:{" "}
          <button type="button" className="gk-linkknopf" onClick={() => p.onFremdGebiet(fremd[0].gebiet)}>
            Gebiet wechseln …
          </button>
        </>
      )}
      {fremd.length > 1 && `. ${fremd.length} in anderen Gebieten`}
    </>
  ) : null;

  const karteTeil = (gross: boolean) =>
    modell ? (
      <GebietKarte
        modell={modell}
        gross={gross}
        zustand={zustand}
        mitgliedAn={mitgliedAn}
        hover={hover.k}
        onHover={setHoverKarte}
        fokus={fokus}
        onFokus={setzeFokus}
        treffer={treffer}
        vorgeschlagen={vorgeschlagen}
        onKlick={(k) => klick(k, k === fokus || kreise.includes(k) || k.startsWith("gemeinde:") && !modell.topVon.has(k) ? "leiste" : "karte")}
        onVorschlag={(v) => oeffneVorschlag(v, v ? "karte" : "karte_knopf")}
        dokumente={dokumente}
      />
    ) : (
      <div className="gk-karte-zustand" role="status">
        {karteFehlt ? (
          <>
            <p>Die Karte konnte nicht geladen werden. Die Liste funktioniert weiter.</p>
            <button type="button" className="btn btn-sm" onClick={nochmal}>
              Noch einmal versuchen
            </button>
          </>
        ) : (
          <p>Karte wird geladen …</p>
        )}
      </div>
    );

  return (
    <div className="gk-werkbank" ref={wurzel}>
      <div className="gk-leiste">
        <div className="gk-suchblock">
          <label className="fl-suche">
            <Search className="ic" aria-hidden="true" />
            <span className="visually-hidden">Kommune suchen</span>
            <input
              type="search"
              placeholder="Kommune suchen"
              autoComplete="off"
              spellCheck={false}
              enterKeyHint="search"
              value={suche}
              onChange={(e) => sucheGeaendert(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape" && suche) {
                  // Erst die Suche leeren, dann erst schließt Esc das Fenster.
                  e.stopPropagation();
                  e.nativeEvent.stopImmediatePropagation();
                  sucheGeaendert("");
                }
              }}
            />
          </label>
          <p className="gk-suchstatus" role="status">
            {sucheStatus}
          </p>
        </div>
        <div className="fl-wrap gk-schnell" ref={schnellRef}>
          <button
            type="button"
            className={`fl-knopf${schnellOffen ? " is-offen" : ""}`}
            aria-expanded={schnellOffen}
            onClick={() => setSchnellOffen((o) => !o)}
            onKeyDown={(e) => {
              if (e.key === "Escape" && schnellOffen) {
                e.stopPropagation();
                e.nativeEvent.stopImmediatePropagation();
                setSchnellOffen(false);
              }
            }}
          >
            <span className="fl-label">Schnellauswahl</span>
            <ChevronDown className="ic fl-pfeil" aria-hidden="true" />
          </button>
          {schnellOffen && (
            <div
              className="fl-fenster gk-schnell-fenster"
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  e.stopPropagation();
                  e.nativeEvent.stopImmediatePropagation();
                  setSchnellOffen(false);
                }
              }}
            >
              <div className="gk-schnell-chips">
                {p.schnellauswahl.map((s) => (
                  <button
                    key={s.titel}
                    type="button"
                    className="sw-chip"
                    onClick={() => {
                      p.onSchnell(s.kommunen);
                      setSchnellOffen(false);
                    }}
                  >
                    {s.titel}
                  </button>
                ))}
                <button
                  type="button"
                  className="sw-chip"
                  disabled={p.leer}
                  onClick={() => {
                    p.onKeine();
                    setSchnellOffen(false);
                  }}
                >
                  Keine
                </button>
              </div>
            </div>
          )}
        </div>
        <div className="gk-ansicht" role="group" aria-label="Ansicht">
          {!schmal && (
            <button type="button" aria-pressed={profilGeladen && ansicht === "beides"} onClick={() => ansichtWaehlen("beides")}>
              <Columns2 className="ic" aria-hidden="true" />
              Karte und Liste
            </button>
          )}
          <button type="button" aria-pressed={profilGeladen && ansicht === "karte"} onClick={() => ansichtWaehlen("karte")}>
            <KarteIcon className="ic" aria-hidden="true" />
            Karte
          </button>
          <button type="button" aria-pressed={profilGeladen && ansicht === "liste"} onClick={() => ansichtWaehlen("liste")}>
            <List className="ic" aria-hidden="true" />
            Liste
          </button>
        </div>
      </div>

      {!profilGeladen ? (
        <div className="gk-koerper is-wartet" aria-busy="true" />
      ) : (
        <div className={`gk-koerper is-${ansicht}`}>
          {ansicht !== "karte" && (
            <div className="gk-liste" ref={listeRef}>
              <GebietListe breit={ansicht === "liste"} {...listenProps} />
              {fremd.length > 0 && (
                <div className="gk-andere">
                  <h2>In anderen Gebieten</h2>
                  {fremd.map((f) => (
                    <div className="gk-anders" key={`${f.gebiet}-${f.name}`}>
                      <span className="gk-anders-name">
                        <b>{f.name}</b>
                        <span>
                          {f.art} · Gebiet {GEBIETS_LABEL[f.gebiet]}
                        </span>
                      </span>
                      <button type="button" className="btn btn-sm" onClick={() => p.onFremdGebiet(f.gebiet)}>
                        Gebiet wechseln …
                      </button>
                    </div>
                  ))}
                </div>
              )}
              {ergebnis.aktiv && ergebnis.treffer.size === 0 && fremd.length === 0 && (
                <p className="gk-leer">
                  Keine Kommune passt zu „{suche.trim()}“.{" "}
                  <button type="button" className="gk-linkknopf" onClick={() => oeffneVorschlag(null, "liste", suche.trim())}>
                    Kommune vorschlagen
                  </button>
                </p>
              )}
            </div>
          )}
          {(ansicht !== "liste" || !schmal) && (
            <div className="gk-kartenteil">{karteTeil(ansicht !== "liste")}</div>
          )}
        </div>
      )}

      <div className="gk-wirkung">
        <span className="gk-w-titel">Was das bewirkt</span>
        <div className="gk-w">
          <b className="gk-w-n">{zahl(p.summe.kommunen)}</b>
          <span className="gk-w-l">
            {staedteWort(p.summe.kommunen)} in deinem Gebiet
            <span className="gk-w-sub">
              von {zahl(p.gesamt.kommunen)} erfassten in {GEBIETS_LABEL[region]}
            </span>
          </span>
        </div>
        <div className="gk-w">
          <b className="gk-w-n">{zahl(p.summe.dokumente)}</b>
          <span className="gk-w-l">
            Vorlagen der letzten 12 Monate
            <span className="gk-w-sub">über alle wären es {zahl(p.gesamt.dokumente)}</span>
          </span>
        </div>
        <div className="gk-w">
          <b className="gk-w-n">{schnitt(p.summe.proTag)}</b>
          <span className="gk-w-l">neue Vorlagen pro Tag im Schnitt</span>
        </div>
        <div className="gk-w">
          <b className="gk-w-n">{zahl(p.summe.gremien)}</b>
          <span className="gk-w-l">Gremien mit Sitzungskalender</span>
        </div>
      </div>

      {dialog && (
        <KommuneVorschlagDialog
          ziel={dialog.ziel}
          vorname={dialog.vorname}
          weg={dialog.weg}
          schonVorgeschlagen={!!dialog.ziel && vorgeschlagen.has(dialog.ziel.schluessel)}
          gebietLabel={GEBIETS_LABEL[region]}
          onGesendet={(ziel) => {
            if (!ziel) return;
            const next = new Set(vorgeschlagen).add(ziel.schluessel);
            setVorgeschlagen(next);
            merkeVorgeschlagen(next);
          }}
          onClose={() => setDialog(null)}
        />
      )}
    </div>
  );
}
