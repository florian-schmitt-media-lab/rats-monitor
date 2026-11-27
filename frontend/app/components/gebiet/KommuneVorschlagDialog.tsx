"use client";

// „Kommune vorschlagen" aus der Gebietskarte: ein Klick auf eine graue Fläche
// (oder eine Zeile unter „Nicht erfasst in der Nähe") öffnet diesen Dialog mit
// dem Namen schon eingetragen. Gesendet wird an dieselbe Route wie die Leiste
// „Fehlt dir eine Kommune?" (`/api/kommune-wunsch`); Name und E-Mail nimmt die
// Route aus der Session, nur mit gesetztem Häkchen.
//
// Ein eigenes Popover über dem Vollbild-Fenster: `Popover` führt einen
// Escape-Stapel, Esc schließt also nur diesen Dialog, und der Fokus kehrt auf
// die Fläche oder Zeile zurück, die ihn geöffnet hat.

import { useState } from "react";
import { CircleCheck, MapPinPlus } from "lucide-react";
import Popover from "@/app/components/Popover";
import { useAppChrome } from "@/app/components/AppChrome";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import { meldeKommuneWunsch, type KommuneWunschWeg } from "@/lib/analytics/oberflaeche-meldung";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { MAX_TEXT_LEN } from "@/lib/kommune-wunsch";
import { deuteWunschAntwort, vorschlagText } from "@/lib/kommune-wunsch-client";
import type { VorschlagZiel } from "@/lib/karten";

const TITEL_ID = "kommune-vorschlag-titel";

export default function KommuneVorschlagDialog({
  ziel,
  vorname = "",
  weg,
  schonVorgeschlagen,
  gebietLabel,
  onGesendet,
  onClose,
}: {
  /** `null`: aus dem Knopf „Kommune vorschlagen", ohne angeklickte Fläche. */
  ziel: VorschlagZiel | null;
  /** Vorbelegung des Namensfelds ohne Ziel, etwa der Suchbegriff ohne Treffer. */
  vorname?: string;
  weg: KommuneWunschWeg;
  schonVorgeschlagen: boolean;
  gebietLabel: string;
  onGesendet: (ziel: VorschlagZiel | null) => void;
  onClose: () => void;
}) {
  const { session } = useAppChrome();
  const [name, setName] = useState(vorname);
  const [nachricht, setNachricht] = useState("");
  const [bescheid, setBescheid] = useState(true);
  const [phase, setPhase] = useState<"offen" | "sendet" | "fertig">("offen");
  const [fehler, setFehler] = useState<string | null>(null);
  const [nameFehlt, setNameFehlt] = useState(false);
  const [gesendetMitBescheid, setGesendetMitBescheid] = useState(false);
  const sendet = phase === "sendet";
  const anzeigeName = ziel ? ziel.name : name.trim();

  const absenden = async (e: React.FormEvent) => {
    e.preventDefault();
    if (sendet) return;
    if (!ziel && !name.trim()) {
      setNameFehlt(true);
      return;
    }
    setFehler(null);
    setPhase("sendet");
    addBreadcrumb("action", "kommune-vorschlag-karte-senden", { gebiet: gebietLabel, bescheid });
    const text = ziel
      ? vorschlagText(ziel, nachricht)
      : vorschlagText(null, nachricht.trim() ? `${name.trim()}\n\n${nachricht.trim()}` : name);
    try {
      const res = await fetch("/api/kommune-wunsch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, benachrichtigen: bescheid, gebiet: gebietLabel }),
      });
      const antwort = deuteWunschAntwort(res.status);
      if (!antwort.ok) {
        setFehler(antwort.fehler);
        setPhase("offen");
        if (antwort.melden) reportError(new Error(`kommune-wunsch POST ${res.status}`), { action: "kommune-vorschlag-karte" });
        return;
      }
      setGesendetMitBescheid(bescheid);
      meldeKommuneWunsch(bescheid, weg);
      onGesendet(ziel);
      setPhase("fertig");
    } catch (err) {
      setFehler("Das hat nicht geklappt. Bitte versuch es gleich noch einmal.");
      setPhase("offen");
      if (!isTransientNetworkError(err)) reportError(err, { action: "kommune-vorschlag-karte" });
    }
  };

  return (
    <Popover onClose={onClose} className="popover-narrow gk-dlg" ariaLabelledBy={TITEL_ID} fokus>
      <h3 className="gk-dlg-titel" id={TITEL_ID}>
        Kommune vorschlagen
      </h3>
      {phase === "fertig" ? (
        <>
          <div className="gk-dlg-danke" role="status">
            <CircleCheck className="ic" aria-hidden="true" />
            <p>
              <b>
                Danke, {schonVorgeschlagen ? `deine Nachricht zu ${anzeigeName}` : `dein Vorschlag für ${anzeigeName}`} ist
                angekommen.
              </b>{" "}
              {gesendetMitBescheid && session ? (
                <>
                  Sobald sie im Ratsmonitor steht, bekommst du Bescheid an <span className={PRIVAT}>{session.email}</span>.
                </>
              ) : (
                "Wir prüfen, ob sie sich anschließen lässt."
              )}
            </p>
          </div>
          <div className="fb-foot">
            <button type="button" className="btn btn-sm" onClick={onClose} autoFocus>
              Schließen
            </button>
          </div>
        </>
      ) : (
        <form className="gk-dlg-form" onSubmit={absenden} noValidate>
          {ziel ? (
            <div className="gk-dlg-kommune">
              <MapPinPlus className="ic" aria-hidden="true" />
              <span>
                <b>{ziel.name}</b>
                <span>{ziel.unter}</span>
              </span>
            </div>
          ) : (
            <div className="gk-dlg-feld">
              <label className="fb-label" htmlFor="kommune-vorschlag-name">
                Welche Kommune?
              </label>
              {nameFehlt && (
                <p className="gk-dlg-fehler" id="kommune-vorschlag-name-fehler">
                  Gib den Namen der Kommune ein.
                </p>
              )}
              <input
                id="kommune-vorschlag-name"
                className="fb-input"
                type="text"
                autoComplete="off"
                spellCheck={false}
                value={name}
                maxLength={200}
                aria-invalid={nameFehlt || undefined}
                aria-describedby={nameFehlt ? "kommune-vorschlag-name-fehler" : undefined}
                onChange={(e) => {
                  setName(e.target.value);
                  if (e.target.value.trim()) setNameFehlt(false);
                }}
                disabled={sendet}
                autoFocus
              />
            </div>
          )}
          {schonVorgeschlagen && ziel && (
            <p className="gk-dlg-schon">
              Du hast {ziel.name} schon vorgeschlagen. Hier kannst du eine weitere Nachricht dazu schicken.
            </p>
          )}
          {session && (
            <label className="kw-check">
              <input type="checkbox" checked={bescheid} onChange={(e) => setBescheid(e.target.checked)} disabled={sendet} />
              <span>
                Gib mir Bescheid, wenn sie verfügbar ist (an <span className={PRIVAT}>{session.email}</span>)
              </span>
            </label>
          )}
          <div className="gk-dlg-feld">
            <label className="fb-label" htmlFor="kommune-vorschlag-nachricht">
              Nachricht (optional)
            </label>
            <p className="gk-dlg-hinweis" id="kommune-vorschlag-hinweis">
              Wofür brauchst du sie? Weitere Kommunen kannst du hier auch nennen.
            </p>
            <textarea
              id="kommune-vorschlag-nachricht"
              className="fb-textarea"
              rows={3}
              maxLength={MAX_TEXT_LEN - 200}
              aria-describedby="kommune-vorschlag-hinweis"
              value={nachricht}
              onChange={(e) => setNachricht(e.target.value)}
              disabled={sendet}
              autoFocus={!!ziel}
            />
          </div>
          {fehler && (
            <div className="fb-error" role="alert">
              {fehler}
            </div>
          )}
          <div className="fb-foot">
            <button type="button" className="btn btn-sm" onClick={onClose} disabled={sendet}>
              Abbrechen
            </button>
            <button type="submit" className="btn btn-sm btn-primary" disabled={sendet}>
              {sendet ? "Wird gesendet …" : schonVorgeschlagen ? "Nachricht senden" : "Vorschlag senden"}
            </button>
          </div>
        </form>
      )}
    </Popover>
  );
}
