// Interne Nutzungs-Statistik (/statistik), passwortgeschützt über proxy.ts.
//
// **Die Seite ist seit v2 die REINE Zahlen-Ansicht.** Bis dahin trug sie zwei
// Hälften mit gegensätzlichem Charakter: oben anonyme Aggregate, unten das
// Klartext-Protokoll mit Adressen. Das Protokoll ist auf die Unterseite
// `/statistik/protokoll` umgezogen (SPEC §12.3) — nicht aus Ordnungsliebe,
// sondern weil beide Hälften verschiedene Fragen beantworten und die
// Kennzahlen sonst dauerhaft neben personenbezogenen Einträgen stehen.
//
// **Hier erscheint NIRGENDS ein Pseudonym.** Auch nicht in einer Verteilung
// „je Nutzer": die zeigt anonyme Balken ohne Kennung. Die Trennung ist nicht
// der Disziplin dieser Datei überlassen, sondern von den Rückgabetypen in
// `lib/analytics/kennzahlen.ts` erzwungen (SPEC §4.3, Entscheidung 5). Wer eine
// Kennung sehen will, geht ins Protokoll; wer einen Namen dazu braucht, nimmt
// die CLI `analytics_aufloesung.py` und das Secret.
//
// **Woher die Zahlen kommen.** Aus den nächtlichen Rollup-Artefakten im
// privaten Bucket (`analytics/rollup/…`, `analytics/nutzer/…`). Der HEUTIGE Tag
// hat noch keinen Rollup; für ihn gibt es einen schmalen Live-Nachschlag über
// die Roh-Journale, und dass der eine Vorschau ist, steht sichtbar auf der
// Seite.

import Link from "next/link";
import { portaleZahl } from "@/lib/kommunen-zahl-server";
import { berlinDayRange, dayKeyBerlin } from "@/lib/analytics/day-key";
import {
  ladeTagesAggregate,
  ladeBestandsSnapshots,
  ladeNutzerProfile,
  ARCHIV_BUCKETS,
  type ArchivBucket,
} from "@/lib/analytics/rollup-lesen";
import { ladeJournalTag } from "@/lib/analytics/journal-store";
import { aggregiereHeute, LIVE_DECKEL } from "@/lib/analytics/live-heute";
import { ausgeschlossenePseudonyme } from "@/lib/analytics/ausschluss";
import { sumRange, seriesByDay, beschrifteZaehler } from "@/lib/analytics/stats";
import {
  wau,
  dauReihe,
  aktiveZeit,
  funnel,
  rechercheOutput,
  kommunenAbdeckung,
  wiederkehrRhythmus,
  archivTiefe,
  erstloginKurve,
  mailKlicks,
  aboWachstum,
  juengsterBestand,
  RHYTHMUS_FENSTER,
} from "@/lib/analytics/kennzahlen";
import { seitenLabel, featureLabel } from "@/lib/analytics/registry";
import BarChart, { type BarRow } from "@/app/components/statistik/BarChart";

export const dynamic = "force-dynamic";

const RANGES = [7, 30, 90] as const;
type Range = (typeof RANGES)[number];

function parseRange(raw: string | string[] | undefined): Range {
  const v = Array.isArray(raw) ? raw[0] : raw;
  const n = Number(v);
  return (RANGES as readonly number[]).includes(n) ? (n as Range) : 30;
}

/** Kurzes Tages-Label (TT.MM.) aus einem YYYY-MM-DD-Key. */
function shortDay(dateKey: string): string {
  const [, m, d] = dateKey.split("-");
  return `${d}.${m}.`;
}

const ARCHIV_LABELS: Record<ArchivBucket, string> = {
  u7t: "bis 7 Tage alt",
  u30t: "bis 30 Tage",
  u90t: "bis 90 Tage",
  u365t: "bis 1 Jahr",
  mehr_als_1j: "älter als 1 Jahr",
  unbekannt: "Alter unbekannt",
};

/** Zeitspanne in der Sprache, in der eine Redaktion über Arbeitszeit spricht. */
function dauer(ms: number): string {
  if (ms <= 0) return "0 min";
  const minuten = Math.round(ms / 60000);
  if (minuten < 60) return `${minuten} min`;
  const stunden = Math.floor(minuten / 60);
  const rest = minuten % 60;
  return rest === 0 ? `${stunden} h` : `${stunden} h ${rest} min`;
}

function prozent(anteil: number): string {
  return `${Math.round(anteil * 100)} %`;
}

function zahl(n: number): string {
  return n.toLocaleString("de-DE");
}

export default async function StatistikPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const range = parseRange(sp.range);
  const jetzt = new Date();
  const tage = berlinDayRange(jetzt, range);
  const heute = dayKeyBerlin(jetzt);
  // Die 28-Tage-Fenster des Wiederkehr-Rhythmus ist unabhängig vom gewählten
  // Zeitraum: die Bänder sind darauf geeicht (SPEC §12.1).
  const rhythmusTage = berlinDayRange(jetzt, RHYTHMUS_FENSTER);

  // Eigen-Traffic schon beim LESEN aussortieren, nicht erst beim Zählen: sonst
  // verbrauchten die eigenen Objekte das Deckel-Kontingent und verdrängten
  // echte aus der Vorschau (`journal-store.LESE_BUDGET`).
  const ausgeschlossen = ausgeschlossenePseudonyme();

  // Parallel: voneinander unabhängige Lesewege. Die Portalzahl kommt aus
  // derselben gecachten Quelle wie jede Kommunen-Zahl der App.
  const [aggregate, bestand, profile, journalHeute, portale] = await Promise.all([
    ladeTagesAggregate(tage),
    ladeBestandsSnapshots(tage),
    ladeNutzerProfile(),
    ladeJournalTag(heute, LIVE_DECKEL, ausgeschlossen),
    portaleZahl(),
  ]);

  // Der Ladeweg hat das meiste schon aussortiert; der zweite Riegel hier deckt
  // ab, was ihm entgeht (etwa ein Objekt, das erst nach dem Deckel-Schnitt
  // durchrutscht). Nötig ist beides, weil Suchdienst und Mail-Klick ohne
  // Vercel-Session schreiben und die Adress-Liste der API-Route nie sehen.
  const live = aggregiereHeute(journalHeute, ausgeschlossen);
  const totals = sumRange(aggregate);
  const wochen = wau(aggregate);
  const wauJetzt = wochen.length > 0 ? wochen[wochen.length - 1].nutzer : 0;
  const zeit = aktiveZeit(aggregate);
  const trichter = funnel({
    aggregate,
    profile,
    bestand: juengsterBestand(bestand),
    tage,
  });
  const ertrag = rechercheOutput(aggregate);
  const abdeckung = kommunenAbdeckung(aggregate, portale);
  const tiefe = archivTiefe(aggregate);
  const erstlogins = erstloginKurve(profile);
  const erstloginsImZeitraum = erstloginKurve(profile, tage);
  const klicks = mailKlicks(aggregate);
  const abos = aboWachstum(bestand);
  const abosJetzt = abos.length > 0 ? abos[abos.length - 1] : null;

  const karten: { label: string; display: string }[] = [
    { label: "Aktive Nutzer diese Woche (WAU)", display: zahl(wauJetzt) },
    { label: "Aktive Arbeitszeit im Zeitraum", display: dauer(zeit.gesamtMs) },
    { label: "Median je aktivem Nutzer", display: dauer(zeit.medianMs) },
    { label: "Mittel je aktivem Nutzer", display: dauer(zeit.mittelMs) },
    {
      label:
        abdeckung.gesamt === null
          ? "Portale angesehen"
          : `Portale angesehen (von ${abdeckung.gesamt})`,
      display:
        abdeckung.anteil === null
          ? zahl(abdeckung.anzahl)
          : `${zahl(abdeckung.anzahl)} · ${prozent(abdeckung.anteil)}`,
    },
    {
      label: "Zugriffe auf Dokumente älter als 90 Tage",
      display: `${zahl(tiefe.aelterAls90)} · ${prozent(tiefe.anteilAelterAls90)}`,
    },
    {
      label: "Bisher überhaupt angemeldet",
      display: zahl(erstlogins.length > 0 ? erstlogins[erstlogins.length - 1].kumuliert : 0),
    },
    {
      label: "Aktive Abos (jüngster Bestand)",
      display: zahl(abosJetzt?.aktiveAbos ?? 0),
    },
    { label: "Klicks aus Alert-Mails", display: zahl(klicks.gesamt) },
    { label: "Anmeldungen im Zeitraum", display: zahl(totals.logins) },
  ];

  const dauZeilen: BarRow[] = dauReihe(aggregate).map((p) => ({
    label: shortDay(p.tag),
    value: p.nutzer,
  }));

  const trichterZeilen: BarRow[] = [
    { label: "besucht", value: trichter.besucht },
    { label: "gearbeitet", value: trichter.gearbeitet },
    { label: "abonniert", value: trichter.abonniert },
  ];

  // Anonyme Verteilung: ein Balken je aktivem Nutzer, aufsteigend, OHNE
  // Kennung. Genau so, wie es die SPEC verlangt.
  const zeitZeilen: BarRow[] = zeit.verteilungMs.map((ms, i) => ({
    label: `${i + 1}.`,
    value: Math.round(ms / 60000),
  }));

  const bereichZeilen: BarRow[] = beschrifteZaehler(totals.seiten, seitenLabel).map((z) => ({
    label: z.label,
    value: z.value,
  }));

  const featureZeilen: BarRow[] = beschrifteZaehler(totals.features, featureLabel).map((z) => ({
    label: z.label,
    value: z.value,
  }));

  const ertragZeilen: BarRow[] = [
    { label: "Volltextsuchen", value: ertrag.suchen },
    { label: "PDFs geöffnet", value: ertrag.pdfGeoeffnet },
    { label: "Personenprofile geöffnet", value: ertrag.personenGeoeffnet },
    { label: "Zusammenfassungen neu erstellt", value: ertrag.zusammenfassungenNeu },
    { label: "Feedback gesendet", value: ertrag.feedback },
    { label: "Abos angelegt", value: ertrag.aboAnlagen },
  ];

  const archivZeilen: BarRow[] = ARCHIV_BUCKETS.map((b) => ({
    label: ARCHIV_LABELS[b],
    value: tiefe.buckets[b],
  }));

  const rhythmusZeilen: BarRow[] = wiederkehrRhythmus(profile, rhythmusTage).map((b) => ({
    label: b.label,
    value: b.nutzer,
  }));

  const erstloginZeilen: BarRow[] = erstloginsImZeitraum.map((p) => ({
    label: shortDay(p.tag),
    value: p.kumuliert,
  }));

  const aboZeilen: BarRow[] = abos.map((p) => ({
    label: shortDay(p.tag),
    value: p.aktiveAbos,
  }));

  const klickZeilen: BarRow[] = klicks.jeTag.map((p) => ({
    label: shortDay(p.tag),
    value: p.klicks,
  }));

  const suchZeilen: BarRow[] = seriesByDay(aggregate, (a) => a.suchen).map((p) => ({
    label: shortDay(p.date),
    value: p.value,
  }));

  return (
    <main className="stx-wrap">
      <header className="stx-head">
        <h1>Nutzungs-Statistik</h1>
        <p className="stx-sub">
          Anonyme Kennzahlen aus dem nächtlichen Rollup. Keine IP-Adressen, keine
          Namen, keine Suchbegriffe. Wer eine einzelne Eingabe nachlesen will,
          findet sie im{" "}
          <Link href={`/statistik/protokoll?range=${range}`} prefetch={false}>
            Nutzungs-Protokoll
          </Link>
          .
        </p>
        <nav className="stx-ranges" aria-label="Zeitraum">
          {RANGES.map((r) => (
            <Link
              key={r}
              href={`/statistik?range=${r}`}
              className={`stx-range${r === range ? " is-active" : ""}`}
              prefetch={false}
            >
              {r} Tage
            </Link>
          ))}
        </nav>
      </header>

      <section className="stx-cards">
        {karten.map((k) => (
          <div className="stx-card" key={k.label}>
            <div className="stx-card-n">{k.display}</div>
            <div className="stx-card-l">{k.label}</div>
          </div>
        ))}
      </section>

      <section style={{ marginTop: 28 }}>
        <h2 className="stx-chart-title">Heute</h2>
        <p className="stx-sub">
          Vorschau aus den Roh-Journalen des laufenden Tages. Die Wahrheit ist der
          nächtliche Rollup.
          {live.hinweis ? ` ${live.hinweis}.` : ""}
          {live.ausgeschlossen > 0
            ? ` ${zahl(live.ausgeschlossen)} Objekte Eigen-Traffic sind nicht eingerechnet.`
            : ""}
        </p>
        <div className="stx-cards">
          <div className="stx-card">
            <div className="stx-card-n">{zahl(live.nutzer)}</div>
            <div className="stx-card-l">Aktive Nutzer heute (Vorschau)</div>
          </div>
          <div className="stx-card">
            <div className="stx-card-n">{zahl(live.events)}</div>
            <div className="stx-card-l">Ereignisse heute (Vorschau)</div>
          </div>
          <div className="stx-card">
            <div className="stx-card-n">{dauer(live.zeitMs)}</div>
            <div className="stx-card-l">Aktive Zeit heute (Vorschau)</div>
          </div>
        </div>
      </section>

      <div className="stx-charts">
        <BarChart
          title="Aktive Nutzer pro Tag (DAU)"
          rows={dauZeilen}
          orientation="vertical"
        />
        <BarChart
          title="Vom Besuch zur Arbeit zum Abo"
          rows={trichterZeilen}
          hint={`Gearbeitet heißt: mindestens eine Recherche-Aktion und mindestens zehn Minuten aktive Zeit im Zeitraum. Abonniert zählt nur, wer im Zeitraum auch da war (insgesamt ${zahl(trichter.abonniertGesamt)} Abonnenten).`}
        />
        <BarChart
          title="Aktive Zeit je Nutzer (Minuten)"
          rows={zeitZeilen}
          orientation="vertical"
          hint="Ein Balken je aktivem Nutzer, aufsteigend sortiert. Ohne Kennung."
        />
        <BarChart title="Seitenaufrufe je Bereich" rows={bereichZeilen} />
        <BarChart title="Feature-Nutzung im Zeitraum" rows={featureZeilen} />
        <BarChart title="Recherche-Ertrag" rows={ertragZeilen} />
        <BarChart title="Volltextsuchen pro Tag" rows={suchZeilen} orientation="vertical" />
        <BarChart
          title="Archiv-Tiefe der geöffneten Dokumente"
          rows={archivZeilen}
          hint="Wie alt war das Dokument, das jemand aufgeschlagen hat? Die Kernzahl für das 12-Jahres-Archiv."
        />
        <BarChart
          title={`Wiederkehr-Rhythmus (letzte ${RHYTHMUS_FENSTER} Tage)`}
          rows={rhythmusZeilen}
          hint="Verteilung über alle Nutzer, ohne Kennung. Unabhängig vom gewählten Zeitraum."
        />
        <BarChart
          title="Bisher angemeldet (kumuliert)"
          rows={erstloginZeilen}
          orientation="vertical"
          hint="Wie viele verschiedene Personen sich bis zu diesem Tag je angemeldet haben. Bewusst ohne Nenner."
        />
        <BarChart
          title="Aktive Abos"
          rows={aboZeilen}
          orientation="vertical"
          hint={
            abosJetzt
              ? `Zuletzt ${zahl(abosJetzt.themenAbos)} Themen-Abos und ${zahl(abosJetzt.personenAbos)} Personen-Abos.` +
                (abosJetzt.jeArtVollstaendig
                  ? ` ${zahl(abosJetzt.nutzerMitAbo)} Abonnenten, davon ${zahl(abosJetzt.nutzerMitThemenAbo)} mit Themen- und ${zahl(abosJetzt.nutzerMitPersonenAbo)} mit Personen-Abo.`
                  : "")
              : undefined
          }
          emptyHint="Für diesen Zeitraum liegt kein Bestands-Snapshot vor."
        />
        <BarChart
          title="Klicks aus Alert-Mails pro Tag"
          rows={klickZeilen}
          orientation="vertical"
          hint={
            klicks.versandteMails > 0
              ? `${zahl(klicks.gesamt)} Klicks auf ${zahl(klicks.versandteMails)} versandte Mails, also ${prozent(klicks.rate)}.` +
                (klicks.jeArtVollstaendig
                  ? ` Themen-Abos: ${zahl(klicks.jeArt.thema.klicks)} Klicks auf ${zahl(klicks.jeArt.thema.mails)} Mails (${prozent(klicks.jeArt.thema.rate)}), Personen-Abos: ${zahl(klicks.jeArt.person.klicks)} auf ${zahl(klicks.jeArt.person.mails)} (${prozent(klicks.jeArt.person.rate)}).` +
                    (klicks.jeArt.unbekannt.klicks > 0
                      ? ` ${zahl(klicks.jeArt.unbekannt.klicks)} Klicks stammen aus älteren Mails ohne Abo-Art.`
                      : "")
                  : "") +
                " Untergrenze: Öffnungen werden bewusst nicht gemessen."
              : "Untergrenze: Öffnungen werden bewusst nicht gemessen."
          }
        />
      </div>
    </main>
  );
}
