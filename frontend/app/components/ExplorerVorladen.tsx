// Warmlauf für den Explorer: ein Inline-Skript, das beim HTML-Parsen schon die
// Explorer-Teile holt, die der Lader sonst erst nach der Hydration anfordert.
// Das Warum und die Grenzen stehen in lib/vorladen.ts — hier steht nur, wo es
// hängt.
//
// Das Skript MUSS im ausgelieferten HTML stehen: käme es aus dem Bundle, wäre
// es wieder so spät dran wie der Lader selbst. Es rendert im Wurzel-Layout,
// also auf jeder Seite, und prüft zur Laufzeit, ob es auf der Startseite oder
// dem Explorer steht.

import { vorladeSkript } from "@/lib/vorladen";

export default function ExplorerVorladen() {
  return <script dangerouslySetInnerHTML={{ __html: vorladeSkript() }} />;
}
