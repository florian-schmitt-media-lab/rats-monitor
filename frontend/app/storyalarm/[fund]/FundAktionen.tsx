"use client";

// Die Aktionsleiste der Fundseite (Variante 6, Bildschirm 3): Merken, Link
// kopieren und die drei gleich großen Einschätzungen „trifft zu“, „kein Fund“,
// „schon bekannt“ mit Zurücknehmen. Dazu die Landung aus der Mail: hat die
// Route gespeichert, steht das hier mit „Rückgängig“; durfte sie nicht
// speichern (Link-Scanner), fragt die Leiste nach.

import { useEffect, useRef, useState } from "react";
import { Bookmark, Link2 } from "lucide-react";
import {
  fundWeg,
  meldeStoryalarmFundGeoeffnet,
  meldeStoryalarmGemerkt,
  meldeStoryalarmKopiert,
  meldeStoryalarmRueckmeldung,
} from "@/lib/analytics/storyalarm-meldung";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { URTEIL_LABEL, fundHref, urteilQuittung, type UrteilWert } from "@/lib/storyalarm";
import { istUrteil, type UrteilWeg } from "@/lib/storyalarm-nutzer";
import { useStoryalarmNutzer } from "../components/useStoryalarmNutzer";

const URTEILE: UrteilWert[] = ["trifft_zu", "kein_fund", "bekannt"];

type Status =
  | { art: "text"; text: string; zurueck?: UrteilWert | null | "keins" }
  | { art: "frage"; wert: UrteilWert }
  | null;

export default function FundAktionen({
  fundId,
  kategorie,
  herkunft,
}: {
  fundId: string;
  kategorie: string;
  herkunft?: string;
}) {
  const { zustand, aendere } = useStoryalarmNutzer();
  const [status, setStatus] = useState<Status>(null);
  const gemeldet = useRef(false);
  const geladen = zustand !== null;
  const eintrag = zustand?.funde[fundId];
  const gemerkt = Boolean(eintrag?.gemerkt);
  const urteil = eintrag?.urteil?.wert ?? null;

  // Einmal je Aufruf: geöffnet, und woher. Die Mail-Landung räumt danach
  // ihre Parameter aus der Adresse, damit Neuladen nichts wiederholt.
  useEffect(() => {
    if (gemeldet.current) return;
    gemeldet.current = true;
    const p = new URLSearchParams(window.location.search);
    const rm = p.get("rm");
    const rmStatus = p.get("rm_status");
    meldeStoryalarmFundGeoeffnet(
      fundWeg({ referrer: document.referrer, origin: window.location.origin, mail: Boolean(rmStatus) }),
      kategorie,
      herkunft,
    );
    if (istUrteil(rm) && rmStatus === "gespeichert") {
      setStatus({
        art: "text",
        text: `Gespeichert: ${URTEIL_LABEL[rm]}. ${rm === "trifft_zu" ? "Danke. Der Fund bleibt in deiner Liste, wo er ist." : "In deiner Liste steht der Fund jetzt gedimmt unten. Nur du siehst das."}`,
        zurueck: "keins",
      });
    } else if (istUrteil(rm) && rmStatus === "bestaetigen") {
      setStatus({ art: "frage", wert: rm });
    }
    if (rm || rmStatus) {
      window.history.replaceState(null, "", `${fundHref(fundId)}${window.location.hash}`);
    }
  }, [fundId, kategorie, herkunft]);

  const setzeUrteil = async (wert: UrteilWert | null, weg: UrteilWeg, vorher: UrteilWert | null) => {
    addBreadcrumb("action", "storyalarm-urteil", { fund: fundId, wert, weg });
    const ok = await aendere({ art: "urteil", fund: fundId, wert, weg });
    if (!ok) {
      setStatus({ art: "text", text: "Das ließ sich gerade nicht speichern. Versuch es gleich noch einmal." });
      return;
    }
    meldeStoryalarmRueckmeldung(wert, weg);
    setStatus({ art: "text", text: urteilQuittung(wert), zurueck: wert ? vorher ?? "keins" : null });
  };

  const merken = async () => {
    addBreadcrumb("action", "storyalarm-merken", { fund: fundId, an: !gemerkt });
    const an = !gemerkt;
    if (await aendere({ art: "merken", fund: fundId, an })) {
      meldeStoryalarmGemerkt(an, "fund");
      setStatus({
        art: "text",
        text: an ? "Gemerkt. Du findest den Fund in der Liste über „Nur gemerkte“." : "Nicht mehr gemerkt.",
      });
    } else {
      setStatus({ art: "text", text: "Das ließ sich gerade nicht speichern. Versuch es gleich noch einmal." });
    }
  };

  const linkKopieren = async () => {
    addBreadcrumb("action", "storyalarm-link-kopieren", { fund: fundId });
    try {
      await navigator.clipboard.writeText(`${window.location.origin}${fundHref(fundId)}`);
      meldeStoryalarmKopiert("link");
      setStatus({
        art: "text",
        text: "Link kopiert. Öffnen können ihn nur Kolleginnen und Kollegen mit Ratsmonitor-Login.",
      });
    } catch (err) {
      reportError(err, { action: "storyalarm-link-kopieren" });
      setStatus({ art: "text", text: "Der Link ließ sich nicht kopieren. Kopiere ihn aus der Adresszeile." });
    }
  };

  return (
    <div className="sa-aktionen-block" id="aktionen">
      <div className="sa-aktionen">
        <div className="sa-aktionen-l">
          <button
            type="button"
            className="btn btn-sm sa-merken-btn"
            aria-pressed={gemerkt}
            disabled={!geladen}
            onClick={merken}
          >
            <Bookmark className="ic" aria-hidden="true" />
            <span>{gemerkt ? "Gemerkt" : "Merken"}</span>
          </button>
          <button type="button" className="btn btn-sm" onClick={linkKopieren}>
            <Link2 className="ic" aria-hidden="true" />
            <span>Link kopieren</span>
          </button>
        </div>
        <div className="sa-urteil" role="group" aria-labelledby="sa-urteil-label">
          <span className="sa-urteil-label" id="sa-urteil-label">
            Deine Einschätzung
          </span>
          {URTEILE.map((w) => (
            <button
              key={w}
              type="button"
              className="sa-urteil-k"
              aria-pressed={urteil === w}
              disabled={!geladen}
              onClick={() => setzeUrteil(urteil === w ? null : w, "ansicht", urteil)}
            >
              {URTEIL_LABEL[w]}
            </button>
          ))}
        </div>
      </div>
      <p className="sa-status" role="status">
        {status?.art === "text" ? (
          <>
            <span>{status.text}</span>
            {status.zurueck ? (
              <button
                type="button"
                className="abo-linkbtn"
                onClick={() => {
                  const ziel = status.zurueck === "keins" ? null : (status.zurueck as UrteilWert);
                  void setzeUrteil(ziel, "ansicht", urteil).then(() =>
                    setStatus({ art: "text", text: "Zurückgenommen." }),
                  );
                }}
              >
                Rückgängig
              </button>
            ) : null}
          </>
        ) : status?.art === "frage" ? (
          <>
            <span>
              Aus der Mail: <b>{URTEIL_LABEL[status.wert]}</b>. Speichern?
            </span>
            <button
              type="button"
              className="btn btn-sm btn-primary"
              disabled={!geladen}
              onClick={() => setzeUrteil(status.wert, "mail", urteil)}
            >
              Speichern
            </button>
            <button type="button" className="abo-linkbtn" onClick={() => setStatus(null)}>
              Verwerfen
            </button>
          </>
        ) : null}
      </p>
    </div>
  );
}
