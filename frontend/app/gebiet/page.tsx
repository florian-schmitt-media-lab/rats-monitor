import type { Metadata } from "next";
import { getGebietsDaten } from "@/lib/gebiet-daten-server";
import GebietClient from "./gebiet-client";

export const revalidate = 300;

export const metadata: Metadata = {
  title: "Mein Gebiet · Ratsmonitor",
  description: "Die Kommunen wählen, für die dieser Zugang zuständig ist.",
};

/**
 * Die Seite bleibt bewusst erreichbar, obwohl beide Einstiege in der App
 * inzwischen dasselbe als Vollbild-Modal öffnen (s. `GebietModal`): Lesezeichen
 * und geteilte Links sollen weiter funktionieren, und die Route steht im
 * Proxy-Matcher.
 *
 * Aggregate und Cache liegen in `lib/gebiet-daten-server.ts` — dieselbe Quelle,
 * aus der sich auch das Modal über `/api/gebiet-daten` bedient. So wird der
 * 6-MB-Index nicht zweimal ausgewertet.
 */
export default async function Page() {
  const { kommunen, wirkung, erfassung } = await getGebietsDaten();
  return (
    <GebietClient kommunen={kommunen} wirkung={wirkung} erfassung={erfassung} />
  );
}
