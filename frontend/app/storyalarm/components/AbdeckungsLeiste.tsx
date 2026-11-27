"use client";

// Die Leiste „nur in Gebiet X“ über den Kacheln (Variante 6, Bildschirme 1
// und 5): steht, wenn das eigene Gebiet keinen Storyalarm hat, andere aber
// schon (Abdeckung im Katalog, lib/storyalarm `abdeckungsLeiste`), sagt, wo es
// ihn gibt, und nimmt mit einem Klick den Wunsch fürs eigene Gebiet an. Aufklappbar: anderes Gebiet oder fehlende
// Kommune. Der Wunsch geht über /api/kommune-wunsch (`quelle: "storyalarm"`).
//
// Rückgängig: die Route kennt kein Löschen, deshalb geht der Wunsch erst nach
// einer kurzen Frist raus; bis dahin nimmt „Rückgängig“ ihn ohne Spur zurück.
// Verlässt man die Seite vorher, geht er sofort (keepalive).
//
// Vorgemerkt bleibt ein Wunsch am persönlichen Storyalarm-Zustand
// (`wuensche`, geschrieben von /api/kommune-wunsch nach dem Versand): nach dem
// Neuladen und auf jedem Gerät steht dann „Vorgemerkt“ statt des Knopfs, und
// das Formular bietet nur noch die übrigen Gebiete an.

import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { BellRing, Check, MapPinCheckInside, Undo2 } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import { meldeStoryalarmWunsch } from "@/lib/analytics/storyalarm-meldung";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { MAX_TEXT_LEN } from "@/lib/kommune-wunsch";
import { GEBIETE, GEBIETS_LABEL, type GebietKey } from "@/lib/regionen";
import { abdeckungsLeiste, wunschGebietName, wunschStand } from "@/lib/storyalarm";
import { parseNutzerZustand, type NutzerZustand } from "@/lib/storyalarm-nutzer";

/** So lange lässt sich ein Wunsch zurücknehmen, bevor er abgeschickt wird. */
const SENDE_FRIST_MS = 8000;

type Wunsch = { text: string; benachrichtigen: boolean; gebiete: GebietKey[]; weg: "ein_klick" | "formular" };
type Phase = "start" | "wartet" | "gesendet" | "fehler";

type Wuensche = NonNullable<NutzerZustand["wuensche"]>;

export default function AbdeckungsLeiste({ wuensche }: { wuensche: Wuensche | undefined | null }) {
  // `wuensche`: null, solange der Nutzerzustand lädt; undefined ohne Wunsch.
  const { region, session } = useAppChrome();
  const leiste = abdeckungsLeiste(region);
  // Was in dieser Sitzung verschickt wurde, gilt sofort, ohne neuen GET.
  const [frisch, setFrisch] = useState<Wuensche>({});
  const geladen = wuensche !== null;
  const alle: Wuensche = { ...(wuensche ?? {}), ...frisch };
  const stand = wunschStand(region, alle, session?.email ?? null);
  const [phase, setPhase] = useState<Phase>("start");
  const [satz, setSatz] = useState("");
  const [fehler, setFehler] = useState<string | null>(null);
  const [formOffen, setFormOffen] = useState(false);
  const [gewaehlt, setGewaehlt] = useState<GebietKey[]>([region]);
  const [kommunen, setKommunen] = useState("");
  const [bescheid, setBescheid] = useState(true);
  const [formFehler, setFormFehler] = useState<string | null>(null);
  const offen = useRef<Wunsch | null>(null);
  const satzRef = useRef("");
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const mehrKnopf = useRef<HTMLButtonElement>(null);
  const hauptKnopf = useRef<HTMLButtonElement>(null);

  // Neues Gebiet: Formular und Phase beginnen von vorn.
  useEffect(() => {
    setPhase("start");
    setFormOffen(false);
    setGewaehlt([region]);
  }, [region]);

  const abschicken = useCallback(
    async (w: Wunsch, keepalive = false) => {
      offen.current = null;
      addBreadcrumb("action", "storyalarm-wunsch-senden", { weg: w.weg, gebiete: w.gebiete.length });
      try {
        const res = await fetch("/api/kommune-wunsch", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          keepalive,
          body: JSON.stringify({
            text: w.text,
            benachrichtigen: w.benachrichtigen,
            gebiet: GEBIETS_LABEL[region],
            quelle: "storyalarm",
            gebiete: w.gebiete,
          }),
        });
        if (res.status === 429) {
          setFehler("Du hast gerade schon mehrere Wünsche geschickt. Versuch es in einer Stunde noch einmal.");
          setPhase("fehler");
          return;
        }
        if (res.status === 409) {
          setFehler("Dieser Wunsch wird gerade schon gesendet. Warte kurz und lade die Seite dann neu.");
          setPhase("fehler");
          return;
        }
        if (!res.ok) throw new Error(`kommune-wunsch POST ${res.status}`);
        meldeStoryalarmWunsch(w.weg, w.gebiete.length, Boolean(w.text));
        const antwort = (await res.json().catch(() => null)) as { zustand?: unknown } | null;
        const gespeichert = antwort?.zustand ? parseNutzerZustand(antwort.zustand).wuensche : undefined;
        setFrisch((alt) => {
          const neu: Wuensche = { ...alt, ...(gespeichert ?? {}) };
          const am = new Date().toISOString();
          for (const g of w.gebiete) neu[g] = { am: neu[g]?.am ?? am, bescheid: Boolean(neu[g]?.bescheid) || w.benachrichtigen };
          return neu;
        });
        setPhase("gesendet");
      } catch (err) {
        setFehler("Das hat nicht geklappt. Bitte versuch es gleich noch einmal.");
        setPhase("fehler");
        if (!isTransientNetworkError(err)) reportError(err, { action: "storyalarm-wunsch", weg: w.weg });
      }
    },
    [region],
  );

  // Seite verlassen, solange die Frist läuft: der Wunsch geht trotzdem raus.
  // Beim Wechsel innerhalb der App räumt React die Komponente ab; beim Neuladen
  // oder Schließen des Tabs nicht, dafür steht `pagehide` (fetch mit keepalive
  // überlebt das Entladen).
  useEffect(() => {
    const raus = () => {
      if (timer.current) clearTimeout(timer.current);
      timer.current = null;
      if (offen.current) void abschicken(offen.current, true);
    };
    window.addEventListener("pagehide", raus);
    return () => {
      window.removeEventListener("pagehide", raus);
      raus();
    };
  }, [abschicken]);

  if (!leiste) return null;

  const gewaehltOffen = gewaehlt.filter((g) => !stand.fest.includes(g));

  const vormerken = (w: Wunsch, wofuer: string) => {
    offen.current = w;
    setFehler(null);
    const kommunenSatz = w.text ? ` Dein Vorschlag „${w.text.replace(/\s+/g, " ")}“ geht mit.` : "";
    const email = w.benachrichtigen ? session?.email ?? null : null;
    satzRef.current = `${leiste.vorgemerkt(wofuer, email)}${kommunenSatz}`;
    setSatz(satzRef.current);
    setPhase("wartet");
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      timer.current = null;
      if (offen.current) void abschicken(offen.current);
    }, SENDE_FRIST_MS);
  };

  const zuruecknehmen = () => {
    addBreadcrumb("action", "storyalarm-wunsch-zurueck", {});
    if (timer.current) clearTimeout(timer.current);
    timer.current = null;
    offen.current = null;
    setPhase("start");
    requestAnimationFrame(() => hauptKnopf.current?.focus());
  };

  const einKlick = () => {
    addBreadcrumb("action", "storyalarm-wunsch-ein-klick", { region });
    vormerken({ text: "", benachrichtigen: true, gebiete: [region], weg: "ein_klick" }, leiste.ziel);
  };

  const formularSenden = (e: FormEvent) => {
    e.preventDefault();
    const text = kommunen.trim();
    const gewaehlt = gewaehltOffen;
    if (gewaehlt.length === 0 && !text) {
      setFormFehler("Wähle ein Gebiet oder nenne eine Kommune.");
      return;
    }
    setFormFehler(null);
    setFormOffen(false);
    const namen = gewaehlt.map(wunschGebietName);
    const wofuer = namen.length ? namen.join(", ").replace(/, ([^,]*)$/, " und $1") : "deine Kommunen";
    vormerken({ text, benachrichtigen: bescheid, gebiete: gewaehlt, weg: "formular" }, wofuer);
  };

  // Nach dem Neuladen kommt „vorgemerkt“ aus dem gespeicherten Wunsch (stand).
  const frischGemerkt = phase === "wartet" || phase === "gesendet";
  const vorgemerkt = frischGemerkt || (phase !== "fehler" && stand.eigenes);
  const zeigeSatz = frischGemerkt ? satz : stand.satz;

  return (
    <div
      className="sa-hinweis-block"
      onKeyDown={(e) => {
        if (e.key === "Escape" && formOffen) {
          setFormOffen(false);
          mehrKnopf.current?.focus();
        }
      }}
    >
      <div
        className={`kw-leiste sa-hinweis${vorgemerkt ? " is-vorgemerkt" : ""}`}
        role="region"
        aria-label="Storyalarm in deinem Gebiet"
      >
        <span className="sa-hinweis-ic" aria-hidden="true">
          {vorgemerkt ? <Check className="ic" /> : <MapPinCheckInside className="ic" />}
        </span>
        <span className="sa-hinweis-text" aria-live="polite">
          {vorgemerkt ? (
            <>
              <b>Vorgemerkt:</b> <span className={PRIVAT}>{zeigeSatz}</span>
            </>
          ) : (
            <>
              <b>{leiste.titel}</b> {leiste.text}
              {stand.andere ? <span className="sa-hinweis-andere"> {stand.andere}</span> : null}
            </>
          )}
          {phase === "fehler" && fehler ? (
            <span className="sa-hinweis-fehler" role="alert">
              {" "}
              {fehler}
            </span>
          ) : null}
        </span>
        <span className="sa-hinweis-knoepfe">
          {phase === "wartet" ? (
            <button type="button" className="btn btn-sm" onClick={zuruecknehmen} ref={hauptKnopf}>
              <Undo2 className="ic" aria-hidden="true" />
              <span>Rückgängig</span>
            </button>
          ) : vorgemerkt ? null : (
            // Bis der gespeicherte Stand da ist, hält der Knopf nur seinen Platz:
            // sonst stünde er kurz da und verschwände dann wieder.
            <button
              type="button"
              className="btn btn-sm btn-primary"
              onClick={einKlick}
              ref={hauptKnopf}
              style={geladen ? undefined : { visibility: "hidden" }}
              aria-hidden={geladen ? undefined : true}
              tabIndex={geladen ? undefined : -1}
            >
              <BellRing className="ic" aria-hidden="true" />
              <span>{leiste.knopf}</span>
            </button>
          )}
          <button
            type="button"
            className="abo-linkbtn sa-wunsch-mehr"
            aria-expanded={formOffen}
            aria-controls="sa-wunsch-form"
            ref={mehrKnopf}
            onClick={() => setFormOffen((o) => !o)}
          >
            anderes Gebiet oder Kommune vorschlagen
          </button>
        </span>
      </div>

      {formOffen ? (
        <form className="kw-form sa-wunsch-form" id="sa-wunsch-form" onSubmit={formularSenden} noValidate>
          <p className="fb-label" id="sa-wunsch-gebiete">
            Für welche Gebiete?
          </p>
          <div className="sa-chips" role="group" aria-labelledby="sa-wunsch-gebiete">
            {GEBIETE.map((g) => {
              // Mit Bescheid vorgemerkte Gebiete stehen fest angehakt da; ein Wunsch ohne
              // Bescheid bleibt wählbar, damit man den Bescheid nachträglich bestellen kann.
              const schon = stand.fest.includes(g);
              const an = schon || gewaehlt.includes(g);
              return (
                <button
                  key={g}
                  type="button"
                  className={`chip sa-gebiet-chip${schon ? " is-vorgemerkt" : ""}`}
                  aria-pressed={an}
                  aria-disabled={schon || undefined}
                  onClick={() => {
                    if (schon) return;
                    setGewaehlt((alt) => (an ? alt.filter((x) => x !== g) : [...alt, g]));
                  }}
                >
                  <Check className="ic sa-chip-haken" aria-hidden="true" />
                  {wunschGebietName(g)}
                  {schon ? <span className="sa-chip-zusatz">vorgemerkt</span> : null}
                </button>
              );
            })}
          </div>
          <label className="fb-label sa-abstand" htmlFor="sa-wunsch-text">
            Kommunen, die im Ratsmonitor noch fehlen (optional)
          </label>
          <textarea
            id="sa-wunsch-text"
            className="fb-textarea"
            rows={2}
            maxLength={MAX_TEXT_LEN}
            value={kommunen}
            onChange={(e) => setKommunen(e.target.value)}
            autoFocus
          />
          {session ? (
            <label className="kw-check">
              <input type="checkbox" checked={bescheid} onChange={(e) => setBescheid(e.target.checked)} />
              <span>
                Gib mir Bescheid, wenn verfügbar (an <span className={PRIVAT}>{session.email}</span>)
              </span>
            </label>
          ) : null}
          {formFehler ? (
            <div className="fb-error" role="alert">
              {formFehler}
            </div>
          ) : null}
          <div className="fb-foot sa-wunsch-fuss">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => {
                setFormOffen(false);
                mehrKnopf.current?.focus();
              }}
            >
              Abbrechen
            </button>
            <button type="submit" className="btn btn-sm btn-primary">
              Vorschlag senden
            </button>
          </div>
        </form>
      ) : null}

      <h2 className="sa-herkunft">
        <MapPinCheckInside className="ic" aria-hidden="true" />
        {leiste.herkunft}
      </h2>
    </div>
  );
}
