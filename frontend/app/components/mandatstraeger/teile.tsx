"use client";

// Kleine Bausteine, die mehrere Ansichten der Mandatsträger-Seite teilen.

import Link from "next/link";
import { Bell } from "lucide-react";
import { formatDatum } from "@/lib/format-date";
import type { MandatstraegerZeile, RatFraktion, RatMitglied } from "@/lib/mandatstraeger";
import { initials } from "@/lib/personen";
import { OHNE_ANGABE, fraktionsFarbe, parteienDerGruppe } from "@/lib/fraktions-farben";
import { PersonFoto } from "@/app/components/PersonFoto";

export function Avatar({ name, foto, klein = false }: { name: string; foto?: string; klein?: boolean }) {
  return (
    <span className={`av${foto ? " foto" : ""}${klein ? " mt-av-klein" : ""}`} aria-hidden="true">
      {foto ? (
        // Wie in der bisherigen Liste: natives <img> mit lazy, kein next/image.
        // eslint-disable-next-line @next/next/no-img-element
        <img src={foto} alt="" loading="lazy" decoding="async" />
      ) : (
        initials(name)
      )}
    </span>
  );
}

/**
 * Kleiner Avatar, der sich per Klick groß aufziehen lässt (`PersonFoto`). Nur
 * für Stellen, an denen er NICHT in einem Link steckt; ohne Foto bleibt es die
 * Initialen-Kachel der Seite, die bewusst kein Knopf ist.
 */
export function AvatarZoom({ name, foto }: { name: string; foto?: string }) {
  if (!foto) return <Avatar name={name} klein />;
  return <PersonFoto src={foto} name={name} fallback={initials(name)} groesse={26} />;
}

/** Eine Personenzeile im Stil der bisherigen Liste (`.pers-z`). */
export function PersonZeile({
  z,
  href,
  aktiv = false,
  beobachtet = false,
}: {
  z: MandatstraegerZeile;
  href: string;
  aktiv?: boolean;
  beobachtet?: boolean;
}) {
  return (
    <Link
      href={href}
      scroll={false}
      prefetch={false}
      className={`pers-z${aktiv ? " an" : ""}`}
      aria-current={aktiv ? "true" : undefined}
    >
      <Avatar name={z.name} foto={z.foto} />
      <span className="b">
        <span className="n">
          {z.anzeige}
          {z.status === "gewaehlt" && z.ab && (
            <span className="pers-ehemalig" title="Gewählt, Mandat beginnt erst">
              ab {formatDatum(z.ab)}
            </span>
          )}
          {z.status === "ehemalig" && (
            <span className="pers-ehemalig" title="Keine laufende Mitgliedschaft">
              ehemalig
            </span>
          )}
        </span>
        <span className="r">
          {z.amt && <span className="pers-amt">{z.amt.amt}</span>}
          {[z.fraktion, z.ort].filter(Boolean).join(" · ")}
        </span>
      </span>
      {beobachtet && (
        <span className="pers-glocke" title="Du beobachtest diese Person">
          <Bell className="ic" aria-hidden="true" />
          <span className="visually-hidden">wird beobachtet</span>
        </span>
      )}
    </Link>
  );
}

/**
 * Sitzbalken: je Fraktion ein Abschnitt in ihrer Farbe, Name im Tooltip und
 * daneben. Eine Gruppe, deren Mitglieder Parteien tragen, teilt sich nach ihnen.
 */
export function Sitzbalken({
  fraktionen,
  mitglieder,
  label,
}: {
  fraktionen: RatFraktion[];
  mitglieder: RatMitglied[];
  label: string;
}) {
  const summe = fraktionen.reduce((a, f) => a + f.sitze, 0) || 1;
  const abschnitte = fraktionen.flatMap((f) => {
    const block = fraktionsFarbe(f.key, f.parteien);
    const teile = parteienDerGruppe(f, mitglieder);
    if (!teile.length) return [{ key: f.key, title: `${f.label}: ${f.sitze}`, sitze: f.sitze, farbe: block }];
    return teile.map((t) => ({
      key: `${f.key}|${t.partei ?? ""}`,
      title: `${f.label}, ${t.partei ?? "ohne Angabe"}: ${t.sitze}`,
      sitze: t.sitze,
      farbe: t.partei ? fraktionsFarbe(t.partei) : OHNE_ANGABE,
    }));
  });
  return (
    <span className="mt-balken" role="img" aria-label={label}>
      {abschnitte.map((a) => (
        <span key={a.key} title={a.title} style={{ flexGrow: a.sitze / summe, background: a.farbe }} />
      ))}
    </span>
  );
}

export function balkenLabel(fraktionen: { label: string; sitze: number }[]): string {
  return fraktionen.map((f) => `${f.label} ${f.sitze}`).join(", ");
}
