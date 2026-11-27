// Der Routen-Wächter: prüft nach `next build`, dass keine Seite still dynamisch
// geworden ist. Läuft als letzter Schritt von `pnpm build` (scripts/routen-waechter.mjs),
// ein Verstoß bricht den Vercel-Build ab und das alte Deployment bleibt live.
//
// Warum: Am 2026-09-24 waren „/" und die vier Detailseiten dynamisch (ƒ), ohne
// dass es jemand merkte. Ein `cookies()`/`headers()`/`await searchParams` tief im
// Render-Baum oder ein fehlendes `generateStaticParams` reicht, und jeder Aufruf
// rendert neu, auf kalter Instanz mit ~50 MB Index aus GCS (4–8 s). Der Quelltext
// sieht dabei unverdächtig aus; die Wahrheit steht nur im Build-Manifest.
//
// Bewusst OHNE Imports: `node --experimental-strip-types` lädt die Datei direkt.

export type Klasse = "statisch" | "isr" | "dynamisch";

export type Prerender = {
  routes: Record<string, { initialRevalidateSeconds: number | false; srcRoute?: string | null }>;
  dynamicRoutes: Record<string, unknown>;
};

export type Erwartung = {
  /** Muss vorgerendert sein (○ oder ●). */
  erwartetIsr: readonly string[];
  /** Darf dynamisch sein; Wert = Begründung. API-Routen sind es ohnehin. */
  erlaubtDynamisch: Readonly<Record<string, string>>;
};

// Interne Routen, das Favicon und Intercepts. Seiten eines Parallel-Slots
// (`app/@modal/…`) fallen über ihren Manifest-Schlüssel weg, nicht über die
// Route: so bleibt eine echte Catch-all-Seite `app/[...slug]` geprüft.
const IGNORIERT = [/^\/_/, /^\/favicon\.ico$/, /^\/\(/];

/**
 * Ordnet jede App-Route ein wie der Build-Log: ○ statisch (in `routes` ohne
 * Revalidate), ● ISR (in `routes` mit Revalidate, oder als Template in
 * `dynamicRoutes`), ƒ dynamisch (in keinem der beiden).
 */
export function klassifiziere(
  appPfade: Record<string, string>,
  prerender: Prerender,
): Map<string, Klasse> {
  const vorgerendert = new Map<string, Klasse>();
  for (const [pfad, r] of Object.entries(prerender.routes)) {
    const route = r.srcRoute ?? pfad;
    const klasse: Klasse = r.initialRevalidateSeconds === false ? "statisch" : "isr";
    if (vorgerendert.get(route) !== "isr") vorgerendert.set(route, klasse);
  }
  for (const route of Object.keys(prerender.dynamicRoutes)) vorgerendert.set(route, "isr");

  const klassen = new Map<string, Klasse>();
  const routen = Object.entries(appPfade)
    .filter(([datei]) => !datei.startsWith("/@"))
    .map(([, route]) => route);
  for (const route of new Set(routen)) {
    if (IGNORIERT.some((re) => re.test(route))) continue;
    klassen.set(route, vorgerendert.get(route) ?? "dynamisch");
  }
  return klassen;
}

const SYMBOL: Record<Klasse, string> = { statisch: "○", isr: "●", dynamisch: "ƒ" };

export function pruefe(
  klassen: Map<string, Klasse>,
  erwartung: Erwartung,
): { verstoesse: string[]; zeilen: string[] } {
  const verstoesse: string[] = [];
  const erwartet = new Set(erwartung.erwartetIsr);

  for (const route of erwartet) {
    const k = klassen.get(route);
    if (!k) verstoesse.push(`${route}: als ISR erwartet, aber keine Route im Build`);
    else if (k === "dynamisch")
      verstoesse.push(
        `${route}: als ISR erwartet, aber dynamisch (ƒ). cookies()/headers()/searchParams im Render-Baum oder generateStaticParams fehlt?`,
      );
  }
  for (const [route, k] of klassen) {
    const erlaubt = route in erwartung.erlaubtDynamisch;
    if (k !== "dynamisch" && erlaubt)
      verstoesse.push(
        `${route}: steht in ERLAUBT_DYNAMISCH, wird aber vorgerendert. Eintrag streichen und in ERWARTET_ISR aufnehmen`,
      );
    if (k === "dynamisch" && !erlaubt && !erwartet.has(route) && !route.startsWith("/api/"))
      verstoesse.push(
        `${route}: neue dynamische Seite (ƒ). Vorrendern (revalidate + ggf. generateStaticParams) oder mit Begründung in lib/routen-erwartung.ts ERLAUBT_DYNAMISCH eintragen`,
      );
  }

  const zeilen = [...klassen].sort(([a], [b]) => a.localeCompare(b)).map(([r, k]) => `${SYMBOL[k]} ${r}`);
  return { verstoesse, zeilen };
}
