import type { Metadata } from "next";
import { notFound } from "next/navigation";
import Link from "next/link";
import {
  ArrowLeft,
  ChartLine,
  Euro,
  Eye,
  FileText,
  History,
  Hourglass,
  Landmark,
  ListChecks,
  MessageCircleQuestion,
  Quote,
  Scale,
  Sparkles,
  User,
  Users,
  Vote,
} from "lucide-react";
import { getFund, isValidFundId } from "@/lib/storyalarm-data";
import {
  KI_ETIKETT,
  KI_ETIKETT_TITEL,
  abschnitte,
  belegNummer,
  beteiligtenHref,
  datumDe,
  gefundenAm,
  kategorieName,
  letzteAkteSatz,
  pressefragen,
  quelleOhneNummer,
  rolleLabel,
  signalLabel,
  sitzungHref,
  verlaufGrafik,
  verlaufWertSpalte,
  verlaufZeilen,
  vorlageHref,
  vorlageNummer,
  type Beteiligter,
  type Fund,
  type Staerke,
} from "@/lib/storyalarm";
import { buildPdfHref } from "@/lib/pdf-nav";
import StaerkeAnzeige from "../components/StaerkeAnzeige";
import FundAktionen from "./FundAktionen";
import Sprungleiste from "./Sprungleiste";
import NachOben from "./NachOben";
import KopierKnopf from "./KopierKnopf";
import PdfSprung from "./PdfSprung";

// Die Fundseite (Variante 6, Bildschirm 3): ein Fund in Lesebreite mit
// klebender Sprungleiste, Verlauf, Belegen, Kontext, offenen Punkten, Fragen
// an die Pressestelle, Akten und Beteiligten. Abschnitte ohne Daten entfallen
// samt Sprungmarke (lib/storyalarm.ts `abschnitte`). Der persönliche Zustand
// (Merken, Einschätzung) kommt nach dem Mount (FundAktionen).
export const revalidate = 300;

// Leeres Array = ISR auf Abruf (generate-static-params.md, „All paths at
// runtime"); ohne den Export wäre die Seite trotz `revalidate` dynamisch
// (lib/detailseiten-isr.test.ts).
export function generateStaticParams() {
  return [];
}

type Props = { params: Promise<{ fund: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { fund } = await params;
  const f = isValidFundId(fund) ? await getFund(fund, { strikt: true }) : null;
  return { title: f ? `${f.titel} · Storyalarm` : "Storyalarm · Ratsmonitor", robots: { index: false } };
}

const KAT_ICON = { geld: Euro, aufsicht: Scale, vorhaben: Hourglass, abstimmungen: Vote, personen: Eye };

const BETEILIGTE_GRUPPEN: { art: string; label: string }[] = [
  { art: "person", label: "Personen" },
  { art: "gremium", label: "Gremien" },
  { art: "fraktion", label: "Fraktionen" },
  { art: "institution", label: "Institutionen" },
];

export default async function FundSeite({ params }: Props) {
  const { fund: id } = await params;
  if (!isValidFundId(id)) notFound();
  const f = await getFund(id, { strikt: true });
  if (!f) notFound();

  const teile = abschnitte(f);
  const KatIcon = KAT_ICON[f.kategorie] ?? Euro;
  const fragen = pressefragen(f);

  return (
    <main className="person-page sa-fund">
      <div className="person-page-inner">
        <Link className="person-back" href={`/storyalarm?kat=${f.kategorie}`}>
          <ArrowLeft className="ic" aria-hidden="true" />
          {kategorieName(f.kategorie)}
        </Link>
        <div className="sa-f-etiketten">
          <span className="sa-f-kat">
            <KatIcon className="ic" aria-hidden="true" />
            {kategorieName(f.kategorie)}
          </span>
          {f.signale.map((s) => (
            <Link
              key={s}
              className="sa-signal"
              href={`/storyalarm?signal=${encodeURIComponent(s)}`}
              title="Ähnliche Funde zeigen"
              prefetch={false}
            >
              {signalLabel(s)}
            </Link>
          ))}
          <StaerkeAnzeige staerke={f.staerke as Staerke} />
        </div>
        <h1 className="personen-titel sa-f-titel">{f.titel}</h1>
        <p className="sa-f-meta">
          {letzteAkteSatz(f) ? <span>{letzteAkteSatz(f)}</span> : null}
          <span>{gefundenAm(f.gefunden_am)}</span>
          <span className="sa-ki" title={KI_ETIKETT_TITEL}>
            <Sparkles className="ic" aria-hidden="true" />
            {KI_ETIKETT}
          </span>
        </p>

        <FundAktionen fundId={f.id} kategorie={f.kategorie} herkunft={f.herkunft} />

        {teile.length > 1 ? <Sprungleiste abschnitte={teile} /> : null}

        {teile.some((t) => t.id === "befund") ? (
          <section className="kachel kachel-pad sa-abschnitt" id="befund">
            <h2 className="sa-h">Befund</h2>
            {absaetze(f.befund).map((t, i) => (
              <p key={i} className="sa-text">
                {t}
              </p>
            ))}
            {f.staerke_begruendung ? (
              <p className="sa-staerke-satz">
                <StaerkeAnzeige staerke={f.staerke as Staerke} fett />
                <span>{f.staerke_begruendung}</span>
              </p>
            ) : null}
          </section>
        ) : null}

        {teile.some((t) => t.id === "verlauf") && f.verlauf ? <VerlaufAbschnitt f={f} /> : null}

        {teile.some((t) => t.id === "belege") ? (
          <section className="kachel kachel-pad sa-abschnitt" id="belege">
            <h2 className="sa-h">
              <Quote className="ic" aria-hidden="true" />
              Belege
            </h2>
            {(f.belege ?? []).map((b) => {
              const nummer = b.vorlage_id ? belegNummer(b) : null;
              const vHref = vorlageHref(b.vorlage_id);
              return (
                <div key={b.nr} className="bstatus-beleg sa-beleg">
                  <blockquote>{b.zitat}</blockquote>
                  <p className="sa-quelle">
                    {nummer && vHref ? (
                      <Link className="vnr" href={vHref} prefetch={false} title="Zur Vorlage im Ratsmonitor">
                        {nummer}
                      </Link>
                    ) : null}
                    <span>{nummer ? quelleOhneNummer(b.quelle, nummer) : b.quelle}</span>
                  </p>
                  {b.hinweis ? <p className="sa-quelle sa-beleg-hinweis">{b.hinweis}</p> : null}
                  {b.pdf_url ? (
                    <p className="sa-beleg-aktion">
                      <PdfSprung pdfUrl={b.pdf_url} zitat={b.zitat} kommune={f.slug} />
                    </p>
                  ) : null}
                </div>
              );
            })}
          </section>
        ) : null}

        {teile.some((t) => t.id === "kontext") ? (
          <section className="kachel kachel-pad sa-abschnitt" id="kontext">
            <h2 className="sa-h">Kontext</h2>
            {(f.kontext ?? []).map((k, i) =>
              k.art === "tabelle" ? (
                <div key={i} className="sa-tab-rahmen">
                  {k.titel ? <p className="sa-tab-titel">{k.titel}</p> : null}
                  <table className="sa-tab">
                    <thead>
                      <tr>
                        {k.spalten.map((s) => (
                          <th key={s} scope="col">
                            {s}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {k.zeilen.map((z, j) => (
                        <tr key={j}>
                          {z.map((zelle, n) => (
                            <td key={n}>{zelle}</td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p key={i} className="sa-text">
                  {k.text}
                </p>
              ),
            )}
          </section>
        ) : null}

        {teile.some((t) => t.id === "offen") ? (
          <section className="kachel kachel-pad sa-abschnitt" id="offen">
            <h2 className="sa-h">
              <ListChecks className="ic" aria-hidden="true" />
              Offen und zu prüfen
            </h2>
            <ul className="sa-offen">
              {(f.offen ?? [])
                .filter((o) => o.text?.trim())
                .map((o, i) => (
                  <li key={i}>{o.text}</li>
                ))}
            </ul>
          </section>
        ) : null}

        {teile.some((t) => t.id === "presse") ? (
          <section className="kachel sa-abschnitt sa-presse" id="presse">
            <div className="kachel-kopf">
              <h2 className="sa-h">
                <MessageCircleQuestion className="ic" aria-hidden="true" />
                Fragen an die Pressestelle
              </h2>
              {fragen.fragen.length > 1 ? (
                <span className="rechts">
                  <KopierKnopf text={fragen.fragen.join("\n\n")} was="alle_fragen" label="Alle kopieren" fertig="Alle kopiert" />
                </span>
              ) : null}
            </div>
            <p className="sa-presse-hilfe">
              {fragen.ausKatalog
                ? `Allgemeine Frage zum Signal „${signalLabel(f.signale[0])}“. Vor dem Senden lesen.`
                : "Vorformuliert aus „Offen und zu prüfen“. Vor dem Senden lesen."}
            </p>
            <ol className="sa-fragen">
              {fragen.fragen.map((q, i) => (
                <li key={i} className="sa-frage">
                  <p>{q}</p>
                  <KopierKnopf text={q} was="frage" label="Kopieren" fertig="Kopiert" />
                </li>
              ))}
            </ol>
          </section>
        ) : null}

        {teile.some((t) => t.id === "akten") ? (
          <section className="kachel kachel-pad sa-abschnitt" id="akten">
            <h2 className="sa-h">
              <History className="ic" aria-hidden="true" />
              Zeitleiste der Akten
            </h2>
            <ol className="sa-akten">
              {[...(f.akten ?? [])]
                .sort((a, b) => (a.datum ?? "9999") < (b.datum ?? "9999") ? -1 : 1)
                .map((a, i) => {
                  const vHref = vorlageHref(a.vorlage_id);
                  const sHref = sitzungHref(a.sitzung_id);
                  const datum = datumDe(a.datum);
                  return (
                    <li key={i} className={`sa-akte${datum ? "" : " is-angekuendigt"}`}>
                      <span className="sa-akte-datum">{datum || "ohne Datum"}</span>
                      <div className="sa-akte-b">
                        <p className="sa-akte-kopf">
                          <span className="sa-rolle">{rolleLabel(a.rolle)}</span>
                          {a.vorlage_id && vHref ? (
                            <Link className="vnr" href={vHref} prefetch={false}>
                              {vorlageNummer(a.vorlage_id)}
                            </Link>
                          ) : null}
                          {sHref ? (
                            <Link className="sa-akte-sitzung" href={sHref} prefetch={false}>
                              Sitzung
                            </Link>
                          ) : null}
                        </p>
                        <p className="sa-akte-titel">{a.titel}</p>
                        {a.pdf_url ? (
                          <p className="sa-akte-fuss">
                            <a
                              className="sa-akte-pdf"
                              href={buildPdfHref(a.pdf_url, "", { newTab: true })}
                              target="_blank"
                              rel="noopener"
                            >
                              <FileText className="ic" aria-hidden="true" />
                              PDF
                            </a>
                          </p>
                        ) : datum ? (
                          <p className="sa-akte-fuss">kein PDF im Bestand</p>
                        ) : null}
                      </div>
                    </li>
                  );
                })}
            </ol>
          </section>
        ) : null}

        {teile.some((t) => t.id === "beteiligte") ? (
          <section className="kachel kachel-pad sa-abschnitt" id="beteiligte">
            <h2 className="sa-h">Beteiligte</h2>
            <dl className="sa-beteiligte">
              {BETEILIGTE_GRUPPEN.map(({ art, label }) => {
                const wer = (f.beteiligte ?? []).filter((b) => (b.art === art) || (art === "institution" && !BETEILIGTE_GRUPPEN.some((g) => g.art === b.art)));
                if (!wer.length) return null;
                return (
                  <div key={art} className="sa-beteiligte-gruppe">
                    <dt>{label}</dt>
                    <dd>
                      {wer.map((b, i) => (
                        <BeteiligterEintrag key={i} b={b} />
                      ))}
                    </dd>
                  </div>
                );
              })}
            </dl>
          </section>
        ) : null}
      </div>
      <NachOben />
    </main>
  );
}

function absaetze(text: string | null | undefined): string[] {
  return (text ?? "")
    .split(/\n\s*\n/)
    .map((t) => t.trim())
    .filter(Boolean);
}

function BeteiligterEintrag({ b }: { b: Beteiligter }) {
  const href = beteiligtenHref(b);
  const Icon = b.art === "person" ? User : b.art === "fraktion" ? Users : Landmark;
  return (
    <span className="sa-beteiligter">
      <span className="sa-beteiligter-zeile">
        {href ? (
          <Link className="person-link" href={href} prefetch={false}>
            <Icon className="ic" aria-hidden="true" />
            {b.name}
          </Link>
        ) : (
          <b className="sa-beteiligter-name">{b.name}</b>
        )}
        {b.rolle_text ? <span className="sa-beteiligter-rolle">{b.rolle_text}</span> : null}
      </span>
      {b.zitat ? <q className="sa-beteiligter-zitat">{b.zitat.replace(/^[„“"]+|[„“"]+$/g, "")}</q> : null}
    </span>
  );
}

function VerlaufAbschnitt({ f }: { f: Fund }) {
  const v = f.verlauf!;
  const g = verlaufGrafik(v);
  const zeilen = verlaufZeilen(v);
  const hatKenntnis = g?.punkte.some((p) => p.kenntnis);
  const legende = [
    g?.stufen ? "Stufen: Der Betrag gilt, bis die nächste Vorlage ihn ändert." : null,
    hatKenntnis ? "Hohler Punkt: nur zur Kenntnis vorgelegt." : null,
    g?.bezug && v.referenz?.label ? `Gestrichelt: ${v.referenz.label}.` : null,
  ]
    .filter(Boolean)
    .join(" ");
  return (
    <section className="kachel kachel-pad sa-abschnitt" id="verlauf">
      <h2 className="sa-h">
        <ChartLine className="ic" aria-hidden="true" />
        Verlauf{v.titel ? `: ${v.titel}` : ""}
      </h2>
      <div className={g ? "sa-verlauf" : "sa-verlauf is-ohne-grafik"}>
        {g ? (
          <figure className="sa-fig">
            <svg className="sa-grafik" viewBox={`0 0 ${g.breite} ${g.hoehe}`} role="img" aria-label={g.beschreibung}>
              {g.raster.map((r) => (
                <g key={r.y}>
                  <line className="sa-g-raster" x1="44" x2="386" y1={r.y} y2={r.y} />
                  <text className="sa-g-achse" x="38" y={r.y + 4} textAnchor="end">
                    {r.label}
                  </text>
                </g>
              ))}
              {g.jahre.map((j) => (
                <text key={j.label} className="sa-g-achse" x={j.x} y="192" textAnchor="middle">
                  {j.label}
                </text>
              ))}
              {g.bezug ? <path className="sa-g-bezug" d={g.bezug.pfad} /> : null}
              {g.bezug?.wertKurz ? (
                <text className="sa-g-bezug-wert" x={g.bezug.x1 + 2} y={g.bezug.ty}>
                  {g.bezug.wertKurz}
                </text>
              ) : null}
              <path className="sa-g-linie" d={g.pfad} />
              {g.punkte.map((p, i) => (
                <g key={i}>
                  <circle className={`sa-g-punkt${p.kenntnis ? " is-kenntnis" : ""}`} cx={p.cx} cy={p.cy} r="4" />
                  <text className="sa-g-wert" x={p.tx} y={p.ty} textAnchor={p.rechts ? "end" : "start"}>
                    {p.wertKurz}
                  </text>
                </g>
              ))}
            </svg>
            {legende ? <figcaption>{legende}</figcaption> : null}
          </figure>
        ) : null}
        <div className="sa-tab-rahmen sa-verlauf-tab">
        <table className="sa-tab">
          <thead>
            <tr>
              <th scope="col">Stand</th>
              <th scope="col" className="sa-num">
                {verlaufWertSpalte(v.einheit)}
              </th>
              <th scope="col" className="sa-num">
                Schritt
              </th>
            </tr>
          </thead>
          <tbody>
            {zeilen.map((z, i) => {
              const href = vorlageHref(z.vorlage_id);
              return (
                <tr key={i}>
                  <td>
                    <b>{z.label}</b>
                    <span>
                      {z.vorlage_id && href ? (
                        <Link className="vnr" href={href} prefetch={false}>
                          {vorlageNummer(z.vorlage_id)}
                        </Link>
                      ) : null}{" "}
                      {z.status === "kenntnis" ? "Kenntnis" : ""} {z.datum}
                    </span>
                  </td>
                  <td className="sa-num">{z.wert}</td>
                  <td className="sa-num sa-schritt">{z.schritt}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
        </div>
      </div>
    </section>
  );
}
