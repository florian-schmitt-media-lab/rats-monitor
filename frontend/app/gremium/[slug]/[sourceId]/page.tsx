import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { getGremienData } from "@/lib/gremien-data";
import { getGremienHistorie } from "@/lib/gremien-historie-data";
import { getPersonIndex } from "@/lib/personen-data";
import { getExplorerData } from "@/lib/explorer-data";
import { buildGremiumLookup, fotosFuerMitglieder } from "@/lib/gremien";
import { besetzungZumStand, umbruchStaende } from "@/lib/gremien-stand";
import { gremiumAusPfad, standAusQuery, vorlagenDesGremiums } from "@/lib/gremium-detail";
import { formatDatum, isoDatumInBerlin } from "@/lib/format-date";
import { portalNamen } from "@/lib/portal-namen-server";
import { portalLabel } from "@/lib/abo";
import { getStoryalarmHinweise } from "@/lib/storyalarm-data";
import GremiumClient from "./gremium-client";

// Die Detailseite eines Gremiums — bis hierher die letzte Entität ohne eigene
// URL. Sie beantwortet zwei Fragen, die das Popover nicht beantworten konnte:
// „wer sitzt da?" als teilbarer Link, und „wer saß da AM 15.06.2021?".
//
// **Kein `revalidate`, absichtlich.** Die Seite liest `?stand=`, und ISR cacht
// nach Pfad, nicht nach Query — ein Stichtag aus dem Cache wäre der Stichtag
// des ersten Besuchers. Teuer ist das nicht: alle Loader bedienen sich aus
// ihrem modul-lokalen TTL-Cache, die Seite rendert also aus dem Speicher.
//
// Zwei Regeln aus frontend/CLAUDE.md gelten hier wie überall: KEIN `cookies()`
// im Render-Baum, und die großen Indexe bleiben auf dem Server.

type Params = { slug: string; sourceId: string };
type Suche = Promise<Record<string, string | string[] | undefined>>;

async function ladeGremium(params: Params) {
  const slug = decodeURIComponent(params.slug);
  const id = gremiumAusPfad(slug, decodeURIComponent(params.sourceId));
  const gremien = await getGremienData();
  return { slug, id, gremium: (gremien[slug] ?? []).find((g) => g.id === id) ?? null };
}

export async function generateMetadata({
  params,
  searchParams,
}: {
  params: Promise<Params>;
  searchParams: Suche;
}): Promise<Metadata> {
  const { gremium } = await ladeGremium(await params);
  // noindex wie bei Vorlage und Sitzung: Deep-Link-Ziele aus der App gehören
  // nicht in Suchmaschinen.
  const robots = { index: false, follow: false };
  if (!gremium) return { title: "Gremium nicht gefunden · Ratsmonitor", robots };
  const stand = standAusQuery((await searchParams).stand);
  return {
    title: `${gremium.name}${stand ? `, Stand ${formatDatum(stand)}` : ""} · Ratsmonitor`,
    robots,
  };
}

export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<Params>;
  searchParams: Suche;
}) {
  const roh = await params;
  const slug = decodeURIComponent(roh.slug);
  const id = gremiumAusPfad(slug, decodeURIComponent(roh.sourceId));
  // Alle vier Indexe GLEICHZEITIG: auf der kalten Instanz addierten sie sich
  // nacheinander zu 2,5 s (Kalttest 2026-10-02), gleichzeitig zählt nur der
  // größte (explorer.json). Der Personen-Index kommt auch für ein leeres
  // Gremium mit: er kostet dann Bandbreite, aber keine Wartezeit.
  //
  // Die Historie bleibt auf dem SERVER (eine Datei je Kommune, s.
  // lib/gremien-historie-data). An den Client geht nur die aufgelöste Liste
  // dieses einen Gremiums zu diesem einen Stichtag.
  const [gremien, historien, personIndex, vorlagen, namen, storyalarm] = await Promise.all([
    getGremienData(),
    getGremienHistorie(slug),
    getPersonIndex(),
    getExplorerData(),
    // Der Portalname für das Gremien-Abo (Zeile „Melle" auf /abos); die
    // Tabelle hängt am selben gecachten Index wie `vorlagen`.
    portalNamen(),
    // Storyalarm-Funde, an denen dieses Gremium beteiligt ist (Join auf dem
    // Server, an den Client gehen nur Titel und Kategorie).
    getStoryalarmHinweise("gremien", [id]),
  ]);
  const gremiumListe = gremien[slug] ?? [];
  const gremium = gremiumListe.find((g) => g.id === id);
  if (!gremium) notFound();
  const stand = standAusQuery((await searchParams).stand);
  const heute = isoDatumInBerlin(new Date());

  const historie = historien?.[gremium.id] ?? null;
  const besetzung = besetzungZumStand(gremium, stand, historie, heute);
  // Stände, die die Daten selbst hergeben — keine erfundenen Wahlperioden.
  const staende = historie ? umbruchStaende(historie.zeilen, heute) : [];

  const fotos = fotosFuerMitglieder(besetzung.gremium.mitglieder, personIndex);
  // Nur die jüngsten Vorlagen dieses Gremiums, nie der 8-MB-Index.
  const durchlauf = vorlagenDesGremiums(vorlagen, gremium, buildGremiumLookup(gremiumListe));

  return (
    <GremiumClient
      slug={slug}
      stadt={portalLabel(slug, namen)}
      besetzung={besetzung}
      fotos={fotos}
      staende={staende}
      vorlagen={durchlauf.vorlagen}
      vorlagenGesamt={durchlauf.gesamt}
      storyalarm={storyalarm}
    />
  );
}
