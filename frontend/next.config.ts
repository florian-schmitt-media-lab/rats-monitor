import type { NextConfig } from "next";
import { alteExplorerLinkUmleitungen } from "./lib/explorer-link";

const nextConfig: NextConfig = {
  // Agent-Regeln stehen in der CLAUDE.md; `next dev` soll weder eine AGENTS.md anlegen
  // noch den Block dort auf seine Fassung umschreiben.
  agentRules: false,
  // posthog-js sendet an `/kanal/e/`, `/kanal/flags/` (mit Schrägstrich). Next
  // leitete das sonst per 308 auf den Pfad ohne um: ein zweiter Roundtrip je
  // Ereignis und ein Ausfallpunkt für Beacons beim Verlassen der Seite. Den
  // Redirect für alle übrigen Pfade macht jetzt `proxy.ts`.
  skipTrailingSlashRedirect: true,

  experimental: {
    // Client-Cache des App-Router-Navigators (docs/01-app/03-api-reference/
    // 05-config/01-next-config-js/staleTimes.md).
    //
    // WARUM: Seit Next 15 ist `dynamic` auf 0 vorbelegt — eine dynamische
    // Seite wird bei JEDEM Wechsel neu vom Server geholt. Für /explorer heißt
    // das rund 8 MB RSC-Payload (~950 KB komprimiert) pro Klick, gemessen
    // ~0,7–1,1 s auf schneller Leitung. Beim Hin- und Herwechseln zwischen
    // Heute und Explorer zahlt man den Preis jedes Mal aufs Neue.
    //
    // 300 s ist bewusst dieselbe Spanne wie EXPLORER_REVALIDATE und die TTL des
    // Server-Caches in lib/explorer-data.ts: Der Server hielte in diesem
    // Fenster ohnehin denselben Stand vor, der Roundtrip brächte also keine
    // neueren Daten. Nichts geht dadurch länger stale als vorher.
    //
    // Für den Anmeldezustand unbedenklich: An- und Abmelden laufen über einen
    // vollen Seiten-Reload (app/components/AppChrome.tsx, app/login/page.tsx)
    // und leeren den Client-Cache komplett.
    staleTimes: { dynamic: 300, static: 300 },
  },

  async redirects() {
    return [
      // Geteilte Alt-Links `/?q=…` gehören auf den Explorer. Als Regel hier
      // und nicht in app/page.tsx, damit die Startseite ISR bleibt
      // (lib/explorer-link.ts).
      ...alteExplorerLinkUmleitungen(),
      // „Meine Themen" ist seit 2026-10 die Kachel „Themen" auf /abos
      // (mockups/src/gremien-abos/variante-G.html). Nur die Übersicht zieht um:
      // Anlegen (/themen-monitoring/neu) und Bearbeiten bleiben, die Quelle
      // passt deshalb exakt und nicht auf Unterpfade. Eine Query wie `?neu=`
      // aus alten Links reicht Next an das Ziel weiter.
      {
        source: "/themen-monitoring",
        destination: "/abos?art=themen",
        permanent: false,
      },
      // Die Interface-Entwürfe liegen als statische Dateien unter
      // public/redesign-entwurf/. Next liefert aus public/ nur exakte
      // Dateipfade aus und kennt dort keinen Verzeichnis-Index, ohne diese
      // Regel wäre der Kurzpfad also 404.
      //
      // Bewusst ein Redirect und kein Rewrite: bei einem Rewrite bliebe die
      // Adresse /redesign-entwurf stehen, und der Browser löste die relativen
      // Verweise der Seite dann gegen "/" statt gegen "/redesign-entwurf/"
      // auf. Die Übersicht käme an, aber kein einziger Link darin würde
      // funktionieren. Der Redirect setzt die Adresse auf die Datei, damit
      // die Entwürfe untereinander verlinkt bleiben.
      {
        source: "/redesign-entwurf",
        destination: "/redesign-entwurf/index.html",
        permanent: false,
      },
    ];
  },
};

export default nextConfig;
