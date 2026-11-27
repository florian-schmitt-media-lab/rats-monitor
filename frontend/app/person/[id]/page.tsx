import type { Metadata } from "next";
import { notFound } from "next/navigation";
import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { getPerson } from "@/lib/personen-data";
import { PersonProfile } from "@/app/components/PersonProfile";

// Vollstaendige, teilbare Personenseite (Direkteinstieg / Refresh / Share).
// noindex kommt aus dem Root-Layout (Metadata.robots). Aus dem Explorer heraus
// wird stattdessen das Intercepting-Modal (@modal/(.)person) gezeigt.
export const revalidate = 300;

// Leeres Array = ISR auf Abruf: jeder Pfad wird beim ersten Aufruf gerendert
// und danach aus dem Cache geliefert. OHNE diesen Export ist die Seite trotz
// `revalidate` dynamisch (generate-static-params.md, „All paths at runtime"),
// s. lib/detailseiten-isr.test.ts.
export function generateStaticParams() {
  return [];
}

export async function generateMetadata({
  params,
}: {
  params: Promise<{ id: string }>;
}): Promise<Metadata> {
  const { id } = await params;
  const person = await getPerson(id, { strikt: true });
  return { title: person ? `${person.name} · Ratsmonitor` : "Person · Ratsmonitor" };
}

export default async function PersonPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const person = await getPerson(id, { strikt: true });
  if (!person) notFound();
  return (
    <main className="person-page">
      <div className="person-page-inner">
        <Link href="/explorer" className="person-back">
          <ArrowLeft className="ic" aria-hidden="true" /> Zurück zum Explorer
        </Link>
        <PersonProfile person={person} />
      </div>
    </main>
  );
}
