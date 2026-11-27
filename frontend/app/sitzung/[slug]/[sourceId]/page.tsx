import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { getGremienData } from "@/lib/gremien-data";
import { getSummaries } from "@/lib/summaries-data";
import { getSitzungsVorschauen } from "@/lib/sitzungs-summaries-data";
import {
  buildGremiumLookup,
  fotosFuerMitglieder,
  matchGremium,
  type Gremium,
} from "@/lib/gremien";
import { getPersonIndex } from "@/lib/personen-data";
import { getGremienHistorie } from "@/lib/gremien-historie-data";
import { besetzungZumStand } from "@/lib/gremien-stand";
import { isoDatumInBerlin } from "@/lib/format-date";
import { sitzungAusPfad, sortierteTops } from "@/lib/sitzung-detail";
import { sitzungAbonnierbar } from "@/lib/abo-gremien";
import { formatDatum } from "@/lib/format-date";
import { getStoryalarmHinweise } from "@/lib/storyalarm-data";
import SitzungClient from "./sitzung-client";

export const revalidate = 300;

// Leeres Array = ISR auf Abruf: jeder Pfad wird beim ersten Aufruf gerendert
// und danach aus dem Cache geliefert. OHNE diesen Export ist die Seite trotz
// `revalidate` dynamisch (generate-static-params.md, „All paths at runtime"),
// s. lib/detailseiten-isr.test.ts.
export function generateStaticParams() {
  return [];
}

type Params = { slug: string; sourceId: string };

async function ladeSitzung(params: Params) {
  const id = sitzungAusPfad(
    decodeURIComponent(params.slug),
    decodeURIComponent(params.sourceId)
  );
  const sitzungen = await getSitzungenData();
  // Ein leerer Index heißt „nicht geladen" (der Loader fällt bei einem
  // Fehler auf [] zurück), nicht „gibt es nicht": werfen statt notFound(),
  // denn die ISR-Seite cachte die 404 sonst 300 s lang für alle.
  if (sitzungen.length === 0) throw new Error("sitzungen.json nicht geladen");
  return { id, sitzung: sitzungen.find((s) => s.id === id) ?? null };
}

export async function generateMetadata({
  params,
}: {
  params: Promise<Params>;
}): Promise<Metadata> {
  const { sitzung } = await ladeSitzung(await params);
  if (!sitzung) return { title: "Sitzung nicht gefunden · Ratsmonitor" };
  const datum = sitzung.sitzungsdatum ? formatDatum(sitzung.sitzungsdatum) : "";
  return {
    title: `${sitzung.gremium ?? "Sitzung"}${datum ? `, ${datum}` : ""} · Ratsmonitor`,
  };
}

export default async function Page({ params }: { params: Promise<Params> }) {
  const p = await params;
  const { sitzung } = await ladeSitzung(p);
  if (!sitzung) notFound();

  const tops = sortierteTops(sitzung.tops);

  // Die Kurzzusammenfassungen der verknüpften Vorlagen holt der SERVER und gibt
  // nur die gebrauchten mit. Eine Tagesordnung mit über 30 Punkten bleibt so ein
  // einziger Render; ein Client-Fetch je Punkt wären 30 Requests für Text, den
  // die meisten nie aufklappen.
  const [gremien, summaries, vorschauen, storyalarm] = await Promise.all([
    getGremienData(),
    tops.some((t) => t.vorlage_id)
      ? getSummaries()
      : Promise.resolve({} as Record<string, string>),
    // Die Vorschau aus der Einladung: ein eigenes, schlankes Artefakt mit
    // Server-Join (Muster beschluss-status.json). Nur der eine Text geht an
    // den Client, nie die Map.
    getSitzungsVorschauen(),
    // Storyalarm-Funde, deren Akten diese Sitzung nennen (Join auf dem
    // Server, an den Client gehen nur Titel und Kategorie).
    getStoryalarmHinweise("sitzungen", [sitzung.id]),
  ]);

  const gebrauchteIds = new Set(tops.map((t) => t.vorlage_id).filter(Boolean) as string[]);
  const zusammenfassungen: Record<string, string> = {};
  for (const id of gebrauchteIds) {
    if (summaries[id]) zusammenfassungen[id] = summaries[id];
  }
  // Gremium-Stammdaten: still degradieren, wenn der Name nicht matcht (genau
  // wie der Explorer es bei fehlender gremien.json tut) — die Seite zeigt dann
  // einfach keine Mitglieder-Sektion.
  const slug = decodeURIComponent(p.slug);
  // Die Kommune muss mit: in einem Amtsportal tragen bis zu 13 Gremien
  // denselben Namen (eines je Mitgliedsgemeinde). Ohne sie zeigte die
  // Seitenspalte die Besetzung einer FREMDEN Gemeinde (s. waehleGremium).
  const gremium: Gremium | null = matchGremium(
    buildGremiumLookup(gremien[slug] ?? []),
    sitzung.gremium,
    sitzung.kommune
  );

  // Welche Besetzung neben dieser Sitzung steht, entscheidet EINE Regel fuer
  // alle Ausgabewege (lib/gremien-stand). Fuer eine Sitzung von 2021 ist das
  // — wo die Quelle datiert — die damalige Besetzung; sonst wie bisher der
  // heutige Stand mit dem Warnsatz daneben.
  //
  // Die Historie bleibt dabei auf dem SERVER: an den Client geht nur die
  // aufgeloeste Liste dieses einen Gremiums.
  const historie = gremium ? (await getGremienHistorie(slug))?.[gremium.id] : null;
  const besetzung = gremium
    ? besetzungZumStand(gremium, sitzung.sitzungsdatum, historie, isoDatumInBerlin(new Date()))
    : null;

  // Die Fotos der Mitglieder stehen im Personen-Index, nicht in gremien.json.
  // Nachgeladen wird er NUR, wenn diese Seite ueberhaupt Mitglieder zeigt: der
  // Index ist die groesste Referenzdatei der App, und eine Sitzung ohne
  // gematchtes Gremium braucht kein einziges Foto daraus. Nach dem ersten
  // Abruf bedient ihn der modul-lokale TTL-Cache (lib/personen-data.ts).
  //
  // Geschnitten wird auf die Liste ZUM STAND: bei einer alten Sitzung sind das
  // die damaligen Mitglieder, nicht die heutigen.
  const fotos =
    besetzung && besetzung.gremium.mitglieder.length > 0
      ? fotosFuerMitglieder(besetzung.gremium.mitglieder, await getPersonIndex())
      : {};

  return (
    <SitzungClient
      sitzung={sitzung}
      tops={tops}
      besetzung={besetzung}
      fotos={fotos}
      zusammenfassungen={zusammenfassungen}
      vorschau={vorschauen[sitzung.id] ?? null}
      abonnierbar={sitzungAbonnierbar(sitzung.sitzungsdatum, isoDatumInBerlin(new Date()))}
      storyalarm={storyalarm}
    />
  );
}
