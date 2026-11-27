"use client";
// analytics: Listenhülle, Auswahl und Vorschlag meldet gebiet-client bzw. GebietWerkbank

// Die Liste neben der Gebietskarte, in zwei Formen: schmal (kompakte Zeilen
// links der Karte) und breit (die bisherigen Kacheln, Ansicht „Liste"). Beide
// sind mit der Karte verbunden: Überfahren hebt die Fläche hervor und
// umgekehrt, ein Klick schaltet in beiden. Unten die Gruppe „Nicht erfasst in
// der Nähe" mit denselben Kommunen wie die grauen Flächen.

import { Archive, Check, ChevronDown, Landmark, MapPinPlus } from "lucide-react";
import type { RegionGruppe } from "@/lib/regionen";
import type { KommuneZustand } from "@/lib/preferences";
import { gemeindeSchluessel } from "@/lib/preferences";
import { memberDisplayIn, mitgliederSatz, samtgemeindeShort } from "@/lib/filter-sort";
import type { VorschlagZiel } from "@/lib/karten";

export type ListenProps = {
  breit: boolean;
  kreise: string[];
  gruppen: RegionGruppe[];
  mitgliederVon: (top: string) => readonly string[];
  zustand: (top: string) => KommuneZustand;
  mitgliedAn: (top: string, m: string) => boolean;
  dokumente: (k: string) => number;
  hinweis: (top: string) => string | null;
  archiv: (top: string) => string | null;
  hover: string | null;
  onHover: (k: string | null) => void;
  offen: string | null;
  onAufklappen: (top: string | null) => void;
  treffer: ReadonlySet<string> | null;
  einheitenMitTreffer: ReadonlySet<string> | null;
  onKommune: (top: string) => void;
  onGemeinde: (top: string, m: string) => void;
  onNur: (top: string) => void;
  onGruppe: (titel: string, an: boolean) => void;
  vorschlag: VorschlagZiel[];
  vorgeschlagen: ReadonlySet<string>;
  onVorschlag: (ziel: VorschlagZiel) => void;
};

const zahl = (n: number) => n.toLocaleString("de-DE");

export default function GebietListe(p: ListenProps) {
  const sichtbar = (top: string) => !p.einheitenMitTreffer || p.einheitenMitTreffer.has(top);
  const hoverProps = (k: string) => ({
    onPointerEnter: () => p.onHover(k),
    onPointerLeave: () => p.onHover(null),
    onFocus: () => p.onHover(k),
    onBlur: () => p.onHover(null),
  });

  const zeile = (top: string, kreis: boolean) => {
    const mitglieder = p.mitgliederVon(top);
    const z = p.zustand(top);
    const auf = p.offen === top || (!!p.treffer && mitglieder.some((m) => p.treffer!.has(gemeindeSchluessel(m))));
    const unter = kreis
      ? "Kreistag und Kreisausschüsse"
      : mitglieder.length > 0
        ? `mit ${mitgliederSatz(top, mitglieder)}`
        : p.hinweis(top);
    const klasse = [
      p.breit ? "komm" : "gk-zeile",
      `is-${z}`,
      p.breit && mitglieder.length > 0 && "mit-auf",
      p.hover === top && "is-hover",
      p.treffer?.has(top) && "is-treffer",
      kreis && !p.breit && "gk-kreiszeile",
    ]
      .filter(Boolean)
      .join(" ");
    const archiv = p.archiv(top);
    const unterliste = auf && mitglieder.length > 0 && (
      <ul className={p.breit ? "komm-sub" : "gk-sub"}>
        {mitglieder.map((m) => {
          const k = gemeindeSchluessel(m);
          const an = p.mitgliedAn(top, m);
          return (
            <li key={m}>
              <label
                data-k={k}
                className={`${p.breit ? "komm-sub-item" : "gk-sub-zeile"}${p.hover === k ? " is-hover" : ""}${
                  p.treffer?.has(k) ? " is-treffer" : ""
                }`}
                {...hoverProps(k)}
              >
                <input type="checkbox" checked={an} onChange={() => p.onGemeinde(top, m)} />
                <span className="gk-sub-name">
                  {memberDisplayIn(top, m)}
                  {m === top && !p.breit && (
                    <span className="gk-zeile-unter">
                      {top.startsWith("Amt ") ? "Amtsausschuss" : "Samtgemeinderat und Ausschüsse"}, ohne eigene Fläche
                    </span>
                  )}
                </span>
                <span className={p.breit ? "z" : "gk-zeile-z"}>
                  {zahl(p.dokumente(k))}
                  <span className="visually-hidden"> Vorlagen</span>
                </span>
              </label>
            </li>
          );
        })}
        {p.vorschlag
          .filter((v) => v.unter === `Gemeinde in ${top}`)
          .map((v) => (
            <li key={v.schluessel}>
              <div className={`gk-sub-zeile is-nicht-erfasst${p.hover === v.schluessel ? " is-hover" : ""}`} {...hoverProps(v.schluessel)}>
                <span className="gk-sub-name">
                  {v.name}
                  <span className="gk-zeile-unter">nicht einzeln erfasst</span>
                </span>
                <button type="button" className="gk-linkknopf" aria-haspopup="dialog" onClick={() => p.onVorschlag(v)}>
                  {p.vorgeschlagen.has(v.schluessel) ? "vorgeschlagen" : "vorschlagen"}
                </button>
              </div>
            </li>
          ))}
      </ul>
    );

    if (p.breit) {
      return (
        <div className="komm-box" key={top}>
          <div className={klasse} data-k={top} {...hoverProps(top)}>
            <button type="button" className="komm-haupt" aria-pressed={z === "an" ? true : z === "teilweise" ? "mixed" : false} onClick={() => p.onKommune(top)}>
              <span className="box" aria-hidden="true">
                {z === "an" && <Check className="ic" />}
                {z === "teilweise" && <span className="halb" />}
              </span>
              <span className="n">
                {top}
                {unter && <span className="unter">{unter}</span>}
                {archiv && (
                  <span className="unter unter-archiv">
                    <Archive className="ic" aria-hidden="true" />
                    {archiv}
                  </span>
                )}
              </span>
              <span className="z">
                {zahl(p.dokumente(top))}
                <span className="visually-hidden"> Vorlagen</span>
              </span>
            </button>
            <button type="button" className="komm-nur" aria-label={`Nur ${top} auswählen`} onClick={() => p.onNur(top)}>
              nur diese
            </button>
            {mitglieder.length > 0 && (
              <button
                type="button"
                className={`komm-auf${auf ? " an" : ""}`}
                aria-expanded={auf}
                aria-label={`Mitgliedsgemeinden von ${samtgemeindeShort(top)} ${auf ? "einklappen" : "aufklappen"}`}
                onClick={() => p.onAufklappen(p.offen === top ? null : top)}
              >
                <ChevronDown className="ic" aria-hidden="true" />
              </button>
            )}
          </div>
          {unterliste}
        </div>
      );
    }
    return (
      <div key={top}>
        <div className={klasse} data-k={top} {...hoverProps(top)}>
          <button
            type="button"
            className="gk-zeile-knopf"
            aria-pressed={z === "an" ? true : z === "teilweise" ? "mixed" : false}
            onClick={() => p.onKommune(top)}
          >
            <span className="gk-box" aria-hidden="true">
              {z === "an" && <Check className="ic" />}
              {z === "teilweise" && <span className="gk-halb" />}
            </span>
            <span className="gk-zeile-name">
              <span className="gk-name-text">
                {kreis && <Landmark className="ic" aria-hidden="true" />}
                {top}
              </span>
              {unter && <span className="gk-zeile-unter">{unter}</span>}
            </span>
            <span className="gk-zeile-z">
              {zahl(p.dokumente(top))}
              <span className="visually-hidden"> Vorlagen</span>
            </span>
          </button>
          <button
            type="button"
            className={`gk-nur${mitglieder.length > 0 ? " is-mit-auf" : ""}`}
            aria-label={`Nur ${top} auswählen`}
            onClick={() => p.onNur(top)}
          >
            nur diese
          </button>
          {mitglieder.length > 0 && (
            <button
              type="button"
              className="gk-auf"
              aria-expanded={auf}
              aria-label={`Gemeinden von ${samtgemeindeShort(top)} ${auf ? "einklappen" : "einzeln zeigen"}`}
              onClick={() => p.onAufklappen(p.offen === top ? null : top)}
            >
              <ChevronDown className="ic" aria-hidden="true" />
            </button>
          )}
        </div>
        {unterliste}
      </div>
    );
  };

  const kreiseSichtbar = p.kreise.filter(sichtbar);
  // Ohne Suche nur die direkten Nachbarn, sonst würde die Liste lang. Mit Suche
  // jeder Treffer, auch weiter weg: die Liste ist der Tastaturweg zum Vorschlag.
  const nah = p.vorschlag.filter(
    (v) => !v.unter.startsWith("Gemeinde in ") && (p.treffer ? p.treffer.has(v.schluessel) : v.grenzt)
  );
  const nahNachKreis = new Map<string, VorschlagZiel[]>();
  for (const v of nah) {
    const liste = nahNachKreis.get(v.unter) ?? [];
    liste.push(v);
    nahNachKreis.set(v.unter, liste);
  }
  const kreisReihe = [...nahNachKreis.keys()].sort((a, b) => a.localeCompare(b, "de"));

  return (
    <div className={p.breit ? "gk-liste-breit" : "gk-liste-schmal"}>
      {kreiseSichtbar.length > 0 &&
        (p.breit ? (
          <section className="gruppe">
            <div className="gruppe-kopf">
              <h2>Kreisebene</h2>
              <div className="ln" />
            </div>
            <div className="komm-raster">{kreiseSichtbar.map((k) => zeile(k, true))}</div>
          </section>
        ) : (
          <div className="gk-kreisblock">{kreiseSichtbar.map((k) => zeile(k, true))}</div>
        ))}
      {p.gruppen.map((g) => {
        const tops = g.kommunen.filter(sichtbar);
        if (tops.length === 0) return null;
        const alleAn = g.kommunen.every((k) => p.zustand(k) === "an");
        return (
          <section className={p.breit ? "gruppe" : "gk-gruppe"} key={g.titel}>
            <div className="gruppe-kopf">
              <h2>{g.titel}</h2>
              <div className="ln" />
              <button type="button" className="alle" onClick={() => p.onGruppe(g.titel, !alleAn)}>
                {alleAn ? "alle abwählen" : "alle auswählen"}
              </button>
            </div>
            {p.breit ? <div className="komm-raster">{tops.map((t) => zeile(t, false))}</div> : tops.map((t) => zeile(t, false))}
          </section>
        );
      })}
      {nah.length > 0 && (
        <section className={`${p.breit ? "gruppe" : "gk-gruppe"} gk-nahgruppe`}>
          <div className="gruppe-kopf">
            <h2>Nicht erfasst in der Nähe</h2>
            <div className="ln" />
          </div>
          <p className="gk-nah-hilfe">Anklicken öffnet den Vorschlag für diese Kommune.</p>
          {kreisReihe.map((kreis) => (
            <div key={kreis}>
              <h3 className="gk-nah-kreis">{kreis}</h3>
              <div className="gk-nah-raster">
                {nahNachKreis.get(kreis)!.map((v) => {
                  const vor = p.vorgeschlagen.has(v.schluessel);
                  return (
                    <button
                      key={v.schluessel}
                      type="button"
                      data-k={v.schluessel}
                      className={`gk-nah-zeile${vor ? " is-vorgeschlagen" : ""}${p.hover === v.schluessel ? " is-hover" : ""}`}
                      aria-haspopup="dialog"
                      {...hoverProps(v.schluessel)}
                      onClick={() => p.onVorschlag(v)}
                    >
                      <span className="gk-nah-name">{v.name}</span>
                      <span className="gk-nah-status">
                        {vor ? <Check className="ic" aria-hidden="true" /> : <MapPinPlus className="ic" aria-hidden="true" />}
                        {vor ? "vorgeschlagen" : "vorschlagen"}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
