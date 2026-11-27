"use client";

// Das Gebiet eines geteilten Links für eine Seite (lib/link-gebiet). Alte Links
// ohne `?gebiet=` brauchen dafür die Slug-Tabelle; sie kommt einmal je
// Sitzung aus /api/portal-gebiete und bleibt im Modul liegen.

import { useEffect, useMemo, useRef, useState } from "react";
import { reportError } from "@/lib/error-reporting/reporter";
import {
  brauchtSlugTabelle,
  linkGebiet,
  zuEigenemGebiet,
  type LinkGebiet,
  type LinkSeite,
  type SlugGebiete,
} from "@/lib/link-gebiet";
import type { GebietKey } from "@/lib/regionen";

let tabelle: SlugGebiete | null = null;
let anfrage: Promise<SlugGebiete> | null = null;

function holeSlugTabelle(): Promise<SlugGebiete> {
  anfrage ??= fetch("/api/portal-gebiete")
    .then((r) => {
      if (!r.ok) throw new Error(`portal-gebiete HTTP ${r.status}`);
      return r.json() as Promise<SlugGebiete>;
    })
    .then((t) => (tabelle = t))
    .catch((err) => {
      // Ohne Tabelle zeigt die Seite das eigene Gebiet wie vor dem Umbau;
      // der nächste Aufruf versucht es neu.
      anfrage = null;
      throw err;
    });
  return anfrage;
}

export type LinkGebietStand = {
  /** Das Gebiet, das der Link meint, oder `null`. */
  link: LinkGebiet | null;
  /** Steht fest, ob und welches Gebiet der Link meint? */
  bereit: boolean;
  /** Zeigt die Seite ein fremdes Gebiet? Erst mit Profil entschieden. */
  gast: boolean;
  /**
   * Vor dem Profil: könnte die Seite Gast sein? Dann wartet sie aufs Profil,
   * sonst erschiene das Band nachträglich oder fälschlich (veralteter
   * Spiegel). Ein Link ins Gebiet des Spiegels wartet nicht.
   */
  ungewiss: boolean;
  /** Das eigene Gebiet aus dem Profil, `null` solange es nicht geladen ist. */
  eigenes: GebietKey | null;
};

/**
 * `suche` ist der Query-String der Seite, `null` solange er nicht feststeht.
 *
 * Gast ist die Seite, wenn das Gebiet des Links vom eigenen abweicht. Wechselt
 * jemand danach sein Gebiet in ein drittes, will er
 * dorthin: der Link tritt ab, und die URL verliert Gebiet und
 * gebietsgebundene Filter.
 */
export function useLinkGebiet(
  seite: LinkSeite,
  suche: string | null,
  {
    region,
    profilGeladen,
    gespiegelt,
    ersetze,
  }: {
    region: GebietKey;
    profilGeladen: boolean;
    gespiegelt: GebietKey | null;
    /**
     * Wie die Seite beim Abtreten die URL ersetzt. Ohne Angabe `replaceState`;
     * wo der Server Teile der Seite aus der URL rendert (das Dossier `?p=` auf
     * /personen), muss es eine echte Navigation sein, sonst bliebe es stehen.
     */
    ersetze?: (url: string) => void;
  },
): LinkGebietStand {
  const params = useMemo(() => (suche === null ? null : new URLSearchParams(suche)), [suche]);
  const braucht = params !== null && brauchtSlugTabelle(params);
  const [slugs, setSlugs] = useState<SlugGebiete | null>(tabelle);
  const [fehlgeschlagen, setFehlgeschlagen] = useState(false);

  useEffect(() => {
    if (!braucht || slugs) return;
    let aktiv = true;
    holeSlugTabelle()
      .then((t) => aktiv && setSlugs(t))
      .catch((err) => {
        reportError(err, { action: "portal-gebiete-laden", seite });
        if (aktiv) setFehlgeschlagen(true);
      });
    return () => {
      aktiv = false;
    };
  }, [braucht, slugs, seite]);

  // Der Query-String, für den der Link abgetreten ist (Gebietswechsel).
  const [abgetreten, setAbgetreten] = useState<string | null>(null);
  const roh = useMemo(
    () => (params && (!braucht || slugs) && suche !== abgetreten ? linkGebiet(params, seite, slugs ?? undefined) : null),
    [params, braucht, slugs, seite, suche, abgetreten],
  );
  // Stabil je Gebiet und Quelle: die Seite schreibt bei jeder Filteränderung
  // die URL neu, das Objekt soll dabei nicht wechseln.
  const gebiet = roh?.gebiet;
  const quelle = roh?.quelle;
  const link = useMemo(() => (gebiet && quelle ? { gebiet, quelle } : null), [gebiet, quelle]);

  const bekannteRegion = useRef<GebietKey | null>(null);
  useEffect(() => {
    if (!profilGeladen) return;
    const vorher = bekannteRegion.current;
    bekannteRegion.current = region;
    // Wer das Gebiet des Links zu seinem macht, behält dessen Filter.
    if (vorher === null || vorher === region || !link || link.gebiet === region) return;
    const qs = zuEigenemGebiet(new URLSearchParams(window.location.search), seite).toString();
    const url = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
    if (ersetze) ersetze(url);
    else window.history.replaceState(null, "", url);
    setAbgetreten(suche);
  }, [profilGeladen, region, link, seite, suche, ersetze]);

  const eigenes = profilGeladen ? region : null;
  const gast = !!link && profilGeladen && link.gebiet !== region;
  const ungewiss = !!link && !profilGeladen && link.gebiet !== gespiegelt;
  if (!params) return { link: null, bereit: false, gast: false, ungewiss: false, eigenes };
  if (braucht && !slugs) return { link: null, bereit: fehlgeschlagen, gast: false, ungewiss: false, eigenes };
  return { link, bereit: true, gast, ungewiss, eigenes };
}
