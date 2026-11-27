"use client";

// Die App-Schale: Kopfleiste, Anmeldezustand, Kommunen-Auswahl und das
// Feedback-Modal — einmal für die ganze Anwendung statt einmal pro Seite.
//
// WARUM ein Context und nicht Props: Bis hierher steckten Kopfleiste, Login und
// Feedback-Modal mitten in `explorer-client.tsx` und existierten auf den
// Unterseiten schlicht nicht. Sobald es vier gleichberechtigte Bereiche gibt
// (Heute, Explorer, Meine Themen, Mandatsträger), braucht jeder davon dieselbe
// Leiste, denselben Anmeldezustand und dasselbe Feedback-Modal. Ein Context ist
// hier die kleinste Lösung: die Server-Komponenten bleiben Server-Komponenten,
// und niemand muss `session` durch drei Ebenen durchreichen.
//
// Der Anmeldezustand wird GENAU EINMAL geholt (`/api/auth/me`) und geteilt —
// vorher hätte jede Seite ihren eigenen Abruf gebraucht.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { usePathname } from "next/navigation";
import AppHeader from "@/app/components/AppHeader";
import FeedbackModal, { type FeedbackContext } from "@/app/components/FeedbackModal";
import GebietModal from "@/app/components/GebietModal";
import { trackFeature } from "@/lib/analytics/tracker";
import { leseFeedbackParam, ohneFeedbackParam } from "@/lib/mail-feedback/param";
import { meldeMandAnsicht, meldeMandSeite } from "@/lib/analytics/mandatstraeger-meldung";
import {
  type Achse,
  type Darstellung,
  type DarstellungTeil,
  DARSTELLUNG_LEER,
  gleicheDarstellungAb,
  istThemePref,
  liesLokaleDarstellung,
  wendeDarstellungAn,
  wirksameDarstellung,
} from "@/lib/darstellung";
import { istTextgroesse } from "@/lib/textgroesse";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { zeigtKopfleiste } from "@/lib/navigation";
import type { Gebiet } from "@/lib/gebiet";
import { STANDARD_GEBIET, istGebietKey, type GebietKey } from "@/lib/regionen";
import { spiegleRegion } from "@/lib/region-spiegel";
import { sammelnderVersand } from "@/lib/nacheinander";
import {
  type HeuteSpalte,
  type KastenId,
  SPALTE_STANDARD,
  gleicheSpalteAb,
  geraeteSpeicher,
  liesLokaleSpalte,
  normalisiereSpalte,
  speichernVorKonto,
  spiegleSpalte,
} from "@/lib/heute-spalte";
import type { EigeneAnsicht, UserPreferences, ZuletztEintrag } from "@/lib/preferences";
import { istGebietAnsicht, type GebietAnsicht } from "@/lib/gebiet-ansicht";
import { merkeAngesehen as merkeInListe } from "@/lib/mandatstraeger-konto";

export type Session = { email: string; name: string };

/** Feldgruppen des Profils, die je für sich gespeichert werden (s. sendeProfil). */
type ProfilGruppe = "gebiet" | "ansicht" | "spalte" | "mandSeite" | "mandZuletzt" | "mandAnsichten" | "aboArt" | "gebietAnsicht";

/** Sammelfenster fürs Speichern des Gebiets (s. setzeGebiet). */
const SPEICHER_VERZOEGERUNG_MS = 600;

/**
 * Profil-PUTs dieses Tabs laufen nacheinander, damit ein späterer Stand nie
 * von einem früheren überholt wird; beim Verlassen der Seite geht, was noch
 * wartet, sofort mit (lib/nacheinander.sammelnderVersand).
 */
const profilVersand = sammelnderVersand((body, sofort) =>
  fetch("/api/preferences", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    keepalive: sofort,
  })
);

/** Wozu eine Änderung der Seitenspalte geschah: für Breadcrumb und Nutzungszählung. */
export type HeuteSpalteAnlass = {
  aktion: "hoch" | "runter" | "aus" | "ein" | "rueckgaengig" | "standard" | "offen";
  kasten: KastenId | "alle";
  weg: "menue" | "leerzustand" | "anpassen" | "kopf" | "taste";
};

type ChromeWert = {
  session: Session | null;
  loginConfigured: boolean;
  /**
   * Das persönliche Gebiet als AUSWAHL-Menge: Top-Facetten von Kommunen und
   * — mit `gemeinde:`-Präfix — einzelne Mitgliedsgemeinden (s. lib/gebiet).
   * `null` heißt „nie gewählt" und damit „alle Kommunen"; die leere Menge heißt
   * „bewusst alles abgewählt". Solange die Anmeldung noch geprüft wird, steht
   * hier ebenfalls `null` — die Ansicht zeigt also nie versehentlich zu wenig.
   */
  gebiet: Gebiet;
  /** Die Kommunen, die es beim letzten Speichern gab (Nachrück-Hinweis). */
  gebietKommunenStand: string[];
  /**
   * Das aktive GEBIET (Osnabrück / Schleswig-Holstein / Emsland) — die
   * Landkarte, auf der dieser Mensch arbeitet. Es ist EXKLUSIV: was außerhalb
   * liegt, taucht in Explorer, Feed, Sitzungen, Mandatsträgerliste und
   * Volltextsuche nirgends auf.
   *
   * Hier steht immer ein gültiger Schlüssel; „noch nie beantwortet" liest man
   * an `regionGewaehlt` ab. Bis zur Antwort gilt `STANDARD_GEBIET`.
   */
  region: GebietKey;
  /** Steht im Profil bereits ein Gebiet? Grundlage der einmaligen Frage. */
  regionGewaehlt: boolean;
  /**
   * Steht der gespeicherte Profilstand fest?
   *
   * Bis `/api/auth/me` und `/api/preferences` beantwortet sind, liefert diese
   * Schale die VORBELEGUNG: kein Login, kein Gebiet, `region` =
   * `STANDARD_GEBIET`. Fürs Anzeigen ist das richtig (lieber zu viel als eine
   * leere Seite), für jedes AUFRÄUMEN aber falsch: Ein Effekt, der einen
   * geteilten Link auf das Gebiet stutzt, würde in diesem Fenster mit dem
   * Standard-Gebiet rechnen und einem Nordfriesen seinen Sylt-Filter
   * wegwerfen, bevor sein Gebiet überhaupt bekannt ist. Solche Effekte hängen
   * deshalb an diesem Signal.
   *
   * Es wird auch bei einem Fehlschlag wahr — „wir wissen jetzt, was wir wissen
   * können".
   */
  profilGeladen: boolean;
  /**
   * Das Gebiet festlegen.
   *
   * Bei einem echten WECHSEL fällt die Kommunen-Auswahl auf „nie gewählt"
   * zurück (= alle Kommunen des neuen Gebiets) und der Nachrück-Stand wird
   * geleert: Die alte Auswahl nennt ausschließlich Kommunen der alten
   * Landkarte, sie hätte im neuen Gebiet keinen einzigen Treffer — die
   * Oberfläche stünde leer da, ohne dass jemand sähe, warum. Der geleerte Stand
   * verhindert zugleich, dass die Kommunen des neuen Gebiets am selben Tag als
   * „neu erfasst" gemeldet werden.
   *
   * Wird dagegen das BISHERIGE Gebiet bestätigt — der Regelfall bei der
   * einmaligen Frage, wo fast jeder auf „Osnabrück" klickt —, bleibt die
   * Auswahl unangetastet. Sie gehört ja genau zu dieser Landkarte. Ohne die
   * Unterscheidung verlöre am Go-Live-Tag jeder Bestandsnutzer seine gepflegte
   * Kommunen-Auswahl, nur weil er den Status quo bestätigt hat.
   */
  setzeRegion: (next: GebietKey) => void;
  /**
   * Das Gebiet neu setzen (optimistisch + persistiert). Die Ansicht rechnet die
   * neue Menge mit den reinen Helfern aus lib/gebiet aus
   * (`toggleKommuneAuswahl`/`toggleGemeindeAuswahl`) und übergibt sie hier — die
   * Schale kennt die Samtgemeinde-Regeln bewusst nicht. `kommunenStand`
   * mitgeben, wenn zugleich der Nachrück-Stand quittiert wird.
   */
  setzeGebiet: (next: Set<string> | null, kommunenStand?: string[]) => void;
  /**
   * Die wirksame Ansicht (Farbschema, Textgröße) — was gerade auf <html> steht.
   * Quelle ist das Konto; bis es geantwortet hat, der Geräte-Spiegel, den das
   * Head-Script schon vor dem ersten Paint angewendet hat (lib/darstellung).
   */
  ansicht: Darstellung;
  /** Eine Achse der Ansicht setzen: sofort sichtbar, dann ins Konto. */
  setzeAnsicht: <K extends Achse>(achse: K, wert: Darstellung[K]) => void;
  /**
   * Die Seitenspalte auf Heute (lib/heute-spalte): Reihenfolge und
   * Ausgeblendetes, wirksam (nie gewählt = Standard). Gilt aus dem
   * Gerätespiegel, sobald `heuteSpalteBereit`, und folgt dem Konto, sobald das
   * Profil geladen ist.
   */
  heuteSpalte: HeuteSpalte;
  /** Steht der Gerätestand fest? Vorher rendert Heute die Standardspalte mit Brücke. */
  heuteSpalteBereit: boolean;
  setzeHeuteSpalte: (next: HeuteSpalte, anlass: HeuteSpalteAnlass) => void;
  /**
   * Was die Mandatsträger-Seite im Konto ablegt (lib/preferences): Kacheln,
   * zuletzt angesehene Personen, eigene Ansichten. Gilt, sobald
   * `profilGeladen`; vorher leer bzw. `null` (= Standard).
   */
  mandSeite: UserPreferences["mandSeite"];
  mandZuletzt: ZuletztEintrag[];
  mandAnsichten: EigeneAnsicht[];
  setzeMandSeite: (next: NonNullable<UserPreferences["mandSeite"]>, anlass: Record<string, string>) => void;
  /** Ein geöffnetes Dossier vorn in „Zuletzt angesehen" (nur angemeldet). */
  merkeAngesehen: (personId: string) => void;
  setzeMandAnsichten: (next: EigeneAnsicht[], anlass: Record<string, string>) => void;
  /**
   * Die zuletzt gewählte Kachel unter /abos (lib/preferences `aboArt`), roh;
   * `startArt` prüft sie. Gilt, sobald `profilGeladen`.
   */
  aboArt: string | null;
  setzeAboArt: (art: string) => void;
  /**
   * Die Ansicht im Fenster „Mein Gebiet" (lib/preferences `gebietAnsicht`);
   * `startAnsicht` macht daraus die Liste, solange nichts gewählt ist.
   */
  gebietAnsicht: GebietAnsicht | null;
  setzeGebietAnsicht: (a: GebietAnsicht) => void;
  abmelden: () => void;
  oeffneFeedback: () => void;
  /**
   * Öffnet „Mein Gebiet" als bildschirmfüllendes Modal über der aktuellen Seite.
   *
   * Bewusst in der Schale und nicht je Seite: es gibt zwei Einstiege („Gebiet
   * ändern" auf Heute, das Auge im Explorer) in DIESELBE Einstellung, und der
   * Nutzer soll dabei nirgendwohin navigieren. `quelle` landet nur in der
   * Breadcrumb-Spur der nächsten Fehler-Mail.
   */
  oeffneGebiet: (quelle: string) => void;
  /**
   * Meldet den Ansichts-Kontext an, den das Feedback-Modal beim Absenden
   * abfragt (Filter, teilbarer Link, Trefferzahlen). Der Explorer liefert den
   * vollen Stand; Seiten ohne Filter melden nichts an und bekommen den
   * schlanken Standard-Kontext.
   */
  meldeFeedbackKontext: (geber: (() => FeedbackContext) | null) => void;
  /**
   * Sieht dieser Mensch die Themen-Einstiege (Themen-Register-Knopf im
   * Explorer-Kopf, Themen-Chips auf den Karten)?
   *
   * Kommt aus `/api/auth/me`, NICHT mehr als Prop aus der Server-Component:
   * die Freigabe liest das Session-Cookie, und ein Cookie-Zugriff im
   * Render-Baum nähme `/explorer` das ISR (s. app/api/auth/me/route.ts).
   * Bis die Antwort da ist, steht hier `false` — der Einstieg blitzt also
   * nie kurz auf, um dann zu verschwinden.
   */
  themenUi: boolean;
  /** Dasselbe für den „Prompt Optimization Loop"-Knopf. */
  promptLoopUi: boolean;
  /** Ziel dieses Knopfes; ohne Wert erscheint er auch bei Freigabe nicht. */
  promptLoopUrl: string | null;
  /**
   * Die Vorlagenarten, für die sich eine FEHLENDE Kurzzusammenfassung auf Zuruf
   * erzeugen lässt (`summary_prompt.PROMPTS`, über das publizierte Artefakt).
   *
   * Kommt aus derselben `/api/auth/me`-Antwort wie die Beta-Freigaben, und aus
   * demselben Grund: der Artefakt-Loader liest mit `cache: "no-store"` und hätte
   * `/explorer` das Vorrendern genommen. Leer heißt „keine Auskunft" — dann
   * bietet keine Karte das Erstellen an (s. lib/summary-ui.summaryAnsicht).
   */
  zusammenfassbareArten: string[];
  /**
   * Eigene Nutzungs-Identität für das PostHog-Browser-Skript (PosthogTracker):
   * Pseudonym und ob das Konto auf der Ausschlussliste steht. `null`, solange
   * `/api/auth/me` nicht geantwortet hat oder niemand angemeldet ist.
   */
  nutzung: { pseudonym: string | null; ausgeschlossen: boolean; testkonto: boolean } | null;
};

const Ctx = createContext<ChromeWert | null>(null);

/**
 * Der Kontext selbst, für Bausteine, die auch OHNE Schale gerendert werden
 * dürfen (ZuletztMerken im Dossier): `useContext` liefert dann `null`, statt
 * wie `useAppChrome` zu werfen.
 */
export const ChromeKontext = Ctx;

export function useAppChrome(): ChromeWert {
  const wert = useContext(Ctx);
  if (!wert) {
    throw new Error("useAppChrome außerhalb von <AppChrome> benutzt");
  }
  return wert;
}

export default function AppChrome({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [session, setSession] = useState<Session | null>(null);
  const [loginConfigured, setLoginConfigured] = useState(false);
  const [gebiet, setGebietState] = useState<Gebiet>(null);
  const [gebietKommunenStand, setGebietKommunenStand] = useState<string[]>([]);
  // Roh aus dem Profil: `null` heißt „noch nie beantwortet" (s. setzeRegion).
  const [region, setRegionState] = useState<GebietKey | null>(null);
  // Steht der Profilstand fest? Siehe `profilGeladen` im Context-Typ.
  const [profilGeladen, setProfilGeladen] = useState(false);
  const [loginNotice, setLoginNotice] = useState<"" | "denied" | "error">("");
  // Die zwei Beta-Freigaben kommen aus derselben /api/auth/me-Antwort (s. dort:
  // sie lesen Cookies und hätten /explorer sonst von ISR ausgeschlossen).
  // Startwert `false` heißt „noch nicht geprüft" — die Einstiege erscheinen
  // also nie kurz und verschwinden dann wieder.
  const [beta, setBeta] = useState<{
    themenUi: boolean;
    promptLoopUi: boolean;
    promptLoopUrl: string | null;
    zusammenfassbareArten: string[];
  }>({ themenUi: false, promptLoopUi: false, promptLoopUrl: null, zusammenfassbareArten: [] });
  const [nutzung, setNutzung] = useState<ChromeWert["nutzung"]>(null);
  const [feedbackOpen, setFeedbackOpen] = useState(false);
  // Token aus `?feedback-mail=` (Knopf in den Abo-Mails), null = normales Feedback.
  const [feedbackMailToken, setFeedbackMailToken] = useState<string | null>(null);
  const [gebietOffen, setGebietOffen] = useState(false);
  // Die GEWÄHLTE Ansicht, je Achse `null` = nie gewählt (s. lib/darstellung).
  // Startwert leer, damit Server und erster Client-Render gleich sind; die
  // Attribute auf <html> stehen da längst (Head-Script).
  const [ansichtWahl, setAnsichtWahl] = useState<DarstellungTeil>(DARSTELLUNG_LEER);
  // Die Seitenspalte auf Heute, `null` = nie angepasst (s. lib/heute-spalte).
  // Startwert leer, damit Server und erster Client-Render gleich sind; die
  // Brücke des Head-Scripts hält die Spalte bis dahin richtig.
  const [spalteWahl, setSpalteWahl] = useState<HeuteSpalte | null>(null);
  const [spalteBereit, setSpalteBereit] = useState(false);
  // Mandatsträger-Seite (lib/preferences: mandSeite, mandZuletzt, mandAnsichten).
  const [mandSeite, setMandSeiteState] = useState<UserPreferences["mandSeite"]>(null);
  const [mandZuletzt, setMandZuletztState] = useState<ZuletztEintrag[]>([]);
  const [mandAnsichten, setMandAnsichtenState] = useState<EigeneAnsicht[]>([]);
  const mandSeiteRef = useRef(mandSeite);
  mandSeiteRef.current = mandSeite;
  const mandZuletztRef = useRef(mandZuletzt);
  mandZuletztRef.current = mandZuletzt;
  const mandAnsichtenRef = useRef(mandAnsichten);
  mandAnsichtenRef.current = mandAnsichten;
  const [aboArt, setAboArtState] = useState<string | null>(null);
  const aboArtRef = useRef(aboArt);
  aboArtRef.current = aboArt;
  const [gebietAnsicht, setGebietAnsichtState] = useState<GebietAnsicht | null>(null);
  const gebietAnsichtRef = useRef(gebietAnsicht);
  gebietAnsichtRef.current = gebietAnsicht;
  // Erst nach dem Profil darf „Zuletzt angesehen" schreiben: vorher kennt
  // der Tab die Liste des Kontos nicht und überschriebe sie mit einer Person.
  const mandGeladen = useRef(false);

  // Synchron nachgeführte Referenz, damit mehrere schnelle Umschaltungen nicht
  // auf einem veralteten Closure-Stand rechnen (sonst ginge eine davon sowohl
  // lokal als auch im PUT verloren).
  const gebietRef = useRef<Gebiet>(gebiet);
  gebietRef.current = gebiet;
  const standRef = useRef(gebietKommunenStand);
  standRef.current = gebietKommunenStand;
  const regionRef = useRef<GebietKey | null>(region);
  regionRef.current = region;
  // Das Gebiet aus dem Profil auf dem Gerät spiegeln: damit startet der
  // Explorer beim nächsten Aufruf seinen Download, bevor das Profil da ist
  // (lib/region-spiegel.ts). Nur ein BEKANNTES Gebiet: ohne Anmeldung (etwa
  // auf /anmelden nach abgelaufener Sitzung) oder bei gescheitertem Profil ist
  // `region` null, und eine Vermutung überschriebe den richtigen Spiegel.
  useEffect(() => {
    if (profilGeladen && session && region !== null) spiegleRegion(region);
  }, [profilGeladen, session, region]);
  const ansichtRef = useRef<DarstellungTeil>(ansichtWahl);
  ansichtRef.current = ansichtWahl;
  // Welche Achse hat dieser Mensch in DIESER Sitzung schon selbst gesetzt? Eine
  // solche Wahl schlägt die später eintreffende Kontoantwort.
  const ansichtBeruehrt = useRef<Record<Achse, boolean>>({ theme: false, textgroesse: false });
  const spalteRef = useRef<HeuteSpalte | null>(spalteWahl);
  spalteRef.current = spalteWahl;
  // Wie `ansichtBeruehrt`: eine Änderung in DIESER Sitzung schlägt die Kontoantwort.
  const spalteBeruehrt = useRef(false);
  // Nur einen Kasten aufgeklappt: dann gewinnt das Konto, nur `offen` bleibt
  // (gleicheSpalteAb). Sonst überschriebe ein Klick vor der Kontoantwort eine
  // Umsortierung von einem anderen Gerät mit dem alten Spiegel.
  const spalteOffenBeruehrt = useRef(false);
  // Ist das Konto schon mit dem Gerätespiegel abgeglichen? Vorher geht bloßes
  // Aufklappen nicht hoch (lib/heute-spalte.speichernVorKonto).
  const spalteAbgeglichen = useRef(false);
  const speicherTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Der Kontext-Geber liegt in einer Ref, nicht im State: eine Seite meldet ihn
  // im Effect an, und ein State-Update würde dabei einen zusätzlichen Render
  // der ganzen Schale auslösen.
  const feedbackGeber = useRef<(() => FeedbackContext) | null>(null);
  const meldeFeedbackKontext = useCallback(
    (geber: (() => FeedbackContext) | null) => {
      feedbackGeber.current = geber;
    },
    []
  );

  // Welche Feldgruppen seit dem letzten PUT geändert wurden (s. sendeProfil).
  const offeneGruppen = useRef<Set<ProfilGruppe>>(new Set());

  /**
   * Schickt die geänderten Feldgruppen des Profils aus den Refs — und NUR
   * diese: die Route ändert nur mitgeschickte Felder
   * (lib/preferences.mergePreferences). Eine Textgröße, die jemand wählt, bevor
   * sein Profil geladen ist oder in einem seit Stunden offenen Tab, schreibt
   * damit nie einen veralteten Gebietsstand zurück. Innerhalb der Gruppe
   * „gebiet" gehen weiterhin alle drei Felder zusammen: ein Gebietswechsel
   * setzt `gebiet` bewusst auf null und muss das auch schreiben.
   *
   * `keepalive`: beim Verlassen der Seite (s. pagehide unten), damit der PUT
   * das Neuladen überlebt.
   */
  const sendeProfil = useCallback((keepalive: boolean) => {
    if (speicherTimer.current !== null) {
      clearTimeout(speicherTimer.current);
      speicherTimer.current = null;
    }
    const gruppen = offeneGruppen.current;
    // Beim Verlassen auch ohne offene Gruppe: ein Stand kann noch in der
    // Reihe warten (profilVersand.jetzt nimmt ihn mit).
    if (gruppen.size === 0 && !keepalive) return;
    offeneGruppen.current = new Set();
    const body: Record<string, unknown> = {};
    if (gruppen.has("gebiet")) {
      const g = gebietRef.current;
      body.gebiet = g === null ? null : [...g];
      body.gebietKommunenStand = standRef.current;
      body.region = regionRef.current;
    }
    if (gruppen.has("ansicht")) {
      body.theme = ansichtRef.current.theme;
      body.textgroesse = ansichtRef.current.textgroesse;
    }
    if (gruppen.has("spalte") && spalteRef.current) {
      body.heuteSpalte = spalteRef.current;
    }
    // Drei eigene Gruppen: „Zuletzt angesehen" ändert sich bei jedem Dossier,
    // die eigenen Ansichten selten. Ein veralteter Tab, der gerade ein
    // Dossier öffnet, schreibt so nie eine alte Ansichten-Liste zurück.
    if (gruppen.has("mandSeite") && mandSeiteRef.current) body.mandSeite = mandSeiteRef.current;
    if (gruppen.has("mandZuletzt")) body.mandZuletzt = mandZuletztRef.current;
    if (gruppen.has("mandAnsichten")) body.mandAnsichten = mandAnsichtenRef.current;
    if (gruppen.has("aboArt") && aboArtRef.current) body.aboArt = aboArtRef.current;
    if (gruppen.has("gebietAnsicht") && gebietAnsichtRef.current) body.gebietAnsicht = gebietAnsichtRef.current;
    const laeuft = keepalive ? profilVersand.jetzt(body) : profilVersand.spaeter(body);
    laeuft
      ?.then((res) => {
        if (res && !res.ok) throw new Error(`preferences PUT ${res.status}`);
      })
      .catch((err) => {
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "save-preferences", gruppen: [...gruppen].join(",") });
        }
      });
  }, []);

  /**
   * Die Anzeige folgt sofort, das Speichern sammelt sich. Auf der Seite
   * /gebiet setzt man eine Region mit einem Klick auf ein Dutzend Häkchen —
   * ohne Sammeln wären das ein Dutzend PUTs, jedes davon ein Lesen und ein
   * Schreiben im Bucket. Der letzte Stand gewinnt, mehr braucht es nicht.
   */
  const speichereSpaeter = useCallback(
    (gruppe: ProfilGruppe) => {
      offeneGruppen.current.add(gruppe);
      if (speicherTimer.current !== null) clearTimeout(speicherTimer.current);
      speicherTimer.current = setTimeout(() => sendeProfil(false), SPEICHER_VERZOEGERUNG_MS);
    },
    [sendeProfil]
  );

  // Wer eine Wahl trifft und sofort neu lädt oder den Tab schließt, verlöre sie
  // sonst im Sammelfenster: beim nächsten Laden gewänne der alte Kontowert.
  useEffect(() => {
    const beimVerlassen = () => sendeProfil(true);
    window.addEventListener("pagehide", beimVerlassen);
    return () => window.removeEventListener("pagehide", beimVerlassen);
  }, [sendeProfil]);

  // Einmal beim Mount: Anmeldezustand holen, bei Anmeldung die gespeicherte
  // Kommunen-Auswahl dazu. Schlägt das fehl, bleibt die Seite die ganz normale
  // öffentliche Ansicht → nur nicht-transiente Fehler melden.
  useEffect(() => {
    const p = new URLSearchParams(window.location.search).get("login");
    if (p === "denied" || p === "error") setLoginNotice(p);

    // Der Explorer-Warmlauf läuft vor dem Bundle und kann `reportError` noch
    // nicht rufen; er legt einen Fehlschlag deshalb am `window` ab (s.
    // lib/vorladen.ts). Hier ist die erste Stelle, an der er gemeldet werden
    // kann. Transiente Netzfehler bleiben wie überall sonst draußen — und die
    // Marke wird gelöscht, damit ein Bereichswechsel sie nicht erneut meldet.
    // Was danach scheitert (die Downloads enden meist erst nach dem Mount),
    // meldet der Warmlauf über `__vorladenMelde` direkt.
    const w = window as { __vorladenFehler?: string; __vorladenMelde?: (s: string) => void };
    const meldeVorladen = (nachricht: string) => {
      const err = new Error(`Explorer-Warmlauf: ${nachricht}`);
      if (!isTransientNetworkError(err)) reportError(err, { action: "explorer-vorladen" });
    };
    const vorladenFehler = w.__vorladenFehler;
    if (vorladenFehler) {
      delete w.__vorladenFehler;
      meldeVorladen(vorladenFehler);
    }
    w.__vorladenMelde = meldeVorladen;

    // Der Geräte-Spiegel der Ansicht: gilt, bis das Konto geantwortet hat.
    const lokaleAnsicht = liesLokaleDarstellung();
    ansichtRef.current = lokaleAnsicht;
    setAnsichtWahl(lokaleAnsicht);

    // Dasselbe für die Seitenspalte auf Heute (lib/heute-spalte).
    const lokaleSpalte = liesLokaleSpalte(geraeteSpeicher());
    spalteRef.current = lokaleSpalte;
    setSpalteWahl(lokaleSpalte);
    setSpalteBereit(true);

    let abgebrochen = false;
    (async () => {
      try {
        const meRes = await fetch("/api/auth/me");
        if (!meRes.ok) return;
        const me = await meRes.json();
        if (abgebrochen) return;
        setLoginConfigured(Boolean(me.loginConfigured));
        setSession(me.user ?? null);
        setBeta({
          themenUi: Boolean(me.themenUi),
          promptLoopUi: Boolean(me.promptLoopUi),
          promptLoopUrl: typeof me.promptLoopUrl === "string" ? me.promptLoopUrl : null,
          // Nur ein echtes String-Array zählt; alles andere heißt „keine
          // Auskunft" und damit: nirgends einen Erstellen-Knopf zeigen.
          zusammenfassbareArten: Array.isArray(me.zusammenfassbareArten)
            ? me.zusammenfassbareArten.filter((a: unknown) => typeof a === "string")
            : [],
        });
        if (me.nutzung && typeof me.nutzung === "object") {
          setNutzung({
            pseudonym: typeof me.nutzung.pseudonym === "string" ? me.nutzung.pseudonym : null,
            ausgeschlossen: Boolean(me.nutzung.ausgeschlossen),
            testkonto: Boolean(me.nutzung.testkonto),
          });
        }
        if (me.user) {
          const prefRes = await fetch("/api/preferences");
          if (prefRes.ok) {
            const prefs = await prefRes.json();
            if (!abgebrochen) {
              // Nur ein echtes Array wird zur Auswahl; alles andere heißt „nie
              // gewählt" = alle Kommunen. Die Migration aus dem Alt-Feld
              // `hiddenStaedte` hat die Route beim Lesen schon erledigt.
              setGebietState(
                Array.isArray(prefs.gebiet) ? new Set<string>(prefs.gebiet) : null
              );
              setGebietKommunenStand(
                Array.isArray(prefs.gebietKommunenStand) ? prefs.gebietKommunenStand : []
              );
              // Ein Bestandsprofil kennt das Feld nicht — dann bleibt es bei
              // `null`, und die Heute-Ansicht stellt die einmalige Frage.
              setRegionState(istGebietKey(prefs.region) ? prefs.region : null);
              // Ansicht: Konto gegen Gerät abgleichen (Regel und Warum in
              // lib/darstellung.gleicheDarstellungAb).
              const { wirksam, hochladen } = gleicheDarstellungAb(
                {
                  theme: istThemePref(prefs.theme) ? prefs.theme : null,
                  textgroesse: istTextgroesse(prefs.textgroesse) ? prefs.textgroesse : null,
                },
                ansichtRef.current,
                ansichtBeruehrt.current
              );
              ansichtRef.current = wirksam;
              setAnsichtWahl(wirksam);
              wendeDarstellungAn(wirksam);
              if (hochladen) speichereSpaeter("ansicht");
              // Seitenspalte: dieselbe Regel (lib/heute-spalte.gleicheSpalteAb).
              const spalte = gleicheSpalteAb(
                prefs.heuteSpalte ? normalisiereSpalte(prefs.heuteSpalte) : null,
                spalteRef.current,
                spalteBeruehrt.current,
                spalteOffenBeruehrt.current
              );
              if (spalte.wirksam) spiegleSpalte(geraeteSpeicher(), spalte.wirksam);
              spalteRef.current = spalte.wirksam;
              setSpalteWahl(spalte.wirksam);
              spalteAbgeglichen.current = true;
              if (spalte.hochladen) speichereSpaeter("spalte");
              // Mandatsträger-Seite: das Konto ist die einzige Quelle (kein
              // Gerätespiegel; die Seite zeigt erst nach dem Profil).
              setMandSeiteState(prefs.mandSeite ?? null);
              setMandZuletztState(Array.isArray(prefs.mandZuletzt) ? prefs.mandZuletzt : []);
              setMandAnsichtenState(Array.isArray(prefs.mandAnsichten) ? prefs.mandAnsichten : []);
              // Eine Wahl in DIESER Sitzung (Klick vor dem Profil) schlägt das Konto.
              // Sie war vor dem Profil noch nicht speicherbar und geht jetzt hoch.
              if (aboArtRef.current === null) setAboArtState(typeof prefs.aboArt === "string" ? prefs.aboArt : null);
              else if (aboArtRef.current !== prefs.aboArt) speichereSpaeter("aboArt");
              if (gebietAnsichtRef.current === null) setGebietAnsichtState(istGebietAnsicht(prefs.gebietAnsicht) ? prefs.gebietAnsicht : null);
              else if (gebietAnsichtRef.current !== prefs.gebietAnsicht) speichereSpaeter("gebietAnsicht");
              mandGeladen.current = true;
            }
          }
        }
      } catch (err) {
        if (!isTransientNetworkError(err)) reportError(err, { action: "load-session" });
      } finally {
        // AUCH im Fehlerfall und ohne Anmeldung: „geladen" heißt „wir wissen
        // jetzt, was wir wissen können", nicht „es hat geklappt". Sonst
        // warteten die Aufräum-Effekte, die daran hängen, für immer — und ein
        // geteilter Link behielte auf ewig einen Filter, der nicht zum Gebiet
        // passt.
        if (!abgebrochen) setProfilGeladen(true);
      }
    })();
    return () => {
      abgebrochen = true;
    };
  }, [speichereSpaeter]);

  const setzeGebiet = useCallback(
    (next: Set<string> | null, kommunenStand?: string[]) => {
      const stand = kommunenStand ?? standRef.current;
      gebietRef.current = next;
      standRef.current = stand;
      setGebietState(next);
      setGebietKommunenStand(stand);

      addBreadcrumb("action", "gebiet-geaendert", { anzahl: next ? next.size : null });
      speichereSpaeter("gebiet");
    },
    [speichereSpaeter]
  );

  const setzeRegion = useCallback(
    (next: GebietKey) => {
      // Verglichen wird die WIRKSAME Region, nicht der Rohwert: `null` heißt
      // „noch nie beantwortet" und wirkt als Standard-Gebiet. Wer das
      // Standard-Gebiet bestätigt, wechselt nichts — und darf deshalb auch
      // nichts verlieren.
      const vorher = regionRef.current ?? STANDARD_GEBIET;
      const wechsel = next !== vorher;
      addBreadcrumb("action", "region-gesetzt", { region: next, wechsel });
      regionRef.current = next;
      setRegionState(next);
      if (wechsel) {
        gebietRef.current = null;
        standRef.current = [];
        setGebietState(null);
        setGebietKommunenStand([]);
      }
      speichereSpaeter("gebiet");
    },
    [speichereSpaeter]
  );

  const setzeAnsicht = useCallback(
    <K extends Achse>(achse: K, wert: Darstellung[K]) => {
      const next = { ...ansichtRef.current, [achse]: wert };
      ansichtRef.current = next;
      ansichtBeruehrt.current = { ...ansichtBeruehrt.current, [achse]: true };
      setAnsichtWahl(next);
      wendeDarstellungAn(next);
      addBreadcrumb("action", "ansicht-geaendert", { achse, wert });
      trackFeature("ansicht_geaendert", { achse, wert });
      speichereSpaeter("ansicht");
    },
    [speichereSpaeter]
  );

  const setzeHeuteSpalte = useCallback(
    (next: HeuteSpalte, anlass: HeuteSpalteAnlass) => {
      spalteRef.current = next;
      if (anlass.aktion === "offen") spalteOffenBeruehrt.current = true;
      else spalteBeruehrt.current = true;
      setSpalteWahl(next);
      spiegleSpalte(geraeteSpeicher(), next);
      addBreadcrumb("action", "heute-spalte", anlass);
      trackFeature("heute_spalte_geaendert", anlass);
      if (spalteAbgeglichen.current || speichernVorKonto(anlass.aktion)) speichereSpaeter("spalte");
    },
    [speichereSpaeter]
  );

  const setzeMandSeite = useCallback(
    (next: NonNullable<UserPreferences["mandSeite"]>, anlass: Record<string, string>) => {
      mandSeiteRef.current = next;
      setMandSeiteState(next);
      addBreadcrumb("action", "mandatstraeger-kacheln", anlass);
      meldeMandSeite(anlass);
      if (mandGeladen.current) speichereSpaeter("mandSeite");
    },
    [speichereSpaeter]
  );

  const merkeAngesehen = useCallback(
    (personId: string) => {
      if (!mandGeladen.current) return;
      const next = merkeInListe(mandZuletztRef.current, personId, new Date().toISOString());
      mandZuletztRef.current = next;
      setMandZuletztState(next);
      speichereSpaeter("mandZuletzt");
    },
    [speichereSpaeter]
  );

  const setzeMandAnsichten = useCallback(
    (next: EigeneAnsicht[], anlass: Record<string, string>) => {
      mandAnsichtenRef.current = next;
      setMandAnsichtenState(next);
      addBreadcrumb("action", "mandatstraeger-ansichten", anlass);
      meldeMandAnsicht(anlass.aktion);
      if (mandGeladen.current) speichereSpaeter("mandAnsichten");
    },
    [speichereSpaeter]
  );

  const setzeAboArt = useCallback(
    (art: string) => {
      aboArtRef.current = art;
      setAboArtState(art);
      // Wie bei der Mandatsträger-Seite erst nach dem Profil: ohne Anmeldung
      // gibt es kein Konto, in das die Wahl gehörte.
      if (mandGeladen.current) speichereSpaeter("aboArt");
    },
    [speichereSpaeter]
  );

  const setzeGebietAnsicht = useCallback(
    (a: GebietAnsicht) => {
      gebietAnsichtRef.current = a;
      setGebietAnsichtState(a);
      if (mandGeladen.current) speichereSpaeter("gebietAnsicht");
    },
    [speichereSpaeter]
  );

  const abmelden = useCallback(() => {
    addBreadcrumb("action", "logout", {});
    // Die PostHog-Identität lösen, bevor der Nächste am selben Rechner arbeitet.
    void import("@/lib/analytics/posthog-client").then(({ beendePosthog }) => beendePosthog());
    fetch("/api/auth/google/logout", { method: "POST" })
      .then(() => window.location.reload())
      .catch((err) => reportError(err, { action: "logout" }));
  }, []);

  const oeffneFeedback = useCallback(() => setFeedbackOpen(true), []);

  // Der Knopf „Feedback zu dieser Mail geben" einer Abo-Mail führt auf
  // `/?feedback-mail=<token>`: Dialog im Mail-Modus öffnen und den Parameter
  // aus der Adresse nehmen, damit Neuladen oder Teilen ihn nicht erneut öffnet.
  // Bewusst `window.location` statt `useSearchParams`: AppChrome umschließt
  // jede Seite, und `useSearchParams` hier zöge alle in den Client-Bailout.
  useEffect(() => {
    const token = leseFeedbackParam(window.location.search);
    if (token === null) return;
    addBreadcrumb("navigation", "feedback-aus-mail", {});
    setFeedbackMailToken(token);
    setFeedbackOpen(true);
    const { pathname, search, hash } = window.location;
    window.history.replaceState(window.history.state, "", ohneFeedbackParam(pathname + search + hash));
  }, []);

  const oeffneGebiet = useCallback((quelle: string) => {
    addBreadcrumb("action", "gebiet-modal-oeffnen", {
      quelle,
      anzahl: gebietRef.current ? gebietRef.current.size : null,
    });
    setGebietOffen(true);
  }, []);

  const wert = useMemo<ChromeWert>(
    () => ({
      session,
      loginConfigured,
      gebiet,
      gebietKommunenStand,
      region: region ?? STANDARD_GEBIET,
      regionGewaehlt: region !== null,
      profilGeladen,
      setzeRegion,
      setzeGebiet,
      ansicht: wirksameDarstellung(ansichtWahl),
      setzeAnsicht,
      heuteSpalte: spalteWahl ?? SPALTE_STANDARD,
      heuteSpalteBereit: spalteBereit,
      setzeHeuteSpalte,
      mandSeite,
      mandZuletzt,
      mandAnsichten,
      setzeMandSeite,
      merkeAngesehen,
      setzeMandAnsichten,
      aboArt,
      setzeAboArt,
      gebietAnsicht,
      setzeGebietAnsicht,
      abmelden,
      oeffneFeedback,
      oeffneGebiet,
      meldeFeedbackKontext,
      themenUi: beta.themenUi,
      promptLoopUi: beta.promptLoopUi,
      promptLoopUrl: beta.promptLoopUrl,
      zusammenfassbareArten: beta.zusammenfassbareArten,
      nutzung,
    }),
    [
      session,
      loginConfigured,
      gebiet,
      gebietKommunenStand,
      region,
      profilGeladen,
      setzeRegion,
      setzeGebiet,
      ansichtWahl,
      setzeAnsicht,
      spalteWahl,
      spalteBereit,
      setzeHeuteSpalte,
      mandSeite,
      mandZuletzt,
      mandAnsichten,
      setzeMandSeite,
      merkeAngesehen,
      setzeMandAnsichten,
      aboArt,
      setzeAboArt,
      gebietAnsicht,
      setzeGebietAnsicht,
      abmelden,
      oeffneFeedback,
      oeffneGebiet,
      meldeFeedbackKontext,
      beta,
      nutzung,
    ]
  );

  const mitKopf = zeigtKopfleiste(pathname ?? "/");

  return (
    <Ctx.Provider value={wert}>
      {loginNotice && (
        <div className={`login-notice login-notice-${loginNotice}`} role="alert">
          <span>
            {loginNotice === "denied"
              ? "Dieses Google-Konto ist für den Ratsmonitor nicht freigeschaltet. Der Zugang ist Konten der Redaktion vorbehalten."
              : "Die Anmeldung hat nicht geklappt. Bitte versuche es noch einmal."}
          </span>
          <button
            type="button"
            className="login-notice-x"
            aria-label="Hinweis schließen"
            title="Hinweis schließen"
            onClick={() => setLoginNotice("")}
          >
            ×
          </button>
        </div>
      )}
      {mitKopf && <AppHeader />}
      {children}
      {/* Das Modal hängt bewusst hier und nicht in der Kopfleiste: es überlebt
          so einen Bereichswechsel nicht ungewollt, bleibt aber unabhängig davon,
          ob die Kopfleiste auf dieser Seite überhaupt gezeigt wird. */}
      {/* „Mein Gebiet" liegt aus demselben Grund hier: beide Einstiege sollen
          dasselbe Modal öffnen, ohne dass die Seite dahinter wechselt. */}
      <GebietModal open={gebietOffen} onClose={() => setGebietOffen(false)} />
      <FeedbackModal
        open={feedbackOpen}
        mailToken={feedbackMailToken}
        onClose={() => {
          setFeedbackOpen(false);
          setFeedbackMailToken(null);
        }}
        getContext={() =>
          feedbackGeber.current?.() ?? {
            filters: [],
            shareUrl: typeof window === "undefined" ? "" : window.location.href,
            counts: { shown: 0, total: 0 },
          }
        }
      />
    </Ctx.Provider>
  );
}
