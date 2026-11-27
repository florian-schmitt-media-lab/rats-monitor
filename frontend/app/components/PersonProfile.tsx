import { Fragment } from "react";
import { ExternalLink } from "lucide-react";
import Link from "next/link";
import { formatDatum } from "@/lib/format-date";
import { gremiumPfad } from "@/lib/gremium-detail";
import { PersonFoto } from "./PersonFoto";
import { KontaktWert } from "./KontaktWert";
import { MergeCuration } from "./MergeCuration";
import { PersonFundstellen } from "./PersonFundstellen";
import { PersonBeobachten } from "./PersonBeobachten";
import { PersonMeldungen } from "./PersonMeldungen";
import { DossierReiter, ReiterSeite } from "./DossierReiter";
import TrackeEreignis from "./TrackeEreignis";
import ZuletztMerken from "./mandatstraeger/ZuletztMerken";
import StoryalarmVerweis from "@/app/storyalarm/components/StoryalarmVerweis";
import { nachnameFuerSuche } from "@/lib/fundstellen";
import type { ReiterInfo } from "@/lib/dossier-reiter";
import {
  type PersonProfil,
  type PersonMitgliedschaft,
  initials,
  isMerged,
  partitionMitgliedschaften,
  groupByKommune,
  sortBehandelt,
  fraktionsHinweisKommunen,
  type PersonAmt,
} from "@/lib/personen";

// Praesentationskomponente fuer ein Personenprofil (Server-Component, keine
// Client-Hooks). Wird von der /person-Seite UND vom Intercepting-Modal genutzt.

const CONF_LABEL: Record<string, string> = {
  manual: "manuell bestätigt",
  high: "hohe Sicherheit",
  medium: "mittlere Sicherheit",
};

// stimmrecht wird bewusst NICHT angezeigt: ein OParl-Portal liefert flächig
// votingRight=false (alle offenen Mitgliedschaften, inkl. Bürgermeister im
// Rat) — das Feld hat dort keine Aussagekraft, die Anzeige wäre schlicht falsch.
function Rolle({ rolle }: { rolle: string | null }) {
  return <span className="person-rolle">{rolle || "Mitglied"}</span>;
}

// Gremien als Tabelle (Gremium | Rolle | Seit/Zeitraum), je Kommune eine
// Zwischenzeile. `zeitraum` schaltet die Zeit-Spalte von "seit von" (aktuelle
// Mitgliedschaften) auf "von – bis" (fruehere) um, `ab` auf den kuenftigen
// Beginn (gewaehlt, noch nicht im Amt).
function GremienTabelle({
  list,
  zeitraum = false,
  ab = false,
}: {
  list: PersonMitgliedschaft[];
  zeitraum?: boolean;
  ab?: boolean;
}) {
  return (
    <table className="gremien-tabelle">
      <thead>
        <tr>
          <th>Gremium</th>
          <th>Rolle</th>
          <th>{zeitraum ? "Zeitraum" : ab ? "Ab" : "Seit"}</th>
        </tr>
      </thead>
      <tbody>
        {groupByKommune(list).map((grp) => (
          <Fragment key={grp.stadt}>
            <tr className="gremien-kommune">
              <td colSpan={3}>{grp.stadt}</td>
            </tr>
            {grp.items.map((m, i) => {
              // Der Weg ins Gremium — bis hierher war der Name blanker Text
              // (Testerwunsch vom 08.09.2026). `m.gremium_id` ist byte-gleich
              // mit `Gremium.id`, der Link braucht also kein Namens-Matching.
              //
              // Der Stichtag unterscheidet die beiden Tabellen: eine AKTUELLE
              // Mitgliedschaft führt auf den heutigen Stand (das ist die
              // Wahrheit für „aktuell"), eine FRÜHERE auf den letzten Tag, an
              // dem diese Person dem Gremium angehörte — dort steht sie dann
              // selbst mit drin. Fehlt `bis`, tut es der Eintritt.
              const href = gremiumPfad(m.gremium_id, zeitraum ? m.bis ?? m.von : null);
              return (
              <tr key={`${m.gremium_id}-${i}`}>
                <td className="gremien-name">
                  {href ? (
                    <Link href={href} prefetch={false} className="person-link">
                      {m.gremium_name}
                    </Link>
                  ) : (
                    m.gremium_name
                  )}
                </td>
                <td><Rolle rolle={m.rolle} /></td>
                <td className="gremien-zeit">
                  {zeitraum
                    ? m.von || m.bis
                      ? `${formatDatum(m.von) || "?"} – ${formatDatum(m.bis) || "?"}`
                      : ""
                    : formatDatum(m.von)}
                </td>
              </tr>
              );
            })}
          </Fragment>
        ))}
      </tbody>
    </table>
  );
}

const BEHANDELT_LIMIT = 25;

// Was hinter der Amtsbezeichnung noch stehen muss, damit sie eindeutig ist.
// OB das Gremium dazugehört, entscheidet `aemter.py` und nicht diese Ansicht
// (dort steht es dann in `gremium`, sonst null) — die Regel darf nicht zwischen
// Dossier und Liste auseinanderlaufen. Die Kommune kommt nur bei einem
// zusammengeführten Profil mit Mandaten in mehreren Kommunen dazu.
function amtZusatz(a: PersonAmt, mehrereKommunen: boolean): string {
  return [a.gremium, mehrereKommunen ? a.stadt : null].filter(Boolean).join(" · ");
}

// `imModal`: im Intercepting-Modal ersetzen Profil-zu-Profil-Spruenge (die
// "moeglicherweise dieselbe Person"-Links) den History-Eintrag, statt zu pushen.
// Sonst stapeln sich die Eintraege und das Schliessen per Backdrop/Escape
// (router.back(), s. PersonModal) blaettert erst durch alle zuvor besuchten
// Profile zurueck, statt das Modal zu schliessen. Auf der vollen /person-Seite
// bleibt es beim normalen Push (Zurueck fuehrt zum vorher gelesenen Profil).
export function PersonProfile({
  person,
  imModal = false,
}: {
  person: PersonProfil;
  imModal?: boolean;
}) {
  const { aktuell, kuenftig, frueher } = partitionMitgliedschaften(person.mitgliedschaften);
  const merged = isMerged(person.merge);
  const behandelt = sortBehandelt(person.behandelt, BEHANDELT_LIMIT);
  const kontaktRows = (
    [
      ["E-Mail", person.kontakt.email, "email"],
      ["Telefon", person.kontakt.telefon, "tel"],
      ["Mobil", person.kontakt.mobil, "tel"],
      ["Anschrift", person.kontakt.anschrift, "text"],
      ["Beruf", person.beruf, "text"],
      ["Geburtsdatum", formatDatum(person.geburtsdatum), "text"],
    ] as const
  ).filter(([, v]) => !!v) as [string, string, "tel" | "email" | "text"][];
  const nachname = nachnameFuerSuche(person.nachname, person.name);

  // Die Reiter in ihrer festen Reihenfolge. Was leer ist, bekommt keinen
  // Reiter; „Seit du beobachtest" und die Fundstellen-Zahl kennt erst der
  // Browser, die beiden Abschnitte melden sich selbst (DossierReiter).
  // Die Meldungen stehen VOR den Fundstellen: wer aus der Seitenspalte über
  // den Zähler hierher kommt, sucht genau diese Liste. Die Fundstellen stehen
  // VOR „Eingebracht": was jemand gesagt hat, ist für die Recherche der
  // interessantere Einstieg als die Vorlagenliste.
  const reiter: ReiterInfo[] = [
    { id: "aktuell", titel: "Aktuelle Gremien", anzahl: aktuell.length },
    ...(kuenftig.length > 0
      ? [{ id: "kuenftig", titel: "Künftige Gremien", anzahl: kuenftig.length }]
      : []),
    ...(frueher.length > 0
      ? [{ id: "frueher", titel: "Frühere Gremien", anzahl: frueher.length }]
      : []),
    { id: "meldungen", titel: "Seit du beobachtest", verborgen: true },
    ...(nachname ? [{ id: "funde", titel: "Im Volltext" }] : []),
    ...(person.eingebracht.length > 0
      ? [{ id: "eingebracht", titel: "Eingebracht", anzahl: person.eingebracht.length }]
      : []),
    ...(behandelt.length > 0
      ? [{ id: "behandelt", titel: "In meinen Gremien behandelt", anzahl: person.behandelt.length }]
      : []),
    { id: "quellen", titel: "Quellen", anzahl: person.quellen.length },
  ];

  return (
    <article className="person-profile">
      {/* Zählt „Personendossier geöffnet". Steht HIER und nicht an den drei
          Aufrufern (/person/<id>, /personen, Explorer-Modal), weil sonst der
          eine vergessen würde, der am seltensten angefasst wird. Bis v2 leitete
          der Tracker das aus dem Pfad ab und verpasste damit das Modal ganz.
          Der `key` zählt auch das nächste Dossier: auf /personen?p= wechselt
          die Person, ohne dass die Komponente neu montiert. `einmalJe` zählt
          dasselbe Dossier nicht erneut, wenn die Seite es beim Filtern bloß
          umhängt. */}
      <TrackeEreignis
        key={person.canonical_id}
        name="person_opened"
        detail={{ person: person.canonical_id }}
        einmalJe={person.canonical_id}
      />
      {/* Aus demselben Grund hier: „Zuletzt angesehen" der Mandatsträger-Seite
          soll jedes geöffnete Dossier kennen, egal über welchen Weg. */}
      <ZuletztMerken personId={person.canonical_id} />
      <header className="person-head">
        <PersonFoto src={person.foto} name={person.name} fallback={initials(person.name)} />
        <div className="person-headtext">
          <h1 className="person-name">
            {person.titel ? `${person.titel} ` : ""}
            {person.name}
          </h1>
          <div className="person-chips">
            {/* Das Amt zuerst: „Bürgermeisterin" ist die Angabe, wegen der
                jemand dieses Profil aufschlägt — die Fraktion steht danach.
                Das erste Amt ist das wichtigste (nach Rang sortiert aus
                aemter.py) und wird hervorgehoben; die übrigen stehen ruhiger
                daneben. Wo das Amt ohne den Gremiumsnamen nichts sagt („Vorsitz",
                Ausschussvorsitz), liefert aemter.py ihn mit. */}
            {(person.aemter ?? []).map((a, i) => (
              <span
                key={`${a.stadt}-${a.amt}`}
                className={`person-chip person-chip--amt${i === 0 ? " person-chip--amt-erst" : ""}`}
              >
                {a.amt}
                {amtZusatz(a, person.kommunen.length > 1) && (
                  <span className="person-chip-zusatz">
                    {amtZusatz(a, person.kommunen.length > 1)}
                  </span>
                )}
              </span>
            ))}
            {person.fraktionen.map((f) => (
              <span key={f} className="person-chip person-chip--fraktion">{f}</span>
            ))}
            {(person.parteien ?? []).map((p) => (
              <span key={p} className="person-chip person-chip--partei">{p}</span>
            ))}
            {person.kommunen.map((k) => (
              <span key={k} className="person-chip">{k}</span>
            ))}
          </div>
          {/* Client-Component im ansonsten server-gerenderten Kopf: das Abo
              braucht die angemeldete Adresse aus der App-Schale. Ohne
              Anmeldung rendert sie nichts. */}
          <PersonBeobachten
            person={{
              canonical_id: person.canonical_id,
              name: person.name,
              nachname,
              kommunen: person.kommunen,
            }}
          />
        </div>
      </header>

      {/* Storyalarm-Funde, an denen diese Person beteiligt ist. Der Titel steht
          so sachlich da, wie ihn der Fund führt; leer rendert nichts. Hier und
          nicht an den drei Aufrufern, aus demselben Grund wie oben. */}
      <StoryalarmVerweis art="personen" kennungen={[person.canonical_id]} weg="person" />

      {/* Warum hier keine Fraktion steht. Ohne den Satz sieht ein Leser bei den
          27 Hilteranern nur eine Lücke und hält sie für einen Fehler des
          Ratsmonitors. Der Hinweis hängt am Kennzeichen aus dem Profil
          (kommunen_ohne_fraktionen), nicht an „dieses Profil hat keine
          Fraktion": Bürgermeister und beratende Mitglieder haben zu Recht
          keine. Er nennt die Kommune, weil ein zusammengeführtes Profil
          anderswo sehr wohl eine Fraktion tragen kann. */}
      {fraktionsHinweisKommunen(person).length > 0 && (
        <div className="person-softhint" role="note">
          Das Ratsinformationssystem von{" "}
          {fraktionsHinweisKommunen(person).join(" und ")} führt keine
          Fraktionen. Deshalb steht hier keine Fraktion.
        </div>
      )}

      {merged && (
        <div className="person-merge" role="note">
          <strong>Zusammengeführtes Profil</strong> aus {person.merge.merged_from.length}{" "}
          Quellen ({CONF_LABEL[person.merge.confidence || ""] || "automatisch"}).{" "}
          Grundlage: {person.merge.basis}.{" "}
          <MergeCuration profilId={person.canonical_id} zweck="split" />
        </div>
      )}

      {person.merge.possible_matches.length > 0 && (
        <div className="person-softhint" role="note">
          Möglicherweise dieselbe Person:{" "}
          {person.merge.possible_matches.map((pm, i) => (
            <span key={pm.canonical_id}>
              {i > 0 ? ", " : ""}
              <Link
                href={`/person/${pm.canonical_id}`}
                replace={imModal}
                className="person-link"
              >
                {pm.name}
              </Link>
            </span>
          ))}
          . <span className="person-softhint-reason">{person.merge.possible_matches[0].reason}</span>{" "}
          <MergeCuration
            profilId={person.canonical_id}
            zweck="merge"
            possibleMatches={person.merge.possible_matches.map((pm) => ({
              canonical_id: pm.canonical_id,
              name: pm.name,
            }))}
          />
        </div>
      )}

      {kontaktRows.length > 0 && (
        <section className="person-section">
          <h2>Kontakt &amp; Angaben</h2>
          <dl className="person-kontakt">
            {kontaktRows.map(([k, v, art]) => (
              <div key={k}>
                <dt>{k}</dt>
                <dd><KontaktWert art={art} wert={v} /></dd>
              </div>
            ))}
          </dl>
        </section>
      )}

      <DossierReiter reiter={reiter} personId={person.canonical_id}>
        <ReiterSeite id="aktuell">
          {aktuell.length === 0 ? (
            <p className="person-empty">Keine aktuellen Mitgliedschaften erfasst.</p>
          ) : (
            <GremienTabelle list={aktuell} />
          )}
        </ReiterSeite>

        {kuenftig.length > 0 && (
          <ReiterSeite id="kuenftig">
            <GremienTabelle list={kuenftig} ab />
          </ReiterSeite>
        )}

        {frueher.length > 0 && (
          <ReiterSeite id="frueher">
            <GremienTabelle list={frueher} zeitraum />
          </ReiterSeite>
        )}

        {/* Was das Abo zu dieser Person gemeldet hat. Ohne Abo rendert die
            Komponente nichts, und ihr Reiter bleibt weg. */}
        <PersonMeldungen personId={person.canonical_id} />

        {/* Die Fundstellen suchen zur Laufzeit im Volltext (Client-Component),
            auch solange ihr Reiter nicht gewählt ist: so steht die Trefferzahl
            schon am Reiter. */}
        <PersonFundstellen nachname={nachname} kommunen={person.kommunen} />

        {person.eingebracht.length > 0 && (
          <ReiterSeite id="eingebracht">
            <ul className="person-vorlagen">
              {person.eingebracht.map((v, i) => (
                <li key={`${v.vorlage_id}-${i}`}>
                  <span className="person-vorlage-titel">{v.titel}</span>
                  <span className="person-vorlage-meta">
                    {v.stadt}
                    {v.datum ? ` · ${formatDatum(v.datum)}` : ""}
                  </span>
                  <span className="person-vorlage-basis">
                    {v.urheber_typ === "fraktion"
                      ? "über Fraktion"
                      : v.basis === "titel"
                        ? "aus dem Titel erkannt"
                        : "als Antragsteller erfasst"}
                  </span>
                </li>
              ))}
            </ul>
          </ReiterSeite>
        )}

        {behandelt.length > 0 && (
          <ReiterSeite id="behandelt">
            <ul className="person-vorlagen">
              {behandelt.map((v, i) => (
                <li key={`${v.vorlage_id}-${i}`}>
                  <span className="person-vorlage-titel">{v.titel}</span>
                  <span className="person-vorlage-meta">
                    {v.gremium_name}
                    {v.datum ? ` · ${formatDatum(v.datum)}` : ""}
                  </span>
                </li>
              ))}
            </ul>
          </ReiterSeite>
        )}

        <ReiterSeite id="quellen">
          <ul className="person-quellen">
            {person.quellen.map((q) => (
              <li key={`${q.slug}:${q.source_id}`}>
                {q.stadt} ({q.quelle})
                {q.detail_url && (
                  <>
                    {" · "}
                    <a href={q.detail_url} target="_blank" rel="noopener" className="person-link">
                      im Ratsinformationssystem ansehen{" "}
                      <ExternalLink className="ic" aria-hidden="true" />
                    </a>
                  </>
                )}
              </li>
            ))}
          </ul>
        </ReiterSeite>
      </DossierReiter>
    </article>
  );
}
