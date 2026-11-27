"use client";

import { useEffect, useMemo, useState, type ReactNode } from "react";
import { formatDatum } from "@/lib/format-date";
import { buildPdfHref } from "@/lib/pdf-nav";
import { stelleFuerLink } from "@/lib/fundstelle-sprung";
import { searchFulltext, warmupSearch, type Hit } from "@/lib/fulltext-worker";
import { isSitzungHit } from "@/lib/fulltext-search";
import { filtereNachKommunen, teileFunde } from "@/lib/fundstellen";
import { aktivesSegment, type FundSegment } from "@/lib/fundstellen-segment";
import {
  ausHit,
  dokumentLabel,
  gruppiere,
  type ArtAngabe,
} from "@/lib/treffer-gruppen";
import { type MetaKarte } from "@/lib/vorlagen-meta";
import { SortAuswahl, TrefferGruppen } from "@/app/components/TrefferGruppen";
import { type SortValue } from "@/lib/sortierung";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeFundstellenSegment } from "@/lib/analytics/oberflaeche-meldung";
import { reportError } from "@/lib/error-reporting/reporter";
import Snippet from "./Snippet";
import { ReiterSeite, useReiterMeldung } from "./DossierReiter";

// „Wo der Name im Volltext auftaucht" — der einzige Teil des Dossiers, der zur
// Laufzeit sucht. Deshalb eine Client-Component im ansonsten server-gerenderten
// PersonProfile: der Such-Service (Cloud Run, scale-to-zero) wird direkt aus dem
// Browser gefragt, wie im Explorer. Über eine Next-API-Route zu gehen brächte
// nichts als eine zweite Wartezeit.
//
// Der Abschnitt ist ein Reiter des Dossiers (DossierReiter); seine Trefferzahl
// meldet er der Reiterleiste selbst, weil nur er sie kennt.
//
// Die Treffer stehen hinter Klappmenüs, nach Art gruppiert und je Auswahl
// sortiert — dieselbe Regel und dieselbe Komponente wie die Trefferliste des
// Explorers (lib/treffer-gruppen, app/components/TrefferGruppen). Vorher war
// das eine flache, unsortierte Liste, die bei einem häufigen Nachnamen auf
// hundert Karten anwuchs.
//
// Drei Dinge, die man dem Code nicht ansieht:
// 1. Die Suche ist eine PRÄFIX-Suche (der Dienst hängt an jedes Wort ein
//    Sternchen an). „Meyer" trifft also auch „Meyerhoff". Das wird bewusst NICHT
//    weggefiltert — es ist die Suchsemantik der ganzen App —, sondern benannt.
// 2. Die Trennung Inhalt/Anwesenheit ist eine Heuristik (lib/fundstellen.ts) und
//    liegt manchmal daneben. Das Segment „In Anwesenheitslisten" sagt das offen. Sie bleibt
//    bewusst eine ZWEITE ACHSE neben den Art-Gruppen: die Art ist eine gesicherte
//    Indexangabe, die Anwesenheit eine Schätzung. Beides auf eine Ebene zu legen
//    würde den Vorbehalt verwischen und ihn in jede Gruppe tragen.
// 3. Ein Vorlagen-Treffer trägt weder Art noch Datum — die FTS-Tabelle hat diese
//    Spalten nicht. Beides kommt über /api/vorlagen-meta dazu (Join über die
//    PDF-URL). Fällt die Route aus, landen diese Treffer sichtbar in der Gruppe
//    „Vorlagen, Art nicht ermittelt", statt eine Art zu erfinden.

const LIMIT = 100;

// Nach Vorlagennummer oder Dienststelle zu sortieren ergibt hier nichts:
// Sitzungsunterlagen haben keine Nummer, und eine Dienststelle trägt der
// Treffer überhaupt nicht.
const SORT_ERLAUBT: readonly SortValue[] = ["relevanz", "date_desc", "date_asc"];

type Zustand = "laedt" | "fertig" | "fehler";

export function PersonFundstellen({
  nachname,
  kommunen,
}: {
  nachname: string;
  kommunen: string[];
}) {
  const [zustand, setZustand] = useState<Zustand>("laedt");
  const [funde, setFunde] = useState<Hit[]>([]);
  // null = noch nicht da bzw. nicht zu holen. Der Unterschied zu {} ist der
  // zwischen „wir haben nicht nachgesehen" und „nachgesehen, nichts gefunden" —
  // die Gruppierung macht daraus zwei verschiedene Gruppen.
  const [meta, setMeta] = useState<MetaKarte | null>(null);
  const [metaFehler, setMetaFehler] = useState(false);
  // Die Ausgangsreihenfolge des Such-Service ist die Relevanz; sie bleibt der
  // Standard, damit die Ansicht ohne Zutun so liest wie bisher.
  const [sort, setSort] = useState<SortValue>("relevanz");
  // null = keine Wahl des Nutzers; dann wählt aktivesSegment das erste
  // Segment mit Treffern.
  const [segWahl, setSegWahl] = useState<FundSegment | null>(null);
  // Der Effekt darf nicht an der Array-IDENTITÄT hängen (die wechselt bei jedem
  // Render der Elternkomponente) — sonst suchte das Profil endlos neu.
  const kommunenKey = JSON.stringify(kommunen);

  // Auf /personen bleibt DIESELBE Instanz stehen, wenn rechts ein anderes
  // Dossier erscheint — React tauscht nur die Props (s. PersonBeobachten).
  // Ohne dieses Zurücksetzen trüge die nächste Person die Sortierung der
  // vorigen. Reacts Muster „State beim Prop-Wechsel anpassen", direkt im
  // Render statt im Effekt: ein useEffect liefe erst NACH dem Anzeigen.
  const [personKey, setPersonKey] = useState(nachname);
  if (personKey !== nachname) {
    setPersonKey(nachname);
    setSort("relevanz");
    setSegWahl(null);
    setMeta(null);
    setMetaFehler(false);
  }

  useEffect(() => {
    if (!nachname) return;
    let abgebrochen = false;
    setZustand("laedt");
    setMeta(null);
    setMetaFehler(false);
    // Warmup weckt den scale-to-zero-Dienst (Kaltstart ~5,7 s). Er läuft neben
    // der eigentlichen Suche; scheitert er, meldet er sich still (der Nutzer
    // sieht das Ergebnis der Suche, nicht das des Warmups).
    warmupSearch().catch((err) =>
      reportError(err, { action: "fundstellen-warmup", nachname })
    );
    searchFulltext(nachname, LIMIT)
      .then(({ hits }) => {
        if (abgebrochen) return;
        const gefiltert = filtereNachKommunen(hits, JSON.parse(kommunenKey));
        addBreadcrumb("action", "fundstellen-geladen", { anzahl: gefiltert.length });
        setFunde(gefiltert);
        setZustand("fertig");
        return holeMeta(gefiltert).then((karte) => {
          if (abgebrochen) return;
          setMeta(karte);
        });
      })
      .catch((err) => {
        if (abgebrochen) return;
        setZustand("fehler");
        reportError(err, { action: "fundstellen-suche", nachname, limit: LIMIT });
      });
    return () => {
      abgebrochen = true;
    };
    // holeMeta haengt nur an den (stabilen) State-Settern und an `nachname`,
    // das ohnehin in den Deps steht — es mit aufzunehmen wuerde die Suche bei
    // jedem Render neu anstossen.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [nachname, kommunenKey]);

  // Vorlagenart und Freigabedatum zu den Vorlagen-Treffern. Scheitert das,
  // läuft die Ansicht mit `{}` weiter: die betroffenen Treffer stehen dann in
  // „Vorlagen, Art nicht ermittelt", und darüber steht, warum.
  async function holeMeta(hits: Hit[]): Promise<MetaKarte> {
    const urls = [
      ...new Set(
        hits
          .filter((h) => !isSitzungHit(h))
          .map((h) => h.pdf_view_url)
          .filter((u): u is string => Boolean(u))
      ),
    ];
    if (urls.length === 0) return {};
    try {
      const res = await fetch("/api/vorlagen-meta", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ urls }),
      });
      if (!res.ok) throw new Error(`Vorlagen-Metadaten HTTP ${res.status}`);
      const daten = (await res.json()) as { meta?: MetaKarte };
      return daten.meta ?? {};
    } catch (err) {
      setMetaFehler(true);
      reportError(err, {
        action: "fundstellen-vorlagen-meta",
        nachname,
        custom_context: { anzahl: urls.length },
      });
      return {};
    }
  }

  const { inhalt, anwesenheit } = useMemo(
    () => teileFunde(funde, nachname),
    [funde, nachname]
  );

  const zuEintrag = useMemo(
    () => (h: Hit) =>
      ausHit<Hit>(h, h, h.pdf_view_url ? meta?.[h.pdf_view_url] : undefined),
    [meta]
  );

  const segment = aktivesSegment(segWahl, {
    inhalt: inhalt.length,
    anwesenheit: anwesenheit.length,
  });
  const gruppen = useMemo(
    () => gruppiere((segment === "inhalt" ? inhalt : anwesenheit).map(zuEintrag), sort),
    [segment, inhalt, anwesenheit, zuEintrag, sort]
  );

  // Bis die Metadaten da sind, bleibt das Skelett stehen: sonst stünde die
  // Liste kurz ungruppiert da und sortierte sich vor den Augen um.
  const laedtNoch = zustand === "laedt" || (zustand === "fertig" && meta === null);

  // Der Reiter muss allein tragen, was dahintersteckt. Solange die Suche
  // läuft, weiß er es noch nicht: dann bleibt die Zahl weg, statt eine 0 zu
  // behaupten, die sich gleich ändert.
  useReiterMeldung("funde", {
    anzahl: laedtNoch || zustand === "fehler" ? undefined : funde.length,
  });

  function waehleSegment(seg: FundSegment) {
    setSegWahl(seg);
    addBreadcrumb("action", "fundstellen-segment", { segment: seg });
    meldeFundstellenSegment(seg);
  }

  if (!nachname) return null;

  return (
    <ReiterSeite id="funde" className="person-funde">
      <p className="funde-hinweis">
        Treffer für „{nachname}…": Die Suche ergänzt jeden Begriff um einen
        Wortanfang. „{nachname}" findet deshalb auch längere Namen mit demselben
        Anfang.
      </p>

      {laedtNoch && (
        <>
          <p className="funde-status" role="status">
            Volltext wird durchsucht …
          </p>
          <div className="funde-liste" aria-hidden="true">
            {[0, 1, 2].map((i) => (
              <div key={i} className="fund fund--huelle">
                <span className="skel-bar" style={{ width: "42%", height: 11 }} />
                <span className="skel-bar" style={{ width: "78%", height: 14 }} />
                <span className="skel-bar" style={{ width: "92%", height: 30 }} />
              </div>
            ))}
          </div>
        </>
      )}

      {zustand === "fehler" && (
        <p className="funde-status funde-status--fehler" role="status">
          Die Volltextsuche ist gerade nicht erreichbar. Das übrige Profil bleibt
          nutzbar.
        </p>
      )}

      {zustand === "fertig" && !laedtNoch && funde.length === 0 && (
        <p className="person-empty">
          Im erfassten Volltext taucht der Name bisher nicht auf.
        </p>
      )}

      {zustand === "fertig" && !laedtNoch && funde.length > 0 && (
        <>
          {metaFehler && (
            <p className="funde-status" role="status">
              Vorlagenart und Datum konnten diesmal nicht ermittelt werden. Die
              betroffenen Treffer stehen deshalb ohne Art.
            </p>
          )}
          {/* Der Umschalter teilt die Zahl am Reiter sichtbar auf (Summe =
              beide Segmente). Ein leeres Segment ist gesperrt, vorgewählt ist
              das erste mit Treffern — so steht nie „0" über einer leeren
              Fläche, während die Treffer anderswo eingeklappt liegen. */}
          <div className="bar funde-bar">
            <div className="funde-seg" role="group" aria-label="Art der Nennung">
              <SegmentKnopf
                an={segment === "inhalt"}
                anzahl={inhalt.length}
                onClick={() => waehleSegment("inhalt")}
              >
                Im Text genannt
              </SegmentKnopf>
              <SegmentKnopf
                an={segment === "anwesenheit"}
                anzahl={anwesenheit.length}
                onClick={() => waehleSegment("anwesenheit")}
              >
                In Anwesenheitslisten
              </SegmentKnopf>
            </div>
            <SortAuswahl
              value={sort}
              erlaubt={SORT_ERLAUBT}
              onChange={(s) => {
                setSort(s);
                addBreadcrumb("action", "fundstellen-sortierung", { sort: s });
              }}
            />
          </div>

          {segment === "anwesenheit" && (
            <p className="funde-hinweis funde-hinweis--klein">
              Automatisch als Anwesenheitsliste erkannt, das kann danebenliegen.
            </p>
          )}

          <TrefferGruppen
            gruppen={gruppen}
            leerText=""
            karteKey={(e) => e.id}
            onToggle={(key, offen) =>
              addBreadcrumb("action", "fundstellen-gruppe", { gruppe: key, offen, segment })
            }
            renderKarte={(e) => (
              <Fund hit={e.nutzlast} art={e.art} datum={e.datum} nachname={nachname} />
            )}
          />
        </>
      )}
    </ReiterSeite>
  );
}

// Ein Knopf des Umschalters mit seiner Trefferzahl. Leer heißt gesperrt: ein
// Klick darauf zeigte nur eine leere Fläche.
function SegmentKnopf({
  an,
  anzahl,
  onClick,
  children,
}: {
  an: boolean;
  anzahl: number;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      className={`funde-seg-knopf${an ? " is-an" : ""}`}
      aria-pressed={an}
      disabled={anzahl === 0}
      onClick={onClick}
    >
      {children}
      <span className="funde-seg-zahl">{anzahl}</span>
    </button>
  );
}

// Ein Treffer als Karte im Mockup-Block `.fund`: Doktyp-Chip, Gremium, Datum,
// Dokumenttitel, Zitat. OHNE Seitenzahl — der Such-Service liefert keine
// (bewusste Abweichung vom Entwurf, der „Seite 4" zeigt). Klick öffnet das PDF
// mit dem Nachnamen als Suchbegriff, damit die Fundstelle markiert ist.
function Fund({
  hit,
  art,
  datum,
  nachname,
}: {
  hit: Hit;
  art: ArtAngabe;
  /** Aus dem Eintrag: Sitzungsdatum bzw. Freigabedatum der Vorlage. */
  datum: string | null;
  nachname: string;
}) {
  const href = hit.pdf_view_url
    ? buildPdfHref(hit.pdf_view_url, nachname, {
        newTab: true,
        stelle: stelleFuerLink(hit.snip ?? ""),
      })
    : null;
  // Bei einer Vorlage stand hier bisher gar kein Datum: `sitzungsdatum` ist nur
  // an Sitzungs-Treffern gefüllt. Das Freigabedatum kommt jetzt über die Route
  // und reist im Eintrag mit.
  const meta = [
    hit.gremium || hit.stadt,
    hit.gremium && hit.stadt ? hit.stadt : null,
    formatDatum(datum),
  ].filter(Boolean);

  const inhalt = (
    <>
      <div className="fund-m">
        <span className="fund-chip">{dokumentLabel(art)}</span>
        {meta.join(" · ")}
      </div>
      <div className="fund-t">{titel(hit, art)}</div>
      {hit.snip && (
        <p className="fund-z">
          „<Snippet text={hit.snip} />"
        </p>
      )}
    </>
  );

  if (!href) return <div className="fund">{inhalt}</div>;
  return (
    <a className="fund" href={href} target="_blank" rel="noopener">
      {inhalt}
    </a>
  );
}

function titel(hit: Hit, art: ArtAngabe): string {
  if (art.familie === "sitzung") return hit.label || hit.gremium || "Sitzungsdokument";
  return hit.label || hit.vorlagennummer || "Vorlage";
}
