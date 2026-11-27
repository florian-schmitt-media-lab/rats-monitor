"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { Bell, FileText, RefreshCw } from "lucide-react";
import { useBeobachtet } from "./BeobachtetProvider";
import { ReiterSeite, useReiterMeldung } from "./DossierReiter";
import { aboFuerPerson } from "@/lib/beobachtet";
import {
  istMeldungUngelesen,
  meldungsSchluessel,
  meldungsZiel,
  meldungsZusammenfassung,
} from "@/lib/meldungen";
import { leseLetztenBesuch, leseMeldungenGelesen, merkeMeldungenGelesen } from "@/lib/besuch";
import { formatDatum } from "@/lib/format-date";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";

// „Seit du beobachtest" — die Liste dessen, was zu dieser Person gemeldet
// wurde.
//
// WARUM es diesen Abschnitt gibt: Die Zahl an der Zeile („10") war bis hierhin
// eine Sackgasse. Sie stand in der Seitenspalte der Heute-Ansicht und auf
// `/personen`, aber die zehn Dokumente selbst waren in der Oberfläche NIRGENDS
// aufgelistet — nur in den Abo-Mails. Hier ist der Ort dafür: eine Zeile je
// Meldung, jede mit dem Weg zum Dokument.
//
// **Ansehen heißt gelesen.** Wer diesen Abschnitt sieht, hat die Meldungen
// gesehen; ein zusätzlicher Knopf „als gelesen markieren" wäre eine Handlung
// für etwas, das gerade passiert ist. Deshalb schreibt der Abschnitt beim
// Erscheinen die Schlüssel in den Gelesen-Speicher, und die Zahl auf Heute
// sinkt beim nächsten Aufruf. Was gelesen wurde, VERSCHWINDET aber nicht: die
// Liste bleibt vollständig, nur die Kennzeichnung „neu" fällt weg — sonst
// wäre der Weg vom Zähler hierher eine Falle (klicken, und die Liste ist leer).
export function PersonMeldungen({ personId }: { personId: string }) {
  const beobachtet = useBeobachtet();
  const aktiviere = beobachtet?.aktiviere;
  useEffect(() => {
    aktiviere?.();
  }, [aktiviere]);

  // Der Zustand des Browsers steht erst nach dem Mount fest (die Seite ist
  // server-gerendert). Vorher gilt: nichts ungelesen.
  const [letzterBesuch, setLetzterBesuch] = useState<string | null>(null);
  const [gelesen, setGelesen] = useState<ReadonlySet<string>>(new Set());
  useEffect(() => {
    setLetzterBesuch(leseLetztenBesuch(window.localStorage));
    setGelesen(leseMeldungenGelesen(window.localStorage));
  }, []);

  const abo = aboFuerPerson(beobachtet?.abos, personId);
  const meldungen = useMemo(() => {
    const liste = [...(abo?.meldungen ?? [])];
    // Jüngste zuerst: die Frage lautet „was gab es zuletzt", nicht „womit fing
    // es an".
    liste.sort((a, b) => (a.gemeldet_am < b.gemeldet_am ? 1 : -1));
    return liste;
  }, [abo]);

  // Ansehen heißt gelesen — aber erst, wenn wirklich etwas dasteht.
  const aboId = abo?.id ?? "";
  const schluessel = useMemo(
    () => meldungen.map((m) => meldungsSchluessel(aboId, m)),
    [aboId, meldungen]
  );
  useEffect(() => {
    if (schluessel.length === 0) return;
    merkeMeldungenGelesen(window.localStorage, schluessel);
    addBreadcrumb("action", "person-meldungen-gelesen", {
      person: personId,
      anzahl: schluessel.length,
    });
  }, [schluessel, personId]);

  // Ohne Abo (nicht beobachtet, nicht angemeldet, Dienst aus) gibt es hier
  // nichts zu zeigen — und ausdrücklich keinen leeren Abschnitt, der nach
  // einem Fehler aussieht. Deshalb bleibt auch der Reiter weg.
  const leer = !abo || meldungen.length === 0;
  useReiterMeldung("meldungen", { verborgen: leer, anzahl: meldungen.length });
  if (leer) return null;

  return (
    <ReiterSeite id="meldungen">
      <p className="person-meldungen-sub">
        {meldungen.length === 1
          ? "1 Meldung an dein Abo"
          : `${meldungen.length} Meldungen an dein Abo`}
      </p>
      <ul className="person-meldungen">
        {meldungen.map((m, i) => {
          const ziel = meldungsZiel(m, abo?.person?.nachname ?? "");
          const neu = istMeldungUngelesen(aboId, m, letzterBesuch, gelesen);
          return (
            <li key={`${m.id ?? m.gemeldet_am}-${i}`} className="person-meldung">
              <span className="ic-wrap" aria-hidden="true">
                {m.art === "stammdaten" ? (
                  <RefreshCw className="ic" />
                ) : (
                  <FileText className="ic" />
                )}
              </span>
              <span className="b">
                {ziel ? (
                  <Link className="t" href={ziel} prefetch={false}>
                    {m.text || m.titel}
                  </Link>
                ) : (
                  <span className="t">{m.text || m.titel}</span>
                )}
                {meldungsZusammenfassung(m) && (
                  <span className="r">{meldungsZusammenfassung(m)}</span>
                )}
                <span className="r">
                  {[m.stadt, formatDatum(m.gemeldet_am)].filter(Boolean).join(" · ")}
                </span>
              </span>
              {neu && (
                <span className="neu" title="Seit deinem letzten Besuch gemeldet">
                  <Bell className="ic" aria-hidden="true" />
                  neu
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </ReiterSeite>
  );
}
