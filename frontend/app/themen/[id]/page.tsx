import type { Metadata } from "next";
import { notFound } from "next/navigation";
import Link from "next/link";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { getEntity } from "@/lib/entities-data";
import { TYP_LABELS, sortEntityDocs, type EntityDocRef } from "@/lib/entities";

// Themen-Detailseite: eine Entitaet (Bauprojekt, B-Plan, Organisation, …) mit
// allen Dokumenten, in denen sie vorkommt — chronologisch absteigend. Der
// "PDF öffnen"-Link fuehrt in den Viewer mit Entity-Highlights (&entity=<id>).
// Ungueltige/unbekannte Id -> notFound() (der Loader validiert die Id selbst).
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
  const entity = await getEntity(id, { strikt: true });
  return { title: entity ? `${entity.name} · Ratsmonitor` : "Thema · Ratsmonitor" };
}

function fmtDate(d: string | null): string {
  if (!d) return "";
  const [y, m, da] = d.split("-");
  return `${da}.${m}.${y}`;
}

// Menschenlesbares Dokument-Label: Vorlagen zeigen ihre Rolle (Vorlage/Anlage),
// Sitzungsdokumente ihr Label (Protokoll, Beschlussübersicht, …).
function docLabel(doc: EntityDocRef): string {
  if (doc.art === "sitzung") return doc.label || "Sitzungsdokument";
  return doc.label || (doc.rolle === "anlage" ? "Anlage" : "Vorlage");
}

export default async function ThemaPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const entity = await getEntity(id, { strikt: true });
  if (!entity) notFound();
  const docs = sortEntityDocs(entity.docs);
  return (
    <main className="person-page">
      <div className="person-page-inner themen-inner">
        <Link href="/themen" className="person-back">
          <ArrowLeft className="ic" aria-hidden="true" /> Alle Themen
        </Link>
        <div className="themen-kopf">
          <span className={`etyp etyp-${entity.typ}`}>{TYP_LABELS[entity.typ]}</span>
          <h1 className="personen-titel">{entity.name}</h1>
          <p className="themen-kopf-meta">
            {entity.staedte.join(", ")}
            {" · "}
            {docs.length} {docs.length === 1 ? "Dokument" : "Dokumente"}
          </p>
          {entity.person_id && (
            <p className="themen-kopf-person">
              <Link href={`/person/${entity.person_id}`} className="person-link">
                Zum Personenprofil →
              </Link>
            </p>
          )}
          {entity.aliase.length > 0 && (
            <p className="themen-aliase">
              Auch erwähnt als: {entity.aliase.join(" · ")}
            </p>
          )}
        </div>

        {docs.length === 0 ? (
          <div className="empty">Keine Dokumente zu diesem Thema.</div>
        ) : (
          <ul className="themen-docs">
            {docs.map((doc) => (
              <li key={doc.pdf_key} className="themen-doc">
                <div className="themen-doc-meta">
                  {doc.datum && <span className="date">{fmtDate(doc.datum)}</span>}
                  {(doc.stadt || doc.kommune) && (
                    <span className="themen-doc-stadt">{doc.stadt || doc.kommune}</span>
                  )}
                  <span className="art art-vorlage">{docLabel(doc)}</span>
                  {doc.vorlagennummer && <span className="vnr">{doc.vorlagennummer}</span>}
                </div>
                <h3 className="themen-doc-titel">
                  {doc.art === "sitzung"
                    ? doc.gremium || "Sitzung"
                    : doc.betreff || "(ohne Betreff)"}
                </h3>
                <div className="links">
                  <a
                    className="lnk"
                    href={`/pdf?src=${encodeURIComponent(doc.pdf_key)}&entity=${entity.id}`}
                    target="_blank"
                    rel="noopener"
                  >
                    PDF öffnen <ExternalLink className="ic" aria-hidden="true" />
                  </a>
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </main>
  );
}
