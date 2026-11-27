// analytics: Bestätigungsseite für den Betreiber; die Freischaltung meldet die Server Action
import type { Metadata } from "next";
import { Landmark } from "lucide-react";
import { getUserSession } from "@/lib/user-session";
import { istZugangAdmin } from "@/lib/zugang-pruefung";
import { pruefeZugangToken } from "@/lib/zugang-token";
import { loeseZiel } from "@/lib/zugang-ablauf";
import { wartende, type Wartend } from "@/lib/zugang-anfrage";
import { ladeFreigaben, zugangDeps } from "@/lib/zugang-store";
import { freigabeFuer } from "@/lib/zugang-freigaben";
import { reportServerError } from "@/lib/error-reporting/server-reporter";
import { FreischaltForm } from "./freischalt-form";

export const metadata: Metadata = {
  title: "Zugang freischalten · Ratsmonitor",
  robots: { index: false, follow: false },
};

/**
 * Ziel der Knöpfe in der Mail an den Betreiber zu einem abgewiesenen Login
 * (lib/zugang-ablauf.ts). Der Aufruf allein ändert nichts: Mail-Scanner öffnen
 * Links vorab. Freigeschaltet wird erst über den Knopf (Server Action), und
 * nur mit der Session eines Admins; der Link allein reicht nie.
 */
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const t = (await searchParams).t;
  const token = Array.isArray(t) ? t[0] : (t ?? "");
  const session = await getUserSession();

  let inhalt: React.ReactNode;
  if (!session || !istZugangAdmin(session.email, process.env.ZUGANG_ADMIN_EMAILS)) {
    inhalt = <h1>Diese Seite ist für den Betreuer des Ratsmonitors</h1>;
  } else {
    const ziel = pruefeZugangToken(token, process.env.USER_SESSION_SECRET ?? "", Date.now());
    let geladen:
      | { wert: string; art: "domain" | "adresse"; offen: Wartend[]; schonFrei: boolean }
      | null
      | "fehler" = null;
    if (ziel) {
      try {
        const deps = zugangDeps({ route: "zugang-freischalten-seite", url: "/zugang/freischalten" });
        const anfragen = await deps.ladeAnfragen();
        const z = loeseZiel(ziel, anfragen, deps.secret);
        const probe = z && (z.art === "domain" ? `x@${z.wert}` : z.wert);
        geladen = z && {
          wert: z.wert,
          art: z.art,
          offen: wartende(anfragen, z),
          schonFrei: Boolean(probe && freigabeFuer(await ladeFreigaben(), probe)),
        };
      } catch (err) {
        await reportServerError(err, {
          source: "server-api",
          url: "/zugang/freischalten",
          custom_context: { route: "zugang-freischalten-seite" },
        });
        geladen = "fehler";
      }
    }
    if (geladen === "fehler") {
      inhalt = (
        <>
          <h1>Die Anfrage lässt sich gerade nicht laden</h1>
          <p>Lade die Seite in ein paar Minuten neu.</p>
        </>
      );
    } else if (!geladen) {
      inhalt = (
        <>
          <h1>Dieser Link ist abgelaufen oder ungültig</h1>
          <p>Versucht die Person es erneut, kommt eine neue Mail mit frischem Link.</p>
        </>
      );
    } else if (geladen.schonFrei && geladen.offen.length === 0) {
      inhalt = <h1>{geladen.wert} ist freigeschaltet</h1>;
    } else {
      const n = geladen.offen.length;
      inhalt = (
        <FreischaltForm
          token={token}
          wert={geladen.wert}
          knopf={n === 0 ? "Freischalten" : `Freischalten und ${n === 1 ? "eine Person" : `${n} Personen`} benachrichtigen`}
        >
          <h1>{geladen.wert} freischalten</h1>
          {geladen.art === "domain" && (
            <p>Danach kann sich jede Adresse auf dieser Domain anmelden.</p>
          )}
          {geladen.art === "domain" && n > 0 && (
            <>
              <p className="zugang-liste-titel">Warten auf die Freischaltung:</p>
              <ul className="zugang-liste">
                {geladen.offen.map((w) => (
                  <li key={w.email}>
                    {w.email}
                    {w.name ? <span> ({w.name})</span> : null}
                  </li>
                ))}
              </ul>
            </>
          )}
        </FreischaltForm>
      );
    }
  }

  return (
    <div className="anmelden zugang">
      <div className="anmelden-schleier" aria-hidden="true" />
      <main className="anmelden-karte">
        <div className="anmelden-marke">
          <Landmark className="brand-mark" aria-hidden="true" />
          <span className="anmelden-titel">Ratsmonitor</span>
        </div>
        {inhalt}
      </main>
    </div>
  );
}
