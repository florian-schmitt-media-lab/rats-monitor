"use client";
// analytics: nur das Neuigkeiten-Panel öffnen, Autocapture reicht

// „Was ist neu?"-Knopf in der klebenden Kopfleiste: öffnet ein Popover mit den
// jüngsten nutzersichtbaren Änderungen (lib/changelog.ts). Ein Punkt am Button
// signalisiert ungelesene Einträge; „gelesen bis" liegt in localStorage und
// wird erst nach dem Mount gelesen — SSR und erster Client-Render zeigen
// keinen Punkt, sonst gäbe es eine Hydration-Mismatch (gleiches Muster wie
// Theme-Präferenz und URL-Filter-Sync).

import { useEffect, useState } from "react";
import { Sparkles } from "lucide-react";
import Popover from "@/app/components/Popover";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import {
  CHANGELOG,
  hasUnread,
  markChangelogSeen,
  readSeenChangelogDate,
} from "@/lib/changelog";
import { formatDatum } from "@/lib/format-date";
import { parseBold } from "@/lib/parse-bold";

export default function WhatsNew() {
  const [open, setOpen] = useState(false);
  const [unread, setUnread] = useState(false);

  useEffect(() => {
    setUnread(hasUnread(CHANGELOG, readSeenChangelogDate()));
  }, []);

  // Ohne Einträge gibt es nichts zu zeigen -> Button gar nicht rendern.
  if (CHANGELOG.length === 0) return null;

  const openPanel = () => {
    addBreadcrumb("action", "was-ist-neu-geoeffnet", { unread });
    markChangelogSeen(CHANGELOG);
    setUnread(false);
    setOpen(true);
  };

  return (
    <>
      <button
        type="button"
        className="head-btn"
        onClick={openPanel}
        aria-label={unread ? "Was ist neu? Es gibt neue Einträge" : "Was ist neu?"}
      >
        <Sparkles className="ic" aria-hidden="true" />
        <span className="head-btn-label">Was ist neu?</span>
        {unread && <span className="whatsnew-dot" aria-hidden="true" />}
      </button>

      {open && (
        <Popover
          onClose={() => setOpen(false)}
          className="popover-changelog"
          ariaLabel="Was ist neu?"
        >
          <div className="popover-head">
            <h3>Was ist neu?</h3>
            <div className="popover-sub">
              Die jüngsten Verbesserungen am Ratsmonitor
            </div>
          </div>
          <div className="popover-body changelog-body">
            {CHANGELOG.map((e) => (
              <section className="changelog-entry" key={`${e.date}-${e.title}`}>
                <div className="changelog-date">{formatDatum(e.date)}</div>
                <h4>{e.title}</h4>
                <ul>
                  {/* **fett** wie in den Kurzzusammenfassungen — der
                      Sommer-Update-Eintrag gliedert damit seine Punkte.
                      Bewusst als echte Elemente statt dangerouslySetInnerHTML. */}
                  {e.items.map((item, i) => (
                    <li key={i}>
                      {parseBold(item).map((seg, j) =>
                        seg.bold ? <strong key={j}>{seg.text}</strong> : seg.text
                      )}
                    </li>
                  ))}
                </ul>
                {e.images?.map((img) => (
                  <figure className="changelog-fig" key={img.src}>
                    {/* Screenshots aus public/ — statisch, kein next/image nötig. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={img.src} alt={img.alt} loading="lazy" />
                    <figcaption>{img.caption}</figcaption>
                  </figure>
                ))}
              </section>
            ))}
          </div>
        </Popover>
      )}
    </>
  );
}
