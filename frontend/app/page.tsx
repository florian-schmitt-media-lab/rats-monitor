import { getExplorerData } from "@/lib/explorer-data";
import { getSitzungenData } from "@/lib/sitzungen-data";
import { getSummaries } from "@/lib/summaries-data";
import { getSitzungsVorschauen } from "@/lib/sitzungs-summaries-data";
import { baueAufschluesselung, stadtFacet } from "@/lib/filter-sort";
import { flattenSitzungsDokumente } from "@/lib/sitzungen";
import { anstehendeSitzungen, baueFeed } from "@/lib/heute";
import { applyRegion, erfassteGebiete, facettenImGebiet } from "@/lib/regionen";
import { getStoryalarmIndex } from "@/lib/storyalarm-data";
import { heuteFunde } from "@/lib/storyalarm";
import Heute, { type HeuteGebietsDaten } from "./heute-client";

export const revalidate = 300;

/**
 * Wie viele Einträge der Feed mitbekommt.
 *
 * Der Vorlagen-Index ist rund 6 MB groß und wächst mit jedem Archiv-Jahr — er
 * darf NICHT in den Browser. Deshalb wird der Feed hier serverseitig gebaut
 * und auf die jüngsten Einträge gekürzt; nur diese schlanken Datensätze gehen
 * über die Leitung. Die Zahl ist bewusst großzügig: Das persönliche Gebiet
 * (ausgeblendete Kommunen) wirkt erst im Browser, ein Gebiet mit 7 von 28
 * Kommunen behält davon also nur einen Bruchteil.
 */
const FEED_ROHMENGE = 400;

// Die Seite liest KEINE Anfrage-Daten (searchParams, cookies, headers) — sonst
// ist sie still dynamisch statt ISR (lib/explorer-link.test.ts hält das fest).
// Geteilte Alt-Links `/?q=…` leitet next.config.ts um. Weil der Stand damit
// älter sein kann als der Aufruf, zieht der Browser Datum, anstehende
// Sitzungen und notfalls den ganzen Stand nach (lib/heute-stand.ts).
export default async function Page() {

  const [vorlagen, sitzungen, summaries, sitzungsVorschauen, storyalarm] = await Promise.all([
    getExplorerData(),
    getSitzungenData(),
    getSummaries(),
    // Die Vorschau aus der Einladung — dasselbe Artefakt, das die Sitzungsseite
    // zeigt. Eigene, schlanke Datei (Sitzungs-Id -> Text); sie geht NICHT durch
    // explorer.json und kostet den Feed deshalb keine Bandbreite an der
    // bekannten Skalierungswand. Sie steht an Einladungen im Feed und an den
    // anstehenden Sitzungen in der Seitenspalte.
    getSitzungsVorschauen(),
    // Der Storyalarm-Index (privater Bucket, ein Eintrag je Fund, klein). An
    // den Browser gehen davon nur die neuen Funde der letzten 14 Tage je
    // Gebiet, schlank (lib/storyalarm.heuteFunde); ein Ladefehler heißt leer.
    getStoryalarmIndex(),
  ]);

  const mitSummaries = vorlagen.map((v) =>
    summaries[v.id] ? { ...v, kurzzusammenfassung: summaries[v.id] } : v
  );
  const sitzungsdokumente = flattenSitzungsDokumente(sitzungen);

  // Alle Kommunen-Facetten — Grundlage für „Dein Gebiet" und die Auswahl.
  // Bewusst aus dem VOLLEN Index abgeleitet, nicht aus dem gekürzten Feed:
  // sonst verschwände eine Kommune ohne frische Dokumente aus der Auswahl.
  const alleStaedte = [
    ...new Set(vorlagen.map((v) => stadtFacet(v)).filter(Boolean)),
  ].sort((a, b) => a.localeCompare(b, "de"));
  // Ob ein Gebiet „erfasst" ist, entscheidet allein der VORLAGEN-Index — nicht
  // zusätzlich `sitzungen.json`. Das hat eine Kante, die man kennen sollte:
  // Liefert die Pipeline für eine neue Region zuerst Sitzungen und erst danach
  // die erste Vorlage, sind diese Sitzungen in dem Fenster dazwischen für
  // niemanden sichtbar. Das ist Absicht und nicht die schlechtere von zwei
  // Möglichkeiten: Sie einem Osnabrücker Redakteur zu zeigen wäre genau der
  // Bruch der Gebietsgrenze, den dieses Feature verhindern soll, und ein
  // Gebiet, das noch keine Vorlage hat, hat auch noch keine Redaktion. Der
  // Vorlagen-Index ist zugleich die EINE Quelle, aus der auch die Auswahl-Seite
  // ihre Kommunen zieht (`lib/kommunen-liste.kommunenAus`) — zwei Quellen für
  // dieselbe Frage liefen unweigerlich auseinander.
  const gebiete = erfassteGebiete(alleStaedte);

  // Wer sich in Mitgliedsgemeinden aufschlüsseln lässt — für die vier
  // Samtgemeinden fest, für die nordfriesischen Ämter aus den Records
  // abgeleitet (s. lib/filter-sort.baueAufschluesselung). Hier auf dem SERVER
  // gerechnet: Heute bekommt nur den gekappten Feed, nie den Index.
  const aufschluesselung = baueAufschluesselung(vorlagen);

  // Der heutige Kalendertag in der Zeitzone der Redaktion (en-CA liefert
  // ISO-Form). Auf dem Server gerechnet, damit die Auswahl der anstehenden
  // Sitzungen nicht von der Uhr des Besuchers abhängt.
  const heuteIso = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: "Europe/Berlin",
  }).format(new Date());

  // Der Feed wird JE GEBIET gebaut und je Gebiet gekappt — nicht einmal über
  // alles und danach im Browser gefiltert.
  //
  // Der Grund ist die Kappung selbst: `FEED_ROHMENGE` schneidet die jüngsten
  // Einträge ab, und ein Gebiet ist exklusiv. Über alle Gebiete zusammen
  // gerechnet fielen einem Redakteur genau die Plätze weg, die die anderen
  // Gebiete belegen, ohne dass es irgendwo sichtbar wäre. Dieselbe Rechnung gilt für die anstehenden
  // Sitzungen. Der Preis ist der doppelte Transport, aber jeder Teil bleibt
  // gekappt; welchen davon der Browser zeigt, entscheidet das Profil.
  const daten: Record<string, HeuteGebietsDaten> = {};
  for (const key of gebiete) {
    const eigeneStaedte = facettenImGebiet(alleStaedte, key);
    const eigeneVorlagen = applyRegion(mitSummaries, key, stadtFacet);
    const eigeneSitzungen = applyRegion(sitzungen, key, stadtFacet);
    const feed = baueFeed({
      vorlagen: eigeneVorlagen,
      sitzungsdokumente: applyRegion(sitzungsdokumente, key, stadtFacet),
      sitzungsVorschauen,
      limit: FEED_ROHMENGE,
    });
    daten[key] = {
      feed,
      // Genau an der Grenze gilt der Feed als gekappt: ob dahinter noch etwas
      // lag, lässt sich nicht sagen, und der Erstbesuch-Satz schweigt dann
      // lieber über seine Wochenzahl, als sie zu raten.
      feedGekappt: feed.length >= FEED_ROHMENGE,
      // Alle bekannten künftigen Termine (gemessen 2026-08-19: 297, davon 25
      // mit Unterlagen) — nicht die nächsten sechs: der Filter „mit
      // Unterlagen" wirkt erst im Browser, und die Zahlen an den Pillen sollen
      // zählen, was es WIRKLICH gibt, statt die Transportgrenze zu
      // wiederholen. Die 400 sind die Notbremse gegen einen entgleisten Index.
      sitzungen: anstehendeSitzungen(eigeneSitzungen, heuteIso, 400, sitzungsVorschauen),
      alleStaedte: eigeneStaedte,
      // Nur die Kommunen MIT Mitgliedern reisen mit; im Landkreis Osnabrück sind das
      // die Samtgemeinden, in einem Amtsgebiet die Ämter.
      mitglieder: Object.fromEntries(
        eigeneStaedte
          .map((top) => [top, aufschluesselung.membersOf(top)] as const)
          .filter(([, m]) => m.length > 0),
      ),
      storyalarm: heuteFunde(storyalarm.funde, key, heuteIso),
    };
  }

  return (
    <Heute
      gebiete={daten}
      erfassteGebiete={gebiete}
      heuteIso={heuteIso}
      erzeugt={new Date().toISOString()}
    />
  );
}
