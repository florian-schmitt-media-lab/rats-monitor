"use client";
// analytics: Filter meldet die Filterleiste (mandatstraeger_filter), das Dossier person_opened; hier nur Zurück und Neuladen

// Die Mandatsträger-Seite im Browser (Designziel: mockups/src/mandatstraeger/
// designziel.md, Variante G). Oben die Filterleiste wie im Explorer; ohne
// Filter „Zuletzt angesehen" und die Kacheln, mit Filter das Ergebnis (bei
// einem Rat die Ratsansicht), mit `?p=` das Dossier, das der Server rendert.
//
// Die Daten kommen als EIN Teil je Gebiet aus /api/mandatstraeger (lib/
// mandatstraeger), nicht mehr als 3-MB-Index in den Props.
//
// Der Filter steht in der URL (lib/mandatstraeger-url), damit eine gefilterte
// Liste teilbar ist; samt `?gebiet=` (lib/link-gebiet), damit der Link auch
// in einem anderen Gebiet dieselbe Liste zeigt, dort als Gastansicht. Getippt wird per `history.replaceState`, damit nicht jede
// Taste die dynamische Seite neu rendert; ein Dossier-Link trägt den Filter
// mit, so führt „Zurück" wieder in dieselbe Liste.

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ArrowLeft } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import GastGebietHinweis from "@/app/components/GastGebietHinweis";
import { useLinkGebiet } from "@/app/components/useLinkGebiet";
import { useBeobachtet } from "@/app/components/BeobachtetProvider";
import Ergebnis from "@/app/components/mandatstraeger/Ergebnis";
import Filterleiste from "@/app/components/mandatstraeger/Filterleiste";
import Ratsansicht from "@/app/components/mandatstraeger/Ratsansicht";
import Start from "@/app/components/mandatstraeger/Start";
import { PersonZeile } from "@/app/components/mandatstraeger/teile";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { reportError } from "@/lib/error-reporting/reporter";
import { beobachtetePersonen } from "@/lib/beobachtet";
import { ratGremiumId, type MandatstraegerTeil } from "@/lib/mandatstraeger";
import {
  facetten as berechneFacetten,
  filtere,
  istGefiltert,
  topFacetten,
  type FilterZustand,
} from "@/lib/mandatstraeger-filter";
import { normalisiereKacheln, type KachelAnordnung, type KachelId } from "@/lib/mandatstraeger-kacheln";
import { ansichtsName, speichereAnsicht } from "@/lib/mandatstraeger-konto";
import { holeTeil, teilSofort } from "@/lib/mandatstraeger-laden";
import { mitLinkGebiet, zuEigenemGebiet } from "@/lib/link-gebiet";
import { filterAusUrl, filterInUrl } from "@/lib/mandatstraeger-url";
import { ladeGebiet, leseGespiegelteRegion } from "@/lib/region-spiegel";
import type { GebietKey } from "@/lib/regionen";

const LISTE_MAX = 300;

const gleich = (a: FilterZustand, b: FilterZustand) => JSON.stringify(a) === JSON.stringify(b);

export default function MandatstraegerSeite({ personId, dossier }: { personId: string; dossier: ReactNode }) {
  const chrome = useAppChrome();
  const { profilGeladen, region, gebiet, oeffneGebiet, session } = chrome;
  const suchParameter = useSearchParams();

  // Welches Gebiet geladen wird: das des Links (lib/link-gebiet), sonst vor
  // dem Profil der Gerätespiegel, danach das Profil (lib/region-spiegel). Der
  // Spiegel steht erst nach dem Mount fest.
  // Echte Navigation statt pushState/replaceState, wo der Link sein Gebiet
  // verlässt: das Dossier (`?p=`) rendert der Server und bliebe sonst stehen.
  const router = useRouter();
  const ersetzeUrl = useCallback((url: string) => router.replace(url, { scroll: false }), [router]);
  const [gespiegelt, setGespiegelt] = useState<GebietKey | null | undefined>(undefined);
  useEffect(() => setGespiegelt(leseGespiegelteRegion()), []);
  const {
    link,
    bereit: linkBereit,
    gast,
    ungewiss,
    eigenes,
  } = useLinkGebiet("personen", suchParameter.toString(), {
    region,
    profilGeladen,
    gespiegelt: gespiegelt ?? null,
    ersetze: ersetzeUrl,
  });
  const ladeG =
    gespiegelt === undefined || !linkBereit
      ? null
      : (link?.gebiet ?? ladeGebiet({ profilGeladen, region, gespiegelt }));

  const [teil, setTeil] = useState<MandatstraegerTeil | null>(null);
  const [fehler, setFehler] = useState(false);
  const [versuch, setVersuch] = useState(0);
  useEffect(() => {
    if (!ladeG) return;
    let ab = false;
    const sofort = teilSofort(ladeG);
    if (sofort) setTeil(sofort);
    setFehler(false);
    holeTeil(ladeG)
      .then((t) => !ab && setTeil(t))
      .catch((err) => {
        reportError(err, { action: "mandatstraeger-laden", gebiet: ladeG });
        if (!ab) setFehler(true);
      });
    return () => {
      ab = true;
    };
  }, [ladeG, versuch]);

  // `?fokus=suche` (PERSON_SUCHEN_HREF): einmal beim Öffnen gelesen, dann aus
  // der URL genommen. Das Suchfeld fokussiert sich, sobald die Leiste steht.
  const [sucheFokussieren] = useState(() => suchParameter.get("fokus") === "suche");
  useEffect(() => {
    if (!sucheFokussieren) return;
    const p = new URLSearchParams(window.location.search);
    p.delete("fokus");
    const qs = p.toString();
    window.history.replaceState(null, "", qs ? `/personen?${qs}` : "/personen");
  }, [sucheFokussieren]);

  // Filter: lokal gehalten, die URL zieht mit (s. Kopf).
  const [filter, setFilter] = useState<FilterZustand>(() => filterAusUrl(new URLSearchParams(suchParameter.toString())));
  const urlFilter = useMemo(() => filterAusUrl(new URLSearchParams(suchParameter.toString())), [suchParameter]);
  useEffect(() => {
    // Zurück/Vor oder ein Link mit anderem Filter: die URL gewinnt.
    setFilter((f) => (gleich(f, urlFilter) ? f : urlFilter));
  }, [urlFilter]);
  // Filter in die URL, samt Gebiet, sobald gefiltert wird oder die Seite Gast ist.
  const query = useCallback(
    (f: FilterZustand, basis: URLSearchParams) => {
      const p = filterInUrl(f, basis);
      return (ladeG ? mitLinkGebiet(p, ladeG, { gefiltert: istGefiltert(f), gast }) : p).toString();
    },
    [ladeG, gast],
  );
  const setzeFilter = useCallback(
    (f: FilterZustand) => {
      setFilter(f);
      // `p` bleibt stehen: das Dossier kommt vom Server und wechselt nur mit
      // einer echten Navigation. Bei offenem Dossier ändert der Filter die
      // Trefferliste daneben, „Zurück zu N Treffern" führt in sie.
      const qs = query(f, new URLSearchParams(window.location.search));
      window.history.replaceState(null, "", qs ? `/personen?${qs}` : "/personen");
    },
    [query],
  );
  const zuMeinemGebiet = useCallback(() => {
    const qs = zuEigenemGebiet(new URLSearchParams(window.location.search), "personen").toString();
    router.push(qs ? `/personen?${qs}` : "/personen", { scroll: false });
  }, [router]);

  // Ein neu geöffnetes Dossier beginnt oben, mit Namen und Foto. Die Links
  // tragen `scroll={false}`, weil Next.js bei bloß geänderten Suchparametern
  // die Position hält; wer weit unten in der Liste klickt, landete sonst mitten
  // im Dossier. Die Liste daneben scrollt in sich und behält ihre Stelle.
  useEffect(() => {
    if (personId) window.scrollTo({ top: 0 });
  }, [personId]);

  // Beobachtet: nur Glocke, Filter und die Kachel; verwaltet wird unter /abos.
  const beob = useBeobachtet();
  const aktiviere = beob?.aktiviere;
  useEffect(() => {
    if (session) aktiviere?.();
  }, [aktiviere, session]);
  const beobachteteIds = useMemo(() => beob?.personIds ?? new Set<string>(), [beob?.personIds]);
  const beobachtetePersonenKurz = useMemo(() => beobachtetePersonen(beob?.abos ?? [], new Date()), [beob?.abos]);

  // Die eigene Kommunen-Auswahl gilt im eigenen Gebiet; als Gast das ganze.
  const ctx = useMemo(() => ({ gebiet: gast ? null : gebiet, beobachtet: beobachteteIds }), [gast, gebiet, beobachteteIds]);
  const zeilen = useMemo(() => (teil ? filtere(teil.zeilen, filter, ctx) : []), [teil, filter, ctx]);
  const facetten = useMemo(
    () =>
      teil
        ? berechneFacetten(teil.zeilen, filter, ctx)
        : { kommunen: [], fraktionen: [], raenge: [], gremien: [], status: [], merkmale: [] },
    [teil, filter, ctx],
  );
  const alleKommunen = useMemo(
    () => (teil ? [...new Set(teil.zeilen.flatMap(topFacetten))].sort((a, b) => a.localeCompare(b, "de")) : []),
    [teil],
  );
  const alleFraktionen = useMemo(() => {
    const n = new Map<string, number>();
    for (const z of teil?.zeilen ?? []) for (const f of z.fraktionen) n.set(f, (n.get(f) ?? 0) + 1);
    return [...n].sort((a, b) => b[1] - a[1]).map(([f]) => f);
  }, [teil]);
  const zeilenNachId = useMemo(() => new Map((teil?.zeilen ?? []).map((z) => [z.id, z])), [teil]);
  const heute = useMemo(() => new Date(), []);

  const hrefFuer = useCallback(
    (id: string) => `/personen?${query(filter, new URLSearchParams({ p: id }))}`,
    [filter, query],
  );
  const zurUebersicht = `/personen${(() => {
    const qs = query(filter, new URLSearchParams());
    return qs ? `?${qs}` : "";
  })()}`;
  const ohneFilter = `/personen${(() => {
    const qs = query(filterAusUrl(new URLSearchParams()), new URLSearchParams());
    return qs ? `?${qs}` : "";
  })()}`;

  const anordnung = useMemo(() => normalisiereKacheln(chrome.mandSeite), [chrome.mandSeite]);
  const setzeAnordnung = useCallback(
    (a: KachelAnordnung, kachel: KachelId | null, anlass: Record<string, string>) =>
      chrome.setzeMandSeite({ ...a, kachel }, anlass),
    [chrome],
  );

  const [gespeichert, setGespeichert] = useState<string | null>(null);
  function ansichtSpeichern() {
    if (!teil) return;
    const namen = Object.fromEntries(teil.gremien.map((g) => [g.key, g.name]));
    const name = ansichtsName(filter, { gremien: namen });
    const query = filterInUrl(filter, new URLSearchParams()).toString();
    const id = crypto.randomUUID().slice(0, 12);
    chrome.setzeMandAnsichten(speichereAnsicht(chrome.mandAnsichten, { name, query }, new Date().toISOString(), id), {
      aktion: "speichern",
    });
    setGespeichert(name);
  }

  // Ein Teil eines anderen Gebiets (Wechsel, dessen Abruf noch läuft oder
  // scheiterte) zeigt die Seite nicht: es nennte Kommunen und Räte, die nicht
  // mehr zum Konto passen.
  if (!teil || teil.gebiet !== ladeG || ungewiss) {
    return (
      <div className="mt-seite">
        {fehler ? (
          <div className="leerraum" role="alert">
            <b>Die Mandatsträger ließen sich nicht laden.</b>
            <button type="button" className="leerraum-knopf" onClick={() => setVersuch((v) => v + 1)}>
              Noch einmal versuchen
            </button>
          </div>
        ) : (
          <div className="leerraum mt-laedt">Mandatsträger werden geladen …</div>
        )}
        {personId && <main className="kachel mand-profil mt-dossier-allein">{dossier}</main>}
      </div>
    );
  }

  // Als Gast auch ohne Filter die Liste (das ganze Gebiet, `ctx` ohne eigene
  // Auswahl): Startkacheln, Zuletzt und Eigene Ansichten gehören zum eigenen.
  const gefiltert = istGefiltert(filter) || gast;
  const rat = filter.gremium ? teil.raete.find((r) => ratGremiumId(r) === filter.gremium) ?? null : null;
  const gremiumName = filter.gremium ? teil.gremien.find((g) => g.key === filter.gremium)?.name : null;
  const titel = (
    <>
      <b>
        {zeilen.length.toLocaleString("de-DE")} {zeilen.length === 1 ? "Person" : "Personen"}
      </b>
      {": "}
      {ansichtsName(filter, { gremien: gremiumName && filter.gremium ? { [filter.gremium]: gremiumName } : {} })}.
    </>
  );

  return (
    <div className="mt-seite">
      {gast && link && eigenes && (
        <GastGebietHinweis seite="personen" link={link} eigenes={eigenes} zuMeinemGebiet={zuMeinemGebiet} />
      )}
      <Filterleiste
        filter={filter}
        setzeFilter={(f, anlass) => {
          addBreadcrumb("action", "mandatstraeger-filter-gesetzt", { anlass });
          setGespeichert(null);
          setzeFilter(f);
        }}
        facetten={facetten}
        alleKommunen={alleKommunen}
        alleFraktionen={alleFraktionen}
        gremien={teil.gremien}
        treffer={zeilen.length}
        beobachtetVerfuegbar={!!session && !!beob}
        onGebietAendern={gast ? undefined : () => oeffneGebiet("mandatstraeger-filter")}
        sucheFokussieren={sucheFokussieren}
      />

      <div className="mt-inhalt">
        {personId ? (
          gefiltert ? (
            <div className="mand-grid">
              <aside className="pers-sp mt-liste-neben" aria-label="Ergebnis">
                <Link href={zurUebersicht} scroll={false} prefetch={false} className="mt-zurueck">
                  <ArrowLeft className="ic" aria-hidden="true" />
                  Zurück zu {zeilen.length.toLocaleString("de-DE")} {zeilen.length === 1 ? "Treffer" : "Treffern"}
                </Link>
                <div className="pers-liste">
                  {zeilen.slice(0, LISTE_MAX).map((z) => (
                    <PersonZeile key={z.id} z={z} href={hrefFuer(z.id)} aktiv={z.id === personId} beobachtet={beobachteteIds.has(z.id)} />
                  ))}
                </div>
                {zeilen.length > LISTE_MAX && (
                  <p className="pers-zaehler">Die ersten {LISTE_MAX} von {zeilen.length}. Grenz die Suche ein.</p>
                )}
              </aside>
              <main className="kachel mand-profil">{dossier}</main>
            </div>
          ) : (
            <>
              <Link href={zurUebersicht} scroll={false} prefetch={false} className="mt-zurueck">
                <ArrowLeft className="ic" aria-hidden="true" />
                Zur Übersicht
              </Link>
              <main className="kachel mand-profil mt-dossier-allein">{dossier}</main>
            </>
          )
        ) : gefiltert ? (
          <>
            {istGefiltert(filter) && (
              <Link href={ohneFilter} scroll={false} prefetch={false} className="mt-zurueck" onClick={() => setzeFilter(filterAusUrl(new URLSearchParams()))}>
                <ArrowLeft className="ic" aria-hidden="true" />
                Zur Übersicht
              </Link>
            )}
            {gespeichert && (
              <p className="abo-ok mt-meldung" role="status">
                Gespeichert als „{gespeichert}“ unter Eigene Ansichten.
              </p>
            )}
            {rat && (
              <Ratsansicht rat={rat} zeilen={zeilenNachId} gremien={teil.gremien} hrefFuer={hrefFuer} beobachtet={beobachteteIds} />
            )}
            <Ergebnis
              zeilen={zeilen}
              titel={titel}
              hrefFuer={hrefFuer}
              beobachtet={beobachteteIds}
              onAnsichtSpeichern={ansichtSpeichern}
              // Eigene Ansichten gehören zum eigenen Gebiet (Startkachel).
              kannSpeichern={!!session && !gespeichert && !gast}
            />
          </>
        ) : !chrome.profilGeladen ? (
          // Kacheln, ihre Reihenfolge, die zuletzt gewählte und „Zuletzt
          // angesehen" stehen im Konto: vorher zeigte die Seite kurz den
          // Standard und spränge dann um.
          <div className="mt-start" aria-busy="true" />
        ) : (
          <Start
            teil={teil}
            zeilenNachId={zeilenNachId}
            heute={heute}
            anordnung={anordnung}
            gespeicherteKachel={chrome.mandSeite?.kachel ?? null}
            setzeAnordnung={setzeAnordnung}
            zuletzt={chrome.mandZuletzt}
            ansichten={chrome.mandAnsichten}
            setzeAnsichten={chrome.setzeMandAnsichten}
            beobachtet={beobachtetePersonenKurz}
            beobachtetBereit={!!beob?.bereit}
            ctx={ctx}
            hrefFuer={hrefFuer}
            setzeFilter={(f, anlass) => {
              addBreadcrumb("action", "mandatstraeger-filter-gesetzt", { anlass });
              setzeFilter(f);
            }}
          />
        )}
      </div>
    </div>
  );
}
