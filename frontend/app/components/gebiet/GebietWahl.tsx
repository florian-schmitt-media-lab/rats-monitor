"use client";
// analytics: der Wechsel meldet gebiet-client (gebiet_geaendert: region, region_abgebrochen)

// Der Gebiets-Umschalter oben rechts im Fenster „Mein Gebiet": kleine
// Übersichtskarte plus Namensliste, ersetzt die Reiter. Ein Klick auf ein
// anderes Gebiet fragt erst nach, denn der Wechsel setzt die Kommunen-Auswahl
// zurück (AppChrome.setzeRegion). Die Frage steht inline als `alertdialog`
// am Umschalter, kein Dialog im Dialog. Auf schmaler Breite klappt der
// Umschalter zu einer Zeile „Gebiet: Osnabrück · wechseln" zusammen.

import { useEffect, useRef, useState } from "react";
import { Map as KarteIcon } from "lucide-react";
import UebersichtKarte, { useUebersicht } from "@/app/components/gebiet/UebersichtKarte";
import { GEBIETE, GEBIETS_LABEL, type GebietKey, type GebietsReiter } from "@/lib/regionen";

export default function GebietWahl({
  eigen,
  reiter,
  vorschau,
  treffer,
  hover,
  onHover,
  auswahlSatz,
  frage,
  onFrage,
  onWechsel,
  onVorschau,
  onAbbruch,
}: {
  eigen: GebietKey;
  reiter: GebietsReiter[];
  /** Ein geplantes Gebiet, das gerade nur angesehen wird. */
  vorschau: GebietKey | null;
  treffer: readonly GebietKey[];
  hover: GebietKey | null;
  onHover: (g: GebietKey | null) => void;
  /** „12 Städte und Samtgemeinden" oder `null`, wenn nie gewählt. */
  auswahlSatz: string | null;
  /** Das Gebiet, zu dem gerade der Wechsel erfragt wird (auch aus der Suche). */
  frage: GebietKey | null;
  onFrage: (g: GebietKey | null) => void;
  onWechsel: (g: GebietKey) => void;
  onVorschau: (g: GebietKey | null) => void;
  onAbbruch: (g: GebietKey) => void;
}) {
  const karte = useUebersicht();
  const [status, setStatus] = useState("");
  const [offen, setOffen] = useState(false);
  const neinRef = useRef<HTMLButtonElement>(null);
  const knoepfe = useRef(new Map<GebietKey, HTMLButtonElement>());

  useEffect(() => {
    if (frage) neinRef.current?.focus();
  }, [frage]);

  const waehle = (g: GebietKey) => {
    setStatus("");
    const r = reiter.find((x) => x.key === g);
    if (g === eigen) {
      onFrage(null);
      onVorschau(null);
      setStatus(`${GEBIETS_LABEL[g]} ist schon dein Gebiet.`);
      return;
    }
    // Ein geplantes Gebiet lässt sich nur ansehen: sich darauf zu stellen hieße,
    // auf eine leere App zu wechseln.
    if (r && r.platzhalter !== null) {
      onFrage(null);
      onVorschau(g);
      return;
    }
    onFrage(g);
  };
  const schliesse = () => {
    const g = frage;
    onFrage(null);
    if (g) {
      onAbbruch(g);
      knoepfe.current.get(g)?.focus();
    }
  };

  const n = frage ? reiter.find((r) => r.key === frage)?.anzahl ?? 0 : 0;

  return (
    <div className={`gk-gebietswahl${offen ? " is-offen" : ""}`}>
      <button type="button" className="gk-gw-auf" aria-expanded={offen} onClick={() => setOffen((o) => !o)}>
        <KarteIcon className="ic" aria-hidden="true" />
        <span>
          Gebiet: <b>{GEBIETS_LABEL[eigen]}</b>
        </span>
        <span className="gk-gw-auf-rechts">wechseln</span>
      </button>
      <div className="gk-gw-koerper">
        <div className="gk-gw-kopf">
          <p className="gk-gw-titel">Gebiet</p>
          <p className="gk-gw-status" role="status">
            {status}
          </p>
        </div>
        <div className="gk-gw-inhalt">
          <div className="gk-mini">
            {karte ? (
              <UebersichtKarte
                karte={karte}
                eigen={eigen}
                hover={hover ?? frage ?? vorschau}
                treffer={treffer}
                onHover={onHover}
                onKlick={waehle}
              />
            ) : (
              <div className="gk-mini-platz" />
            )}
          </div>
          <ul className="gk-gw-liste">
            {GEBIETE.map((g) => {
              const r = reiter.find((x) => x.key === g);
              const geplant = r?.platzhalter !== null && r !== undefined;
              return (
                <li key={g}>
                  <button
                    type="button"
                    ref={(el) => {
                      if (el) knoepfe.current.set(g, el);
                    }}
                    className={`gk-gw-name${hover === g ? " is-hover" : ""}${treffer.includes(g) ? " is-treffer" : ""}`}
                    aria-current={g === eigen ? "true" : undefined}
                    onPointerEnter={() => onHover(g)}
                    onPointerLeave={() => onHover(null)}
                    onFocus={() => onHover(g)}
                    onBlur={() => onHover(null)}
                    onClick={() => waehle(g)}
                  >
                    <span className="gk-gw-punkt" aria-hidden="true" />
                    {GEBIETS_LABEL[g]}
                    {g === eigen && <span className="gk-gw-dein">dein Gebiet</span>}
                    {geplant && <span className="gk-gw-dein">geplant</span>}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      </div>
      {frage && (
        <div
          className="gk-wechsel"
          role="alertdialog"
          aria-labelledby="gk-wechsel-titel"
          aria-describedby="gk-wechsel-text"
          onKeyDown={(e) => {
            if (e.key === "Escape") {
              // Nur die Frage schließen, nicht das ganze Fenster.
              e.stopPropagation();
              e.nativeEvent.stopImmediatePropagation();
              schliesse();
            }
          }}
        >
          <h3 id="gk-wechsel-titel">Zu {GEBIETS_LABEL[frage]} wechseln?</h3>
          <p id="gk-wechsel-text">
            {auswahlSatz ? (
              <>
                Deine Auswahl in {GEBIETS_LABEL[eigen]} (<b>{auswahlSatz}</b>) wird dabei zurückgesetzt. In{" "}
                {GEBIETS_LABEL[frage]} siehst du dann alle {n} Städte und Samtgemeinden, bis du welche abwählst.
              </>
            ) : (
              <>
                Du arbeitest dann in {GEBIETS_LABEL[frage]} statt in {GEBIETS_LABEL[eigen]}. Dort siehst du alle {n}{" "}
                Städte und Samtgemeinden, bis du welche abwählst.
              </>
            )}
          </p>
          <div className="gk-wechsel-knoepfe">
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={() => {
                const g = frage;
                onFrage(null);
                onWechsel(g);
              }}
            >
              Zu {GEBIETS_LABEL[frage]} wechseln
            </button>
            <button type="button" className="btn btn-sm" ref={neinRef} onClick={schliesse}>
              In {GEBIETS_LABEL[eigen]} bleiben
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
