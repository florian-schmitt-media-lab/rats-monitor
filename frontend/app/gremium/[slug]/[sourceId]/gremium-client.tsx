"use client";

// Das Gremienprofil als eigene Seite. Sie ist das Ziel der Gremien-Links im
// Personendossier und der Absprung aus Popover und Sitzungs-Seitenspalte —
// beides Wünsche aus dem Test (31.08. und 08.09.2026): die Gremien sollen
// „per Hyperlink aufrufbar" und „in ihrer zeitgenössischen Zusammensetzung"
// darstellbar sein.
//
// Welche Besetzung hier steht und was danebensteht, hat der Server schon
// entschieden (lib/gremien-stand). Diese Datei rendert nur — dieselbe
// Arbeitsteilung wie in der Sitzungs-Seitenspalte und im Popover.

import { useEffect, useState } from "react";
import Link from "next/link";
import { CalendarDays, ExternalLink, Users } from "lucide-react";
import { FraktionBars } from "@/app/components/GremiumPopover";
import MitgliederListe from "@/app/components/MitgliederListe";
import TrackeEreignis from "@/app/components/TrackeEreignis";
import { GremienAboKnopf } from "@/app/components/GremienAboKnopf";
import StoryalarmHinweis from "@/app/storyalarm/components/StoryalarmHinweis";
import type { HinweisFund } from "@/lib/storyalarm";
import { type BesetzungStand, type UmbruchStand } from "@/lib/gremien-stand";
import {
  explorerHrefFuerGremium,
  gremiumPfad,
  type GremiumVorlage,
} from "@/lib/gremium-detail";
import { istAufgeloest } from "@/lib/gremien";
import { vorlagePfad } from "@/lib/vorlage-detail";
import { formatDatum } from "@/lib/format-date";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";

function StandPille({
  href,
  aktiv,
  kind,
  titel,
  onClick,
}: {
  href: string;
  aktiv: boolean;
  kind: React.ReactNode;
  titel?: string;
  onClick: () => void;
}) {
  return (
    <Link
      className={`gremium-pille${aktiv ? " is-aktiv" : ""}`}
      href={href}
      prefetch={false}
      title={titel}
      aria-current={aktiv ? "true" : undefined}
      onClick={onClick}
    >
      {kind}
    </Link>
  );
}

export default function GremiumClient({
  slug,
  stadt,
  besetzung,
  fotos,
  staende,
  vorlagen,
  vorlagenGesamt,
  storyalarm = [],
}: {
  /** Portal-Slug und sein Klarname, für das Gremien-Abo. */
  slug: string;
  stadt: string;
  besetzung: BesetzungStand;
  /** Foto-URL je `person_ref`, serverseitig auf die Liste ZUM STAND geschnitten. */
  fotos: Record<string, string>;
  /** Stichtage, die die Daten selbst hergeben (s. umbruchStaende). */
  staende: UmbruchStand[];
  vorlagen: GremiumVorlage[];
  vorlagenGesamt: number;
  /** Storyalarm-Funde, die auf dieses Gremium verweisen (leer: kein Hinweis). */
  storyalarm?: HinweisFund[];
}) {
  const [mitgliederOffen, setMitgliederOffen] = useState(false);
  const g = besetzung.gremium;
  const anzahl = g.mitglieder.length;
  const aufgeloest = istAufgeloest(g);
  const pfadHeute = gremiumPfad(g.id);
  const merke = (stand: string | null) =>
    addBreadcrumb("action", "gremium-stand", { id: g.id, stand });

  useEffect(() => {
    addBreadcrumb("action", "gremium-geoeffnet", { id: g.id });
  }, [g.id]);

  return (
    <div className="wrap gremium-wrap">
      <TrackeEreignis
        name="gremium_opened"
        detail={{ gremium: g.id, stand: besetzung.stand }}
      />
      <div className="sitz-kopf">
        <div className="ga-kopf">
          <div className="ga-kopf-text">
            <div className="eyebrow">
              {[g.kommune, g.art].filter(Boolean).join(" · ") || "Gremium"}
            </div>
            <h1>{g.name}</h1>
            <div className="popover-sub">
              {anzahl > 0
                ? `${anzahl} ${anzahl === 1 ? "Mitglied" : "Mitglieder"}`
                : aufgeloest
                  ? "Aufgelöst"
                  : "Keine Mitglieder verzeichnet"}
              {/* Der Vorsitz steht nur beim heutigen Stand: wer damals den Vorsitz
                  führte, sagen die Daten nicht (s. gremien-stand). */}
              {g.vorsitz && (
                <>
                  {" · Vorsitz: "}
                  <b>{g.vorsitz}</b>
                </>
              )}
            </div>
          </div>
          {/* Abonniert wird das Gremium, nicht der Stand: die Id ist dieselbe,
              egal welcher Stichtag in der Adresse steht. Ein aufgelöstes Gremium
              tagt nicht mehr, ein Abo bliebe stumm. */}
          {!aufgeloest && (
            <GremienAboKnopf
              typ="gremium"
              gremium={{ slug, stadt, id: g.id, name: g.name, kommune: g.kommune ?? null }}
            />
          )}
        </div>
      </div>

      <div className="sitz-grid">
        <main>
          <StoryalarmHinweis funde={storyalarm} weg="gremium" />
          <section className="kachel kachel-pad">
            <div className="eyebrow" style={{ marginBottom: 8 }}>
              <Users className="ic" aria-hidden="true" /> {besetzung.titel}
            </div>

            {/* Der Umschalter kommt nur, wenn es wirklich etwas umzuschalten
                gibt. Wo die Quelle keine Zeiträume führt (bei den meisten Kommunen),
                steht hier nichts — statt eines Knopfes, der immer dieselbe
                Liste zeigt. */}
            {besetzung.historieMoeglich && (staende.length > 0 || besetzung.stichtag) && (
              <div className="gremium-staende">
                {pfadHeute && (
                  <StandPille
                    href={pfadHeute}
                    aktiv={besetzung.stand === "heute" && !besetzung.stichtag}
                    kind="Heutiger Stand"
                    onClick={() => merke(null)}
                  />
                )}
                {/* Der angefragte Stichtag selbst, damit die aktive Auswahl
                    sichtbar bleibt, auch wenn sie kein Umbruchtag ist. */}
                {besetzung.stichtag &&
                  !staende.some((s) => s.stand === besetzung.stichtag) && (
                    <StandPille
                      href={gremiumPfad(g.id, besetzung.stichtag)!}
                      aktiv
                      kind={formatDatum(besetzung.stichtag)}
                      onClick={() => merke(besetzung.stichtag)}
                    />
                  )}
                {staende.map((s) => (
                  <StandPille
                    key={s.stand}
                    href={gremiumPfad(g.id, s.stand)!}
                    aktiv={besetzung.stichtag === s.stand}
                    kind={formatDatum(s.stand)}
                    // Die Zahl macht nachprüfbar, warum gerade dieser Tag
                    // angeboten wird — „Wahlperiode" stünde erfunden da, die
                    // Spalte füllt kein Adapter.
                    titel={`${s.ausgeschieden} Mitgliedschaften endeten an diesem Tag`}
                    onClick={() => merke(s.stand)}
                  />
                ))}
              </div>
            )}

            {besetzung.hinweis && (
              // Warnung nur beim FALSCHEN Stand. Beim historischen Stand ist
              // der Satz ein Vorbehalt zur Fraktionsangabe, keine Warnung vor
              // der Liste — Rot ist hier ausschliesslich Signalfarbe.
              <p
                className={`sitz-hinweis${besetzung.stand === "heute" ? " sitz-hinweis-warn" : ""}`}
              >
                {besetzung.hinweis}
              </p>
            )}
            {/* Ein Stichtag, für den es keine Historie gibt: offen sagen, statt
                die heutige Liste kommentarlos als „damals" auszugeben. */}
            {besetzung.stichtag && besetzung.stand === "heute" && !besetzung.hinweis && (
              <p className="sitz-hinweis">
                Für dieses Gremium liegt keine datierte Mitgliederhistorie vor.
                Gezeigt wird der heutige Stand.
              </p>
            )}

            {anzahl === 0 ? (
              <p className="sitz-hinweis">
                {aufgeloest
                  ? "Dieses Gremium ist aufgelöst — alle Mitgliedschaften sind beendet. Die frühere Besetzung steht in den Personenprofilen."
                  : "Das Ratsinformationssystem führt zu diesem Gremium keine Mitglieder."}
              </p>
            ) : (
              <MitgliederListe
                gremium={g}
                fotos={fotos}
                offen={mitgliederOffen}
                onToggle={() => setMitgliederOffen(!mitgliederOffen)}
              />
            )}
          </section>
        </main>

        <aside className="sitz-sp">
          {besetzung.stand === "heute" && Object.keys(g.fraktionen).length > 0 && (
            <section className="kachel kachel-pad">
              <div className="eyebrow" style={{ marginBottom: 8 }}>
                Fraktionen
              </div>
              <FraktionBars g={g} />
            </section>
          )}
          {/* Keine Fraktions-Balken fuer einen alten Stand: s.
              gremien-stand.FRAKTION_VORBEHALT. `fraktionen` ist dort leer,
              die Kachel oben faellt also von selbst weg. */}

          {vorlagen.length > 0 && (
            <section className="kachel kachel-pad">
              <div className="eyebrow" style={{ marginBottom: 8 }}>
                <CalendarDays className="ic" aria-hidden="true" /> Zuletzt beraten
              </div>
              <ul className="sitz-dok">
                {vorlagen.map((v) => {
                  const pfad = vorlagePfad(v.id);
                  const text = v.betreff || v.vorlagennummer || v.id;
                  return (
                    <li key={v.id}>
                      {pfad ? (
                        <Link href={pfad} prefetch={false}>
                          <span>
                            {text}
                            {v.sitzungsdatum && (
                              <span className="sitz-dok-st">
                                {formatDatum(v.sitzungsdatum)}
                              </span>
                            )}
                          </span>
                        </Link>
                      ) : (
                        <span>{text}</span>
                      )}
                    </li>
                  );
                })}
              </ul>
              {/* Nichts still abschneiden: die Zahl gehört zur gekappten Liste. */}
              <Link
                className="sitz-ris"
                href={explorerHrefFuerGremium(g.id)}
                prefetch={false}
              >
                {vorlagenGesamt > vorlagen.length
                  ? `Alle ${vorlagenGesamt} Vorlagen im Explorer`
                  : "Im Explorer filtern"}
              </Link>
            </section>
          )}

          {g.detail_url && (
            <section className="kachel kachel-pad">
              <a
                className="sitz-ris"
                href={g.detail_url}
                target="_blank"
                rel="noopener noreferrer"
              >
                Quelle im Ratsinformationssystem
                <ExternalLink className="ic" aria-hidden="true" />
              </a>
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
