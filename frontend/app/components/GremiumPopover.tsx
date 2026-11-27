"use client";
// analytics: Links zu Gremium und Person melden die Zielseiten (gremium_opened, person_opened), sonst nur Schließen

// Das Gremien-Profil als seitenfüllendes Popover. Lag bis zur Vorlagen-Detail-
// seite in explorer-client.tsx; seit die Beratungsfolge auch außerhalb des
// Explorers klickbar ist, braucht es einen geteilten Ort. Unverändert
// übernommen — der Steckbrief (`GremiumSteckbrief`) bleibt im Explorer, weil er
// am Gremium-FILTER hängt und nur dort vorkommt.

import Link from "next/link";
import { ExternalLink } from "lucide-react";
import Popover from "@/app/components/Popover";
import {
  type Gremium,
  fraktionEntries,
  groupMitgliederByFraktion,
  istAufgeloest,
  fuehrtKeineFraktionen,
} from "@/lib/gremien";
import { besetzungZumStand } from "@/lib/gremien-stand";
import { gremiumPfad } from "@/lib/gremium-detail";
import { formatDatum, isoDatumInBerlin } from "@/lib/format-date";

// Fraktions-Balken (Sitzverteilung) — geteilt von Popover und Steckbrief.
export function FraktionBars({ g }: { g: Gremium }) {
  const entries = fraktionEntries(g);
  if (entries.length === 0) return null;
  const max = entries[0][1];
  return (
    <div className="fraktionen">
      {entries.map(([name, n]) => (
        <div className="frak" key={name}>
          <span className="frak-name">{name}</span>
          <span className="frak-bar">
            <span className="frak-fill" style={{ width: `${(n / max) * 100}%` }} />
          </span>
          <span className="frak-n">{n}</span>
        </div>
      ))}
    </div>
  );
}

// Profil eines Gremiums als seitenfuellendes Popover (Mitglieder nach Fraktion
// gruppiert, Vorsitz hervorgehoben). Das Overlay (Backdrop, Scroll-Lock,
// Escape, Portal an <body>) kommt aus dem geteilten <Popover>.
export default function GremiumPopover({
  g,
  datum,
  onClose,
}: {
  g: Gremium;
  /**
   * Das Datum des Objekts, aus dem das Popover geoeffnet wurde (Sitzungstermin
   * der Beratungsstation). Optional: ohne Datum entfaellt der Besetzungs-
   * Hinweis, statt ihn zu raten.
   */
  datum?: string | null;
  onClose: () => void;
}) {
  // Dieselbe Regel wie auf der Gremienseite und in der Sitzungs-Seitenspalte —
  // nur OHNE Historie: das Popover steckt im Explorer in bis zu 400 Karten, ein
  // Fetch beim Öffnen brächte Ladezustand, Fehlerpfad und Cache-Fragen in eine
  // Komponente, die in 1.318 Gremien nur bei 186 überhaupt etwas nachzuladen
  // hätte. Ohne Historie sagt die Regel, was sie heute schon sagte (heutiger
  // Stand plus Warnsatz) — und ob sich der Sprung auf die Seite lohnt.
  const b = besetzungZumStand(g, datum, null, isoDatumInBerlin(new Date()));
  const groups = groupMitgliederByFraktion(g);
  const count = g.mitglieder.length;
  // Ein Gremium ohne laufende Mitglieder darf nicht als leere Hülse dastehen.
  // Zwei verschiedene Gründe, zwei verschiedene Sätze: aufgelöst (Ausschuss
  // einer früheren Wahlperiode) vs. an der Quelle nie besetzt (Fachbereiche
  // einer Verwaltung, die aktuellen Bürgerforen). S. Gremium.aufgeloest.
  const aufgeloest = istAufgeloest(g);
  // Kommunen, deren RIS Fraktionen gar nicht führt (Hilter a.T.W.). Hier stand
  // sonst über allen Mitgliedern „Ohne Fraktion" — eine falsche Aussage über
  // Menschen, denn die Quelle führt die Angabe schlicht nicht. Der Fall hängt
  // am Kennzeichen aus dem Index, NIE an „hier steht nichts": Bürgermeister,
  // Ortsratsmitglieder und beratende Mitglieder haben andernorts zu Recht keine.
  const ohneFraktionen = fuehrtKeineFraktionen(g);
  return (
    <Popover onClose={onClose} ariaLabel={`Gremien-Profil ${g.name}`} className="popover-gremium">
        <div className="popover-head">
          {g.art && <span className="popover-art">{g.art}</span>}
          <h3>{g.name}</h3>
          <div className="popover-sub">
            {count > 0
              ? `${count} ${count === 1 ? "Mitglied" : "Mitglieder"} (heutiger Stand)`
              : aufgeloest
                ? "Aufgelöst"
                : "Keine Mitglieder verzeichnet"}
            {g.vorsitz && (
              <>
                {" · Vorsitz: "}
                <b>{g.vorsitz}</b>
              </>
            )}
          </div>
        </div>
        <FraktionBars g={g} />
        <div className="popover-body">
          {b.hinweis && <p className="mleer mleer-warn">{b.hinweis}</p>}
          {/* Der Weg dahin, wo die Frage beantwortet wird. Steht direkt unter
              dem Warnsatz, weil genau dort auffällt, dass die Liste die falsche
              ist. Mit Stichtag nur, wenn es für dieses Gremium überhaupt eine
              datierte Historie gibt — sonst führte der Link auf dieselbe Liste
              mit einem Datum in der Adresszeile. */}
          {gremiumPfad(g.id, b.historieMoeglich ? b.stichtag : null) && (
            <p className="mleer">
              <Link
                href={gremiumPfad(g.id, b.historieMoeglich ? b.stichtag : null)!}
                prefetch={false}
                onClick={onClose}
              >
                {b.historieMoeglich && b.stichtag
                  ? `Zusammensetzung am ${formatDatum(b.stichtag)} ansehen`
                  : "Gremienprofil öffnen"}
              </Link>
            </p>
          )}
          {ohneFraktionen && count > 0 && (
            <p className="mleer">
              Das Ratsinformationssystem dieser Kommune führt keine Fraktionen.
              Die Angabe fehlt deshalb bei allen Mitgliedern.
            </p>
          )}
          {count === 0 && (
            <p className="mleer">
              {aufgeloest
                ? "Dieses Gremium ist aufgelöst — alle Mitgliedschaften sind beendet. Die frühere Besetzung steht in den Personenprofilen."
                : "Das Ratsinformationssystem führt zu diesem Gremium keine Mitglieder."}
            </p>
          )}
          {groups.map((grp) => (
            <div className="mgruppe" key={grp.fraktion ?? "__ohne"}>
              <div className="mgruppe-head">
                {grp.fraktion ?? (ohneFraktionen ? "Mitglieder" : "Ohne Fraktion")}
              </div>
              <ul>
                {grp.mitglieder.map((m, i) => {
                  const isVorsitz = !!g.vorsitz && m.name === g.vorsitz;
                  return (
                    <li key={i} className={isVorsitz ? "is-vorsitz" : ""}>
                      {m.person_ref ? (
                        <Link
                          href={`/person/${m.person_ref}`}
                          className="m-name m-name--link"
                          onClick={onClose}
                        >
                          {m.name}
                        </Link>
                      ) : (
                        <span className="m-name">{m.name}</span>
                      )}
                      {/* Partei nur dort, wo die Fraktionsangabe sie verschweigt
                          („fraktionslos" + Partei) — die Regel steht in Python
                          (s3gremien._partei_zusatz), hier wird nur gerendert. */}
                      {m.partei && <span className="m-partei">({m.partei})</span>}
                      {m.rolle && m.rolle !== "Mitglied" && (
                        <span className="m-rolle">{m.rolle}</span>
                      )}
                    </li>
                  );
                })}
              </ul>
            </div>
          ))}
        </div>
        {g.detail_url && (
          <a className="popover-src" href={g.detail_url} target="_blank" rel="noopener">
            Quelle im Ratsinformationssystem <ExternalLink className="ic" aria-hidden="true" />
          </a>
        )}
    </Popover>
  );
}
