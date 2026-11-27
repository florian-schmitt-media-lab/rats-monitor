// Die Karte der Gebiets-Auswahl: Typen der statischen Kartendateien und der
// Abgleich mit dem Bestand. Reine, auf beiden Seiten nutzbare Logik.
//
// Die Geometrie liegt als vorprojizierte SVG-Pfade unter `public/karten/`
// (Build: `scripts/karten/`, Quelle BKG VG250). WAS davon wählbar ist,
// entscheidet aber nicht die Kartendatei, sondern der Bestand: eine Fläche ohne
// Kommune im Index ist nicht anklickbar, ein Mitglied, das die Daten nicht
// führen, ist „nicht erfasst" und wird zum Vorschlagsziel. So bleibt die Karte
// richtig, wenn eine Kommune dazukommt, ohne dass jemand die Kartendatei anfasst; nur ihre FLÄCHE fehlt
// dann, bis die Karte neu gebaut ist (`ohneFlaeche`, die Liste zeigt sie).

import type { KommuneMitMitgliedern } from "./gebiet";
import { gemeindeSchluessel } from "./preferences";

export type Punkt = [number, number];
/** [x0, y0, x1, y1] im Koordinatensystem der Karte. */
export type Box = [number, number, number, number];

export type KartenEinheitRoh = {
  facette: string;
  typ: string;
  ebene: "einheit" | "kreis";
  d: string;
  label: Punkt;
  bbox: Box;
  /**
   * `ausserhalb`: ein Mitglied, das weit weg liegt und deshalb keine Fläche auf
   * dieser Karte hat (eine Gemeinde in einem fernen Kreis, die ein Amt mitverwaltet).
   */
  mitglieder: { name: string; ags?: string; verwaltung?: true; ausserhalb?: string }[];
};

export type KartenGebiet = {
  v: 1;
  gebiet: string;
  quelle: string;
  breite: number;
  hoehe: number;
  umriss: string;
  einheiten: KartenEinheitRoh[];
  gemeinden: Record<string, { name: string; d: string; label: Punkt; bbox: Box }>;
  umgebung: { name: string; d: string }[];
  nah: {
    ags: string;
    name: string;
    kreis: string;
    d: string;
    label: Punkt;
    bbox: Box;
    grenzt: boolean;
    imGebiet?: true;
  }[];
};

export type Flaeche = { d: string; label: Punkt; bbox: Box };

export type KartenMitglied = {
  /** Name wie im Bestand (`mitgliederVon`), z. B. „Stadt Bersenbrück". */
  name: string;
  /** Schlüssel in der Auswahl (`gemeinde:<name>`). */
  schluessel: string;
  /** Die Ebene der Samtgemeinde oder des Amts selbst, ohne eigene Fläche. */
  verwaltung: boolean;
  /** Führt der Bestand dieses Mitglied? Sonst ist es ein Vorschlagsziel. */
  erfasst: boolean;
  flaeche: Flaeche | null;
  /** Schlüssel des Vorschlagsziels (`vs:<AGS>`), nur bei nicht erfassten mit Fläche. */
  vorschlag: string | null;
  /** Wo ein Mitglied ohne Fläche liegt („Kreis Plön"), sonst `null`. */
  ausserhalb: string | null;
};

export type KartenEinheit = {
  facette: string;
  typ: string;
  flaeche: Flaeche;
  mitglieder: KartenMitglied[];
};

/** Eine nicht erfasste Kommune, die man auf der Karte vorschlagen kann. */
export type VorschlagZiel = {
  /** `vs:<AGS>` */
  schluessel: string;
  name: string;
  /** Die Unterzeile: Kreis, oder „Gemeinde in <Samtgemeinde>". */
  unter: string;
  flaeche: Flaeche;
  /** Grenzt an das Gebiet (oder liegt darin): steht auch in der Liste. */
  grenzt: boolean;
};

export type KartenModell = {
  karte: KartenGebiet;
  einheiten: KartenEinheit[];
  /** Kreisebene (Kreistag): überdeckt alle Einheiten, deshalb nie Klickfläche. */
  kreise: KartenEinheit[];
  /** Kommunen des Bestands ohne Fläche in der Kartendatei. */
  ohneFlaeche: string[];
  vorschlag: VorschlagZiel[];
  /** Auswahl-Schlüssel eines Mitglieds → seine Top-Facette. */
  topVon: Map<string, string>;
};

/** Gleicht die Kartendatei eines Gebiets mit den Kommunen des Bestands ab. */
export function verbindeKarte(
  karte: KartenGebiet,
  kommunen: readonly KommuneMitMitgliedern[]
): KartenModell {
  const bestand = new Map(kommunen.map((k) => [k.top, k.mitglieder]));
  const einheiten: KartenEinheit[] = [];
  const kreise: KartenEinheit[] = [];
  const mitVorschlag: VorschlagZiel[] = [];
  const topVon = new Map<string, string>();
  const mitFlaeche = new Set<string>();

  for (const e of karte.einheiten) {
    const imBestand = bestand.get(e.facette);
    if (!imBestand) continue;
    mitFlaeche.add(e.facette);
    const flaeche: Flaeche = { d: e.d, label: e.label, bbox: e.bbox };
    if (e.ebene === "kreis") {
      kreise.push({ facette: e.facette, typ: e.typ, flaeche, mitglieder: [] });
      continue;
    }
    // Ohne Aufschlüsselung im Bestand (zu wenige Mitglieder in den Daten,
    // `filter-sort.MIN_MITGLIEDER`) wählt man die Einheit nur als Ganzes;
    // Mitgliedsflächen wären dann Schalter ohne Wirkung.
    const erfasste = new Set(imBestand);
    const mitglieder: KartenMitglied[] =
      imBestand.length === 0
        ? []
        : e.mitglieder.map((m) => {
            const g = m.ags ? karte.gemeinden[m.ags] : undefined;
            const flaecheM = g ? { d: g.d, label: g.label, bbox: g.bbox } : null;
            const erfasst = erfasste.has(m.name);
            if (!erfasst && g && m.ags) {
              mitVorschlag.push({
                schluessel: `vs:${m.ags}`,
                name: g.name,
                unter: `Gemeinde in ${e.facette}`,
                flaeche: flaecheM!,
                grenzt: true,
              });
            }
            return {
              name: m.name,
              schluessel: gemeindeSchluessel(m.name),
              verwaltung: m.verwaltung === true,
              erfasst,
              flaeche: flaecheM,
              vorschlag: !erfasst && g && m.ags ? `vs:${m.ags}` : null,
              ausserhalb: m.ausserhalb ?? null,
            };
          });
    // Was der Bestand führt, die Kartendatei aber nicht kennt (Karte älter als
    // der Bestand), bleibt wählbar: ohne Fläche, aber nie still weg.
    if (mitglieder.length > 0) {
      const bekannt = new Set(mitglieder.map((m) => m.name));
      for (const name of imBestand) {
        if (bekannt.has(name)) continue;
        mitglieder.push({
          name,
          schluessel: gemeindeSchluessel(name),
          verwaltung: name === e.facette,
          erfasst: true,
          flaeche: null,
          vorschlag: null,
          ausserhalb: null,
        });
      }
    }
    for (const m of mitglieder) if (m.erfasst) topVon.set(m.schluessel, e.facette);
    einheiten.push({ facette: e.facette, typ: e.typ, flaeche, mitglieder });
  }

  const nah: VorschlagZiel[] = karte.nah.map((n) => ({
    schluessel: `vs:${n.ags}`,
    name: n.name,
    unter: n.kreis,
    flaeche: { d: n.d, label: n.label, bbox: n.bbox },
    grenzt: n.grenzt || n.imGebiet === true,
  }));

  return {
    karte,
    einheiten,
    kreise,
    ohneFlaeche: kommunen.map((k) => k.top).filter((t) => !mitFlaeche.has(t)),
    vorschlag: [...mitVorschlag, ...nah],
    topVon,
  };
}

// ---------------------------------------------------------------------------
// Prüfung der geladenen Dateien
// ---------------------------------------------------------------------------

function istObjekt(w: unknown): w is Record<string, unknown> {
  return typeof w === "object" && w !== null && !Array.isArray(w);
}
const istZahl = (w: unknown): w is number => typeof w === "number" && Number.isFinite(w);
const istPunkt = (w: unknown): w is Punkt => Array.isArray(w) && w.length === 2 && w.every(istZahl);
const istBox = (w: unknown): w is Box => Array.isArray(w) && w.length === 4 && w.every(istZahl);
const istText = (w: unknown): w is string => typeof w === "string" && w !== "";
const istFlaeche = (w: Record<string, unknown>) => istText(w.d) && istPunkt(w.label) && istBox(w.bbox);

/**
 * Prüft eine Kartendatei. Streng im Großen (Version, Grundform), tolerant im
 * Kleinen: ein kaputter Eintrag fliegt raus, statt die ganze Karte zu kosten.
 */
export function parseKarte(roh: unknown): KartenGebiet | null {
  if (!istObjekt(roh) || roh.v !== 1) return null;
  if (!istText(roh.gebiet) || !istZahl(roh.breite) || !istZahl(roh.hoehe)) return null;
  if (!Array.isArray(roh.einheiten) || !Array.isArray(roh.nah) || !istObjekt(roh.gemeinden)) return null;

  const einheiten = roh.einheiten.filter(
    (e): e is KartenEinheitRoh =>
      istObjekt(e) && istText(e.facette) && (e.ebene === "einheit" || e.ebene === "kreis") &&
      istFlaeche(e) && Array.isArray(e.mitglieder)
  ).map((e) => ({
    ...e,
    mitglieder: e.mitglieder
      .filter((m) => istObjekt(m) && istText(m.name))
      .map(({ ausserhalb, ...m }) => (istText(ausserhalb) ? { ...m, ausserhalb } : m)),
  }));
  const gemeinden: KartenGebiet["gemeinden"] = {};
  for (const [ags, g] of Object.entries(roh.gemeinden)) {
    if (istObjekt(g) && istText(g.name) && istFlaeche(g)) gemeinden[ags] = g as KartenGebiet["gemeinden"][string];
  }
  const nah = roh.nah.filter(
    (n): n is KartenGebiet["nah"][number] =>
      istObjekt(n) && istText(n.ags) && istText(n.name) && istFlaeche(n)
  ).map((n) => ({ ...n, kreis: typeof n.kreis === "string" ? n.kreis : "", grenzt: n.grenzt === true }));
  const umgebung = Array.isArray(roh.umgebung)
    ? roh.umgebung.filter((u): u is { name: string; d: string } => istObjekt(u) && istText(u.d))
    : [];

  return {
    v: 1,
    gebiet: roh.gebiet,
    quelle: typeof roh.quelle === "string" ? roh.quelle : "",
    breite: roh.breite,
    hoehe: roh.hoehe,
    umriss: typeof roh.umriss === "string" ? roh.umriss : "",
    einheiten,
    gemeinden,
    umgebung,
    nah,
  };
}

// ---------------------------------------------------------------------------
// Übersicht Nordwestdeutschland (Gebiets-Umschalter, Heute-Frage)
// ---------------------------------------------------------------------------

export type KartenUebersicht = {
  v: 1;
  quelle: string;
  breite: number;
  hoehe: number;
  /** Ausschnitt um alle Gebiete, als viewBox [x, y, w, h]. */
  ausschnitt: [number, number, number, number];
  land: string[];
  /** `hit` ist die Klickfläche: der ganze Kreis des Gebiets, nicht nur die erfassten Kommunen (beim Emsland der Landkreis um Papenburg). */
  gebiete: { gebiet: string; d: string; hit: string; label: Punkt; bbox: Box }[];
  orte: { name: string; punkt: Punkt }[];
};

export function parseUebersicht(roh: unknown): KartenUebersicht | null {
  if (!istObjekt(roh) || roh.v !== 1) return null;
  if (!istZahl(roh.breite) || !istZahl(roh.hoehe) || !Array.isArray(roh.gebiete)) return null;
  const ausschnitt = istBox(roh.ausschnitt)
    ? roh.ausschnitt
    : ([0, 0, roh.breite, roh.hoehe] as [number, number, number, number]);
  const gebiete = roh.gebiete
    .filter((g): g is Record<string, unknown> => istObjekt(g) && istText(g.gebiet) && istFlaeche(g))
    .map((g) => ({
      gebiet: g.gebiet as string,
      d: g.d as string,
      hit: istText(g.hit) ? g.hit : (g.d as string),
      label: g.label as Punkt,
      bbox: g.bbox as Box,
    }));
  if (gebiete.length === 0) return null;
  return {
    v: 1,
    quelle: typeof roh.quelle === "string" ? roh.quelle : "",
    breite: roh.breite,
    hoehe: roh.hoehe,
    ausschnitt,
    land: Array.isArray(roh.land) ? roh.land.filter(istText) : [],
    gebiete,
    orte: Array.isArray(roh.orte)
      ? roh.orte.filter((o): o is { name: string; punkt: Punkt } => istObjekt(o) && istText(o.name) && istPunkt(o.punkt))
      : [],
  };
}
