"use client";
// analytics: PDFs melden /pdf, Gremien die Zielseite, Kalender KalenderEintragLink; sonst Navigation

// Die Sitzungsseite. Es gibt sie für JEDE Sitzung im Bestand, auch für
// vergangene ohne Tagesordnung — eine Seite nur für „gute" Sitzungen erzeugte
// tote Links aus dem Kalender und aus dem Explorer.
//
// Wo die Quelle nichts hergibt, sagt die Seite das offen, statt eine leere
// Liste als Tagesordnung auszugeben.

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  Calendar,
  ExternalLink,
  FileText,
  Info,
  MapPin,
  Users,
} from "lucide-react";
import Summary from "@/app/components/Summary";
import StoryalarmHinweis from "@/app/storyalarm/components/StoryalarmHinweis";
import type { HinweisFund } from "@/lib/storyalarm";
import MitgliederListe from "@/app/components/MitgliederListe";
import { type BesetzungStand } from "@/lib/gremien-stand";
import { gremiumPfad } from "@/lib/gremium-detail";
import { type Sitzung, type SitzungsTop } from "@/lib/sitzungen";
import {
  dokumentName,
  einladungsDokumente,
  linkFuerTop,
  sortierteDokumente,
  standSatz,
  terminSatz,
  topKennzeichen,
  zeigtLeerzustand,
} from "@/lib/sitzung-detail";
import { buildPdfHref } from "@/lib/pdf-nav";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { useAppChrome } from "@/app/components/AppChrome";
import KalenderEintragLink from "@/app/components/KalenderEintragLink";
import { GremienAboKnopf } from "@/app/components/GremienAboKnopf";
import { sitzungAbonnierbar } from "@/lib/abo-gremien";
import { isoDatumInBerlin } from "@/lib/format-date";
import { eingabeAusSitzung } from "@/lib/kalender-eintrag";
import { merkeTopNav, mitSitzungsKontext, topNavKontext } from "@/lib/top-navigation";
import { reportError } from "@/lib/error-reporting/reporter";

function TopZeile({
  top,
  risUrl,
  sitzungId,
  zusammenfassung,
}: {
  top: SitzungsTop;
  risUrl: string | null;
  sitzungId: string;
  zusammenfassung?: string;
}) {
  const { session } = useAppChrome();
  const link = linkFuerTop(top, risUrl);
  const kennzeichen = topKennzeichen(top);

  const titel = (
    <span className="top-betreff">{top.betreff || "(ohne Betreff)"}</span>
  );

  return (
    <li className={`top${kennzeichen ? " top-nicht-oeffentlich" : ""}`}>
      <div className="top-kopf">
        <span className="top-nr">{top.nummer ?? ""}</span>
        <span className="top-mitte">
          {link?.art === "vorlage" ? (
            // Auf die Vorlagenseite, nicht in den PDF-Betrachter: dort stehen
            // Kurzzusammenfassung, Anlagen und Beratungsfolge, und das PDF ist
            // eingebettet. Solange es die Seite nicht gab, war der Viewer das
            // beste Ziel — jetzt fuehrte er aus dem Ratsmonitor heraus.
            // `?aus=` sagt der Vorlagenseite, aus welcher Sitzung man kommt:
            // nur dann zeigt sie „voriger / nächster TOP" (lib/top-navigation).
            <Link href={mitSitzungsKontext(link.href, sitzungId)}>{titel}</Link>
          ) : link?.art === "extern" ? (
            <a href={link.href} target="_blank" rel="noopener noreferrer">
              {titel}
              <ExternalLink className="ic top-ext" aria-hidden="true" />
            </a>
          ) : (
            titel
          )}
          <span className="top-zusatz">
            {kennzeichen && <span className="top-tag">{kennzeichen}</span>}
            {top.vorlagennummer && (
              <span className="top-vnr">{top.vorlagennummer}</span>
            )}
            {top.beschlussart && <span className="top-art">{top.beschlussart}</span>}
            {top.bemerkung && <span className="top-bem">{top.bemerkung}</span>}
            {link?.art === "extern" && (
              <span className="top-hinweis">im Ratsinformationssystem</span>
            )}
          </span>
        </span>
      </div>
      {/* Liegt eine Kurzzusammenfassung vor, steht sie IMMER da und laesst sich
          nicht wegklappen: sie ist der Grund, warum jemand die Tagesordnung
          ueberhaupt oeffnet — sie erst hinter einem Klick zu zeigen, macht aus
          der Uebersicht wieder eine Liste von Betreffzeilen. */}
      {zusammenfassung && top.vorlage_id && (
        <div className="top-sum">
          <Summary
            d={{ id: top.vorlage_id, kurzzusammenfassung: zusammenfassung }}
            session={session}
          />
        </div>
      )}
    </li>
  );
}

/**
 * Partei und Rolle hinter dem Namen eines Mitglieds.
 *
 * Die Partei steht nur dort, wo die Fraktionsangabe sie verschweigt
 * („fraktionslos" + Partei) — die Regel liegt in Python (`s3gremien._partei_zusatz`),
 * hier wird nur gerendert. Ohne sie steht ein Einzelvertreter in der Seitenspalte
 * als „fraktionslos" ohne jede Einordnung, während das Gremien-Popover
 * derselben Person die Partei nennt.
 *
 * „Mitglied" als Rolle bleibt weg: das sagt die Liste schon mit ihrer
 * Überschrift, und das Popover unterdrückt genau diesen Wert ebenfalls.
 */
export default function SitzungClient({
  sitzung,
  tops,
  besetzung,
  fotos,
  zusammenfassungen,
  vorschau,
  abonnierbar = false,
  storyalarm = [],
}: {
  sitzung: Sitzung;
  /** Läuft die Nachbeobachtung noch (Server-Sicht beim Rendern)? Der Browser prüft nach. */
  abonnierbar?: boolean;
  tops: SitzungsTop[];
  /**
   * Welche Besetzung neben dieser Sitzung steht, samt Überschrift und
   * Hinweissatz — serverseitig entschieden (lib/gremien-stand). `null`, wenn
   * der Gremiumsname nicht auf die Stammdaten matcht; dann zeigt die Seite
   * keine Mitglieder-Sektion.
   */
  besetzung: BesetzungStand | null;
  /** Foto-URL je `person_ref`, serverseitig aus dem Personen-Index geschnitten. */
  fotos: Record<string, string>;
  zusammenfassungen: Record<string, string>;
  /** Vorschau aus der Einladung (data/sitzungs-summaries.json), oder null. */
  vorschau?: string | null;
  /** Storyalarm-Funde, die auf diese Sitzung verweisen (leer: kein Hinweis). */
  storyalarm?: HinweisFund[];
}) {
  // Fuer den "Neu erstellen"-Knopf der Vorschau: ohne Anmeldung rendert
  // <Summary> nur den Text.
  const { session } = useAppChrome();
  const [mitgliederOffen, setMitgliederOffen] = useState(false);
  const dokumente = sortierteDokumente(sitzung.dokumente);
  const einladungen = einladungsDokumente(sitzung.dokumente);
  const leer = zeigtLeerzustand(sitzung.tops);
  const gremium = besetzung?.gremium ?? null;
  const stand = standSatz(sitzung.tops_stand, leer);
  // Das Tagesordnungs-PDF ist der Rückfall, wenn es keine gegliederte
  // Tagesordnung gibt — dann steht wenigstens das Original bereit.
  const tagesordnungsPdf = dokumente.find((d) => d.doktyp === "tagesordnung");
  // Der Kalendereintrag. Ob er angeboten wird (nur heute und später),
  // entscheidet die Komponente im Browser — die Seite ist ISR-gecacht.
  const kalender = useMemo(() => eingabeAusSitzung(sitzung, vorschau), [sitzung, vorschau]);

  // Die Id ist der Pfad dieser Seite (`sitzungAusPfad`: `<slug>:<sourceId>`).
  // Sie ist die verlässlichste Quelle für beide Teile: `slug` und `source_id`
  // sind im Index optional und fehlen bei Alt-Daten.
  const trenner = sitzung.id.indexOf(":");
  const slug = sitzung.slug ?? sitzung.id.slice(0, trenner);
  const sourceId =
    sitzung.source_id != null
      ? String(sitzung.source_id)
      : sitzung.id.slice(trenner + 1);

  // Fehler-Reporting: festhalten, WELCHE Sitzung offen war. Ohne diesen Anker
  // steht in der Debug-Mail nur der letzte Klick, nicht der Einstiegspunkt.
  // Der Effekt hängt an der Sitzung, nicht am reinen Mount: beim Wechsel
  // zwischen zwei Sitzungen bleibt die Komponente stehen und meldete sonst
  // weiter die alte Sitzung.
  useEffect(() => {
    addBreadcrumb("action", "sitzung-geoeffnet", { slug, sourceId });
  }, [slug, sourceId]);

  // Die geordneten Vorlagen-TOPs für die Leiste auf der Vorlagenseite im Tab
  // ablegen, geschlüsselt je Sitzung. Ohne Eintrag zeigt die Vorlagenseite
  // schlicht keine Leiste; ein gesperrter Speicher kostet also nur Komfort.
  useEffect(() => {
    const kontext = topNavKontext(sitzung, tops);
    if (!kontext) return;
    try {
      merkeTopNav(window.sessionStorage, kontext);
    } catch (err) {
      void reportError(err, { action: "top-nav-merken", sitzung: sitzung.id });
    }
  }, [sitzung, tops]);

  // Das Sitzungs-Abo. Abonnierbar, solange die Nachbeobachtung läuft (bis 120
  // Tage nach der Sitzung, lib/abo-gremien.ende); ohne Datum gibt es weder
  // Verlauf noch Ende. Das „heute" entsteht im Browser, die Seite ist ISR.
  const [heute, setHeute] = useState<string | null>(null);
  useEffect(() => setHeute(isoDatumInBerlin(new Date())), []);
  const aboSitzung = sitzung.sitzungsdatum
    ? {
        id: sitzung.id,
        sitzungsdatum: sitzung.sitzungsdatum,
        uhrzeit: sitzung.uhrzeit ?? null,
        ort: sitzung.ort ?? null,
      }
    : null;
  const aboGremium = {
    slug,
    stadt: sitzung.stadt ?? "",
    // Die Id des gematchten Gremiums trägt den Link „Ganzes Gremium
    // abonnieren"; passt keins sicher, entfällt er (bei Mehrdeutigkeit kein Treffer).
    id: gremium?.id ?? null,
    name: gremium?.name ?? sitzung.gremium ?? "Sitzung",
    kommune: sitzung.kommune ?? null,
  };
  // Vor dem Mount zählt die Entscheidung des Servers (`abonnierbar`), danach die des Browsers.
  const zeigeAbo =
    !!aboSitzung && (heute ? sitzungAbonnierbar(aboSitzung.sitzungsdatum, heute) : abonnierbar);

  return (
    <div className="wrap sitzung-wrap">
      <div className="sitz-kopf">
        <div className="ga-kopf">
          <div className="ga-kopf-text">
            <div className="eyebrow">
              {sitzung.kommune || sitzung.stadt} · Sitzung
            </div>
            <h1>{sitzung.gremium ?? "Sitzung"}</h1>
            <p className="sitz-meta">
              <span className="sitz-meta-teil">
                <Calendar className="ic" aria-hidden="true" />
                {terminSatz(sitzung.sitzungsdatum, sitzung.uhrzeit)}
              </span>
              {/* Uhrzeit und Ort stehen nur an Sitzungen, die über den
                  Kalender-Lauf erfasst wurden — wo die Quelle nichts hergibt,
                  fehlt die Angabe schlicht, statt geraten zu werden. */}
              {sitzung.ort && (
                <span className="sitz-meta-teil">
                  <MapPin className="ic" aria-hidden="true" />
                  {sitzung.ort}
                </span>
              )}
              {sitzung.oeffentlich === 0 && (
                <span className="top-tag">nichtöffentlich</span>
              )}
              {dokumente.length === 0 && (
                <span className="sitz-ohne">noch keine Unterlagen</span>
              )}
              {kalender && (
                <span className="sitz-meta-kal">
                  <KalenderEintragLink eingabe={kalender} quelle="sitzung" />
                </span>
              )}
            </p>
          </div>
          {zeigeAbo && aboSitzung && (
            <GremienAboKnopf typ="sitzung" gremium={aboGremium} sitzung={aboSitzung} />
          )}
        </div>
      </div>

      <div className="sitz-grid">
        <main>
          <StoryalarmHinweis funde={storyalarm} weg="sitzung" />
          {vorschau && (
            // Die Ueberschrift nennt die Quelle ausdruecklich: die Vorschau
            // beschreibt den Stand der EINLADUNG. Die Tagesordnung darunter
            // kann aktueller sein (der Kalender-Job zieht sie mehrmals taeglich
            // nach), und ein Leser soll den Unterschied sehen koennen.
            <section className="kachel kachel-pad sitz-vorschau">
              <div className="kachel-kopf">
                <h2>Worum es geht</h2>
                <span className="rechts sitz-stand">aus der Einladung</span>
              </div>
              {/* Dieselbe Komponente wie im Heute-Feed und auf den
                  Explorer-Karten: **…** wird zu echten <strong>-Elementen, und
                  eingeloggte Nutzer koennen die Vorschau von hier aus neu
                  erstellen lassen. `art: "sitzung"` sagt ihr, dass `id` eine
                  SITZUNGS-Id ist und der Knopf auf
                  /api/regenerate-sitzungs-summary gehoert. Ohne sie erbte den
                  Knopf nur der zuerst gebaute Ausgabeweg. */}
              <Summary
                d={{ id: sitzung.id, kurzzusammenfassung: vorschau, art: "sitzung" }}
                session={session}
              />
              {einladungen[0]?.url && (
                <p className="sitz-vorschau-quelle">
                  <a
                    href={buildPdfHref(einladungen[0].url, "")}
                    onClick={() =>
                      addBreadcrumb("action", "einladung-oeffnen", { sitzung: sitzung.id })
                    }
                  >
                    <FileText className="ic" aria-hidden="true" />
                    {dokumentName(einladungen[0])} öffnen
                  </a>
                </p>
              )}
            </section>
          )}
          <section className="kachel">
            <div className="kachel-kopf">
              <h2>Tagesordnung</h2>
              {stand && <span className="rechts sitz-stand">{stand}</span>}
            </div>

            {leer ? (
              <div className="sitz-leer">
                <Info className="ic" aria-hidden="true" />
                <div>
                  <b>Für diese Sitzung liegt keine gegliederte Tagesordnung vor.</b>
                  <p>
                    Der Ratsmonitor erfasst die einzelnen Punkte erst seit Sommer
                    2026 und nur für künftige Sitzungen. Was die Quelle hergibt,
                    steht rechts und unten.
                  </p>
                  {tagesordnungsPdf?.url && (
                    <a
                      className="btn btn-sm"
                      href={buildPdfHref(tagesordnungsPdf.url, "")}
                    >
                      <FileText className="ic" aria-hidden="true" />
                      Tagesordnung als PDF
                    </a>
                  )}
                </div>
              </div>
            ) : (
              <ol className="top-liste">
                {tops.map((t, i) => (
                  <TopZeile
                    key={`${t.reihenfolge}-${i}`}
                    top={t}
                    risUrl={sitzung.detail_url}
                    sitzungId={sitzung.id}
                    zusammenfassung={
                      t.vorlage_id ? zusammenfassungen[t.vorlage_id] : undefined
                    }
                  />
                ))}
              </ol>
            )}
          </section>
        </main>

        <aside className="sitz-sp">
          <section className="kachel kachel-pad">
            <div className="eyebrow" style={{ marginBottom: 8 }}>
              Unterlagen
            </div>
            {dokumente.length === 0 ? (
              <p className="sitz-hinweis">
                Zu dieser Sitzung liegen noch keine Dokumente vor. Protokolle
                erscheinen oft erst Wochen nach dem Termin.
              </p>
            ) : (
              <ul className="sitz-dok">
                {dokumente.map((d) => (
                  <li key={d.url ?? d.label}>
                    <a
                      href={d.url ? buildPdfHref(d.url, "") : "#"}
                      onClick={() =>
                        addBreadcrumb("action", "sitzung-dokument", {
                          doktyp: d.doktyp,
                        })
                      }
                    >
                      <FileText className="ic" aria-hidden="true" />
                      <span>
                        {dokumentName(d)}
                        {d.status && <span className="sitz-dok-st">{d.status}</span>}
                      </span>
                    </a>
                  </li>
                ))}
              </ul>
            )}
            {sitzung.detail_url && (
              <a
                className="sitz-ris"
                href={sitzung.detail_url}
                target="_blank"
                rel="noopener noreferrer"
              >
                Im Ratsinformationssystem öffnen
                <ExternalLink className="ic" aria-hidden="true" />
              </a>
            )}
          </section>

          {gremium && gremium.mitglieder.length > 0 && (
            <section className="kachel kachel-pad">
              <div className="eyebrow" style={{ marginBottom: 8 }}>
                <Users className="ic" aria-hidden="true" /> {besetzung!.titel}
              </div>
              {besetzung!.hinweis && (
                <p className="sitz-hinweis sitz-hinweis-warn">{besetzung!.hinweis}</p>
              )}
              <MitgliederListe
                gremium={gremium!}
                fotos={fotos}
                offen={mitgliederOffen}
                onToggle={() => setMitgliederOffen(!mitgliederOffen)}
              />
              {/* Der Absprung auf die Gremienseite: dort laesst sich die
                  Besetzung zu einem beliebigen Stichtag und der heutige Stand
                  nebeneinanderlegen — der Wunsch aus dem Test (31.08.2026). */}
              {gremiumPfad(gremium!.id, sitzung.sitzungsdatum) && (
                <Link
                  className="sitz-ris"
                  href={gremiumPfad(gremium!.id, sitzung.sitzungsdatum)!}
                  prefetch={false}
                  onClick={() =>
                    addBreadcrumb("action", "gremium-von-sitzung", { id: gremium!.id })
                  }
                >
                  Gremienprofil öffnen
                </Link>
              )}
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
