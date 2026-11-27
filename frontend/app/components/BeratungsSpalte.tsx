"use client";
// analytics: Auf- und Zuklappen; Gremium meldet GremiumPopover, Termin ist Navigation, Kalender KalenderEintragLink, Abo GremienAboKnopf

// Die Beratungsfolge als rechte Spalte der Vorlagen-Karte (Explorer und
// Vorlagenseite; Entwurf mockups/src/explorer-rechte-spalte/variante-1.html).
// Immer offen statt hinter „1 Anlage · Beratungsfolge": wer 38 Treffer
// überfliegt, sieht so ohne Aufklappen, ob entschieden ist oder wann die
// Vorlage dran ist. Welche Station was ist, entscheidet lib/beratungs-spalte;
// hier wird nur gerendert.
//
// In einer schmalen Karte (Container Query in globals.css) steht statt der
// Kette eine Zeile mit dem Stand, die die Kette aufklappt.

import { useEffect, useId, useState, type ReactNode } from "react";
import Link from "next/link";
import { CalendarDays, ChevronDown, ExternalLink } from "lucide-react";
import type { Dokument } from "@/lib/explorer-data";
import type { Gremium } from "@/lib/gremien";
import { sitzungPfadFuerBeratung, type SitzungsLookup } from "@/lib/sitzungs-lookup";
import {
  alleOhneTermin,
  kappeAnlagen,
  kappeKette,
  kompaktZeile,
  mehrAnlagenText,
  mehrStationenText,
  type Station,
} from "@/lib/beratungs-spalte";
import type { GremienAboWeg, KalenderQuelle } from "@/lib/analytics/call-sites";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { useAbos } from "@/app/components/BeobachtetProvider";
import KalenderEintragLink from "@/app/components/KalenderEintragLink";
import { GremienAboKnopf } from "@/app/components/GremienAboKnopf";
import { fmtDate } from "@/app/components/VorlageExtra";

function Ergebnis({ station }: { station: Station }) {
  const text = station.beratung.beschluss;
  if (!text) return null;
  // Ergebnis-Vermerk des RIS als Pille in den Farben des Etiketts im
  // Kartenkopf; Freitext außerhalb der Allowlist bleibt schlichter Text.
  return station.ergebnis ? (
    <span className={`bergebnis bst-${station.ergebnis}`} title="Ergebnis laut Ratsinformationssystem">
      {text}
    </span>
  ) : (
    <span className="bbeschluss">{text}</span>
  );
}

/** Die Angaben einer Station, durch Mittelpunkte getrennt. */
function mitPunkten(teile: ReactNode[]): ReactNode[] {
  return teile.flatMap((t, i) =>
    i === 0
      ? [t]
      : [
          <span key={`p${i}`} className="bs-punkt" aria-hidden="true">
            ·
          </span>,
          t,
        ],
  );
}

export default function BeratungsSpalte({
  id,
  slug,
  stationen,
  anlagen,
  sitzungsLookup,
  onOpenGremium,
  kalenderQuelle,
  aboWeg,
}: {
  /** Vorlagen-Id, für Breadcrumbs. */
  id: string;
  slug: string;
  stationen: Station[];
  anlagen: Dokument[];
  sitzungsLookup?: SitzungsLookup;
  onOpenGremium: (g: Gremium, datum?: string | null) => void;
  kalenderQuelle: KalenderQuelle;
  aboWeg: GremienAboWeg;
}) {
  const [offen, setOffen] = useState(false);
  const [alleStationen, setAlleStationen] = useState(false);
  const [alleAnlagen, setAlleAnlagen] = useState(false);
  const vollId = useId();

  // „Abonniert" in der Zeile der schmalen Karte: erst nach dem Mount, der
  // Abo-Stand kommt aus dem Browser (sonst Hydration-Abweichung).
  const abos = useAbos();
  const [montiert, setMontiert] = useState(false);
  useEffect(() => setMontiert(true), []);
  const aboStation = stationen.find((s) => s.abo);
  const abonniert = (() => {
    const a = aboStation?.abo;
    if (!a || !abos || !montiert) return false;
    if (a.typ === "sitzung" && abos.aboFuerSitzung(a.sitzung.id)) return true;
    return !!(a.gremium.id && abos.aboFuerGremium(a.gremium.id));
  })();

  const ohneTermin = alleOhneTermin(stationen);
  const kompakt = kompaktZeile(stationen, anlagen.length);
  const { sichtbar: anlagenSichtbar, versteckt: anlagenVersteckt } = kappeAnlagen(anlagen, alleAnlagen);

  const kurzInhalt = (
    <>
      <span className={`bs-kurz-punkt is-${kompakt.art === "anlagen" ? "offen" : kompakt.art}`} aria-hidden="true" />
      <span className="bs-kurz-text">
        {kompakt.art === "naechst" && kompakt.station && (
          <>
            <b>Nächster Termin {fmtDate(kompakt.station.beratung.sitzungsdatum)}</b>,{" "}
            {kompakt.station.beratung.gremium}
          </>
        )}
        {kompakt.art === "erledigt" && kompakt.station && (
          <>
            {kompakt.station.beratung.gremium},{" "}
            <span className="bs-datum">{fmtDate(kompakt.station.beratung.sitzungsdatum)}</span>{" "}
            <Ergebnis station={kompakt.station} />
          </>
        )}
        {kompakt.art === "offen" && "Termine noch offen"}
        {kompakt.art === "anlagen" && kompakt.unterzeile}
        {((kompakt.unterzeile && kompakt.art !== "anlagen") || abonniert) && (
          <span className="bs-kurz-mehr">
            {kompakt.art !== "anlagen" && kompakt.unterzeile}
            {abonniert && `${kompakt.unterzeile && kompakt.art !== "anlagen" ? " · " : ""}Abonniert`}
          </span>
        )}
      </span>
      <ChevronDown className="ic bs-kurz-pfeil" aria-hidden="true" />
    </>
  );

  return (
    // Nichts zum Aufklappen (eine Station, keine Anlage): in der schmalen Karte
    // steht dann die Station selbst statt einer Zeile, die für sie steht.
    <div className={`bs-spalte${offen ? " is-offen" : ""}${kompakt.statisch ? " is-einzeln" : ""}`}>
      {!kompakt.statisch && (
        <button
          type="button"
          className={`bs-kurz is-${kompakt.art}`}
          aria-expanded={offen}
          aria-controls={vollId}
          onClick={() => {
            addBreadcrumb("action", "beratungsspalte-auf", { id, offen: !offen });
            setOffen(!offen);
          }}
        >
          {kurzInhalt}
        </button>
      )}

      <div className="bs-voll" id={vollId}>
        {stationen.length > 0 && (
          <>
            <div className="bs-kopf">
              <span className="exhead">Beratungsfolge</span>
              {ohneTermin && <span className="bs-offen">Termine noch offen</span>}
            </div>
            <ol className="bs-stationen">
              {kappeKette(stationen, alleStationen).map((zeile) =>
                zeile.art === "mehr" ? (
                  <li key={`mehr${zeile.index}`} className="bs-mehr">
                    <button
                      type="button"
                      className="bs-mehr-knopf"
                      onClick={() => {
                        addBreadcrumb("action", "stationen-mehr", { id });
                        setAlleStationen(true);
                      }}
                    >
                      {mehrStationenText(zeile.anzahl)}
                    </button>
                  </li>
                ) : (
                  <StationZeile
                    key={zeile.index}
                    station={zeile.station}
                    slug={slug}
                    ohneTermin={ohneTermin}
                    sitzungsLookup={sitzungsLookup}
                    onOpenGremium={onOpenGremium}
                    kalenderQuelle={kalenderQuelle}
                    aboWeg={aboWeg}
                  />
                ),
              )}
            </ol>
          </>
        )}
        {anlagen.length > 0 && (
          <div className={`anlagen bs-anlagen${stationen.length === 0 ? " is-allein" : ""}`}>
            <div className="exhead">Anlagen</div>
            <ol>
              {anlagenSichtbar.map((a, i) => (
                <li key={i}>
                  {a.url ? (
                    <a href={a.url} target="_blank" rel="noopener">
                      {a.label || `Anlage ${i + 1}`} <ExternalLink className="ic" aria-hidden="true" />
                    </a>
                  ) : (
                    <span>{a.label || `Anlage ${i + 1}`}</span>
                  )}
                </li>
              ))}
            </ol>
            {anlagenVersteckt > 0 && (
              <button
                type="button"
                className="bs-mehr-knopf"
                onClick={() => {
                  addBreadcrumb("action", "anlagen-mehr", { id });
                  setAlleAnlagen(true);
                }}
              >
                {mehrAnlagenText(anlagenVersteckt)}
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function StationZeile({
  station,
  slug,
  ohneTermin,
  sitzungsLookup,
  onOpenGremium,
  kalenderQuelle,
  aboWeg,
}: {
  station: Station;
  slug: string;
  ohneTermin: boolean;
  sitzungsLookup?: SitzungsLookup;
  onOpenGremium: (g: Gremium, datum?: string | null) => void;
  kalenderQuelle: KalenderQuelle;
  aboWeg: GremienAboWeg;
}) {
  const b = station.beratung;
  const g = station.gremium;
  // Weg zur Tagesordnung dieser Sitzung, nur wo eine erfasst ist (lib/sitzungs-lookup).
  const sPfad = sitzungsLookup && b.sitzungsdatum ? sitzungPfadFuerBeratung(sitzungsLookup, slug, b) : null;
  const naechst = station.zustand === "naechst";

  let termin: ReactNode = null;
  if (b.sitzungsdatum) {
    const datum = sPfad ? (
      <Link
        className="bdatum-link bs-datum"
        href={sPfad}
        prefetch={false}
        title="Tagesordnung dieser Sitzung im Ratsmonitor"
        onClick={() => addBreadcrumb("action", "beratungstermin", { ziel: sPfad })}
      >
        {fmtDate(b.sitzungsdatum)}
        <CalendarDays className="ic" aria-hidden="true" />
      </Link>
    ) : (
      <span className="bs-datum">{fmtDate(b.sitzungsdatum)}</span>
    );
    termin = (
      <span key="termin" className="bs-datum-kal">
        {datum}
        {station.kalender && (
          <KalenderEintragLink eingabe={station.kalender} variant="icon" quelle={kalenderQuelle} platzhalter />
        )}
      </span>
    );
  } else if (!ohneTermin && station.zustand !== "still") {
    // Fehlt das Datum überall, steht es einmal im Kopf statt an jeder Station.
    termin = <span key="termin">Termin noch offen</span>;
  }

  const teile: ReactNode[] = [
    termin,
    b.status ? <span key="rolle">{b.status}</span> : null,
    b.oeffentlich === 0 ? <span key="noeff">nicht öffentlich</span> : null,
  ].filter(Boolean);
  const ergebnis = b.beschluss ? <Ergebnis key="ergebnis" station={station} /> : null;

  return (
    <li className={`bs-station is-${station.zustand}`}>
      {g ? (
        <button
          type="button"
          className="bgremium bgremium-link bs-gremium"
          title="Gremien-Profil anzeigen"
          // Das Datum dieser Station wandert mit ins Popover: nur damit kann es
          // erkennen, dass es für eine alte Beratung die heutige Besetzung zeigt.
          onClick={() => onOpenGremium(g, b.sitzungsdatum)}
        >
          {b.gremium}
        </button>
      ) : (
        <span className="bgremium bs-gremium">{b.gremium || "Gremium unbekannt"}</span>
      )}
      {(teile.length > 0 || ergebnis || naechst) && (
        <div className="bs-zeile">
          {mitPunkten(teile)}
          {ergebnis}
          {naechst && <span className="bs-naechst-wort">nächster Termin</span>}
        </div>
      )}
      {station.abo && (
        <div className="bs-aktion">
          <GremienAboKnopf
            variante="kompakt"
            typ={station.abo.typ}
            gremium={station.abo.gremium}
            sitzung={station.abo.typ === "sitzung" ? station.abo.sitzung : null}
            weg={aboWeg}
          />
        </div>
      )}
    </li>
  );
}
