"use client";

// Die Startfläche der Mandatsträger-Seite ohne Filter: „Zuletzt angesehen" und
// die Kacheln wie unter /abos (Veränderungen, Eigene Ansichten, Räte,
// Beobachtet, zuschaltbar Spitzenämter), darunter die Tafel der gewählten.
// Anpassen wie die Heute-Seitenspalte: drei Punkte im Tafelkopf, Modus mit
// Leisten, Ausblenden mit Rückgängig, gespeichert im Konto.
// Designziel: mockups/src/mandatstraeger/designziel.md (Variante G).

import Link from "next/link";
import { useMemo, useRef, useState, type KeyboardEvent } from "react";
import {
  ArrowLeft,
  ArrowLeftRight,
  ArrowRight,
  Bell,
  Bookmark,
  Check,
  Clock,
  Crown,
  EyeOff,
  History,
  Info,
  Landmark,
  RotateCcw,
  SlidersHorizontal,
  Trash2,
  UserMinus,
  UserPlus,
  type LucideIcon,
} from "lucide-react";
import { AktionsMenue, MenuePunkt, MenueTrenner } from "@/app/components/AktionsMenue";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeMandFilter, meldeMandVeraenderungen } from "@/lib/analytics/mandatstraeger-meldung";
import { ratGremiumId, type MandatstraegerTeil, type MandatstraegerZeile } from "@/lib/mandatstraeger";
import { filtere, LEERER_FILTER, type FilterKontext, type FilterZustand } from "@/lib/mandatstraeger-filter";
import {
  KACHEL_NAME,
  blendeAus,
  blendeEin,
  gewaehlteKachel,
  istStandard,
  kachelStaende,
  kannVerschieben,
  KACHELN_STANDARD,
  sichtbareKacheln,
  verschiebe,
  type KachelAnordnung,
  type KachelId,
  type KachelStand,
  type Richtung,
} from "@/lib/mandatstraeger-kacheln";
import { ANSICHT_VORSCHLAEGE, ansichtsName } from "@/lib/mandatstraeger-konto";
import { filterAusUrl } from "@/lib/mandatstraeger-url";
import type { BeobachtetePersonKurz } from "@/lib/beobachtet";
import type { EigeneAnsicht, ZuletztEintrag } from "@/lib/preferences";
import { feed, fensterSeit, FENSTER_TAGE, pillen, tagKurz, artVon, ART_LABEL, type Art } from "@/lib/veraenderungen";
import { Avatar, Sitzbalken, balkenLabel } from "./teile";

const ICON: Record<KachelId, LucideIcon> = {
  veraenderungen: ArrowLeftRight,
  ansichten: Bookmark,
  raete: Landmark,
  beobachtet: Bell,
  spitzenaemter: Crown,
};

const ART_ICON: Record<Art, LucideIcon> = {
  neu: UserPlus,
  ausgeschieden: UserMinus,
  fraktion: ArrowLeftRight,
  vorsitz: Crown,
  gremium: Landmark,
};

export default function Start({
  teil,
  zeilenNachId,
  heute,
  anordnung,
  gespeicherteKachel,
  setzeAnordnung,
  zuletzt,
  ansichten,
  setzeAnsichten,
  beobachtet,
  beobachtetBereit,
  ctx,
  hrefFuer,
  setzeFilter: setzeFilterOhneMeldung,
}: {
  teil: MandatstraegerTeil;
  zeilenNachId: Map<string, MandatstraegerZeile>;
  heute: Date;
  anordnung: KachelAnordnung;
  gespeicherteKachel: string | null;
  setzeAnordnung: (a: KachelAnordnung, kachel: KachelId | null, anlass: Record<string, string>) => void;
  zuletzt: ZuletztEintrag[];
  ansichten: EigeneAnsicht[];
  setzeAnsichten: (next: EigeneAnsicht[], anlass: Record<string, string>) => void;
  beobachtet: BeobachtetePersonKurz[];
  beobachtetBereit: boolean;
  ctx: FilterKontext;
  hrefFuer: (id: string) => string;
  setzeFilter: (f: FilterZustand, anlass: string) => void;
}) {
  const [modus, setModus] = useState(false);
  const [menue, setMenue] = useState(false);
  const [quittung, setQuittung] = useState<{ id: KachelId; vorher: KachelAnordnung } | null>(null);
  const knoepfe = useRef<(HTMLButtonElement | null)[]>([]);
  // Rat, eigene Ansicht und Vorschlag setzen einen ganzen Filter: fürs
  // Zählwerk derselbe Ereignisname wie die Filterleiste, mit eigenem `weg`.
  const setzeFilter = (f: FilterZustand, anlass: string) => {
    meldeMandFilter(anlass);
    setzeFilterOhneMeldung(f, anlass);
  };

  const sichtbar = sichtbareKacheln(anordnung);
  const gewaehlt = gewaehlteKachel(gespeicherteKachel, anordnung);
  const staende = kachelStaende({
    teil,
    heute,
    ansichten: ansichten.length,
    beobachtet: beobachtetBereit ? beobachtet.length : 0,
    neueMeldungen: beobachtet.reduce((a, b) => a + b.meldungen, 0),
  });
  const ausgeblendet = anordnung.ausgeblendet.length;

  function waehle(id: KachelId) {
    addBreadcrumb("action", "mandatstraeger-kachel", { kachel: id });
    setzeAnordnung(anordnung, id, { aktion: "waehlen", kachel: id });
  }

  function taste(e: KeyboardEvent<HTMLButtonElement>, i: number) {
    const schritt = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!schritt) return;
    e.preventDefault();
    const ziel = (i + schritt + sichtbar.length) % sichtbar.length;
    knoepfe.current[ziel]?.focus();
    waehle(sichtbar[ziel]);
  }

  function schritt(id: KachelId, r: Richtung, weg: string) {
    setzeAnordnung(verschiebe(anordnung, id, r), gewaehlt, { aktion: r, kachel: id, weg });
  }
  function aus(id: KachelId, weg: string) {
    setQuittung({ id, vorher: anordnung });
    setzeAnordnung(blendeAus(anordnung, id), gewaehlt === id ? null : gewaehlt, { aktion: "aus", kachel: id, weg });
  }

  const zuletztZeilen = zuletzt
    .map((e) => zeilenNachId.get(e.id))
    .filter((z): z is MandatstraegerZeile => !!z)
    .slice(0, 8);

  return (
    <div className="mt-start">
      <div className="mt-start-leiste">
        {zuletztZeilen.length > 0 ? (
          <div className="mt-zuletzt" aria-label="Zuletzt angesehen">
            <span className="mt-zuletzt-titel" title="Im Konto gespeichert, gilt auf all deinen Geräten">
              <History className="ic" aria-hidden="true" />
              Zuletzt angesehen
            </span>
            <span className="mt-zuletzt-liste">
              {zuletztZeilen.map((z) => (
                <Link key={z.id} href={hrefFuer(z.id)} scroll={false} prefetch={false} className="mt-zuletzt-person">
                  <Avatar name={z.name} foto={z.foto} klein />
                  {z.anzeige}
                </Link>
              ))}
            </span>
          </div>
        ) : (
          <span />
        )}
        <button
          type="button"
          className="hs-anpassen"
          aria-expanded={modus}
          onClick={() => {
            addBreadcrumb("action", "mandatstraeger-anpassen", { an: !modus });
            setModus((m) => !m);
            setQuittung(null);
          }}
        >
          <SlidersHorizontal className="ic" aria-hidden="true" />
          Anpassen {ausgeblendet > 0 && !modus && <span className="aus">{`· ${ausgeblendet} ausgeblendet`}</span>}
        </button>
      </div>

      {quittung && !modus && (
        <div className="hs-quittung mt-quittung" role="status">
          <EyeOff className="ic" aria-hidden="true" />
          <span className="txt">
            <b>„{KACHEL_NAME[quittung.id]}“ ausgeblendet.</b> Über „Anpassen“ holst du die Kachel zurück.
          </span>
          <button
            type="button"
            className="hs-link"
            onClick={() => {
              setzeAnordnung(quittung.vorher, quittung.id, { aktion: "rueckgaengig", kachel: quittung.id });
              setQuittung(null);
            }}
          >
            <RotateCcw className="ic" aria-hidden="true" />
            Rückgängig
          </button>
        </div>
      )}

      {modus ? (
        <Anpassen
          anordnung={anordnung}
          staende={staende}
          setze={(a, anlass) => setzeAnordnung(a, gewaehlt, anlass)}
          fertig={() => setModus(false)}
        />
      ) : sichtbar.length === 0 ? (
        <div className="hs-alle-weg">Alle Kacheln sind ausgeblendet. Über „Anpassen“ holst du sie zurück.</div>
      ) : (
        <>
          <div className="ga-kacheln mt-kacheln" role="group" aria-label="Bereiche" style={{ ["--mt-n" as string]: sichtbar.length }}>
            {sichtbar.map((id, i) => {
              const Icon = ICON[id];
              const st = staende[id];
              return (
                <button
                  key={id}
                  ref={(el) => {
                    knoepfe.current[i] = el;
                  }}
                  type="button"
                  className={`ga-kachel${st.leer ? " mt-kachel-leer" : ""}`}
                  aria-pressed={gewaehlt === id}
                  onClick={() => waehle(id)}
                  onKeyDown={(e) => taste(e, i)}
                >
                  <span className="ga-k-kopf">
                    <span className="ga-k-ic">
                      <Icon className="ic" aria-hidden="true" />
                    </span>
                    <span className="ga-k-name">{KACHEL_NAME[id]}</span>
                  </span>
                  {st.zahl !== null && !(st.leer && id !== "veraenderungen") && (
                    <span className="ga-k-zahl">
                      <b>{st.zahl.toLocaleString("de-DE")}</b>
                      <span>{st.einheit}</span>
                    </span>
                  )}
                  <span className="ga-k-status">
                    <span className={`ga-k-zeile${st.leer ? "" : " ga-k-naechste"}`}>
                      {st.leer ? <Info className="ic" aria-hidden="true" /> : <Clock className="ic" aria-hidden="true" />}
                      {st.status}
                    </span>
                  </span>
                </button>
              );
            })}
          </div>

          {gewaehlt && (
            <section className="kachel ga-tafel mt-tafel" aria-label={KACHEL_NAME[gewaehlt]}>
              <div className="kachel-kopf ga-tafel-kopf">
                <p className="ga-buendel">
                  {(() => {
                    const Icon = ICON[gewaehlt];
                    return <Icon className="ic" aria-hidden="true" />;
                  })()}
                  <span>
                    {gewaehlt === "veraenderungen" && fensterSeit(teil.erfasstSeit, heute)
                      ? `Seit ${fensterSeit(teil.erfasstSeit, heute)} im Gebiet, Datum ist der Tag der Erkennung`
                      : TAFEL_SATZ[gewaehlt]}
                  </span>
                </p>
                <span className="rechts hs-kopf-rechts">
                  {gewaehlt === "beobachtet" && (
                    <Link className="btn btn-sm btn-ghost" href="/abos?art=personen" prefetch={false}>
                      Verwalten unter Abos
                    </Link>
                  )}
                  <AktionsMenue
                    label={`Kachel „${KACHEL_NAME[gewaehlt]}“ verschieben oder ausblenden`}
                    offen={menue}
                    onOffenChange={setMenue}
                    knopfClassName="btn btn-sm btn-ghost hs-mehr"
                  >
                    <MenuePunkt
                      icon={ArrowLeft}
                      text="Nach links"
                      disabled={!kannVerschieben(anordnung, gewaehlt, "links")}
                      onClick={() => schritt(gewaehlt, "links", "menue")}
                    />
                    <MenuePunkt
                      icon={ArrowRight}
                      text="Nach rechts"
                      disabled={!kannVerschieben(anordnung, gewaehlt, "rechts")}
                      onClick={() => schritt(gewaehlt, "rechts", "menue")}
                    />
                    <MenueTrenner />
                    <MenuePunkt
                      icon={EyeOff}
                      text="Kachel ausblenden"
                      onClick={() => {
                        setMenue(false);
                        aus(gewaehlt, "menue");
                      }}
                    />
                    <MenueTrenner />
                    <MenuePunkt
                      icon={SlidersHorizontal}
                      text="Seite anpassen"
                      onClick={() => {
                        setMenue(false);
                        setModus(true);
                      }}
                    />
                  </AktionsMenue>
                </span>
              </div>
              {gewaehlt === "veraenderungen" && (
                <VeraenderungenTafel teil={teil} heute={heute} zeilen={zeilenNachId} hrefFuer={hrefFuer} />
              )}
              {gewaehlt === "ansichten" && (
                <AnsichtenTafel
                  ansichten={ansichten}
                  setzeAnsichten={setzeAnsichten}
                  zeilen={teil.zeilen}
                  ctx={ctx}
                  gremienNamen={Object.fromEntries(teil.gremien.map((g) => [g.key, g.name]))}
                  setzeFilter={setzeFilter}
                />
              )}
              {gewaehlt === "raete" && <RaeteTafel teil={teil} heute={heute} setzeFilter={setzeFilter} />}
              {gewaehlt === "beobachtet" && (
                <BeobachtetTafel personen={beobachtet} bereit={beobachtetBereit} zeilen={zeilenNachId} hrefFuer={hrefFuer} />
              )}
              {gewaehlt === "spitzenaemter" && <SpitzenTafel zeilen={teil.zeilen} hrefFuer={hrefFuer} />}
            </section>
          )}
        </>
      )}
    </div>
  );
}

const TAFEL_SATZ: Record<KachelId, string> = {
  veraenderungen: "Letzte 30 Tage im Gebiet, Datum ist der Tag der Erkennung",
  ansichten: "Gespeicherte Filter, im Konto auf all deinen Geräten",
  raete: "Sitzverteilung heute, ein Klick öffnet den Rat als Ganzes",
  beobachtet: "Personen, die du beobachtest",
  spitzenaemter: "Bürgermeister und Landrat im Gebiet",
};

// ---------------------------------------------------------------- Anpassen

function Anpassen({
  anordnung,
  staende,
  setze,
  fertig,
}: {
  anordnung: KachelAnordnung;
  staende: Record<KachelId, KachelStand>;
  setze: (a: KachelAnordnung, anlass: Record<string, string>) => void;
  fertig: () => void;
}) {
  const sichtbar = sichtbareKacheln(anordnung);
  const aus = anordnung.reihenfolge.filter((id) => anordnung.ausgeblendet.includes(id));
  const kurz = (id: KachelId) => {
    const s = staende[id];
    return s.zahl !== null && !s.leer ? `${s.zahl.toLocaleString("de-DE")} ${s.einheit}` : s.status;
  };
  return (
    <div className="mt-anpassen">
      <div className="hs-modus-kopf">
        <h3 tabIndex={-1}>Kacheln anpassen</h3>
        <p>Was links steht, siehst du zuerst. Jede Änderung gilt sofort, im Konto gespeichert und auf all deinen Geräten.</p>
      </div>
      {sichtbar.length > 0 ? (
        <ol className="hs-leisten mt-leisten" aria-label="Sichtbare Kacheln in dieser Reihenfolge">
          {sichtbar.map((id) => {
            const Icon = ICON[id];
            return (
              <li key={id} className="hs-leiste">
                <div className="hs-leiste-kopf">
                  <Icon className="ic" aria-hidden="true" />
                  <span className="name">
                    {KACHEL_NAME[id]}
                    <span className="hs-kurz">{kurz(id)}</span>
                  </span>
                </div>
                <div className="hs-wz-reihe">
                  <button
                    type="button"
                    className="hs-wz"
                    aria-label={`${KACHEL_NAME[id]} nach links`}
                    disabled={!kannVerschieben(anordnung, id, "links")}
                    onClick={() => setze(verschiebe(anordnung, id, "links"), { aktion: "links", kachel: id, weg: "anpassen" })}
                  >
                    <ArrowLeft className="ic" aria-hidden="true" />
                    Nach links
                  </button>
                  <button
                    type="button"
                    className="hs-wz"
                    aria-label={`${KACHEL_NAME[id]} nach rechts`}
                    disabled={!kannVerschieben(anordnung, id, "rechts")}
                    onClick={() => setze(verschiebe(anordnung, id, "rechts"), { aktion: "rechts", kachel: id, weg: "anpassen" })}
                  >
                    Nach rechts
                    <ArrowRight className="ic" aria-hidden="true" />
                  </button>
                </div>
                <div className="hs-wz-reihe mt-wz-unten">
                  <button
                    type="button"
                    className="hs-wz"
                    aria-label={`${KACHEL_NAME[id]} ausblenden`}
                    onClick={() => setze(blendeAus(anordnung, id), { aktion: "aus", kachel: id, weg: "anpassen" })}
                  >
                    Ausblenden
                  </button>
                </div>
              </li>
            );
          })}
        </ol>
      ) : (
        <div className="hs-keiner">Gerade ist keine Kachel sichtbar. Blende unten eine ein.</div>
      )}
      {aus.length > 0 && (
        <div className="hs-aus-gruppe mt-aus-gruppe">
          <div className="hs-aus-titel">Ausgeblendet</div>
          <ul aria-label="Ausgeblendete Kacheln">
            {aus.map((id) => {
              const Icon = ICON[id];
              return (
                <li key={id} className="hs-aus-zeile">
                  <Icon className="ic" aria-hidden="true" />
                  <span className="name">
                    {KACHEL_NAME[id]}
                    <span className="hs-kurz">{kurz(id)}</span>
                  </span>
                  <button
                    type="button"
                    className="hs-wz"
                    aria-label={`${KACHEL_NAME[id]} einblenden`}
                    onClick={() => setze(blendeEin(anordnung, id), { aktion: "ein", kachel: id, weg: "anpassen" })}
                  >
                    Einblenden
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
      <div className="hs-modus-fuss">
        {istStandard(anordnung) ? (
          <span />
        ) : (
          <button type="button" className="hs-link" onClick={() => setze(KACHELN_STANDARD, { aktion: "standard", kachel: "alle", weg: "anpassen" })}>
            <RotateCcw className="ic" aria-hidden="true" />
            Standard wiederherstellen
          </button>
        )}
        <button type="button" className="btn btn-primary hs-fertig" onClick={fertig}>
          <Check className="ic" aria-hidden="true" />
          Fertig
        </button>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Tafeln

function VeraenderungenTafel({
  teil,
  heute,
  zeilen,
  hrefFuer,
}: {
  teil: MandatstraegerTeil;
  heute: Date;
  zeilen: Map<string, MandatstraegerZeile>;
  hrefFuer: (id: string) => string;
}) {
  const [art, setArt] = useState<Art | null>(null);
  const [alle, setAlle] = useState(false);
  const liste = useMemo(() => feed(teil.veraenderungen, heute), [teil.veraenderungen, heute]);
  const ab = fensterSeit(teil.erfasstSeit, heute);
  if (!teil.geprueft) {
    return (
      <p className="ga-tafel-leer">
        Der Ratsmonitor gleicht die Stammdaten einmal pro Woche ab und hält fest, wer neu im Rat ist, wer
        ausscheidet, die Fraktion wechselt oder einen Vorsitz übernimmt. Der erste Abgleich steht noch aus.
      </p>
    );
  }
  if (!liste.length) {
    return (
      <p className="ga-tafel-leer">
        {ab ? `Seit ${ab}` : `Seit ${FENSTER_TAGE} Tagen`} keine Veränderung in deinem Gebiet erkannt. Zuletzt
        geprüft am {tagKurz(teil.geprueft)}
      </p>
    );
  }
  const gefiltert = art ? liste.filter((e) => artVon(e) === art) : liste;
  const zeig = alle ? gefiltert : gefiltert.slice(0, 40);
  return (
    <div className="ga-tafel-innen">
      <div className="chips mt-pillen">
        <button type="button" className="chip" aria-pressed={art === null} onClick={() => {
            setArt(null);
            meldeMandVeraenderungen(null);
          }}>
          Alle <span className="cnt">{liste.length}</span>
        </button>
        {pillen(liste).map((p) => (
          <button key={p.art} type="button" className="chip" aria-pressed={art === p.art} onClick={() => {
            const neu = art === p.art ? null : p.art;
            setArt(neu);
            meldeMandVeraenderungen(neu);
          }}>
            {p.label} <span className="cnt">{p.anzahl}</span>
          </button>
        ))}
      </div>
      <ul className="mt-feed">
        {zeig.map((e) => {
          const Icon = ART_ICON[artVon(e)];
          const z = zeilen.get(e.person_id);
          return (
            <li key={e.id}>
              <span className="mt-feed-ic" title={ART_LABEL[artVon(e)]}>
                <Icon className="ic" aria-hidden="true" />
              </span>
              <span className="mt-feed-b">
                <span className="mt-feed-kopf">
                  {z ? (
                    <Link href={hrefFuer(e.person_id)} scroll={false} prefetch={false} className="mt-feed-name">
                      {z.anzeige}
                    </Link>
                  ) : (
                    <b className="mt-feed-name">{e.name}</b>
                  )}
                  {e.kommune && <span className="mt-ort">{e.kommune}</span>}
                </span>
                <span className="mt-feed-text">{e.text}</span>
              </span>
              <span className="mt-feed-datum">{tagKurz(e.erkannt)}</span>
            </li>
          );
        })}
      </ul>
      {gefiltert.length > zeig.length && (
        <button type="button" className="hs-link mt-mehr" onClick={() => setAlle(true)}>
          Alle {gefiltert.length} Veränderungen zeigen
        </button>
      )}
    </div>
  );
}

function AnsichtenTafel({
  ansichten,
  setzeAnsichten,
  zeilen,
  ctx,
  gremienNamen,
  setzeFilter,
}: {
  ansichten: EigeneAnsicht[];
  setzeAnsichten: (next: EigeneAnsicht[], anlass: Record<string, string>) => void;
  zeilen: MandatstraegerZeile[];
  ctx: FilterKontext;
  gremienNamen: Record<string, string>;
  setzeFilter: (f: FilterZustand, anlass: string) => void;
}) {
  const anzahl = (query: string) => filtere(zeilen, filterAusUrl(new URLSearchParams(query)), ctx).length;
  if (!ansichten.length) {
    return (
      <div className="ga-tafel-innen">
        <p className="mt-tafel-text">
          Eine Ansicht ist ein gespeicherter Filter, etwa alle Fraktionsvorsitzenden im Landkreis. Setz oben
          Filter und wähle im Ergebnis „Als Ansicht speichern“. Zum Ausprobieren:
        </p>
        <ul className="mt-ansichten">
          {ANSICHT_VORSCHLAEGE.map((v) => (
            <li key={v.query}>
              <button type="button" className="mt-ansicht" onClick={() => setzeFilter({ ...LEERER_FILTER, ...filterAusUrl(new URLSearchParams(v.query)) }, "vorschlag")}>
                <Bookmark className="ic" aria-hidden="true" />
                <span className="mt-ansicht-b">
                  <b>{v.name}</b>
                </span>
                <span className="mt-muted">{anzahl(v.query)} Personen</span>
              </button>
            </li>
          ))}
        </ul>
      </div>
    );
  }
  return (
    <ul className="mt-ansichten mt-ansichten-eigen">
      {ansichten.map((a) => {
        const f = filterAusUrl(new URLSearchParams(a.query));
        return (
          <li key={a.id}>
            <button type="button" className="mt-ansicht" onClick={() => setzeFilter(f, "ansicht")}>
              <Bookmark className="ic" aria-hidden="true" />
              <span className="mt-ansicht-b">
                <b>{a.name}</b>
                <span className="mt-muted">{ansichtsName(f, { gremien: gremienNamen })}</span>
              </span>
              <span className="mt-muted">{anzahl(a.query)} Personen</span>
            </button>
            <button
              type="button"
              className="btn btn-sm btn-ghost mt-entfernen"
              aria-label={`Ansicht „${a.name}“ entfernen`}
              title="Entfernen"
              onClick={() => setzeAnsichten(ansichten.filter((x) => x.id !== a.id), { aktion: "entfernen" })}
            >
              <Trash2 className="ic" aria-hidden="true" />
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function RaeteTafel({
  teil,
  heute,
  setzeFilter,
}: {
  teil: MandatstraegerTeil;
  heute: Date;
  setzeFilter: (f: FilterZustand, anlass: string) => void;
}) {
  if (!teil.raete.length) {
    return <p className="ga-tafel-leer">Die Sitzverteilung der Räte wird noch zusammengestellt (wöchentlicher Abgleich).</p>;
  }
  const imFenster = feed(teil.veraenderungen, heute);
  const raete = [...teil.raete].sort((a, b) => b.sitze - a.sitze);
  return (
    <ul className="mt-raete">
      {raete.map((r) => {
        const n = r.kommune ? 0 : imFenster.filter((e) => e.kommune === r.stadt).length;
        return (
          <li key={ratGremiumId(r)}>
            <button
              type="button"
              className="mt-rat-zeile"
              onClick={() => setzeFilter({ ...LEERER_FILTER, ganzesGebiet: true, gremium: ratGremiumId(r) }, "rat")}
            >
              <span className="mt-rat-zeile-b">
                <span className="mt-ort">{r.kommune || r.stadt}</span>
                <span className="mt-rat-zeile-name">{r.name}</span>
                {n > 0 && <span className="mt-rat-zeile-neu">{n} {n === 1 ? "Veränderung" : "Veränderungen"}</span>}
              </span>
              <Sitzbalken fraktionen={r.fraktionen} mitglieder={r.mitglieder} label={balkenLabel(r.fraktionen)} />
              <span className="mt-zahl">{r.sitze}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

function BeobachtetTafel({
  personen,
  bereit,
  zeilen,
  hrefFuer,
}: {
  personen: BeobachtetePersonKurz[];
  bereit: boolean;
  zeilen: Map<string, MandatstraegerZeile>;
  hrefFuer: (id: string) => string;
}) {
  if (!bereit) return <p className="ga-tafel-leer">Wird geladen …</p>;
  if (!personen.length) {
    return (
      <p className="ga-tafel-leer">
        Noch niemand. Such eine Person über die Leiste oben und wähle im Dossier „Person beobachten“: Du bekommst
        dann eine Mail, wenn neue Dokumente den Namen nennen oder sich Fraktion, Gremium oder Vorsitz ändern.
      </p>
    );
  }
  return (
    <ul className="mt-beob">
      {personen.map((p) => {
        const z = zeilen.get(p.id);
        return (
          <li key={p.id}>
            <Link href={hrefFuer(p.id)} scroll={false} prefetch={false} className="mt-beob-zeile">
              <Avatar name={p.name} foto={z?.foto} />
              <span className="mt-beob-b">
                <b>{z?.anzeige ?? p.name}</b>
                {/* Außerhalb des Gebiets fehlt die Zeile: dann die Kommunen aus dem Abo. */}
                <span className="mt-muted">{(z ? [z.fraktion, z.ort] : [p.ort]).filter(Boolean).join(" · ")}</span>
              </span>
              {p.meldungen > 0 ? (
                <span className="mt-beob-neu">
                  {p.meldungen} {p.meldungen === 1 ? "Meldung" : "Meldungen"}
                </span>
              ) : (
                <Bell className="ic pers-glocke" aria-hidden="true" />
              )}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}

function SpitzenTafel({ zeilen, hrefFuer }: { zeilen: MandatstraegerZeile[]; hrefFuer: (id: string) => string }) {
  const spitze = zeilen
    .filter((z) => z.status === "amtierend" && z.amt?.rang === 1)
    .sort((a, b) => (a.amt!.stadt ?? "").localeCompare(b.amt!.stadt ?? "", "de"));
  if (!spitze.length) return <p className="ga-tafel-leer">Für dein Gebiet sind keine Spitzenämter erfasst.</p>;
  return (
    <ul className="mt-beob mt-spitzen">
      {spitze.map((z) => (
        <li key={z.id}>
          <Link href={hrefFuer(z.id)} scroll={false} prefetch={false} className="mt-beob-zeile">
            <Avatar name={z.name} foto={z.foto} />
            <span className="mt-beob-b">
              <span className="pers-amt">{z.amt!.amt}</span>
              <b>{z.anzeige}</b>
            </span>
            <span className="mt-ort">{z.amt!.stadt}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
