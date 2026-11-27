"use client";

// Kopiert eine Frage an die Pressestelle (oder alle) in die Zwischenablage und
// quittiert am Knopf selbst („Kopiert“), zwei Sekunden lang.

import { useEffect, useRef, useState } from "react";
import { Check, Copy } from "lucide-react";
import { meldeStoryalarmKopiert } from "@/lib/analytics/storyalarm-meldung";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";

export default function KopierKnopf({
  text,
  was,
  label,
  fertig,
}: {
  text: string;
  was: "frage" | "alle_fragen";
  label: string;
  fertig: string;
}) {
  const [stand, setStand] = useState<"bereit" | "fertig" | "fehler">("bereit");
  const t = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (t.current) clearTimeout(t.current);
  }, []);

  const kopieren = async () => {
    addBreadcrumb("action", "storyalarm-kopieren", { was });
    try {
      await navigator.clipboard.writeText(text);
      setStand("fertig");
      meldeStoryalarmKopiert(was);
    } catch (err) {
      setStand("fehler");
      reportError(err, { action: "storyalarm-kopieren", was });
    }
    if (t.current) clearTimeout(t.current);
    t.current = setTimeout(() => setStand("bereit"), 2000);
  };

  return (
    <button type="button" className={`btn btn-sm sa-kopieren${stand === "fertig" ? " is-fertig" : ""}`} onClick={kopieren}>
      {stand === "fertig" ? <Check className="ic" aria-hidden="true" /> : <Copy className="ic" aria-hidden="true" />}
      <span aria-live="polite">{stand === "fertig" ? fertig : stand === "fehler" ? "Nicht kopiert" : label}</span>
    </button>
  );
}
