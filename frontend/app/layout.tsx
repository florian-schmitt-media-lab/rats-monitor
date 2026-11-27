import type { Metadata } from "next";
import { Source_Sans_3 } from "next/font/google";
import "./globals.css";
import AppChrome from "@/app/components/AppChrome";
import ExplorerVorladen from "@/app/components/ExplorerVorladen";
import { BeobachtetProvider } from "@/app/components/BeobachtetProvider";
import { AnalyticsWrapper } from "@/app/components/AnalyticsWrapper";
import UsageTracker from "@/app/components/UsageTracker";
import PosthogTracker from "@/app/components/PosthogTracker";
import LadezeitTracker from "@/app/components/LadezeitTracker";
import { BreadcrumbsProvider } from "@/lib/error-reporting/BreadcrumbsProvider";
import { kopfScript } from "@/lib/darstellung";
import { heuteKopfScript } from "@/lib/heute-kopf";
import { heuteSpalteScript } from "@/lib/heute-spalte";

// Source Sans 3 (OFL) ist die Schrift der App. next/font hostet sie selbst
// aus, das spart den Fremd-Request an Google und die Layoutverschiebung beim
// Nachladen.
const grundschrift = Source_Sans_3({
  subsets: ["latin"],
  display: "swap",
  variable: "--font-grund",
});

export const metadata: Metadata = {
  title: "Ratsmonitor",
  description:
    "Vorlagen, Protokolle und Tagesordnungen aus kommunalen Ratsinformationssystemen in Niedersachsen und Schleswig-Holstein.",
  robots: { index: false, follow: false },
};

export default function RootLayout({
  children,
  modal,
}: Readonly<{ children: React.ReactNode; modal?: React.ReactNode }>) {
  return (
    <html lang="de" className={grundschrift.variable} suppressHydrationWarning>
      <head>
        {/* Kein-Flash: läuft synchron beim HTML-Parsen, VOR dem ersten Paint,
            und setzt Farbschema und Textgröße aus dem Geräte-Spiegel
            (localStorage). Ohne gespeicherte Wahl bleiben die Attribute
            ungesetzt → Farbschema folgt dem System, Textgröße ist „Mittel".
            Das Konto (/api/preferences) zieht erst nach dem Mount nach, s.
            lib/darstellung.ts. Bewusst kein cookies() hier: das nähme
            /explorer das ISR.
            (Muster: node_modules/next/dist/docs/.../preventing-flash-before-hydration.md) */}
        {/* Im selben Script: welcher Gebiets-Hinweis beim letzten Besuch oben
            auf Heute stand, damit sein Platzhalter vor dem ersten Paint die
            richtige Höhe hat (lib/heute-kopf). Und die angepasste Seitenspalte
            auf Heute: Reihenfolge und Ausgeblendetes als CSS-Variablen, bis
            React sie echt gerendert hat (lib/heute-spalte). */}
        <script
          dangerouslySetInnerHTML={{
            __html: `${kopfScript()};${heuteKopfScript()};${heuteSpalteScript()}`,
          }}
        />
        {/* Wann der Server dieses HTML erzeugt hat. Die Ladezeit-Messung
            unterscheidet damit „für diesen Aufruf gerechnet" von „aus dem
            Cache" (lib/analytics/ladezeit-regeln.ts, dokumentMesswerte). Gilt
            nur für den vollen Seitenaufruf: bei Seitenwechseln im Router
            rendert das Layout nicht neu. */}
        <meta name="rm-erzeugt" content={new Date().toISOString()} />
      </head>
      <body>
        {/* Warmlauf für den Explorer — bewusst als ERSTES im Body und nicht
            aus dem Bundle heraus: das Skript soll beim HTML-Parsen laufen,
            rund eine Sekunde bevor der Router überhaupt existiert. Warum,
            Messwerte und Grenzen: lib/vorladen.ts. */}
        <ExplorerVorladen />
        <BreadcrumbsProvider>
          {/* AppChrome trägt Kopfleiste, Anmeldezustand und Feedback-Modal für
              ALLE Bereiche. Welche Seiten die Leiste bekommen, entscheidet
              zeigtKopfleiste() in lib/navigation.ts — der PDF-Viewer und die
              Admin-Seiten hinter dem Passwort-Gate bleiben ohne. */}
          <AppChrome>
            {/* Hält „wen beobachte ich" für Liste, Übersicht und Dossier an
                einer Stelle. Er lädt NICHTS von sich aus — erst wenn eine
                Personen-Oberfläche ihn anfordert. Deshalb kostet er Heute,
                Explorer und PDF-Viewer keinen einzigen Aufruf. */}
            <BeobachtetProvider>
              {children}
              {modal}
            </BeobachtetProvider>
            <PosthogTracker />
          </AppChrome>
        </BreadcrumbsProvider>
        <AnalyticsWrapper />
        <UsageTracker />
        <LadezeitTracker />
      </body>
    </html>
  );
}
