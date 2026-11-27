"use client";
// analytics: Kartenhülle, Auswahl, Zoom und Vorschlag meldet GebietWerkbank bzw. gebiet-client

// Die Umrisskarte eines Gebiets im Fenster „Mein Gebiet" (Entwurf
// mockups/regionswahl-varianten.html, Variante 2). Ein Klick auf eine Fläche
// wählt die Stadt, Samtgemeinde oder das Amt als Ganzes, die Pille
// „4 Gemeinden" zoomt hinein und zeigt die Mitgliedsgemeinden einzeln.
// Graue Flächen sind nicht erfasst; ein Klick darauf öffnet „Kommune
// vorschlagen".
//
// Drei Dinge, die man dem Code nicht ansieht:
// - Die Kreisebene (Kreistag) ist geografisch dieselbe Fläche wie alle Gemeinden
//   zusammen und deshalb NIE Klickfläche, sondern ein Schalter in der Leiste
//   plus ein Rand um den Kreis.
// - Die Fahrt zwischen zwei Ausschnitten setzt `viewBox` direkt am SVG (je
//   Frame ein Attribut, kein React-Render). Erst am Ziel rechnet React die
//   Beschriftungen neu; währenddessen sind sie ausgeblendet.
// - Pixel ↔ Karte: Breite und Höhe misst `clientWidth` in Layout-Pixeln, der
//   Zeiger kommt in Fenster-Pixeln und wird durch `aktuellerZoom()` geteilt
//   (Textgröße, lib/darstellung).

import { useCallback, useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Check, ChevronDown, ChevronLeft, Landmark, MapPinPlus } from "lucide-react";
import type { Box, KartenEinheit, KartenModell, VorschlagZiel } from "@/lib/karten";
import { passend, vereinigeBoxen, zwischen, type ViewBox } from "@/lib/karte-ansicht";
import { platziereLabels, type LabelKandidat } from "@/lib/karte-labels";
import { aktuellerZoom } from "@/lib/darstellung";
import type { KommuneZustand } from "@/lib/preferences";

const FAHRT_MS = 420;
/** Unter dieser Kantenlänge (px) bekommt eine Fläche einen Punkt als Klickziel. */
const KLEIN_PX = 22;

export type KartenProps = {
  modell: KartenModell;
  /** Mit Leiste, Legende und Beschriftung (sonst die kleine Karte neben den Kacheln). */
  gross: boolean;
  zustand: (top: string) => KommuneZustand;
  mitgliedAn: (top: string, mitglied: string) => boolean;
  hover: string | null;
  onHover: (k: string | null) => void;
  fokus: string | null;
  onFokus: (top: string | null) => void;
  /** Suchtreffer (Schlüssel), `null` ohne Suche. */
  treffer: ReadonlySet<string> | null;
  vorgeschlagen: ReadonlySet<string>;
  onKlick: (k: string) => void;
  onVorschlag: (ziel: VorschlagZiel | null) => void;
  dokumente: (k: string) => number;
};

type Ziel = {
  schluessel: string;
  name: string;
  /** Kleine Zeile über dem Namen („Samtgemeinde"). */
  art: string;
  label: [number, number];
  bbox: Box;
  mitglied: boolean;
  top: string;
};

function kurz(name: string): string {
  return name.replace(/^(Samtgemeinde|Amt|Stadt|Gemeinde|Verwaltungsgemeinschaft) /, "");
}
function artVon(e: KartenEinheit): string {
  if (e.typ === "samtgemeinde") return "Samtgemeinde";
  if (e.typ === "amt") return "Amt";
  if (e.typ === "verwaltungsgemeinschaft") return "Verwaltungsgemeinschaft";
  return "";
}
const zahl = (n: number) => n.toLocaleString("de-DE");
const zustandText = (z: KommuneZustand) =>
  z === "an" ? "gewählt" : z === "teilweise" ? "teilweise gewählt" : "nicht gewählt";
const ruhig = () =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

export default function GebietKarte(p: KartenProps) {
  const { modell, gross, fokus, hover, treffer } = p;
  const uid = useId().replace(/:/g, "");
  const flaecheRef = useRef<HTMLDivElement>(null);
  const svgRef = useRef<SVGSVGElement>(null);
  const [groesse, setGroesse] = useState({ breite: 0, hoehe: 0 });
  const [vb, setVb] = useState<ViewBox | null>(null);
  const [faehrt, setFaehrt] = useState(false);
  const vbRef = useRef<ViewBox | null>(null);
  const rafRef = useRef(0);
  const [tip, setTip] = useState<{ k: string; x: number; y: number } | null>(null);
  const [tabHalt, setTabHalt] = useState<string | null>(null);

  const fokusEinheit = fokus ? modell.einheiten.find((e) => e.facette === fokus) ?? null : null;

  // ---------------------------------------------------------------- Ziele
  const ziele = useMemo<Ziel[]>(() => {
    const aus: Ziel[] = [];
    for (const e of modell.einheiten) {
      aus.push({
        schluessel: e.facette,
        name: kurz(e.facette),
        art: artVon(e),
        label: e.flaeche.label,
        bbox: e.flaeche.bbox,
        mitglied: false,
        top: e.facette,
      });
      for (const m of e.mitglieder) {
        if (!m.flaeche || !m.erfasst) continue;
        aus.push({
          schluessel: m.schluessel,
          name: kurz(m.name),
          art: "",
          label: m.flaeche.label,
          bbox: m.flaeche.bbox,
          mitglied: true,
          top: e.facette,
        });
      }
    }
    return aus;
  }, [modell]);
  const vorschlagVon = useMemo(
    () => new Map(modell.vorschlag.map((v) => [v.schluessel, v])),
    [modell]
  );

  // ---------------------------------------------------------------- Ausschnitt
  const gebietBox = useMemo(
    () =>
      vereinigeBoxen([...modell.einheiten, ...modell.kreise].map((e) => e.flaeche.bbox)) ??
      ([0, 0, modell.karte.breite, modell.karte.hoehe] as Box),
    [modell]
  );
  const zielBox = useMemo<{ box: Box; pad: number }>(() => {
    if (fokusEinheit) return { box: fokusEinheit.flaeche.bbox, pad: 0.12 };
    if (treffer && treffer.size > 0) {
      const boxen: Box[] = [];
      for (const k of treffer) {
        const z = ziele.find((x) => x.schluessel === k);
        const v = vorschlagVon.get(k);
        if (z) boxen.push(z.bbox);
        else if (v) boxen.push(v.flaeche.bbox);
      }
      const b = vereinigeBoxen(boxen);
      if (b) return { box: b, pad: 0.6 };
    }
    return { box: gebietBox, pad: 0.04 };
  }, [fokusEinheit, treffer, ziele, vorschlagVon, gebietBox]);

  const rand = useMemo(
    () =>
      gross
        ? { oben: 10, rechts: 10, unten: groesse.breite < 520 ? 70 : 46, links: 10 }
        : { oben: 6, rechts: 6, unten: 6, links: 6 },
    [gross, groesse.breite]
  );

  useLayoutEffect(() => {
    const el = flaecheRef.current;
    if (!el) return;
    const miss = () => setGroesse({ breite: el.clientWidth, hoehe: el.clientHeight });
    miss();
    const ro = new ResizeObserver(miss);
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const setzeAttribut = (v: ViewBox) => {
    vbRef.current = v;
    svgRef.current?.setAttribute("viewBox", v.map((x) => x.toFixed(1)).join(" "));
  };

  // Fahrt zum Ziel: beim ersten Mal und bei einer neuen Fenstergröße sofort.
  const letzteGroesse = useRef("");
  useEffect(() => {
    if (!groesse.breite || !groesse.hoehe) return;
    const ziel = passend(zielBox.box, { ...groesse, rand }, zielBox.pad);
    const groessenSchluessel = `${groesse.breite}x${groesse.hoehe}`;
    const sofort = !vbRef.current || letzteGroesse.current !== groessenSchluessel || ruhig();
    letzteGroesse.current = groessenSchluessel;
    cancelAnimationFrame(rafRef.current);
    if (sofort) {
      setzeAttribut(ziel);
      setVb(ziel);
      setFaehrt(false);
      return;
    }
    const start = vbRef.current!;
    const t0 = performance.now();
    setFaehrt(true);
    const ankommen = () => {
      cancelAnimationFrame(rafRef.current);
      setzeAttribut(ziel);
      setVb(ziel);
      setFaehrt(false);
    };
    const schritt = (t: number) => {
      const anteil = Math.min(1, (t - t0) / FAHRT_MS);
      setzeAttribut(zwischen(start, ziel, anteil));
      if (anteil < 1) rafRef.current = requestAnimationFrame(schritt);
      else ankommen();
    };
    rafRef.current = requestAnimationFrame(schritt);
    // Ein Frame, der nie kommt (Tab im Hintergrund, Fenster gerade erst
    // eingeblendet), darf die Beschriftung nicht dauerhaft verstecken.
    const notfall = window.setTimeout(ankommen, FAHRT_MS + 120);
    return () => {
      cancelAnimationFrame(rafRef.current);
      window.clearTimeout(notfall);
      // Abgebrochene Fahrt: dort stehen bleiben, wo sie gerade ist, und die
      // Beschriftung wieder zeigen. Die nächste Fahrt startet von hier.
      if (vbRef.current) setVb(vbRef.current);
      setFaehrt(false);
    };
  }, [zielBox, groesse, rand]);

  const s = vb && groesse.breite ? groesse.breite / vb[2] : 0;
  const zuPx = useCallback(
    (pt: [number, number]): [number, number] =>
      vb ? [(pt[0] - vb[0]) * s, (pt[1] - vb[1]) * s] : [0, 0],
    [vb, s]
  );

  // ---------------------------------------------------------------- Sichtbares
  const sichtbar = (z: Ziel) => (fokus ? z.mitglied && z.top === fokus : !z.mitglied);
  const istTreffer = (k: string) => treffer?.has(k) ?? false;
  const gedimmt = (z: Ziel) => {
    if (!treffer || treffer.size === 0) return false;
    if (istTreffer(z.schluessel)) return false;
    // Eine Kommune, in der ein Mitglied trifft, bleibt hell.
    if (!z.mitglied) return !ziele.some((x) => x.mitglied && x.top === z.schluessel && istTreffer(x.schluessel));
    return true;
  };
  const zustandVon = (z: Ziel): KommuneZustand =>
    z.mitglied ? (p.mitgliedAn(z.top, nameAusSchluessel(z.schluessel)) ? "an" : "aus") : p.zustand(z.schluessel);

  // Beschriftung, Punkte für kleine Flächen, Pillen „N Gemeinden"
  const anzeige = useMemo(() => {
    if (!vb || !s || !gross) return { labels: new Set<string>(), punkte: [] as Ziel[], pillen: [] as Ziel[] };
    const punkte: Ziel[] = [];
    const belegt: [number, number, number, number][] = [];
    const kandidaten: LabelKandidat[] = [];
    for (const z of ziele) {
      if (!sichtbar(z)) continue;
      const [x, y] = zuPx(z.label);
      const bw = (z.bbox[2] - z.bbox[0]) * s;
      const bh = (z.bbox[3] - z.bbox[1]) * s;
      if (Math.max(bw, bh) < KLEIN_PX) {
        // Auf schmaler Karte wären fast alle Flächen „klein": dann keine Punkte,
        // sie lägen als Haufen übereinander; die Liste ist dort der bessere Weg.
        if (groesse.breite >= 520 && x > -20 && y > -20 && x < groesse.breite + 20 && y < groesse.hoehe + 20) {
          punkte.push(z);
          belegt.push([x - 13, y - 13, x + 13, y + 13]);
        }
        continue;
      }
      const lw = z.name.length * 6.8 + 6;
      const lh = z.art ? 28 : 15;
      const erzwungen = hover === z.schluessel || istTreffer(z.schluessel);
      if (!erzwungen && (bw < lw * 0.9 || bh < lh + 2)) continue;
      kandidaten.push({
        schluessel: z.schluessel,
        x,
        y,
        breite: lw,
        hoehe: lh,
        rang: bw * bh,
        immer: erzwungen,
      });
    }
    // Nicht erfasste Kommunen: Name nur beim Überfahren, als Treffer oder vorgeschlagen.
    for (const v of modell.vorschlag) {
      const wichtig = hover === v.schluessel || istTreffer(v.schluessel) || p.vorgeschlagen.has(v.schluessel);
      if (!wichtig) continue;
      const [x, y] = zuPx(v.flaeche.label);
      kandidaten.push({ schluessel: v.schluessel, x, y, breite: v.name.length * 6 + 6, hoehe: 14, rang: 1, immer: true });
    }
    const labels = platziereLabels(kandidaten, groesse, belegt);
    const pillen = fokus || (treffer && treffer.size > 0)
      ? []
      : ziele.filter((z) => {
          if (z.mitglied || !labels.has(z.schluessel)) return false;
          const e = modell.einheiten.find((x) => x.facette === z.schluessel);
          const n = e ? e.mitglieder.filter((m) => !m.verwaltung && m.erfasst).length : 0;
          const bw = (z.bbox[2] - z.bbox[0]) * s;
          const bh = (z.bbox[3] - z.bbox[1]) * s;
          return n > 0 && bh >= 70 && bw >= 90;
        });
    return { labels, punkte, pillen };
  }, [vb, s, gross, ziele, fokus, hover, treffer, p.vorgeschlagen, modell, groesse, zuPx]);

  // ---------------------------------------------------------------- Ereignisse
  const zeigeTip = (k: string, e?: React.PointerEvent | React.FocusEvent) => {
    const el = flaecheRef.current;
    if (!el) return;
    if (e && "clientX" in e) {
      const r = el.getBoundingClientRect();
      const zoom = aktuellerZoom();
      setTip({ k, x: (e.clientX - r.left) / zoom, y: (e.clientY - r.top) / zoom });
    } else {
      const z = ziele.find((x) => x.schluessel === k);
      const pt = z ? zuPx(z.label) : vorschlagVon.get(k) ? zuPx(vorschlagVon.get(k)!.flaeche.label) : null;
      if (pt) setTip({ k, x: pt[0], y: pt[1] });
    }
  };
  const ueber = (k: string) => (e: React.PointerEvent) => {
    p.onHover(k);
    zeigeTip(k, e);
  };
  const weg = () => {
    p.onHover(null);
    setTip(null);
  };
  const bewege = (e: React.PointerEvent) => {
    if (!tip) return;
    const el = flaecheRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const zoom = aktuellerZoom();
    setTip({ ...tip, x: (e.clientX - r.left) / zoom, y: (e.clientY - r.top) / zoom });
  };

  // Tastatur: das SVG ist ein Tab-Halt, Pfeiltasten wandern über die sichtbaren
  // Flächen, Leertaste und Enter wählen (Roving-Tabindex).
  const fokusbare = ziele.filter(sichtbar);
  const halt = tabHalt && fokusbare.some((z) => z.schluessel === tabHalt) ? tabHalt : fokusbare[0]?.schluessel ?? null;
  const taste = (e: React.KeyboardEvent<SVGSVGElement>) => {
    const aktiv = (document.activeElement as Element | null)?.getAttribute("data-k");
    const i = fokusbare.findIndex((z) => z.schluessel === aktiv);
    let n: number | null = null;
    if (e.key === "ArrowRight" || e.key === "ArrowDown") n = (i + 1) % fokusbare.length;
    else if (e.key === "ArrowLeft" || e.key === "ArrowUp") n = (i - 1 + fokusbare.length) % fokusbare.length;
    else if (e.key === "Home") n = 0;
    else if (e.key === "End") n = fokusbare.length - 1;
    else if ((e.key === " " || e.key === "Enter") && i >= 0) {
      e.preventDefault();
      p.onKlick(fokusbare[i].schluessel);
      return;
    } else if (e.key === "Escape" && fokus) {
      // Erst aus der Samtgemeinde heraus, dann erst schließt Esc das Fenster.
      e.preventDefault();
      e.stopPropagation();
      e.nativeEvent.stopImmediatePropagation();
      p.onFokus(null);
      return;
    }
    if (n === null || fokusbare.length === 0) return;
    e.preventDefault();
    const ziel = fokusbare[n].schluessel;
    setTabHalt(ziel);
    const el = svgRef.current?.querySelector<SVGElement>(`[data-k="${CSS.escape(ziel)}"]`);
    el?.focus();
  };

  // ---------------------------------------------------------------- Zeichnen
  const id = (k: string) => `${uid}-${k.replace(/[^a-zA-Z0-9]/g, "_")}`;
  const muster = `${uid}-teil`;
  const vMuster = `${uid}-vs`;
  const mu = s ? 9 / s : 9;
  const vm = s ? 7 / s : 7;

  const flaeche = (z: Ziel, d: string) => {
    const zs = zustandVon(z);
    const klasse = [
      "gk-fl",
      `is-${zs}`,
      gedimmt(z) && "is-gedimmt",
      hover === z.schluessel && "is-hover",
    ]
      .filter(Boolean)
      .join(" ");
    return (
      <path
        key={z.schluessel}
        id={id(z.schluessel)}
        d={d}
        className={klasse}
        data-k={z.schluessel}
        role="button"
        tabIndex={halt === z.schluessel ? 0 : -1}
        aria-pressed={zs === "an" ? true : zs === "teilweise" ? "mixed" : false}
        aria-label={`${z.mitglied ? `${z.name} in ${z.top}` : z.top}, ${zustandText(zs)}`}
        vectorEffect="non-scaling-stroke"
        onPointerEnter={ueber(z.schluessel)}
        onPointerLeave={weg}
        onFocus={(e) => {
          p.onHover(z.schluessel);
          zeigeTip(z.schluessel, e);
        }}
        onBlur={weg}
        onClick={() => {
          setTabHalt(z.schluessel);
          p.onKlick(z.schluessel);
        }}
      />
    );
  };

  const vorschlagFlaeche = (v: VorschlagZiel) => (
    <path
      key={v.schluessel}
      id={id(v.schluessel)}
      d={v.flaeche.d}
      className={[
        "gk-nah",
        p.vorgeschlagen.has(v.schluessel) && "is-vorgeschlagen",
        hover === v.schluessel && "is-hover",
        istTreffer(v.schluessel) && "is-treffer",
      ]
        .filter(Boolean)
        .join(" ")}
      data-k={v.schluessel}
      vectorEffect="non-scaling-stroke"
      onPointerEnter={ueber(v.schluessel)}
      onPointerLeave={weg}
      onClick={() => p.onVorschlag(v)}
    />
  );

  const einheitPfad = new Map(modell.einheiten.map((e) => [e.facette, e]));
  const mitgliedVorschlag = new Set(
    modell.einheiten.flatMap((e) => e.mitglieder.map((m) => m.vorschlag).filter(Boolean) as string[])
  );
  const ringe = [...new Set([...(treffer ?? []), ...(hover ? [hover] : [])])].filter((k) => {
    const z = ziele.find((x) => x.schluessel === k);
    if (z) return sichtbar(z) || (!fokus && z.mitglied);
    return vorschlagVon.has(k);
  });
  // Eigene Pfade statt <use>: ein <use> klont auch den tabIndex der Fläche,
  // und Tab landete auf dem unsichtbaren Klon.
  const ringPfad = (k: string): string | undefined => {
    const z = ziele.find((x) => x.schluessel === k);
    if (!z) return vorschlagVon.get(k)?.flaeche.d;
    const einheit = einheitPfad.get(z.top);
    // Ein Mitglied ohne Zoom: den Ring um seine Kommune ziehen.
    if (!z.mitglied || !fokus) return einheit?.flaeche.d;
    return einheit?.mitglieder.find((m) => m.schluessel === k)?.flaeche?.d;
  };

  const tipInhalt = tip ? beschreibe(tip.k) : null;
  function beschreibe(k: string): React.ReactNode {
    const v = vorschlagVon.get(k);
    if (v) {
      return (
        <span className="gk-tip-satz">
          <strong>{v.name}</strong>, {v.unter}: noch nicht erfasst,{" "}
          {p.vorgeschlagen.has(k) ? "schon von dir vorgeschlagen" : "anklicken zum Vorschlagen"}
        </span>
      );
    }
    const z = ziele.find((x) => x.schluessel === k);
    if (!z) return null;
    const zs = zustandVon(z);
    const e = einheitPfad.get(z.top);
    const n = !z.mitglied && e ? e.mitglieder.filter((m) => !m.verwaltung && m.erfasst).length : 0;
    return (
      <>
        <b>{z.mitglied ? z.name : z.top}</b>
        {z.mitglied ? `in ${z.top} · ` : z.art ? `${z.art} · ` : ""}
        {zahl(p.dokumente(k))} Vorlagen{n > 0 ? ` · ${n} Gemeinden` : ""}
        <span className="gk-tip-hand">
          {zustandText(zs)} · {zs === "an" ? "Klick wählt ab" : "Klick wählt"}
        </span>
      </>
    );
  }

  const kreis = modell.kreise;
  const fokusVerwaltung = fokusEinheit?.mitglieder.find((m) => m.verwaltung) ?? null;
  // Mitglieder ohne Fläche auf dieser Karte (ein Mitglied liegt in einem fernen Kreis): als
  // Schalter in der Leiste, sonst wären sie hier nicht wählbar.
  const fokusOhneFlaeche = fokusEinheit
    ? fokusEinheit.mitglieder.filter((m) => m.erfasst && !m.verwaltung && !m.flaeche)
    : [];
  const fokusWaehlbar = fokusEinheit ? fokusEinheit.mitglieder.filter((m) => m.erfasst) : [];
  const fokusGewaehlt = fokusEinheit
    ? fokusWaehlbar.filter((m) => p.mitgliedAn(fokusEinheit.facette, m.name)).length
    : 0;

  return (
    <div className={`gk-karte${gross ? "" : " gk-karte-klein"}`}>
      {gross && (
        <div className="gk-karte-leiste">
          {fokusEinheit ? (
            <>
              <button type="button" className="btn btn-sm" onClick={() => p.onFokus(null)}>
                <ChevronLeft className="ic" aria-hidden="true" />
                Ganzes Gebiet
              </button>
              <span className="gk-fokus-titel">
                <b>{fokusEinheit.facette}</b> · {fokusGewaehlt} von {fokusWaehlbar.length} gewählt
              </span>
            </>
          ) : (
            <span className="gk-karte-hilfe">Klick auf eine Fläche wählt sie, ein zweiter Klick wählt sie ab.</span>
          )}
          <span className="gk-karte-rechts">
            <button type="button" className="btn btn-sm" onClick={() => p.onVorschlag(null)}>
              <MapPinPlus className="ic" aria-hidden="true" />
              Kommune vorschlagen
            </button>
            {fokusEinheit && fokusVerwaltung && (
              <Schalter
                an={p.mitgliedAn(fokusEinheit.facette, fokusVerwaltung.name)}
                hover={hover === fokusVerwaltung.schluessel}
                onHover={(an) => p.onHover(an ? fokusVerwaltung.schluessel : null)}
                onKlick={() => p.onKlick(fokusVerwaltung.schluessel)}
              >
                {fokusEinheit.typ === "amt" ? "Amt (Verwaltung)" : "Samtgemeinde (Verwaltung)"}
                <span className="gk-chip-zusatz">ohne eigene Fläche</span>
              </Schalter>
            )}
            {fokusEinheit &&
              fokusOhneFlaeche.map((m) => (
                <Schalter
                  key={m.schluessel}
                  an={p.mitgliedAn(fokusEinheit.facette, m.name)}
                  hover={hover === m.schluessel}
                  onHover={(an) => p.onHover(an ? m.schluessel : null)}
                  onKlick={() => p.onKlick(m.schluessel)}
                >
                  {m.name}
                  <span className="gk-chip-zusatz">
                    {m.ausserhalb ? `liegt im ${m.ausserhalb}` : "nicht auf der Karte"}
                  </span>
                </Schalter>
              ))}
            {kreis.map((k) => (
              <Schalter
                key={k.facette}
                an={p.zustand(k.facette) === "an"}
                hover={hover === k.facette}
                onHover={(an) => p.onHover(an ? k.facette : null)}
                onKlick={() => p.onKlick(k.facette)}
              >
                <Landmark className="ic" aria-hidden="true" />
                {k.facette}
                <span className="gk-chip-zusatz">Kreisebene</span>
              </Schalter>
            ))}
          </span>
        </div>
      )}
      <div className="gk-flaeche" ref={flaecheRef} onPointerMove={bewege}>
        <svg
          ref={svgRef}
          className="gk-svg"
          role="group"
          aria-label={`Karte. Pfeiltasten wandern von Fläche zu Fläche, Leertaste wählt.`}
          preserveAspectRatio="none"
          onKeyDown={taste}
          style={{ ["--gk-muster" as string]: `url(#${muster})`, ["--gk-vs" as string]: `url(#${vMuster})` }}
        >
          <defs>
            <pattern id={muster} patternUnits="userSpaceOnUse" width={mu} height={mu} patternTransform="rotate(45)">
              <rect className="gk-mu-grund" width={mu} height={mu} />
              <rect className="gk-mu-strich" width={mu * 0.36} height={mu} />
            </pattern>
            <pattern id={vMuster} patternUnits="userSpaceOnUse" width={vm} height={vm}>
              <rect className="gk-vm-grund" width={vm} height={vm} />
              <circle className="gk-vm-punkt" cx={vm / 2} cy={vm / 2} r={vm * 0.19} />
            </pattern>
          </defs>
          <g>
            {modell.karte.umgebung.map((u, i) => (
              <path key={i} className="gk-grund" d={u.d} vectorEffect="non-scaling-stroke" />
            ))}
          </g>
          <g>{modell.vorschlag.filter((v) => !mitgliedVorschlag.has(v.schluessel)).map(vorschlagFlaeche)}</g>
          <g>
            {ziele
              .filter((z) => !z.mitglied && z.top !== fokus)
              .map((z) => flaeche(z, einheitPfad.get(z.top)!.flaeche.d))}
          </g>
          {/* Grenzen der Mitgliedsgemeinden als feine Linien, solange nicht hineingezoomt ist */}
          {!fokus && (
            <g className="gk-innen">
              {modell.einheiten.flatMap((e) =>
                e.mitglieder
                  .filter((m) => m.flaeche)
                  .map((m) => (
                    <path key={`${e.facette}|${m.name}`} d={m.flaeche!.d} className="gk-innenlinie" vectorEffect="non-scaling-stroke" />
                  ))
              )}
            </g>
          )}
          {fokusEinheit && (
            <g>
              {ziele.filter((z) => z.mitglied && z.top === fokus).map((z) => {
                const m = fokusEinheit.mitglieder.find((x) => x.schluessel === z.schluessel)!;
                return flaeche(z, m.flaeche!.d);
              })}
              {fokusEinheit.mitglieder
                .filter((m) => m.vorschlag && m.flaeche)
                .map((m) => vorschlagFlaeche(vorschlagVon.get(m.vorschlag!)!))}
            </g>
          )}
          {kreis.map((k) => {
            const an = p.zustand(k.facette) === "an";
            const h = hover === k.facette;
            return (
              <g key={k.facette} className="gk-kreis">
                <path d={k.flaeche.d} className={`gk-kreishalo${an ? " is-an" : ""}${h ? " is-hover" : ""}`} vectorEffect="non-scaling-stroke" />
                <path d={k.flaeche.d} className={`gk-kreisrand${an ? " is-an" : ""}${h ? " is-hover" : ""}`} vectorEffect="non-scaling-stroke" />
              </g>
            );
          })}
          <g className="gk-ringe">
            {ringe.map((k) => {
              const d = ringPfad(k);
              return d ? (
                <g key={k}>
                  <path d={d} className="gk-ring-a" vectorEffect="non-scaling-stroke" />
                  <path d={d} className="gk-ring-b" vectorEffect="non-scaling-stroke" />
                </g>
              ) : null;
            })}
          </g>
        </svg>

        {gross && vb && (
          <div className={`gk-ebene${faehrt ? " is-faehrt" : ""}`}>
            {ziele.filter((z) => anzeige.labels.has(z.schluessel)).map((z) => {
              const [x, y] = zuPx(z.label);
              const zs = zustandVon(z);
              return (
                <span
                  key={z.schluessel}
                  className={`gk-lab is-${zs}${gedimmt(z) ? " is-gedimmt" : ""}`}
                  style={{ transform: `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)` }}
                >
                  {z.art && <small>{z.art}</small>}
                  {z.name}
                </span>
              );
            })}
            {modell.vorschlag.filter((v) => anzeige.labels.has(v.schluessel)).map((v) => {
              const [x, y] = zuPx(v.flaeche.label);
              const vor = p.vorgeschlagen.has(v.schluessel);
              return (
                <span
                  key={v.schluessel}
                  className={`gk-lab gk-lab-nah${vor ? " is-vorgeschlagen" : ""}`}
                  style={{ transform: `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)` }}
                >
                  {v.name}
                  {vor && (
                    <span className="gk-tag">
                      <Check className="ic" aria-hidden="true" />
                      vorgeschlagen
                    </span>
                  )}
                </span>
              );
            })}
            {anzeige.punkte.map((z) => {
              const [x, y] = zuPx(z.label);
              const zs = zustandVon(z);
              return (
                <button
                  key={z.schluessel}
                  type="button"
                  tabIndex={-1}
                  className={`gk-punkt is-${zs}${hover === z.schluessel ? " is-hover" : ""}${gedimmt(z) ? " is-gedimmt" : ""}`}
                  aria-label={`${z.name}, ${zustandText(zs)}`}
                  style={{ transform: `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) translate(-50%, -50%)` }}
                  onPointerEnter={ueber(z.schluessel)}
                  onPointerLeave={weg}
                  onClick={() => p.onKlick(z.schluessel)}
                />
              );
            })}
            {anzeige.pillen.map((z) => {
              const [x, y] = zuPx(z.label);
              const n = einheitPfad.get(z.schluessel)!.mitglieder.filter((m) => !m.verwaltung && m.erfasst).length;
              return (
                <button
                  key={z.schluessel}
                  type="button"
                  className="gk-pille"
                  aria-label={`${n} Gemeinden von ${z.top} einzeln zeigen`}
                  style={{ transform: `translate(${x.toFixed(1)}px, ${(y + 18).toFixed(1)}px) translate(-50%, 0)` }}
                  onClick={() => p.onFokus(z.schluessel)}
                >
                  {n} Gemeinden
                  <ChevronDown className="ic" aria-hidden="true" />
                </button>
              );
            })}
          </div>
        )}

        {tip && tipInhalt && (
          <div
            className="gk-tip"
            role="tooltip"
            style={{
              transform: `translate(${Math.max(6, Math.min(tip.x + 14, groesse.breite - 250))}px, ${Math.max(
                6,
                tip.y + 16 > groesse.hoehe - 70 ? tip.y - 70 : tip.y + 16
              )}px)`,
            }}
          >
            {tipInhalt}
          </div>
        )}

        {gross && (
          <div className="gk-legende" aria-hidden="true">
            <span className="gk-leg"><span className="gk-sw is-an" />gewählt</span>
            <span className="gk-leg"><span className="gk-sw is-teilweise" />teilweise</span>
            <span className="gk-leg"><span className="gk-sw" />nicht gewählt</span>
            <span className="gk-leg"><span className="gk-sw is-aussen" />Grau: noch nicht erfasst, zum Vorschlagen anklicken</span>
            {p.vorgeschlagen.size > 0 && (
              <span className="gk-leg"><span className="gk-sw is-vorgeschlagen" />von dir vorgeschlagen</span>
            )}
            {kreis.length > 0 && <span className="gk-leg"><span className="gk-sw is-kreis" />Kreisebene gewählt</span>}
          </div>
        )}
        <p className="gk-quelle">{modell.karte.quelle || "© GeoBasis-DE / BKG (2026), Daten verändert"}</p>
      </div>
    </div>
  );
}

/** Auswahl-Schlüssel eines Mitglieds → sein Name (`gemeinde:<name>`). */
function nameAusSchluessel(k: string): string {
  return k.replace(/^gemeinde:/, "");
}

function Schalter({
  an,
  hover,
  onHover,
  onKlick,
  children,
}: {
  an: boolean;
  hover: boolean;
  onHover: (an: boolean) => void;
  onKlick: () => void;
  children: React.ReactNode;
}) {
  return (
    <button
      type="button"
      className={`gk-chip${an ? " is-an" : ""}${hover ? " is-hover" : ""}`}
      aria-pressed={an}
      onPointerEnter={() => onHover(true)}
      onPointerLeave={() => onHover(false)}
      onFocus={() => onHover(true)}
      onBlur={() => onHover(false)}
      onClick={onKlick}
    >
      <span className="gk-box" aria-hidden="true">{an && <Check className="ic" />}</span>
      {children}
    </button>
  );
}
