"use client";
// analytics: der Personenlink meldet die Zielseite (person_opened), sonst nur Aufklappen

// Die Mitgliederliste eines Gremiums, nach Fraktion gruppiert, mit Foto,
// Dossier-Link und Deckel.
//
// Herausgelöst aus `app/sitzung/[slug]/[sourceId]/sitzung-client.tsx`, als die
// Gremienseite dieselbe Liste brauchte. Eine Kopie wäre der vierte Speiseweg
// derselben Regel gewesen — und genau daran ist die Partei schon einmal
// hängengeblieben (s. docs/personen-gremien.md, „Fraktionsloses ist dreimal
// etwas anderes"). WELCHE Mitglieder hier stehen, entscheidet
// `lib/gremien-stand.besetzungZumStand`; diese Komponente rendert nur.

import Link from "next/link";
import MehrKnopf from "@/app/components/MehrKnopf";
import { PersonFoto } from "@/app/components/PersonFoto";
import { initials } from "@/lib/personen";
import {
  fuehrtKeineFraktionen,
  groupMitgliederByFraktion,
  mitgliederAusschnitt,
  type Gremium,
  type Mitglied,
} from "@/lib/gremien";

export function MitgliedZusatz({ mitglied }: { mitglied: Mitglied }) {
  const rolle = mitglied.rolle && mitglied.rolle !== "Mitglied" ? mitglied.rolle : null;
  if (!mitglied.partei && !rolle) return null;
  return (
    <span className="sitz-rolle">
      {mitglied.partei && `(${mitglied.partei})`}
      {mitglied.partei && rolle ? " · " : ""}
      {rolle}
    </span>
  );
}

export default function MitgliederListe({
  gremium,
  fotos,
  offen,
  onToggle,
}: {
  gremium: Gremium;
  /** Foto-URL je `person_ref`, serverseitig aus dem Personen-Index geschnitten. */
  fotos: Record<string, string>;
  offen: boolean;
  onToggle: () => void;
}) {
  const gruppen = groupMitgliederByFraktion(gremium);
  const ausschnitt = mitgliederAusschnitt(gruppen, offen);
  // Führt das RIS dieser Kommune überhaupt Fraktionen? Wenn nicht, ist „ohne
  // Fraktion" über allen Mitgliedern eine falsche Tatsachenbehauptung.
  const ohneFraktionen = fuehrtKeineFraktionen(gremium);
  return (
    <>
      {ohneFraktionen && (
        <p className="sitz-hinweis">
          Das Ratsinformationssystem dieser Kommune führt keine Fraktionen. Die
          Angabe fehlt deshalb bei allen Mitgliedern.
        </p>
      )}
      {ausschnitt.gruppen.map((grp) => (
        <div className="sitz-fraktion" key={grp.fraktion ?? "ohne"}>
          <div className="sitz-fraktion-name">
            {grp.fraktion ?? (ohneFraktionen ? "Mitglieder" : "ohne Fraktion")}
          </div>
          <ul className="sitz-mitglieder">
            {grp.mitglieder.map((m) => (
              <li key={`${m.name}-${m.rolle ?? ""}`}>
                {/* Foto und Name sind zwei getrennte Ziele und liegen deshalb
                    NEBENEINANDER, nicht ineinander: ein Klick aufs Gesicht
                    zieht das Portrait unbeschnitten auf (`PersonFoto`), ein
                    Klick auf den Namen führt aufs Dossier. Der Avatar im
                    `<Link>` könnte beides nicht — ein Knopf im Link ist
                    ungültiges HTML, und der Klick löste beide Wege zugleich
                    aus. Ohne Foto liefert dieselbe Komponente die
                    Initialen-Kachel, die bewusst KEIN Knopf ist. */}
                <PersonFoto
                  src={m.person_ref ? fotos[m.person_ref] ?? null : null}
                  name={m.name}
                  fallback={initials(m.name)}
                />
                {/* `/person/<id>` und NICHT `/personen?p=<id>`: der erste Weg
                    wird vom Modal-Slot abgefangen und legt das Dossier über die
                    Seite, der zweite ersetzt sie durch die Mandatsträgerliste.
                    Jede andere Stelle außerhalb der Mandatsträgerseite
                    verlinkt ebenso. */}
                {m.person_ref ? (
                  <Link className="sitz-name" href={`/person/${m.person_ref}`}>
                    <span>{m.name}</span>
                    <MitgliedZusatz mitglied={m} />
                  </Link>
                ) : (
                  <span className="sitz-name sitz-ohne-link">
                    <span>{m.name}</span>
                    <MitgliedZusatz mitglied={m} />
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      ))}
      <MehrKnopf
        versteckt={ausschnitt.versteckt}
        offen={offen}
        einzahl="weiteres Mitglied"
        mehrzahl="weitere Mitglieder"
        onClick={onToggle}
      />
    </>
  );
}
