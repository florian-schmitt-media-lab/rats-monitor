"use client";

// Der gemeinsame Draht zum Abo-Dienst — geteilt von der Übersicht
// (`themen-monitoring-client.tsx`) und dem Anlege-Bildschirm
// (`neu/neu-client.tsx`).
//
// Beide Seiten rufen den Python-Dienst DIREKT aus dem Browser (eine Vorschau
// dauert 40 bis 90 Sekunden und liefe in Vercels Funktions-Zeitlimit), beide
// brauchen dafür dasselbe: das kurzlebige Token, einen einzigen Aufruf-Pfad,
// die Ladeanzeige mit Uhr und dieselbe Fehlerbehandlung. Vor der Trennung in
// zwei Seiten stand das alles einmal im einen Client; kopiert wäre es zweimal
// zu pflegen.
//
// KEINE Fachlogik — die liegt in Python. Hier nur Transport und Anzeigezustand.

import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AboFehler,
  basisUrl,
  fehlerText,
  istGesperrt,
  netzFehlerText,
  parseJsonSicher,
  type LaufAktion,
  type Laufend,
} from "@/lib/abo";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";

export type AboDienst = ReturnType<typeof useAboDienst>;

export function useAboDienst(serviceUrl: string) {
  const base = useMemo(() => basisUrl(serviceUrl), [serviceUrl]);

  const [laufend, setLaufend] = useState<Laufend>(null);
  const [sekunden, setSekunden] = useState(0);
  const [fehler, setFehler] = useState<string | null>(null);
  const [meldung, setMeldung] = useState<string | null>(null);

  // Sekundenzähler für die Ladeanzeige. Die Aufrufe dauern 40 bis 90 Sekunden:
  // ohne sichtbar laufende Uhr hält die Testperson die Seite für eingefroren.
  useEffect(() => {
    if (!laufend) return;
    setSekunden(0);
    const start = Date.now();
    const t = window.setInterval(() => {
      setSekunden(Math.floor((Date.now() - start) / 1000));
    }, 1000);
    return () => window.clearInterval(t);
  }, [laufend]);

  // Kurzlebiges Token für den Abo-Dienst. Es beglaubigt die angemeldete
  // Adresse gegenüber einem Dienst, der die Anmeldung selbst nicht sehen kann.
  // Vor JEDEM Aufruf frisch geholt statt einmal gecacht: die Route ist billig,
  // das Token läuft nach 15 Minuten ab, und die Seite steht oft lange offen.
  const holeToken = useCallback(async (): Promise<string | null> => {
    try {
      const res = await fetch("/api/abo-token", { cache: "no-store" });
      if (!res.ok) return null;
      const body = (await res.json()) as { token?: string | null };
      return body.token ?? null;
    } catch (err) {
      // Kein Token heißt: der Dienst behandelt uns wie einen anonymen
      // Besucher. Die Seite bleibt benutzbar, deshalb keine sichtbare Meldung —
      // aber auch kein stilles Verschlucken.
      if (!isTransientNetworkError(err)) {
        reportError(err, { action: "abo-token-holen" });
      }
      return null;
    }
  }, []);

  // Ein einziger Aufruf-Pfad für alle Endpunkte. Wirft AboFehler (Dienst hat
  // geantwortet, aber mit Fehlerstatus) oder den rohen Transportfehler weiter.
  const ruf = useCallback(
    async (pfad: string, init: RequestInit, fallback: string): Promise<unknown> => {
      const token = await holeToken();
      const res = await fetch(`${base}${pfad}`, {
        cache: "no-store",
        credentials: "omit",
        ...init,
        headers: {
          ...(init.headers ?? {}),
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
      });
      const body = parseJsonSicher(await res.text());
      if (!res.ok) throw new AboFehler(fehlerText(res.status, body, fallback), res.status, body);
      return body;
    },
    [base, holeToken]
  );

  // Einheitliche Fehlerbehandlung: sichtbare Meldung IMMER, Report an das
  // Error-Reporting nur für echte Fehler. Ein transienter Netzabbruch (Dienst
  // aus, Tab geschlossen während des 90-Sekunden-Aufrufs) und ein
  // aufgebrauchtes Tageskontingent (429) sind keine App-Bugs und würden nur
  // Debug-Mails erzeugen. Bewusst KEIN stilles Verschlucken.
  const behandleFehler = useCallback(
    (err: unknown, aktion: string, fallback: string, kontext: Record<string, unknown> = {}) => {
      const httpFehler = err instanceof AboFehler;
      setFehler(httpFehler ? err.message : netzFehlerText(fallback));
      if (httpFehler && err.status === 429) return;
      if (isTransientNetworkError(err)) return;
      reportError(err, {
        action: aktion,
        custom_context: { status: httpFehler ? err.status : null, ...kontext },
      });
    },
    []
  );

  // Eine laufende Aktion mit Uhr, Fehlerfang und Breadcrumb. Zwei Aktionen
  // gleichzeitig sind ausgeschlossen (`istGesperrt`): der Dienst rechnet lange,
  // und zwei parallele Läufe würden einander die Anzeige überschreiben.
  const starte = useCallback(
    async <T,>(
      aktion: LaufAktion,
      id: string | undefined,
      arbeit: () => Promise<T>,
      fallback: string,
      breadcrumb: string,
      daten: Record<string, unknown>
    ): Promise<T | null> => {
      if (istGesperrt(laufend)) return null;
      addBreadcrumb("action", breadcrumb, daten);
      setFehler(null);
      setMeldung(null);
      setLaufend({ aktion, id });
      try {
        return await arbeit();
      } catch (err) {
        behandleFehler(err, breadcrumb, fallback, daten);
        return null;
      } finally {
        setLaufend(null);
      }
    },
    [laufend, behandleFehler]
  );

  return {
    ruf,
    starte,
    behandleFehler,
    laufend,
    sekunden,
    gesperrt: istGesperrt(laufend),
    fehler,
    setFehler,
    meldung,
    setMeldung,
  };
}
