"use client";

// Ein Eintrag im Feed der Heute-Ansicht, mit derselben Knopfleiste wie die
// Vorlagen-Karte (DokumentLeiste): PDF inline samt klebender Leiste, PDF in
// neuem Tab, Anlagen/Beratungsfolge, RIS-Detailseite.
//
// Eigene Komponente, weil die Leiste einen Hook je Eintrag braucht. Der Feed
// trägt nur die Anzahl der Anlagen und die Gremien-Namen der Beratungen (er
// geht an jeden Besucher der Startseite); Anlagen-Liste, Gremien, Termine und
// Beleg lädt der Knopf beim ersten Aufklappen über
// `GET /api/vorlage-extra` nach (lib/vorlage-extra.ts).

import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { Check, Undo2 } from "lucide-react";
import type { FeedEintrag, FeedZiel } from "@/lib/heute";
import type { SummaryDoc } from "@/lib/summary-ui";
import type { VorlageExtra as VorlageExtraDaten } from "@/lib/vorlage-extra";
import { buildGremiumLookup, type Gremium } from "@/lib/gremien";
import { extraLabel, pdfKnopfLabel } from "@/lib/karten-leiste";
import { sitzungPfad } from "@/lib/sitzung-detail";
import { pdfFilename } from "@/lib/pdf-filename";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { meldeGestoppt, stoppuhr } from "@/lib/analytics/ladezeit";
import { formatDatum } from "@/lib/format-date";
import { anzeigeArt, farbKlasse } from "@/lib/vorlagenart";
import DokumentLeiste, { useDokumentLeiste } from "@/app/components/DokumentLeiste";
import VorlageExtra from "@/app/components/VorlageExtra";
import Summary from "@/app/components/Summary";
import LinkLaedt from "@/app/components/LinkLaedt";
import type { Session } from "@/app/components/AppChrome";

type Nachladen =
  | { zustand: "leer" }
  | { zustand: "laedt" }
  | { zustand: "fehler" }
  | { zustand: "ok"; daten: VorlageExtraDaten };

export default function FeedEintragKarte({
  e,
  neu,
  zurueckgenommen,
  meins,
  zeigePunkt,
  summaryDoc,
  ziel,
  session,
  onMerk,
  onOpenGremium,
}: {
  e: FeedEintrag;
  neu: boolean;
  zurueckgenommen: boolean;
  meins: boolean;
  /** Nur mit einem früheren Besuch gibt es gelesen/ungelesen zu zeigen. */
  zeigePunkt: boolean;
  summaryDoc: SummaryDoc | null;
  ziel: FeedZiel | null;
  session: Session | null;
  onMerk: () => void;
  onOpenGremium: (g: Gremium, datum?: string | null) => void;
}) {
  const leiste = useDokumentLeiste({ id: e.quellId, slug: e.slug });
  const [extra, setExtra] = useState<Nachladen>({ zustand: "leer" });
  const abbruch = useRef<AbortController | null>(null);
  useEffect(() => () => abbruch.current?.abort(), []);

  const istVorlage = e.art === "vorlage";
  const label = istVorlage ? extraLabel(e.anlagen, e.beratungen.length > 0) : null;

  function ladeExtra() {
    // Einmal geladen reicht für die Lebensdauer des Eintrags; nach einem
    // Fehler lädt das nächste Aufklappen (oder „Erneut versuchen") neu.
    if (extra.zustand === "ok" || extra.zustand === "laedt") return;
    addBreadcrumb("action", "vorlage-extra-laden", { id: e.quellId });
    const ctrl = new AbortController();
    abbruch.current = ctrl;
    setExtra({ zustand: "laedt" });
    const uhr = stoppuhr();
    fetch(`/api/vorlage-extra?id=${encodeURIComponent(e.quellId)}`, { signal: ctrl.signal })
      .then(async (res) => {
        if (!res.ok) throw new Error(`vorlage-extra ${res.status}`);
        setExtra({ zustand: "ok", daten: (await res.json()) as VorlageExtraDaten });
        meldeGestoppt("anlagen", uhr, { ergebnis: "ok" });
      })
      .catch((err: unknown) => {
        if (ctrl.signal.aborted) return;
        setExtra({ zustand: "fehler" });
        meldeGestoppt("anlagen", uhr, { ergebnis: "fehler" });
        // Sichtbar im Eintrag („Erneut versuchen"); gemeldet wird nur, was
        // kein wackliges Netz war.
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "vorlage-extra-laden", vorlageId: e.quellId });
        }
      });
  }

  const lookup = useMemo(
    () => buildGremiumLookup(extra.zustand === "ok" ? extra.daten.gremien : []),
    [extra]
  );
  const sitzungsLookup = useMemo(
    () => new Map(Object.entries(extra.zustand === "ok" ? extra.daten.sitzungsTermine : {})),
    [extra]
  );

  let extraInhalt: ReactNode = null;
  if (extra.zustand === "laedt") {
    extraInhalt = (
      <div className="exhead" role="status">
        Lädt …
      </div>
    );
  } else if (extra.zustand === "fehler") {
    extraInhalt = (
      <div className="exhead" role="status">
        Anlagen und Beratungsfolge ließen sich nicht laden.{" "}
        <button type="button" className="sum-regenerate-toggle" onClick={ladeExtra}>
          Erneut versuchen
        </button>
      </div>
    );
  } else if (extra.zustand === "ok") {
    const d = extra.daten;
    extraInhalt = (
      <VorlageExtra
        slug={e.slug}
        kommune={e.kommune}
        dokumente={d.dokumente}
        beratungen={d.beratungen}
        lookup={lookup}
        sitzungsLookup={sitzungsLookup}
        kalenderTermine={d.kalenderTermine}
        onOpenGremium={onOpenGremium}
        beschluss={d.beschluss}
      />
    );
  }

  const sitzung = !istVorlage ? sitzungPfad(e.quellId) : null;

  return (
    <article
      className={`hit${zurueckgenommen ? " gelesen" : ""}${meins ? " mine" : ""}${leiste.klassen}`}
    >
      {zeigePunkt && <span className="punkt" aria-hidden="true" />}
      {/* Der Knopf kippt den Zustand in beide Richtungen. Etwas
          zurückzuholen ist genauso ein Bedürfnis wie es
          wegzuklicken: „das schau ich mir später noch mal an". */}
      <button
        type="button"
        className="btn btn-sm btn-ghost merk"
        title={neu ? "Als gelesen markieren" : "Als ungelesen markieren"}
        aria-label={
          neu ? `„${e.titel}" als gelesen markieren` : `„${e.titel}" als ungelesen markieren`
        }
        aria-pressed={!neu}
        onClick={onMerk}
      >
        {neu ? <Check className="ic" aria-hidden="true" /> : <Undo2 className="ic" aria-hidden="true" />}
      </button>
      <div className="card-head" ref={leiste.kopfRef}>
        <div className="hit-meta">
          {/* Vorlagen färbt die Anzeige-Art wie im Explorer, Sitzungsdokumente ihr Doktyp. */}
          <span
            className={`art ${
              e.art === "vorlage" ? farbKlasse(anzeigeArt(e.slug, e.vorlagenart)) : e.doktyp
            }`}
          >
            {e.doktyp}
          </span>
          <span className="kommune-name">{e.kommune}</span>
          <span>·</span>
          <span>{formatDatum(e.datum)}</span>
          {e.kennung && (
            <>
              <span>·</span>
              <span>{e.kennung}</span>
            </>
          )}
        </div>
        <h3>
          {!ziel ? (
            e.titel
          ) : ziel.neuerTab ? (
            // Rückfall auf das PDF (Alt-Eintrag ohne verwertbare
            // Id) — der öffnet wie bisher einen neuen Tab.
            <a href={ziel.href} target="_blank" rel="noopener">
              {e.titel}
            </a>
          ) : (
            // prefetch={false}: 40 Feed-Einträge stehen gleichzeitig
            // im Blickfeld, und Next prefetcht Links beim Eintritt
            // ins Sichtfeld — das wären 40 RSC-Anfragen für Seiten,
            // von denen fast keine geöffnet wird.
            <Link href={ziel.href} prefetch={false}>
              {e.titel}
              <LinkLaedt />
            </Link>
          )}
        </h3>
        {/* Die generierte Kurzfassung — dieselbe Komponente wie auf
            den Explorer-Karten: **…** wird zu echten
            <strong>-Elementen, und eingeloggte Nutzer können die
            Zusammenfassung von hier aus neu erstellen lassen. Ein Klick
            auf den Text führt wie der Titel zu `ziel`. */}
        {summaryDoc && <Summary d={summaryDoc} session={session} ziel={ziel} />}
      </div>
      <DokumentLeiste
        leiste={leiste}
        pdfUrl={e.pdfUrl || null}
        pdfLabel={pdfKnopfLabel(e)}
        titel={e.titel}
        nummer={istVorlage ? e.kennung : null}
        kurztext={e.zusammenfassung?.trim() || ""}
        detailUrl={e.detailUrl || null}
        extraLabel={label}
        extraInhalt={extraInhalt}
        onExtraOeffnen={ladeExtra}
        zusatzLinks={
          sitzung ? (
            <Link className="lnk" href={sitzung} prefetch={false}>
              Zur Sitzung
            </Link>
          ) : null
        }
        downloadFilename={(src) =>
          pdfFilename(
            istVorlage
              ? { stadt: e.stadt, vorlagennummer: e.kennung, betreff: e.titel, rolle: "vorlage", fallback: src }
              : // Ohne Sitzungsdatum (der Feed trägt nur die Anzeige-Kennung)
                // hießen zwei Niederschriften desselben Gremiums gleich; dann
                // lieber der Original-Dateiname.
                { fallback: src }
          )
        }
      />
    </article>
  );
}
