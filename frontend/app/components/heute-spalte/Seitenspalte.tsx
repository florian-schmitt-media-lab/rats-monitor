"use client";
// analytics: Änderungen laufen über AppChrome.setzeHeuteSpalte (heute_spalte_geaendert, auch das Aufklappen als aktion "offen"); das flüchtige Auf- und Zuklappen in der einspaltigen Ansicht nur als Breadcrumb

// Die Seitenspalte auf Heute. Seit 2026-10-12 ein Akkordeon, das immer ganz
// über der Falz steht (mockups/heute-spalte-falz-varianten.html, Variante 1):
// alle Köpfe stehen immer da, genau ein Kasten ist offen (gemerkt im Konto,
// lib/heute-spalte.offenerKasten). Einspaltig (unter dem Feed) ist das
// Aufklappen flüchtig und alles zuklappbar.
//
// Dazu die zwei Einstiege zum Anpassen
// (Entwurf: mockups/heute-seitenspalte-varianten.html, Variante G):
//   1. drei Punkte im Kopf jedes Kastens (Nach oben, Nach unten, Kasten
//      ausblenden, Spalte anpassen),
//   2. der leise Knopf „Anpassen" über der Spalte, der die Kästen auf Leisten
//      mit Kurzzeile zusammenklappt.
// Dazu bietet ein leerer Kasten selbst „Kasten ausblenden" an (Heute reicht
// dafür `ausblenden` an den Inhalt durch).
//
// Was gespeichert wird, regelt lib/heute-spalte, wo es liegt, AppChrome
// (Konto + Gerätespiegel). Hier lebt nur, was zur Bedienung gehört: Modus,
// Quittung, Fokus, Gleiten, Ansage.
//
// Flacker-Schutz: Bis AppChrome den Gerätestand kennt (`heuteSpalteBereit`),
// rendert die Spalte die Standardreihenfolge wie das Server-HTML, und jeder
// Kasten liest Platz und Ausblendung aus den CSS-Variablen des Head-Scripts
// (`brueckenStil`). Danach steht die echte Reihenfolge im DOM, und die Brücke
// fällt im selben Commit weg, bevor der Browser malt. So stimmen Sicht- und
// Tab-Reihenfolge, sobald die Seite bedienbar ist.

import {
  type ReactNode,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  useSyncExternalStore,
} from "react";
import {
  ArrowDown,
  ArrowUp,
  Check,
  ChevronDown,
  CircleCheck,
  EyeOff,
  RotateCcw,
  SlidersHorizontal,
  Undo2,
} from "lucide-react";
import Link from "next/link";
import { AktionsMenue, MenuePunkt, MenueTrenner } from "@/app/components/AktionsMenue";
import { type HeuteSpalteAnlass, useAppChrome } from "@/app/components/AppChrome";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import {
  type HeuteSpalte,
  type KastenId,
  type KurzzeileTeile,
  type Richtung,
  KASTEN_IDS,
  SPALTE_STANDARD,
  ansageNachSchritt,
  blendeAus,
  blendeEin,
  brueckenStil,
  entferneBruecke,
  istStandard,
  kannVerschieben,
  naechsterKopf,
  oeffne,
  offenerKasten,
  sichtbareKaesten,
  stelle,
  verschiebe,
} from "@/lib/heute-spalte";

/** Was Heute für einen Kasten liefert; Rahmen und Kopf baut die Spalte. */
export type KastenAnsicht = {
  titel: string;
  /** Das Kopf-Icon, fertig mit Klasse und Farbe. */
  icon: ReactNode;
  /** „Verwalten" im Fuß; `null` lässt ihn weg (etwa im Leerzustand). */
  verwalten: string | null;
  /** Der Körper; er scrollt im offenen Kasten in sich. */
  inhalt: (aktionen: { ausblenden: () => void }) => ReactNode;
  /** Steht fest über dem scrollenden Körper (der Sitzungsfilter). */
  oben?: ReactNode;
  /** Die Hauptaktion im Fuß, der unten im offenen Kasten klebt. */
  fuss?: ReactNode;
  /** Was im zusammengeklappten Kasten steckt, für die Anpassen-Leisten (lib/heute-spalte.kurzzeile). */
  kurzzeile: string;
  /** Dasselbe für den Kopf des Akkordeons, mit der Zahl des Neuen als Pille. */
  kopfzeile: KurzzeileTeile;
};

/** Einspaltig steht die Spalte unter dem Feed; dort klappt man frei auf und zu. */
const SCHMAL = "(max-width:1080px)";
function abonniereSchmal(melde: () => void) {
  const mq = window.matchMedia(SCHMAL);
  mq.addEventListener("change", melde);
  return () => mq.removeEventListener("change", melde);
}
const istSchmal = () => window.matchMedia(SCHMAL).matches;

type Quittung =
  | { art: "aus"; id: KastenId; vorher: HeuteSpalte; weg: "menue" | "leerzustand" }
  | { art: "abschluss" };

const ABSCHLUSS_MS = 8000;

export default function Seitenspalte({ kaesten }: { kaesten: Record<KastenId, KastenAnsicht> }) {
  const { heuteSpalte: spalte, heuteSpalteBereit: bereit, setzeHeuteSpalte } = useAppChrome();
  const wurzel = useRef<HTMLElement | null>(null);

  const [modus, setModus] = useState(false);
  const [geaendert, setGeaendert] = useState(false);
  const [quittung, setQuittung] = useState<Quittung | null>(null);
  const [menue, setMenue] = useState<KastenId | null>(null);
  const [gerade, setGerade] = useState<KastenId | null>(null);
  const [puls, setPuls] = useState(false);
  const [ansage, setAnsage] = useState("");
  const schmal = useSyncExternalStore(abonniereSchmal, istSchmal, () => false);
  // Einspaltig beim Laden alles zu: dort steht die Spalte unter dem Feed, und
  // ein offener Kasten schöbe nur die Seite länger.
  const [schmalOffen, setSchmalOffen] = useState<KastenId | null>(null);

  // Brücke abbauen, sobald die echte Reihenfolge im DOM steht. Layout-Effekt,
  // nicht useEffect: sonst malte der Browser ein Bild mit beidem, der
  // Variablen-Sortierung UND der umgestellten DOM-Reihenfolge.
  useLayoutEffect(() => {
    if (bereit) entferneBruecke(document.documentElement);
  }, [bereit]);

  // ---- Fokus und Gleiten nach dem Rendern -------------------------------------
  const fokusWunsch = useRef<string[] | null>(null);
  const lagen = useRef<Map<string, number> | null>(null);

  function merkeLagen() {
    const m = new Map<string, number>();
    wurzel.current?.querySelectorAll<HTMLElement>("[data-flip]").forEach((el) => {
      m.set(el.dataset.flip ?? "", el.getBoundingClientRect().top);
    });
    lagen.current = m;
  }

  useLayoutEffect(() => {
    const vorher = lagen.current;
    lagen.current = null;
    if (vorher && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      wurzel.current?.querySelectorAll<HTMLElement>("[data-flip]").forEach((el) => {
        const alt = vorher.get(el.dataset.flip ?? "");
        if (alt === undefined) return;
        const dy = alt - el.getBoundingClientRect().top;
        if (Math.abs(dy) < 1) return;
        el.animate([{ transform: `translateY(${dy}px)` }, { transform: "none" }], {
          duration: 320,
          easing: "cubic-bezier(.2,.7,.2,1)",
        });
      });
    }
    const wunsch = fokusWunsch.current;
    fokusWunsch.current = null;
    if (wunsch) {
      for (const sel of wunsch) {
        const el = wurzel.current?.querySelector<HTMLElement>(sel);
        if (el && !(el as HTMLButtonElement).disabled && !el.closest("[inert]")) {
          el.focus({ preventScroll: true });
          break;
        }
      }
    }
  });

  // ---- Kurzlebige Marken ----------------------------------------------------
  useEffect(() => {
    if (!gerade) return;
    const t = window.setTimeout(() => setGerade(null), 1200);
    return () => window.clearTimeout(t);
  }, [gerade]);
  useEffect(() => {
    if (!puls) return;
    const t = window.setTimeout(() => setPuls(false), 3300);
    return () => window.clearTimeout(t);
  }, [puls]);
  useEffect(() => {
    if (quittung?.art !== "abschluss") return;
    const t = window.setTimeout(() => setQuittung(null), ABSCHLUSS_MS);
    return () => window.clearTimeout(t);
  }, [quittung]);

  // Leeren und neu setzen, damit derselbe Satz ein zweites Mal vorgelesen wird.
  const ansageTimer = useRef<number | null>(null);
  const sag = useCallback((text: string) => {
    setAnsage("");
    if (ansageTimer.current !== null) window.clearTimeout(ansageTimer.current);
    ansageTimer.current = window.setTimeout(() => setAnsage(text), 30);
  }, []);
  useEffect(
    () => () => {
      if (ansageTimer.current !== null) window.clearTimeout(ansageTimer.current);
    },
    []
  );

  const name = (id: KastenId) => kaesten[id].titel;
  const kopf = (id: KastenId) => `#hs-kopf-${id}`;
  const mehr = (id: KastenId) => `[data-kasten="${id}"] .hs-mehr`;
  const leiste = (id: KastenId) => `[data-leiste="${id}"]`;

  function aendere(next: HeuteSpalte, anlass: HeuteSpalteAnlass, fokus: string[]) {
    merkeLagen();
    fokusWunsch.current = fokus;
    setzeHeuteSpalte(next, anlass);
  }

  // ---- Aktionen -------------------------------------------------------------
  function schritt(id: KastenId, richtung: Richtung, weg: "menue" | "anpassen") {
    const next = verschiebe(spalte, id, richtung);
    if (next === spalte) return;
    setMenue(null);
    setQuittung(null);
    setGerade(id);
    const fokus =
      weg === "anpassen"
        ? [
            `${leiste(id)} [data-schritt="${richtung}"]`,
            `${leiste(id)} [data-schritt="${richtung === "hoch" ? "runter" : "hoch"}"]`,
            `${leiste(id)} [data-aus]`,
          ]
        : [mehr(id)];
    if (weg === "anpassen") setGeaendert(true);
    aendere(next, { aktion: richtung, kasten: id, weg }, fokus);
    const neu = stelle(next, id);
    if (neu) sag(ansageNachSchritt(name(id), neu));
  }

  /** Klick auf einen Kopf: breit wird er der offene Kasten, schmal klappt er auf oder zu. */
  function kopfKlick(id: KastenId, weg: "kopf" | "taste") {
    if (schmal) {
      const auf = schmalOffen !== id;
      setSchmalOffen(auf ? id : null);
      addBreadcrumb("action", "heute-spalte-aufklappen", { kasten: id, auf });
      return;
    }
    const next = oeffne(spalte, id);
    if (next === spalte) return;
    // Ohne merkeLagen: das Gleiten der Kästen überlagerte sonst den Wechsel.
    setzeHeuteSpalte(next, { aktion: "offen", kasten: id, weg });
  }

  /** Pfeiltasten wandern zwischen den Köpfen (APG Accordion), Enter und Leertaste öffnen. */
  function kopfTaste(e: React.KeyboardEvent, id: KastenId) {
    const ziel = naechsterKopf(sichtbareKaesten(spalte), id, e.key);
    if (!ziel) return;
    e.preventDefault();
    wurzel.current?.querySelector<HTMLElement>(kopf(ziel))?.focus();
  }

  /** Ausblenden ohne Modus: Quittung am Platz des Kastens, „Anpassen" leuchtet. */
  function ausblendenMitQuittung(id: KastenId, weg: "menue" | "leerzustand") {
    setMenue(null);
    setQuittung({ art: "aus", id, vorher: spalte, weg });
    setPuls(true);
    aendere(blendeAus(spalte, id), { aktion: "aus", kasten: id, weg }, [".hs-rueckgaengig"]);
    sag(`${name(id)} ausgeblendet. Gilt auf all deinen Geräten. Rückgängig ist möglich, zurück holst du ihn oben über Anpassen.`);
  }

  function rueckgaengig() {
    if (quittung?.art !== "aus") return;
    const { id, vorher, weg } = quittung;
    setQuittung(null);
    setGerade(id);
    aendere(vorher, { aktion: "rueckgaengig", kasten: id, weg }, weg === "leerzustand" ? ["[data-leer-aus]", mehr(id)] : [mehr(id)]);
    sag(`${name(id)} wieder eingeblendet.`);
  }

  function modusAn(von: KastenId | null) {
    setMenue(null);
    setQuittung(null);
    setGeaendert(false);
    setModus(true);
    if (von) setGerade(von);
    fokusWunsch.current = [
      ...(von ? [`${leiste(von)} .hs-wz:not(:disabled)`] : []),
      ".hs-modus-kopf h3",
    ];
    addBreadcrumb("action", "heute-spalte-modus", { offen: true, von: von ?? "knopf" });
    sag("Spalte anpassen. Je Kasten: Nach oben, Nach unten oder Ausblenden. Esc oder Fertig schließt.");
  }

  function fertig() {
    addBreadcrumb("action", "heute-spalte-modus", { offen: false, geaendert });
    setModus(false);
    fokusWunsch.current = [".hs-anpassen"];
    if (geaendert) {
      setQuittung({ art: "abschluss" });
      sag("Gespeichert. So sieht deine Spalte jetzt auf all deinen Geräten aus.");
    } else {
      sag("Anpassen geschlossen, nichts geändert.");
    }
    setGeaendert(false);
  }

  function ausImModus(id: KastenId) {
    setGeaendert(true);
    setGerade(id);
    aendere(blendeAus(spalte, id), { aktion: "aus", kasten: id, weg: "anpassen" }, [
      `${leiste(id)} [data-ein]`,
      ".hs-fertig",
    ]);
    sag(`${name(id)} ausgeblendet. Er steht jetzt unter Ausgeblendet.`);
  }

  function einImModus(id: KastenId) {
    setGeaendert(true);
    setGerade(id);
    aendere(blendeEin(spalte, id), { aktion: "ein", kasten: id, weg: "anpassen" }, [`${leiste(id)} [data-aus]`]);
    sag(`${name(id)} wird wieder angezeigt, an seinem alten Platz.`);
  }

  function standard() {
    setGeaendert(true);
    aendere(SPALTE_STANDARD, { aktion: "standard", kasten: "alle", weg: "anpassen" }, [".hs-fertig"]);
    sag("Standard wiederhergestellt: alle drei Kästen in der ursprünglichen Reihenfolge.");
  }

  // Esc beendet den Anpassen-Zustand (ein offenes Menü schließt AktionsMenue selbst).
  useEffect(() => {
    if (!modus) return;
    const taste = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (!wurzel.current?.contains(document.activeElement) && document.activeElement !== document.body) return;
      e.preventDefault();
      fertig();
    };
    document.addEventListener("keydown", taste);
    return () => document.removeEventListener("keydown", taste);
  });

  // ---- Rendern --------------------------------------------------------------
  const ausgeblendet = bereit ? spalte.ausgeblendet.length : 0;
  const sichtbar = sichtbareKaesten(spalte);
  const offen = schmal ? schmalOffen : offenerKasten(spalte);

  function rahmen(id: KastenId, stil?: React.CSSProperties) {
    const k = kaesten[id];
    const st = stelle(spalte, id);
    const istOffen = offen === id;
    const z = k.kopfzeile;
    return (
      <div
        key={id}
        className={`kachel${istOffen ? " is-offen" : ""}${gerade === id ? " gerade" : ""}`}
        data-kasten={id}
        data-flip={id}
        style={stil}
      >
        <div className="kachel-kopf">
          <h2>
            {/* Breit lässt sich der offene Kopf nicht zuklappen: die Spalte hat
                nie eine leere Fläche. aria-disabled statt disabled, damit er für
                die Pfeiltasten erreichbar bleibt. */}
            <button
              type="button"
              className="hs-kopf-knopf"
              id={`hs-kopf-${id}`}
              aria-expanded={istOffen}
              aria-controls={`hs-koerper-${id}`}
              aria-disabled={!schmal && istOffen ? true : undefined}
              // detail 0: ausgelöst per Enter oder Leertaste, nicht per Maus.
              onClick={(e) => kopfKlick(id, e.detail === 0 ? "taste" : "kopf")}
              onKeyDown={(e) => kopfTaste(e, id)}
            >
              {k.icon}
              <span className="hs-kopf-titel">
                {k.titel}
                <span className="hs-kurz">
                  {z.vor}
                  {z.neu !== null && <span className="hs-neu">{z.neu}</span>}
                  {z.nach}
                </span>
              </span>
              <ChevronDown className="ic hs-chev" aria-hidden="true" />
            </button>
          </h2>
          <div className="rechts hs-kopf-rechts">
            <AktionsMenue
              label={`Kasten „${k.titel}“ verschieben oder ausblenden`}
              offen={menue === id}
              onOffenChange={(auf) => {
                // Das Öffnen allein ändert nichts, gehört aber in die Debug-Mail.
                if (auf) addBreadcrumb("action", "heute-spalte-menue", { kasten: id });
                setMenue(auf ? id : null);
              }}
              knopfClassName="btn btn-sm btn-ghost hs-mehr"
            >
              {st && (
                <div className="hs-menue-pos" role="presentation">
                  Stelle {st.nr} von {st.von}
                </div>
              )}
              <MenuePunkt
                icon={ArrowUp}
                text="Nach oben"
                disabled={!kannVerschieben(spalte, id, "hoch")}
                onClick={() => schritt(id, "hoch", "menue")}
              />
              <MenuePunkt
                icon={ArrowDown}
                text="Nach unten"
                disabled={!kannVerschieben(spalte, id, "runter")}
                onClick={() => schritt(id, "runter", "menue")}
              />
              <MenueTrenner />
              <MenuePunkt icon={EyeOff} text="Kasten ausblenden" onClick={() => ausblendenMitQuittung(id, "menue")} />
              <MenueTrenner />
              <MenuePunkt icon={SlidersHorizontal} text="Spalte anpassen" onClick={() => modusAn(id)} />
            </AktionsMenue>
          </div>
        </div>
        <div
          className="hs-koerper"
          id={`hs-koerper-${id}`}
          role="region"
          aria-labelledby={`hs-kopf-${id}`}
          inert={!istOffen}
        >
          {k.oben}
          <div className="hs-scroll">{k.inhalt({ ausblenden: () => ausblendenMitQuittung(id, "leerzustand") })}</div>
          {(k.fuss || k.verwalten) && (
            <div className="kachel-fuss hs-fuss">
              {k.fuss}
              {k.verwalten && (
                <Link href={k.verwalten} className="btn btn-sm btn-ghost hs-verwalten">
                  Verwalten
                </Link>
              )}
            </div>
          )}
        </div>
      </div>
    );
  }

  function alltag() {
    // Vor dem Mount: Standardreihenfolge wie das Server-HTML, Platz und
    // Ausblendung aus der Brücke des Head-Scripts.
    if (!bereit) return KASTEN_IDS.map((id) => rahmen(id, brueckenStil(id)));
    const teile: ReactNode[] = [];
    if (quittung?.art === "abschluss") {
      teile.push(
        <div key="abschluss" className="hs-quittung" role="status">
          <CircleCheck className="ic" aria-hidden="true" />
          <div className="txt">
            <b>Gespeichert.</b> So sieht deine Spalte jetzt auf all deinen Geräten aus.
          </div>
        </div>
      );
    }
    for (const id of spalte.reihenfolge) {
      if (!spalte.ausgeblendet.includes(id)) teile.push(rahmen(id));
      else if (quittung?.art === "aus" && quittung.id === id) {
        // Die Bestätigung steht genau dort, wo der Kasten war.
        teile.push(
          <div key={`q-${id}`} className="hs-quittung" role="status">
            <CircleCheck className="ic" aria-hidden="true" />
            <div className="txt">
              <b>„{name(id)}“ ausgeblendet.</b> Gilt auf all deinen Geräten. Zurück holst du ihn oben über
              „Anpassen“.
              <button type="button" className="hs-link hs-rueckgaengig" onClick={rueckgaengig}>
                <Undo2 className="ic" aria-hidden="true" />
                Rückgängig
              </button>
            </div>
          </div>
        );
      }
    }
    if (sichtbar.length === 0) {
      teile.push(
        <div key="alle-weg" className="hs-alle-weg">
          Alle Kästen der Seitenspalte sind ausgeblendet. Oben über „Anpassen“ holst du sie zurück.
        </div>
      );
    }
    return teile;
  }

  function anpassen() {
    const aus = spalte.reihenfolge.filter((id) => spalte.ausgeblendet.includes(id));
    return (
      <>
        <div className="hs-modus-kopf">
          <h3 tabIndex={-1}>Spalte anpassen</h3>
          <p>Was oben steht, siehst du zuerst. Jede Änderung gilt sofort.</p>
        </div>
        {sichtbar.length > 0 ? (
          <ol className="hs-leisten" aria-label="Sichtbare Kästen in dieser Reihenfolge">
            {sichtbar.map((id) => (
              <li
                key={id}
                className={`hs-leiste${gerade === id ? " gerade" : ""}`}
                data-leiste={id}
                data-flip={id}
              >
                <div className="hs-leiste-kopf">
                  {kaesten[id].icon}
                  <span className="name">
                    {name(id)}
                    <span className="hs-kurz">{kaesten[id].kurzzeile}</span>
                  </span>
                </div>
                <div className="hs-wz-reihe">
                  {/* Der unmögliche Schritt bleibt gesperrt stehen, damit die Knöpfe nicht springen. */}
                  <button
                    type="button"
                    className="hs-wz"
                    data-schritt="hoch"
                    aria-label={`${name(id)} nach oben`}
                    disabled={!kannVerschieben(spalte, id, "hoch")}
                    onClick={() => schritt(id, "hoch", "anpassen")}
                  >
                    <ArrowUp className="ic" aria-hidden="true" />
                    Nach oben
                  </button>
                  <button
                    type="button"
                    className="hs-wz"
                    data-schritt="runter"
                    aria-label={`${name(id)} nach unten`}
                    disabled={!kannVerschieben(spalte, id, "runter")}
                    onClick={() => schritt(id, "runter", "anpassen")}
                  >
                    <ArrowDown className="ic" aria-hidden="true" />
                    Nach unten
                  </button>
                  <button
                    type="button"
                    className="hs-wz"
                    data-aus
                    aria-label={`${name(id)} ausblenden`}
                    onClick={() => ausImModus(id)}
                  >
                    Ausblenden
                  </button>
                </div>
              </li>
            ))}
          </ol>
        ) : (
          <div className="hs-keiner">Gerade ist kein Kasten sichtbar. Blende unten einen ein.</div>
        )}
        {aus.length > 0 && (
          <div className="hs-aus-gruppe">
            <div className="hs-aus-titel">Ausgeblendet</div>
            <ul aria-label="Ausgeblendete Kästen">
              {aus.map((id) => (
                <li key={id} className={`hs-aus-zeile${gerade === id ? " gerade" : ""}`} data-leiste={id}>
                  {kaesten[id].icon}
                  <span className="name">
                    {name(id)}
                    <span className="hs-kurz">{kaesten[id].kurzzeile}</span>
                  </span>
                  <button
                    type="button"
                    className="hs-wz"
                    data-ein
                    aria-label={`${name(id)} einblenden`}
                    onClick={() => einImModus(id)}
                  >
                    Einblenden
                  </button>
                </li>
              ))}
            </ul>
          </div>
        )}
        <div className="hs-modus-fuss">
          {istStandard(spalte) ? (
            <span />
          ) : (
            <button type="button" className="hs-link hs-standard" onClick={standard}>
              <RotateCcw className="ic" aria-hidden="true" />
              Standard wiederherstellen
            </button>
          )}
          <button type="button" className="btn btn-primary hs-fertig" onClick={fertig}>
            <Check className="ic" aria-hidden="true" />
            Fertig
          </button>
        </div>
      </>
    );
  }

  return (
    <aside
      className={`aside-stack${modus ? " im-modus" : ""}${bereit ? "" : " hs-bruecke"}${schmal ? " hs-schmal" : ""}`}
      ref={wurzel}
    >
      <div className="hs-leiste-oben">
        <span className="hs-leisten-titel">Deine Spalte</span>
        <button
          type="button"
          className={`hs-anpassen${puls ? " puls" : ""}`}
          aria-expanded={modus}
          onClick={() => (modus ? fertig() : modusAn(null))}
        >
          <SlidersHorizontal className="ic" aria-hidden="true" />
          Anpassen{" "}
          {ausgeblendet > 0 && !modus && <span className="aus">{`· ${ausgeblendet} ausgeblendet`}</span>}
        </button>
      </div>
      {modus ? anpassen() : alltag()}
      <div className="visually-hidden" aria-live="polite">
        {ansage}
      </div>
    </aside>
  );
}

