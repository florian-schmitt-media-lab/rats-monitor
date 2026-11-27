"use client";
// analytics: Aufklapp-Hülle der Filter, die Aufrufer melden den gesetzten Filter

// Ein Knopf der Explorer-Filterleiste samt Aufklapp-Fenster darunter.
//
// Seit 2026-09-25 stehen die Filter nicht mehr in einer Seitenleiste, sondern
// als eine klebende Zeile über der Trefferliste (Entwurf:
// mockups/explorer-filter-oben-varianten.html, Variante A). Jede Rubrik ist
// ein Knopf; ein gesetzter Filter färbt ihn und nennt seinen Wert, damit man
// die Einschränkung auch weit unten in der Liste sieht.
//
// Das Fenster hängt bewusst NICHT per Portal am <body> wie `Popover`: es gehört
// zur Leiste, klebt mit ihr und hat weder Backdrop noch Scroll-Sperre, damit
// die Trefferliste darunter sichtbar mitläuft. Welches Fenster offen ist, hält
// der Explorer (immer höchstens eins).
//
// Innerhalb eines Fensters öffnen sich teils echte Popovers (Kalender, Mein
// Gebiet). Die hängen am <body>, ein Klick dort ist also DOM-technisch
// „außerhalb“ — er darf dieses Fenster trotzdem nicht schließen, und ihr
// Escape gehört ihnen.

import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import { aktuellerZoom } from "@/lib/darstellung";
import { fensterVersatz } from "@/lib/filter-leiste";

/** Liegt gerade ein Portal-Popover (Kalender, Gebiet-Modal) über der Seite? */
function portalOffen(): boolean {
  return document.querySelector(".popover-backdrop") != null;
}

export default function FilterAufklapper({
  label,
  wert,
  aktiv,
  offen,
  onUmschalten,
  onSchliessen,
  onZuruecksetzen,
  zusatz,
  rechtsbuendig = false,
  breit = false,
  kopfRechts,
  children,
}: {
  label: string;
  /** Kurzform des gesetzten Werts („Antrag +1“); nur sichtbar, wenn `aktiv`. */
  wert?: string;
  aktiv: boolean;
  offen: boolean;
  onUmschalten: () => void;
  onSchliessen: () => void;
  /** Setzt nur diese Rubrik zurück; ohne Angabe kein Link im Fuß. */
  onZuruecksetzen?: () => void;
  /** Kleiner Zusatz rechts im Fensterkopf („automatisch aus den Protokollen“). */
  zusatz?: ReactNode;
  /** Fenster am rechten Rand des Knopfs ausrichten (Knöpfe rechts in der Leiste). */
  rechtsbuendig?: boolean;
  /** Breiteres Fenster, z.B. für viele Pillen. */
  breit?: boolean;
  /** Bedienelement rechts im Fensterkopf (z.B. das Auge der Kommunen). */
  kopfRechts?: ReactNode;
  children: ReactNode;
}) {
  const wurzel = useRef<HTMLDivElement>(null);
  const knopf = useRef<HTMLButtonElement>(null);
  const fenster = useRef<HTMLDivElement>(null);
  // Das Fenster darf nicht unter den Bildschirmrand reichen: es hängt an der
  // klebenden Leiste, ein Seiten-Scroll brächte seinen Fuß nie ins Bild. Die
  // Höhe richtet sich nach dem Platz unter dem Knopf. Die Rechteck-Maße sind
  // Bildschirm-Pixel, die CSS-Höhe wird vom Seiten-Zoom noch vergrößert.
  //
  // Waagerecht hängt das Fenster unter seinem Knopf und rückt nur so weit
  // zur Seite, wie es braucht, um in der Leiste zu bleiben. Bricht die Leiste
  // um, steht ein „rechter“ Knopf womöglich vorn in der Zeile; ohne das
  // Verschieben liefe sein rechtsbündiges Fenster links aus dem Bild. Ganz
  // schmal (CSS: .fl-wrap static) nimmt das Fenster die volle Leistenbreite.
  const [maxHoehe, setMaxHoehe] = useState<number | null>(null);
  const [links, setLinks] = useState<number | null>(null);
  useLayoutEffect(() => {
    if (!offen) return;
    function messen() {
      const k = knopf.current;
      if (!k) return;
      const zoom = aktuellerZoom();
      const unten = k.getBoundingClientRect().bottom;
      setMaxHoehe(Math.max(200, (window.innerHeight - unten) / zoom - 24));
      const w = wurzel.current;
      const f = fenster.current;
      const leiste = w?.closest(".fl-leiste");
      if (!w || !f || !leiste || getComputedStyle(w).position === "static") {
        setLinks(null);
        return;
      }
      setLinks(
        fensterVersatz({
          knopf: w.getBoundingClientRect(),
          leiste: leiste.getBoundingClientRect(),
          breite: f.getBoundingClientRect().width,
          rechtsbuendig,
          zoom,
        }),
      );
    }
    messen();
    window.addEventListener("resize", messen);
    window.addEventListener("scroll", messen, { passive: true });
    // Ein gewählter Wert verbreitert den Knopf („Sitzungsdokumente: Protokoll“)
    // oder lässt die Leiste neu umbrechen, ohne dass das Fenster sich ändert.
    const beobachter = new ResizeObserver(messen);
    if (wurzel.current) beobachter.observe(wurzel.current);
    const leiste = wurzel.current?.closest(".fl-leiste");
    if (leiste) beobachter.observe(leiste);
    return () => {
      window.removeEventListener("resize", messen);
      window.removeEventListener("scroll", messen);
      beobachter.disconnect();
    };
  }, [offen, rechtsbuendig]);

  useEffect(() => {
    if (!offen) return;
    function onZeiger(e: PointerEvent) {
      const ziel = e.target as Element | null;
      if (!ziel || wurzel.current?.contains(ziel)) return;
      // Klicks in ein Portal-Popover gehören zu diesem Fenster.
      if (ziel.closest?.(".popover-backdrop")) return;
      onSchliessen();
    }
    function onTaste(e: KeyboardEvent) {
      if (e.key !== "Escape" || portalOffen()) return;
      onSchliessen();
    }
    document.addEventListener("pointerdown", onZeiger);
    document.addEventListener("keydown", onTaste);
    return () => {
      document.removeEventListener("pointerdown", onZeiger);
      document.removeEventListener("keydown", onTaste);
    };
  }, [offen, onSchliessen]);

  // Schließt das Fenster, während der Fokus darin steht (Escape, „Fertig“,
  // Auswahl in der Suchliste), geht er zurück an den Knopf statt an <body>.
  // Ein Klick daneben hat den Fokus schon selbst woandershin gebracht.
  const fokusDrin = useRef(false);
  useEffect(() => {
    if (!offen) return;
    const k = knopf.current;
    return () => {
      if (fokusDrin.current) k?.focus();
    };
  }, [offen]);

  const zeigtWert = aktiv && !!wert;
  return (
    <div
      className="fl-wrap"
      ref={wurzel}
      onFocus={() => { fokusDrin.current = true; }}
      onBlur={(e) => {
        if (!wurzel.current?.contains(e.relatedTarget as Node | null)) fokusDrin.current = false;
      }}
    >
      <button
        ref={knopf}
        type="button"
        className={`fl-knopf${aktiv ? " is-aktiv" : ""}${offen ? " is-offen" : ""}`}
        aria-expanded={offen}
        onClick={onUmschalten}
      >
        <span className="fl-label">
          {label}
          {zeigtWert && ":"}
        </span>
        {zeigtWert && <span className="fl-wert">{wert}</span>}
        <ChevronDown className="ic fl-pfeil" aria-hidden="true" />
      </button>
      {offen && (
        <div
          ref={fenster}
          className={`fl-fenster${rechtsbuendig ? " is-rechts" : ""}${breit ? " is-breit" : ""}`}
          role="dialog"
          aria-label={label}
          style={{
            ...(maxHoehe ? { maxHeight: maxHoehe } : {}),
            ...(links != null ? { left: links, right: "auto" } : {}),
          }}
        >
          <div className="fl-kopf">
            <span className="fl-titel">{label}</span>
            {zusatz && <span className="fl-zusatz">{zusatz}</span>}
            {kopfRechts}
          </div>
          <div className="fl-inhalt">{children}</div>
          <div className="fl-fuss">
            {aktiv && onZuruecksetzen ? (
              <button type="button" className="fl-link" onClick={onZuruecksetzen}>
                zurücksetzen
              </button>
            ) : (
              <span />
            )}
            <button type="button" className="fl-fertig" onClick={onSchliessen}>
              Fertig
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
