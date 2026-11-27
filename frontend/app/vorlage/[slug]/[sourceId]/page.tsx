import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getExplorerData, PUBLIC_BASE, type Vorlage } from "@/lib/explorer-data";
import { getGremienData } from "@/lib/gremien-data";
import { getSummaries } from "@/lib/summaries-data";
import { getEntitiesByDoc } from "@/lib/entities-data";
import { getPersonIndex } from "@/lib/personen-data";
import { getBeschlussStatus } from "@/lib/beschluss-status-data";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { getSitzungsVorschauen } from "@/lib/sitzungs-summaries-data";
import { getStoryalarmHinweise } from "@/lib/storyalarm-data";
import { kalenderTermineFuerVorlage } from "@/lib/kalender-eintrag";
import { isoDatumInBerlin } from "@/lib/format-date";
import { buildSitzungsLookup, sitzungsTermineFuer } from "@/lib/sitzungs-lookup";
import { buildEntityChipsMap } from "@/lib/entities";
import { buildPersonLookup, buildSummarySegmentsMap } from "@/lib/summary-person-links";
import { vorlageAusPfad } from "@/lib/vorlage-detail";
import VorlageDetail from "./vorlage-client";

// Die Detailseite einer einzelnen Vorlage — Ziel der Links in den Abo-Benach-
// richtigungen. Vorher zeigte die Mail aufs rohe PDF im Bucket: der Klick lud
// die Datei herunter, statt in den Ratsmonitor zu fuehren, wo Kurzzusammen-
// fassung, Beratungsfolge und Weiterrecherche stehen.
//
// ISR auf Abruf wie die Sitzungsseite: kein `dynamic`-Export, und
// `generateStaticParams` liefert ein LEERES Array (tausende Vorlagen beim
// Build vorzurendern waere Verschwendung). Der Export ist trotzdem Pflicht:
// ohne ihn baut Next die Seite als dynamische Route, jeder Aufruf rendert neu,
// und eine kalte Instanz braucht dafuer ~8 s (lib/detailseiten-isr.test.ts).
// Zwei Regeln aus frontend/CLAUDE.md gelten hier genauso: KEIN `cookies()` im
// Render-Baum (Anmeldezustand und Themen-Freigabe holt der Client aus
// `/api/auth/me`) und keine Loader mit `cache:"no-store"`.
export const revalidate = 300;

export function generateStaticParams() {
  return [];
}

type Params = { slug: string; sourceId: string };

async function ladeVorlage(params: Params) {
  const id = vorlageAusPfad(
    decodeURIComponent(params.slug),
    decodeURIComponent(params.sourceId)
  );
  // Der 6-MB-Index bleibt auf dem SERVER (modul-lokaler TTL-Cache in
  // explorer-data.ts); an den Client geht nur dieser eine Eintrag.
  const data = await getExplorerData();
  // Leer heißt „nicht geladen", nicht „gibt es nicht" — werfen statt einer
  // 404, die die ISR-Seite 300 s lang für alle cachte (s. Sitzungsseite).
  if (data.length === 0) throw new Error("explorer.json nicht geladen");
  return { id, vorlage: data.find((v) => v.id === id) ?? null };
}

export async function generateMetadata({
  params,
}: {
  params: Promise<Params>;
}): Promise<Metadata> {
  const { vorlage } = await ladeVorlage(await params);
  // noindex: Deep-Link-Ziele aus Benachrichtigungsmails gehoeren nicht in
  // Suchmaschinen. Die App liegt zwar ohnehin hinter dem Login-Zwang, aber der
  // faellt weg, wenn `USER_SESSION_SECRET` fehlt (Notbremse in proxy.ts).
  const robots = { index: false, follow: false };
  if (!vorlage) return { title: "Vorlage nicht gefunden · Ratsmonitor", robots };
  const vnr = vorlage.vorlagennummer ? ` (${vorlage.vorlagennummer})` : "";
  return { title: `${vorlage.betreff || "Vorlage"}${vnr} · Ratsmonitor`, robots };
}

export default async function Page({ params }: { params: Promise<Params> }) {
  const p = await params;
  // Die übrigen Indexe starten GLEICHZEITIG mit dem Vorlagen-Index, nicht
  // danach: auf einer kalten Instanz lädt jeder davon mehrere MB aus GCS, und
  // hintereinander summierte sich das zu Sekunden vor dem ersten Byte.
  const [
    { id, vorlage },
    [summaries, gremien, entitiesByDoc, personIndex, beschluss, sitzungen, vorschauen, storyalarm],
  ] = await Promise.all([
    ladeVorlage(p),
    Promise.all([
      getSummaries(),
      getGremienData(),
      getEntitiesByDoc(),
      getPersonIndex(),
      getBeschlussStatus(),
      getSitzungenData(),
      getSitzungsVorschauen(),
      // Storyalarm-Funde, die diese Vorlage belegen (storyalarm/verweise.json,
      // Join auf dem Server; an den Client gehen nur Titel und Kategorie).
      getStoryalarmHinweise(
        "vorlagen",
        [vorlageAusPfad(decodeURIComponent(p.slug), decodeURIComponent(p.sourceId))],
      ),
    ]),
  ]);
  if (!vorlage) notFound();

  // Kurzzusammenfassung anheften — genau wie im Explorer, nur fuer einen
  // Eintrag. Der Cache in explorer-data.ts bleibt unangetastet (neues Objekt).
  const mitSummary: Vorlage = summaries[id]
    ? { ...vorlage, kurzzusammenfassung: summaries[id] }
    : vorlage;
  // Mandatstraeger-Namen in der Zusammenfassung serverseitig verlinken.
  const segments = buildSummarySegmentsMap(
    [mitSummary],
    buildPersonLookup(personIndex)
  )[id];
  // Themen-Chips immer bauen; ob sie ANGEZEIGT werden, entscheidet der Client
  // anhand der Beta-Freigabe (`themenUi`), wie im Explorer.
  const chips = buildEntityChipsMap([vorlage], entitiesByDoc, PUBLIC_BASE)[id];
  // Gremien-Stammdaten des Portals als Array (eine Map ueberlebt die
  // RSC-Grenze nicht); der Client baut daraus seinen Lookup.
  const gremienDesPortals = gremien[decodeURIComponent(p.slug)] ?? [];
  // Beratungstermin -> Sitzungsseite. Aufgeloest wird auf dem SERVER, und an
  // den Client gehen nur die Treffer DIESER Vorlage: der Sitzungs-Index ist
  // knapp 1 MB und waechst mit jedem Archiv-Jahr (gleiche Regel wie beim
  // Vorlagen-Index oben).
  const sitzungsTermine = sitzungsTermineFuer(
    buildSitzungsLookup(sitzungen),
    vorlage.slug,
    vorlage.beratungen
  );
  // Kalendertermine der anstehenden Beratungen, ebenfalls nur für DIESE
  // Vorlage. Das Server-„heute" ist hier nur eine Vorauswahl (die Seite ist
  // ISR-gecacht); ob ein Termin noch angeboten wird, entscheidet die
  // Komponente mit dem Datum des Browsers.
  const heuteIso = isoDatumInBerlin(new Date());
  const kalenderTermine = kalenderTermineFuerVorlage({
    sitzungen,
    vorlage,
    vorschauen,
    heuteIso,
  });

  return (
    <VorlageDetail
      vorlage={mitSummary}
      gremienDesPortals={gremienDesPortals}
      chips={chips}
      summarySegments={segments}
      sitzungsTermine={sitzungsTermine}
      kalenderTermine={kalenderTermine}
      heuteVomServer={heuteIso}
      // Hier der VOLLE Eintrag: die Detailseite ist der Ort, an dem das Urteil
      // nachpruefbar sein muss (woertliches Zitat + Sprung ins Protokoll-PDF).
      beschluss={beschluss.detail[id]}
      storyalarm={storyalarm}
    />
  );
}
