"use client";

// Das Vollbild-Modal „Mein Gebiet".
//
// WARUM ein reines Client-Modal und KEINE Intercepting-Route (wie bei
// `/person/<id>`): Der Wunsch ist ausdrücklich, dass es keinen Seitenwechsel
// mehr gibt. Eine Intercepting-Route ist trotz Overlay eine echte Navigation —
// sie holt ein RSC-Segment, ändert `pathname` (daran hängen die Aktiv-Erkennung
// der Kopfleiste und `zeigtKopfleiste`) und legt einen History-Eintrag an.
// Genau das ist im Explorer teuer, siehe den Commit „perf(explorer): Ladehülle
// + Client-Cache gegen den langsamen Bereichswechsel". Ohne Navigation behält
// die Seite dahinter garantiert Filter, Scrollposition und Client-Cache, und
// das Modal geht sofort auf.
//
// Die Route `/gebiet` bleibt unverändert als normale Seite bestehen (Lesezeichen,
// geteilte Links, Proxy-Matcher) und rendert denselben Inhalt.
//
// Die Aggregate kommen einmalig über `/api/gebiet-daten` und liegen danach im
// Modul-Cache dieses Bundles — ein zweites Öffnen ist ohne Netz sofort da.
// Geholt wird schon im Leerlauf nach dem Seitenaufbau, nicht erst beim Klick:
// auf einer kalten Server-Instanz dauert die Antwort Sekunden
// (`lib/gebiet-daten-laden.ts`).
// Serverseitig teilt sich die Route den TTL-Cache mit der Seite `/gebiet`
// (`lib/gebiet-daten-server.ts`), die 6-MB-Indexe werden also nicht doppelt
// ausgewertet.

import { useEffect, useState } from "react";
import Popover from "@/app/components/Popover";
import GebietClient from "@/app/gebiet/gebiet-client";
import { useAppChrome } from "@/app/components/AppChrome";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { meldeGestoppt, stoppuhr } from "@/lib/analytics/ladezeit";
import type { GebietsDaten } from "@/lib/gebiet-daten";
import { gemerkteGebietsDaten, ladeGebietsDaten } from "@/lib/gebiet-daten-laden";

const TITEL_ID = "gebiet-modal-titel";

const LEER: GebietsDaten = { kommunen: [], wirkung: {}, erfassung: {} };

export default function GebietModal({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  const { session, loginConfigured } = useAppChrome();
  const [geladen, setDaten] = useState<GebietsDaten | null>(gemerkteGebietsDaten);
  // Auch beim Rendern nachsehen: ist das Vorladen fertig geworden, während das
  // Modal zu war, steht der Inhalt schon im ersten Bild statt nach einem Frame
  // „Wird geladen …".
  const daten = geladen ?? gemerkteGebietsDaten();
  const [fehler, setFehler] = useState(false);
  const [versuch, setVersuch] = useState(0);

  // Ohne Anmeldung gibt es nichts zu wählen: `GebietClient` zeigt dann den
  // Anmelde-Hinweis und rührt die Daten gar nicht an. Der Abruf liefe ohnehin
  // in das 401 des Proxys.
  const ohneZugang = loginConfigured && !session;

  // Vorladen, sobald feststeht, dass jemand angemeldet ist. Das Modal ist in
  // der App-Schale immer eingehängt (geschlossen rendert es nur nichts), der
  // Effekt läuft also auf jeder Seite.
  useEffect(() => {
    if (!session || gemerkteGebietsDaten()) return;
    const los = () => {
      const uhr = stoppuhr();
      ladeGebietsDaten().then(() => {
        meldeGestoppt("gebiet_vorladen", uhr);
      }).catch((err) => {
        // Beim Öffnen wird ohnehin neu versucht und dann sichtbar gemeldet.
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "vorladen-gebiet-daten" });
        }
      });
    };
    if (typeof window.requestIdleCallback === "function") {
      const id = window.requestIdleCallback(los, { timeout: 3000 });
      return () => window.cancelIdleCallback(id);
    }
    const id = window.setTimeout(los, 1000);
    return () => window.clearTimeout(id);
  }, [session]);

  useEffect(() => {
    if (!open || ohneZugang || daten) return;
    let abgebrochen = false;
    setFehler(false);
    // Nur hier muss jemand warten: das Vorladen war beim Öffnen nicht fertig.
    const uhr = stoppuhr();
    (async () => {
      try {
        const geprueft = await ladeGebietsDaten();
        if (!abgebrochen) {
          setDaten(geprueft);
          meldeGestoppt("gebiet_modal", uhr);
        }
      } catch (err) {
        if (!abgebrochen) setFehler(true);
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "load-gebiet-daten", versuch });
        }
      }
    })();
    return () => {
      abgebrochen = true;
    };
  }, [open, ohneZugang, daten, versuch]);

  if (!open) return null;

  return (
    <Popover
      onClose={onClose}
      className="popover-vollbild"
      backdropClassName="popover-backdrop-voll"
      ariaLabelledBy={TITEL_ID}
      fokus
    >
      <div className="gebiet-modal-inhalt">
        {daten || ohneZugang ? (
          <GebietClient
            kommunen={(daten ?? LEER).kommunen}
            wirkung={(daten ?? LEER).wirkung}
            erfassung={(daten ?? LEER).erfassung}
            modal={{ titelId: TITEL_ID, onFertig: onClose }}
          />
        ) : (
          <div className="wrap gebiet-modal-zustand">
            <h2 id={TITEL_ID}>Mein Gebiet</h2>
            {fehler ? (
              <>
                <p>Die Kommunen konnten nicht geladen werden.</p>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => setVersuch((v) => v + 1)}
                >
                  Noch einmal versuchen
                </button>
              </>
            ) : (
              <p>Wird geladen …</p>
            )}
          </div>
        )}
      </div>
    </Popover>
  );
}
