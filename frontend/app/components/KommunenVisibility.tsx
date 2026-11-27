"use client";
// analytics: öffnet nur das Gebiets-Modal, die Auswahl meldet gebiet-client (gebiet_geaendert)

// Auge-Symbol am „Kommune"-Filter im Explorer: der Einstieg in die Gebiets-
// Auswahl.
//
// Bis 2026-08-11 hing hier eine eigene Kurzform der Auswahl in einem schmalen
// Popover. Sie ist ersatzlos entfallen: Der Knopf öffnet jetzt dasselbe
// bildschirmfüllende Modal wie „Gebiet ändern" auf der Heute-Seite
// (`GebietModal`, ausgelöst über `oeffneGebiet` in der App-Schale). Zwei
// verschiedene Oberflächen für dieselbe Einstellung wären zwangsläufig
// auseinandergelaufen — bei den Beschriftungen, bei den Samtgemeinde-Regeln und
// beim Nachrück-Hinweis — und hätten beim Nutzer wie zwei Einstellungen gewirkt.
//
// Übrig bleibt genau das, was zum Auslöser gehört: das Symbol und die Frage, ob
// das Gebiet gerade eingeschränkt ist.

import { Eye, EyeOff } from "lucide-react";
import { kommuneZustandAuswahl, type Gebiet } from "@/lib/gebiet";

export type Session = { email: string; name: string };

export default function KommunenVisibility({
  allStaedte,
  mitgliederVon,
  gebiet,
  onOeffnen,
  loginConfigured,
}: {
  allStaedte: string[];
  /**
   * Mitgliedsgemeinden einer Kommune — injiziert, nicht importiert.
   *
   * Bei den vier Samtgemeinden stünde die Liste als Konstante bereit, bei den
   * nordfriesischen Ämtern nicht: sie wird aus dem Bestand abgeleitet (s.
   * `filter-sort.baueAufschluesselung`), und den hat nur der Explorer zur Hand.
   * Ohne diesen Weg läse das Auge ein Amt, von dem der Nutzer 3 von 31
   * Gemeinden gewählt hat, als „alles an" — es bliebe offen, obwohl die
   * Anzeige eingeschränkt ist.
   */
  mitgliederVon: (top: string) => readonly string[];
  gebiet: Gebiet;
  /** Öffnet das Vollbild-Modal „Mein Gebiet" (s. AppChrome.oeffneGebiet). */
  onOeffnen: () => void;
  loginConfigured: boolean;
}) {
  // Ohne konfigurierten Login gibt es das Feature nicht → Auge gar nicht zeigen.
  if (!loginConfigured) return null;

  // Eingeschränkt ist die Anzeige, wenn NICHT alle Kommunen im Gebiet sind.
  const eingeschraenkt =
    gebiet !== null &&
    allStaedte.some(
      (s) => kommuneZustandAuswahl(s, mitgliederVon(s), gebiet) !== "an",
    );

  return (
    <button
      type="button"
      className={`eye-btn${eingeschraenkt ? " is-active" : ""}`}
      aria-pressed={eingeschraenkt}
      aria-label="Gebiet anpassen"
      title="Kommunen im eigenen Gebiet anpassen"
      onClick={onOeffnen}
    >
      {/* Ist das Gebiet eingeschränkt, wird das Auge durchgestrichen (statt
          einer Zahl-Badge) — signalisiert „Anzeige eingeschränkt" auf einen Blick. */}
      {eingeschraenkt ? (
        <EyeOff className="ic eye-ic" aria-hidden="true" />
      ) : (
        <Eye className="ic eye-ic" aria-hidden="true" />
      )}
    </button>
  );
}
