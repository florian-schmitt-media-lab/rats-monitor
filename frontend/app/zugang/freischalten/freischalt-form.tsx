"use client";
// analytics: die Freischaltung meldet die Server Action (zugang_freigeschaltet)

import { useActionState, type ReactNode } from "react";
import { freischaltenAktion, type AktionsStand } from "./aktion";

/** `children` (Überschrift, Wartende) steht nur vor der Freischaltung; danach ersetzt das Ergebnis die Karte. */
export function FreischaltForm({
  token,
  knopf,
  wert,
  children,
}: {
  token: string;
  knopf: string;
  wert: string;
  children: ReactNode;
}) {
  const [stand, aktion, laeuft] = useActionState<AktionsStand, FormData>(freischaltenAktion, { status: "start" });

  if (stand.status === "erledigt" || stand.status === "schon") {
    return (
      <div role="status">
        <h1>{stand.status === "erledigt" ? `${wert} ist freigeschaltet` : `${wert} war schon freigeschaltet`}</h1>
        {stand.wartend > 0 && (
          <p>
            {stand.benachrichtigt} von {stand.wartend} {stand.wartend === 1 ? "Person" : "Personen"} per
            E-Mail benachrichtigt.
          </p>
        )}
      </div>
    );
  }

  return (
    <>
      {children}
      <form action={aktion}>
      <input type="hidden" name="t" value={token} />
      {stand.status !== "start" && (
        <p className="anmelden-hinweis" role="alert">
          {stand.status === "verboten"
            ? "Freischalten darf nur der Betreuer des Ratsmonitors."
            : stand.status === "unbekannt"
              ? "Dieser Link ist abgelaufen oder ungültig."
              : "Die Freischaltung hat nicht geklappt. Versuch es noch einmal."}
        </p>
      )}
      <button type="submit" className="anmelden-knopf zugang-knopf" aria-busy={laeuft} disabled={laeuft}>
        {laeuft ? "Wird freigeschaltet…" : knopf}
      </button>
      </form>
    </>
  );
}
