// Startet und beendet das PostHog-Browser-Skript (nur im Browser). Wann es
// startet, entscheidet `darfStarten` (posthog-config.ts); hier geht es nur ums
// Wie. Telemetrie darf die App nie stören: jeder Fehler wird gemeldet, nie
// geworfen.
import { reportError } from "../error-reporting/reporter";
import { initOptionen } from "./posthog-config";
import { registriereSitzungsquelle } from "./tracker";
import { trennePosthog, verbindePosthog } from "./ladezeit";

type PosthogModul = typeof import("posthog-js/dist/module.full.no-external");
let instanz: PosthogModul["default"] | null = null;

export async function startePosthog(
  key: string, pseudonym: string, { testkonto = false }: { testkonto?: boolean } = {},
): Promise<void> {
  if (instanz) return;
  try {
    // Das Vollbündel enthält Recorder, Fehler- und Dead-Click-Erfassung, damit
    // zur Laufzeit nichts von PostHog nachgeladen wird (eine Adblock-Fläche
    // weniger). Dynamisch importiert: der Explorer lädt es nicht mit.
    const { default: posthog } = await import("posthog-js/dist/module.full.no-external");
    posthog.init(key, {
      ...initOptionen(pseudonym, { testkonto }),
      loaded: (ph) => {
        // Kein Standort: jede Redakteurin sitzt im selben Haus, und die IP wird im
        // Projekt ohnehin verworfen.
        ph.register({ $geoip_disable: true });
        ph.identify(pseudonym);
        registriereSitzungsquelle(() => ph.get_session_id() || null);
        verbindePosthog({
          capture: (name, props, o) => { ph.capture(name, props, o); },
          register: (props) => ph.register(props),
        });
      },
    } as Parameters<typeof posthog.init>[1]);
    instanz = posthog;
  } catch (err) {
    reportError(err, { action: "posthog-start" });
  }
}

/** Beim Abmelden: Identität lösen, damit ein zweiter Nutzer am selben Rechner
 *  nicht unter dem Pseudonym des ersten weiterläuft. */
export function beendePosthog(): void {
  try {
    trennePosthog();
    instanz?.reset();
    instanz = null;
  } catch (err) {
    reportError(err, { action: "posthog-reset" });
  }
}
