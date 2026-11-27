"use client";
// analytics: Admin-Kuration von Personenprofilen, keine Redaktionsnutzung

import { Fragment, useEffect, useState } from "react";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { naechsterAbgleich } from "@/lib/person-merge-curation";

// Redaktionelle Merge-Kuratierung auf dem Personenprofil. Der Klick speichert
// NUR einen Override (privater Bucket, Audit serverseitig); wirksam wird er
// erst beim nächsten wöchentlichen Personen-Job — deshalb zeigt die UI danach
// dauerhaft den Vormerk-Hinweis (für ALLE Besucher, damit der Zwischenzustand
// nie verwirrt). Buttons sieht nur, wer per Google-SSO angemeldet ist; den
// Login-/Vormerk-Status holt der Client nach dem Mount (die Personen-Seiten
// sind ISR und dürfen nicht wegen cookies() dynamisch werden).

// Das Badge rendert erst nach dem Status-Fetch im Client -> new Date() erzeugt
// keinen Hydration-Mismatch.
const vorgemerkt = () =>
  `Vorgemerkt: wird beim nächsten wöchentlichen Abgleich übernommen (${naechsterAbgleich(new Date())}).`;

type Status = { angemeldet: boolean; pendingMergeWith: string[]; pendingSplit: boolean };

export function MergeCuration({
  profilId,
  zweck,
  possibleMatches = [],
}: {
  profilId: string;
  zweck: "merge" | "split";
  possibleMatches?: { canonical_id: string; name: string }[];
}) {
  const [status, setStatus] = useState<Status | null>(null);
  const [busy, setBusy] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch(`/api/person-merge?profil=${encodeURIComponent(profilId)}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((s) => {
        if (!cancelled && s) setStatus(s);
      })
      .catch((err) => reportError(err, { context: "MergeCuration:status", profilId }));
    return () => {
      cancelled = true;
    };
  }, [profilId]);

  if (!status) return null;

  const post = async (body: Record<string, string>, aktion: string) => {
    setBusy(true);
    setFehler(null);
    addBreadcrumb("action", `Merge-Kuratierung: ${aktion}`, { profilId, ...body });
    try {
      const res = await fetch("/api/person-merge", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`person-merge ${res.status}`);
      setStatus(await res.json());
    } catch (err) {
      setFehler("Speichern fehlgeschlagen, bitte noch einmal versuchen.");
      reportError(err, { context: "MergeCuration:post", profilId, aktion });
    } finally {
      setBusy(false);
    }
  };

  // Vormerk-Badge + (für Angemeldete) der Weg zurück, solange der Wochenlauf
  // die Vormerkung noch nicht angewandt hat. Danach ist nichts mehr pending,
  // Badge und Button verschwinden mit dem nächsten Status-Fetch von selbst.
  const vormerkBadge = (undoBody: Record<string, string>) => (
    <span className="merge-vormerk">
      {vorgemerkt()}
      {status.angemeldet && (
        <button
          type="button"
          className="merge-btn merge-btn-undo"
          disabled={busy}
          onClick={() => post({ action: "undo", ...undoBody }, "rückgängig")}
        >
          Rückgängig
        </button>
      )}
    </span>
  );

  if (zweck === "split") {
    if (status.pendingSplit) {
      return (
        <span className="merge-curation">
          {vormerkBadge({ profil: profilId })}
          {fehler && <span className="merge-fehler">{fehler}</span>}
        </span>
      );
    }
    if (!status.angemeldet) return null;
    return (
      <span className="merge-curation">
        <button
          type="button"
          className="merge-btn"
          disabled={busy}
          onClick={() => post({ action: "split", profil: profilId }, "aufheben")}
        >
          Zusammenführung aufheben
        </button>
        {fehler && <span className="merge-fehler">{fehler}</span>}
      </span>
    );
  }

  // zweck === "merge": je possible-match-Kandidat Button bzw. Vormerk-Badge.
  const relevant = possibleMatches.filter(
    (m) => status.pendingMergeWith.includes(m.canonical_id) || status.angemeldet,
  );
  if (relevant.length === 0) return null;
  return (
    <span className="merge-curation">
      {possibleMatches.map((m) => {
        const pending = status.pendingMergeWith.includes(m.canonical_id);
        if (pending) {
          return (
            <Fragment key={m.canonical_id}>
              {vormerkBadge({ profil: profilId, partner: m.canonical_id })}
            </Fragment>
          );
        }
        if (!status.angemeldet) return null;
        return (
          <button
            key={m.canonical_id}
            type="button"
            className="merge-btn"
            disabled={busy}
            onClick={() =>
              post({ action: "merge", profil: profilId, partner: m.canonical_id }, "zusammenführen")
            }
          >
            Ja, zusammenführen
            {possibleMatches.length > 1 ? `: ${m.name}` : ""}
          </button>
        );
      })}
      {fehler && <span className="merge-fehler">{fehler}</span>}
    </span>
  );
}
