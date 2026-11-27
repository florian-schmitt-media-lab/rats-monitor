// Reverse-Proxy des PostHog-Browser-Skripts unter `/kanal` (Pfad s.
// `posthog-config.ts`). Der Proxy (`proxy.ts`) schreibt diese Pfade VOR der
// Anmeldeprüfung auf PostHog um und nimmt dabei das Cookie heraus: sonst
// reiste das signierte Session-Token (`rm_user`) mit jeder Anfrage zu PostHog.
import { KANAL_PFAD } from "./posthog-config";

const EVENTS_HOST = "https://eu.i.posthog.com";
const ASSETS_HOST = "https://eu-assets.i.posthog.com";

/** Das PostHog-Ziel für einen `/kanal/...`-Pfad, sonst null. */
export function kanalZiel(pathname: string, search: string): string | null {
  if (!pathname.startsWith(`${KANAL_PFAD}/`)) return null;
  const rest = pathname.slice(KANAL_PFAD.length);
  const host = rest.startsWith("/static/") || rest.startsWith("/array/") ? ASSETS_HOST : EVENTS_HOST;
  return `${host}${rest}${search}`;
}
