import type { Metadata } from "next";
import { getStoryalarmIndex } from "@/lib/storyalarm-data";
import StoryalarmListe from "./storyalarm-liste";

// Storyalarm: die Liste der Funde (mockups/src/storyalarm/variante-6.html,
// Bildschirme 1, 2, 2b, 5, 6). ISR: die Liste kommt als Props aus dem Index
// (klein, ein Eintrag je Fund), der persönliche Zustand (gemerkt, Urteil, neu
// seit dem Besuch) und der Filter aus der URL erst nach dem Mount im Browser.
export const revalidate = 300;

export const metadata: Metadata = {
  title: "Storyalarm · Ratsmonitor",
  robots: { index: false },
};

export default async function StoryalarmSeite() {
  const { funde, stand, fehler } = await getStoryalarmIndex();
  return <StoryalarmListe funde={funde} stand={stand} ladeFehler={fehler && funde.length === 0} />;
}
