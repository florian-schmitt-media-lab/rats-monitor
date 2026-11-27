"use client";

import { useCallback, useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import { Bell, BellRing, MapPin, Siren } from "lucide-react";
import Popover from "@/app/components/Popover";
import { useAppChrome } from "@/app/components/AppChrome";
import { useAbos } from "@/app/components/BeobachtetProvider";
import { ABO_SERVICE_URL, dienstKonfiguriert, type Abo } from "@/lib/abo";
import {
  aboSatz,
  anlegeQuittung,
  dialogStandAusAbo,
  dialogStandNeu,
  FEHLER_MIN_GEBIET,
  FEHLER_MIN_KATEGORIE,
  FEHLER_WUNSCH,
  fehlendeGebiete,
  gebieteFuerAuswahl,
  gebietVerfuegbar,
  gebietZusatz,
  giltSatz,
  NUR_STARK_HILFE,
  STUNDE_MAX,
  STUNDE_MIN,
  STUNDE_STANDARD,
  storyalarmNutzlast,
  TAKT_HILFE,
  taktSatz,
  VORAB_SATZ,
  WOCHENTAGE,
  wunschCheckText,
  wunschNutzlast,
  type StoryalarmDialogStand,
} from "@/lib/abo-storyalarm";
import { KATEGORIEN, kategorieName, storyalarmEingerichtet, type Kategorie } from "@/lib/storyalarm";
import { GEBIETS_LABEL, type GebietKey } from "@/lib/regionen";
import { meldeStoryalarmAbo } from "@/lib/analytics/storyalarm-meldung";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";

// Der Abo-Einstieg des Storyalarms (Variante 6, Bildschirme 4 und 4b): ein
// Knopf im Kopf von /storyalarm (die Seite legt ihn in `.ga-abo`) und ein Modal-Dialog, derselbe für Anlegen
// und Ändern. Auf /abos öffnet die Storyalarm-Tafel denselben Dialog.
//
// Anlegen hat einen Knopf „Abo anlegen“; Ändern speichert jede Änderung
// sofort (Jakob: wie die Gremien-Abos) und quittiert mit „Gespeichert“. Ein
// Gebiet ohne Storyalarm lässt sich wählen; dann erscheint im Dialog der
// Wunsch „Informiere mich, wenn es dort startet“ samt Vorschlagsfeld, und ein
// Speichern legt Abo UND Wunsch an. Scheitert nur der Wunsch, sagt das ein
// eigener Satz: das Abo ist ja da.
//
// Läuft der Storyalarm in keinem Gebiet (Abdeckung im Katalog leer), bietet
// der Knopf kein Abo an, denn es könnte nie etwas liefern. Ein bestehendes Abo
// bleibt sichtbar, damit es sich ändern und beenden lässt.
//
// `?abo=aendern` (Link „Abo ändern“ aus der Mail) öffnet den Dialog von selbst.
// Gelesen wird die Adresse nach dem Mount, nicht über useSearchParams: die
// Seite ist vorgerendert, und der Knopf soll das Vorrendern nicht kippen.

type Quittung = { text: string; rueckgaengig?: boolean } | null;

export default function StoryalarmAboKnopf({
  zaehler,
}: {
  /** Wo der Knopf steht (heute nur die Liste); für künftige Einstiege. */
  quelle?: "liste";
  /** Funde je Kategorie (leise Zahl neben der Kategorie), wenn die Seite sie kennt. */
  zaehler?: Partial<Record<Kategorie, number>>;
}) {
  const { session, region } = useAppChrome();
  const abos = useAbos();
  const aktiviere = abos?.aktiviere;
  useEffect(() => {
    aktiviere?.();
  }, [aktiviere]);

  const [montiert, setMontiert] = useState(false);
  useEffect(() => setMontiert(true), []);
  const [offen, setOffen] = useState(false);
  const [quittung, setQuittung] = useState<Quittung>(null);
  const [wunschFehler, setWunschFehler] = useState<string | null>(null);
  const [beendet, setBeendet] = useState<Abo | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const knopfRef = useRef<HTMLButtonElement>(null);

  const konfiguriert = dienstKonfiguriert(ABO_SERVICE_URL);
  const adresse = session?.email ?? "";
  const abo = montiert ? (abos?.storyalarmAbo ?? null) : null;
  const bereit = montiert && !!adresse && !!abos && (abos.bereit || !!abos.fehler);

  // „Abo ändern“ aus der Mail: einmal öffnen, dann den Parameter entfernen,
  // damit Neuladen den Dialog nicht wieder aufreißt.
  const autoGeoeffnet = useRef(false);
  useEffect(() => {
    if (!bereit || autoGeoeffnet.current) return;
    const params = new URLSearchParams(window.location.search);
    if (params.get("abo") !== "aendern") return;
    autoGeoeffnet.current = true;
    params.delete("abo");
    const rest = params.toString();
    window.history.replaceState(null, "", `${window.location.pathname}${rest ? `?${rest}` : ""}`);
    addBreadcrumb("action", "storyalarm-abo-aus-mail", { abo: !!abo });
    setOffen(true);
  }, [bereit, abo]);

  const rueckgaengig = useCallback(async () => {
    if (!abos || !beendet) return;
    setLaeuft(true);
    const erg = await abos.aendereStoryalarmAbo(beendet.id, { aktiv: true });
    setLaeuft(false);
    if (erg.ok) {
      meldeStoryalarmAbo(aboMeldung("angelegt", erg.abo, false));
      setBeendet(null);
      setQuittung({ text: "Wieder abonniert." });
      knopfRef.current?.focus();
    } else {
      setQuittung({ text: erg.fehler });
    }
  }, [abos, beendet]);

  if (!konfiguriert) return null;
  const eingerichtet = storyalarmEingerichtet();

  if (!bereit) {
    if (!eingerichtet) return null;
    // Platzhalter gleicher Höhe: Knopf und Satz, unsichtbar und nicht bedienbar.
    return (
      <div className="sa-abo-einstieg platz-halter" aria-hidden="true">
        <span className="btn btn-primary ga-abo-knopf">
          <Bell className="ic" aria-hidden="true" />
          Storyalarm abonnieren
        </span>
        <p className="ga-abo-vorab">{VORAB_SATZ}</p>
      </div>
    );
  }

  const daten = abo?.storyalarm ?? null;
  if (!eingerichtet && !daten && !beendet) return null;
  return (
    <div className="sa-abo-einstieg">
      {daten ? (
        <button
          ref={knopfRef}
          type="button"
          className="btn ga-abo-knopf ist-abo"
          aria-haspopup="dialog"
          onClick={() => setOffen(true)}
        >
          <BellRing className="ic" aria-hidden="true" />
          <span>Abonniert</span>
          <span className="ga-takt-etikett">{taktSatz(daten.takt)}</span>
        </button>
      ) : (
        <button
          ref={knopfRef}
          type="button"
          className="btn btn-primary ga-abo-knopf"
          aria-haspopup="dialog"
          onClick={() => {
            setQuittung(null);
            setWunschFehler(null);
            setOffen(true);
          }}
        >
          <Bell className="ic" aria-hidden="true" />
          <span>Storyalarm abonnieren</span>
        </button>
      )}
      <p className="ga-abo-vorab" role="status">
        {quittung && <b>{quittung.text} </b>}
        {daten ? (
          <>
            <span>{aboSatz(daten)}. </span>
            <button type="button" className="abo-linkbtn sa-abo-link" aria-haspopup="dialog" onClick={() => setOffen(true)}>
              ändern
            </button>
          </>
        ) : beendet ? (
          <>
            <span>Abo beendet. </span>
            <button type="button" className="abo-linkbtn sa-abo-link" disabled={laeuft} onClick={rueckgaengig}>
              Rückgängig
            </button>
          </>
        ) : (
          !quittung && `${VORAB_SATZ} Gebiet, Kategorien und Takt stellst du im nächsten Schritt ein.`
        )}
      </p>
      {wunschFehler && <p className="abo-fehler sa-abo-teilfehler">{wunschFehler}</p>}
      {offen && (
        <StoryalarmAboDialog
          abo={abo}
          aktuell={region ?? null}
          adresse={adresse}
          zaehler={zaehler}
          onClose={() => {
            setOffen(false);
            // Auch nach dem Öffnen über `?abo=aendern` (ohne Klick) landet der
            // Fokus wieder am Knopf, nicht im Nichts.
            requestAnimationFrame(() => knopfRef.current?.focus());
          }}
          onAngelegt={(text, fehlerWunsch) => {
            setBeendet(null);
            setQuittung({ text });
            setWunschFehler(fehlerWunsch);
          }}
          onBeendet={(alt) => {
            setBeendet(alt);
            setQuittung(null);
            setWunschFehler(null);
          }}
          onWunschFehler={setWunschFehler}
        />
      )}
    </div>
  );
}

// ------------------------------------------------------------------ Dialog

type Meldung = Parameters<typeof meldeStoryalarmAbo>[0];

function aboMeldung(aktion: Meldung["aktion"], abo: Abo | null, mitWunsch: boolean): Meldung {
  const d = abo?.storyalarm;
  return {
    aktion,
    takt: d?.takt.art ?? "sofort",
    nur_stark: d?.nurStark ?? false,
    gebiete_n: d?.gebiete.length ?? 0,
    mit_wunsch: mitWunsch,
  };
}

/** Schickt den Wunsch an /api/kommune-wunsch. `null` = nichts zu senden. */
async function sendeWunsch(nutzlast: ReturnType<typeof wunschNutzlast>): Promise<"ok" | "fehler" | null> {
  if (!nutzlast) return null;
  addBreadcrumb("action", "storyalarm-abo-wunsch", { gebiete: nutzlast.gebiete.join(",") });
  try {
    const res = await fetch("/api/kommune-wunsch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(nutzlast),
    });
    if (res.ok) return "ok";
    // 429 (Limit) und 400 erklärt der eigene Satz; gemeldet wird der Rest.
    if (res.status >= 500) {
      reportError(new Error(`kommune-wunsch ${res.status}`), {
        action: "storyalarm-abo-wunsch",
        custom_context: { status: res.status },
      });
    }
    return "fehler";
  } catch (err) {
    if (!isTransientNetworkError(err)) reportError(err, { action: "storyalarm-abo-wunsch" });
    return "fehler";
  }
}

export function StoryalarmAboDialog({
  abo,
  aktuell,
  adresse,
  zaehler,
  aufAbos = false,
  onClose,
  onAngelegt,
  onBeendet,
  onWunschFehler,
}: {
  /** Das laufende Abo: dann ändert der Dialog, sonst legt er an. */
  abo: Abo | null;
  aktuell: GebietKey | null;
  /** Die eigene Adresse, an die die Mail geht (angezeigt mit PRIVAT). */
  adresse: string;
  zaehler?: Partial<Record<Kategorie, number>>;
  /** Auf /abos fehlt der Link „Alle Abos“. */
  aufAbos?: boolean;
  onClose: () => void;
  onAngelegt: (quittung: string, wunschFehler: string | null) => void;
  onBeendet: (alt: Abo) => void;
  onWunschFehler: (text: string | null) => void;
}) {
  const abos = useAbos();
  const titelId = useId();
  const gebieteId = useId();
  const kommuneId = useId();
  const modus: "anlegen" | "aendern" = abo?.storyalarm ? "aendern" : "anlegen";
  const [stand, setStand] = useState<StoryalarmDialogStand>(() =>
    abo?.storyalarm ? dialogStandAusAbo(abo.storyalarm) : dialogStandNeu(aktuell),
  );
  // Gebiete beim Öffnen: im Ändern-Modus geht ein Wunsch nur für neu gewählte raus.
  const [gebieteAmAnfang] = useState(() => new Set(stand.gebiete));
  const [gebieteOffen, setGebieteOffen] = useState(false);
  const [wunschInfo, setWunschInfo] = useState(true);
  const [vorschlag, setVorschlag] = useState("");
  const [minGebiet, setMinGebiet] = useState("");
  const [minKategorie, setMinKategorie] = useState("");
  const [gespeichert, setGespeichert] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [laeuft, setLaeuft] = useState(false);
  const huelle = useRef<HTMLDivElement>(null);
  const gespeichertT = useRef<ReturnType<typeof setTimeout> | null>(null);
  const minT = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(
    () => () => {
      if (gespeichertT.current) clearTimeout(gespeichertT.current);
      if (minT.current) clearTimeout(minT.current);
    },
    [],
  );

  const fehlende = fehlendeGebiete(stand.gebiete);
  const neueFehlende = modus === "aendern" ? fehlende.filter((g) => !gebieteAmAnfang.has(g)) : fehlende;
  const gilt = giltSatz(stand.gebiete, aktuell);

  const meldeMin = (setze: (t: string) => void, text: string) => {
    setze(text);
    if (minT.current) clearTimeout(minT.current);
    minT.current = setTimeout(() => setze(""), 3500);
  };

  /** Im Ändern-Modus jede Änderung sofort speichern. */
  async function speichereTeil(teil: Partial<ReturnType<typeof storyalarmNutzlast>>, neu: StoryalarmDialogStand) {
    setStand(neu);
    if (modus !== "aendern" || !abo || !abos) return;
    setFehler(null);
    const erg = await abos.aendereStoryalarmAbo(abo.id, teil);
    if (!erg.ok) {
      setFehler(erg.fehler);
      // Der gespeicherte Stand gilt weiter; der Dialog zeigt ihn wieder.
      if (abo.storyalarm) setStand(dialogStandAusAbo(abo.storyalarm));
      return;
    }
    meldeStoryalarmAbo(aboMeldung("geaendert", erg.abo, false));
    setGespeichert(true);
    if (gespeichertT.current) clearTimeout(gespeichertT.current);
    gespeichertT.current = setTimeout(() => setGespeichert(false), 2500);
  }

  function schalteGebiet(g: GebietKey) {
    const an = !stand.gebiete.includes(g);
    if (!an && stand.gebiete.length === 1) {
      meldeMin(setMinGebiet, FEHLER_MIN_GEBIET);
      return;
    }
    const gebiete = an ? gebieteFuerAuswahl(aktuell).filter((x) => x === g || stand.gebiete.includes(x)) : stand.gebiete.filter((x) => x !== g);
    void speichereTeil({ gebiete }, { ...stand, gebiete });
  }

  function schalteKategorie(k: Kategorie) {
    const an = !stand.kategorien.includes(k);
    if (!an && stand.kategorien.length === 1) {
      meldeMin(setMinKategorie, FEHLER_MIN_KATEGORIE);
      return;
    }
    const kategorien = KATEGORIEN.filter((x) => (x === k ? an : stand.kategorien.includes(x)));
    void speichereTeil({ kategorien }, { ...stand, kategorien });
  }

  /** Im Ändern-Modus geht ein Wunsch beim Schließen raus, für neu gewählte Gebiete. */
  async function schliesse() {
    onClose();
    if (modus !== "aendern") return;
    const nutzlast = wunschNutzlast(neueFehlende, {
      benachrichtigen: wunschInfo && neueFehlende.length > 0,
      vorschlag,
    });
    const erg = await sendeWunsch(nutzlast);
    onWunschFehler(erg === "fehler" ? FEHLER_WUNSCH : null);
  }

  async function anlegen() {
    if (!abos) return;
    setLaeuft(true);
    setFehler(null);
    const erg = await abos.legeStoryalarmAboAn(storyalarmNutzlast(stand));
    if (!erg.ok) {
      setLaeuft(false);
      setFehler(erg.fehler);
      return;
    }
    const nutzlast = wunschNutzlast(fehlende, { benachrichtigen: wunschInfo && fehlende.length > 0, vorschlag });
    const wunsch = await sendeWunsch(nutzlast);
    setLaeuft(false);
    meldeStoryalarmAbo(aboMeldung("angelegt", erg.abo, wunsch === "ok"));
    onAngelegt(
      anlegeQuittung(stand.gebiete, { wunsch, vorschlag }),
      wunsch === "fehler" ? FEHLER_WUNSCH : null,
    );
    onClose();
  }

  async function beenden() {
    if (!abo || !abos) return;
    setLaeuft(true);
    setFehler(null);
    const erg = await abos.aendereStoryalarmAbo(abo.id, { aktiv: false });
    setLaeuft(false);
    if (!erg.ok) {
      setFehler(erg.fehler);
      return;
    }
    meldeStoryalarmAbo(aboMeldung("beendet", erg.abo, false));
    onBeendet(erg.abo);
    onClose();
  }

  // Fokusfalle: Tab bleibt im Dialog (Popover legt den Fokus beim Öffnen hinein
  // und gibt ihn beim Schließen an den Auslöser zurück).
  function fokusFalle(e: KeyboardEvent<HTMLDivElement>) {
    if (e.key !== "Tab") return;
    const dialog = huelle.current?.closest<HTMLElement>("[role=dialog]");
    if (!dialog) return;
    const ziele = [...dialog.querySelectorAll<HTMLElement>("button, a[href], input, select, textarea")].filter(
      (x) => !x.hasAttribute("disabled") && x.offsetParent !== null,
    );
    if (!ziele.length) return;
    const erst = ziele[0];
    const letzt = ziele[ziele.length - 1];
    const aktiv = document.activeElement;
    if (e.shiftKey && (aktiv === erst || aktiv === dialog)) {
      e.preventDefault();
      letzt.focus();
    } else if (!e.shiftKey && aktiv === letzt) {
      e.preventDefault();
      erst.focus();
    }
  }

  const wochenTakt = stand.takt.art === "woche" ? stand.takt : null;
  return (
    <Popover onClose={schliesse} className="sa-abo-dialog" ariaLabelledBy={titelId} fokus>
      <div ref={huelle} onKeyDown={fokusFalle}>
        <div className="sa-abo-kopf">
          <h2 id={titelId}>
            <Siren className="ic" aria-hidden="true" />
            {modus === "aendern" ? "Storyalarm-Abo ändern" : "Storyalarm abonnieren"}
          </h2>
          {modus === "aendern" && (
            <span className={`ga-gespeichert sa-abo-gespeichert${gespeichert ? " ist-sichtbar" : ""}`} role="status">
              {gespeichert ? "Gespeichert" : ""}
            </span>
          )}
        </div>

        <div className="sa-abo-gilt">
          <p className="sa-abo-gilt-zeile">
            <MapPin className="ic" aria-hidden="true" />
            <span className="sa-abo-gilt-satz" aria-live="polite">
              Gilt für:{" "}
              {gilt.teile.map((t, i) => (
                <span key={t.name}>
                  {i > 0 && (i === gilt.teile.length - 1 ? " und " : ", ")}
                  <b>{t.name}</b>
                  {t.zusatz &&
                    (gilt.teile.length === 1 ? (
                      `, ${t.zusatz}`
                    ) : (
                      <span className="sa-abo-gilt-zusatz"> ({t.zusatz})</span>
                    ))}
                </span>
              ))}
              .{gilt.nachsatz && ` ${gilt.nachsatz}`}
            </span>
            <button
              type="button"
              className="abo-linkbtn sa-abo-gilt-aendern"
              aria-expanded={gebieteOffen}
              aria-controls={gebieteId}
              onClick={() => setGebieteOffen(!gebieteOffen)}
            >
              {gebieteOffen ? "zuklappen" : "ändern"}
            </button>
          </p>
          <fieldset className="sa-abo-gebiete" id={gebieteId} hidden={!gebieteOffen}>
            <legend className="visually-hidden">Für welche Gebiete</legend>
            <div className="sa-abo-geb-liste">
              {gebieteFuerAuswahl(aktuell).map((g) => (
                <label key={g} className="sa-abo-check sa-abo-geb-zeile">
                  <input type="checkbox" checked={stand.gebiete.includes(g)} onChange={() => schalteGebiet(g)} />
                  <span className="sa-abo-check-text">
                    <span className="sa-abo-check-name">{GEBIETS_LABEL[g]}</span>
                    {gebietZusatz(g, aktuell) && <span className="sa-abo-check-zusatz">{gebietZusatz(g, aktuell)}</span>}
                  </span>
                </label>
              ))}
            </div>
            <p className="sa-abo-min" role="status">
              {minGebiet}
            </p>
          </fieldset>
          {(modus === "anlegen" ? fehlende : neueFehlende).length > 0 && (
            <div className="sa-abo-wunsch">
              <label className="kw-check">
                <input type="checkbox" checked={wunschInfo} onChange={(e) => setWunschInfo(e.target.checked)} />
                <span>{wunschCheckText(modus === "anlegen" ? fehlende : neueFehlende)}</span>
              </label>
              <label className="fb-label sa-abo-kommune-l" htmlFor={kommuneId}>
                Fehlt deine Kommune? Schlag sie vor (optional)
              </label>
              <textarea
                id={kommuneId}
                className="fb-textarea"
                rows={2}
                value={vorschlag}
                maxLength={500}
                onChange={(e) => setVorschlag(e.target.value)}
              />
            </div>
          )}
        </div>

        <p className="sa-abo-intro">
          {modus === "aendern" ? (
            <>
              Änderungen gelten sofort. Die Mail geht an <b className={PRIVAT}>{adresse}</b>.
            </>
          ) : (
            <>
              Du bekommst eine Mail an <b className={PRIVAT}>{adresse}</b>, wenn der Nachtlauf neue Funde hat. Ändern und
              beenden kannst du das Abo hier oder unter Abos.
            </>
          )}
        </p>

        <fieldset className="sa-abo-feld">
          <legend>Welche Kategorien?</legend>
          <div className="sa-abo-checks">
            {KATEGORIEN.map((k) => (
              <label key={k} className="sa-abo-check">
                <input type="checkbox" checked={stand.kategorien.includes(k)} onChange={() => schalteKategorie(k)} />
                <span className="sa-abo-check-name">{kategorieName(k)}</span>
                {zaehler?.[k] !== undefined && (
                  <span className="sa-abo-leise">
                    {zaehler[k]} {zaehler[k] === 1 ? "Fund" : "Funde"}
                  </span>
                )}
              </label>
            ))}
          </div>
          <p className="sa-abo-min" role="status">
            {minKategorie}
          </p>
        </fieldset>

        <div className="sa-abo-feld">
          <button
            type="button"
            role="switch"
            aria-checked={stand.nurStark}
            className={`beob-schalter${stand.nurStark ? " an" : ""}`}
            onClick={() => void speichereTeil({ nur_stark: !stand.nurStark }, { ...stand, nurStark: !stand.nurStark })}
          >
            <span className="beob-schalter-bahn" aria-hidden="true">
              <span className="beob-schalter-knopf" />
            </span>
            <span>Nur starke Funde</span>
          </button>
          <p className="ga-hilfe">{NUR_STARK_HILFE}</p>
        </div>

        <fieldset className="sa-abo-feld">
          <legend>Wie oft?</legend>
          <div className="ansicht-wahl sa-abo-takt">
            <label>
              <input
                type="radio"
                name={`${titelId}-takt`}
                checked={stand.takt.art === "sofort"}
                onChange={() => void speichereTeil({ takt: { art: "sofort" } }, { ...stand, takt: { art: "sofort" } })}
              />
              <span>Sofort</span>
            </label>
            <label>
              <input
                type="radio"
                name={`${titelId}-takt`}
                checked={stand.takt.art === "woche"}
                onChange={() => {
                  const takt = { art: "woche" as const, wochentag: 1, stunde: STUNDE_STANDARD };
                  void speichereTeil({ takt }, { ...stand, takt });
                }}
              />
              <span>Gesammelt einmal pro Woche</span>
            </label>
          </div>
          {wochenTakt && (
            <div className="sa-abo-wann">
              <span>jeden</span>
              <select
                aria-label="Wochentag"
                value={wochenTakt.wochentag}
                onChange={(e) => {
                  const takt = { ...wochenTakt, wochentag: Number(e.target.value) };
                  void speichereTeil({ takt }, { ...stand, takt });
                }}
              >
                {WOCHENTAGE.map((t, i) => (
                  <option key={t} value={i + 1}>
                    {t}
                  </option>
                ))}
              </select>
              <span>um</span>
              <select
                aria-label="Uhrzeit"
                value={wochenTakt.stunde}
                onChange={(e) => {
                  const takt = { ...wochenTakt, stunde: Number(e.target.value) };
                  void speichereTeil({ takt }, { ...stand, takt });
                }}
              >
                {Array.from({ length: STUNDE_MAX - STUNDE_MIN + 1 }, (_, i) => STUNDE_MIN + i).map((h) => (
                  <option key={h} value={h}>
                    {h}:00
                  </option>
                ))}
              </select>
              <span>Uhr</span>
            </div>
          )}
          <p className="ga-hilfe">{wochenTakt ? TAKT_HILFE.woche : TAKT_HILFE.sofort}</p>
        </fieldset>

        {fehler && (
          <p className="abo-fehler sa-abo-fehler" role="alert">
            {fehler}
          </p>
        )}

        <div className="sa-abo-fuss">
          {modus === "anlegen" ? (
            <>
              {!stand.gebiete.some((g) => gebietVerfuegbar(g)) && (
                <span className="sa-abo-schaetzung">
                  Bis der Storyalarm in einem deiner Gebiete startet, kommt keine Mail.
                </span>
              )}
              <button type="button" className="btn btn-ghost sa-abo-abbrechen" onClick={onClose}>
                Abbrechen
              </button>
              <button type="button" className="btn btn-primary" disabled={laeuft} onClick={anlegen}>
                {laeuft ? "Wird angelegt…" : "Abo anlegen"}
              </button>
            </>
          ) : (
            <>
              <button type="button" className="abo-linkbtn sa-abo-beenden" disabled={laeuft} onClick={beenden}>
                Abo beenden
              </button>
              {!aufAbos && (
                <Link className="sa-abo-alle" href="/abos?art=storyalarm">
                  Alle Abos
                </Link>
              )}
              <button type="button" className="btn btn-primary sa-abo-fertig" onClick={schliesse}>
                Fertig
              </button>
            </>
          )}
        </div>
      </div>
    </Popover>
  );
}
