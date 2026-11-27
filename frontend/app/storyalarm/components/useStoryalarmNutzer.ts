"use client";

// Der persönliche Storyalarm-Zustand im Browser: lädt ihn nach dem Mount
// (GET /api/storyalarm/mein), zeigt Änderungen sofort an (dieselbe Regel wie
// der Server, lib/storyalarm-nutzer.ts) und rollt bei einem Fehler zurück.
// Geteilt von Liste und Fundseite, damit beide dasselbe tun.

import { useCallback, useEffect, useRef, useState } from "react";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { parseNutzerZustand, wendeAn, type Aenderung, type NutzerZustand } from "@/lib/storyalarm-nutzer";

export type NutzerStand = {
  /** null, solange geladen wird. */
  zustand: NutzerZustand | null;
  /** `zuletzt_besucht` so, wie er vor diesem Aufruf gespeichert war. */
  besuchVorher: string | null;
  ladeFehler: boolean;
  /** Wendet die Änderung an; false, wenn sie nicht gespeichert werden konnte. */
  aendere: (a: Aenderung) => Promise<boolean>;
};

export function useStoryalarmNutzer({ besuchVermerken = false }: { besuchVermerken?: boolean } = {}): NutzerStand {
  const [zustand, setZustand] = useState<NutzerZustand | null>(null);
  const [besuchVorher, setBesuchVorher] = useState<string | null>(null);
  const [ladeFehler, setLadeFehler] = useState(false);
  const stand = useRef<NutzerZustand | null>(null);
  stand.current = zustand;

  const senden = useCallback(async (a: Aenderung): Promise<NutzerZustand> => {
    const res = await fetch("/api/storyalarm/mein", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(a),
    });
    if (!res.ok) throw new Error(`storyalarm/mein POST ${res.status}`);
    const daten = (await res.json()) as { zustand?: unknown };
    return parseNutzerZustand(daten.zustand);
  }, []);

  useEffect(() => {
    let aus = false;
    (async () => {
      try {
        const res = await fetch("/api/storyalarm/mein");
        if (!res.ok) throw new Error(`storyalarm/mein GET ${res.status}`);
        const z = parseNutzerZustand(((await res.json()) as { zustand?: unknown }).zustand);
        if (aus) return;
        setBesuchVorher(z.zuletzt_besucht);
        setZustand(z);
        if (besuchVermerken) {
          // Der neue Besuch zählt erst beim nächsten Mal; die Anzeige rechnet
          // mit `besuchVorher`.
          const neu = await senden({ art: "besucht" });
          if (!aus) setZustand(neu);
        }
      } catch (err) {
        if (aus) return;
        setLadeFehler(true);
        setZustand((z) => z ?? parseNutzerZustand(null));
        if (!isTransientNetworkError(err)) reportError(err, { action: "storyalarm-nutzer-laden" });
      }
    })();
    return () => {
      aus = true;
    };
  }, [besuchVermerken, senden]);

  const aendere = useCallback(
    async (a: Aenderung) => {
      const vorher = stand.current ?? parseNutzerZustand(null);
      setZustand(wendeAn(vorher, a, new Date().toISOString()));
      try {
        setZustand(await senden(a));
        return true;
      } catch (err) {
        setZustand(vorher);
        if (!isTransientNetworkError(err)) reportError(err, { action: "storyalarm-nutzer-aendern", art: a.art });
        return false;
      }
    },
    [senden],
  );

  return { zustand, besuchVorher, ladeFehler, aendere };
}
