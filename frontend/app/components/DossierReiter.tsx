"use client";

// Reiter des Personendossiers: Gremien, Meldungen, Volltext-Fundstellen,
// Vorlagen und Quellen nebeneinander statt als Klappabschnitte untereinander.
//
// Warum: Aufgeklappt schob eine lange Gremienliste die übrigen Abschnitte weit
// nach unten; wer von „Aktuelle Gremien" zu „Frühere Gremien" wollte, musste
// erst an 34 Zeilen vorbei (gemeldet am 25.09.2026). Jetzt steht ein Abschnitt
// zur Zeit da, und die Leiste klebt beim Scrollen oben — der Wechsel ist von
// jeder Stelle einer langen Liste aus einen Klick entfernt. Klebt die Leiste
// beim Wechsel, springt die Seite an den Anfang des neuen Abschnitts; sonst
// landete man mitten in einer fremden Liste.
//
// Die Abschnitte bleiben alle GEMOUNTET, inaktive nur `hidden`: die
// Volltextsuche soll wie bisher sofort beim Öffnen des Dossiers laufen, damit
// ihr Reiter die Trefferzahl trägt, bevor jemand ihn anklickt.
//
// PersonProfile ist eine Server-Component; die Abschnitte kommen als Kinder
// herein und finden ihren Reiter über den Kontext (ReiterSeite). Zwei Abschnitte
// kennen ihren Stand erst im Browser und melden ihn per `useReiterMeldung`.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  aktiverReiter,
  mussHochscrollen,
  nachbarReiter,
  sichtbareReiter,
  type ReiterInfo,
  type ReiterMeldung,
} from "@/lib/dossier-reiter";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeDossierReiter } from "@/lib/analytics/oberflaeche-meldung";

type Kontext = {
  aktiv: string | null;
  melde: (id: string, meldung: ReiterMeldung) => void;
  /** Präfix der Element-IDs: Öffnet das Modal über /personen, stehen zwei
   *  Dossiers im Dokument, und feste IDs träfen das dahinterliegende. */
  praefix: string;
  /** Wechselt mit der Person; die Meldungen hängen daran, s. useReiterMeldung. */
  personId: string;
};

const ReiterKontext = createContext<Kontext | null>(null);

const tabId = (praefix: string, id: string) => `${praefix}-reiter-${id}`;
const panelId = (praefix: string, id: string) => `${praefix}-blatt-${id}`;

export function DossierReiter({
  reiter,
  personId,
  children,
}: {
  /** Alle möglichen Reiter in ihrer Reihenfolge, so weit der Server sie kennt. */
  reiter: ReiterInfo[];
  /** Wechselt auf /personen, ohne dass die Instanz neu entsteht. */
  personId: string;
  children: React.ReactNode;
}) {
  const praefix = `dossier-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const [gewaehlt, setGewaehlt] = useState(reiter[0]?.id ?? "");
  const [meldungen, setMeldungen] = useState<Record<string, ReiterMeldung>>({});

  // Auf /personen bleibt die Instanz stehen, wenn rechts ein anderes Dossier
  // erscheint. Das nächste beginnt wieder beim ersten Reiter (Reacts Muster
  // „State beim Prop-Wechsel anpassen", s. PersonFundstellen).
  const [fuerPerson, setFuerPerson] = useState(personId);
  if (fuerPerson !== personId) {
    setFuerPerson(personId);
    setGewaehlt(reiter[0]?.id ?? "");
    setMeldungen({});
  }

  const sichtbar = useMemo(() => sichtbareReiter(reiter, meldungen), [reiter, meldungen]);
  const aktiv = aktiverReiter(sichtbar, gewaehlt);

  const melde = useCallback((id: string, meldung: ReiterMeldung) => {
    setMeldungen((alt) => {
      const vorher = alt[id];
      if (vorher && vorher.anzahl === meldung.anzahl && vorher.verborgen === meldung.verborgen) {
        return alt;
      }
      return { ...alt, [id]: meldung };
    });
  }, []);

  const bereichRef = useRef<HTMLDivElement>(null);
  const leisteRef = useRef<HTMLDivElement>(null);
  const hochscrollen = useRef(false);
  const fokus = useRef<string | null>(null);

  function waehle(id: string, perTaste: boolean) {
    if (id === aktiv) return;
    const bereich = bereichRef.current;
    const leiste = leisteRef.current;
    // Gemessen VOR dem Wechsel: danach kann der neue, kürzere Abschnitt die
    // Seite so verkürzen, dass die Leiste nicht mehr klebt.
    if (bereich && leiste) {
      hochscrollen.current = mussHochscrollen(
        bereich.getBoundingClientRect().top,
        leiste.getBoundingClientRect().top
      );
    }
    if (perTaste) fokus.current = id;
    addBreadcrumb("action", "dossier-reiter", { reiter: id, person: personId });
    meldeDossierReiter(id, perTaste ? "taste" : "klick");
    setGewaehlt(id);
  }

  // Erst NACH dem Rendern springen, sonst misst der Browser noch den alten
  // Inhalt. Gescrollt wird um genau den Abstand, um den die Leiste gerade
  // über ihren Platz hinausklebt, und nur im nächsten scrollenden Behälter:
  // `scrollIntoView` schöbe im Modal auch den Backdrop mit und müsste den
  // Klebeabstand je Einbauort kennen.
  useLayoutEffect(() => {
    const bereich = bereichRef.current;
    const leisteJetzt = leisteRef.current;
    if (hochscrollen.current && bereich && leisteJetzt) {
      hochscrollen.current = false;
      const um = bereich.getBoundingClientRect().top - leisteJetzt.getBoundingClientRect().top;
      const behaelter = scrollBehaelter(bereich);
      if (behaelter) {
        // `scrollTop` zählt in Layout-Pixeln, die Messung in Bildschirm-
        // Pixeln; unter dem `zoom` der Seite (Textgröße) weichen die ab.
        // Das Fenster selbst scrollt in Bildschirm-Pixeln (nachgemessen).
        const hoehe = behaelter.getBoundingClientRect().height;
        behaelter.scrollTop += hoehe > 0 ? (um * behaelter.offsetHeight) / hoehe : um;
      } else {
        window.scrollBy(0, um);
      }
    }
    if (fokus.current) {
      document.getElementById(tabId(praefix, fokus.current))?.focus();
      fokus.current = null;
    }
    // Der aktive Reiter kann in der waagerecht scrollenden Leiste (schmale
    // Fenster) außer Sicht liegen. Nur die Leiste scrollt hier, nie die Seite.
    // Umrechnung Bildschirm- in Layout-Pixel wie beim Hochscrollen oben.
    const leiste = leisteRef.current;
    const knopf = aktiv ? document.getElementById(tabId(praefix, aktiv)) : null;
    if (leiste && knopf) {
      const l = leiste.getBoundingClientRect();
      const k = knopf.getBoundingClientRect();
      const faktor = l.width > 0 ? leiste.offsetWidth / l.width : 1;
      if (k.left < l.left) leiste.scrollLeft -= (l.left - k.left) * faktor;
      else if (k.right > l.right) leiste.scrollLeft += (k.right - l.right) * faktor;
    }
  }, [aktiv, praefix]);

  const kontext = useMemo(
    () => ({ aktiv, melde, praefix, personId }),
    [aktiv, melde, praefix, personId]
  );

  return (
    <ReiterKontext.Provider value={kontext}>
      <div className="dossier-reiter" ref={bereichRef}>
        <div
          className="dossier-reiter-leiste"
          role="tablist"
          aria-label="Abschnitte des Dossiers"
          ref={leisteRef}
        >
          {sichtbar.map((r) => {
            const an = r.id === aktiv;
            return (
              <button
                key={r.id}
                type="button"
                id={tabId(praefix, r.id)}
                role="tab"
                aria-selected={an}
                aria-controls={panelId(praefix, r.id)}
                tabIndex={an ? 0 : -1}
                className={`dossier-reiter-knopf${an ? " is-an" : ""}`}
                onClick={() => waehle(r.id, false)}
                onKeyDown={(e) => {
                  const ziel = nachbarReiter(
                    sichtbar.map((s) => s.id),
                    r.id,
                    e.key
                  );
                  if (!ziel) return;
                  e.preventDefault();
                  waehle(ziel, true);
                }}
              >
                {r.titel}
                {r.anzahl !== undefined && (
                  <span className="dossier-reiter-zahl">{r.anzahl}</span>
                )}
              </button>
            );
          })}
        </div>
        {children}
      </div>
    </ReiterKontext.Provider>
  );
}

/** Der nächste Vorfahr, der selbst scrollt (das Modal); `null` heißt: die Seite. */
function scrollBehaelter(el: HTMLElement): HTMLElement | null {
  for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
    const { overflowY } = getComputedStyle(p);
    if ((overflowY === "auto" || overflowY === "scroll") && p.scrollHeight > p.clientHeight) {
      return p;
    }
  }
  return null;
}

/** Der Inhalt eines Reiters. Sichtbar nur, solange sein Reiter aktiv ist. */
export function ReiterSeite({
  id,
  className,
  children,
}: {
  id: string;
  className?: string;
  children: React.ReactNode;
}) {
  const kontext = useContext(ReiterKontext);
  const praefix = kontext?.praefix ?? "dossier";
  return (
    <div
      id={panelId(praefix, id)}
      role="tabpanel"
      aria-labelledby={tabId(praefix, id)}
      tabIndex={0}
      hidden={kontext?.aktiv !== id}
      className={["dossier-blatt", className].filter(Boolean).join(" ")}
    >
      {children}
    </div>
  );
}

/**
 * Meldet der Reiterleiste, was ein Abschnitt erst im Browser weiß: ob er
 * überhaupt etwas zu zeigen hat, und wie viel.
 */
export function useReiterMeldung(id: string, meldung: ReiterMeldung) {
  const kontext = useContext(ReiterKontext);
  const melde = kontext?.melde;
  const personId = kontext?.personId;
  const { anzahl, verborgen } = meldung;
  // `personId` steht in den Abhängigkeiten, obwohl der Effekt sie nicht liest:
  // Beim Personenwechsel leert DossierReiter die Meldungen. Hat die nächste
  // Person denselben Stand (zwei Abos mit je einer Meldung, zwei „Meyer" mit
  // gleicher Trefferzahl), liefe der Effekt sonst nicht erneut, und der Reiter
  // fiele auf den Server-Stand zurück.
  useEffect(() => {
    melde?.(id, { anzahl, verborgen });
  }, [melde, id, anzahl, verborgen, personId]);
}
