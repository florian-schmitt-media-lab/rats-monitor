"use client";
// analytics: reine Navigation zurück, der Seitenaufruf zählt

import type { MouseEvent } from "react";
import { ArrowLeft } from "lucide-react";

// "← Explorer"-Link in der /pdf-Leiste. Wurde die Seite über den "neuer Tab"-
// Button aus dem Explorer geöffnet (closeTab), schließt ein einfacher Linksklick
// stattdessen den Tab — der Browser fokussiert dann wieder den ursprünglichen
// Explorer-Tab mit Scroll-Position und Filtern. Bleibt ein echtes <a href="/explorer">:
// ohne JS, bei modifizierten Klicks (neuer Tab/Fenster) und falls der Browser
// window.close() verweigert, greift die normale Navigation zum Explorer.
export default function ExplorerBackLink({ closeTab }: { closeTab: boolean }) {
  function handleClick(e: MouseEvent<HTMLAnchorElement>) {
    // Modifizierte Klicks (Cmd/Ctrl/Shift/Alt, Mittelklick) unangetastet lassen —
    // die sollen wie beim normalen Link ein neues Fenster/Tab öffnen. Tastatur-
    // Aktivierung (Enter) feuert einen einfachen Linksklick (button 0, keine
    // Modifier) und schließt daher bewusst ebenfalls den Tab.
    if (
      e.button !== 0 ||
      e.metaKey ||
      e.ctrlKey ||
      e.shiftKey ||
      e.altKey
    ) {
      return;
    }
    e.preventDefault();
    window.close();
    // Falls der Browser das Schließen verweigert (z.B. Tab nicht per Skript/Link
    // geöffnet), bleibt die Seite bestehen → normal zum Explorer navigieren.
    window.setTimeout(() => {
      window.location.href = "/";
    }, 150);
  }

  return (
    <a
      href="/explorer"
      onClick={closeTab ? handleClick : undefined}
      // Screenreadern ansagen, dass hier der Tab geschlossen wird (statt zu
      // navigieren) — ein „change of context", der sonst überraschen würde.
      aria-label={closeTab ? "Diesen Tab schließen und zurück zum Explorer" : undefined}
    >
      <ArrowLeft className="ic" aria-hidden="true" />
      Explorer
    </a>
  );
}
