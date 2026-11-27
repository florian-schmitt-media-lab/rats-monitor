"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useAppChrome } from "@/app/components/AppChrome";
import {
  ABO_SERVICE_URL,
  AboFehler,
  basisUrl,
  dienstKonfiguriert,
  fehlerText,
  netzFehlerText,
  normalisiereAbo,
  normalisiereAbos,
  parseJsonSicher,
  type Abo,
} from "@/lib/abo";
import { beobachtetePersonIds } from "@/lib/beobachtet";
import type { AboAusloeser } from "@/lib/abo-person";
import {
  aboFuerGremium as findeGremienAbo,
  aboFuerSitzung as findeSitzungsAbo,
  type GremienAboNutzlast,
  type GremienAusloeser,
  type Takt,
} from "@/lib/abo-gremien";
import { storyalarmAboAus } from "@/lib/abos-uebersicht";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { schreibReihe } from "@/lib/schreib-reihe";

// Der gemeinsame Zustand „wen beobachte ich" für alle Personen-Oberflächen:
// die Liste (Glocke, Pille), die Übersicht auf der Startfläche und der Knopf
// im Dossier. Vorher wusste keine dieser Stellen etwas von den Abos — der
// Knopf hieß auch dann noch „Person beobachten", wenn das Abo längst lief,
// und ein zweiter Klick legte ein Doppel-Abo an.
//
// **Er hängt bewusst NICHT in AppChrome, lädt aber trotzdem global.** In der
// Schale läge er auf JEDER Seite und würde jedem Besucher von Heute, Explorer
// und PDF-Viewer zwei Aufrufe an den Abo-Dienst aufdrücken, die dort niemand
// braucht. Deshalb liegt er hier und tut von sich aus GAR NICHTS: geladen wird
// erst, wenn eine Personen-Oberfläche `aktiviere()` ruft. Der Provider selbst
// darf global stehen, damit auch `/person/<id>` und das Modal aus dem Explorer
// denselben Zustand sehen wie die Übersicht.
//
// Der Dienst wird direkt aus dem Browser gerufen (Muster wie
// `themen-monitoring-client.tsx`): er kennt die Anmeldung nicht, deshalb
// beglaubigt sie ein kurzlebiges Token aus `GET /api/abo-token`.
//
// **Seit 2026-10 trägt er auch die Gremien- und Sitzungs-Abos** (`useAbos`,
// derselbe Kontext unter einem Namen, der zum Inhalt passt). Der Knopf auf
// Gremium- und Sitzungsseite und die Seite /abos sehen so denselben Stand.
// Ihre Schreibwege geben ihr Ergebnis samt Fehlertext ZURÜCK, statt `fehler`
// zu setzen: der gemeinsame Fehler gehört den Personen-Oberflächen, und ein
// gescheitertes Gremien-Abo soll nicht im Dossier als Warnung stehen.
// Seit 2026-10 auch das Storyalarm-Abo (eins je Adresse, `storyalarmAbo`).

/** Ergebnis eines Gremien-Schreibwegs: das neue Abo oder ein lesbarer Fehler. */
export type AboErgebnis = { ok: true; abo: Abo } | { ok: false; fehler: string; status: number | null };

/** Body für `POST /abo-storyalarm` (lib/abo-storyalarm `storyalarmNutzlast`). */
export type StoryalarmAboNutzlast = {
  gebiete: string[];
  kategorien: string[];
  nur_stark: boolean;
  takt: { art: "sofort" } | { art: "woche"; wochentag: number; stunde: number };
};

/** Teiländerung für `POST /abo/<id>/storyalarm`; `aktiv` beendet bzw. holt zurück. */
export type StoryalarmAboAenderung = Partial<StoryalarmAboNutzlast> & { aktiv?: boolean };

/** Teilmenge für `POST /abo/<id>/gremium` (empfaenger = Vollliste der Zusatz-Adressen). */
export type GremienAboAenderung = {
  takt?: Takt;
  ausloeser?: GremienAusloeser;
  empfaenger?: string[];
};

type BeobachtetWert = {
  /** Die Liste ist geladen. Vorher zeigt die Oberfläche nichts an, statt „0". */
  bereit: boolean;
  laeuft: boolean;
  fehler: string | null;
  /** Die eigenen Personen-Abos, unsortiert wie vom Dienst. */
  abos: Abo[];
  /** Die beobachteten Personen als Set — die Liste fragt je Zeile. */
  personIds: Set<string>;
  /** Laden anfordern. Idempotent, gedacht für einen Effect beim Mount. */
  aktiviere: () => void;
  /** Ein frisch angelegtes Abo übernehmen, ohne neu zu laden. */
  merkeNeu: (abo: Abo) => void;
  beende: (aboId: string) => Promise<boolean>;
  setzeAusloeser: (aboId: string, ausloeser: AboAusloeser) => Promise<boolean>;
  /** Die Liste neu holen, etwa nachdem eine andere Oberfläche Themen geändert hat. */
  ladeNeu: () => void;
  /** Das laufende Gremien-Abo zu einer Gremium-Id aus gremien.json. */
  aboFuerGremium: (gremiumId: string) => Abo | null;
  /** Das laufende Sitzungs-Abo zu einer Sitzungs-Id. */
  aboFuerSitzung: (sitzungId: string) => Abo | null;
  /** `POST /abo-gremium`. Ein 409 (gibt es schon) übernimmt das vorhandene Abo. */
  legeGremienAboAn: (nutzlast: GremienAboNutzlast) => Promise<AboErgebnis>;
  aendereGremienAbo: (aboId: string, aenderung: GremienAboAenderung) => Promise<AboErgebnis>;
  /** „Verstanden" auf eine Abmeldung einer Zusatz-Adresse. */
  quittiere: (aboId: string, email: string) => Promise<AboErgebnis>;
  /** Das eine laufende Storyalarm-Abo der Adresse (ein Abo je Adresse). */
  storyalarmAbo: Abo | null;
  /** `POST /abo-storyalarm`. Ein 409 (läuft schon) übernimmt das vorhandene Abo. */
  legeStoryalarmAboAn: (nutzlast: StoryalarmAboNutzlast) => Promise<AboErgebnis>;
  aendereStoryalarmAbo: (aboId: string, aenderung: StoryalarmAboAenderung) => Promise<AboErgebnis>;
};

const Ctx = createContext<BeobachtetWert | null>(null);

/**
 * Der Zustand der beobachteten Personen.
 *
 * `null`, wenn kein Provider darüber liegt — dann verhält sich die Oberfläche
 * wie vor diesem Feature. Kein Fehler: der Provider ist eine Zutat, keine
 * Voraussetzung.
 */
export function useBeobachtet(): BeobachtetWert | null {
  return useContext(Ctx);
}

/** Derselbe Zustand für Gremien-, Sitzungs- und Themen-Oberflächen. */
export const useAbos = useBeobachtet;

export function BeobachtetProvider({ children }: { children: React.ReactNode }) {
  const { session } = useAppChrome();
  const email = session?.email ?? "";
  const konfiguriert = dienstKonfiguriert(ABO_SERVICE_URL);

  const [gewuenscht, setGewuenscht] = useState(false);
  const [bereit, setBereit] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [abos, setAbos] = useState<Abo[]>([]);
  // Läuft schon ein Ladevorgang? Als Ref, damit zwei Konsumenten im selben
  // Render-Durchgang nicht zwei Aufrufe auslösen.
  const laedtRef = useRef(false);

  const aktiviere = useCallback(() => setGewuenscht(true), []);
  // Neu laden heißt: den geladenen Stand verwerfen, der Effekt unten holt ihn
  // dann von selbst (er wartet auf `!bereit`). Die alte Liste bleibt bis zur
  // Antwort stehen, damit nichts aufblitzt.
  const [runde, setRunde] = useState(0);
  const geladenRef = useRef<number | null>(null);
  const ladeNeu = useCallback(() => {
    setGewuenscht(true);
    setRunde((r) => r + 1);
  }, []);

  useEffect(() => {
    if (!gewuenscht || laedtRef.current) return;
    // Schon geladen, und niemand hat seitdem neu laden lassen.
    if (bereit && geladenRef.current === runde) return;
    if (!email || !konfiguriert) return;
    laedtRef.current = true;
    setLaeuft(true);
    let abgebrochen = false;

    (async () => {
      try {
        const token = await holeToken();
        const res = await fetch(`${basisUrl(ABO_SERVICE_URL)}/abos`, {
          cache: "no-store",
          credentials: "omit",
          headers: token ? { Authorization: `Bearer ${token}` } : {},
        });
        const body = parseJsonSicher(await res.text());
        if (!res.ok) {
          throw new AboFehler(
            fehlerText(res.status, body, "Die beobachteten Personen ließen sich nicht laden."),
            res.status,
            body
          );
        }
        if (abgebrochen) return;
        setAbos(normalisiereAbos(body));
        geladenRef.current = runde;
        setBereit(true);
        setFehler(null);
      } catch (err) {
        if (abgebrochen) return;
        setFehler(
          err instanceof AboFehler
            ? err.message
            : netzFehlerText("Die beobachteten Personen ließen sich nicht laden.")
        );
        // Ein abgebrochener Netzaufruf ist kein App-Fehler. Alles andere wird
        // gemeldet — nie still verschluckt.
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "beobachtete-laden" });
        }
      } finally {
        if (!abgebrochen) setLaeuft(false);
        laedtRef.current = false;
      }
    })();

    return () => {
      abgebrochen = true;
    };
  }, [gewuenscht, bereit, email, konfiguriert, runde]);

  // Meldet sich jemand ab oder wechselt die Adresse, ist die geladene Liste
  // die falsche. Sie muss weg, sonst zeigte die Glocke fremde Abos.
  useEffect(() => {
    setAbos([]);
    setBereit(false);
  }, [email]);

  const merkeNeu = useCallback((abo: Abo) => {
    setAbos((prev) => [...prev.filter((a) => a.id !== abo.id), abo]);
  }, []);

  /** Ein Aufruf an den Dienst, der ein verändertes Abo zurückgibt. */
  const schreibe = useCallback(
    async (
      pfad: string,
      nutzlast: unknown,
      fehlermeldung: string,
      breadcrumb: string,
      kontext: Record<string, unknown>
    ): Promise<Abo | null> => {
      addBreadcrumb("action", breadcrumb, kontext);
      setFehler(null);
      try {
        const token = await holeToken();
        const res = await fetch(`${basisUrl(ABO_SERVICE_URL)}${pfad}`, {
          method: "POST",
          cache: "no-store",
          credentials: "omit",
          headers: {
            "Content-Type": "application/json",
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: JSON.stringify(nutzlast),
        });
        const body = parseJsonSicher(await res.text());
        if (!res.ok) {
          throw new AboFehler(fehlerText(res.status, body, fehlermeldung), res.status, body);
        }
        const roh = (body as { abo?: unknown } | null)?.abo;
        return roh ? normalisiereAbo(roh) : null;
      } catch (err) {
        setFehler(err instanceof AboFehler ? err.message : netzFehlerText(fehlermeldung));
        if (!isTransientNetworkError(err)) {
          reportError(err, {
            action: breadcrumb,
            custom_context: {
              ...kontext,
              status: err instanceof AboFehler ? err.status : null,
            },
          });
        }
        throw err;
      }
    },
    []
  );

  const setzeAusloeser = useCallback(
    async (aboId: string, ausloeser: AboAusloeser): Promise<boolean> => {
      try {
        const neu = await schreibe(
          `/abo/${aboId}/ausloeser`,
          { ausloeser },
          "Die Auslöser ließen sich nicht ändern.",
          "beobachtet-ausloeser",
          { abo: aboId, ...ausloeser }
        );
        if (neu) setAbos((prev) => prev.map((a) => (a.id === neu.id ? neu : a)));
        return true;
      } catch {
        // Gemeldet und angezeigt hat das `schreibe` schon; hier zählt nur, dass
        // die Oberfläche ihren alten Stand behält.
        return false;
      }
    },
    [schreibe]
  );

  const beende = useCallback(async (aboId: string): Promise<boolean> => {
    addBreadcrumb("action", "beobachtet-beenden", { abo: aboId });
    setFehler(null);
    try {
      const token = await holeToken();
      const res = await fetch(`${basisUrl(ABO_SERVICE_URL)}/abo/${aboId}`, {
        method: "DELETE",
        cache: "no-store",
        credentials: "omit",
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) {
        const body = parseJsonSicher(await res.text());
        throw new AboFehler(
          fehlerText(res.status, body, "Die Beobachtung ließ sich nicht beenden."),
          res.status,
          body
        );
      }
      setAbos((prev) => prev.filter((a) => a.id !== aboId));
      return true;
    } catch (err) {
      setFehler(
        err instanceof AboFehler
          ? err.message
          : netzFehlerText("Die Beobachtung ließ sich nicht beenden.")
      );
      if (!isTransientNetworkError(err)) {
        reportError(err, {
          action: "beobachtet-beenden",
          custom_context: { abo: aboId, status: err instanceof AboFehler ? err.status : null },
        });
      }
      return false;
    }
  }, []);

  // ------------------------------------------- Gremien- und Sitzungs-Abos

  /**
   * Ein Gremien-Schreibweg. Ergebnis statt Wurf: die aufrufende Oberfläche
   * zeigt den Fehler an ihrer Stelle (Panel, Zeile). Gemeldet wird trotzdem
   * alles außer Netzabbrüchen und erwarteten Antworten (400 Prüfung, 429
   * Kontingent), die der Text schon erklärt.
   */
  const gremienRuf = useCallback(
    async (
      methode: "POST",
      pfad: string,
      nutzlast: unknown,
      fehlermeldung: string,
      breadcrumb: string,
      kontext: Record<string, unknown>,
      vorhandenBei409 = false,
    ): Promise<AboErgebnis> => {
      addBreadcrumb("action", breadcrumb, kontext);
      try {
        const token = await holeToken();
        const res = await fetch(`${basisUrl(ABO_SERVICE_URL)}${pfad}`, {
          method: methode,
          cache: "no-store",
          credentials: "omit",
          headers: {
            "Content-Type": "application/json",
            ...(token ? { Authorization: `Bearer ${token}` } : {}),
          },
          body: JSON.stringify(nutzlast),
        });
        const body = parseJsonSicher(await res.text());
        const roh = (body as { abo?: unknown } | null)?.abo;
        // 409: dieselbe Besitzerin hat dieses Gremium schon. Kein Fehler für
        // sie, das vorhandene Abo ist genau das, was sie wollte.
        if ((res.ok || (vorhandenBei409 && res.status === 409)) && roh) {
          const abo = normalisiereAbo(roh);
          setAbos((prev) => [...prev.filter((a) => a.id !== abo.id), abo]);
          return { ok: true, abo };
        }
        throw new AboFehler(fehlerText(res.status, body, fehlermeldung), res.status, body);
      } catch (err) {
        const httpFehler = err instanceof AboFehler;
        const status = httpFehler ? err.status : null;
        const erwartet = status === 400 || status === 429;
        if (!erwartet && !isTransientNetworkError(err)) {
          reportError(err, { action: breadcrumb, custom_context: { ...kontext, status } });
        }
        return {
          ok: false,
          fehler: httpFehler ? err.message : netzFehlerText(fehlermeldung),
          status,
        };
      }
    },
    [],
  );

  const legeGremienAboAn = useCallback(
    (nutzlast: GremienAboNutzlast) =>
      gremienRuf(
        "POST",
        "/abo-gremium",
        nutzlast,
        nutzlast.typ === "sitzung"
          ? "Die Sitzung ließ sich nicht abonnieren."
          : "Das Gremium ließ sich nicht abonnieren.",
        "gremien-abo-anlegen",
        { typ: nutzlast.typ, gremium: nutzlast.gremium.id, sitzung: nutzlast.sitzung?.id ?? null },
        true,
      ),
    [gremienRuf],
  );

  // Änderungen desselben Abos laufen nacheinander (lib/schreib-reihe.ts):
  // sonst überholt eine ältere Vollliste die neuere.
  const [reihe] = useState(schreibReihe);
  const aendereGremienAbo = useCallback(
    (aboId: string, aenderung: GremienAboAenderung) =>
      reihe(aboId, () => gremienRuf(
        "POST",
        `/abo/${encodeURIComponent(aboId)}/gremium`,
        aenderung,
        "Die Änderung ließ sich nicht speichern.",
        "gremien-abo-aendern",
        {
          abo: aboId,
          felder: Object.keys(aenderung).join(","),
          empfaenger: aenderung.empfaenger?.length ?? null,
        },
      )),
    [gremienRuf, reihe],
  );

  const quittiere = useCallback(
    (aboId: string, adresse: string) =>
      gremienRuf(
        "POST",
        `/abo/${encodeURIComponent(aboId)}/quittieren`,
        { email: adresse },
        "Die Abmeldung ließ sich nicht bestätigen.",
        "gremien-abo-quittieren",
        { abo: aboId },
      ),
    [gremienRuf],
  );

  // ------------------------------------------------------- Storyalarm-Abo
  // Dieselben Wege wie die Gremien-Abos (`gremienRuf`): Ergebnis statt Wurf,
  // der Dialog zeigt den Fehler an seiner Stelle.

  const legeStoryalarmAboAn = useCallback(
    (nutzlast: StoryalarmAboNutzlast) =>
      gremienRuf(
        "POST",
        "/abo-storyalarm",
        nutzlast,
        "Der Storyalarm ließ sich nicht abonnieren.",
        "storyalarm-abo-anlegen",
        { gebiete: nutzlast.gebiete.join(","), takt: nutzlast.takt.art },
        true,
      ),
    [gremienRuf],
  );

  const aendereStoryalarmAbo = useCallback(
    (aboId: string, aenderung: StoryalarmAboAenderung) =>
      reihe(aboId, () =>
        gremienRuf(
          "POST",
          `/abo/${encodeURIComponent(aboId)}/storyalarm`,
          aenderung,
          "Die Änderung ließ sich nicht speichern.",
          "storyalarm-abo-aendern",
          { abo: aboId, felder: Object.keys(aenderung).join(",") },
        ),
      ),
    [gremienRuf, reihe],
  );

  const storyalarmAbo = useMemo(() => storyalarmAboAus(abos), [abos]);

  const aboFuerGremium = useCallback((gremiumId: string) => findeGremienAbo(abos, gremiumId), [abos]);
  const aboFuerSitzung = useCallback((sitzungId: string) => findeSitzungsAbo(abos, sitzungId), [abos]);

  const wert = useMemo<BeobachtetWert>(
    () => ({
      bereit,
      laeuft,
      fehler,
      abos,
      personIds: beobachtetePersonIds(abos),
      aktiviere,
      merkeNeu,
      beende,
      setzeAusloeser,
      ladeNeu,
      aboFuerGremium,
      aboFuerSitzung,
      legeGremienAboAn,
      aendereGremienAbo,
      quittiere,
      storyalarmAbo,
      legeStoryalarmAboAn,
      aendereStoryalarmAbo,
    }),
    [
      bereit,
      laeuft,
      fehler,
      abos,
      aktiviere,
      merkeNeu,
      beende,
      setzeAusloeser,
      ladeNeu,
      aboFuerGremium,
      aboFuerSitzung,
      legeGremienAboAn,
      aendereGremienAbo,
      quittiere,
      storyalarmAbo,
      legeStoryalarmAboAn,
      aendereStoryalarmAbo,
    ]
  );

  return <Ctx.Provider value={wert}>{children}</Ctx.Provider>;
}

/**
 * Kurzlebiges Token für den Abo-Dienst, wie in `themen-monitoring-client.tsx`.
 * Kein Token heißt: der Dienst sieht uns als anonymen Besucher — die Seite
 * bleibt bedienbar, deshalb keine sichtbare Meldung. Verschluckt wird
 * trotzdem nichts.
 */
async function holeToken(): Promise<string | null> {
  try {
    const res = await fetch("/api/abo-token", { cache: "no-store" });
    if (!res.ok) return null;
    const body = (await res.json()) as { token?: string | null };
    return body.token ?? null;
  } catch (err) {
    if (!isTransientNetworkError(err)) {
      reportError(err, { action: "abo-token-holen" });
    }
    return null;
  }
}
