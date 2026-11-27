// analytics: Hülle, der Klick meldet sich in StoryalarmHinweis

// Server-Hülle für den Storyalarm-Hinweis in Server-Komponenten, die an mehreren
// Stellen stecken (PersonProfile: /person/<id>, Modal, /personen?p=). Der Join
// läuft hier statt an jedem Aufrufer, sonst bekäme ihn nur der zuerst gebaute
// Weg. Seiten mit Client-Ansicht holen die Funde selbst und reichen sie als
// Prop durch (Vorlage, Gremium, Sitzung).

import { getStoryalarmHinweise, type Verweise } from "@/lib/storyalarm-data";
import type { VerweisWeg } from "@/lib/analytics/storyalarm-meldung";
import StoryalarmHinweis from "./StoryalarmHinweis";

export default async function StoryalarmVerweis({
  art,
  kennungen,
  weg,
}: {
  art: keyof Verweise;
  kennungen: string[];
  weg: VerweisWeg;
}) {
  const funde = await getStoryalarmHinweise(art, kennungen);
  return <StoryalarmHinweis funde={funde} weg={weg} />;
}
