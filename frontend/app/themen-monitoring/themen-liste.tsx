"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AboFehler,
  DEFAULT_RHYTHMUS,
  abosPfad,
  leereListeText,
  normalisiereAbos,
  normalisiereRueckblick,
  regelKurzfassung,
  rhythmusLabel,
  teileAbos,
  type Abo,
  type Rueckblick,
} from "@/lib/abo";
import { teileNachTyp } from "@/lib/abo-person";
import {
  abweichungsHinweis,
  aboGebietFuer,
  gebietsLabel,
  istGeteilt,
  normalisiereGebiet,
  normalisiereGeteilteThemen,
  ohneEigene,
  standSatz as geteiltStandSatz,
  type GeteiltesThema,
} from "@/lib/abo-teilen";
import {
  bearbeitenHref,
  geaendertAusSuche,
  neuHref,
  THEMEN_UEBERSICHT,
  titelAusSuche,
} from "@/lib/themen-seite";
import { kartenLaufText } from "@/lib/themen-karte";
import { formatDatum } from "@/lib/format-date";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeThemenAktion } from "@/lib/analytics/call-sites";
import { useAppChrome } from "@/app/components/AppChrome";
import { useAboDienst } from "./abo-dienst";
import { Ladeanzeige } from "./teile";
import { ThemenKarte } from "./themen-karte";

// Die Themen-Liste, seit 2026-10 die Tafel unter der Kachel „Themen" auf /abos
// (mockups/src/gremien-abos/variante-G.html). Vorher war sie die ganze Seite
// „Meine Themen" auf /themen-monitoring, die jetzt dorthin umleitet; der Aufbau
// innen ist unverändert (Entwurf `mockups/meine-themen-varianten/
// variante-4-kombination.html`). Sie VERWALTET nur:
//
//   - oben eine Eingabezeile; „Thema prüfen" führt auf `/themen-monitoring/neu`
//     (der Anlege-Flow stand vorher als fünf Blöcke über der Liste),
//   - darunter drei Reiter — Deine Themen, Themen der Redaktion, Beispiele —,
//     die sich denselben Platz teilen, statt sich zu stapeln,
//   - jedes Thema als kompakte Karte (`themen-karte.tsx`): „Bearbeiten" und das
//     Menü „…" stehen im Kopf, die Trefferzahl klappt zu den Dokumenten auf.
//
// Beobachtete Personen kommen hier nicht mehr vor: sie werden seit 2026-08-12
// im Bereich Mandatsträger verwaltet. Person-Abos liegen aber weiterhin in
// derselben Dienst-Liste und müssen deshalb aktiv HERAUSGEFILTERT werden
// (`teileNachTyp`), sonst stünden sie namenlos zwischen den Themen.

type Props = {
  serviceUrl: string;
  konfiguriert: boolean;
  /** Die Liste hat sich geändert (angelegt, gelöscht, übernommen): die Kacheln zählen neu. */
  onGeaendert?: () => void;
};

type Reiter = "deine" | "redaktion" | "beispiele";

export function ThemenListe({ serviceUrl, konfiguriert, onGeaendert }: Props) {
  const router = useRouter();
  const dienst = useAboDienst(serviceUrl);
  const { ruf, starte, behandleFehler, laufend, sekunden, gesperrt, fehler, meldung, setMeldung } =
    dienst;

  // Die Adresse kommt aus der Anmeldung. Die App-Schale hält den Anmeldezustand
  // ohnehin für die ganze App — ein zweiter /api/auth/me-Aufruf wäre Verdopplung.
  const { session, gebiet, region } = useAppChrome();
  const listenEmail = session?.email ?? "";

  const [satz, setSatz] = useState("");
  const [reiter, setReiter] = useState<Reiter>("deine");
  const [abos, setAbos] = useState<Abo[]>([]);
  const [rueckblicke, setRueckblicke] = useState<Record<string, Rueckblick>>({});
  const [geteilteThemen, setGeteilteThemen] = useState<GeteiltesThema[]>([]);
  // Id des eben auf dem Bearbeiten-Bildschirm gespeicherten Themas: seine
  // Karte trägt „gerade geändert", bis die Seite neu geladen wird.
  const [geaendertId, setGeaendertId] = useState("");

  // Bestätigung nach der Rückkehr vom Anlege-Bildschirm. Sie reist als `?neu=`
  // in der Adresse mit (den Seitenwechsel überlebt kein Zustand) und wird
  // gleich wieder weggeräumt, damit ein Neuladen sie nicht wiederholt.
  useEffect(() => {
    const suche = window.location.search;
    const angelegt = titelAusSuche(suche);
    const { titel: geaendert, id } = geaendertAusSuche(suche);
    if (!angelegt && !geaendert) return;
    setGeaendertId(id);
    setMeldung(
      angelegt
        ? `Thema „${angelegt}“ abonniert. Neue Vorlagen und Protokolle kommen per Mail.`
        : `Thema „${geaendert}“ geändert. Ab dem nächsten Lauf gilt die neue Regel.`
    );
    window.history.replaceState(null, "", THEMEN_UEBERSICHT);
  }, [setMeldung]);

  // --------------------------------------------------------------- Aktionen

  // Abo-Liste. Auch OHNE Adresse geladen: der Dienst liefert dann die
  // Beispiel-Abos samt fertigem Rückblick, an denen ein neuer Besucher sofort
  // sieht, was das Werkzeug leistet, statt vor einer leeren Liste zu stehen.
  const ladeAbos = useCallback(
    async (fuer: string) => {
      try {
        const body = await ruf(abosPfad(fuer), { method: "GET" },
          "Die Abo-Liste konnte nicht geladen werden.");
        setAbos(normalisiereAbos(body));
      } catch (err) {
        behandleFehler(err, "abo-liste-laden", "Die Abo-Liste konnte nicht geladen werden.");
      }
    },
    [ruf, behandleFehler]
  );

  // Ändert sich die Liste nach dem ersten Laden, ziehen die Kacheln auf /abos nach.
  const ersteListe = useRef(true);
  useEffect(() => {
    if (ersteListe.current) {
      ersteListe.current = false;
      return;
    }
    onGeaendert?.();
  }, [abos, onGeaendert]);

  useEffect(() => {
    if (!konfiguriert) return;
    void ladeAbos(listenEmail);
  }, [konfiguriert, listenEmail, ladeAbos]);

  const ladeGeteilte = useCallback(async () => {
    try {
      const body = await ruf("/themen-geteilt", { method: "GET" },
        "Die Themen der Redaktion konnten nicht geladen werden.");
      setGeteilteThemen(normalisiereGeteilteThemen(body));
    } catch (err) {
      // Ohne Anmeldung antwortet der Dienst mit 401 — das ist kein Fehler,
      // sondern der Normalfall vor dem Login. Der Reiter bleibt dann leer.
      if (err instanceof AboFehler && err.status === 401) return;
      behandleFehler(err, "themen-geteilt-laden",
        "Die Themen der Redaktion konnten nicht geladen werden.");
    }
  }, [ruf, behandleFehler]);

  useEffect(() => {
    if (!konfiguriert || !listenEmail) return;
    void ladeGeteilte();
  }, [konfiguriert, listenEmail, ladeGeteilte]);

  // Das persönliche Gebiet als Liste — in dieser Form liegt es am Abo, samt
  // Gebietsgrenze (s. `aboGebietFuer`: der Abo-Dienst kennt keine Gebiete).
  const meinGebiet = useMemo(() => aboGebietFuer(gebiet, region), [gebiet, region]);

  // Die eigenen geteilten Themen stehen schon im Reiter „Deine Themen" — im
  // Redaktions-Reiter wären sie doppelt.
  const fremdeThemen = useMemo(
    () => ohneEigene(geteilteThemen, abos.map((a) => a.id)),
    [geteilteThemen, abos]
  );

  // Ein Thema nachträglich für die Redaktion freigeben oder wieder einziehen.
  async function schalteTeilen(abo: Abo) {
    const ziel = !istGeteilt(abo);
    const daten = await starte(
      "abo",
      abo.id,
      () => ruf(`/abo/${abo.id}/teilen`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ geteilt: ziel }),
      }, "Die Sichtbarkeit konnte nicht geändert werden."),
      "Die Sichtbarkeit konnte nicht geändert werden.",
      "abo-teilen",
      { abo: abo.id, geteilt: ziel }
    );
    if (!daten) return;
    await ladeAbos(listenEmail);
    void ladeGeteilte();
    setMeldung(ziel
      ? `„${abo.titel}“ ist jetzt für die Redaktion sichtbar.`
      : `„${abo.titel}“ ist wieder privat.`);
  }

  // Abo-Gebiet auf das aktuelle persönliche Gebiet ziehen.
  async function gleicheGebietAn(abo: Abo) {
    const daten = await starte(
      "abo",
      abo.id,
      () => ruf(`/abo/${abo.id}/gebiet`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ gebiet: meinGebiet }),
      }, "Das Gebiet konnte nicht geändert werden."),
      "Das Gebiet konnte nicht geändert werden.",
      "abo-gebiet-angleichen",
      { abo: abo.id }
    );
    if (!daten) return;
    meldeThemenAktion("gebiet");
    await ladeAbos(listenEmail);
    setMeldung(`Das Gebiet von „${abo.titel}“ entspricht jetzt deinem Gebiet.`);
  }

  // „Thema übernehmen": eine EIGENSTÄNDIGE Kopie mit dem eigenen Gebiet.
  // Änderungen am Original wirken danach nicht mehr — deshalb steht in der
  // Bestätigung ausdrücklich „eigene Kopie".
  async function uebernimm(thema: GeteiltesThema) {
    const daten = await starte(
      "abo",
      thema.id,
      () => ruf(`/abo/${thema.id}/uebernehmen`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: listenEmail, rhythmus: DEFAULT_RHYTHMUS, gebiet: meinGebiet, geteilt: true,
        }),
      }, "Das Thema konnte nicht übernommen werden."),
      "Das Thema konnte nicht übernommen werden.",
      "abo-uebernehmen",
      { thema: thema.id }
    );
    if (!daten) return;
    await ladeAbos(listenEmail);
    void ladeGeteilte();
    setReiter("deine");
    setMeldung(`„${thema.titel}“ als eigene Kopie übernommen. Änderungen am `
      + `Original wirken darauf nicht mehr.`);
  }

  // Rechnet einen Rückblick NEU. Nur für eigene Abos: Beispiel-Abos tragen
  // einen fest hinterlegten Rückblick, den der Dienst mit 403 verteidigt.
  async function holeRueckblick(abo: Abo) {
    const daten = await starte(
      "rueckblick",
      abo.id,
      () => ruf(`/abo/${abo.id}/rueckblick`, { method: "POST" }, "Der Rückblick ist fehlgeschlagen."),
      "Der Rückblick ist fehlgeschlagen.",
      "abo-rueckblick",
      { abo: abo.id }
    );
    if (!daten) return;
    const r = normalisiereRueckblick(daten);
    setRueckblicke((prev) => ({ ...prev, [abo.id]: r }));
    setMeldung(
      r.treffer.length === 0
        ? `Im Rückblick über ${r.tage || 90} Tage passte kein Dokument zu „${abo.titel}“.`
        : `Rückblick fertig: ${r.treffer.length} passende Dokumente aus ${r.geprueft} geprüften.`
    );
  }

  async function schickeTestmail(abo: Abo) {
    const daten = await starte(
      "testmail",
      abo.id,
      () => ruf(`/abo/${abo.id}/testmail`, { method: "POST" }, "Die Beispielmail ging nicht raus."),
      "Die Beispielmail ging nicht raus.",
      "abo-testmail",
      { abo: abo.id }
    );
    if (!daten) return;
    meldeThemenAktion("testmail");
    const d = daten as { empfaenger?: string; dokumente?: number };
    // Die angemeldete Adresse ist die freundlichere Bestätigung als die
    // maskierte Form aus der Antwort. Bewusst nur eine Anzeige-Wahl, KEIN
    // Vergleich der beiden Formen.
    const empfaenger = listenEmail || d.empfaenger || abo.email;
    setMeldung(`Beispielmail an ${empfaenger} verschickt, mit ${d.dokumente ?? 0} Dokumenten.`);
  }

  async function loesche(abo: Abo) {
    if (gesperrt) return;
    addBreadcrumb("action", "abo-loeschen", { abo: abo.id });
    try {
      await ruf(`/abo/${abo.id}`, { method: "DELETE" }, "Das Abo konnte nicht gelöscht werden.");
      setAbos((prev) => prev.filter((a) => a.id !== abo.id));
      setRueckblicke((prev) => {
        const kopie = { ...prev };
        delete kopie[abo.id];
        return kopie;
      });
      setMeldung(`Abo „${abo.titel}“ gelöscht.`);
    } catch (err) {
      behandleFehler(err, "abo-loeschen", "Das Abo konnte nicht gelöscht werden.", { abo: abo.id });
    }
  }

  // ---------------------------------------------------------------- Rendering

  if (!konfiguriert) {
    return (
      <div className="abo-hinweis">
        <b>Der Abo-Dienst ist hier nicht hinterlegt.</b>
        <p>
          Diese Seite spricht den Dienst direkt an, deshalb braucht sie seine
          Adresse in der Umgebungsvariablen <code>NEXT_PUBLIC_ABO_SERVICE_URL</code>.
          Lokal zeigt sie üblicherweise auf <code>http://127.0.0.1:5055</code>, in
          der Cloud auf die Adresse des Cloud-Run-Dienstes. Sobald die Variable
          gesetzt und die Seite neu gebaut ist, erscheint hier das Formular.
        </p>
      </div>
    );
  }

  // Kuratierte Beispiele stehen in einem eigenen Reiter: sie gehören niemandem,
  // tragen einen fertigen Rückblick und sind nicht bedienbar.
  const { beispiele, eigene } = teileAbos(abos);
  // Der Dienst liefert BEIDE Abo-Sorten in einer Liste. Person-Abos gehören auf
  // die Mandatsträger-Seite; hier wären sie ein Fremdkörper ohne Regel.
  const { themen: eigeneThemen } = teileNachTyp(eigene);

  function pruefen() {
    addBreadcrumb("action", "abo-thema-pruefen-start", { satz_laenge: satz.trim().length });
    router.push(neuHref(satz));
  }

  return (
    <div className="tm">
      {/* Neues Thema — die einzige Anlege-Geste auf dieser Seite. Sie klappt
          nichts auf, sondern wechselt auf den eigenen Anlege-Bildschirm. */}
      <form
        className="tm-neu"
        onSubmit={(e) => {
          e.preventDefault();
          pruefen();
        }}
      >
        <span className="tm-neu-plus" aria-hidden="true">
          <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
            strokeWidth="1.75" strokeLinecap="round">
            <path d="M12 5v14M5 12h14" />
          </svg>
        </span>
        <label className="visually-hidden" htmlFor="tm-satz">
          Neues Thema in einem Satz beschreiben
        </label>
        <input
          id="tm-satz"
          className="abo-input tm-neu-feld"
          value={satz}
          onChange={(e) => setSatz(e.target.value)}
          placeholder="Neues Thema in einem Satz beschreiben, zum Beispiel: Alles zum geplanten Windpark bei Glane …"
        />
        <button type="submit" className="abo-btn abo-btn-primary tm-neu-knopf">
          Thema prüfen
        </button>
      </form>
      <p className="abo-help tm-neu-hilfe">
        „Thema prüfen“ öffnet den Anlege-Bildschirm: Regel, Vorschau, Nachschärfen,
        Abonnieren. Die Prüfung dauert ein bis zwei Minuten. Deine Liste bleibt hier stehen.
      </p>

      {fehler && (
        <div className="abo-fehler" role="alert">
          {fehler}
        </div>
      )}
      {meldung && (
        <div className="abo-ok" role="status">
          {meldung}
        </div>
      )}
      <Ladeanzeige laufend={laufend} sekunden={sekunden} />

      {/* Reiter: eine Liste zur Zeit, statt drei gestapelter Abschnitte. */}
      <div className="tm-reiter" role="tablist" aria-label="Themen">
        <ReiterKnopf
          wert="deine" aktiv={reiter} setzen={setReiter} anzahl={eigeneThemen.length}
          text="Deine Themen"
        />
        <ReiterKnopf
          wert="redaktion" aktiv={reiter} setzen={setReiter} anzahl={fremdeThemen.length}
          text="Themen der Redaktion"
        />
        <ReiterKnopf
          wert="beispiele" aktiv={reiter} setzen={setReiter} anzahl={beispiele.length}
          text="Beispiele"
        />
      </div>

      {reiter === "deine" && (
        <div className="tm-blatt" id="tm-blatt-deine" role="tabpanel" aria-labelledby="tm-reiter-deine">
          {eigeneThemen.length === 0 ? (
            <p className="abo-leer tm-leer">{leereListeText(listenEmail)}</p>
          ) : (
            eigeneThemen.map((abo) => {
              const rb = rueckblicke[abo.id] ?? abo.rueckblick;
              const abweichung = abweichungsHinweis(normalisiereGebiet(abo.gebiet), meinGebiet);
              return (
                <ThemenKarte
                  key={abo.id}
                  aboId={abo.id}
                  titel={abo.titel}
                  satz={abo.regel ? regelKurzfassung(abo.regel) : ""}
                  rueckblick={rb}
                  laufText={kartenLaufText(laufend, abo.id, sekunden)}
                  geaendert={abo.id === geaendertId}
                  meta={
                    <>
                      <span>{rhythmusLabel(abo.rhythmus)}</span>
                      <span>{gebietsLabel(normalisiereGebiet(abo.gebiet))}</span>
                      <span className={`chip tm-chip${istGeteilt(abo) ? " tm-chip-geteilt" : ""}`}>
                        {istGeteilt(abo) ? "für die Redaktion sichtbar" : "privat"}
                      </span>
                      {abo.erstellt && <span>seit {formatDatum(abo.erstellt)}</span>}
                      {!abo.aktiv && <span>abbestellt</span>}
                    </>
                  }
                  warnung={
                    abweichung ? (
                      <p className="abo-hinweis-gebiet">
                        {abweichung}{" "}
                        <button
                          type="button"
                          className="abo-linkbtn"
                          disabled={gesperrt}
                          onClick={() => void gleicheGebietAn(abo)}
                        >
                          angleichen
                        </button>
                      </p>
                    ) : null
                  }
                  werkzeuge={{
                    bearbeitenHref: bearbeitenHref(abo.id),
                    geteilt: istGeteilt(abo),
                    gesperrt,
                    onRueckblick: () => void holeRueckblick(abo),
                    onTestmail: () => void schickeTestmail(abo),
                    onTeilen: () => void schalteTeilen(abo),
                    onLoeschen: () => void loesche(abo),
                  }}
                />
              );
            })
          )}
        </div>
      )}

      {reiter === "redaktion" && (
        <div className="tm-blatt" role="tabpanel" aria-labelledby="tm-reiter-redaktion">
          <p className="abo-help tm-blatt-hilfe">
            Themen, die Kolleginnen und Kollegen freigegeben haben. „Übernehmen“ macht daraus
            eine eigene Kopie mit deinem Gebiet — Änderungen am Original wirken darauf nicht mehr.
          </p>
          {fremdeThemen.length === 0 ? (
            <p className="abo-leer tm-leer">
              Hier erscheinen Themen, die Kolleginnen und Kollegen freigegeben haben. Bisher
              ist keines dabei.
            </p>
          ) : (
            fremdeThemen.map((t) => (
              <div className="tm-karte tm-karte-flach" key={t.id}>
                <h3 className="tm-karte-titel">{t.titel}</h3>
                {t.satz && <p className="tm-karte-satz">{t.satz}</p>}
                <div className="tm-karte-meta">
                  <span>{gebietsLabel(t.gebiet)}</span>
                  <span>{geteiltStandSatz(t)}</span>
                </div>
                <div className="tm-karte-aktionen">
                  <button type="button" className="abo-btn abo-btn-klein" disabled={gesperrt}
                    onClick={() => void uebernimm(t)}>
                    Thema übernehmen
                  </button>
                </div>
              </div>
            ))
          )}
        </div>
      )}

      {reiter === "beispiele" && (
        <div className="tm-blatt" role="tabpanel" aria-labelledby="tm-reiter-beispiele">
          <p className="abo-help tm-blatt-hilfe">
            Vorab abonnierte Themen, über die letzten 90 Tage durchgerechnet. Ein Klick auf die
            Trefferzahl zeigt genau die Dokumente, die dazu per Mail gekommen wären. Dabei wird nichts neu
            gesucht, die Ergebnisse liegen fertig vor.
          </p>
          {beispiele.length === 0 ? (
            <p className="abo-leer tm-leer">Zurzeit sind keine Beispiele hinterlegt.</p>
          ) : (
            beispiele.map((abo) => (
              <ThemenKarte
                key={abo.id}
                aboId={abo.id}
                titel={abo.titel}
                satz={abo.regel ? regelKurzfassung(abo.regel) : ""}
                rueckblick={abo.rueckblick}
                meta={
                  <>
                    <span className="chip tm-chip">Beispiel</span>
                    <span>{rhythmusLabel(abo.rhythmus)}</span>
                  </>
                }
              />
            ))
          )}
        </div>
      )}
    </div>
  );
}

function ReiterKnopf({
  wert, aktiv, setzen, anzahl, text,
}: {
  wert: Reiter;
  aktiv: Reiter;
  setzen: (r: Reiter) => void;
  anzahl: number;
  text: string;
}) {
  const an = aktiv === wert;
  return (
    <button
      type="button"
      id={`tm-reiter-${wert}`}
      role="tab"
      aria-selected={an}
      className={`tm-reiter-knopf${an ? " is-an" : ""}`}
      onClick={() => {
        addBreadcrumb("action", "themen-reiter", { reiter: wert });
        setzen(wert);
      }}
    >
      {text}
      <span className="tm-reiter-zahl">{anzahl}</span>
    </button>
  );
}
