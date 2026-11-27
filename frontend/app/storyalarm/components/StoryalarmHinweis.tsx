"use client";

// Querverweise des Storyalarms auf anderen Seiten (docs/storyalarm.md,
// Ausgabewege): die kompakte Zeile auf Vorlage, Personendossier, Gremium und
// Sitzung, dazu der Kasten auf Heute. Daten kommen vom Server als schlanke
// `HinweisFund`-Liste (lib/storyalarm-data.getStoryalarmHinweise bzw.
// lib/storyalarm.heuteFunde), Wortlaut aus lib/storyalarm.ts.
//
// Analytics: der Klick merkt sich seine Seite (`merkeStoryalarmVerweis`), die
// Fundseite meldet beim Öffnen `storyalarm_fund_geoeffnet` mit diesem `weg`.
// Leer heißt: nichts rendern.

import { useState } from "react";
import Link from "next/link";
import { Siren } from "lucide-react";
import MehrKnopf from "@/app/components/MehrKnopf";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { merkeStoryalarmVerweis, type VerweisWeg } from "@/lib/analytics/storyalarm-meldung";
import {
  HEUTE_KASTEN,
  fundHref,
  gefundenAm,
  hinweisKopf,
  kategorieKurz,
  type HinweisFund,
} from "@/lib/storyalarm";

function FundLink({ f, weg }: { f: HinweisFund; weg: VerweisWeg }) {
  return (
    <Link
      href={fundHref(f.id)}
      prefetch={false}
      className="sa-verweis-link"
      onClick={() => {
        addBreadcrumb("action", "storyalarm-verweis", { weg, fund: f.id });
        merkeStoryalarmVerweis(weg, f.id);
      }}
    >
      {f.titel}
    </Link>
  );
}

/** Die Zeile „Storyalarm: <Titel>“, bei mehreren Funden mit Liste. */
export default function StoryalarmHinweis({ funde, weg }: { funde: readonly HinweisFund[]; weg: VerweisWeg }) {
  if (funde.length === 0) return null;
  const einer = funde.length === 1;
  return (
    <aside className="sa-verweis" aria-label="Storyalarm">
      <Siren className="ic sa-verweis-ic" aria-hidden="true" />
      {einer ? (
        <p className="sa-verweis-text">
          <b>{hinweisKopf(1)}</b> <FundLink f={funde[0]} weg={weg} />{" "}
          <span className="sa-verweis-kat">{kategorieKurz(funde[0].kategorie)}</span>
        </p>
      ) : (
        <div className="sa-verweis-text">
          <b>{hinweisKopf(funde.length)}</b>
          <ul className="sa-verweis-liste">
            {funde.map((f) => (
              <li key={f.id}>
                <FundLink f={f} weg={weg} /> <span className="sa-verweis-kat">{kategorieKurz(f.kategorie)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </aside>
  );
}

const HEUTE_SICHTBAR = 3;

/**
 * Der Kasten auf Heute: neue Funde der letzten 14 Tage aus dem eigenen Gebiet.
 * `vorProfil`: das Gebiet steht noch nicht fest; dann blendet das CSS ihn aus,
 * wenn das Head-Script `data-heute-sa="aus"` gesetzt hat (lib/heute-kopf).
 */
export function StoryalarmHeuteKasten({
  funde,
  vorProfil = false,
}: {
  funde: readonly HinweisFund[];
  vorProfil?: boolean;
}) {
  const [offen, setOffen] = useState(false);
  if (funde.length === 0) return null;
  const sichtbar = offen ? funde : funde.slice(0, HEUTE_SICHTBAR);
  return (
    <section
      className={`kachel sa-verweis-kasten${vorProfil ? " ist-vorlaeufig" : ""}`}
      aria-labelledby="sa-heute-titel"
    >
      <div className="kachel-kopf">
        <Siren className="ic" style={{ color: "var(--accent)" }} aria-hidden="true" />
        <h2 id="sa-heute-titel">{HEUTE_KASTEN.titel}</h2>
        <span className="sa-verweis-zeitraum">{HEUTE_KASTEN.zeitraum}</span>
      </div>
      <ul className="sa-verweis-kasten-liste">
        {sichtbar.map((f) => (
          <li key={f.id}>
            <FundLink f={f} weg="heute" />
            <span className="sa-verweis-meta">
              <span className="sa-verweis-kat">{kategorieKurz(f.kategorie)}</span>
              <span>{gefundenAm(f.gefunden_am)}</span>
            </span>
          </li>
        ))}
      </ul>
      <MehrKnopf
        versteckt={funde.length - HEUTE_SICHTBAR}
        offen={offen}
        einzahl="weiteren Fund"
        mehrzahl="weitere Funde"
        onClick={() => {
          setOffen(!offen);
          addBreadcrumb("action", "heute-storyalarm-aufklappen", { offen: !offen });
        }}
      />
      <div className="kachel-fuss sa-verweis-fuss">
        <Link href="/storyalarm" className="sa-verweis-alle">
          {HEUTE_KASTEN.alle}
        </Link>
      </div>
    </section>
  );
}
