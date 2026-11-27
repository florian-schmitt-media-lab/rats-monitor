"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import type { Vorlage } from "@/lib/explorer-data";
import type { SummarySegment } from "@/lib/summary-person-links";
import { datumInBerlin, isoDatumInBerlin } from "@/lib/format-date";
// Die Vorlagen-Karte samt ihren Anzeige-Helfern liegt seit der Vorlagen-
// Detailseite (/vorlage/<slug>/<sourceId>) in app/components/ — beide Seiten
// zeigen dieselbe Karte. Gleiches gilt fuer das Gremien-Popover.
import VorlageCard, {
  Caret,
  fmtDate,
  highlight,
} from "@/app/components/VorlageCard";
import GremiumPopover, { FraktionBars } from "@/app/components/GremiumPopover";
import DokumentLeiste, { useDokumentLeiste } from "@/app/components/DokumentLeiste";
import { gremiumPfad } from "@/lib/gremium-detail";
import { cityColor } from "@/lib/city-colors";
// Anmeldezustand + Feedback-Kontext kommen aus der gemeinsamen App-Schale.
import { useAppChrome, type Session } from "@/app/components/AppChrome";
import {
  type Gremium,
  type GremienIndex,
  buildGremiumLookup,
  type GremiumLookup,
  matchGremium,
  fraktionEntries,
  groupMitgliederByFraktion,
  beratungenIncludeGremium,
  countVorlagenPerGremium,
  normalizeGremiumName,
} from "@/lib/gremien";
import {
  type FilterOption,
  keepGremiumFilter,
  stadtFacet,
  memberFacet,
  baueAufschluesselung,
  unterChipUeberschrift,
  memberDisplayIn,
  recordHasOcrDoc,
  recordMatchesText,
  facetCounts,
  searchTier,
} from "@/lib/filter-sort";
import { encodeFilters, parseFilters } from "@/lib/url-state";
import { mitLinkGebiet } from "@/lib/link-gebiet";
import {
  type Sitzung,
  type SitzungsDokFlat,
  DOKTYP_BUCKETS,
  DOKTYP_LABEL,
  auszugZusatz,
  doktypBucket,
  flattenSitzungsDokumente,
  sitzungsDokToHit,
} from "@/lib/sitzungen";
import { TYP_LABELS, type EntityChip } from "@/lib/entities";
import {
  ERGEBNIS_LABEL,
  ERGEBNIS_REIHENFOLGE,
  MEHRHEIT_LABEL,
  MEHRHEIT_REIHENFOLGE,
  ergebnisFacette,
  mehrheitFacette,
  type StatusMap,
} from "@/lib/beschluss-status";
import { sitzungPfad, terminSatz } from "@/lib/sitzung-detail";
import { sitzungenDesGremiums, type GremiumSitzung } from "@/lib/gremium-sitzungen";
import MehrKnopf from "@/app/components/MehrKnopf";
import { buildSitzungenIndex, buildSitzungsLookup } from "@/lib/sitzungs-lookup";
import {
  applyRegion,
  facettenImGebiet,
  gebietFuerFacette,
  type GebietKey,
} from "@/lib/regionen";
import { zaehleKommunen } from "@/lib/kommunen-zahl";
import {
  applyGebiet,
  gebietsKommunen,
  istImGebietAuswahl,
  linkAusserhalbGebiet,
  staedteWort,
  type Gebiet,
} from "@/lib/gebiet";
import { kommunenEingrenzung } from "@/lib/kommunen-eingrenzung";
import KommunenVisibility from "@/app/components/KommunenVisibility";
import DateRangePicker from "@/app/components/DateRangePicker";
import Popover from "@/app/components/Popover";
import FilterAufklapper from "@/app/components/FilterAufklapper";
import SuchListe from "@/app/components/SuchListe";
import KommunenChips from "@/app/components/KommunenChips";
import { GRUPPEN_WERTE, beschlussKurz, gruppenStand, toggleFein, toggleGruppe } from "@/lib/beschluss-gruppen";
import { mitMehr, zeitraumKurz } from "@/lib/filter-leiste";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import {
  ARCHIV_TEILE,
  archivHinweis,
  archivVollstaendig,
  manifestFuerGebiet,
  schnittMonat,
  archivMonate,
  brauchtArchiv,
  mergeNachId,
  type ArchivInfo,
} from "@/lib/explorer-archiv";
import { trackFeature } from "@/lib/analytics/tracker";
import { meldeSuche } from "@/lib/protokoll/melde-suche";
import { erstelleSuchMelder, type SuchMelder } from "@/lib/protokoll/such-melder";
import {
  filterAusRubrik,
  meldeFilter,
  meldeSuchVorschlag,
  type FilterArt,
} from "@/lib/analytics/explorer-meldung";
import { baueNummernIndex, vorlagenZurNummer } from "@/lib/vorlagen-sprung";
import {
  gremienVorschlaege,
  naechsteSitzung,
  type GremiumKandidat,
} from "@/lib/gremien-vorschlag";
import { vorlagePfad } from "@/lib/vorlage-detail";
import { buildPdfHref } from "@/lib/pdf-nav";
import { resultCounts } from "@/lib/result-counts";
import { pdfFilename } from "@/lib/pdf-filename";
import {
  ArrowUp,
  CalendarDays,
  ChevronDown,
  ChevronRight,
  ExternalLink,
  FileText,
  Repeat,
  Search,
  Users,
} from "lucide-react";
import { describeFilters } from "@/lib/feedback-context";
import { RANGE_PRESETS, presetFrom, inDateRange, activePreset, monatGesperrt, monateZurAuswahl } from "@/lib/date-presets";
import { shouldShowBackToTop } from "@/lib/back-to-top";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import Snippet from "@/app/components/Snippet";
import { searchFulltext, warmupSearch } from "@/lib/fulltext-worker";
import {
  bestHitsByVorlage,
  bestHitsBySitzung,
  vorlageKey,
  moreState,
  type Hit,
} from "@/lib/fulltext-search";
// Die Trefferliste als Klappgruppen. Die REGEL (welche Gruppen, welche
// Reihenfolge, wie innerhalb sortiert wird) liegt in lib/treffer-gruppen.ts und
// speist auch die Fundstellen im Personen-Dossier; hier wird nur gerendert.
// Das progressive Nachladen sitzt seither je Gruppe, in TrefferGruppen.
import {
  SortAuswahl,
  TrefferGruppen,
} from "@/app/components/TrefferGruppen";
import {
  ausHit,
  ausSitzungsDok,
  ausVorlage,
  dokumentLabel,
  gruppiere,
  zaehleFamilien,
  type TrefferEintrag,
} from "@/lib/treffer-gruppen";
import { anzeigeArt, artErklaerung, artenAusUrl } from "@/lib/vorlagenart";
import { SORT_DEFAULT, type SortValue } from "@/lib/sortierung";

// Zusammengesetzter Key (slug + normalisierter Gremienname) für die kontextuelle
// Gremien-Trefferzahl — identisch aufgebaut in Zählung (facetCounts) und
// Options-Lookup, damit beide Seiten dieselbe Zelle treffen.
const gremKey = (slug: string, name: string) =>
  `${slug}\u0000${normalizeGremiumName(name)}`;

const MONTHS_DE = ["Jan","Feb","Mär","Apr","Mai","Jun","Jul","Aug","Sep","Okt","Nov","Dez"];
// Seitengroesse der Volltextsuche: so viele Doc-Treffer holt der Service pro
// Schritt; "Mehr laden" erhoeht das Limit um diesen Betrag (server-seitiger
// Default = search_query.DEFAULT_LIMIT = 50).
const FT_PAGE = 50;
// Anzeige-Obergrenze der Volltext-Treffer. MUSS unter dem harten Server-Cap
// (search_query.MAX_LIMIT = 500) bleiben, damit der +1-Lookahead (limit+1) nie
// vom Cap verschluckt wird und "truncated" bis hierher zuverlaessig bleibt. Ist
// die Grenze erreicht und es gibt noch mehr, zeigen wir statt "Mehr laden" einen
// "Suche verfeinern"-Hinweis (kein toter Button).
const FT_MAX = 450;


function fmtMonth(m: string): string {
  const [y, mo] = m.split("-");
  return `${MONTHS_DE[+mo - 1]} ${y}`;
}
/**
 * Was in einer Karte der Trefferliste steckt.
 *
 * Die Gruppierungsregel (lib/treffer-gruppen) reicht diese Nutzlast
 * unangetastet durch — sie kennt weder `Vorlage` noch `Hit`. Deshalb kann der
 * Explorer hier zwei ganz verschiedene Kartentypen mischen, waehrend das
 * Personen-Dossier dieselbe Regel mit nur einem benutzt.
 */
type ExplorerNutzlast =
  | { typ: "vorlage"; v: Vorlage }
  | { typ: "sitzung"; hit: Hit };

// `Sort` hiess frueher hier noch einmal dasselbe wie `SortValue` in
// lib/url-state — beide Fassungen liegen jetzt als eine Registry in
// lib/sortierung.ts (Werte, Labels, Vergleicher).

// Feature-Flag: der OCR-Filter ("Nur per OCR durchsuchbar gemachte Dokumente")
// ist vorübergehend ausgeblendet. Der Filter-State + die Predicate-Logik bleiben
// erhalten; auf true stellen, um die Checkbox wieder einzublenden.
const SHOW_OCR_FILTER = false;

// Eine Sitzungs-/Protokoll-Karte: ein EIGENER Treffer-Typ (kein Vorlagen-
// Elternteil). Ein Protokoll/eine Beschlussuebersicht gehoert zur ganzen Sitzung,
// nicht zu einer einzelnen Vorlage — darum als eigene Karte (Gremium + Datum +
// Doktyp-Badge + PDF-Snippet + PDF-Link), gruppiert pro Sitzung (bester Treffer).
function SitzungCard({
  hit,
  q,
  col,
  stadtLabel,
}: {
  hit: Hit;
  q: string;
  col: string;
  stadtLabel: string;
}) {
  // Dieselbe Knopfleiste wie die Vorlagen-Karte (DokumentLeiste): bei offenem
  // PDF klebt nur sie, mit Kompaktzeile. Das PDF oeffnet hier weiter die
  // Fundstelle im Kopf, deshalb bekommt die Leiste kein eigenes PDF.
  const leiste = useDokumentLeiste({
    id: hit.sitzung_id || hit.pdf_view_url || "",
    slug: hit.slug || "",
  });
  const { openSrc, toggleInline } = leiste;
  const pdf = hit.pdf_view_url;
  const sitzungLink = hit.sitzung_id ? sitzungPfad(hit.sitzung_id) : null;
  // Badge: kanonisches Bucket-Label. Im "sonstige"-Bucket ist das RIS-Label
  // (z.B. "Anlage") informativer als das generische "Sonstige". Dieselbe Regel
  // traegt die Fundstellen-Karte im Personen-Dossier und den Heute-Feed.
  const doktyp = dokumentLabel({ familie: "sitzung", doktyp: hit.rolle, label: hit.label });
  const href = pdf ? buildPdfHref(pdf, q, { newTab: true }) : null;
  return (
    <div className={`card${leiste.klassen}`}>
      <div className="card-head" ref={leiste.kopfRef}>
        <div className="meta">
          <span className="city" style={{ color: col }}>{stadtLabel}</span>
          <span className="art art-vorlage">{doktyp}</span>
          {hit.sitzungsdatum && <span className="date">{fmtDate(hit.sitzungsdatum)}</span>}
        </div>
        {/* Der Titel führt auf die Sitzungsseite (Tagesordnung, Gremium, alle
            Unterlagen beisammen), nicht ins eine PDF dieser Karte — dieselbe
            Regel wie beim Vorlagentitel. Ohne verwertbare Id (Alt-Eintrag)
            bleibt er stumm; der Weg ins PDF steht darunter unverändert.
            prefetch={false} aus demselben Grund wie in VorlageCard. */}
        <h3>
          {sitzungLink ? (
            <Link className="card-titel-link" href={sitzungLink} prefetch={false}>
              {hit.gremium || "Sitzung"}
            </Link>
          ) : (
            hit.gremium || "Sitzung"
          )}
        </h3>
        <div className="ft-snippet">
          {/* Suchmodus: der Snippet IST die Fundstelle im (einen) Sitzungs-PDF,
              der Inline-Toggle springt dank &q= direkt dorthin. Browse-Modus
              (Doktyp-Pille ohne Suchbegriff): kein Snippet -> der Toggle oeffnet
              das PDF schlicht von Seite 1. Es gibt nur dieses eine PDF (der
              Doktyp steht schon als Badge oben), daher kein separater
              „(PDF)"-Button in der Links-Zeile — beides wäre derselbe Toggle. */}
          {hit.snip ? (
            <p className="ft-text">…<Snippet text={hit.snip} />…</p>
          ) : (
            // Browse-Modus: bei einem Protokollauszug steht hier der TOP. Ohne
            // ihn sind fuenf Auszuege derselben Sitzung fuenf identische Karten.
            auszugZusatz(hit.rolle, hit.label) && (
              <p className="ft-text">{auszugZusatz(hit.rolle, hit.label)}</p>
            )
          )}
          {pdf && (
            <span className="ft-jump-row">
              <button
                type="button"
                className="ft-jump"
                aria-expanded={openSrc === pdf}
                onClick={() => toggleInline(pdf)}
              >
                <Caret open={openSrc === pdf} />{" "}
                {hit.snip ? "zur Fundstelle im PDF" : "PDF öffnen"}
              </button>
              {href && (
                <a
                  className="ft-jump"
                  href={href}
                  target="_blank"
                  rel="noopener"
                  title="Öffnet die große PDF-Ansicht mit Suche und Download in einem neuen Tab"
                >
                  PDF in neuem Tab öffnen <ExternalLink className="ic" aria-hidden="true" />
                </a>
              )}
            </span>
          )}
        </div>
      </div>
      <DokumentLeiste
        leiste={leiste}
        pdfUrl={null}
        pdfLabel={`${doktyp} (PDF)`}
        q={q}
        titel={hit.gremium || "Sitzung"}
        detailUrl={hit.detail_url}
        extraLabel={null}
        extraInhalt={null}
        // Zur Sitzungsseite: dort stehen Tagesordnung, Gremium und alle
        // Unterlagen der Sitzung beisammen — die Karte zeigt nur EIN
        // Dokument. Ohne verwertbare Id (Alt-Eintrag) kein Link.
        zusatzLinks={
          sitzungLink && (
            <Link className="lnk" href={sitzungLink}>
              Zur Sitzung <ChevronRight className="ic" aria-hidden="true" />
            </Link>
          )
        }
        // Sitzungs-Schema: bewusst OHNE betreff/vorlagennummer — pdfFilename
        // schaltet darueber ins Vorlagen-Schema (s. lib/pdf-doc-meta.ts).
        downloadFilename={(src) =>
          pdfFilename({
            stadt: stadtLabel,
            gremium: hit.gremium,
            sitzungsdatum: hit.sitzungsdatum,
            rolle: hit.rolle,
            label: hit.label,
            fallback: src,
          })
        }
      />
    </div>
  );
}

// Option 2: kompakter Steckbrief des aktuell gefilterten Gremiums (ueber der
// Trefferliste). Klick auf den Titel oeffnet das volle Profil-Popover.
function GremiumSteckbrief({
  g,
  matches,
  sitzungen,
  zeitraumGesetzt,
  abMonat,
  onOpen,
}: {
  g: Gremium;
  matches: number;
  sitzungen: GremiumSitzung[];
  zeitraumGesetzt: boolean;
  abMonat: string | null;
  onOpen: () => void;
}) {
  const count = g.mitglieder.length;
  return (
    <div className="steckbrief">
      <div className="steckbrief-main">
        <div className="steckbrief-top">
          {g.art && <span className="popover-art">{g.art}</span>}
          <button type="button" className="steckbrief-title" onClick={onOpen}>
            {g.name}
          </button>
          <button
            type="button"
            className="steckbrief-details"
            onClick={onOpen}
            aria-label={`Details zu ${g.name} anzeigen`}
          >
            Details ansehen
          </button>
          {/* Der Weg auf die eigene Seite des Gremiums — ohne Stichtag: der
              Steckbrief haengt am FILTER, dort gibt es keinen Zeitpunkt,
              gegen den sich etwas pruefen liesse (dieselbe Begruendung wie
              dafuer, dass er dem Popover kein Datum mitgibt). */}
          {gremiumPfad(g.id) && (
            <Link className="steckbrief-details" href={gremiumPfad(g.id)!} prefetch={false}>
              Gremienprofil
            </Link>
          )}
        </div>
        <div className="steckbrief-sub">
          {count} {count === 1 ? "Mitglied" : "Mitglieder"}
          {g.vorsitz && (
            <>
              {" · Vorsitz: "}
              <b>{g.vorsitz}</b>
            </>
          )}
          {" · "}
          <b>{matches}</b> {matches === 1 ? "Vorlage" : "Vorlagen"} in dieser Beratungsfolge
        </div>
      </div>
      <FraktionBars g={g} />
      <SitzungsHistorie key={g.id} g={g} sitzungen={sitzungen} zeitraumGesetzt={zeitraumGesetzt} abMonat={abMonat} />
    </div>
  );
}

// Wie viele Sitzungen die Historie zeigt, bevor sie aufklappt. Bei „Alle" hat
// ein Rat schnell hundert Termine; die neuesten zählen zuerst.
const SITZUNGEN_DECKEL = 8;

// Wann hat das gefilterte Gremium im Zeitraum getagt? Direkter Sprung zur
// Sitzungsseite (Tagesordnung, Unterlagen), statt über Sitzungsdokumente →
// Einladung → aufklappen → „Zur Sitzung" (Redaktionsbitte). Zuordnung und
// Zeitraum in lib/gremium-sitzungen.
function SitzungsHistorie({
  g,
  sitzungen,
  zeitraumGesetzt,
  abMonat,
}: {
  g: Gremium;
  sitzungen: GremiumSitzung[];
  zeitraumGesetzt: boolean;
  /**
   * Reicht der Zeitraum vor das Aktuell-Fenster und ist das Archiv nicht da
   * (noch nicht geladen, lädt, gescheitert), liegen die älteren Sitzungen
   * nicht im Client (lib/explorer-archiv). Dann sagt die Überschrift, ab wann
   * gezählt ist, statt Vollständigkeit zu behaupten.
   */
  abMonat: string | null;
}) {
  const [offen, setOffen] = useState(false);
  const sichtbar = offen ? sitzungen : sitzungen.slice(0, SITZUNGEN_DECKEL);
  // Nur im Amtsportal tragen die Einträge verschiedene Gemeinden; dann muss
  // jede Zeile sagen, welche Gemeindevertretung getagt hat.
  const mehrereKommunen = new Set(sitzungen.map((s) => s.kommune)).size > 1;
  const titel = abMonat
    ? `Sitzungen seit ${fmtMonth(abMonat)}`
    : zeitraumGesetzt
      ? "Sitzungen im gewählten Zeitraum"
      : "Erfasste Sitzungen";
  return (
    <div className="steckbrief-sitzungen">
      <div className="steckbrief-sitzungen-kopf">
        {titel} <b>{sitzungen.length}</b>
      </div>
      {sitzungen.length === 0 ? (
        <p className="steckbrief-sitzungen-leer">
          {abMonat
            ? `Keine Sitzung seit ${fmtMonth(abMonat)} erfasst. Ältere liegen im Archiv.`
            : zeitraumGesetzt
              ? "Keine Sitzung im gewählten Zeitraum erfasst."
              : "Keine Sitzung erfasst."}
        </p>
      ) : (
        <ul className="steckbrief-sitzungen-liste">
          {sichtbar.map((s) => (
            <li key={s.id}>
              <Link
                className="steckbrief-sitzung"
                href={s.pfad}
                prefetch={false}
                onClick={() => {
                  const zeit = s.anstehend ? "anstehend" : "vergangen";
                  const slug = s.id.split(":")[0];
                  addBreadcrumb("action", "gremium-sitzung-oeffnen", { gremium: g.id, sitzung: s.id });
                  trackFeature("gremium_sitzung_geoeffnet", { kommune: slug, zeit });
                }}
              >
                <span>{terminSatz(s.datum, s.uhrzeit)}</span>
                {mehrereKommunen && s.kommune && (
                  <span className="steckbrief-sitzung-zusatz">{s.kommune}</span>
                )}
                {s.anstehend && <span className="steckbrief-sitzung-anstehend">anstehend</span>}
              </Link>
            </li>
          ))}
        </ul>
      )}
      <MehrKnopf
        versteckt={sitzungen.length - SITZUNGEN_DECKEL}
        offen={offen}
        einzahl="weitere Sitzung"
        mehrzahl="weitere Sitzungen"
        onClick={() => setOffen((o) => !o)}
      />
    </div>
  );
}

// "Nach oben"-Button für die mobile Ansicht: Die Trefferliste kann sehr lang
// werden (mehrere hundert Karten untereinander). Der Button wird erst nach etwas Scrollen
// sichtbar (Prädikat in lib/back-to-top) und ist rein per CSS auf schmale Screens
// begrenzt (@media). Das Fenster selbst scrollt (kein innerer Container).
function BackToTop() {
  const [visible, setVisible] = useState(false);
  useEffect(() => {
    const onScroll = () => setVisible(shouldShowBackToTop(window.scrollY));
    onScroll(); // Initialzustand (z.B. per Anker/Reload mitten in der Liste).
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  const toTop = () => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduce ? "auto" : "smooth" });
  };

  return (
    <button
      type="button"
      className={`backtotop${visible ? " is-visible" : ""}`}
      aria-label="Nach oben springen"
      aria-hidden={!visible}
      tabIndex={visible ? 0 : -1}
      onClick={toTop}
    >
      <ArrowUp className="ic" aria-hidden="true" />
    </button>
  );
}

// Suchvorschläge über der Trefferliste: „Vorlage öffnen", wenn die Eingabe
// eine Vorlagennummer ist, sonst „Gremium öffnen" samt nächster Sitzung, wenn
// sie ein Gremium nennt. Die Trefferliste darunter bleibt unverändert; das hier
// erspart nur den Umweg. Wer hier etwas sieht, soll sehen, dass es ein
// Vorschlag ist (lib/gremien-vorschlag.ts ist eine Heuristik).
type GremiumVorschlagZeile = GremiumKandidat & { naechste: GremiumSitzung | null };

function SuchVorschlaege({
  vorlagen,
  gremien,
  weitere,
  onKlick,
}: {
  vorlagen: Vorlage[];
  gremien: GremiumVorschlagZeile[];
  weitere: number;
  onKlick: (ziel: "vorlage" | "gremium" | "sitzung", kommune: string) => void;
}) {
  const vorlagenLinks = vorlagen
    .map((v) => ({ v, pfad: vorlagePfad(v.id) }))
    .filter((x): x is { v: Vorlage; pfad: string } => !!x.pfad);
  const gremienLinks = gremien
    .map((g) => ({ g, pfad: gremiumPfad(g.gremium.id) }))
    .filter((x): x is { g: GremiumVorschlagZeile; pfad: string } => !!x.pfad);
  if (!vorlagenLinks.length && !gremienLinks.length) return null;
  return (
    <section className="such-vorschlag" aria-label="Suchvorschläge">
      {vorlagenLinks.map(({ v, pfad }) => (
        <div className="such-vorschlag-zeile" key={v.id}>
          <Link
            href={pfad}
            prefetch={false}
            className="btn btn-primary btn-sm"
            onClick={() => onKlick("vorlage", v.slug)}
          >
            <FileText className="ic" aria-hidden="true" />
            Vorlage öffnen
          </Link>
          <span className="such-vorschlag-text">
            <b>{v.vorlagennummer}</b>
            {" · "}
            {stadtFacet(v)}
            {v.betreff && <span className="such-vorschlag-titel">: {v.betreff}</span>}
          </span>
        </div>
      ))}
      {gremienLinks.length > 0 && (
        <>
          <p className="such-vorschlag-kopf">
            {gremienLinks.length === 1 ? "Passendes Gremium" : "Passende Gremien"}
          </p>
          {gremienLinks.map(({ g, pfad }) => (
            <div className="such-vorschlag-zeile" key={g.gremium.id}>
              <Link
                href={pfad}
                prefetch={false}
                className="btn btn-sm"
                onClick={() => onKlick("gremium", g.slug)}
              >
                <Users className="ic" aria-hidden="true" />
                Gremium öffnen
              </Link>
              <span className="such-vorschlag-text">
                <b>{g.gremium.name}</b> · {g.kommune}
              </span>
              {g.naechste && (
                <Link
                  href={g.naechste.pfad}
                  prefetch={false}
                  className="such-vorschlag-sitzung"
                  onClick={() => onKlick("sitzung", g.slug)}
                >
                  <CalendarDays className="ic" aria-hidden="true" />
                  Nächste Sitzung: {terminSatz(g.naechste.datum, g.naechste.uhrzeit)}
                </Link>
              )}
            </div>
          ))}
          {weitere > 0 && (
            <p className="such-vorschlag-mehr">
              {weitere === 1 ? "Ein weiteres Gremium passt" : `${weitere} weitere Gremien passen`}.
              {" "}Nenne die Kommune im Suchbegriff oder grenze die Kommunen ein.
            </p>
          )}
        </>
      )}
    </section>
  );
}

export default function Explorer({
  data: alleGebieteDaten,
  sitzungen: alleGebieteSitzungen,
  gremien,
  ocrUrls,
  entityChips,
  summarySegments,
  stand: standVomServer,
  beschlussStatus,
  beschlussArten,
  heuteISO: heuteVomServer,
  revalidateSeconds,
  schnitt,
  archivInfo,
  datenGebiet,
  gast,
}: {
  // Das Gebiet, dessen Bestand `data`/`sitzungen` tragen (explorer-laden.tsx
  // laedt nur dieses). Es IST die Gebietsgrenze dieser Ansicht, s. unten.
  datenGebiet: GebietKey;
  // Zeigt ein fremdes Gebiet, weil ein geteilter Link dorthin fuehrt
  // (lib/link-gebiet). Dann gilt die eigene Kommunen-Auswahl nicht.
  gast: boolean;
  data: Vorlage[];
  // Sitzungs-Index (data/sitzungen.json): ein Eintrag pro Sitzung samt ihrer
  // Dokumente (Protokoll/Beschlussuebersicht/...). Speist die Filtergruppe
  // "Sitzungsdokumente" + den Browse-Modus der Sitzungs-Sektion. Leer, wenn
  // die Datei fehlt -> Filtergruppe wird nicht gerendert.
  sitzungen: Sitzung[];
  gremien: GremienIndex;
  // Vollstaendige oeffentliche GCS-URLs der per OCR durchsuchbar gemachten
  // Dokumente (data/ocr-docs.json). Leer, wenn die Datei fehlt.
  ocrUrls: string[];
  // Themen-Chips je Vorlage-Id (max 3, server-seitig aus entities-bydoc.json
  // abgeleitet, s. buildEntityChipsMap). Leer, wenn das Register fehlt.
  //
  // Seit der ISR-Umstellung werden sie IMMER berechnet und mitgeliefert, auch
  // fuer Nicht-Beta-Nutzer: eine vorgerenderte Seite kennt den Betrachter nicht.
  // Ob sie ANGEZEIGT werden, entscheidet jetzt `themenUi` aus der App-Schale
  // (s. unten am Kartenaufruf). Gemessener Preis: ~66 KB auf 8 MB Payload.
  entityChips?: Record<string, EntityChip[]>;
  // Serverseitig annotierte Kurzzusammenfassungs-Segmente je Vorlage-Id (Namen
  // von Mandatstraegern verlinkt + Fraktions-Zusatz, s. buildSummarySegmentsMap).
  // Leer, wenn der Personen-Index fehlt -> Summary faellt still auf parseBold.
  summarySegments?: Record<string, SummarySegment[]>;
  // Das „Stand"-Datum. Seit 2026-09-23 rechnet es `explorer-laden.tsx` im
  // Browser; das Nachziehen unten stammt aus der Zeit, als die Seite
  // vorgerendert wurde, und ist heute ein harmloser No-op.
  stand: string;
  // Beschluss-Status je Vorlage-Id (data/beschluss-status.json, serverseitig
  // auf {ergebnis, mehrheit} eingedampft). Leer, wenn das Artefakt fehlt ->
  // die Status-Facette wird dann gar nicht gerendert; sie faelschlich als
  // "alles noch nicht beraten" zu zeigen waere schlimmer als sie wegzulassen.
  beschlussStatus?: StatusMap;
  // Die Vorlagenarten, fuer die ueberhaupt ein Status erhoben wird — aus dem
  // Artefakt, NICHT als TS-Kopie: sonst liefen Python- und Frontend-Fassung
  // beim naechsten neuen Vorlagentyp auseinander.
  beschlussArten?: string[];
  // Das Berliner Kalenderdatum, ISO, wie `stand` im Browser gerechnet — an ihm
  // entscheidet sich "noch nicht beraten" vs. "beraten, Ergebnis offen".
  heuteISO: string;
  revalidateSeconds: number;
  // Untergrenze des ausgelieferten Bestands ("JJJJ-MM-TT"). Alles Aeltere liegt
  // im Archiv-Teil und wird per /api/explorer-archiv nachgeladen — s.
  // lib/explorer-archiv und s3split.py. `null` heisst: die Pipeline liefert
  // (noch) keine geteilte Fassung, wir haben ohnehin den vollen Index.
  schnitt?: string | null;
  // Manifest der Archiv-Datei(en): Spanne und Anzahl. Leer, wenn es nichts
  // nachzuladen gibt (heute der Normalfall bei 12 Monaten Bestand).
  archivInfo?: ArchivInfo[];
}) {
  const [q, setQ] = useState("");
  const [staedte, setStaedte] = useState<Set<string>>(new Set());
  // Optionale Einzelgemeinde-Verfeinerung innerhalb gewählter Samtgemeinden
  // (Samtgemeinden, nordfriesische Ämter). Leer = ganze Kommune. Siehe
  // memberFacet und filter-sort.baueAufschluesselung.
  const [gemeinden, setGemeinden] = useState<Set<string>>(new Set());
  const [arten, setArten] = useState<Set<string>>(new Set());
  // Gewaehlte Sitzungsdokument-Doktypen (Buckets aus lib/sitzungen). Leer =
  // Facette inaktiv -> ohne Suchbegriff keine Sitzungs-Sektion (Browse nur auf
  // ausdruecklichen Pillen-Klick, sonst wuerde das Archiv die Seite fluten).
  const [sdok, setSdok] = useState<Set<string>>(new Set());
  // Beschluss-Status: zwei getrennte Facetten. "einstimmig angenommen" ist die
  // Kombination aus einer Ergebnis- und einer Abstimmungs-Pille.
  const [statusSel, setStatusSel] = useState<Set<string>>(new Set());
  const [mehrheitSel, setMehrheitSel] = useState<Set<string>>(new Set());
  const [dst, setDst] = useState("");
  const [mfrom, setMfrom] = useState("");
  const [mto, setMto] = useState("");
  const [sort, setSort] = useState<SortValue>(SORT_DEFAULT);
  // Die Suchlisten (Dienststelle, Gremium) sind fest nach Kommune gruppiert
  // (groupByCity in SuchListe) — der frühere A–Z/nach-Kommune-Umschalter wurde
  // entfernt.
  // Option 1: aktuell im Popover gezeigtes Gremium. Option 2: kanonischer Filter.
  // Gremium UND das Datum der Station, aus der es geoeffnet wurde (s.
  // GremiumPopover: die Liste zeigt den heutigen Stand).
  const [activeGremium, setActiveGremium] =
    useState<{ g: Gremium; datum?: string | null } | null>(null);
  const [gremiumId, setGremiumId] = useState("");

  // --- Volltextsuche (server-seitiger FTS5-Such-Service, immer aktiv) ----------
  // Die Suche ist vereinheitlicht: EIN Suchfeld durchsucht Metadaten (Titel/
  // Nummer/Stadt) UND den PDF-Volltext — kein Umschalter mehr. ftHits = Map
  // Vorlagen-Schluessel -> bester PDF-Treffer (Snippet + rank); ftSearching
  // steuert nur die "suche…"-Anzeige.
  const [ftHits, setFtHits] = useState<Map<string, Hit>>(new Map());
  // Protokoll-/Sitzungs-Treffer (eigener Treffer-Typ, kein Vorlagen-Elternteil):
  // Map sitzung_id -> bester Treffer der Sitzung. Getrennt von ftHits, weil
  // Sitzungen als eigene Karten (nicht als Vorlagen-Karten) gerendert werden.
  const [ftSitzungen, setFtSitzungen] = useState<Map<string, Hit>>(new Map());
  const [ftSearching, setFtSearching] = useState(false);
  // Letzte Volltext-Query fehlgeschlagen? -> die Suche degradiert still auf die
  // Metadaten (Titel/Nummer/Stadt); das teilen wir dem Nutzer offen mit, damit
  // ein Service-Ausfall nicht wie ein „keine Treffer" aussieht.
  const [ftError, setFtError] = useState(false);
  // Volltext-Trefferlimit (in FT_PAGE-Schritten via "Mehr laden" erhoeht) und ob
  // der Service auf mehr Treffer hindeutet (Lookahead limit+1 -> truncated). Nur
  // dann zeigen wir den dezenten Hinweis + "Mehr laden".
  const [ftLimit, setFtLimit] = useState(FT_PAGE);
  const [ftTruncated, setFtTruncated] = useState(false);

  // --- OCR-Filter (optional) --------------------------------------------------
  // ocr = Schalter "nur per OCR durchsuchbar gemachte Dokumente". Das Set wird
  // einmalig aus ocrUrls aufgebaut (schnelles has() beim Filtern). Fehlt die
  // ocr-docs.json, ist das Set leer -> aktiver Toggle zeigt nichts (erwartet).
  const [ocr, setOcr] = useState(false);
  const ocrSet = useMemo(() => new Set(ocrUrls), [ocrUrls]);

  // --- Personalisierung (Google-Login + ausgeblendete Kommunen) ---------------
  // Optionaler Login: die öffentliche Seite bleibt für alle offen; eingeloggte
  // Nutzer können Kommunen für sich ausblenden. Anmeldezustand und die
  // ausgeblendeten Kommunen liegen seit dem Umbau auf die App-Schale in
  // <AppChrome> — dieselbe Auswahl wirkt damit auch auf der Heute-Ansicht, und
  // /api/auth/me wird einmal pro Seitenaufruf geholt statt einmal pro Bereich.
  const {
    session,
    loginConfigured,
    gebiet: eigeneAuswahl,
    oeffneGebiet,
    meldeFeedbackKontext,
    // Die zwei Beta-Freigaben kommen seit der ISR-Umstellung aus der Schale
    // (also aus /api/auth/me) und nicht mehr als Prop: sie lesen ein Cookie,
    // und das hätte /explorer das Vorrendern genommen.
    themenUi,
    promptLoopUi,
    promptLoopUrl,
    profilGeladen,
  } = useAppChrome();
  // Das Gebiet dieser Ansicht ist das der GELADENEN Daten, nicht das der
  // Schale: vor dem Profil meldet die Schale die Vorbelegung, geladen ist aber
  // womoeglich schon das gespiegelte Gebiet (lib/region-spiegel.ts) — mit dem
  // Schalen-Wert schnitte `applyRegion` den ganzen Bestand weg. Steht das
  // Profil fest, sind beide gleich (explorer-laden.tsx rendert erst dann).
  const region = datenGebiet;
  // Die eigene Kommunen-Auswahl gehoert zum eigenen Gebiet; als Gast gilt das
  // ganze Gebiet des Links.
  const gebiet = gast ? null : eigeneAuswahl;

  // GEBIETSGRENZE — die erste, harte Stufe.
  //
  // Sie liegt VOR dem persönlichen Gebiet: Wer in Osnabrück arbeitet, bekommt
  // Nordfriesland nur über einen geteilten Link zu sehen, und dann als
  // Gastansicht mit dessen Gebiet als Grenze (explorer-laden.tsx). Weil ab hier ALLES auf `allData` rechnet, wirkt sie
  // in einem Zug auf Trefferliste, Facetten-Zahlen, Kommunen-Chips, Kopfzahlen
  // und — über den Join mit der Trefferliste — auf die Volltextsuche.
  //
  // Fällt nichts weg (heute der Normalfall: nur Osnabrück ist erfasst), gibt
  // `applyRegion` die identische Referenz zurück; die Stufe kostet dann keinen
  // einzigen zusätzlichen Render.
  // ARCHIV-NACHLADEN — die Stufe DAVOR.
  //
  // Die Seite liefert nur die letzten 12 Monate aus; alles Aeltere holt
  // `/api/explorer-archiv` nach, sobald jemand sucht oder den Zeitraum
  // aufzieht (s. lib/explorer-archiv.brauchtArchiv). Der Merge sitzt VOR der
  // Gebietsgrenze, damit Facetten, Kopfzahlen, Monatsauswahl, Volltext-Join
  // und die progressive Liste unveraendert ueber den GESAMTEN sichtbaren
  // Bestand rechnen — keine dieser Stellen muss vom Split wissen.
  const [archiv, setArchiv] = useState<{
    status: "idle" | "laedt" | "da" | "fehler";
    vorlagen: Vorlage[];
    sitzungen: Sitzung[];
    segments: Record<string, SummarySegment[]>;
    chips: Record<string, EntityChip[]>;
  }>({ status: "idle", vorlagen: [], sitzungen: [], segments: {}, chips: {} });
  // Zusaetzlicher, ausdruecklicher Wunsch ueber den Knopf in der Seitenspalte —
  // fuer alle, die einfach blaettern wollen, ohne erst einen Filter zu setzen.
  const [archivGewuenscht, setArchivGewuenscht] = useState(false);
  const brauchtArchivJetzt =
    archivGewuenscht || brauchtArchiv({ q, mfrom, mto }, schnitt ?? null);

  // Der Ladeversuch haengt an einem Ref, NICHT am Status im Dependency-Array.
  // Mit `archiv.status` in den Dependencies blockiert sich der Effect selbst:
  // sein eigenes `setArchiv(... "laedt")` laesst ihn neu laufen, das Cleanup
  // des ersten Durchgangs verwirft dessen Antwort, und der zweite Durchgang
  // startet nichts mehr, weil der Status nicht mehr "idle" ist. Ergebnis war
  // ein Archiv, das ewig "wird geladen …" anzeigte (im Browser gefunden, nicht
  // im Code).
  const archivVersuch = useRef(false);
  const archivLaden = useCallback(() => {
    if (archivVersuch.current) return;
    archivVersuch.current = true;
    setArchiv((a) => ({ ...a, status: "laedt" }));
    addBreadcrumb("action", "explorer-archiv-laden", { gebiet: region });
    // Das Archiv kommt je Gebiet in ARCHIV_TEILE Teilen (Vercel-Grenze je
    // vorgerenderter Antwort, s. app/api/explorer-archiv/[gebiet]/[teil]).
    // Alle oder keiner: ein fehlender Teil liesse einen Teil des Archivs
    // still fehlen.
    Promise.all(
      Array.from({ length: ARCHIV_TEILE }, (_, i) =>
        fetch(`/api/explorer-archiv/${region}/${i}`).then((r) => {
          if (!r.ok) throw new Error(`explorer-archiv/${region}/${i} HTTP ${r.status}`);
          return r.json();
        }),
      ),
    )
      .then((teile) => {
        // Ein leerer Teil (Route konnte GCS beim Neubau nicht lesen) sieht
        // aus wie ein gueltiger Stand. Lieber sichtbar scheitern, als eine zu
        // kleine Trefferzahl als endgueltig auszugeben.
        // Ein Teil eines anderen Gebiets brächte fremde Kommunen mit.
        const fremd = teile.findIndex((d) => d?.gebiet !== region);
        if (fremd >= 0) {
          throw new Error(
            `explorer-archiv/${region}/${fremd}: Teil fuer ${teile[fremd]?.gebiet}, erwartet ${region}`,
          );
        }
        // Das Manifest zaehlt alle Gebiete; fuer dieses Gebiet zaehlt es nur
        // noch, wenn die Archiv-Datei fehlt (lib/explorer-archiv).
        const versprochen = manifestFuerGebiet(
          teile.map((d) => ({ datei: typeof d?.datei === "number" ? d.datei : undefined })),
          (archivInfo ?? []).reduce((n, e) => n + (e?.anzahl ?? 0), 0),
        );
        const jeTeil = teile.map((d) => ({
          anzahl: Array.isArray(d?.vorlagen) ? d.vorlagen.length : 0,
          gesamt: typeof d?.gesamt === "number" ? d.gesamt : undefined,
        }));
        if (!archivVollstaendig(jeTeil, versprochen)) {
          throw new Error(
            `explorer-archiv unvollstaendig: je Teil ${jeTeil.map((t) => t.anzahl).join("/")}, ` +
              `gesamt ${jeTeil.map((t) => t.gesamt ?? "?").join("/")}, Manifest ${versprochen}`,
          );
        }
        setArchiv({
          status: "da",
          vorlagen: teile.flatMap((d) => d?.vorlagen ?? []),
          sitzungen: teile.flatMap((d) => d?.sitzungen ?? []),
          segments: Object.assign({}, ...teile.map((d) => d?.summarySegments ?? {})),
          chips: Object.assign({}, ...teile.map((d) => d?.entityChips ?? {})),
        });
      })
      .catch((err) => {
        // Sichtbar scheitern, nicht still: eine Trefferzahl ueber dem halben
        // Bestand liest sich sonst wie ein endgueltiges Ergebnis. Die
        // 12-Monats-Ansicht bleibt dabei voll benutzbar, und "Erneut
        // versuchen" ruft direkt DIESE Funktion — der Knopf darf nicht bloss
        // den Zustand zuruecksetzen und den Nutzer ein zweites Mal klicken
        // lassen (genau so verhielt er sich in der ersten Fassung).
        archivVersuch.current = false;
        setArchiv((a) => ({ ...a, status: "fehler" }));
        reportError(err, { bereich: "explorer-archiv", gebiet: region });
      });
  }, [archivInfo, region]);
  useEffect(() => {
    if (brauchtArchivJetzt) archivLaden();
  }, [brauchtArchivJetzt, archivLaden]);

  const alleDatenMitArchiv = useMemo(
    () =>
      archiv.vorlagen.length
        ? mergeNachId(alleGebieteDaten, archiv.vorlagen, (r) => r.freigabedatum)
        : alleGebieteDaten,
    [alleGebieteDaten, archiv.vorlagen],
  );
  const alleSitzungenMitArchiv = useMemo(
    () =>
      archiv.sitzungen.length
        ? mergeNachId(alleGebieteSitzungen, archiv.sitzungen, (r) => r.sitzungsdatum)
        : alleGebieteSitzungen,
    [alleGebieteSitzungen, archiv.sitzungen],
  );
  // Anreicherung genauso zusammenfuehren: der aktuelle Stand gewinnt.
  const alleSegments = useMemo(
    () => (archiv.status === "da" ? { ...archiv.segments, ...summarySegments } : summarySegments),
    [archiv.status, archiv.segments, summarySegments],
  );
  const alleChips = useMemo(
    () => (archiv.status === "da" ? { ...archiv.chips, ...entityChips } : entityChips),
    [archiv.status, archiv.chips, entityChips],
  );

  const allData = useMemo(
    () => applyRegion(alleDatenMitArchiv, region, stadtFacet),
    [alleDatenMitArchiv, region],
  );
  const sitzungen = useMemo(
    () => applyRegion(alleSitzungenMitArchiv, region, stadtFacet),
    [alleSitzungenMitArchiv, region],
  );

  // Wer lässt sich in Mitgliedsgemeinden aufschlüsseln? Für die vier
  // Samtgemeinden steht das fest, für die nordfriesischen ÄMTER kommt es aus
  // den Daten — ein Amt trägt 5 bis 31 eigenständige Gemeinden, und keine
  // Registry kennt sie vollständig (s. lib/filter-sort.AMT_SLUGS). Abgeleitet
  // wird über `allData`, also über den Bestand VOR dem persönlichen Gebiet:
  // Welche Gemeinden zu einem Amt gehören, ist eine Eigenschaft der Kommune
  // und darf nicht davon abhängen, was gerade gefiltert ist. Nichts davon
  // reist zusätzlich mit — es ist eine Ableitung über den ohnehin geladenen
  // Index.
  const aufschluesselung = useMemo(() => baueAufschluesselung(allData), [allData]);

  // „Stand"-Datum. Der Server-Wert entsteht beim Vorrendern und friert im
  // ISR-Cache ein: Wer morgens als Erster kommt, bekommt die noch gültige
  // Fassung von gestern ausgeliefert und läse dort das Datum von gestern.
  // Deshalb nach dem Mount aus der Uhr des Browsers nachziehen — im Effect und
  // nicht schon beim ersten Render, sonst wiche das Markup von dem des Servers
  // ab (Hydration-Fehler).
  const [stand, setStand] = useState(standVomServer);
  useEffect(() => {
    setStand(datumInBerlin(new Date()));
  }, []);
  // Dieselbe ISR-Behandlung wie `stand`: der Server-Wert friert im Seiten-Cache
  // ein, der Client zieht das Datum nach dem Mount aus seiner eigenen Uhr nach.
  // Ohne das kippte die Grenze "noch nicht beraten" / "beraten" erst beim
  // naechsten Revalidieren statt um Mitternacht.
  const [heute, setHeute] = useState(heuteVomServer);
  useEffect(() => {
    setHeute(isoDatumInBerlin(new Date()));
  }, []);
  // Regions-Tab der Seitenleiste. BEWUSST reiner UI-Zustand: nicht in
  // lib/url-state.ts, nicht in localStorage. Der Tab filtert nichts — solange
  // Schleswig-Holstein keine Daten hat, schaltet er nur um, welche
  // Kommunenliste die Seitenleiste zeigt. Ein geteilter Link, der auf einer
  // leeren Platzhalterliste landet, wäre schlicht kaputt.
  // Welches Fenster der Filterleiste ist offen (höchstens eins)? Reiner
  // UI-Zustand wie früher das Aufklappen der Kommunen-Chips: was die Suche
  // zeigt, steht in der URL, nicht hier.
  const [offenerFilter, setOffenerFilter] = useState<string | null>(null);
  const schliesseFilter = useCallback(() => setOffenerFilter(null), []);
  // Die Filterleiste klebt unter der Kopfleiste. Ihre Höhe (sie bricht bei
  // schmalem Fenster um) braucht die klebende Kartenleiste darunter als
  // `--filter-hoehe`, sonst rutscht sie beim offenen PDF unter die Filter.
  // Schmal klebt die Leiste nicht (CSS), dann ist der Versatz 0.
  const filterZoneRef = useRef<HTMLDivElement>(null);
  const expLayoutRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const zone = filterZoneRef.current;
    const layout = expLayoutRef.current;
    if (!zone || !layout) return;
    const messen = () => {
      const klebt = getComputedStyle(zone).position === "sticky";
      layout.style.setProperty("--filter-hoehe", `${klebt ? zone.offsetHeight : 0}px`);
    };
    // Schatten nur, solange die Leiste wirklich klebt: dann ist sie von ihrem
    // Anker (leeres Element direkt davor) weggerückt. Beide Maße stammen aus
    // demselben Koordinatenraum, der Seiten-Zoom kürzt sich heraus.
    const anker = zone.previousElementSibling;
    const pruefeKlebend = () => {
      if (!anker) return;
      const abstand = zone.getBoundingClientRect().top - anker.getBoundingClientRect().top;
      zone.classList.toggle("is-klebend", abstand > 1);
    };
    messen();
    pruefeKlebend();
    const ro = new ResizeObserver(messen);
    ro.observe(zone);
    window.addEventListener("scroll", pruefeKlebend, { passive: true });
    return () => {
      ro.disconnect();
      window.removeEventListener("scroll", pruefeKlebend);
    };
  }, []);
  const umschalteFilter = useCallback((k: string) => {
    if (offenerFilter !== k) addBreadcrumb("action", "explorer-filter-oeffnen", { filter: k });
    setOffenerFilter((o) => (o === k ? null : k));
  }, [offenerFilter]);
  // „zurücksetzen“ im Fuß eines Fensters: nur diese Rubrik.
  const setzeRubrikZurueck = useCallback((rubrik: string, zuruecksetzen: () => void) => {
    addBreadcrumb("action", "explorer-filter-zuruecksetzen", { filter: rubrik });
    zuruecksetzen();
    meldeFilter(filterAusRubrik(rubrik), "zuruecksetzen");
  }, []);

  // Zeigt der Link Kommunen außerhalb des eigenen Gebiets? Dann GEWINNT er:
  // der `stadt`-Parameter ist geteilte Schnittstelle (Links in Feedback-Mails
  // und Lesezeichen der Redaktion), und der Empfänger soll sehen, was der
  // Absender gesehen hat. Die Oberfläche sagt das dazu, statt den Link still
  // auf das eigene Gebiet zu stutzen.
  const linkAusserhalb = useMemo(
    () => linkAusserhalbGebiet(gebiet, [...staedte], aufschluesselung.membersOf),
    [gebiet, staedte, aufschluesselung],
  );

  // Die Grundmenge der Seite. Normalfall: das persönliche Gebiet (bis auf die
  // Mitgliedsgemeinde genau). Beim fremden Link: die Kommunen des Links —
  // bewusst gröber, weil eine URL nur Top-Facetten trägt.
  const grundmenge = useMemo<Gebiet>(
    () => (linkAusserhalb ? new Set(staedte) : gebiet),
    [linkAusserhalb, staedte, gebiet],
  );

  // Der personalisierte Datensatz: Kommunen außerhalb der Grundmenge fliegen
  // komplett raus → wirkt automatisch auf Kommunen-Liste, Trefferliste UND
  // Zähler, weil ab hier alles auf `data` (statt `allData`) rechnet.
  const data = useMemo(
    // memberFacet mitgeben: Das Gebiet lässt sich bis auf die
    // Mitgliedsgemeinde einer Samtgemeinde herunterbrechen (s. lib/gebiet).
    () => applyGebiet(allData, grundmenge, stadtFacet, memberFacet),
    [allData, grundmenge],
  );
  // Vollständige Kommunen-Liste (inkl. ausgeblendeter) fürs Auge-Popover.
  const allStaedte = useMemo(
    () => [...new Set(allData.map((d) => stadtFacet(d)).filter(Boolean) as string[])].sort(),
    [allData],
  );

  // URL-Sync: der Filterzustand ist teilbar (Adressleiste spiegelt die Auswahl,
  // s. lib/url-state.ts). Gelesen wird erst NACH dem Mount — der Server rendert
  // mit den Defaults, das Nachladen aus der URL passiert im Effect → keine
  // Hydration-Mismatches. Danach spiegelt jede Änderung still in die URL.
  const [hydrated, setHydrated] = useState(false);

  // Ein geteilter Link kann Kommunen eines FREMDEN Gebiets nennen. Innerhalb
  // des eigenen Gebiets gewinnt der Link bewusst (s. `linkAusserhalb`) — über
  // die Gebietsgrenze hinweg gilt das NICHT: diese Vorlagen sind gar nicht
  // geladen, der Chip zeigte 0 und der Filter fände nie einen Treffer. Solche
  // Einträge fallen deshalb still aus der Auswahl.
  //
  // `profilGeladen` ist hier die entscheidende Bedingung, nicht Zierrat: Bis
  // die Einstellungen da sind, meldet die Schale das Standard-Gebiet. Ohne die
  // Bedingung würde einem Nordfriesen der Link `?stadt=Gemeinde+Sylt` schon im
  // ersten Render als „fremdes Gebiet" weggeräumt — und der zweite Lauf, der
  // dann sein echtes Gebiet kennt, fände nichts mehr vor, was er retten
  // könnte.
  useEffect(() => {
    if (!hydrated || !profilGeladen) return;
    setStaedte((prev) => {
      const eigene = facettenImGebiet([...prev], region);
      return eigene.length === prev.size ? prev : new Set(eigene);
    });
  }, [hydrated, profilGeladen, region]);

  // Such-Protokoll (lib/protokoll/such-melder.ts), hier schon angelegt, weil
  // das Lesen der URL direkt darunter den Begriff vorbelegt.
  const suchMelderRef = useRef<SuchMelder | null>(null);
  if (!suchMelderRef.current) suchMelderRef.current = erstelleSuchMelder({ melde: meldeSuche });
  const suchMelder = suchMelderRef.current;

  // Einmal beim Mount: Filter aus der URL übernehmen (geteilter Link).
  useEffect(() => {
    const init = parseFilters(window.location.search);
    // Ein Begriff aus der URL (Zurück, Reload, geteilter Link) ist keine
    // Suche des Nutzers: sonst käme jedes Browser-Zurück von der
    // Vorlagenseite als weitere Suche ins Protokoll.
    suchMelder.vorbelegen(init.q);
    setQ(init.q);
    setStaedte(new Set(init.staedte));
    setGemeinden(new Set(init.gemeinden));
    // Alt-Links tragen RIS-Namen („Sitzungsvorlage"), die Pillen Anzeige-Arten.
    setArten(new Set(artenAusUrl(init.arten)));
    setSdok(new Set(init.sdok));
    setStatusSel(new Set(init.status));
    setMehrheitSel(new Set(init.mehrheit));
    setDst(init.dst);
    setGremiumId(init.gremiumId);
    setMfrom(init.mfrom);
    setMto(init.mto);
    setSort(init.sort);
    // Solange die Checkbox ausgeblendet ist (SHOW_OCR_FILTER=false), einen alten
    // ?ocr=1-Link NICHT anwenden — sonst filterte der versteckte Toggle ohne
    // sichtbare Kontrolle zum Abschalten.
    setOcr(SHOW_OCR_FILTER && init.ocr);
    setHydrated(true);
  }, [suchMelder]);

  // Bei jeder Filteränderung die URL nachziehen — replaceState (kein History-
  // Spam, kein Reload; Next.js 16 unterstützt die native History API). Der
  // hydrated-Gate verhindert, dass der Mount-Durchlauf den geteilten Link
  // überschreibt, bevor er gelesen wurde. Leerer Filter → URL ohne Query.
  useEffect(() => {
    if (!hydrated) return;
    const query = encodeFilters({
      q,
      staedte: [...staedte],
      gemeinden: [...gemeinden],
      arten: [...arten],
      sdok: [...sdok],
      status: [...statusSel],
      mehrheit: [...mehrheitSel],
      dst,
      gremiumId,
      mfrom,
      mto,
      sort,
      ocr,
    });
    // Samt Gebiet, damit der Link in einem anderen Gebiet dasselbe zeigt
    // (lib/link-gebiet).
    const mitGebiet = mitLinkGebiet(new URLSearchParams(query), region, { gefiltert: !!query, gast }).toString();
    window.history.replaceState(
      null,
      "",
      mitGebiet ? `?${mitGebiet}` : window.location.pathname
    );
  }, [hydrated, q, staedte, gemeinden, arten, sdok, statusSel, mehrheitSel, dst,
      gremiumId, mfrom, mto, sort, ocr, region, gast]);

  // Ein GEWÄHLTER Kommunen-Chip außerhalb des Gebiets bleibt bewusst STEHEN:
  // Der `stadt`-Parameter ist geteilte Schnittstelle, und ein Link soll dem
  // Empfänger zeigen, was der Absender gesehen hat (s. `linkAusserhalbGebiet`
  // und den Hinweis „Dieser Link zeigt Kommunen außerhalb deines Gebiets").
  // Deshalb steht hier — anders als bei dst/gremiumId/gemeinden — kein Cleanup.

  // Einmalig beim Öffnen der Seite: den scale-to-zero-Such-Service warmpingen
  // (weckt die Instanz + laedt die DB in den RAM), damit die erste echte Suche
  // nicht den Cold-Start zahlt. Bewusst per Ref-Guard, damit React StrictMode
  // (doppelter Mount in dev) nur einen Ping ausloest. Schlaegt der Warmup fehl,
  // laeuft die Suche trotzdem (jede /search-Query weckt den Service notfalls
  // selbst) und die Metadaten-Suche funktioniert ohnehin -> nur melden.
  const ftLoadStarted = useRef(false);
  useEffect(() => {
    if (ftLoadStarted.current) return;
    ftLoadStarted.current = true;
    warmupSearch().catch((err) => {
      // Der Warmup ist ein fire-and-forget-Ping: schlaegt er fehl, sieht der
      // User nichts (jede echte /search-Query weckt den Service notfalls
      // selbst). Transiente Netzabbrueche (Failed to fetch / Load failed /
      // Abbruch) sind hier also reines Rauschen -> still verwerfen. Ein echter
      // HTTP-Status-Fehler des Service ("Suchindex-Warmup HTTP 5xx") matcht
      // NICHT und bleibt meldepflichtig.
      if (isTransientNetworkError(err)) return;
      reportError(err, { action: "fulltext-index-warmup" });
    });
  }, []);

  // Debounced Volltext-Query: den Suchbegriff (~200 ms entprellt) gegen die
  // FTS-DB laufen lassen und die Treffer je Vorlage auf den besten reduzieren.
  // Leerer Begriff -> keine Treffer (dann greift nur die Metadaten-Suche).
  // Jeder NEUE Suchbegriff startet wieder bei FT_PAGE (Top-50) — ein zuvor per
  // "Mehr laden" erhöhtes Limit soll nicht in die nächste Suche durchsickern.
  useEffect(() => {
    setFtLimit(FT_PAGE);
  }, [q]);

  // Such-Protokoll: gemeldet wird nur der FERTIGE Begriff (2 s Ruhe, Enter,
  // Feld verlassen, Klick in die Treffer, Seite verlassen), nicht jeder
  // Zwischenstand, für den der Such-Service schon geantwortet hat. Die Regel
  // liegt in lib/protokoll/such-melder.ts; hier wird nur verdrahtet.
  //
  // Erst nach dem Hydrieren: vorher steht q noch auf dem Server-Default "",
  // und der Mount-Durchlauf hat den URL-Begriff eben erst per `vorbelegen`
  // angemeldet (s. unten beim Lesen der URL). Der erste Lauf danach trägt
  // genau diesen Begriff und zählt deshalb nicht als Eingabe.
  useEffect(() => {
    if (!hydrated) return;
    suchMelder.eingabe(q);
  }, [q, hydrated, suchMelder]);
  useEffect(() => {
    // `pagehide` statt `beforeunload`: feuert auch beim Tab-Schließen auf
    // Mobilgeräten; die Meldung geht per keepalive raus. Der Unmount (Sprung
    // auf eine Detailseite per Client-Navigation) schließt ebenso ab.
    const weg = () => suchMelder.abschliessen();
    window.addEventListener("pagehide", weg);
    return () => {
      window.removeEventListener("pagehide", weg);
      suchMelder.abschliessen();
    };
  }, [suchMelder]);

  // Merkt sich den zuletzt gefetchten Begriff, um "neuer Begriff" von reinem
  // "Mehr laden" (gleicher Begriff, höheres Limit) zu unterscheiden.
  const prevFtTermRef = useRef("");
  useEffect(() => {
    const term = q.trim();
    if (!term) {
      setFtHits(new Map());
      setFtSitzungen(new Map());
      setFtSearching(false);
      setFtError(false);
      setFtTruncated(false);
      prevFtTermRef.current = "";
      return;
    }
    // Nur bei einem NEUEN Begriff die alten Treffer sofort verwerfen: sonst
    // matchen sie transient (bis der neue, entprellte Fetch zurückkommt) den
    // JETZT eingegebenen Begriff und verfälschen Liste, Facettenzahlen und die
    // angezeigten Snippets. Bei reinem "Mehr laden" (gleicher Begriff, höheres
    // Limit) bleiben die aktuellen Treffer stehen -> kein Flackern.
    const termChanged = term !== prevFtTermRef.current;
    prevFtTermRef.current = term;
    if (termChanged) {
      setFtHits(new Map());
      setFtSitzungen(new Map());
      setFtTruncated(false);
    }
    setFtError(false);
    let cancelled = false;
    setFtSearching(true);
    const t = setTimeout(() => {
      // KEIN `trackFeature("search_performed")` mehr an dieser Stelle: seit
      // v2 zählt der Such-Service selbst (er sieht die Anfrage adblock-fest,
      // weil der Browser ihn direkt ruft). Zwei Quellen für dieselbe Zahl
      // wären eine Doppelzählungsfalle.
      searchFulltext(term, ftLimit)
        .then((res) => {
          // Die Trefferzahl dieses Begriffs an den Such-Melder; gemeldet wird
          // erst, wenn der Begriff fertig ist (s. such-melder.ts). Auch bei
          // `cancelled`: die Zahl gehört trotzdem zu genau diesem Begriff. Beim
          // "Mehr laden" zählt weiter die erste Zahl.
          suchMelder.ergebnis(term, res.hits.length);
          if (!cancelled) {
            setFtHits(bestHitsByVorlage(res.hits));
            setFtSitzungen(bestHitsBySitzung(res.hits));
            setFtTruncated(res.truncated);
            setFtSearching(false);
          }
        })
        .catch((err) => {
          if (cancelled) return;
          setFtSearching(false);
          setFtError(true);
          reportError(err, { action: "fulltext-query", term });
        });
    }, 200);
    return () => {
      cancelled = true;
      clearTimeout(t);
    };
  }, [q, ftLimit, suchMelder]);

  // Stadt-Facette -> alle zugehörigen slugs. Meist genau einer; eine Samtgemeinde-
  // Top-Facette kann aber mehrere tragen (eine Samtgemeinde kann ihre Mitglieder auf
  // mehrere slugs verteilen). Wird für den slug-basierten Gremien- und Sitzungs-Filter gebraucht.
  const slugsByStadt = useMemo(() => {
    const m: Record<string, string[]> = {};
    data.forEach((d) => {
      const f = stadtFacet(d);
      if (f && d.slug) {
        const list = (m[f] ||= []);
        if (!list.includes(d.slug)) list.push(d.slug);
      }
    });
    return m;
  }, [data]);
  // slug -> primäre Facette (alphabetisch erste). Bei Bersenbrück gewinnt so
  // "Samtgemeinde Bersenbrück" — die Ebene, an der die Stammdaten-Gremien hängen.
  const stadtBySlug = useMemo(() => {
    const m: Record<string, string> = {};
    data.forEach((d) => {
      const f = stadtFacet(d);
      if (d.slug && f && (!m[d.slug] || f < m[d.slug])) m[d.slug] = f;
    });
    return m;
  }, [data]);

  // Lookup-Map (normalisierter Name -> Gremium) je slug, fuer das Aufloesen der
  // Beratungsfolge (Option 1) — pro Karte wird die Map ihres slugs durchgereicht.
  const lookupBySlug = useMemo(() => {
    const m: Record<string, GremiumLookup> = {};
    for (const [slug, list] of Object.entries(gremien)) {
      m[slug] = buildGremiumLookup(list);
    }
    return m;
  }, [gremien]);
  const EMPTY_LOOKUP = useMemo<GremiumLookup>(() => new Map(), []);

  // Beratungstermin -> Sitzung im Ratsmonitor. EINE Map ueber alle Kommunen
  // (der Schluessel traegt den slug), gebaut aus dem Sitzungs-Index, den die
  // Seite fuer die Sitzungsdokument-Sektion ohnehin laedt — kein zweiter Abruf.
  const sitzungsLookup = useMemo(() => buildSitzungsLookup(sitzungen), [sitzungen]);
  // Dieselben Sitzungen, aber alle (auch ohne Tagesordnung): daraus fragt jede
  // Karte die Kalendertermine und das Sitzungs-Abo ihrer künftigen Stationen ab.
  const sitzungenIndex = useMemo(() => buildSitzungenIndex(sitzungen), [sitzungen]);

  // Alle Gremien per id (fuer den Filter/Steckbrief in Option 2).
  const gremiumById = useMemo(() => {
    const m = new Map<string, Gremium>();
    for (const list of Object.values(gremien)) {
      for (const g of list) m.set(g.id, g);
    }
    return m;
  }, [gremien]);

  // Aktuell gewähltes Gremium-Objekt (oder null). Früh deklariert, weil das
  // gemeinsame Prädikat-Set `preds` es referenziert.
  const selectedGremium = gremiumId ? gremiumById.get(gremiumId) ?? null : null;

  const STAEDTE = useMemo(
    () => [...new Set(data.map((d) => stadtFacet(d)).filter(Boolean) as string[])].sort(),
    [data]
  );

  // Die Chips der Filterspalte: die Kommunen des eigenen Gebiets. Führt ein
  // fremder Link herein, sind es dessen Kommunen — sonst stünde die Kommune,
  // die der Link zeigt, ohne Chip da und liesse sich nicht abwählen.
  const gebietChips = useMemo(
    () =>
      linkAusserhalb
        ? [...staedte].sort((a, b) => a.localeCompare(b, "de"))
        : gebietsKommunen(gebiet, allStaedte, aufschluesselung.membersOf),
    [linkAusserhalb, staedte, gebiet, allStaedte, aufschluesselung],
  );

  // Ist die Chipliste sichtbar, und schränkt die laufende Suche gerade ein?
  const eingrenzung = useMemo(
    () =>
      kommunenEingrenzung({
        gebietChips,
        staedte,
        // Im Fenster der Filterleiste stehen die Chips immer offen.
        offen: true,
        linkAusserhalb,
      }),
    [gebietChips, staedte, linkAusserhalb],
  );

  /**
   * Eine Kommune für die LAUFENDE Suche ab- oder wieder anwählen.
   *
   * Der Zustand steckt im vorhandenen `stadt`-Parameter (Menge der aktiven
   * Kommunen) — bewusst kein zweiter Parameter, sonst müsste lib/explorer-link
   * eine zweite Liste pflegen. Leere Menge heißt „alle Kommunen des Gebiets";
   * sind am Ende wieder alle aktiv, wird der Parameter deshalb geleert statt
   * vollgeschrieben, damit ein geteilter Link nicht unnötig lang wird.
   */
  // Mitgliedsgemeinden für die Kommunen-Suche: nur die im Gebiet, sonst
  // fände „Stadt Eichendorf" die Samtgemeinde auch, wenn man Stadt Eichendorf für sich
  // ausgeblendet hat — dieselbe Regel wie bei den Unter-Chips.
  const mitgliederImGebiet = useCallback(
    (sg: string) =>
      aufschluesselung.membersOf(sg).filter((m) => istImGebietAuswahl(sg, m, grundmenge)),
    [aufschluesselung, grundmenge],
  );

  const waehleKommuneTemporaer = useCallback(
    (kommune: string) => {
      const aktiv = staedte.size === 0 ? new Set(gebietChips) : new Set(staedte);
      if (aktiv.has(kommune)) aktiv.delete(kommune);
      else aktiv.add(kommune);
      addBreadcrumb("action", "explorer-kommune-temporaer", {
        kommune,
        aktiv: aktiv.size,
      });
      setStaedte(
        aktiv.size === gebietChips.length && gebietChips.every((k) => aktiv.has(k))
          ? new Set()
          : aktiv,
      );
      meldeFilter("kommune");
    },
    [staedte, gebietChips],
  );
  // "Kommunen"-Kennzahl oben: Samtgemeinde-Mitglieder EINZELN gezählt (die
  // kollabierten Top-Pillen dürfen die Zahl nicht schrumpfen lassen).
  const kommunenCount = useMemo(() => zaehleKommunen(data), [data]);
  // Samtgemeinde-Top-Facetten, für die aktuell mindestens eine Einzelgemeinde
  // gewählt ist. Nur DIESE Samtgemeinden werden per Gemeinde-Verfeinerung
  // eingeschränkt; ohne Member-Auswahl bleibt eine Samtgemeinde vollständig.
  const selectedTops = useMemo(() => {
    const s = new Set<string>();
    for (const m of gemeinden) {
      const t = aufschluesselung.samtgemeindeOf(m);
      if (t) s.add(t);
    }
    return s;
  }, [gemeinden, aufschluesselung]);
  // --- Beschluss-Status ------------------------------------------------------
  // Stabile Referenzen, damit die Prädikat-/Facetten-Memos nicht bei jedem
  // Render neu rechnen (der Explorer filtert über den ganzen Bestand).
  const statusMap: StatusMap = useMemo(() => beschlussStatus ?? {}, [beschlussStatus]);
  const artenMitStatus = useMemo(
    () => new Set(beschlussArten ?? []),
    [beschlussArten]
  );
  // Fehlt das Artefakt, wird die Facette GAR NICHT gerendert. Sie mit lauter
  // "noch nicht beraten" zu füllen wäre eine falsche Tatsachenbehauptung über
  // den ganzen Bestand — schlimmer als eine fehlende Filtergruppe.
  const statusVerfuegbar = artenMitStatus.size > 0 && Object.keys(statusMap).length > 0;

  // Gemeinsame, benannte Filter-Prädikate. EINE Quelle für die Ergebnisliste
  // (`filtered`) UND die kontextuellen Facetten-Zahlen — kein doppeltes Regelwerk.
  // Jede Facette zählt später gegen alle Prädikate AUSSER ihrem eigenen (skip),
  // damit ihre übrigen Optionen sichtbar/anwählbar bleiben (Standard-Faceted-Search).
  const preds = useMemo(() => {
    const query = q.trim().toLowerCase();
    return {
      stadt: (d: Vorlage) => !staedte.size || staedte.has(stadtFacet(d)),
      // Einzelgemeinde-Verfeinerung: greift nur für Records, deren Samtgemeinde eine
      // Member-Auswahl trägt; sonst durchlässig (ganze Samtgemeinde bzw. Nicht-SG).
      gemeinde: (d: Vorlage) => {
        if (!gemeinden.size) return true;
        const top = stadtFacet(d);
        if (!selectedTops.has(top)) return true;
        const m = memberFacet(d);
        return m != null && gemeinden.has(m);
      },
      // Pillen, Zahlen und Gruppen schneiden nach der Anzeige-Art (lib/vorlagenart).
      art: (d: Vorlage) => !arten.size || arten.has(anzeigeArt(d.slug, d.vorlagenart) || ""),
      dst: (d: Vorlage) => !dst || d.dienststelle === dst,
      gremium: (d: Vorlage) =>
        !selectedGremium ||
        beratungenIncludeGremium(
          (d.beratungen || []).map((b) => b.gremium),
          selectedGremium
        ),
      date: (d: Vorlage) => inDateRange(d.freigabedatum, mfrom, mto),
      ocr: (d: Vorlage) => !ocr || recordHasOcrDoc(d, ocrSet),
      // Beschluss-Status. Zwei getrennte Praedikate, damit sich beide Facetten
      // kombinieren lassen ("einstimmig" UND "angenommen") und `facetCounts`
      // jede fuer sich ausklammern kann.
      status: (d: Vorlage) =>
        !statusSel.size ||
        statusSel.has(ergebnisFacette(d, statusMap[d.id], heute, artenMitStatus) ?? ""),
      mehrheit: (d: Vorlage) => {
        if (!mehrheitSel.size) return true;
        const m = mehrheitFacette(statusMap[d.id]);
        return m != null && mehrheitSel.has(m);
      },
      text: (d: Vorlage) => {
        if (!query) return true;
        // Titel-/Nummer-/Stadt-Treffer ODER PDF-Volltext-Treffer (vereinheitlicht).
        return (
          recordMatchesText(d, query) ||
          ftHits.has(vorlageKey(d.slug, d.vorlagennummer))
        );
      },
    };
  }, [q, staedte, gemeinden, selectedTops, arten, dst, selectedGremium, mfrom, mto,
      ftHits, ocr, ocrSet, statusSel, mehrheitSel, statusMap, artenMitStatus, heute]);

  // Kontextuelle Trefferzahlen je Facette (eigene Facette ausgeklammert).
  // Die Top-Stadt-Zahlen klammern zusätzlich die Gemeinde-Verfeinerung aus, damit
  // eine Member-Auswahl in EINER Samtgemeinde die Zahlen der übrigen Städte nicht
  // auf 0 zieht.
  const stadtCountsCtx = useMemo(
    () => facetCounts(data, preds, ["stadt", "gemeinde"], (d) => stadtFacet(d)),
    [data, preds]
  );
  // Trefferzahlen je Einzelgemeinde (nur die Gemeinde-Verfeinerung ausgeklammert;
  // der Stadt-Filter bleibt aktiv → gezählt wird innerhalb der gewählten Samtgemeinde).
  const gemeindeCountsCtx = useMemo(
    () => facetCounts(data, preds, "gemeinde", (d) => memberFacet(d)),
    [data, preds]
  );
  const artCountsCtx = useMemo(
    () => facetCounts(data, preds, "art", (d) => anzeigeArt(d.slug, d.vorlagenart)),
    [data, preds]
  );
  const dstCountsCtx = useMemo(
    () => facetCounts(data, preds, "dst", (d) => d.dienststelle),
    [data, preds]
  );
  const statusCountsCtx = useMemo(
    () => facetCounts(data, preds, "status",
      (d) => ergebnisFacette(d, statusMap[d.id], heute, artenMitStatus)),
    [data, preds, statusMap, artenMitStatus, heute]
  );
  const mehrheitCountsCtx = useMemo(
    () => facetCounts(data, preds, "mehrheit", (d) => mehrheitFacette(statusMap[d.id])),
    [data, preds, statusMap]
  );

  // Vorlagenarten als stabile, nach Gesamtbestand absteigend sortierte Namensliste
  // (die ANGEZEIGTE Zahl je Art kommt kontextuell aus artCountsCtx). Der lokale
  // Zähler c dient nur der Sortierreihenfolge.
  const ARTEN = useMemo<string[]>(() => {
    const c: Record<string, number> = {};
    data.forEach((d) => {
      const art = anzeigeArt(d.slug, d.vorlagenart);
      if (art) c[art] = (c[art] || 0) + 1;
    });
    return Object.keys(c).sort((a, b) => c[b] - c[a]);
  }, [data]);

  // --- Sitzungsdokumente (Filtergruppe + Browse-Datenbasis) -------------------
  // Das Gebiet wirkt auch hier (gleiches Muster wie `data`).
  const sitzungenSichtbar = useMemo(
    () => applyGebiet(sitzungen, grundmenge, stadtFacet, memberFacet),
    [sitzungen, grundmenge],
  );
  // Ein Eintrag pro Sitzungs-DOKUMENT (nicht pro Sitzung): die Doktyp-Pillen
  // filtern dokumentgenau — eine Sitzung mit Protokoll + Beschlussuebersicht
  // erscheint als zwei Karten.
  const sitzungsDokFlat = useMemo(
    () => flattenSitzungsDokumente(sitzungenSichtbar),
    [sitzungenSichtbar],
  );
  // Benannte Praedikate fuer Sitzungsdokumente — eigenes Set neben `preds`, weil
  // Vorlagen-Konzepte (Vorlagenart/Dienststelle/OCR) hier kein Analogon haben.
  // Gremium matcht ueber den Freitext-Gremiennamen der Sitzung (gleiche
  // Normalisierung wie die Beratungsfolge der Vorlagen).
  const sdokPreds = useMemo(() => ({
    stadt: (r: SitzungsDokFlat) => !staedte.size || staedte.has(stadtFacet(r)),
    gemeinde: (r: SitzungsDokFlat) => {
      if (!gemeinden.size) return true;
      const top = stadtFacet(r);
      if (!selectedTops.has(top)) return true;
      const m = memberFacet(r);
      return m != null && gemeinden.has(m);
    },
    gremium: (r: SitzungsDokFlat) =>
      !selectedGremium || beratungenIncludeGremium([r.gremium], selectedGremium),
    date: (r: SitzungsDokFlat) => inDateRange(r.sitzungsdatum, mfrom, mto),
    doktyp: (r: SitzungsDokFlat) => !sdok.size || sdok.has(r.bucket),
  }), [staedte, gemeinden, selectedTops, selectedGremium, mfrom, mto, sdok]);
  // Kontextuelle Pillen-Zahlen (eigene Doktyp-Facette ausgeklammert). Zaehlt
  // bewusst immer das Browse-Universum (sitzungen.json), nicht die FTS-Treffer:
  // FTS liefert nur den besten Treffer je Sitzung -> keine dokumentgenaue Basis.
  const sdokCountsCtx = useMemo(
    () => facetCounts(sitzungsDokFlat, sdokPreds, "doktyp", (r) => r.bucket),
    [sitzungsDokFlat, sdokPreds],
  );
  // Pillen-Liste: feste, bekannte Reihenfolge (DOKTYP_BUCKETS), nur Buckets mit
  // Grundbestand. Leer (sitzungen.json fehlt) -> Filtergruppe wird nicht gerendert.
  // Sitzungshistorie des gefilterten Gremiums (Steckbrief). Basis ist das
  // Browse-Universum MIT Gebiet und Archiv, gefiltert auf den Zeitraum; die
  // Doktyp-Pillen wirken bewusst nicht: eine Sitzung ohne Protokoll hat
  // trotzdem getagt.
  // Die Gemeinde-Eingrenzung wirkt mit (wie `sdokPreds.gemeinde`): im
  // Amtsportal bündelt die Gremien-Option 13 gleichnamige Gemeindevertretungen,
  // bei gewählter Gemeinde gehört nur deren Sitzung in die Historie.
  const gremiumSitzungen = useMemo(() => {
    if (!selectedGremium) return [];
    const basis = gemeinden.size
      ? sitzungenSichtbar.filter((s) => {
          if (!selectedTops.has(stadtFacet(s))) return true;
          const m = memberFacet(s);
          return m != null && gemeinden.has(m);
        })
      : sitzungenSichtbar;
    return sitzungenDesGremiums(basis, selectedGremium, lookupBySlug, { mfrom, mto }, heute);
  }, [selectedGremium, sitzungenSichtbar, gemeinden, selectedTops, lookupBySlug, mfrom, mto, heute]);

  const SDOK_TYPES = useMemo(() => {
    const present = new Set(sitzungsDokFlat.map((r) => r.bucket));
    return DOKTYP_BUCKETS.filter((b) => present.has(b));
  }, [sitzungsDokFlat]);

  // Monate der Zeitraum-Selects. Die Archiv-Monate stehen mit drin, BEVOR das
  // Archiv geladen ist — sonst koennte niemand einen davon auswaehlen, und
  // ohne Auswahl loest auch niemand das Nachladen aus (Henne und Ei).
  const months = useMemo(
    () => [...new Set([
      ...(data.map((d) => d.freigabedatum?.slice(0, 7)).filter(Boolean) as string[]),
      ...archivMonate(archivInfo ?? []),
    ])].sort(),
    [data, archivInfo]
  );

  // Dienststellen, eingeschraenkt auf die aktuell gewählten Staedte (alle, falls
  // keine). Der Filter matcht per Name global → Optionen sind per Name eindeutig;
  // teilt sich ein Name mehrere Kommunen ("Gemeinderat"), werden sie im Label
  // zusammengefasst. Anzahl + Stadt tragen die Gruppierung/Sortierung.
  const dstOptions = useMemo<FilterOption[]>(() => {
    // Options-LISTE = alle Dienststellen der gewählten Städte (stabil, springt
    // nicht bei jedem Tastendruck). Angezeigte Zahl = kontextuell (dstCountsCtx);
    // 0-Treffer werden im Dropdown ausgegraut, nicht ausgeblendet.
    const cities: Record<string, Set<string>> = {};
    const names = new Set<string>();
    data.forEach((d) => {
      if (!d.dienststelle) return;
      const f = stadtFacet(d);
      if (staedte.size && !staedte.has(f)) return;
      names.add(d.dienststelle);
      (cities[d.dienststelle] ||= new Set()).add(f);
    });
    return [...names].map((name) => ({
      value: name,
      name,
      stadt: [...cities[name]].sort((a, b) => a.localeCompare(b, "de")).join(" / "),
      count: dstCountsCtx.get(name) ?? 0,
    }));
  }, [data, staedte, dstCountsCtx]);

  // Gewaehlte Dienststelle verwerfen, wenn sie NICHT zur Stadt-Auswahl passt.
  // Nur bei aktivem Stadtfilter: ohne Stadt bleibt eine (z.B. geteilte) Dienst-
  // stelle erhalten, auch wenn ihre Vorlagen gerade aus dem Zeitfenster gefallen
  // sind — sonst verloere ein geteilter Link seinen Filter.
  useEffect(() => {
    if (dst && staedte.size && !dstOptions.some((o) => o.value === dst)) setDst("");
  }, [dstOptions, dst, staedte]);

  // Treffer je Gremium (pro slug, normalisierter Name -> Anzahl Vorlagen, die
  // ueber das Gremium beraten werden). Basis fuer "nur Gremien mit >=1 Vorlage".
  const countsBySlug = useMemo(() => {
    const lists: Record<string, (string | null)[][]> = {};
    for (const d of data) {
      if (!d.slug) continue;
      (lists[d.slug] ||= []).push((d.beratungen || []).map((b) => b.gremium));
    }
    const out: Record<string, Map<string, number>> = {};
    for (const [slug, l] of Object.entries(lists)) out[slug] = countVorlagenPerGremium(l);
    return out;
  }, [data]);

  // Kanonische Gremienliste (Option 2): Stammdaten-Gremien der aktuell gewählten
  // Kommunen (alle, falls keine), NUR solche mit >=1 Vorlage, mit Trefferzahl und
  // Kommune (für Gruppierung/Ortsangabe). Value = Gremium-Id (stadt-eindeutig).
  // Kontextuelle Gremien-Zahlen (eigene Gremium-Facette ausgeklammert): je Vorlage
  // jedes ihrer Beratungs-Gremien einmal, gekeyt nach slug + normalisiertem Namen.
  const gremCountsCtx = useMemo(
    () =>
      facetCounts(data, preds, "gremium", (d) =>
        d.slug
          ? (d.beratungen || [])
              .map((b) => b.gremium)
              .filter((g): g is string => !!g)
              .map((g) => gremKey(d.slug as string, g))
          : null
      ),
    [data, preds]
  );

  const gremiumOptions = useMemo<FilterOption[]>(() => {
    const slugs = staedte.size
      ? [...new Set([...staedte].flatMap((s) => slugsByStadt[s] || []))]
      : Object.keys(gremien);
    const list: FilterOption[] = [];
    for (const slug of slugs) {
      const counts = countsBySlug[slug];
      // In einem Amtsportal ist der Gremiumsname nicht eindeutig: ein Amt
      // führt eine "Gemeindevertretung" oder "Sitzung des Beauftragten" je
      // Mitgliedsgemeinde. Im Dropdown standen sie als ein Dutzend gleich
      // beschriftete Zeilen, und sie filtern ALLE gleich:
      // `beratungenIncludeGremium` vergleicht den normalisierten NAMEN, nicht
      // die Id. Die Auswahl war also nicht nur unlesbar, sie war folgenlos.
      // Deshalb EINE Zeile je Name, mit der Zahl der Gemeinden dahinter, damit
      // niemand eine Eingrenzung erwartet, die der Filter nicht leisten kann.
      const jeName = new Map<string, { g: Gremium; n: number }>();
      for (const g of gremien[slug] || []) {
        const key = normalizeGremiumName(g.name);
        const da = jeName.get(key);
        if (da) da.n += 1;
        else jeName.set(key, { g, n: 1 });
      }
      for (const [key, { g, n }] of jeName) {
        // LISTE: Gremien mit Grundbestand (>0 im gewählten Stadt-Rahmen) bleiben
        // stabil sichtbar; angezeigte Zahl = kontextuell, 0 -> ausgegraut.
        const baseline = counts?.get(key) ?? 0;
        if (baseline > 0)
          list.push({
            value: g.id,
            name: n > 1 ? `${g.name} (${n} Gemeinden)` : g.name,
            stadt: stadtBySlug[slug] || "",
            count: gremCountsCtx.get(gremKey(slug, g.name)) ?? 0,
          });
      }
    }
    return list;
  }, [gremien, staedte, slugsByStadt, stadtBySlug, countsBySlug, gremCountsCtx]);

  // Suchvorschläge über der Trefferliste (Navigationssuchen). Die Regeln
  // liegen in lib/vorlagen-sprung.ts und lib/gremien-vorschlag.ts; hier wird
  // nur aus dem Bestand gespeist, den der Explorer ohnehin hat (Gebiet bzw.
  // gewählte Kommunen) — kein neues Indexfeld, keine Anfrage.
  //
  // 1. Die Eingabe ist eine Vorlagennummer, die es im Bestand exakt gibt.
  const nummernIndex = useMemo(() => baueNummernIndex(data), [data]);
  const sprungVorlagen = useMemo(() => vorlagenZurNummer(nummernIndex, q), [nummernIndex, q]);
  // 2. Die Eingabe nennt ein Gremium. Kandidaten sind die Gremien der Kommunen,
  //    die der Explorer gerade zeigt, samt ihrer Vorlagenzahl als Rangfolge.
  const gremienKandidaten = useMemo<GremiumKandidat[]>(() => {
    const slugs = staedte.size
      ? [...new Set([...staedte].flatMap((st) => slugsByStadt[st] || []))]
      : Object.keys(countsBySlug);
    const out: GremiumKandidat[] = [];
    for (const slug of slugs) {
      const counts = countsBySlug[slug];
      for (const g of gremien[slug] || []) {
        out.push({
          gremium: g,
          slug,
          // Im Amtsportal die Mitgliedsgemeinde: sie unterscheidet die 13
          // gleichnamigen Gemeindevertretungen und steht im Vorschlag dabei.
          kommune: g.kommune || stadtBySlug[slug] || slug,
          vorlagen: counts?.get(normalizeGremiumName(g.name)) ?? 0,
        });
      }
    }
    return out;
  }, [staedte, slugsByStadt, countsBySlug, gremien, stadtBySlug]);
  const gremienVorschlag = useMemo(() => {
    // Eine Vorlagennummer ist nie zugleich ein Gremienname.
    if (sprungVorlagen.length) return { vorschlaege: [], weitere: 0 };
    const r = gremienVorschlaege(q, gremienKandidaten);
    return {
      weitere: r.weitere,
      vorschlaege: r.vorschlaege.map((v) => {
        const g = gremiumById.get(v.gremium.id);
        // Die nächste Sitzung mit derselben Zuordnung wie im Steckbrief; im
        // Amtsportal nur die der eigenen Mitgliedsgemeinde.
        const naechste = g
          ? naechsteSitzung(
              sitzungenDesGremiums(sitzungen, g, lookupBySlug, { mfrom: "", mto: "" }, heute)
                .filter((s) => !g.kommune || s.kommune === g.kommune),
              heute,
            )
          : null;
        return { ...v, naechste };
      }),
    };
  }, [sprungVorlagen, q, gremienKandidaten, gremiumById, sitzungen, lookupBySlug, heute]);

  // Gewaehltes Gremium verwerfen, wenn es zu keiner gewählten Kommune gehoert
  // oder die Id unbekannt ist. Ein gueltiges Gremium OHNE aktuelle Vorlage bleibt
  // erhalten (Entscheidung bewusst unabhaengig von der Trefferzahl) — sonst
  // verloere ein geteilter Link seinen Filter, sobald dessen Vorlagen aus dem
  // rollierenden Zeitfenster gefallen sind.
  useEffect(() => {
    if (
      gremiumId &&
      !keepGremiumFilter(gremiumId, staedte, stadtBySlug, (id) =>
        gremiumById.has(id)
      )
    )
      setGremiumId("");
  }, [gremiumId, staedte, stadtBySlug, gremiumById]);

  // Gewaehlte Einzelgemeinden verwerfen, deren Samtgemeinde nicht (mehr) im
  // Stadt-Filter steht — sonst wirkte eine unsichtbare Verfeinerung weiter, deren
  // Unter-Chip-Zeile gar nicht mehr angezeigt wird. Der hydrated-Gate ist Pflicht:
  // ohne ihn liefe dieser Effect schon beim Mount (mit noch leerem staedte-Snapshot,
  // aber via funktionalem Updater bereits gefuelltem gemeinden) und wuerde die aus
  // einem geteilten Link (?stadt=…&gemeinde=…) frisch gesetzte Gemeinde-Auswahl
  // sofort wieder loeschen. Gleiches Muster wie der URL-Sync-Write-Effect.
  useEffect(() => {
    if (!hydrated) return;
    setGemeinden((prev) => {
      if (!prev.size) return prev;
      const next = new Set<string>();
      for (const m of prev) {
        const t = aufschluesselung.samtgemeindeOf(m);
        if (t && staedte.has(t)) next.add(m);
      }
      return next.size === prev.size ? prev : next;
    });
  }, [hydrated, staedte, aufschluesselung]);

  // Nur noch die FILTERUNG. Die Reihenfolge entsteht erst in `gruppen` — sie
  // muss Vorlagen und Sitzungsunterlagen gemeinsam ordnen, und die Regel dafür
  // liegt in lib/treffer-gruppen/lib/sortierung. `filtered` bleibt als
  // ungeordnete Vorlagenmenge für Facettenzahlen und den Gremien-Steckbrief.
  const filtered = useMemo(() => {
    const checks = Object.values(preds);
    return data.filter((d) => checks.every((p) => p(d)));
  }, [data, preds]);

  // „Relevanz" lebt vom bm25-Rang des Such-Service. Ohne Suchbegriff gibt es
  // keinen — die Auswahl faellt dann sichtbar auf den Standard zurueck, statt
  // eine Reihenfolge zu behaupten, die niemand herstellt. Betrifft auch einen
  // geteilten Link `?sort=relevanz` ohne `q`.
  useEffect(() => {
    if (!q.trim() && sort === "relevanz") setSort(SORT_DEFAULT);
  }, [q, sort]);

  function toggle(
    set: Set<string>,
    value: string,
    setter: (s: Set<string>) => void,
    filter: FilterArt,
  ) {
    const next = new Set(set);
    if (next.has(value)) next.delete(value); else next.add(value);
    setter(next);
    // Deckt Vorlagenart-/Gemeinde-/Abstimmungs-/Sitzungsdok-Pillen ab (alle
    // routen hierdurch). Selects + Datepicker feuern separat.
    meldeFilter(filter);
  }
  function reset() {
    setQ(""); setStaedte(new Set()); setGemeinden(new Set()); setArten(new Set());
    setSdok(new Set());
    setStatusSel(new Set()); setMehrheitSel(new Set());
    setDst(""); setGremiumId(""); setMfrom(""); setMto(""); setSort("date_desc");
    setOcr(false);
  }
  // Zeitraum-Pille: setzt die tagesgenaue Untergrenze und oeffnet die Obergrenze
  // ("bis heute"); erneuter Klick auf die aktive Pille hebt den Filter wieder auf.
  function applyPreset(from: string) {
    if (mfrom === from) { setMfrom(""); return; }
    setMfrom(from); setMto("");
  }

  // Die Sitzungsunterlagen der Trefferliste, zwei exklusive Modi:
  // - Suchmodus (q gesetzt): beste FTS-Treffer pro Sitzung (mit Snippet).
  //   Vorlagen-Filter ohne Sitzungs-Analogon (Art/Dienststelle/OCR)
  //   blenden die Sektion aus — AUSSER eine Doktyp-Pille ist aktiv (die aus-
  //   drueckliche Nutzerentscheidung sticht die Heuristik). Gremium matcht als
  //   echtes Praedikat ueber den Gremiennamen (statt wie frueher auszublenden).
  //   Die Gemeinde-Verfeinerung greift hier NICHT (Hit traegt kein kommune-Feld,
  //   bekannte FTS-Schema-Luecke) — im Browse-Modus greift sie.
  // - Browse-Modus (q leer, >=1 Doktyp-Pille aktiv): alle Sitzungsdokumente aus
  //   sitzungen.json (ohne Snippet). Ohne Pille keine Sitzungsunterlagen.
  //
  // Sortiert wird hier NICHT mehr: die Reihenfolge entsteht gemeinsam mit den
  // Vorlagen in `gruppen`. Der bm25-Rang reist als `rang` im Eintrag mit, das
  // Freigabedatum des Browse-Modus erstmals als `datum` (sitzungsDokToHit
  // verliert es unterwegs).
  const sitzungTreffer = useMemo<TrefferEintrag<ExplorerNutzlast>[]>(() => {
    if (q.trim()) {
      if (!sdok.size && (arten.size || dst || ocr)) return [];
      const selSlugs = new Set([...staedte].flatMap((f) => slugsByStadt[f] || []));
      return [...ftSitzungen.values()]
        .filter(
          (h) =>
            // GEBIETSGRENZE: Diese Treffer kommen roh aus dem Such-Service, der
            // keine Gebiete kennt — anders als die Vorlagen-Treffer, die über
            // `data` laufen und die Grenze dort schon hinter sich haben. Ohne
            // diese Zeile stünden Sitzungsunterlagen aus einem fremden Gebiet
            // in der Trefferliste, sobald niemand eine Kommune gewählt hat.
            gebietFuerFacette(stadtFacet({ slug: h.slug, stadt: h.stadt })) === region &&
            (!selSlugs.size || (h.slug != null && selSlugs.has(h.slug))) &&
            inDateRange(h.sitzungsdatum, mfrom, mto) &&
            (!selectedGremium ||
              beratungenIncludeGremium([h.gremium], selectedGremium)) &&
            (!sdok.size || sdok.has(doktypBucket(h.rolle)))
        )
        .map((h) => ausHit<ExplorerNutzlast>(h, { typ: "sitzung", hit: h }));
    }
    if (!sdok.size) return [];
    const checks = Object.values(sdokPreds);
    return sitzungsDokFlat
      .filter((r) => checks.every((p) => p(r)))
      .map((d) => ausSitzungsDok<ExplorerNutzlast>(d, { typ: "sitzung", hit: sitzungsDokToHit(d) }));
  }, [q, arten, dst, ocr, sdok, staedte, slugsByStadt, ftSitzungen, mfrom, mto, selectedGremium, sitzungsDokFlat, sdokPreds, region]);

  // EINE Trefferliste aus beiden Familien. Die Unterscheidung „Protokolle &
  // Sitzungsunterlagen" gegen „Vorlagen" als Ueberschrift ist damit weg —
  // Vorlagen SIND Sitzungsunterlagen, die Trennung war nie verstaendlich. Was
  // die Karten unterscheidet, sagt jetzt die Gruppenueberschrift (die Art).
  const eintraege = useMemo<TrefferEintrag<ExplorerNutzlast>[]>(() => {
    const query = q.trim().toLowerCase();
    return [
      ...filtered.map((v) =>
        ausVorlage<ExplorerNutzlast>(v, { typ: "vorlage", v }, {
          // Metadaten-Treffer (Titel/Nummer/Stadt) stehen weiter vor reinen
          // Volltext-Treffern — bisher sortierte das `filtered` selbst.
          vorrang: searchTier(v, query),
          rang: ftHits.get(vorlageKey(v.slug, v.vorlagennummer))?.rank ?? null,
        })
      ),
      ...sitzungTreffer,
    ];
  }, [filtered, sitzungTreffer, ftHits, q]);

  const gruppen = useMemo(() => gruppiere(eintraege, sort), [eintraege, sort]);
  const familien = useMemo(() => zaehleFamilien(eintraege), [eintraege]);

  // Kopfzahl: die SUMME beider Familien — der Nutzer sieht sie in einer Liste.
  // Regel liegt rein/testbar in lib/result-counts.ts. Bewusst die UNGEKAPPTE
  // Menge — die Ueberlauf-Hinweise ("… und X weitere") sagen den Rest.
  const kopfCounts = resultCounts(familien.vorlagen, familien.sitzungen, Boolean(q.trim()));
  // Ist irgendein Filter gesetzt? Steuert „zurücksetzen“ in der Filterleiste.
  const filterAktiv = Boolean(
    q.trim() || staedte.size || gemeinden.size || arten.size || sdok.size ||
    statusSel.size || mehrheitSel.size || dst || gremiumId || mfrom || mto || ocr,
  );

  // Der Feedback-Knopf sitzt jetzt in der gemeinsamen Kopfleiste. Damit die
  // Debug-Mail trotzdem den vollen Ansichts-Kontext trägt (aktive Filter,
  // teilbarer Link, Trefferzahlen), meldet der Explorer ihn an die Schale —
  // andere Bereiche melden nichts und bekommen den schlanken Standard.
  useEffect(() => {
    meldeFeedbackKontext(() => ({
      filters: describeFilters(
        {
          q,
          staedte: [...staedte],
          gemeinden: [...gemeinden],
          arten: [...arten],
          sdok: [...sdok],
          status: [...statusSel],
          mehrheit: [...mehrheitSel],
          dst,
          gremiumId,
          mfrom,
          mto,
          sort,
          ocr,
        },
        { gremiumLabel: selectedGremium?.name }
      ),
      // window.location.href spiegelt bereits den Filterzustand (replaceState).
      shareUrl: window.location.href,
      counts: {
        shown: filtered.length,
        total: data.length,
        sitzungen: familien.sitzungen,
      },
    }));
    return () => meldeFeedbackKontext(null);
  }, [
    meldeFeedbackKontext, q, staedte, gemeinden, arten, sdok, statusSel,
    mehrheitSel, dst, gremiumId, mfrom, mto, sort, ocr, selectedGremium,
    filtered.length, data.length, familien.sitzungen,
  ]);

  return (
    <>
      {/* Ergebnis-Kopf. Die Marke, die Bereichs-Navigation, Anmeldung,
          „Was ist neu?" und Feedback sind in die gemeinsame Kopfleiste
          gewandert (app/components/AppHeader.tsx) — hier steht nur noch, was
          wirklich zum Explorer gehört: wie viel gerade zu sehen ist. */}
      <div className="exp-kopf">
        <div className="exp-kopf-titel">
          <h1>Explorer</h1>
          <span className="exp-kopf-stand">
            Stand: {stand} · stündlich aktualisiert
          </span>
        </div>
        <div className="stats">
          <div className="stat">
            <div className="n">{kopfCounts.zahl}</div>
            <div className="l">{kopfCounts.label}</div>
          </div>
          <div className="stat">
            <div className="n">{data.length.toLocaleString("de-DE")}</div>
            <div className="l">Vorlagen gesamt</div>
          </div>
          <div className="stat">
            <div className="n">{kommunenCount}</div>
            <div className="l">{kommunenCount === 1 ? "Kommune" : "Kommunen"}</div>
          </div>
          {promptLoopUi && promptLoopUrl && (
            <a className="btn btn-sm prompt-loop-btn" href={promptLoopUrl} target="_blank" rel="noopener">
              <Repeat className="ic" aria-hidden="true" />
              Prompt Optimization Loop
              <ExternalLink className="ic" aria-hidden="true" />
            </a>
          )}
        </div>
      </div>

      {/* Die Filter stehen seit 2026-09-25 als klebende Zeile über der
          Trefferliste statt in einer Seitenleiste (Entwurf:
          mockups/explorer-filter-oben-varianten.html, Variante A). Jede
          Rubrik ist ein Knopf mit Aufklapp-Fenster (FilterAufklapper); ein
          gesetzter Filter nennt seinen Wert am Knopf, damit die Einschränkung
          auch weit unten in der Liste sichtbar bleibt. Der Inhalt der Fenster
          ist der der früheren Spalte. */}
      <div className="fl-anker" aria-hidden="true" />
      <div className="fl-zone" ref={filterZoneRef}>
        <div className="fl-leiste">
          <label className="fl-suche" title="Durchsucht Titel, Vorlagennummer und den PDF-Volltext (inkl. Anlagen).">
            <Search className="ic" aria-hidden="true" />
            <input
              placeholder="Suche in Titel und PDF-Volltext …"
              aria-label="Suche in Titel, Vorlagennummer und PDF-Volltext"
              autoComplete="off"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              // Enter und Verlassen des Feldes schließen den Begriff fürs
              // Such-Protokoll ab (sonst nach 2 s Ruhe, s. such-melder.ts).
              onKeyDown={(e) => { if (e.key === "Enter") suchMelder.bestaetigen(); }}
              onBlur={() => suchMelder.abschliessen()}
            />
            {ftSearching && <span className="vt-hint" role="status">suche…</span>}
          </label>

          <FilterAufklapper
            label="Kommunen"
            aktiv={eingrenzung.eingegrenzt || gemeinden.size > 0 || linkAusserhalb}
            wert={
              linkAusserhalb
                ? "aus dem Link"
                : eingrenzung.aktiv === 1 && staedte.size === 1
                  ? [...staedte][0]
                  : `${eingrenzung.aktiv} von ${gebietChips.length}`
            }
            offen={offenerFilter === "stadt"}
            onUmschalten={() => umschalteFilter("stadt")}
            onSchliessen={schliesseFilter}
            onZuruecksetzen={() => setzeRubrikZurueck("stadt", () => {
              setStaedte(new Set());
              setGemeinden(new Set());
            })}
            breit
            kopfRechts={
              // Als Gast (fremdes Gebiet über einen Link) kein Weg ins eigene
              // Gebiet von hier: dafür steht das Band über der Seite.
              gast ? undefined : (
                <KommunenVisibility
                  allStaedte={allStaedte}
                  mitgliederVon={aufschluesselung.membersOf}
                  gebiet={gebiet}
                  onOeffnen={() => oeffneGebiet("explorer-auge")}
                  loginConfigured={loginConfigured}
                />
              )
            }
          >
            {/* Oben das GEBIET als Zusammenfassung samt Weg ins Modal, darunter
                die Chips für die LAUFENDE Suche (s. lib/kommunen-eingrenzung). */}
            {!gast && <div className="geb-karte">
              <div className="geb-karte-kopf">
                <span className="geb-karte-titel">Dein Gebiet</span>
                <button
                  type="button"
                  className="geb-aendern"
                  onClick={() => oeffneGebiet("explorer-zeile")}
                >
                  ändern
                </button>
              </div>
              {/* „Städte und Samtgemeinden", nicht „Kommunen": Das ist die
                  Auswahl-Ebene des Gebiets — im Kopf der Seite steht die Zahl
                  der Kommunen DARIN. */}
              <div className="geb-karte-sub">
                <b>{gebietChips.length}</b> {staedteWort(gebietChips.length)}
              </div>
            </div>}

            {eingrenzung.eingegrenzt ? (
              <div className="eingrenz-status" role="status">
                <span>
                  Diese Suche: <b>{eingrenzung.aktiv}</b> von {gebietChips.length}{" "}
                  {staedteWort(gebietChips.length, "dativ")}
                </span>
              </div>
            ) : (
              <p className="fl-hinweis">Für diese Suche eingrenzen:</p>
            )}

            <KommunenChips
              chips={gebietChips}
              anzahl={(s) => stadtCountsCtx.get(s) ?? 0}
              // Ohne stadt-Parameter sind alle Chips des Gebiets aktiv; sobald
              // einer abgewählt ist, trägt der Parameter die aktive Menge.
              istAktiv={(s) => staedte.size === 0 || staedte.has(s)}
              membersOf={mitgliederImGebiet}
              onUmschalten={waehleKommuneTemporaer}
            />

            {/* Optionale Einzelgemeinde-Verfeinerung: nur für gewählte
                Samtgemeinden eine eingerückte Unter-Chip-Zeile. Keine Auswahl
                = ganze Samtgemeinde. */}
            {STAEDTE.filter(
              (s) => staedte.has(s) && aufschluesselung.isSamtgemeinde(s),
            ).map((sg) => (
              <div className="subchips" key={sg}>
                <span className="subchips-label">{unterChipUeberschrift(sg)}:</span>
                {/* Für sich ausgeblendete Gemeinden gehören hier nicht hin: Sie
                    stünden sonst mit „0" da und läsen sich wie „keine Dokumente"
                    statt wie „nicht in deinem Gebiet". */}
                {aufschluesselung
                  .membersOf(sg)
                  .filter((m) => istImGebietAuswahl(sg, m, grundmenge))
                  .map((m) => {
                  const n = gemeindeCountsCtx.get(m) ?? 0;
                  const active = gemeinden.has(m);
                  return (
                    <button
                      key={m}
                      className={`chip chip-sub${n === 0 && !active ? " is-empty" : ""}`}
                      aria-pressed={active}
                      disabled={n === 0 && !active}
                      onClick={() => {
                        addBreadcrumb("action", "gemeinde-filter", {
                          samtgemeinde: sg,
                          gemeinde: m,
                          an: !active,
                        });
                        toggle(gemeinden, m, setGemeinden, "gemeinde");
                      }}
                    >
                      {memberDisplayIn(sg, m)} <span className="cnt">{n}</span>
                    </button>
                  );
                })}
              </div>
            ))}
          </FilterAufklapper>

          <FilterAufklapper
            label="Zeitraum"
            aktiv={!!(mfrom || mto)}
            wert={zeitraumKurz(mfrom, mto, new Date())}
            offen={offenerFilter === "zeit"}
            onUmschalten={() => umschalteFilter("zeit")}
            onSchliessen={schliesseFilter}
            onZuruecksetzen={() => setzeRubrikZurueck("zeit", () => { setMfrom(""); setMto(""); })}
          >
            {(() => {
              const activeKey = activePreset(mfrom, mto, new Date());
              return (
                <div className="chips" style={{ marginBottom: 10 }}>
                  <button
                    className="chip"
                    aria-pressed={activeKey === "all"}
                    onClick={() => { setMfrom(""); setMto(""); meldeFilter("zeitraum"); }}
                  >
                    Alle
                  </button>
                  {RANGE_PRESETS.map((p) => (
                    <button
                      key={p.key}
                      className="chip"
                      aria-pressed={activeKey === p.key}
                      onClick={() => {
                        addBreadcrumb("action", "zeitraum-pille", { pille: p.key });
                        applyPreset(presetFrom(p, new Date()));
                        meldeFilter("zeitraum");
                      }}
                    >
                      {p.label}
                    </button>
                  ))}
                </div>
              );
            })()}
            <p className="fl-hinweis">oder Monate wählen</p>
            <div className="row2">
              <select
                className="fld"
                value={mfrom.slice(0, 7)}
                onChange={(e) => { setMfrom(e.target.value); meldeFilter("zeitraum"); }}
              >
                <option value="">ab Beginn</option>
                {monateZurAuswahl(months, mfrom, mto).map((m) => (
                  <option key={m} value={m} disabled={monatGesperrt(m, "von", mfrom, mto)}>
                    {fmtMonth(m)}
                  </option>
                ))}
              </select>
              <select
                className="fld"
                value={mto.slice(0, 7)}
                onChange={(e) => { setMto(e.target.value); meldeFilter("zeitraum"); }}
              >
                <option value="">bis heute</option>
                {monateZurAuswahl(months, mfrom, mto).map((m) => (
                  <option key={m} value={m} disabled={monatGesperrt(m, "bis", mfrom, mto)}>
                    {fmtMonth(m)}
                  </option>
                ))}
              </select>
            </div>
            <DateRangePicker
              mfrom={mfrom}
              mto={mto}
              onChange={(from, to) => { setMfrom(from); setMto(to); meldeFilter("zeitraum"); }}
            />
          </FilterAufklapper>

          <FilterAufklapper
            label="Vorlagenart"
            aktiv={arten.size > 0}
            wert={mitMehr([...arten])}
            offen={offenerFilter === "art"}
            onUmschalten={() => umschalteFilter("art")}
            onSchliessen={schliesseFilter}
            onZuruecksetzen={() => setzeRubrikZurueck("art", () => setArten(new Set()))}
            breit
          >
            <div className="chips">
              {ARTEN.map((name) => {
                const n = artCountsCtx.get(name) ?? 0;
                const active = arten.has(name);
                return (
                  <button
                    key={name}
                    className={`chip${n === 0 && !active ? " is-empty" : ""}`}
                    aria-pressed={active}
                    disabled={n === 0 && !active}
                    // Dieselbe Erklärung wie am Gruppenkopf; bei den meisten Arten undefined.
                    title={artErklaerung(name)}
                    onClick={() => toggle(arten, name, setArten, "vorlagenart")}
                  >
                    {name} <span className="cnt">{n}</span>
                  </button>
                );
              })}
            </div>
          </FilterAufklapper>

          {statusVerfuegbar && (() => {
            // Zweistufig (lib/beschluss-gruppen): erst „offen“ / „entschieden“,
            // nach der Wahl einer Gruppe deren einzelne Stände. Die Gruppenwahl
            // steckt im bestehenden `status`-Parameter, Alt-Links bleiben gültig.
            const stand = gruppenStand(statusSel);
            const gruppenZahl = (g: "offen" | "entschieden") =>
              GRUPPEN_WERTE[g].reduce((s, w) => s + (statusCountsCtx.get(w) ?? 0), 0);
            const feinChips = (g: "offen" | "entschieden") =>
              GRUPPEN_WERTE[g].map((wert) => {
                const n = statusCountsCtx.get(wert) ?? 0;
                // Ganz gewählte Gruppe: kein Feinwert gedrückt, es gelten alle.
                const active = stand[g].eingegrenzt && statusSel.has(wert);
                return (
                  <button
                    key={wert}
                    className={`chip chip-sub${n === 0 && !active ? " is-empty" : ""}`}
                    aria-pressed={active}
                    disabled={n === 0 && !active}
                    onClick={() => {
                      addBreadcrumb("action", "beschluss-status-filter", { ergebnis: wert, an: !active });
                      setStatusSel(toggleFein(statusSel, wert));
                      meldeFilter("beschluss");
                    }}
                  >
                    {ERGEBNIS_LABEL[wert]} <span className="cnt">{n}</span>
                  </button>
                );
              });
            return (
              <FilterAufklapper
                label="Beschluss"
                zusatz="automatisch aus den Protokollen"
                aktiv={statusSel.size > 0 || mehrheitSel.size > 0}
                wert={[
                  beschlussKurz(statusSel),
                  mitMehr([...mehrheitSel].map((m) => MEHRHEIT_LABEL[m] ?? m)),
                ].filter(Boolean).join(", ")}
                offen={offenerFilter === "status"}
                onUmschalten={() => umschalteFilter("status")}
                onSchliessen={schliesseFilter}
                onZuruecksetzen={() => setzeRubrikZurueck("status", () => { setStatusSel(new Set()); setMehrheitSel(new Set()); })}
                breit
              >
                <div className="chips">
                  {(["offen", "entschieden"] as const).map((g) => {
                    const n = gruppenZahl(g);
                    const an = stand[g].aktiv;
                    return (
                      <button
                        key={g}
                        className={`chip chip-stufe${n === 0 && !an ? " is-empty" : ""}`}
                        aria-pressed={an}
                        aria-expanded={an}
                        disabled={n === 0 && !an}
                        onClick={() => {
                          addBreadcrumb("action", "beschluss-gruppe-filter", { gruppe: g, an: !an });
                          setStatusSel(toggleGruppe(statusSel, g));
                          // Ohne „entschieden“ hat die Abstimmung keinen Halt mehr.
                          if (g === "entschieden" && an) setMehrheitSel(new Set());
                          meldeFilter("beschluss");
                        }}
                      >
                        {g} <span className="cnt">{n}</span>
                        <ChevronDown className="ic caret" aria-hidden="true" />
                      </button>
                    );
                  })}
                </div>
                {stand.offen.aktiv && (
                  <div className="subchips">
                    <span className="subchips-label">offen, genauer:</span>
                    {feinChips("offen")}
                    {!stand.offen.eingegrenzt && (
                      <span className="subchips-hint">ohne Auswahl: alle offenen</span>
                    )}
                  </div>
                )}
                {stand.entschieden.aktiv && (
                  <div className="subchips">
                    <span className="subchips-label">entschieden, genauer:</span>
                    {feinChips("entschieden")}
                    {!stand.entschieden.eingegrenzt && (
                      <span className="subchips-hint">ohne Auswahl: alle entschiedenen</span>
                    )}
                  </div>
                )}
                {(stand.entschieden.aktiv || mehrheitSel.size > 0) && (
                  <div className="subchips">
                    <span className="subchips-label">Abstimmung:</span>
                    {MEHRHEIT_REIHENFOLGE.map((wert) => {
                      const n = mehrheitCountsCtx.get(wert) ?? 0;
                      const active = mehrheitSel.has(wert);
                      return (
                        <button
                          key={wert}
                          className={`chip chip-sub${n === 0 && !active ? " is-empty" : ""}`}
                          aria-pressed={active}
                          disabled={n === 0 && !active}
                          onClick={() => {
                            addBreadcrumb("action", "beschluss-abstimmung-filter", {
                              mehrheit: wert,
                              an: !active,
                            });
                            toggle(mehrheitSel, wert, setMehrheitSel, "abstimmung");
                          }}
                        >
                          {MEHRHEIT_LABEL[wert]} <span className="cnt">{n}</span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </FilterAufklapper>
            );
          })()}

          {SDOK_TYPES.length > 0 && (
            <FilterAufklapper
              label="Sitzungsdokumente"
              aktiv={sdok.size > 0}
              wert={mitMehr([...sdok].map((b) => DOKTYP_LABEL[b] ?? b))}
              offen={offenerFilter === "sdok"}
              onUmschalten={() => umschalteFilter("sdok")}
              onSchliessen={schliesseFilter}
              onZuruecksetzen={() => setzeRubrikZurueck("sdok", () => setSdok(new Set()))}
              rechtsbuendig
            >
              <div className="chips">
                {SDOK_TYPES.map((b) => {
                  const n = sdokCountsCtx.get(b) ?? 0;
                  const active = sdok.has(b);
                  return (
                    <button
                      key={b}
                      className={`chip${n === 0 && !active ? " is-empty" : ""}`}
                      aria-pressed={active}
                      disabled={n === 0 && !active}
                      onClick={() => {
                        addBreadcrumb("action", "sitzungsdok-filter", {
                          doktyp: b,
                          an: !active,
                        });
                        toggle(sdok, b, setSdok, "doktyp");
                      }}
                    >
                      {DOKTYP_LABEL[b]} <span className="cnt">{n}</span>
                    </button>
                  );
                })}
              </div>
            </FilterAufklapper>
          )}

          {(gremiumOptions.length > 0 || selectedGremium) && (
            <FilterAufklapper
              label="Gremium"
              zusatz="Stammdaten"
              aktiv={!!gremiumId}
              wert={selectedGremium?.name}
              offen={offenerFilter === "gremium"}
              onUmschalten={() => umschalteFilter("gremium")}
              onSchliessen={schliesseFilter}
              onZuruecksetzen={() => setzeRubrikZurueck("gremium", () => setGremiumId(""))}
              rechtsbuendig
            >
              <SuchListe
                // Aktives (z.B. geteiltes) Gremium ohne aktuelle Vorlage trotzdem
                // zeigen, damit die Liste den Filter widerspiegelt.
                optionen={
                  selectedGremium && !gremiumOptions.some((o) => o.value === gremiumId)
                    ? [
                        ...gremiumOptions,
                        {
                          value: gremiumId,
                          name: selectedGremium.name,
                          stadt: stadtBySlug[gremiumId.split(":")[0]] || "",
                          count: 0,
                        },
                      ]
                    : gremiumOptions
                }
                gewaehlt={gremiumId}
                onWaehlen={(v) => {
                  addBreadcrumb("action", "gremium-filter", { gremium: v });
                  setGremiumId(v);
                  meldeFilter("gremium");
                  schliesseFilter();
                }}
                alleLabel="Alle Gremien"
                platzhalter="Gremium oder Kommune suchen …"
              />
            </FilterAufklapper>
          )}

          <FilterAufklapper
            label="Dienststelle"
            aktiv={!!dst}
            wert={dst}
            offen={offenerFilter === "dst"}
            onUmschalten={() => umschalteFilter("dst")}
            onSchliessen={schliesseFilter}
            onZuruecksetzen={() => setzeRubrikZurueck("dst", () => setDst(""))}
            rechtsbuendig
          >
            <SuchListe
              // Aktive (z.B. geteilte) Dienststelle ohne aktuelle Treffer trotzdem
              // zeigen, damit die Liste den Filter nicht leer erscheinen lässt.
              optionen={
                dst && !dstOptions.some((o) => o.value === dst)
                  ? [...dstOptions, { value: dst, name: dst, stadt: "", count: 0 }]
                  : dstOptions
              }
              gewaehlt={dst}
              onWaehlen={(v) => {
                addBreadcrumb("action", "dienststelle-filter", { dienststelle: v });
                setDst(v);
                meldeFilter("dienststelle");
                schliesseFilter();
              }}
              alleLabel="Alle Dienststellen"
              platzhalter="Dienststelle oder Kommune suchen …"
            />
          </FilterAufklapper>

          <div className="fl-rest">
            <span className="fl-zahl">
              <b>{kopfCounts.zahl}</b> {kopfCounts.label}
            </span>
            {filterAktiv && (
              <button type="button" className="fl-link" onClick={reset}>
                zurücksetzen
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="exp-layout" ref={expLayoutRef}>
        <main>
          {linkAusserhalb && (
            <div className="geb-fremd" role="status">
              Dieser Link zeigt Kommunen außerhalb deines Gebiets.
              <button
                type="button"
                className="geb-fremd-btn"
                onClick={() => {
                  addBreadcrumb("action", "explorer-gebiet-zuruecksetzen", {});
                  setStaedte(new Set());
                }}
              >
                auf mein Gebiet zurücksetzen
              </button>
            </div>
          )}
          <SuchVorschlaege
            vorlagen={sprungVorlagen}
            gremien={gremienVorschlag.vorschlaege}
            weitere={gremienVorschlag.weitere}
            onKlick={(ziel, kommune) => {
              addBreadcrumb("action", "explorer-suchvorschlag", { ziel, kommune });
              suchMelder.abschliessen();
              meldeSuchVorschlag(ziel, kommune);
            }}
          />
          {ftError && (
            <p className="vt-hint vt-hint-err" role="status">
              PDF-Volltextsuche gerade nicht verfügbar. Es wird nur in Titel,
              Nummer und Stadt gesucht.
            </p>
          )}
          {!ftError && moreState(ftTruncated, ftLimit, FT_MAX) === "loadmore" && (
            <p className="vt-note vt-more">
              Es werden nur die relevantesten Volltext-Treffer angezeigt.{" "}
              <button
                type="button"
                className="vt-more-btn"
                disabled={ftSearching}
                onClick={() => {
                  const next = Math.min(ftLimit + FT_PAGE, FT_MAX);
                  addBreadcrumb("action", "volltext-mehr-laden", { limit: next });
                  setFtLimit(next);
                }}
              >
                Mehr laden
              </button>
            </p>
          )}
          {!ftError && moreState(ftTruncated, ftLimit, FT_MAX) === "refine" && (
            <p className="vt-note vt-more">
              Es gibt weitere Volltext-Treffer. Filter verfeinern, um alle zu sehen.
            </p>
          )}
          {SHOW_OCR_FILTER && (
            <label className="vt-toggle">
              <input
                type="checkbox"
                checked={ocr}
                onChange={(e) => setOcr(e.target.checked)}
              />
              <span>Nur per OCR durchsuchbar gemachte Dokumente</span>
            </label>
          )}
          {/* Seit dem Zeit-Split (s. lib/explorer-archiv) ist diese Zeile der
              EINZIGE Ort, an dem jemand erfährt, dass die Trefferzahl über dem
              Aktuell-Fenster steht und nicht über dem ganzen Bestand. BEIDE
              Monatsangaben kommen aus den Daten — der Anfang des Bestands aus
              `months` (inkl. der noch nicht geladenen Archiv-Monate), der
              Anfang des Fensters aus dem `schnitt` der Aktuell-Datei. Hier
              stand bis zum 2026-09-16 „die letzten 12 Monate" als fester Text;
              er log ab dem Tag, an dem die Pipeline das Fenster auf 6 Monate
              stellte. Eine Zahl, die woanders gepflegt wird, gehört nicht in
              diesen Satz. */}
          {(() => {
            const h = archivHinweis(archivInfo ?? [], archiv.status);
            const seit = months[0] ? fmtMonth(months[0]) : null;
            const abMonat = schnittMonat(schnitt);
            return (
              <p className="vt-note archiv-note">
                {seit && <>Erfasst sind Dokumente seit {seit}.</>}
                {h.art === "ladbar" && h.von && h.bis && (
                  <>
                    {abMonat && <>{" "}Angezeigt sind zunächst die Vorlagen ab {fmtMonth(abMonat)}.</>}{" "}
                    <button
                      type="button"
                      className="vt-more-btn"
                      onClick={() => {
                        setArchivGewuenscht(true);
                        trackFeature("archiv_geladen");
                      }}
                    >
                      Archiv {fmtMonth(h.von)} – {fmtMonth(h.bis)} laden
                      {" "}({h.anzahl.toLocaleString("de-DE")} Vorlagen)
                    </button>
                  </>
                )}
                {h.art === "laedt" && <> Archiv wird geladen …</>}
                {h.art === "geladen" && <> Das Archiv ist geladen.</>}
                {h.art === "fehler" && (
                  <>
                    {" "}Das Archiv konnte nicht geladen werden.{" "}
                    <button
                      type="button"
                      className="vt-more-btn"
                      onClick={archivLaden}
                    >
                      Erneut versuchen
                    </button>
                  </>
                )}
              </p>
            );
          })()}
          {selectedGremium && (
            <GremiumSteckbrief
              g={selectedGremium}
              matches={filtered.length}
              sitzungen={gremiumSitzungen}
              zeitraumGesetzt={!!(mfrom || mto)}
              abMonat={
                archiv.status !== "da" &&
                archivHinweis(archivInfo ?? [], archiv.status).art !== "keins" &&
                (!mfrom || (!!schnitt && mfrom < schnitt))
                  ? schnittMonat(schnitt)
                  : null
              }
              // Ohne Datum: der Steckbrief haengt am Gremien-FILTER,
              // nicht an einer datierten Station — es gibt hier keinen
              // Zeitpunkt, gegen den sich die Besetzung pruefen liesse.
              onOpen={() => setActiveGremium({ g: selectedGremium })}
            />
          )}
          {/* EINE Trefferliste, nach Art gruppiert, alle Gruppen zunaechst zu.
              Vorher standen hier zwei Sektionen mit getrennten Ueberschriften
              und einer Sortier-Auswahl, die nur auf die untere wirkte. */}
          <div className="bar">
            {/* "Gesamt:" erst ab zwei Gruppen. Die Kopfzahl steht unmittelbar
                ueber der ersten Gruppenzeile ("Beschlussvorlage 19 Treffer") und
                wurde ohne das Praefix als deren Wert gelesen — gemeldet als
                angebliche Zaehl-Abweichung zwischen Filterpille und Trefferliste,
                die es nicht gab: die Pille zeigt den Wert der Art, der Kopf die
                Summe ueber alle Arten. Bei genau einer Gruppe sind beide Zahlen
                ohnehin gleich, dort waere das Wort nur Ballast. */}
            <div className="count">
              {gruppen.length > 1 && "Gesamt: "}
              <b>{kopfCounts.zahl}</b> {kopfCounts.label}
              {gruppen.length > 0 && (
                <> in {gruppen.length} {gruppen.length === 1 ? "Gruppe" : "Gruppen"}</>
              )}
            </div>
            <SortAuswahl
              value={sort}
              sucheAktiv={Boolean(q.trim())}
              onChange={(s) => {
                setSort(s);
                addBreadcrumb("action", "explorer-sortierung", { sort: s });
                meldeFilter("sortierung");
              }}
            />
          </div>

          {/* Ein Klick in die Treffer schließt den Suchbegriff fürs Protokoll
              ab. `display:contents`: der Rahmen fängt nur den Klick, am
              Layout ändert er nichts. */}
          <div className="such-klickrahmen" onClickCapture={() => suchMelder.abschliessen()}>
          <TrefferGruppen
            gruppen={gruppen}
            leerText="Keine Treffer für diese Filter."
            karteKey={(e) => e.id}
            onToggle={(key, offen) =>
              addBreadcrumb("action", "explorer-gruppe", { gruppe: key, offen })
            }
            renderKarte={(e) =>
              e.nutzlast.typ === "vorlage" ? (
                <VorlageCard
                  d={e.nutzlast.v}
                  q={q}
                  col={cityColor(stadtFacet(e.nutzlast.v))}
                  stadtLabel={stadtFacet(e.nutzlast.v)}
                  lookup={lookupBySlug[e.nutzlast.v.slug] || EMPTY_LOOKUP}
                  sitzungsLookup={sitzungsLookup}
                  sitzungenIndex={sitzungenIndex}
                  heuteIso={heute}
                  onOpenGremium={(g, datum) => setActiveGremium({ g, datum })}
                  hit={ftHits.get(vorlageKey(e.nutzlast.v.slug, e.nutzlast.v.vorlagennummer))}
                  chips={
                    // Das Themen-Gate wirkt seit der ISR-Umstellung HIER, nicht
                    // mehr beim Laden in page.tsx: die vorgerenderte Seite kennt
                    // den Betrachter nicht, die Chips liegen also fuer alle im
                    // Payload. Ohne diese Bedingung saehen sie plötzlich alle.
                    themenUi ? alleChips?.[e.nutzlast.v.id] : undefined
                  }
                  summarySegments={alleSegments?.[e.nutzlast.v.id]}
                  beschluss={statusMap[e.nutzlast.v.id]}
                  session={session}
                />
              ) : (
                <SitzungCard
                  hit={e.nutzlast.hit}
                  q={q}
                  col={cityColor(e.nutzlast.hit.stadt || stadtBySlug[e.nutzlast.hit.slug || ""] || "")}
                  stadtLabel={e.nutzlast.hit.stadt || stadtBySlug[e.nutzlast.hit.slug || ""] || ""}
                />
              )
            }
          />
          </div>
        </main>
      </div>

      {activeGremium && (
        <GremiumPopover
          g={activeGremium.g}
          datum={activeGremium.datum}
          onClose={() => setActiveGremium(null)}
        />
      )}

      <BackToTop />
    </>
  );
}
