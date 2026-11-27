"use client";

// Die Heute-Ansicht: der Einstieg für die Redaktion. „Was ist seit gestern
// dazugekommen, und was davon geht mich an?"
//
// Umsetzung von mockups/heute-stile/stil-01.html. Sie baut ausschließlich auf
// dem, was es schon gibt — Vorlagen- und Sitzungsindex (serverseitig zum Feed
// verdichtet, s. app/page.tsx), die gespeicherte Kommunen-Auswahl aus
// /api/preferences und die Themen-Abos des vorhandenen Abo-Dienstes. Neu ist
// nur die Zusammenstellung, keine Datenquelle.
//
// Der Gelesen-Zustand liegt bewusst NUR im Browser (lib/besuch.ts): Er ist eine
// Lesehilfe, kein zugesichertes Postfach. Ein serverseitiger Zustand wäre ein
// eigenes Feature mit eigener Datenhaltung.

import { Fragment, type ReactNode, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { besuchsStempel, heuteImBrowser, nochAnstehend, standVeraltet } from "@/lib/heute-stand";
import {
  Bell,
  Calendar,
  Check,
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  MapPin,
  Plus,
  Search,
  Target,
  Users,
  X,
} from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import UebersichtKarte, { useUebersichtWenn } from "@/app/components/gebiet/UebersichtKarte";
// Feed-Eintrag mit derselben Knopfleiste und Kurzzusammenfassung wie die
// Explorer-Karten.
import FeedEintragKarte from "@/app/components/FeedEintragKarte";
import GremiumPopover from "@/app/components/GremiumPopover";
import type { Gremium } from "@/lib/gremien";
import KalenderEintragLink from "@/app/components/KalenderEintragLink";
import { eingabeAusAnstehender } from "@/lib/kalender-eintrag";
import {
  besuchSatzTeile,
  feedAuswahl,
  auswahlWirkt,
  type FeedFokus,
  neuInLetztenTagen,
  neuSeitBesuch,
  nochUngelesen,
  gesehenNachBesuch,
  leseGesehen,
  merkeGesehen,
  standFuerAufruf,
  leseGelesen,
  merkeBesuch,
  merkeGesehenenStand,
  merkeGelesen,
  gebietsHinweisWeg,
  merkeGebietsHinweisWeg,
  gebietsFrageWeg,
  merkeGebietsFrageWeg,
  leseUngelesen,
  merkeUngelesen,
  leseRuhigOffen,
  merkeRuhigOffen,
  ruhigStandardOffen,
  leseMeldungenGelesen,
} from "@/lib/besuch";
import {
  type AnstehendeSitzung,
  type FeedEintrag,
  ausschnitt,
  begruessung,
  eigeneThemenAbos,
  feedZiel,
  gebietsUebersicht,
  stundeInBerlin,
  kartenZustand,
  abosWerdenGeladen,
} from "@/lib/heute";
import {
  type BeobachtetePerson,
  ruhigSeitSatz,
  sortiereBeobachtete,
  teileNachUngelesen,
} from "@/lib/beobachtet";
import { PersonFoto } from "@/app/components/PersonFoto";
import MehrKnopf from "@/app/components/MehrKnopf";
import { initials } from "@/lib/personen";
import type { PersonStamm, StammKarte } from "@/lib/personen-stamm";
import { istImGebietAuswahl, staedteWort } from "@/lib/gebiet";
import { scrollVersatz } from "@/lib/scroll-unter-kopf";
import { GEBIETS_LABEL, STANDARD_GEBIET, type GebietKey } from "@/lib/regionen";
import { gebietsFrageOptionen, zeigeGebietsFrage } from "@/lib/gebiets-frage";
import { heuteKopf, merkeHeuteKopf, merkeHeuteStoryalarm } from "@/lib/heute-kopf";
import { sitzungPfad } from "@/lib/sitzung-detail";
import { zusammenfassungsDoc } from "@/lib/summary-ui";
import { parseBold } from "@/lib/parse-bold";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeGebiet, meldeHeute } from "@/lib/analytics/oberflaeche-meldung";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { PERSON_SUCHEN_HREF } from "@/lib/mandatstraeger-url";
import {
  ABO_SERVICE_URL,
  type Abo,
  abosPfad,
  basisUrl,
  dienstKonfiguriert,
  normalisiereAbos,
  trefferDokumentId,
} from "@/lib/abo";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import { trefferStellen, trefferTitel } from "@/lib/abo-treffer";
import { KI_ETIKETT } from "@/lib/meldungen";
import Seitenspalte from "@/app/components/heute-spalte/Seitenspalte";
import { MONATE_KURZ, kurzDatum, kurzzeile, kurzzeileTeile } from "@/lib/heute-spalte";
import { StoryalarmHeuteKasten } from "@/app/storyalarm/components/StoryalarmHinweis";
import { storyalarmImGebiet, type HinweisFund } from "@/lib/storyalarm";

/** Wie viele Einträge der Feed höchstens zeigt. */
const FEED_SICHTBAR = 40;

/**
 * Wie viele Gesichter der eingeklappte Ruhig-Knopf zeigt.
 *
 * Vier passen neben Titel und Zahl in die 340-px-Spalte; darüber steht die
 * Restzahl ohnehin am rechten Rand.
 */
const VORSCHAU_GESICHTER = 4;

/** „2026-08-12" → { tag: "12", monat: "Aug" } für die Sitzungs-Datumsspalte. */
function datumsSpalte(iso: string): { tag: string; monat: string } {
  const [, monat, tag] = iso.split("-");
  return { tag: tag ?? "", monat: MONATE_KURZ[Number(monat) - 1] ?? "" };
}

/**
 * Ladezeile einer Seitenkarte, so hoch wie ihr Leerzustand.
 *
 * Der Leerzustand liegt unsichtbar im selben Rasterfeld darunter und gibt die
 * Höhe vor. Ohne ihn war die Ladezeile eine Zeile hoch, der Leerzustand vier:
 * beim Wechsel rutschten alle Karten darunter (Layout Shift, gemessen
 * 2026-10-01).
 */
function LadeRaum({ text, leer }: { text: string; leer: ReactNode }) {
  return (
    <div className="leerraum leerraum-stapel" aria-busy="true">
      <div className="platz-halter" aria-hidden="true">
        {leer}
      </div>
      <div>{text}</div>
    </div>
  );
}

const THEMEN_LEER = (
  <>
    <b>Noch kein Thema im Blick.</b>
    Ein Thema beschreibst du in einem Satz; der Ratsmonitor meldet
    sich, wenn dazu etwas Neues erscheint.
  </>
);

const PERSONEN_LEER = (
  <>
    <b>Du beobachtest noch niemanden.</b>
    Öffne ein Dossier und drücke auf „Person beobachten". Danach
    steht hier, sobald ein neues Dokument den Namen nennt.
  </>
);

/**
 * Eine Zeile der Karte „Beobachtete Personen".
 *
 * Der Avatar ist `PersonFoto` und damit dasselbe Bedienelement wie im Dossier:
 * ein Klick zieht das Foto unbeschnitten in Originalgröße auf. Ohne Foto liefert
 * dieselbe Komponente die Initialen-Kachel, die bewusst KEIN Knopf ist — bei
 * 27 % Foto-Abdeckung ist das der Regelfall, nicht die Ausnahme.
 */
function PersonZeile({
  eintrag,
  stamm,
}: {
  eintrag: BeobachtetePerson<Abo>;
  stamm: PersonStamm | undefined;
}) {
  const abo = eintrag.abo;
  const personId = abo.person?.person_id ?? "";
  const name = abo.person?.name || abo.titel;
  // Die Fraktion steht vor der Kommune, weil sie die Person einordnet; fehlt
  // sie (36 % der Mandatsträger), bleibt die Kommune allein stehen — ein
  // Platzhalter wie „ohne Fraktion" behauptete eine Angabe, die die Quelle
  // nicht macht.
  const kommune = stamm?.kommune || (abo.person?.kommunen ?? [])[0] || "";
  const zeile = [stamm?.fraktion, kommune].filter(Boolean).join(" · ");
  return (
    <div className="pz-row">
      <PersonFoto
        groesse={32}
        src={stamm?.foto ?? null}
        name={name}
        fallback={initials(name)}
      />
      <span className="b">
        {personId ? (
          <Link className="n" href={`/person/${personId}`} prefetch={false}>
            {name}
          </Link>
        ) : (
          <span className="n">{name}</span>
        )}
        {zeile && <span className="r">{zeile}</span>}
      </span>
      {eintrag.frisch > 0 &&
        (personId ? (
          // Die Zahl ist der Weg zu dem, was sie zählt: im Dossier steht unter
          // „Seit du beobachtest" jede Meldung einzeln, mit Link aufs Dokument.
          // Ohne diesen Weg war sie eine Sackgasse — die gemeldeten Dokumente
          // standen sonst nirgends in der Oberfläche.
          <Link
            className="cnt"
            href={`/person/${personId}`}
            prefetch={false}
            title={
              eintrag.frisch === 1
                ? "1 neue Meldung ansehen"
                : `${eintrag.frisch} neue Meldungen ansehen`
            }
            onClick={() => {
              addBreadcrumb("action", "heute-personen-meldungen", {
                person: personId,
                anzahl: eintrag.frisch,
              });
              meldeHeute("personen_meldungen");
            }}
          >
            {eintrag.frisch}
          </Link>
        ) : (
          <span className="cnt">{eintrag.frisch}</span>
        ))}
    </div>
  );
}


/**
 * Der serverseitig vorbereitete Ausschnitt EINES Gebiets.
 *
 * Feed und Sitzungen sind je Gebiet gebaut und gekappt (s. app/page.tsx): ein
 * Gebiet ist exklusiv, ein gemeinsamer Topf verschenkte die Plätze der Kappung
 * an die jeweils andere Landkarte.
 */
export type HeuteGebietsDaten = {
  feed: FeedEintrag[];
  sitzungen: AnstehendeSitzung[];
  alleStaedte: string[];
  /**
   * Mitgliedsgemeinden je aufgeschlüsselter Kommune — nur die Kommunen, die
   * welche haben (heute vier Samtgemeinden und fünf Ämter, zusammen unter
   * 3 KB).
   *
   * Warum das vom Server kommt: Heute hält bewusst NICHT den Index, sondern nur
   * den gekappten Feed (s. FEED_ROHMENGE). Die Mitglieder eines nordfriesischen
   * Amtes lassen sich daraus nicht ableiten — und ohne sie läse
   * `gebietsUebersicht` ein Amt, von dem einzelne Gemeinden gewählt sind, als
   * „aus" und ließe es aus „Dein Gebiet" verschwinden.
   */
  mitglieder: Record<string, string[]>;
  /**
   * Hat der Server den Feed an `FEED_ROHMENGE` gekappt? Dann reicht er
   * womöglich nicht über die ganze Woche zurück, und „Neu in den letzten 7
   * Tagen: N" wäre geraten (lib/besuch.neuInLetztenTagen).
   */
  feedGekappt: boolean;
  /**
   * Neue Storyalarm-Funde der letzten 14 Tage aus diesem Gebiet, schlank
   * (lib/storyalarm.heuteFunde); leer, wenn das Gebiet keinen Storyalarm hat.
   */
  storyalarm: HinweisFund[];
};

const LEERES_GEBIET: HeuteGebietsDaten = {
  feed: [],
  sitzungen: [],
  alleStaedte: [],
  mitglieder: {},
  feedGekappt: false,
  storyalarm: [],
};

export default function Heute({
  gebiete,
  erfassteGebiete,
  heuteIso,
  erzeugt,
}: {
  /** Je erfasstem Gebiet ein fertiger Ausschnitt (Schlüssel = `GebietKey`). */
  gebiete: Record<string, HeuteGebietsDaten>;
  /** Welche Gebiete überhaupt Daten liefern — Grundlage der einmaligen Frage. */
  erfassteGebiete: GebietKey[];
  heuteIso: string;
  /** Wann der Server diesen Stand gerechnet hat (ISO) — die Seite ist ISR. */
  erzeugt: string;
}) {
  // Gremium aus der nachgeladenen Beratungsfolge eines Feed-Eintrags, samt
  // Datum der Station (s. GremiumPopover: die Liste zeigt den heutigen Stand).
  const [aktivesGremium, setAktivesGremium] =
    useState<{ g: Gremium; datum?: string | null } | null>(null);
  const {
    session,
    gebiet,
    oeffneGebiet,
    region,
    regionGewaehlt,
    profilGeladen,
    setzeRegion,
  } = useAppChrome();

  // Der Ausschnitt des aktiven Gebiets. Der Rückfall auf das Standard-Gebiet
  // greift nur, wenn ein gespeichertes Gebiet heute keine Daten mehr liefert —
  // besser die Osnabrücker Ansicht als eine leere Seite ohne Erklärung.
  const datenGebiet: GebietKey = gebiete[region] ? region : STANDARD_GEBIET;
  const daten = gebiete[datenGebiet] ?? LEERES_GEBIET;
  const { feed, sitzungen, alleStaedte, mitglieder, feedGekappt } = daten;
  // Der Storyalarm-Kasten nur im eigenen Gebiet, und nur, wenn es dort den
  // Storyalarm gibt: der Rückfall oben auf das Standard-Gebiet gilt für den
  // Feed, nicht für Funde aus einem fremden Gebiet. Vor dem Profil gilt die
  // Vorbelegung (Osnabrück), wie überall auf der Seite.
  const storyalarmFunde = storyalarmImGebiet(region) ? (daten.storyalarm ?? []) : [];

  // Zeitabhängige Anzeigen erst NACH dem Mount setzen: Serverzeit und
  // Browserzeit gehen auseinander, und der Gelesen-Zustand liegt ohnehin nur im
  // Browser. Vor dem Mount rendern Server und Client dasselbe → keine
  // Hydration-Mismatch (dasselbe Muster wie Theme, Filter-URL und Changelog).
  const [letzterBesuch, setLetzterBesuch] = useState<string | null>(null);
  // Bis wohin der vorige Besuch den Feed gesehen hat (lib/besuch.STAND_KEY).
  // Seit „neu = noch nicht gesehen" (2026-09-29) nur noch der Übergang für
  // Gebiete ohne gemerkten Gesehen-Stand, s. lib/besuch.neuSeitBesuch.
  const [gesehenBis, setGesehenBis] = useState<string | null>(null);
  const [gelesen, setGelesen] = useState<ReadonlySet<string>>(new Set());
  // Ausdrücklich zurückgeholte Einträge („das schau ich mir später noch mal
  // an"). Eigene Menge: sie holt einen schon gesehenen Eintrag beim nächsten
  // Besuch zurück auf Heute (lib/besuch.neuSeitBesuch).
  const [ungelesenMarkiert, setUngelesenMarkiert] = useState<ReadonlySet<string>>(
    new Set()
  );
  // Gesehen- und Gelesen-Stand, wie er beim Aufruf war: er entscheidet, was im
  // Feed steht (lib/besuch.neuSeitBesuch). `null` bis zum Mount. Der
  // Gesehen-Stand je Gebiet, weil das Gebiet erst mit dem Profil feststeht.
  const [standBeimAufruf, setStandBeimAufruf] = useState<{
    gesehen: Record<string, ReadonlySet<string> | null>;
    gelesen: ReadonlySet<string>;
    ungelesen: ReadonlySet<string>;
  } | null>(null);
  const [jetzt, setJetzt] = useState<Date | null>(null);
  const [abos, setAbos] = useState<Abo[] | null>(null);
  // Foto, Fraktion und Kommune der beobachteten Personen. Sie stehen im
  // Personen-Index, den diese Seite bewusst NICHT lädt (1.668 Einträge für eine
  // Handvoll Zeilen) — geholt wird nur der eigene Ausschnitt, sobald die Abos da
  // sind (s. app/api/personen-stamm/route.ts).
  const [stamm, setStamm] = useState<StammKarte>({});
  // Vor dem Mount bewusst „weggeklickt": das Band erscheint erst, wenn der
  // localStorage-Stand feststeht — sonst blitzte es bei jedem Aufruf kurz auf.
  const [bandWeg, setBandWeg] = useState(true);
  // Dasselbe für die einmalige Frage nach dem Gebiet (Osnabrück oder
  // Schleswig-Holstein) — eigener Speicherschlüssel, s. lib/besuch.
  const [frageWeg, setFrageWeg] = useState(true);
  // Aufgeklappte Karten der Seitenspalte. Sie starten zugeklappt: die Spalte
  // ist eine Übersicht und soll den Feed nicht nach unten drücken.
  const [themenOffen, setThemenOffen] = useState(false);
  // Eigene Wahl zur Ruhig-Gruppe (`null` = noch keine getroffen, dann
  // entscheidet die Menge, s. lib/besuch.ruhigStandardOffen).
  const [ruhigWahl, setRuhigWahl] = useState<boolean | null>(null);
  // Welche Personen-Meldungen schon angesehen wurden (Dossier-Abschnitt
  // „Seit du beobachtest", s. lib/meldungen).
  const [meldungenGelesen, setMeldungenGelesen] = useState<ReadonlySet<string>>(
    new Set()
  );
  // Sitzungs-Filter: alle anstehenden Termine oder nur die, zu denen schon
  // etwas zu lesen ist. Standard bleibt „alle" — ein Termin ohne Unterlagen
  // ist für die Planung trotzdem die wichtigere Hälfte der Woche.
  const [nurMitUnterlagen, setNurMitUnterlagen] = useState(false);
  // Die im Besuchssatz angeklickte Auswahl (lib/besuch.feedAuswahl): alle
  // neuen Einträge ungekappt, nur die zu den eigenen Themen, oder beim ersten
  // Besuch die der letzten sieben Tage. `null` = die gewohnte Liste.
  const [fokus, setFokus] = useState<FeedFokus | null>(null);

  useEffect(() => {
    const speicher = window.localStorage;
    // ERST lesen, DANN den aktuellen Besuch festhalten — andersherum stünde
    // beim nächsten Rendern der eigene Aufruf als „letzter Besuch" da und es
    // wäre nie etwas neu.
    //
    // Der Stand, an dem „neu" gemessen wird, gilt für den ganzen Besuch
    // (lib/besuch.standFuerAufruf): wer einen Titel öffnet und mit „Zurück"
    // wiederkommt, sieht dieselbe Liste. Die laufenden Häkchen liest der
    // Aufruf dagegen frisch, damit Abgehaktes ausgegraut bleibt.
    const stand = standFuerAufruf(speicher, new Date(), erfassteGebiete);
    setLetzterBesuch(stand.letzterBesuch);
    setGesehenBis(stand.gesehenBis);
    setGelesen(leseGelesen(speicher));
    setUngelesenMarkiert(leseUngelesen(speicher));
    setStandBeimAufruf({
      gesehen: stand.gesehen,
      gelesen: stand.gelesen,
      ungelesen: stand.ungelesen,
    });
    setJetzt(new Date());
    setBandWeg(gebietsHinweisWeg(speicher));
    setFrageWeg(gebietsFrageWeg(speicher));
    setRuhigWahl(leseRuhigOffen(speicher));
    setMeldungenGelesen(leseMeldungenGelesen(speicher));
    merkeBesuch(speicher, new Date().toISOString());
  }, []);

  // Gesehen ist der Stand, den die Seite zeigt, nicht „jetzt"
  // (lib/heute-stand.besuchsStempel). Steht NACH dem Lese-Effekt oben: Effekte
  // laufen in Reihenfolge, erst lesen, dann festhalten. Zieht der Nachzug unten
  // einen frischeren Stand, rückt der Stempel mit.
  useEffect(() => {
    merkeGesehenenStand(window.localStorage, besuchsStempel(erzeugt, new Date()));
  }, [erzeugt]);

  // Die Seite ist ISR: nach einer Pause liefert Vercel zuerst den alten Stand
  // und rendert im Hintergrund neu. Ist er älter als die Frist, holt der
  // Browser ihn nach ein paar Sekunden noch einmal — zweimal, dann gut sein
  // lassen (bei einem hängenden Neu-Render wäre jede weitere Runde vergeblich).
  const router = useRouter();
  useEffect(() => {
    if (!standVeraltet(erzeugt, new Date())) return;
    const zeiten = [4000, 12000].map((ms) =>
      window.setTimeout(() => {
        addBreadcrumb("action", "heute-nachzug", { erzeugt, ms });
        router.refresh();
      }, ms)
    );
    return () => zeiten.forEach((t) => window.clearTimeout(t));
  }, [erzeugt, router]);

  // Die einmalige Frage nach dem GEBIET. Sie hat Vorrang vor dem Hinweis auf
  // die fehlende Kommunen-Auswahl: erst die Landkarte, dann die Kommunen darauf
  // — und zwei Bänder übereinander liest ohnehin niemand.
  const frageStellen = zeigeGebietsFrage({
    angemeldet: Boolean(session),
    regionGewaehlt,
    erfassteGebiete,
    weggeklickt: frageWeg,
    profilGeladen,
  });
  const frageOptionen = gebietsFrageOptionen(erfassteGebiete);
  const [frageHover, setFrageHover] = useState<GebietKey | null>(null);
  // Die Übersichtskarte lädt nur, wenn die Frage überhaupt gestellt wird.
  const uebersicht = useUebersichtWenn(frageStellen);

  // Nur für Angemeldete: ohne Konto gibt es kein speicherbares Gebiet, das Band
  // wäre dann eine Aufforderung ins Leere. Erst nach dem Profil: bis dahin ist
  // `gebiet` die Vorbelegung null, und das Band blitzte bei jedem Aufruf auf.
  const zeigeGebietsBand =
    Boolean(session) &&
    profilGeladen &&
    gebiet === null &&
    !bandWeg &&
    !frageStellen;

  // Was oben steht, für den Platzhalter des nächsten Aufrufs merken
  // (lib/heute-kopf). Erst mit dem Profil: vorher steht es noch nicht fest.
  useEffect(() => {
    if (!profilGeladen) return;
    merkeHeuteKopf(window.localStorage, heuteKopf({ frage: frageStellen, band: zeigeGebietsBand }));
  }, [profilGeladen, frageStellen, zeigeGebietsBand]);

  // Ebenso, ob das Gebiet den Storyalarm-Kasten hat: wer ihn nicht hat, sieht
  // ihn beim nächsten Aufruf auch vor dem Profil nicht (lib/heute-kopf).
  useEffect(() => {
    if (!profilGeladen) return;
    merkeHeuteStoryalarm(window.localStorage, storyalarmImGebiet(region));
  }, [profilGeladen, region]);

  // Themen-Abos des vorhandenen Dienstes. Die Adresse kommt seit dem
  // Login-Zwang aus der Anmeldung (Paket C3), nicht mehr aus dem localStorage.
  // Ohne Anmeldung fragen wir gar nicht erst — es käme eine leere Liste zurück
  // und sähe aus wie „keine Themen".
  useEffect(() => {
    if (!dienstKonfiguriert(ABO_SERVICE_URL)) return;
    const adresse = session?.email ?? "";
    if (!adresse) return;
    const pfad = abosPfad(adresse);
    let abgebrochen = false;
    fetch(`${basisUrl(ABO_SERVICE_URL)}${pfad}`)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`GET ${pfad} ${res.status}`))))
      .then((daten) => {
        if (!abgebrochen) setAbos(normalisiereAbos(daten));
      })
      .catch((err) => {
        // Der Abo-Dienst ist ein eigener Cloud-Run-Prototyp. Ist er gerade
        // nicht da, zeigt die Karte ihren leeren Zustand — die Heute-Ansicht
        // darf daran nicht scheitern.
        //
        // Das `setAbos([])` ist dafür der ganze Trick und darf NICHT wegfallen:
        // `null` heißt „wird noch geladen" (s. lib/heute.kartenZustand). Ohne
        // diese Zeile bliebe die Karte nach einem Fehlschlag für immer im
        // Ladezustand stehen — genau das ist in der Abnahme am 2026-08-20
        // passiert, als lokal `NEXT_PUBLIC_ABO_SERVICE_URL` auf den nicht
        // laufenden Prototyp zeigte. Ein Fehlschlag ist ein ENDzustand, kein
        // Warten.
        if (!abgebrochen) setAbos([]);
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "heute-abos-laden" });
        }
      });
    return () => {
      abgebrochen = true;
    };
  }, [session?.email]);

  // Die beobachteten Personen-Ids stehen erst fest, wenn die Abos da sind.
  // `join` statt der Liste als Abhängigkeit: ein neues Array bei gleichem
  // Inhalt (jeder Render von `sortiereBeobachtete`) löste sonst einen zweiten
  // Abruf aus.
  const stammIds = useMemo(
    () =>
      sortiereBeobachtete(abos ?? [], new Date(0))
        .map((a) => a.person?.person_id ?? "")
        .filter(Boolean)
        .join(","),
    [abos]
  );
  useEffect(() => {
    if (!stammIds) return;
    let abgebrochen = false;
    fetch(`/api/personen-stamm?ids=${encodeURIComponent(stammIds)}`)
      .then((res) => (res.ok ? res.json() : Promise.reject(new Error(`GET /api/personen-stamm ${res.status}`))))
      .then((daten: StammKarte) => {
        if (!abgebrochen) setStamm(daten);
      })
      .catch((err) => {
        // Ohne Stammdaten zeigt die Karte Initialen statt Foto und lässt die
        // Fraktion weg — sie bleibt benutzbar. Deshalb kein sichtbarer Fehler,
        // aber auch kein stilles Schlucken.
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "heute-personen-stamm-laden" });
        }
      });
    return () => {
      abgebrochen = true;
    };
  }, [stammIds]);

  // Das persönliche Gebiet wirkt auf Feed und Sitzungen.
  const meinGebiet = useMemo(
    () => gebietsUebersicht(alleStaedte, gebiet, (top) => mitglieder[top] ?? []),
    [alleStaedte, gebiet, mitglieder]
  );
  // Ein Eintrag bleibt, wenn seine Kommune ODER seine Mitgliedsgemeinde im
  // Gebiet liegt — dieselbe Regel wie im Explorer (lib/gebiet).
  const imGebiet = useCallback(
    (e: { stadtFacet: string; gemeindeFacet: string | null }) =>
      istImGebietAuswahl(e.stadtFacet, e.gemeindeFacet, gebiet),
    [gebiet]
  );
  // Nur, was noch nie auf Heute stand (lib/besuch.neuSeitBesuch), gemessen am
  // Stand BEIM AUFRUF: was man jetzt abhakt, bleibt ausgegraut stehen und
  // fällt erst beim nächsten Besuch weg.
  const gesehenDamals = standBeimAufruf?.gesehen[datenGebiet] ?? null;
  const neuImGebiet = useMemo(
    () =>
      standBeimAufruf
        ? neuSeitBesuch(feed.filter(imGebiet), {
            gesehen: gesehenDamals,
            gesehenBis,
            gelesen: standBeimAufruf.gelesen,
            ungelesen: standBeimAufruf.ungelesen,
          })
        : [],
    [feed, imGebiet, gesehenBis, standBeimAufruf, gesehenDamals]
  );
  // Der Kalendertag des Browsers, sobald er feststeht: ein eingefrorener
  // ISR-Stand führte sonst die Sitzungen von gestern als „anstehend".
  const heute = heuteImBrowser(heuteIso, jetzt);
  const sitzungenImGebiet = useMemo(
    () => nochAnstehend(sitzungen, heute).filter(imGebiet),
    [sitzungen, imGebiet, heute]
  );
  const mitUnterlagen = useMemo(
    () => sitzungenImGebiet.filter((s) => s.hatUnterlagen),
    [sitzungenImGebiet]
  );
  // Alle: der offene Kasten scrollt in sich, und die Zahl im Kopf („51
  // Sitzungen") soll stimmen, statt still bei sechs abzuschneiden.
  const sitzungenSichtbar = nurMitUnterlagen ? mitUnterlagen : sitzungenImGebiet;

  // Ein `GET /abos` liefert BEIDE Sorten (Themen-Abo und beobachtete Person,
  // s. lib/abo.AboTyp). Getrennt gezeigt werden sie erst hier: in einer Liste
  // standen „Krankenhaus Bramsche" und „Gesa Tiedemann" untereinander, als
  // wären sie dasselbe — und die Verwalten-Links führen an zwei verschiedene
  // Orte (/themen-monitoring bzw. /personen). Beide Karten zeigen nur die
  // EIGENEN, laufenden Abos (s. lib/heute.eigeneThemenAbos bzw.
  // lib/beobachtet.sortiereBeobachtete) — das Beispiel-Abo und
  // abbestellte Abos kommen aus dem Dienst mit, gehören aber nicht unter eine
  // Überschrift, die „deine" sagt.
  const themenAbos = useMemo(() => eigeneThemenAbos(abos ?? []), [abos]);
  // Dieselbe Reihenfolge wie auf der Mandatsträger-Startfläche: zuerst, wozu
  // es kürzlich etwas gab (lib/beobachtet.sortiereBeobachtete). Vor dem Mount
  // steht die Uhr des Besuchers noch nicht fest — dann zählt nur das
  // Anlagedatum, und die Bänder bleiben leer.
  const personenAbos = useMemo(
    () => sortiereBeobachtete(abos ?? [], jetzt ?? new Date(0)),
    [abos, jetzt]
  );
  // Neu und ruhig unter eigenen Überschriften — dieselbe Trennung wie die
  // Bänder im Dossier (`NEU_FENSTER_TAGE`), nur als zwei Listen.
  const { neu: personenNeu, ruhig: personenRuhig } = useMemo(
    () => teileNachUngelesen(abos ?? [], letzterBesuch, meldungenGelesen),
    [abos, letzterBesuch, meldungenGelesen]
  );

  // Ladezustand und Leerzustand sind zwei verschiedene Dinge, s.
  // lib/heute.kartenZustand. `abos` ist null, solange GET /abos laeuft.
  // Geladen wird nur mit Anmeldung und konfiguriertem Dienst — dieselbe
  // Bedingung wie im Effekt oben. Sonst bliebe `abos` ewig null. Bis das
  // Profil feststeht, zählt die Karte als ladend (lib/heute.abosWerdenGeladen).
  const abosLaden = abosWerdenGeladen({
    dienstKonfiguriert: dienstKonfiguriert(ABO_SERVICE_URL),
    profilGeladen,
    email: session?.email,
  });
  const themenZustand = kartenZustand(abos, themenAbos, abosLaden);
  const personenZustand = kartenZustand(abos, personenAbos, abosLaden);
  const themenAusschnitt = ausschnitt(themenAbos, themenOffen);
  // Was die Köpfe des Akkordeons und die Anpassen-Leisten zählen (lib/heute-spalte.kurzzeile).
  const themenZahlen = {
    id: "themen" as const,
    zustand: themenZustand,
    anzahl: themenAbos.length,
    zahl: themenAbos.reduce((n, a) => n + (a.rueckblick?.treffer?.length ?? 0), 0),
  };
  const personenZahlen = {
    id: "personen" as const,
    zustand: personenZustand,
    anzahl: personenAbos.length,
    zahl: [...personenNeu, ...personenRuhig].reduce((n, e) => n + e.frisch, 0),
  };
  const sitzungenZahlen = {
    id: "sitzungen" as const,
    zustand: sitzungenImGebiet.length > 0 ? ("gefuellt" as const) : ("leer" as const),
    anzahl: sitzungenImGebiet.length,
    zahl: mitUnterlagen.length,
  };
  const ruhigOffen = ruhigWahl ?? ruhigStandardOffen(personenRuhig.length);
  // Ohne frische Meldung beschriebe ein blankes „Ruhig" plötzlich die ganze
  // Karte. Dann trägt die Überschrift, seit wann es still ist.
  const ruhigTitel = ruhigSeitSatz(personenRuhig);
  const schalteRuhig = useCallback((offen: boolean) => {
    setRuhigWahl(offen);
    merkeRuhigOffen(window.localStorage, offen);
    addBreadcrumb("action", "heute-ruhige-personen", { offen });
  }, []);

  // „Zu deinen Themen": die Dokument-Ids der Treffer, die der Abo-Dienst selbst
  // als passend beurteilt hat. Hier wird sein Urteil NICHT nachgebaut, nur
  // wiedererkannt. Der Abgleich läuft über die Id aus explorer.json/
  // sitzungen.json (`trefferDokumentId`) — ein Titel-Abgleich wäre unscharf,
  // weil zwei Kommunen denselben Betreff führen können („Bebauungsplan Nr. 12").
  const themenIds = useMemo(() => {
    const s = new Set<string>();
    // Dieselbe gefilterte Liste wie die Karte: sonst färbte das Beispiel-Abo
    // jedem Nutzer Feed-Einträge als „dein Thema" ein und zählte im
    // Kopf mit.
    for (const a of themenAbos) {
      for (const t of a.rueckblick?.treffer ?? []) {
        const id = trefferDokumentId(t);
        if (id) s.add(id);
      }
    }
    return s;
  }, [themenAbos]);
  const neuZuThemen = neuImGebiet.filter((e) => themenIds.has(e.quellId));

  // Beim allerersten Besuch gibt es kein „seit dem letzten Mal". Der Satz nennt
  // dann, was die letzten sieben Tage im Gebiet gebracht haben, statt nur ein
  // Versprechen für den nächsten Besuch (lib/besuch.besuchSatzTeile). Gezählt
  // wird am UNGEFILTERTEN Feed des Gebiets, denn nur an ihm lässt sich die
  // Kappung des Servers ablesen; erst danach wirkt die eigene Auswahl.
  const woche = useMemo(() => {
    if (letzterBesuch || !jetzt) return null;
    const w = neuInLetztenTagen(feed, { heuteIso: heute, tage: 7, gekappt: feedGekappt });
    return w ? w.filter(imGebiet) : null;
  }, [letzterBesuch, jetzt, feed, heute, feedGekappt, imGebiet]);

  const { sichtbar: feedSichtbar, gesamt: feedGesamt } = useMemo(
    () => feedAuswahl(neuImGebiet, { fokus, themenIds, woche, max: FEED_SICHTBAR }),
    [neuImGebiet, fokus, themenIds, woche]
  );

  // Angezeigt heißt gesehen: nach dem Aufruf das Angezeigte merken
  // (lib/besuch.gesehenNachBesuch). Erst mit dem Profil, denn vorher gilt noch
  // das Vorbelegungs-Gebiet und damit eine andere Liste. Läuft nach einem
  // Nachzug (router.refresh) erneut; das ist gewollt, der frische Stand wurde
  // ja auch angezeigt. Ebenso nach einem Wechsel der Auswahl: was sie zeigt,
  // kommt dazu, weggenommen wird nie etwas.
  useEffect(() => {
    if (!standBeimAufruf || !profilGeladen) return;
    const speicher = window.localStorage;
    merkeGesehen(
      speicher,
      datenGebiet,
      gesehenNachBesuch({
        vorher: leseGesehen(speicher, datenGebiet),
        stand: {
          gesehenBis,
          gelesen: standBeimAufruf.gelesen,
          ungelesen: standBeimAufruf.ungelesen,
        },
        alle: feed,
        gezeigt: feedSichtbar,
      })
    );
  }, [standBeimAufruf, profilGeladen, datenGebiet, gesehenBis, feed, feedSichtbar]);

  // Was davon sichtbar und JETZT noch ungelesen ist — Grundlage für „Alle als
  // gelesen". Nur das Sichtbare: bei gekappter Liste rücken die übrigen beim
  // nächsten Besuch nach, statt ungesehen als gelesen zu verschwinden.
  const ungelesen = feedSichtbar.filter((e) =>
    nochUngelesen(e.id, gelesen, ungelesenMarkiert)
  );

  function waehleFokus(ziel: FeedFokus | null) {
    setFokus(ziel);
    addBreadcrumb("action", "heute-auswahl", { fokus: ziel ?? "alle" });
    meldeHeute("fokus", ziel);
    // Ziel ist der ANFANG der Auswahl: das Band mit dem Rückweg, ohne Band der
    // Feed. Steht er schon im Bild, bleibt das Fenster ruhig; sonst kommt er
    // direkt unter den klebenden Kopf (lib/scroll-unter-kopf). Erst im
    // nächsten Frame, denn das Band entsteht erst mit dem neuen Zustand.
    window.requestAnimationFrame(() => {
      const anfang =
        document.getElementById("heute-feed-fokus") ??
        document.getElementById("heute-feed");
      if (!anfang) return;
      const strecke = scrollVersatz({
        anfang: anfang.getBoundingClientRect().top,
        kopfUnten: document.querySelector(".app-head")?.getBoundingClientRect().bottom ?? 0,
        fensterHoehe: window.innerHeight,
        abstand: 12,
      });
      if (strecke !== null) window.scrollBy({ top: strecke });
    });
  }

  function markiereGelesen(ids: string[]) {
    const next = new Set(gelesen);
    for (const id of ids) next.add(id);
    setGelesen(next);
    merkeGelesen(window.localStorage, next);
    // Eine frühere „doch ungelesen"-Markierung muss weichen, sonst gewänne sie
    // weiter und das Häkchen bliebe wirkungslos.
    const zurueck = new Set(ungelesenMarkiert);
    let geaendert = false;
    for (const id of ids) if (zurueck.delete(id)) geaendert = true;
    if (geaendert) {
      setUngelesenMarkiert(zurueck);
      merkeUngelesen(window.localStorage, zurueck);
    }
    addBreadcrumb("action", "heute-gelesen", { anzahl: ids.length });
  }

  function markiereUngelesen(id: string) {
    const next = new Set(ungelesenMarkiert);
    next.add(id);
    setUngelesenMarkiert(next);
    merkeUngelesen(window.localStorage, next);
    // Das Gelesen-Häkchen mit wegnehmen — sonst stünden zwei widersprechende
    // Markierungen nebeneinander.
    if (gelesen.has(id)) {
      const ohne = new Set(gelesen);
      ohne.delete(id);
      setGelesen(ohne);
      merkeGelesen(window.localStorage, ohne);
    }
    addBreadcrumb("action", "heute-ungelesen", { id });
  }

  // Vor dem Mount steht die Uhr des Besuchers noch nicht fest (Server und
  // Browser können auseinanderliegen) — bis dahin der neutrale Vormittagsgruß.
  const stunde = jetzt ? stundeInBerlin(jetzt) : 9;

  // Frage und Band gibt es zweimal: echt, sobald das Profil feststeht, und
  // vorher als unsichtbarer Platzhalter gleicher Höhe, den das CSS nur zeigt,
  // wenn er beim letzten Besuch dastand (lib/heute-kopf). Derselbe Baum für
  // beide, damit die Höhe von selbst stimmt.
  const waehleFrageGebiet = (g: GebietKey) => {
    if (!frageOptionen.some((o) => o.key === g)) return;
    setzeRegion(g);
    meldeGebiet("region_frage", g);
    merkeGebietsFrageWeg(window.localStorage);
    setFrageWeg(true);
  };
  const frageBand = (platzhalter: boolean) => (
    <div
      className={`geb-band geb-band-frage${platzhalter ? " platz-halter kopf-platzhalter-frage" : ""}`}
      role={platzhalter ? undefined : "status"}
      aria-hidden={platzhalter || undefined}
    >
      <MapPin className="ic" aria-hidden="true" />
      <span>
        In welchem Gebiet arbeitest du? Der Ratsmonitor zeigt dir dann
        nur dessen Kommunen. Bis dahin siehst du{" "}
        {GEBIETS_LABEL[STANDARD_GEBIET]}.
      </span>
      <button
        type="button"
        className="geb-band-x"
        aria-label="Später entscheiden"
        title="Später entscheiden"
        onClick={() => {
          merkeGebietsFrageWeg(window.localStorage);
          setFrageWeg(true);
        }}
      >
        ×
      </button>
      {/* Die Karte ist ein zweiter Weg neben den Knöpfen, die Knöpfe bleiben
          der Tastatur- und Screenreader-Weg. Ihr Feld hat eine feste Form,
          damit das Band nicht springt, wenn die Kartendatei ankommt. */}
      <div className="gk-band-inhalt">
        <div className="gk-band-karte">
          {uebersicht && !platzhalter && (
            <UebersichtKarte
              karte={uebersicht}
              eigen={null}
              hover={frageHover}
              treffer={[]}
              gross
              onHover={setFrageHover}
              onKlick={waehleFrageGebiet}
            />
          )}
        </div>
        <div className="gk-band-knoepfe">
          {frageOptionen.map((o) => (
            <button
              key={o.key}
              type="button"
              className={`geb-band-link${frageHover === o.key ? " is-hover" : ""}`}
              onPointerEnter={() => setFrageHover(o.key)}
              onPointerLeave={() => setFrageHover(null)}
              onFocus={() => setFrageHover(o.key)}
              onBlur={() => setFrageHover(null)}
              onClick={() => waehleFrageGebiet(o.key)}
            >
              {o.label}
            </button>
          ))}
          <p className="gk-band-hilfe">
            Per Knopf oder auf der Karte. Welche Städte und Gemeinden darin für dich zählen, wählst du danach unter
            Mein Gebiet.
          </p>
        </div>
      </div>
    </div>
  );
  const hinweisBand = (platzhalter: boolean) => (
    <div
      className={`geb-band${platzhalter ? " platz-halter kopf-platzhalter-band" : ""}`}
      role={platzhalter ? undefined : "status"}
      aria-hidden={platzhalter || undefined}
    >
      <MapPin className="ic" aria-hidden="true" />
      <span>
        Noch kein Gebiet gewählt, du siehst gerade alle{" "}
        {alleStaedte.length} {staedteWort(alleStaedte.length)}.
      </span>
      <button
        type="button"
        className="geb-band-link"
        onClick={() => {
          oeffneGebiet("heute-band");
          meldeHeute("gebiet_oeffnen");
        }}
      >
        Gebiet wählen
        <ChevronRight className="ic" aria-hidden="true" />
      </button>
      <button
        type="button"
        className="geb-band-x"
        aria-label="Hinweis ausblenden"
        onClick={() => {
          merkeGebietsHinweisWeg(window.localStorage);
          setBandWeg(true);
        }}
      >
        ×
      </button>
    </div>
  );

  return (
    <div className="wrap">
      <div className="heute-grid">
        <main>
          <div className="heute-kopf">
            <h1 className={PRIVAT}>{begruessung(stunde, session?.name)}</h1>
            {/* Das Gebiet als eine ruhige Zeile statt eines eigenen Balkens.
                Solange ein Band unten danach fragt, bleibt sie weg: zweimal
                dasselbe übereinander war genau das Gedränge, das die
                Rückmeldung vom 2026-09-25 bemängelt hat. Sie führt in
                dasselbe Modal wie das Auge am Kommune-Filter im Explorer. */}
            {profilGeladen && !zeigeGebietsBand && !frageStellen && (
              <p className="gebiet-zeile">
                <MapPin className="ic" aria-hidden="true" />
                <span>
                  Dein Gebiet: <b>{meinGebiet.text}</b>
                </span>
                <button
                  type="button"
                  className="gebiet-zeile-link"
                  onClick={() => {
                    oeffneGebiet("heute");
                    meldeHeute("gebiet_oeffnen");
                  }}
                >
                  ändern
                </button>
              </p>
            )}
            {/* Bis das Profil feststeht, hält ein unsichtbarer Zwilling ihren
                Platz: sonst rückte alles darunter nach unten, sobald sie
                erscheint (Layout Shift, gemessen 2026-10-01). Stand beim
                letzten Besuch Band oder Frage, tauscht das CSS diesen
                Zwilling gegen deren Zwilling (lib/heute-kopf). */}
            {!profilGeladen && (
              <p className="gebiet-zeile platz-halter kopf-platzhalter-zeile" aria-hidden="true">
                <MapPin className="ic" />
                <span>{"\u00a0"}</span>
              </p>
            )}
          </div>

          {/* Die einmalige Frage nach dem Gebiet. Sie erscheint nur, wenn es
              wirklich etwas zu entscheiden gibt (zwei erfasste Gebiete) und
              niemand bisher geantwortet hat. Bis zur Antwort gilt Osnabrück —
              niemand steht deshalb vor einer leeren Seite. */}
          {frageStellen && frageBand(false)}
          {!profilGeladen && frageBand(true)}

          {/* Wer noch nie gewählt hat, sieht alle Kommunen seines Gebiets — das
              ist richtig so, aber es soll nicht unbemerkt bleiben. Ein ruhiges
              Band statt eines Vollbild-Einstiegs: wer nichts wählt, verliert
              nichts. */}
          {zeigeGebietsBand && hinweisBand(false)}
          {!profilGeladen && hinweisBand(true)}

          <StoryalarmHeuteKasten funde={storyalarmFunde} vorProfil={!profilGeladen} />

          <div className="neu-kopf">
            <div>
              <h2>{letzterBesuch ? "Neu seit deinem letzten Besuch" : "Die neuesten Dokumente"}</h2>
              <p className="neu-unter">
                {/* Die Zahlen im Satz sind Knöpfe auf genau die Einträge, die
                    sie zählen (lib/besuch.besuchSatzTeile): sie wurden
                    angeklickt, als sie noch Text waren. */}
                {jetzt
                  ? besuchSatzTeile({
                      letzterBesuchIso: letzterBesuch,
                      jetzt,
                      neu: neuImGebiet.length,
                      zuThemen: neuZuThemen.length,
                      // Bei leerem Gebiet gibt es nichts zu zählen; „kein
                      // Dokument eingegangen" wäre dort eine falsche Aussage
                      // über den Eingang, den Grund nennt der Leerzustand.
                      wocheNeu:
                        woche && meinGebiet.gewaehlt.length > 0 ? woche.length : null,
                      // Beim Wiederbesuch ebenso: bei leerem Gebiet keine Zahl.
                      gebietLeer: meinGebiet.gewaehlt.length === 0,
                      // Knopf nur, wenn der Klick die Liste ändert: bei 3 neuen
                      // und einer Obergrenze von 40 stünde danach dieselbe Liste.
                      klickbar: (ziel) =>
                        auswahlWirkt(neuImGebiet, { themenIds, woche, max: FEED_SICHTBAR }, ziel),
                    }).map((t, i) =>
                      t.ziel ? (
                        <button
                          key={i}
                          type="button"
                          className="neu-satz-knopf"
                          aria-pressed={fokus === t.ziel}
                          aria-controls="heute-feed"
                          onClick={() => waehleFokus(t.ziel ?? null)}
                        >
                          {t.text}
                        </button>
                      ) : (
                        <Fragment key={i}>{t.text}</Fragment>
                      )
                    )
                  : "\u00a0"}
              </p>
            </div>
            <div className="rechts">
              {ungelesen.length > 0 && (
                <button
                  type="button"
                  className="btn btn-ghost"
                  onClick={() => {
                    markiereGelesen(ungelesen.map((e) => e.id));
                    meldeHeute("alle_gelesen");
                  }}
                >
                  <Check className="ic" aria-hidden="true" />
                  Alle als gelesen
                </button>
              )}
              <Link href="/explorer" className="btn btn-ghost">
                Alle im Explorer
                <ChevronRight className="ic" aria-hidden="true" />
              </Link>
            </div>
          </div>

          {/* Drei Wege in das, was der Ratsmonitor kann. Neue Nutzer
              verließen die Seite sonst oft schon hier (PostHog-Auswertung).
              Seit 2026-09-29 bei jedem
              Besuch, nicht nur beim ersten: die Redaktion will sie als
              dauerhaften Anstoß, Suche und Themen zu nutzen. Deshalb ohne
              Mount-Schranke schon im Server-HTML: sie hängen an keinem
              Browser-Zustand, und erst nach dem Mount eingeblendet schoben
              sie den Feed nach unten (Layout Shift). */}
          <nav className="heute-einstiege" aria-label="Einstiege">
            <Link
              href="/explorer"
              className="heute-einstieg"
              onClick={() => addBreadcrumb("action", "heute-einstieg", { ziel: "explorer" })}
            >
              <Search className="ic" aria-hidden="true" />
              <span>
                <b>Unterlagen durchsuchen</b>
                Im Explorer, bis in den Text der PDFs
              </span>
            </Link>
            <Link
              href="/themen-monitoring"
              className="heute-einstieg"
              onClick={() => addBreadcrumb("action", "heute-einstieg", { ziel: "themen" })}
            >
              <Bell className="ic" aria-hidden="true" />
              <span>
                <b>Thema anlegen</b>
                Der Ratsmonitor meldet sich, wenn dazu etwas erscheint
              </span>
            </Link>
            <Link
              href="/personen"
              className="heute-einstieg"
              onClick={() => addBreadcrumb("action", "heute-einstieg", { ziel: "personen" })}
            >
              <Users className="ic" aria-hidden="true" />
              <span>
                <b>Mandatsträger</b>
                Dossiers zu Ratsmitgliedern und ihren Gremien
              </span>
            </Link>
          </nav>

          {/* Eine Auswahl, die etwas ausblendet, sagt das und zeigt den
              Rückweg. „Alle neuen" blendet nichts aus (sie hebt nur die
              Kappung auf) und braucht deshalb keinen. */}
          {(fokus === "themen" || (fokus === "woche" && woche)) && (
            <div className="feed-fokus" id="heute-feed-fokus" role="status">
              <span>
                {fokus === "themen"
                  ? `Nur ${feedGesamt === 1 ? "das Dokument" : `die ${feedGesamt} Dokumente`} zu deinen Themen.`
                  : `Nur ${feedGesamt === 1 ? "das Dokument" : `die ${feedGesamt} Dokumente`} der letzten 7 Tage.`}
              </span>
              <button
                type="button"
                className="feed-fokus-zurueck"
                onClick={() => waehleFokus(null)}
              >
                <X className="ic" aria-hidden="true" />
                {letzterBesuch ? "Alle neuen zeigen" : "Alle zeigen"}
              </button>
            </div>
          )}

          <div className="kachel feed" id="heute-feed">
            {/* Vor dem Mount steht der Gelesen-Stand noch nicht fest; ohne
                diese Schranke stünde kurz der ganze Verlauf da und fiele dann
                auf das Neue zusammen. */}
            {!standBeimAufruf ? (
              <div className="leerraum" aria-busy="true">
                Lädt …
              </div>
            ) : feedSichtbar.length === 0 ? (
              <div className="leerraum">
                {meinGebiet.gewaehlt.length === 0 ? (
                  <>
                    <b>Dein Gebiet ist gerade leer.</b>
                    Wähle oben mindestens eine Kommune aus.
                  </>
                ) : letzterBesuch ? (
                  <>
                    <b>Nichts Neues seit deinem letzten Besuch.</b>
                    Ältere Dokumente findest du im{" "}
                    <Link href="/explorer">Explorer</Link>.
                  </>
                ) : (
                  <>
                    <b>Nichts Neues.</b>
                    In deinem Gebiet ist derzeit kein Dokument erfasst, das hier
                    stehen könnte.
                  </>
                )}
              </div>
            ) : (
              feedSichtbar.map((e) => {
                const neu = nochUngelesen(e.id, gelesen, ungelesenMarkiert);
                // Zurückgenommen wird NUR, was wirklich schon gesehen wurde.
                // Beim allerersten Besuch gibt es keinen Bezugspunkt — dort
                // sähe sonst der komplette Verlauf abgehakt aus, und das ist
                // das Gegenteil dessen, was die Seite sagen soll.
                const zurueckgenommen = Boolean(letzterBesuch) && !neu;
                const meins = themenIds.has(e.quellId);
                // Vorlagen tragen ihre Kurzzusammenfassung, Einladungen und
                // Tagesordnungen die Sitzungsvorschau. Welche Route ein "Neu
                // erstellen" trifft, entscheidet `art` am Dokument — bei einem
                // Sitzungsdokument ist quellId die Sitzungs-Id (s.
                // lib/summary-ui.zusammenfassungsDoc).
                const summaryDoc = zusammenfassungsDoc(e);
                // Der Titel führt in den Ratsmonitor (Vorlagen- bzw.
                // Sitzungsseite), nicht mehr ins rohe PDF — s. lib/heute.feedZiel.
                const ziel = feedZiel(e);
                return (
                  // key = e.id: der Nachzug per router.refresh() behält so den
                  // Zustand der Knopfleiste (offenes PDF, geladene Anlagen).
                  <FeedEintragKarte
                    key={e.id}
                    e={e}
                    neu={neu}
                    zurueckgenommen={zurueckgenommen}
                    meins={meins}
                    zeigePunkt={Boolean(letzterBesuch)}
                    summaryDoc={summaryDoc}
                    ziel={ziel}
                    session={session}
                    onMerk={() => (neu ? markiereGelesen([e.id]) : markiereUngelesen(e.id))}
                    onOpenGremium={(g, datum) => setAktivesGremium({ g, datum })}
                  />
                );
              })
            )}
          </div>
          {/* Nichts still abschneiden: mehr Neues als Platz sagt, dass es
              mehr gibt, und holt den Rest mit einem Klick her (dieselbe
              Auswahl wie die Zahl im Besuchssatz). Beim ersten Besuch nicht,
              da ist die Liste ohnehin nur „die neuesten". */}
          {letzterBesuch && feedGesamt > feedSichtbar.length && (
            <p className="feed-gekappt">
              Hier stehen die neuesten {feedSichtbar.length} von {feedGesamt} neuen
              Dokumenten.{" "}
              <button
                type="button"
                className="neu-satz-knopf"
                onClick={() => waehleFokus("neu")}
              >
                Alle {feedGesamt} zeigen
              </button>
            </p>
          )}
        </main>

        <Seitenspalte
          kaesten={{
            themen: {
              titel: "Deine Themen",
              icon: <Bell className="ic" style={{ color: "var(--signal)" }} aria-hidden="true" />,
              verwalten: "/themen-monitoring",
              kurzzeile: kurzzeile(themenZahlen),
              kopfzeile: kurzzeileTeile(themenZahlen),
              fuss: (
                <Link className="btn btn-sm" href="/themen-monitoring">
                  <Plus className="ic" aria-hidden="true" />
                  Thema hinzufügen
                </Link>
              ),
              inhalt: () => (
                <>
            {themenZustand === "laedt" ? (
              <LadeRaum text="Themen werden geladen …" leer={THEMEN_LEER} />
            ) : themenZustand === "gefuellt" ? (
              themenAusschnitt.sichtbar.map((a) => {
                const treffer = a.rueckblick?.treffer ?? [];
                const juengster = treffer[0];
                const ersteStelle = juengster ? trefferStellen(juengster)[0] : undefined;
                return (
                  <div className="abo-row" key={a.id}>
                    <div className="t">
                      <Target className="ic" style={{ color: "var(--muted)" }} aria-hidden="true" />
                      {a.titel}
                      <span className={`cnt${treffer.length === 0 ? " zero" : ""}`}>
                        {treffer.length}
                      </span>
                    </div>
                    {juengster ? (
                      <p className="doc">
                        {trefferTitel(juengster)}
                        {ersteStelle && (
                          <span className="why">
                            <span className="abo-treffer-etikett">{KI_ETIKETT}:</span>{" "}
                            {ersteStelle.zusammenfassung}
                          </span>
                        )}
                      </p>
                    ) : (
                      <p className="doc doc-leer">Nichts Neues zu diesem Thema.</p>
                    )}
                  </div>
                );
              })
            ) : (
              <div className="leerraum">{THEMEN_LEER}</div>
            )}
            <MehrKnopf
              versteckt={themenAusschnitt.versteckt}
              offen={themenOffen}
              einzahl="weiteres Thema"
              mehrzahl="weitere Themen"
              onClick={() => {
                setThemenOffen(!themenOffen);
                addBreadcrumb("action", "heute-themen-aufklappen", { offen: !themenOffen });
              }}
            />
                </>
              ),
            },
            // Beobachtete Personen — dieselben Abos, aber eine eigene Karte:
            // ein Thema ist eine Suchbeschreibung, eine beobachtete Person ein
            // Mensch mit Dossier. Verwaltet wird beides dort, wo es entsteht;
            // diese Karte ist nur der Blick von der Startseite darauf.
            //
            // Die Zeile trägt Gesicht, Name, Fraktion und Kommune — den ANLASS
            // trägt sie bewusst nicht: „Kreistag, 22.08.: Neubau der
            // Kreisstraße 220" war in einer 340-px-Spalte eine halbe Meldung
            // (zu lang zum Überfliegen, zu kurz zum Verstehen) und kostete je
            // Person eine zweite Zeile. Dass es etwas gab, sagt der Zähler;
            // was es war, steht im Dossier, und dorthin führt der Name.
            personen: {
              titel: "Beobachtete Personen",
              icon: <Eye className="ic" aria-hidden="true" />,
              // Im Leerzustand gibt es nichts zu verwalten; dort stehen
              // „Person beobachten" und „Kasten ausblenden" im Kasten selbst.
              verwalten: personenZustand === "leer" ? null : "/abos?art=personen",
              kurzzeile: kurzzeile(personenZahlen),
              kopfzeile: kurzzeileTeile(personenZahlen),
              fuss:
                personenZustand === "leer" ? undefined : (
                  <Link className="btn btn-sm" href={PERSON_SUCHEN_HREF}>
                    <Plus className="ic" aria-hidden="true" />
                    Person beobachten
                  </Link>
                ),
              inhalt: ({ ausblenden }) =>
                personenZustand === "leer" ? (
                  // Der leere Kasten erkennt sich selbst und bietet beide Wege
                  // gleich stark an: beobachten oder ausblenden. Die Redaktion
                  // entscheidet, ohne gelenkt zu werden.
                  <div className="hs-leer">
                    <p>{PERSONEN_LEER}</p>
                    <div className="hs-leer-knoepfe">
                      <Link className="btn" href={PERSON_SUCHEN_HREF}>
                        <Plus className="ic" aria-hidden="true" />
                        Person beobachten
                      </Link>
                      <button type="button" className="btn" data-leer-aus onClick={ausblenden}>
                        <EyeOff className="ic" aria-hidden="true" />
                        Kasten ausblenden
                      </button>
                    </div>
                  </div>
                ) : (
                  <>
            {personenZustand === "laedt" ? (
              <LadeRaum text="Beobachtete Personen werden geladen …" leer={PERSONEN_LEER} />
            ) : personenZustand === "gefuellt" ? (
              <>
                {personenNeu.length > 0 && (
                  <div className="pz-gruppe pz-gruppe-neu">
                    <Bell className="ic" aria-hidden="true" />
                    Neu seit deinem letzten Besuch
                    <span className="zahl">{personenNeu.length}</span>
                  </div>
                )}
                {personenNeu.map((e) => (
                  <PersonZeile key={e.abo.id} eintrag={e} stamm={stamm[e.abo.person?.person_id ?? ""]} />
                ))}

                {personenRuhig.length > 0 &&
                  (ruhigOffen ? (
                    <button
                      type="button"
                      className="pz-gruppe"
                      aria-expanded="true"
                      onClick={() => schalteRuhig(false)}
                    >
                      {personenNeu.length > 0 ? "Ruhig" : ruhigTitel}
                      <span className="zahl">{personenRuhig.length}</span>
                      <ChevronDown className="chev" aria-hidden="true" />
                    </button>
                  ) : (
                    <button
                      type="button"
                      className="pz-gruppe"
                      aria-expanded="false"
                      onClick={() => schalteRuhig(true)}
                    >
                      {personenNeu.length > 0 ? "Ruhig" : ruhigTitel}
                      {/* Der Knopf trägt die Gesichter der Eingeklappten: eine
                          Zahl allein liest sich wie eine verschlossene Tür.
                          Hier bewusst NICHT `PersonFoto`: das rendert bei
                          vorhandenem Foto selbst einen Knopf, und ein Knopf im
                          Knopf ist ungültiges HTML (React meldet es auch so).
                          Fachlich wäre es ebenso falsch — ein Klick auf ein
                          Gesicht soll hier die Gruppe aufklappen, nicht das Bild
                          aufziehen. */}
                      <span className="vorschau">
                        {personenRuhig.slice(0, VORSCHAU_GESICHTER).map((e) => {
                          const foto = stamm[e.abo.person?.person_id ?? ""]?.foto;
                          const wer = e.abo.person?.name || e.abo.titel;
                          return (
                            <span
                              className="person-avatar person-avatar--26"
                              key={e.abo.id}
                              aria-hidden="true"
                            >
                              {foto ? (
                                // eslint-disable-next-line @next/next/no-img-element
                                <img src={foto} alt="" loading="lazy" decoding="async" />
                              ) : (
                                initials(wer)
                              )}
                            </span>
                          );
                        })}
                      </span>
                      <span className="zahl">{personenRuhig.length}</span>
                      <ChevronDown className="chev" aria-hidden="true" />
                    </button>
                  ))}
                {ruhigOffen &&
                  personenRuhig.map((e) => (
                    <PersonZeile key={e.abo.id} eintrag={e} stamm={stamm[e.abo.person?.person_id ?? ""]} />
                  ))}
              </>
            ) : null}
                  </>
                ),
            },
            sitzungen: {
              titel: "Anstehende Sitzungen",
              icon: <Calendar className="ic" aria-hidden="true" />,
              verwalten: null,
              kurzzeile: kurzzeile(sitzungenZahlen),
              kopfzeile: kurzzeileTeile({
                ...sitzungenZahlen,
                naechste: sitzungenImGebiet[0] ? kurzDatum(sitzungenImGebiet[0].datum) : undefined,
              }),
              // Zwei Blickwinkel auf denselben Kalender: „was steht an" für die
              // Planung, „wozu gibt es schon etwas zu lesen" für die Recherche.
              // Die Zahlen stehen an den Pillen, damit sichtbar ist, was der
              // Filter kostet, bevor man ihn drückt. Steht fest über der Liste.
              oben: (
            <div className="sitz-filter" role="group" aria-label="Sitzungen filtern">
              <button
                type="button"
                className="chip"
                aria-pressed={!nurMitUnterlagen}
                onClick={() => {
                  setNurMitUnterlagen(false);
                  addBreadcrumb("action", "heute-sitzungen-filter", { nur: "alle" });
                }}
              >
                Alle
                <span className="cnt">{sitzungenImGebiet.length}</span>
              </button>
              <button
                type="button"
                className="chip"
                aria-pressed={nurMitUnterlagen}
                onClick={() => {
                  setNurMitUnterlagen(true);
                  addBreadcrumb("action", "heute-sitzungen-filter", { nur: "unterlagen" });
                }}
              >
                Mit Unterlagen
                <span className="cnt">{mitUnterlagen.length}</span>
              </button>
            </div>
              ),
              inhalt: () => (
                <>
            {sitzungenSichtbar.length === 0 ? (
              <div className="leerraum">
                {nurMitUnterlagen && sitzungenImGebiet.length > 0 ? (
                  <>
                    <b>Noch nichts zu lesen.</b>
                    Zu den nächsten Terminen liegt weder Einladung noch
                    Tagesordnung vor. Sie stehen unter „Alle".
                  </>
                ) : (
                  <>
                    <b>Kein Termin angekündigt.</b>
                    Sobald eine Einladung oder Tagesordnung veröffentlicht wird,
                    steht die Sitzung hier.
                  </>
                )}
              </div>
            ) : (
              sitzungenSichtbar.map((s) => {
                const { tag, monat } = datumsSpalte(s.datum);
                const pfad = sitzungPfad(s.id);
                const inhalt = (
                  <>
                    <div className="dat">
                      <div className="d">{tag}</div>
                      <div className="m">{monat}</div>
                    </div>
                    <div className="b">
                      <div className="g">{s.gremium}</div>
                      <div className="k">
                        {/* Die Anfangszeit zuerst: nach ihr plant jemand den
                            Tag. Wo die Quelle keine hergibt, faellt sie
                            weg — geraten wird sie nicht. */}
                        {s.uhrzeit && <>{s.uhrzeit} Uhr · </>}
                        {s.kommune} · {s.unterlagen}
                      </div>
                      {/* Die Vorschau aus der Einladung, dieselbe wie unter
                          „Worum es geht" auf der Sitzungsseite. In der
                          schmalen Spalte auf drei Zeilen gekappt; die
                          Auslassungspunkte zeigen den Schnitt, der ganze Text
                          steht hinter dem Link. */}
                      {s.vorschau && (
                        <p className="v">
                          {parseBold(s.vorschau).map((seg, i) =>
                            seg.bold ? <strong key={i}>{seg.text}</strong> : seg.text
                          )}
                        </p>
                      )}
                    </div>
                  </>
                );
                // Ohne verwertbare Id (Alt-Eintrag) bleibt die Zeile stumm —
                // ein Link, der nirgendwohin führt, wäre schlimmer als keiner.
                // Das Kalender-Symbol steht NEBEN dem Zeilen-Link, nicht darin:
                // ein Link im Link ist kein gültiges HTML.
                return (
                  <div className="sitz-reihe" key={s.id}>
                    {pfad ? (
                      <Link className="sitz" href={pfad}>
                        {inhalt}
                      </Link>
                    ) : (
                      <div className="sitz">{inhalt}</div>
                    )}
                    <KalenderEintragLink
                      eingabe={eingabeAusAnstehender(s)}
                      variant="icon"
                      quelle="heute"
                    />
                  </div>
                );
              })
            )}
                </>
              ),
            },
          }}
        />
      </div>
      {aktivesGremium && (
        <GremiumPopover
          g={aktivesGremium.g}
          datum={aktivesGremium.datum}
          onClose={() => setAktivesGremium(null)}
        />
      )}
    </div>
  );
}
