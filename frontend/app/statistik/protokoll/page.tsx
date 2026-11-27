// Nutzungs-Protokoll (/statistik/protokoll), SPEC §12.3.
//
// **Warum das eine eigene Seite ist.** Die Kennzahlen-Seite und diese hier
// beantworten gegensätzliche Fragen, und beide Antworten haben einen anderen
// Charakter. Oben: „wie stark wird das benutzt" — streng anonyme Aggregate.
// Hier: „wofür genau benutzen die Redakteure das" — die tatsächlichen Eingaben
// aus dem Themen-Monitoring und dem Explorer samt der Ergebnisse, die
// zurückkamen. Ohne diesen zweiten Teil liesse sich die Frage, für die die Beta
// überhaupt läuft, nicht beantworten: eine Vorschau lebte bis zum Protokoll nur
// im RAM eines Requests. Beides auf einer Seite hiess, die Kennzahlen dauerhaft
// neben personenbezogenen Einträgen zu zeigen.
//
// **Hier stehen Pseudonyme, NIE Namen.** Ein Pseudonym trennt „derselbe Mensch"
// von „verschiedene Menschen", ohne zu sagen, wer es ist. Aufgelöst wird
// ausschliesslich lokal per CLI (`analytics_aufloesung.py`) und nur mit dem
// Secret; die Weboberfläche kann es prinzipiell nicht (SPEC §4.3).
//
// **Kein Eingriff in `proxy.ts` nötig:** dessen Prefix-Match auf `/statistik`
// deckt diese Unterseite bereits ab. Wer das ändert, nimmt der Seite ihr
// Passwort-Gate.

import Link from "next/link";
import { berlinDayRange } from "@/lib/analytics/day-key";
import { ladeProtokoll, MAX_EINTRAEGE } from "@/lib/protokoll/store";
import {
  filtereNachPseudonym,
  ohneAusgeschlossene,
  pseudonymeImProtokoll,
} from "@/lib/protokoll/ansicht";
import { ausgeschlossenePseudonyme } from "@/lib/analytics/ausschluss";
import Protokoll from "@/app/components/statistik/Protokoll";

export const dynamic = "force-dynamic";

const RANGES = [7, 30, 90] as const;
type Range = (typeof RANGES)[number];

const MONO = "ui-monospace, SFMono-Regular, Menlo, monospace";

function parseRange(raw: string | string[] | undefined): Range {
  const v = Array.isArray(raw) ? raw[0] : raw;
  const n = Number(v);
  return (RANGES as readonly number[]).includes(n) ? (n as Range) : 30;
}

/** Der Pseudonym-Filter aus der Query. Bewusst eng geprüft: der Wert landet in
 *  einem `href` und in einer Anzeige, und ein Pseudonym ist nichts als Hex. */
function parseNutzer(raw: string | string[] | undefined): string | null {
  const v = Array.isArray(raw) ? raw[0] : raw;
  const wert = (v ?? "").trim().toLowerCase();
  return /^[0-9a-f]{8,64}$/.test(wert) ? wert : null;
}

function href(range: Range, nutzer: string | null): string {
  return nutzer
    ? `/statistik/protokoll?range=${range}&nutzer=${nutzer}`
    : `/statistik/protokoll?range=${range}`;
}

/** „1 Eintrag" statt „1 Einträge" — nach einem Pseudonym-Filter zeigt die Seite
 *  regelmäßig genau einen, und dort fiele der falsche Plural sofort auf. */
function eintragWort(n: number): string {
  return `${n.toLocaleString("de-DE")} ${n === 1 ? "Eintrag" : "Einträge"}`;
}

export default async function ProtokollSeite({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const sp = await searchParams;
  const range = parseRange(sp.range);
  const nutzer = parseNutzer(sp.nutzer);
  const tage = berlinDayRange(new Date(), range);

  // Eigen-Traffic raus, bevor irgendetwas gezählt oder angeboten wird: der
  // Abo-Dienst schreibt aus Python und kennt die Adress-Liste nicht, seine
  // Einträge tragen nur ein Pseudonym. Schon beim LADEN, damit die eigenen
  // Einträge kein Deckel-Kontingent verbrauchen und echte verdrängen.
  const ausgeschlossen = ausgeschlossenePseudonyme();
  const alle = ohneAusgeschlossene(await ladeProtokoll(tage, ausgeschlossen),
    ausgeschlossen);
  // Die Auswahlliste kommt aus dem UNGEFILTERTEN Bestand: sonst bliebe nach dem
  // ersten Klick nur noch der eine Nutzer übrig und man käme nicht mehr weiter.
  const nutzerliste = pseudonymeImProtokoll(alle);
  const eintraege = filtereNachPseudonym(alle, nutzer);

  return (
    <main className="stx-wrap">
      <header className="stx-head">
        <h1>Nutzungs-Protokoll</h1>
        <p className="stx-sub">
          Was eingegeben wurde und was dabei herauskam, chronologisch. Personen
          erscheinen nur als Pseudonym. Zurück zu den{" "}
          <Link href={`/statistik?range=${range}`} prefetch={false}>
            Kennzahlen
          </Link>
          .
        </p>
        <nav className="stx-ranges" aria-label="Zeitraum">
          {RANGES.map((r) => (
            <Link
              key={r}
              href={href(r, nutzer)}
              className={`stx-range${r === range ? " is-active" : ""}`}
              prefetch={false}
            >
              {r} Tage
            </Link>
          ))}
        </nav>
        {nutzerliste.length > 0 && (
          <nav className="stx-ranges" aria-label="Nutzer">
            <Link
              href={href(range, null)}
              className={`stx-range${nutzer === null ? " is-active" : ""}`}
              prefetch={false}
            >
              alle
            </Link>
            {nutzerliste.map((n) => (
              <Link
                key={n.pseudonym}
                href={href(range, n.pseudonym)}
                className={`stx-range${n.pseudonym === nutzer ? " is-active" : ""}`}
                style={{ fontFamily: MONO }}
                title={`${n.pseudonym} · ${eintragWort(n.anzahl)}`}
                prefetch={false}
              >
                {n.kurz}
              </Link>
            ))}
          </nav>
        )}
        <p className="stx-sub">
          {eintragWort(eintraege.length)}
          {nutzer ? (
            <>
              {" "}
              von <span style={{ fontFamily: MONO }}>{nutzer}</span>
            </>
          ) : null}
          . Geladen werden höchstens {MAX_EINTRAEGE.toLocaleString("de-DE")} Einträge
          je Aufruf, die jüngsten zuerst. Der Filter greift auf dieser Menge.
        </p>
      </header>

      <Protokoll eintraege={eintraege} />
    </main>
  );
}
