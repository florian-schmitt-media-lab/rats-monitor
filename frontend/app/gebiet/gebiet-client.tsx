"use client";

// Die Seite „Mein Gebiet" (Entwurf mockups/src/11-mein-gebiet.html).
//
// Kein Speichern-Knopf: jede Änderung wirkt sofort und wird gespeichert. Ein
// Bestätigungsschritt wäre nur eine Hürde, und eine schwebende Speichern-Leiste
// verdeckte genau die Kacheln, die man gerade anklickt.
//
// Die Zahlen rechts kommen als Aggregat JE KOMMUNE vom Server; die Summe der
// aktuellen Auswahl bildet diese Komponente selbst. So springen sie bei jedem
// Häkchen sofort um, ohne dass der 6-MB-Index in den Browser müsste.

import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  ArrowRight,
  CalendarRange,
  Check,
  CheckCircle2,
  Info,
  Target,
  Undo2,
  X,
} from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeGebiet, meldeGebietKarte, type GebietWeg } from "@/lib/analytics/oberflaeche-meldung";
import RegionPlatzhalterListe from "@/app/components/RegionPlatzhalterListe";
import KommuneWunsch from "@/app/components/KommuneWunsch";
import GebietWahl from "@/app/components/gebiet/GebietWahl";
import GebietWerkbank from "@/app/components/gebiet/GebietWerkbank";
import { gemeindeSchluessel } from "@/lib/preferences";
import {
  auswahlStand,
  kommuneZustandAuswahl,
  materialisiereGebiet,
  nachrueckerKommunen,
  nurKommuneAuswahl,
  staedteWort,
  toggleGemeindeAuswahl,
  toggleKommuneAuswahl,
} from "@/lib/gebiet";
import { summiereWirkung, type WirkungsIndex } from "@/lib/gebiet-wirkung";
import {
  archivKachelText,
  archivKarte,
  archivSatz,
  monatText,
  zeitraumFuerGebiet,
  type ErfassungsStand,
} from "@/lib/erfassungszeitraum";
import {
  GEBIETS_LABEL,
  facettenImGebiet,
  gebietFuerFacette,
  gebietsReiter,
  gruppiereKommunen,
  schnellauswahlFuer,
} from "@/lib/regionen";
import type { GebietKey } from "@/lib/regionen";
import type { KommuneMitMitgliedern } from "@/lib/gebiet";

/** Wo das Gebiet gilt — die Karte rechts. Reine Anzeige, aber die Wahrheit dazu. */
const GELTUNG = [
  {
    gilt: true,
    titel: "Dein Gebiet",
    // Bewusst ohne Aufzählung der Gebiete: daneben stehen drei Reiter, und es
    // werden mehr. Eine Liste im Fließtext veraltet beim nächsten Anschluss.
    text: "Genau ein Gebiet, nicht zwei. Was außerhalb liegt, taucht nirgends auf.",
  },
  {
    gilt: true,
    titel: "Dein Einstieg",
    text: "Zeigt nur Neues aus deinem Gebiet.",
  },
  {
    gilt: true,
    titel: "Explorer und Volltextsuche",
    text: "Grundmenge sind deine Kommunen. Ein geteilter Link zeigt trotzdem, was der Absender gesehen hat.",
  },
  {
    gilt: true,
    titel: "Mandatsträger",
    text: "Die Liste zeigt Personen aus deinen Kommunen.",
  },
  {
    gilt: true,
    titel: "Sitzungskalender",
    text: "Nur Gremien deiner Kommunen.",
  },
  {
    gilt: false,
    titel: "Themen-Abos",
    text: "Ein Thema merkt sich beim Anlegen deine damaligen Kommunen und behält sie, auch wenn du hier etwas änderst. Dein Gebiet steckt darin, es meldet also nie etwas von außerhalb.",
  },
];

function zahl(n: number): string {
  return n.toLocaleString("de-DE");
}

/** Tagesschnitt mit einer Nachkommastelle („1,4"). Ganzzahlig gerundet stünde
 *  bei einer kleinen Gemeinde „0 pro Tag", was wie „hier passiert nichts"
 *  liest, obwohl es 60 Vorlagen im Jahr sind. */
function schnitt(n: number): string {
  return n.toLocaleString("de-DE", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
}

export default function GebietClient({
  kommunen,
  wirkung,
  erfassung,
  modal,
}: {
  kommunen: KommuneMitMitgliedern[];
  wirkung: WirkungsIndex;
  /**
   * Startmonat je Kommune. Leer, solange die Antwort aus einem älteren Stand
   * kommt — dann entfällt die Zeitraum-Zeile, statt eine Zahl zu raten.
   */
  erfassung: ErfassungsStand;
  /**
   * Gesetzt, wenn dieser Inhalt im bildschirmfüllenden Modal steckt statt auf
   * der Seite `/gebiet` (s. `app/components/GebietModal.tsx`). Drei Unterschiede
   * hängen daran, und alle drei sind sonst falsch:
   * - `titelId` landet auf der Überschrift, damit der Dialog per
   *   `aria-labelledby` auf genau sie zeigen kann.
   * - Der Fußknopf schließt das Modal, statt zum Einstieg zu navigieren — der
   *   Nutzer ist ja schon da, wo er hinwollte.
   * - Der Inhalt läuft dann NICHT in einem `<main>`: die Seite dahinter hat
   *   bereits eines, und zwei `main`-Landmarken in einem Dokument sind für
   *   Screenreader ein Fehler (axe: `landmark-no-duplicate-main`).
   */
  modal?: { titelId: string; onFertig: () => void };
}) {
  const {
    session,
    loginConfigured,
    gebiet,
    gebietKommunenStand,
    setzeGebiet,
    region,
    setzeRegion,
  } = useAppChrome();
  // Gebietswechsel aus der Übersichtskarte: erst die Frage am Umschalter, nach
  // dem Wechsel eine Meldung mit „Rückgängig". Gemerkt wird dafür die alte
  // Auswahl, denn `setzeRegion` setzt sie zurück.
  const [wechselFrage, setWechselFrage] = useState<GebietKey | null>(null);
  const [gewechselt, setGewechselt] = useState<{
    von: GebietKey;
    gebiet: Set<string> | null;
    stand: string[];
    zurueck: boolean;
  } | null>(null);
  const [uebersichtHover, setUebersichtHover] = useState<GebietKey | null>(null);
  const [fremdTreffer, setFremdTreffer] = useState<GebietKey[]>([]);
  const [geltungOffen, setGeltungOffen] = useState(false);
  // Welches Gebiet gerade zu sehen ist. Bei einem ERFASSTEN Gebiet ist das
  // zugleich das aktive: der Klick stellt um, und die Auswahl beginnt dort von
  // vorn (s. AppChrome.setzeRegion). Ein GEPLANTES Gebiet laesst sich dagegen
  // nur ansehen, ohne die eigene Arbeit umzustellen — es gibt dort nichts zu
  // holen. Nur DIESER Vorschau-Fall braucht einen eigenen Zustand; er steht
  // weder in der URL noch in den Einstellungen und faellt beim Schliessen
  // wieder auf das eigene Gebiet zurueck.
  const [gebietsReiterKey, setGebietsReiterKey] = useState<GebietKey>(region);
  // Wird das Gebiet anderswo gewechselt (Band auf der Heute-Ansicht), zieht die
  // sichtbare Liste nach.
  useEffect(() => {
    setGebietsReiterKey(region);
  }, [region]);

  const alleTopsGesamt = useMemo(() => kommunen.map((k) => k.top), [kommunen]);
  // Gearbeitet wird ausschliesslich im aktiven Gebiet: Auswahl, Zahlen und
  // Nachrueck-Hinweis kennen nur dessen Kommunen.
  const alleTops = useMemo(
    () => facettenImGebiet(alleTopsGesamt, region),
    [alleTopsGesamt, region]
  );
  const mitgliederVon = useMemo(() => {
    const map = new Map(kommunen.map((k) => [k.top, k.mitglieder]));
    return (top: string) => map.get(top) ?? [];
  }, [kommunen]);

  const gruppen = useMemo(
    () => gruppiereKommunen(alleTops, region),
    [alleTops, region]
  );
  const schnellauswahl = useMemo(() => schnellauswahlFuer(region), [region]);
  // Die Zahlen an den Reitern kommen aus den echten Facetten, nicht aus
  // Konstanten — und ob ein Gebiet „erfasst" oder „geplant" ist, entscheiden
  // ebenfalls die Daten (s. lib/regionen.gebietsReiter).
  const reiter = useMemo(() => gebietsReiter(alleTopsGesamt), [alleTopsGesamt]);
  const sichtbaresGebiet =
    reiter.find((r) => r.key === gebietsReiterKey) ?? reiter[0];
  // Der Erfassungs-Zeitraum gehoert zum SICHTBAREN Reiter, nicht zum aktiven
  // Gebiet: Wer sich Schleswig-Holstein ansieht, will wissen, seit wann DORT
  // erfasst wird. Damit unterscheidet sich diese Zeile bewusst von den Zahlen
  // in der rechten Spalte, die die eigene Auswahl beziffern.
  const zeitraum = useMemo(
    () =>
      zeitraumFuerGebiet(
        erfassung,
        facettenImGebiet(alleTopsGesamt, sichtbaresGebiet.key)
      ),
    [erfassung, alleTopsGesamt, sichtbaresGebiet.key]
  );
  // Dieselbe Archiv-Regel, aber fuer die KACHELN — und die zeigen `alleTops`,
  // also die Kommunen des AKTIVEN Gebiets, nicht die des sichtbaren Reiters.
  // Beim Vorschauen eines geplanten Gebiets fielen beide sonst auseinander und
  // die Markierung staende an einer Kachel, ueber der die Zeile schweigt.
  const archiv = useMemo(
    () => archivKarte(zeitraumFuerGebiet(erfassung, alleTops)),
    [erfassung, alleTops]
  );
  const summe = useMemo(
    () => summiereWirkung(wirkung, gebiet, alleTops, mitgliederVon),
    [wirkung, gebiet, alleTops, mitgliederVon]
  );
  const gesamt = useMemo(
    () => summiereWirkung(wirkung, null, alleTops, mitgliederVon),
    [wirkung, alleTops, mitgliederVon]
  );
  const nachruecker = nachrueckerKommunen(alleTops, gebietKommunenStand);
  // „leer" ist ein echter Zustand (bewusst alles abgewählt, kein Rückfall auf
  // „alle", s. lib/gebiet). Nach „Keine" ist er sogar der Normalfall auf dem
  // Weg zur eigenen Auswahl; die Fußzeile muss ihn deshalb aussprechen.
  const stand = auswahlStand(gebiet, alleTops, mitgliederVon);

  // Auf der Seite ist die linke Spalte der Hauptinhalt; im Modal darf sie keine
  // `main`-Landmarke sein — die Seite dahinter hat bereits eine (s. `modal`).
  const Inhalt = modal ? "div" : "main";

  // Jede Änderung braucht eine echte Menge als Basis: „nie gewählt" (null)
  // heißt fachlich „alle", also wird beim ersten Häkchen genau das materialisiert.
  const basis = () => materialisiereGebiet(gebiet, alleTops);

  const kommunenImGebiet = useMemo(
    () => kommunen.filter((k) => gebietFuerFacette(k.top) === region),
    [kommunen, region]
  );

  const kommuneUmschalten = (top: string, weg: GebietWeg) => {
    const zustand = kommuneZustandAuswahl(top, mitgliederVon(top), gebiet);
    addBreadcrumb("action", "gebiet-kommune", { kommune: top, weg });
    setzeGebiet(toggleKommuneAuswahl(basis(), top, mitgliederVon(top)), alleTops);
    meldeGebiet(zustand === "an" ? "kommune_aus" : "kommune_an", region, weg);
  };
  const gemeindeUmschalten = (top: string, m: string, weg: GebietWeg) => {
    const an = gebiet === null || gebiet.has(top) || gebiet.has(gemeindeSchluessel(m));
    addBreadcrumb("action", "gebiet-gemeinde", { kommune: top, gemeinde: m, weg });
    setzeGebiet(
      toggleGemeindeAuswahl(basis(), m, { samtgemeinde: top, mitglieder: mitgliederVon(top) }),
      alleTops
    );
    meldeGebiet(an ? "kommune_aus" : "kommune_an", region, weg);
  };
  const nurDiese = (top: string) => {
    addBreadcrumb("action", "gebiet-nur-diese", { kommune: top });
    setzeGebiet(nurKommuneAuswahl(top), alleTops);
    meldeGebiet("nur_diese", region);
  };
  const keine = () => {
    addBreadcrumb("action", "gebiet-keine", { gebiet: region });
    setzeGebiet(new Set(), alleTops);
    meldeGebiet("keine", region);
  };

  const wechsle = (next: GebietKey) => {
    addBreadcrumb("action", "gebiet-wechsel", { gebiet: next });
    setGewechselt({ von: region, gebiet: gebiet ? new Set(gebiet) : null, stand: [...gebietKommunenStand], zurueck: false });
    setGebietsReiterKey(next);
    setzeRegion(next);
    meldeGebiet("region", next);
  };
  const rueckgaengig = () => {
    if (!gewechselt) return;
    addBreadcrumb("action", "gebiet-wechsel-rueckgaengig", { gebiet: gewechselt.von });
    setGebietsReiterKey(gewechselt.von);
    setzeRegion(gewechselt.von);
    // `setzeRegion` hat die Auswahl gerade geleert; die alte kommt im selben
    // 600-ms-Fenster zurück, gespeichert wird also nur ein Stand.
    setzeGebiet(gewechselt.gebiet, gewechselt.stand);
    meldeGebiet("region_rueckgaengig", gewechselt.von);
    setGewechselt({ ...gewechselt, zurueck: true });
  };
  const fremdGebiet = useCallback((g: GebietKey) => setWechselFrage(g), []);

  const setzeSchnellauswahl = (auswahl: string[] | "alle") => {
    meldeGebiet("schnellauswahl", region);
    if (auswahl === "alle") return setzeGebiet(new Set(alleTops), alleTops);
    setzeGebiet(new Set(auswahl.filter((k) => alleTops.includes(k))), alleTops);
  };

  const gruppeSetzen = (titel: string, an: boolean) => {
    const gruppe = gruppen.find((g) => g.titel === titel);
    if (!gruppe) return;
    meldeGebiet(an ? "gruppe_an" : "gruppe_aus", region);
    const next = basis();
    for (const k of gruppe.kommunen) {
      for (const m of mitgliederVon(k)) next.delete(gemeindeSchluessel(m));
      if (an) next.add(k);
      else next.delete(k);
    }
    setzeGebiet(next, alleTops);
  };

  if (loginConfigured && !session) {
    return (
      <div className="wrap gebiet-wrap">
        <div className="geb-kopf">
          <div className="b">
            <div className="eyebrow">Einstellungen · Persönlich</div>
            <h1 id={modal?.titelId}>Mein Gebiet</h1>
            <p>
              Das Gebiet hängt an deinem Zugang. Melde dich mit dem
              Google-Konto deiner Redaktion an, um es festzulegen.
            </p>
          </div>
        </div>
        <p style={{ padding: "22px 0" }}>
          <a className="btn" href="/api/auth/google/start">
            Mit Google anmelden
          </a>
        </p>
      </div>
    );
  }

  const auswahlSatz =
    gebiet === null ? null : `${zahl(summe.kommunen)} ${staedteWort(summe.kommunen)}`;

  return (
    <div className="wrap gebiet-wrap">
      <div className="geb-kopf gk-kopf">
        <div className="b">
          <div className="eyebrow">Einstellungen · Persönlich</div>
          <h1 id={modal?.titelId}>Mein Gebiet</h1>
          <p>
            Du arbeitest in <b>{GEBIETS_LABEL[region]}</b>. Wähle die Kommunen, für die du zuständig bist, auf der
            Karte oder in der Liste. Sie bestimmen, was auf deinem Einstieg landet, welche Vorlagen der Explorer und
            die Volltextsuche zeigen und welche Mandatsträger in der Liste stehen.
          </p>
        </div>
        <GebietWahl
          eigen={region}
          reiter={reiter}
          vorschau={sichtbaresGebiet.key !== region ? sichtbaresGebiet.key : null}
          treffer={fremdTreffer}
          hover={uebersichtHover}
          onHover={setUebersichtHover}
          auswahlSatz={auswahlSatz}
          frage={wechselFrage}
          onFrage={setWechselFrage}
          onWechsel={wechsle}
          onVorschau={(g) => {
            setGebietsReiterKey(g ?? region);
            if (g) meldeGebietKarte("vorschau");
          }}
          onAbbruch={(g) => meldeGebiet("region_abgebrochen", g)}
        />
      </div>

      {gewechselt && gewechselt.von !== region && !gewechselt.zurueck && (
        <div className="gk-meldung" role="status">
          <CheckCircle2 className="ic" aria-hidden="true" />
          <span>
            <b>Du arbeitest jetzt in {GEBIETS_LABEL[region]}.</b> Deine Auswahl in {GEBIETS_LABEL[gewechselt.von]} ist
            zurückgesetzt.
          </span>
          <button type="button" className="btn btn-sm" onClick={rueckgaengig}>
            <Undo2 className="ic" aria-hidden="true" />
            Rückgängig
          </button>
        </div>
      )}
      {gewechselt?.zurueck && gewechselt.von === region && (
        <div className="gk-meldung" role="status">
          <CheckCircle2 className="ic" aria-hidden="true" />
          <span>
            Zurück in <b>{GEBIETS_LABEL[region]}</b>, mit deiner bisherigen Auswahl.
          </span>
        </div>
      )}

      {/* Direkt unter dem Kopf, nicht am Fuss der Liste (
          2026-09-23): hier sieht man, welche Gebiete es gibt, und genau hier
          faellt auf, dass eine Kommune fehlt. Seit der Karte zusätzlich als
          Klick auf jede graue Fläche (GebietWerkbank). */}
      <KommuneWunsch gebietLabel={GEBIETS_LABEL[sichtbaresGebiet.key]} />

      {/* „Seit wann eigentlich?" beantwortet die Auswahl sonst nirgends. Ein
          GEPLANTES Gebiet hat keinen Zeitraum — dort liefert
          `zeitraumFuerGebiet` `null` und die Zeile entfällt. */}
      {zeitraum && (
        <div className="geb-zeitraum">
          <CalendarRange className="ic" aria-hidden="true" />
          <span>
            <b>{GEBIETS_LABEL[sichtbaresGebiet.key]}</b> wird fortlaufend
            erfasst, zurück bis <b>{monatText(zeitraum.seit)}</b>. Neue
            Dokumente kommen stündlich dazu.
            {zeitraum.archiv.length > 0 && (
              <span className="geb-zeitraum-archiv">
                <b>Ausnahme:</b> {archivSatz(zeitraum.archiv)}
              </span>
            )}
          </span>
        </div>
      )}

      {/* Der Nachrücker-Hinweis meint neu ERFASSTE Kommunen — im Panel eines
          geplanten Gebiets waere er eine zweite, widerspruechliche Aussage. */}
      {sichtbaresGebiet.platzhalter === null && nachruecker.length > 0 && (
        <div className="geb-nachruecker" role="status">
          <Info className="ic" aria-hidden="true" />
          <span>
            <b>Neu erfasst:</b> {nachruecker.join(", ")}. Ins Gebiet aufnehmen?
          </span>
          <span className="rechts">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                const next = basis();
                for (const k of nachruecker) next.add(k);
                setzeGebiet(next, alleTops);
                meldeGebiet("nachruecker_aufnehmen", region);
              }}
            >
              Aufnehmen
            </button>
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setzeGebiet(basis(), alleTops);
                meldeGebiet("nachruecker_ignorieren", region);
              }}
            >
              Ignorieren
            </button>
          </span>
        </div>
      )}

      <Inhalt className="gk-inhalt">
        {sichtbaresGebiet.platzhalter !== null ? (
          <>
            <div className="hinweis-box gk-vorschau" role="status">
              <Info className="ic" aria-hidden="true" />
              <span>
                Du siehst gerade eine Vorschau von {GEBIETS_LABEL[sichtbaresGebiet.key]}. Gearbeitet wird weiter in{" "}
                <b>{GEBIETS_LABEL[region]}</b>.
              </span>
              <button type="button" className="btn btn-sm" onClick={() => setGebietsReiterKey(region)}>
                Zurück zu {GEBIETS_LABEL[region]}
              </button>
            </div>
            <RegionPlatzhalterListe gebiet={sichtbaresGebiet.key} gruppen={sichtbaresGebiet.platzhalter} />
          </>
        ) : (
          <GebietWerkbank
            region={region}
            kommunen={kommunenImGebiet}
            alleKommunen={kommunen}
            mitgliederVon={mitgliederVon}
            gebiet={gebiet}
            wirkung={wirkung}
            gruppen={gruppen}
            schnellauswahl={schnellauswahl}
            archivText={(top) => archivKachelText(archiv[top]) ?? null}
            summe={summe}
            gesamt={gesamt}
            leer={stand === "leer"}
            onKommune={kommuneUmschalten}
            onGemeinde={gemeindeUmschalten}
            onNur={nurDiese}
            onGruppe={gruppeSetzen}
            onSchnell={setzeSchnellauswahl}
            onKeine={keine}
            onFremdGebiet={fremdGebiet}
            onFremdTreffer={setFremdTreffer}
          />
        )}

        {/* Die Fusszeile gehoert zum ganzen Gebiet, nicht zur Vorschau: sie
            zaehlt die Auswahl, und die aendert eine Vorschau nicht. */}
        <div className={`stand gk-stand${stand === "leer" ? " stand-leer" : ""}`}>
          {stand === "leer" ? (
            <Info className="ic" aria-hidden="true" />
          ) : (
            <CheckCircle2 className="ic" aria-hidden="true" />
          )}
          {/* Ein leeres Gebiet ist erlaubt, aber nie still: „0 ausgewählt,
              gespeichert" las sich wie Erfolg, und hinter „Fertig" standen
              dann Einstieg und Explorer ohne Erklärung leer da. */}
          {stand === "leer" ? (
            <span className="gk-stand-text">
              <b>Dein Gebiet ist leer.</b> Einstieg, Explorer und
              Mandatsträgerliste zeigen nichts, bis du mindestens eine
              Kommune anhakst.
            </span>
          ) : (
            <span className="gk-stand-text">
              {/* „Städte und Samtgemeinden", nicht „Kommunen": Hier wird die
                  AUSWAHL-Ebene gezählt (24 Einträge), im Explorer-Kopf die
                  Kommunen darin (39). */}
              <b>
                {zahl(summe.kommunen)} {staedteWort(summe.kommunen)}
              </b>{" "}
              ausgewählt. Gespeichert, wirkt sofort.
              {stand === "nie-gewaehlt" &&
                " Du hast noch nichts gewählt, deshalb siehst du alle."}
            </span>
          )}
          <span className="rechts">
            <button
              type="button"
              className="gk-geltung-knopf"
              aria-expanded={geltungOffen}
              onClick={() => setGeltungOffen((o) => !o)}
            >
              <Target className="ic" aria-hidden="true" />
              Wo das Gebiet gilt
            </button>
            {modal ? (
              <button type="button" className="btn btn-sm" onClick={modal.onFertig}>
                Fertig
                <ArrowRight className="ic" aria-hidden="true" />
              </button>
            ) : (
              <Link href="/" className="btn btn-sm">
                Zum Einstieg
                <ArrowRight className="ic" aria-hidden="true" />
              </Link>
            )}
          </span>
        </div>
        {geltungOffen && (
          <div className="kachel geltung gk-geltung">
            {GELTUNG.map((g) => (
              <div className={`g${g.gilt ? "" : " is-nein"}`} key={g.titel}>
                <span className="ico">
                  {g.gilt ? <Check className="ic" aria-hidden="true" /> : <X className="ic" aria-hidden="true" />}
                </span>
                <div>
                  <div className="t">{g.titel}</div>
                  <div className="s">{g.text}</div>
                </div>
              </div>
            ))}
          </div>
        )}
      </Inhalt>
    </div>
  );
}
