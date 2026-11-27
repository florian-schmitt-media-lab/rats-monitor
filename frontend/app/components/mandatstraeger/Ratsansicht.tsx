"use client";

// „Wer sitzt wo": ein Rat als Ganzes. Halbrund nach Fraktion, Spitzenämter,
// Fraktionsblöcke mit dem Vorsitz zuerst, die Ausschüsse desselben Portals.
// Alle Angaben kommen aus data/raete.json (Python: raete.py); hier wird nur
// gezeichnet. Gibt es den neu gewählten Rat schon im RIS, schaltet ein
// Umschalter zwischen dem amtierenden und dem künftigen.

import Link from "next/link";
import { useMemo, useState } from "react";
import { ArrowRight, Bell } from "lucide-react";
import { formatDatum } from "@/lib/format-date";
import { OHNE_ANGABE, fraktionsFarbe, parteienDerGruppe, sitzFarben } from "@/lib/fraktions-farben";
import { aboGremiumFuerRat, ratGremiumId, type GremiumEintrag, type MandatstraegerZeile, type Rat, type RatFraktion, type RatMitglied } from "@/lib/mandatstraeger";
import { halbrund, mehrheitsSatz } from "@/lib/rat-ansicht";
import { gremiumPfad } from "@/lib/gremium-detail";
import { AvatarZoom } from "./teile";
import TrackeEreignis from "@/app/components/TrackeEreignis";
import { meldeRatsansichtStand } from "@/lib/analytics/mandatstraeger-meldung";
import { GremienAboKnopf } from "@/app/components/GremienAboKnopf";

const GREMIEN_ANFANG = 12;

const tagDavor = (iso: string) => {
  const d = new Date(`${iso}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() - 1);
  return d.toISOString().slice(0, 10);
};

function Halbrund({ fraktionen, mitglieder, sitze }: { fraktionen: RatFraktion[]; mitglieder: RatMitglied[]; sitze: number }) {
  const punkte = useMemo(() => halbrund(sitze), [sitze]);
  // Jeder Sitz in der Partei seines Mitglieds: eine Gruppe Grüne/Volt zeigt
  // grüne Sitze und einen Volt-Sitz, nicht einen einfarbigen Block.
  const farben = sitzFarben(fraktionen, mitglieder);
  const r = Math.max(0.018, Math.min(0.06, 0.9 / Math.sqrt(sitze) / 4));
  return (
    <svg className="mt-halbrund" viewBox="-1.08 -1.08 2.16 1.16" role="img" aria-label={`${sitze} Sitze`}>
      {punkte.map((p, i) => (
        <circle key={i} cx={p.x} cy={p.y} r={r} style={{ fill: farben[i] ?? "var(--line)" }} />
      ))}
      <text x="0" y="-0.08" textAnchor="middle" className="mt-halbrund-zahl">
        {sitze}
      </text>
    </svg>
  );
}

export default function Ratsansicht({
  rat,
  zeilen,
  gremien,
  hrefFuer,
  beobachtet,
}: {
  rat: Rat;
  zeilen: Map<string, MandatstraegerZeile>;
  /** Alle Gremien des Gebiets; gezeigt werden die desselben Portals. */
  gremien: GremiumEintrag[];
  hrefFuer: (id: string) => string;
  beobachtet: ReadonlySet<string>;
}) {
  const [kuenftig, setKuenftig] = useState(false);
  const [alleGremien, setAlleGremien] = useState(false);
  const stand = kuenftig && rat.kuenftig ? rat.kuenftig : { mitglieder: rat.mitglieder, fraktionen: rat.fraktionen };
  // Mitglieder ohne Fraktionsangabe stehen in keinem Block, zählen aber als
  // Sitz (raete.py); im Halbrund bleiben sie neutral.
  const sitze = kuenftig && rat.kuenftig ? rat.kuenftig.mitglieder.length : rat.sitze;
  const satz = mehrheitsSatz(stand.fraktionen, sitze);
  const ausschuesse = gremien
    .filter((g) => g.slug === rat.slug && g.key !== ratGremiumId(rat) && g.art !== "Fraktion/Gruppe" && (!rat.kommune || g.kommune === rat.kommune))
    .sort((a, b) => b.mitglieder - a.mitglieder);

  // Fraktionsblöcke in der Reihenfolge der Sitzverteilung; Vorsitz zuerst.
  const bloecke = stand.fraktionen.map((f) => ({
    ...f,
    mitglieder: stand.mitglieder
      .filter((m) => (m.fraktion_key ?? m.fraktion ?? "") === f.key)
      .sort((a, b) => Number(istVorsitz(b)) - Number(istVorsitz(a)) || a.name.localeCompare(b.name, "de")),
  }));
  const ohneFraktion = stand.mitglieder.filter(
    (m) => !stand.fraktionen.some((f) => f.key === (m.fraktion_key ?? m.fraktion ?? "")),
  );

  const name = (m: { person_ref: string | null; name: string }) =>
    m.person_ref && zeilen.has(m.person_ref) ? (
      <Link href={hrefFuer(m.person_ref)} scroll={false} prefetch={false}>
        {zeilen.get(m.person_ref)!.anzeige}
      </Link>
    ) : (
      m.name
    );

  return (
    <section className="kachel mt-rat" aria-label={rat.name}>
      {/* Zählt jede Ratsansicht, ob über die Räte-Kachel oder den Gremienfilter;
          die Rückkehr aus einem Dossier montiert neu und zählt nicht. */}
      <TrackeEreignis
        key={ratGremiumId(rat)}
        name="ratsansicht_geoeffnet"
        detail={{ kommune: rat.slug }}
        einmalJe={ratGremiumId(rat)}
      />
      <div className="mt-rat-kopf ga-kopf">
        <div className="ga-kopf-text">
          <h2 className="mt-rat-titel">{rat.name}</h2>
          <p className="mt-muted mt-rat-sub">
            <span className="mt-ort">{rat.kommune || rat.stadt}</span> {sitze} Sitze{" · "}
            {gremiumPfad(ratGremiumId(rat)) && (
              <Link href={gremiumPfad(ratGremiumId(rat))!} prefetch={false} className="mt-link">
                Sitzungen und Vorlagen <ArrowRight className="ic" aria-hidden="true" />
              </Link>
            )}
          </p>
        </div>
        {/* Wer auf einen Rat filtert, betreut meist diese Kommune: was der Rat
            beschließt, soll er ohne Umweg über die Gremiumsseite bekommen. */}
        <GremienAboKnopf typ="gremium" gremium={aboGremiumFuerRat(rat, gremien)} />
      </div>

      {rat.kuenftig && (
        <div className="ansicht-wahl mt-rat-wahl" role="radiogroup" aria-label="Welcher Rat">
          <button type="button" role="radio" aria-checked={!kuenftig} className="chip" aria-pressed={!kuenftig} onClick={() => {
              setKuenftig(false);
              meldeRatsansichtStand("heute", rat.slug);
            }}>
            Bis {formatDatum(tagDavor(rat.kuenftig.ab))}
          </button>
          <button type="button" role="radio" aria-checked={kuenftig} className="chip" aria-pressed={kuenftig} onClick={() => {
              setKuenftig(true);
              meldeRatsansichtStand("kuenftig", rat.slug);
            }}>
            Ab {formatDatum(rat.kuenftig.ab)}, neu gewählt
          </button>
        </div>
      )}

      <div className="mt-rat-oben">
        <Halbrund fraktionen={stand.fraktionen} mitglieder={stand.mitglieder} sitze={sitze} />
        <div className="mt-rat-legende">
          {satz && (
            <p className="mt-rat-satz">
              <b>{satz.fett}</b> {satz.rest}
            </p>
          )}
          <ul className="mt-legende">
            {stand.fraktionen.map((f) => {
              const teile = parteienDerGruppe(f, stand.mitglieder);
              return (
                <li key={f.key}>
                  <span className="mt-punkt" style={{ background: fraktionsFarbe(f.key, f.parteien) }} aria-hidden="true" />
                  <span>{f.label}</span>
                  <b>{f.sitze}</b>
                  {teile.length > 0 && (
                    <span className="mt-legende-teile">
                      {teile.map((t) => (
                        <span
                          key={t.partei ?? ""}
                          title={t.erschlossen ? "Im RIS ohne Partei, aus der Gruppe erschlossen" : undefined}
                        >
                          <span
                            className="mt-punkt"
                            style={{ background: t.partei ? fraktionsFarbe(t.partei) : OHNE_ANGABE }}
                            aria-hidden="true"
                          />
                          {t.partei ?? "ohne Angabe"} {t.sitze}
                        </span>
                      ))}
                    </span>
                  )}
                </li>
              );
            })}
          </ul>
        </div>
      </div>

      {!kuenftig && rat.spitze.length > 0 && (
        <ul className="mt-spitze">
          {rat.spitze.map((s) => {
            const z = s.person_ref ? zeilen.get(s.person_ref) : undefined;
            return (
              <li key={`${s.amt}-${s.name}`}>
                <AvatarZoom name={s.name} foto={z?.foto} />
                <span>
                  <span className="pers-amt">{s.amt}</span>
                  <span className="mt-spitze-name">
                    {name(s)} {s.fraktion && <span className="mt-muted">{s.fraktion}</span>}
                  </span>
                </span>
              </li>
            );
          })}
        </ul>
      )}

      <h3 className="mt-h3">
        Fraktionen <span className="mt-muted">Vorsitz zuerst, dann nach Name</span>
      </h3>
      <div className="mt-bloecke">
        {bloecke.map((b) => (
          <div key={b.key} className="mt-block">
            <div className="mt-block-kopf">
              <span className="mt-punkt" style={{ background: fraktionsFarbe(b.key, b.parteien) }} aria-hidden="true" />
              <b>{b.label}</b>
              <span className="mt-muted">{b.sitze} {b.sitze === 1 ? "Sitz" : "Sitze"}</span>
            </div>
            <ul>
              {b.mitglieder.map((m) => (
                <MitgliedZeile key={`${m.person_ref ?? m.name}`} m={m} name={name(m)} beobachtet={!!m.person_ref && beobachtet.has(m.person_ref)} />
              ))}
            </ul>
          </div>
        ))}
        {ohneFraktion.length > 0 && (
          <div className="mt-block">
            <div className="mt-block-kopf">
              <b>Ohne Fraktionsangabe</b>
              <span className="mt-muted">{ohneFraktion.length}</span>
            </div>
            <ul>
              {ohneFraktion.map((m) => (
                <MitgliedZeile key={`${m.person_ref ?? m.name}`} m={m} name={name(m)} beobachtet={!!m.person_ref && beobachtet.has(m.person_ref)} />
              ))}
            </ul>
          </div>
        )}
      </div>

      {ausschuesse.length > 0 && (
        <>
          <h3 className="mt-h3">
            Weitere Gremien <span className="mt-muted">{ausschuesse.length}, nach Größe</span>
          </h3>
          <table className="mt-tabelle mt-gremien">
            <thead>
              <tr>
                <th>Gremium</th>
                <th>Vorsitz</th>
                <th className="mt-zahl">Mitglieder</th>
              </tr>
            </thead>
            <tbody>
              {(alleGremien ? ausschuesse : ausschuesse.slice(0, GREMIEN_ANFANG)).map((g) => (
                <tr key={g.key}>
                  <td>
                    {gremiumPfad(g.key) ? (
                      <Link href={gremiumPfad(g.key)!} prefetch={false}>
                        {g.name}
                      </Link>
                    ) : (
                      g.name
                    )}
                  </td>
                  <td>{g.vorsitz_ref && zeilen.has(g.vorsitz_ref) ? name({ person_ref: g.vorsitz_ref, name: g.vorsitz ?? "" }) : (g.vorsitz ?? "")}</td>
                  <td className="mt-zahl">{g.mitglieder}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {ausschuesse.length > GREMIEN_ANFANG && !alleGremien && (
            <button type="button" className="hs-link mt-mehr" onClick={() => setAlleGremien(true)}>
              Alle {ausschuesse.length} Gremien zeigen
            </button>
          )}
        </>
      )}
    </section>
  );
}

function istVorsitz(m: RatMitglied): boolean {
  return m.rollen.some((r) => /vorsitz/i.test(r));
}

function MitgliedZeile({ m, name, beobachtet }: { m: RatMitglied; name: React.ReactNode; beobachtet: boolean }) {
  const rollen = [...new Set([m.amt, ...m.rollen.filter((r) => /vorsitz|stellv/i.test(r))].filter(Boolean))] as string[];
  return (
    <li>
      <span>{name}</span>
      {rollen.map((r) => (
        <span key={r} className="person-rolle mt-rolle">
          {r}
        </span>
      ))}
      {beobachtet && <Bell className="ic pers-glocke mt-glocke" aria-label="beobachtet" />}
    </li>
  );
}
