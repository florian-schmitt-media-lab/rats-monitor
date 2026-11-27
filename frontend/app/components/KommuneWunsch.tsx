"use client";

// „Fehlt dir eine Kommune?" direkt unter den Gebiets-Reitern im Gebiets-Fenster.
//
// Bewusst ein aufklappbarer Block statt eines eigenen Popovers: das Gebiets-
// Fenster ist selbst schon ein Vollbild-Popover mit Fokusfalle, ein zweiter
// darin stritte mit ihm um Escape und Fokus.
//
// Name und E-Mail schickt der Client NICHT mit. Die Route nimmt sie aus der
// Session, und nur, wenn das Häkchen gesetzt ist (Standard: gesetzt).

import { useState } from "react";
import { Check, MapPinPlus } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeKommuneWunsch } from "@/lib/analytics/oberflaeche-meldung";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { MAX_TEXT_LEN } from "@/lib/kommune-wunsch";
import { deuteWunschAntwort } from "@/lib/kommune-wunsch-client";

type Phase = "zu" | "offen" | "sendet" | "fertig";

export default function KommuneWunsch({ gebietLabel }: { gebietLabel: string }) {
  const { session } = useAppChrome();
  const [phase, setPhase] = useState<Phase>("zu");
  const [text, setText] = useState("");
  const [benachrichtigen, setBenachrichtigen] = useState(true);
  const [fehler, setFehler] = useState<string | null>(null);
  const [gesendetMitBescheid, setGesendetMitBescheid] = useState(false);

  if (phase === "zu") {
    return (
      <div className="kw-leiste">
        <MapPinPlus className="ic" aria-hidden="true" />
        <span>
          <b>Fehlt dir eine Kommune?</b> Sag uns, welche du brauchst. Wir prüfen,
          ob wir sie anschließen können.
        </span>
        <button
          type="button"
          className="btn btn-sm btn-primary"
          aria-expanded={false}
          onClick={() => {
            addBreadcrumb("action", "kommune-wunsch-oeffnen", { gebiet: gebietLabel });
            setPhase("offen");
          }}
        >
          Kommune vorschlagen
        </button>
      </div>
    );
  }

  if (phase === "fertig") {
    return (
      <div className="kw-leiste" role="status">
        <Check className="ic" aria-hidden="true" />
        <span>
          <b>Danke, dein Vorschlag ist angekommen.</b>{" "}
          {gesendetMitBescheid && session ? (
            <>
              Sobald die Kommunen im Ratsmonitor stehen, bekommst du Bescheid an{" "}
              <span className={PRIVAT}>{session.email}</span>.
            </>
          ) : (
            "Wir prüfen, ob sich die Kommunen anschließen lassen."
          )}
        </span>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => {
            setText("");
            setPhase("offen");
          }}
        >
          Noch eine vorschlagen
        </button>
      </div>
    );
  }

  const sendet = phase === "sendet";

  const absenden = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!text.trim() || sendet) return;
    setFehler(null);
    setPhase("sendet");
    addBreadcrumb("action", "kommune-wunsch-senden", { gebiet: gebietLabel, benachrichtigen });
    try {
      const res = await fetch("/api/kommune-wunsch", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, benachrichtigen, gebiet: gebietLabel }),
      });
      const antwort = deuteWunschAntwort(res.status);
      if (!antwort.ok) {
        setFehler(antwort.fehler);
        setPhase("offen");
        if (antwort.melden) reportError(new Error(`kommune-wunsch POST ${res.status}`), { action: "kommune-wunsch", gebiet: gebietLabel });
        return;
      }
      setGesendetMitBescheid(benachrichtigen);
      meldeKommuneWunsch(benachrichtigen);
      setPhase("fertig");
    } catch (err) {
      setFehler("Das hat nicht geklappt. Bitte versuch es gleich noch einmal.");
      setPhase("offen");
      if (!isTransientNetworkError(err)) {
        reportError(err, { action: "kommune-wunsch", gebiet: gebietLabel });
      }
    }
  };

  return (
    <form className="kw-form" onSubmit={absenden}>
      <label className="fb-label" htmlFor="kommune-wunsch-text">
        Welche Kommunen fehlen dir?
      </label>
      <textarea
        id="kommune-wunsch-text"
        className="fb-textarea"
        rows={3}
        maxLength={MAX_TEXT_LEN}
        placeholder="z. B. Haselünne, Samtgemeinde Lengerich"
        value={text}
        onChange={(e) => setText(e.target.value)}
        disabled={sendet}
        autoFocus
      />
      {session && (
        <label className="kw-check">
          <input
            type="checkbox"
            checked={benachrichtigen}
            onChange={(e) => setBenachrichtigen(e.target.checked)}
            disabled={sendet}
          />
          <span>
            Gib mir Bescheid, wenn sie verfügbar sind (an{" "}
            <span className={PRIVAT}>{session.email}</span>)
          </span>
        </label>
      )}
      {fehler && (
        <div className="fb-error" role="alert">
          {fehler}
        </div>
      )}
      <div className="fb-foot" style={{ marginTop: 12 }}>
        <button
          type="button"
          className="btn btn-sm"
          disabled={sendet}
          onClick={() => {
            setFehler(null);
            setPhase("zu");
          }}
        >
          Abbrechen
        </button>
        <button type="submit" className="btn btn-sm btn-primary" disabled={sendet || !text.trim()}>
          {sendet ? "Wird gesendet …" : "Vorschlag senden"}
        </button>
      </div>
    </form>
  );
}
