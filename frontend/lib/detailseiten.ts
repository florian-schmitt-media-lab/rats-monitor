// Die Detailseiten mit dynamischem Segment, die auf Abruf vorgerendert werden
// (ISR, `generateStaticParams` mit leerem Array). EINE Liste für zwei Leser:
// lib/detailseiten-isr.test.ts prüft daran die Exporte, und der Webhook
// app/api/revalidate bricht damit ihren Seiten-Cache nach einem Scrape-Lauf.
// Eine neue Detailseite gehört hier hinein.
export const DETAILSEITEN = [
  "/vorlage/[slug]/[sourceId]",
  "/sitzung/[slug]/[sourceId]",
  "/person/[id]",
  "/themen/[id]",
  "/storyalarm/[fund]",
] as const;
