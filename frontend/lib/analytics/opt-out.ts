// Opt-out geteilt mit Vercel Analytics: derselbe localStorage-Schlüssel und
// dieselbe ?no-track/?track-Logik wie in AnalyticsWrapper. resolveOptOut ist der
// reine Kern (DOM-frei, getestet); AnalyticsWrapper und der Tracker nutzen ihn.

export const OPT_OUT_STORAGE_KEY = "vercel-analytics-opt-out";

export type OptOutResolution = {
  optedOut: boolean;
  persist: "set" | "clear" | null;
};

export function resolveOptOut(search: string, stored: string | null): OptOutResolution {
  const params = new URLSearchParams(search);
  if (params.has("no-track")) return { optedOut: true, persist: "set" };
  if (params.has("track")) return { optedOut: false, persist: "clear" };
  return { optedOut: stored === "1", persist: null };
}

// DOM-Helfer: synchron nutzbar aus dem Tracker. Serverseitig (kein window)
// bewusst true — dann wird nie getrackt, wo es kein Opt-out-Signal geben kann.
export function isOptedOut(): boolean {
  if (typeof window === "undefined") return true;
  try {
    return window.localStorage.getItem(OPT_OUT_STORAGE_KEY) === "1";
  } catch {
    return false;
  }
}
