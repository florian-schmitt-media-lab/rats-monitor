"use client";

import { useEffect, useState } from "react";
import { Bell, BellRing } from "lucide-react";
import Popover from "./Popover";
import { useAppChrome } from "@/app/components/AppChrome";
import { useBeobachtet } from "@/app/components/BeobachtetProvider";
import { aboFuerPerson } from "@/lib/beobachtet";
import {
  ABO_SERVICE_URL,
  AboFehler,
  DEFAULT_RHYTHMUS,
  basisUrl,
  dienstKonfiguriert,
  fehlerText,
  netzFehlerText,
  normalisiereAbo,
  parseJsonSicher,
  rhythmusLabel,
} from "@/lib/abo";
import {
  AUSLOESER_STANDARD,
  baueAboPersonNutzlast,
  personAboMoeglich,
  type AboAusloeser,
  type PersonProfilKern,
} from "@/lib/abo-person";
import { meldeBeobachtung, meldePersonAusloeser } from "@/lib/analytics/call-sites";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { PRIVAT } from "@/lib/analytics/posthog-config";

// „Person beobachten" im Dossier-Kopf (Entwurf mockups/src/12-mandatstraeger.html).
//
// Warum eine eigene Client-Component: `PersonProfile` ist eine Server-Component
// und soll es bleiben (die Personen-Seiten sind ISR). Hier liegt nur das
// Formular; die Fachlogik steckt komplett im Python-Abo-Dienst, die reinen
// Helfer in lib/abo-person.ts.
//
// Der Dienst wird DIREKT aus dem Browser gerufen — wie das Themen-Monitoring
// und aus demselben Grund (er kennt die Anmeldung nicht, weil eine Vorschau in
// das Zeitlimit einer Vercel-Funktion liefe). Die angemeldete Adresse
// beglaubigt deshalb ein kurzlebiges Token aus `GET /api/abo-token`.
//
// Ohne Anmeldung erscheint der Knopf gar nicht: die Adresse kommt aus der
// Session, ein Eingabefeld gibt es bewusst nicht.
//
// **Der Knopf kennt seit dem Umbau den echten Zustand** (`BeobachtetProvider`).
// Vorher hieß er auch dann „Person beobachten", wenn das Abo längst lief, und
// ein zweiter Klick legte stillschweigend ein Doppel-Abo an — zwei Mails über
// dasselbe Dokument. Läuft schon eines, verwaltet dasselbe Popover es: Auslöser
// umstellen oder beenden.

export function PersonBeobachten({ person }: { person: PersonProfilKern }) {
  const { session } = useAppChrome();
  const beobachtet = useBeobachtet();
  const aktiviere = beobachtet?.aktiviere;
  useEffect(() => {
    aktiviere?.();
  }, [aktiviere]);

  const [offen, setOffen] = useState(false);
  const [ausloeser, setAusloeser] = useState<AboAusloeser>({ ...AUSLOESER_STANDARD });
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  // Nur für den Fall ohne Provider (Direktaufruf ohne geladene Abo-Liste):
  // dann bleibt die Bestätigung die einzige Rückmeldung.
  const [ebenAngelegt, setEbenAngelegt] = useState(false);

  // Auf /personen bleibt DIESELBE Komponenten-Instanz stehen, wenn rechts ein
  // anderes Dossier erscheint — React sieht denselben Platz im Baum und tauscht
  // nur die Props. Der ganze Zustand hier ist aber an EINE Person gebunden.
  // Ohne dieses Zurücksetzen trug die nächste Person die Bestätigung der
  // vorigen: Der Knopf sagte „Wird beobachtet", obwohl für sie nie etwas
  // angelegt wurde (gemeldet 2026-08-13; ein Neuladen räumte es weg, weil die
  // Instanz dabei neu entsteht). Mitgewandert wären außerdem eine
  // Fehlermeldung, ein halb umgestellter Auslöser und ein offenes Popover.
  //
  // Das ist Reacts Muster „State beim Prop-Wechsel anpassen": direkt im Render,
  // ohne Effekt. Ein `useEffect` liefe erst NACH dem Anzeigen, der falsche Text
  // wäre also einen Frame lang zu sehen.
  const [personId, setPersonId] = useState(person.canonical_id);
  if (personId !== person.canonical_id) {
    setPersonId(person.canonical_id);
    setOffen(false);
    setAusloeser({ ...AUSLOESER_STANDARD });
    setLaeuft(false);
    setFehler(null);
    setEbenAngelegt(false);
  }

  const email = session?.email ?? "";
  const konfiguriert = dienstKonfiguriert(ABO_SERVICE_URL);

  // Eine Regel, ein Ort: dieselbe Abfrage wie hinter der Glocke in der Liste
  // (lib/beobachtet.ts). Der frühere Inline-`find` hier ließ das Beispiel-Abo
  // aus der Bedingung und beantwortete dieselbe Frage anders als die Liste.
  const abo = aboFuerPerson(beobachtet?.abos ?? null, person.canonical_id);
  const laeuftSchon = !!abo || ebenAngelegt;
  // Im laufenden Abo zeigt das Popover dessen Stand, sonst den Entwurf.
  const sichtbareAusloeser = abo?.person?.ausloeser ?? ausloeser;

  if (!email || !konfiguriert) return null;

  function schalteEntwurf(feld: keyof AboAusloeser) {
    setAusloeser((prev) => ({ ...prev, [feld]: !prev[feld] }));
  }

  async function schalteBestehendes(feld: keyof AboAusloeser) {
    if (!abo || !beobachtet) return;
    const naechster = { ...sichtbareAusloeser, [feld]: !sichtbareAusloeser[feld] };
    if (!naechster.dokumente && !naechster.stammdaten) {
      setFehler(
        "Mindestens ein Auslöser muss an bleiben — sonst meldet die Beobachtung nie etwas."
      );
      return;
    }
    setFehler(null);
    setLaeuft(true);
    if (await beobachtet.setzeAusloeser(abo.id, naechster)) {
      meldePersonAusloeser(person.canonical_id, feld, naechster[feld]);
    }
    setLaeuft(false);
  }

  async function beende() {
    if (!abo || !beobachtet) return;
    setFehler(null);
    setLaeuft(true);
    const ok = await beobachtet.beende(abo.id);
    setLaeuft(false);
    if (ok) {
      meldeBeobachtung(person.canonical_id, false);
      setEbenAngelegt(false);
      setOffen(false);
    } else {
      setFehler(beobachtet.fehler);
    }
  }

  function oeffne() {
    addBreadcrumb("action", "person-beobachten", {
      schritt: laeuftSchon ? "verwalten-oeffnen" : "formular-oeffnen",
      person: person.canonical_id,
    });
    setFehler(null);
    setOffen(true);
  }

  async function bestaetige() {
    const nutzlast = baueAboPersonNutzlast(person, {
      ausloeser,
      email,
      rhythmus: DEFAULT_RHYTHMUS,
    });
    addBreadcrumb("action", "person-beobachten", {
      schritt: "abo-anlegen",
      person: nutzlast.person_id,
      dokumente: ausloeser.dokumente,
      stammdaten: ausloeser.stammdaten,
      kommunen: nutzlast.kommunen.length,
    });
    setLaeuft(true);
    setFehler(null);
    try {
      // Das Token beglaubigt die angemeldete Adresse gegenüber dem Dienst.
      // Fehlt es (Env-Var nicht gesetzt), läuft der Aufruf ohne Header weiter
      // und der Dienst behandelt uns wie einen anonymen Besucher — die
      // Entscheidung darüber gehört ihm, nicht dieser Komponente.
      const token = await holeToken();
      const res = await fetch(`${basisUrl(ABO_SERVICE_URL)}/abo-person`, {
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
        throw new AboFehler(
          fehlerText(res.status, body, "Die Person konnte nicht beobachtet werden."),
          res.status,
          body
        );
      }
      // Das frische Abo in den gemeinsamen Zustand geben: Glocke, Pille und
      // Übersicht ziehen dadurch sofort nach, ohne die Liste neu zu laden.
      const roh = (body as { abo?: unknown } | null)?.abo;
      if (roh && beobachtet) beobachtet.merkeNeu(normalisiereAbo(roh));
      // Erst NACH der bestätigten Antwort zählen: ein gescheiterter Versuch ist
      // keine Beobachtung, und der Funnel-Schritt „gearbeitet" hängt daran.
      meldeBeobachtung(person.canonical_id, true);
      setEbenAngelegt(true);
      setOffen(false);
    } catch (err) {
      const httpFehler = err instanceof AboFehler;
      setFehler(
        httpFehler ? err.message : netzFehlerText("Die Person konnte nicht beobachtet werden.")
      );
      // Ein abgebrochener Netzaufruf ist kein App-Fehler und würde nur
      // Debug-Mails erzeugen. Alles andere wird gemeldet — nie still.
      if (!isTransientNetworkError(err)) {
        reportError(err, {
          action: "person-beobachten",
          custom_context: {
            person: person.canonical_id,
            status: httpFehler ? err.status : null,
            dokumente: ausloeser.dokumente,
            stammdaten: ausloeser.stammdaten,
          },
        });
      }
    } finally {
      setLaeuft(false);
    }
  }

  const kann = personAboMoeglich({
    email,
    ausloeser,
    laeuft,
    person_id: person.canonical_id,
  });

  return (
    <div className="person-beobachten">
      <button
        type="button"
        className={`abo-btn abo-btn-klein${laeuftSchon ? "" : " abo-btn-primary"}`}
        onClick={oeffne}
        aria-expanded={offen}
      >
        {laeuftSchon ? (
          <BellRing className="ic" aria-hidden="true" />
        ) : (
          <Bell className="ic" aria-hidden="true" />
        )}
        {laeuftSchon ? "Wird beobachtet" : "Person beobachten"}
      </button>

      {/* Bestätigung bleibt stehen, auch nachdem das Popover zu ist: sonst
          bliebe unklar, ob der Klick etwas bewirkt hat. */}
      {laeuftSchon && !offen && (
        <p className="person-beobachten-ok" role="status">
          {person.name} wird beobachtet. Die Mails gehen an{" "}
          <span className={PRIVAT}>{email}</span> (
          {rhythmusLabel(abo?.rhythmus || DEFAULT_RHYTHMUS).toLowerCase()}). Alle
          Beobachtungen verwaltest du unter „Abos“.
        </p>
      )}
      {fehler && !offen && (
        <p className="person-beobachten-fehler" role="alert">
          {fehler}
        </p>
      )}

      {offen && (
        <Popover
          onClose={() => setOffen(false)}
          className="popover-narrow"
          ariaLabel={`${person.name} beobachten`}
        >
          <div className="popover-head">
            <h3>{person.name} beobachten</h3>
            <p className="popover-sub">
              {abo
                ? "Du bekommst eine Mail, wenn zu dieser Person etwas Neues auftaucht. Hier lässt sich einstellen, was."
                : "Du bekommst eine Mail, wenn zu dieser Person etwas Neues auftaucht."}
            </p>
          </div>
          <div className="popover-body">
            <label className="person-beobachten-zeile">
              <input
                type="checkbox"
                checked={sichtbareAusloeser.dokumente}
                disabled={laeuft}
                onChange={() =>
                  abo ? void schalteBestehendes("dokumente") : schalteEntwurf("dokumente")
                }
              />
              <span>
                <b>Neue Dokumente nennen den Namen</b>
                <span className="person-beobachten-hilfe">
                  Gesucht wird in{" "}
                  {person.kommunen.length > 0
                    ? person.kommunen.join(", ")
                    : "allen erfassten Kommunen"}
                  . Reine Anwesenheitslisten lösen keine Mail aus.
                </span>
              </span>
            </label>

            <label className="person-beobachten-zeile">
              <input
                type="checkbox"
                checked={sichtbareAusloeser.stammdaten}
                disabled={laeuft}
                onChange={() =>
                  abo ? void schalteBestehendes("stammdaten") : schalteEntwurf("stammdaten")
                }
              />
              <span>
                <b>Stammdaten ändern sich</b>
                <span className="person-beobachten-hilfe">
                  Fraktionswechsel, neues oder beendetes Gremium, Vorsitz,
                  ausgeschieden.
                </span>
              </span>
            </label>

            {(fehler || beobachtet?.fehler) && (
              <p className="person-beobachten-fehler" role="alert">
                {fehler || beobachtet?.fehler}
              </p>
            )}

            <p className="person-beobachten-hilfe">
              Die Mails gehen an <span className={PRIVAT}>{email}</span>,{" "}
              {rhythmusLabel(abo?.rhythmus || DEFAULT_RHYTHMUS).toLowerCase()}.
            </p>

            <div className="person-beobachten-aktionen">
              {abo ? (
                <>
                  <button
                    type="button"
                    className="abo-btn abo-btn-klein abo-btn-loeschen"
                    disabled={laeuft}
                    onClick={() => void beende()}
                  >
                    {laeuft ? "Einen Moment …" : "Nicht mehr beobachten"}
                  </button>
                  <button
                    type="button"
                    className="abo-btn abo-btn-klein"
                    disabled={laeuft}
                    onClick={() => setOffen(false)}
                  >
                    Fertig
                  </button>
                </>
              ) : (
                <>
                  <button
                    type="button"
                    className="abo-btn abo-btn-klein abo-btn-primary"
                    disabled={!kann}
                    onClick={() => void bestaetige()}
                  >
                    {laeuft ? "Wird gespeichert …" : "Beobachten"}
                  </button>
                  <button
                    type="button"
                    className="abo-btn abo-btn-klein"
                    disabled={laeuft}
                    onClick={() => setOffen(false)}
                  >
                    Abbrechen
                  </button>
                </>
              )}
            </div>
          </div>
        </Popover>
      )}
    </div>
  );
}

/**
 * Kurzlebiges Token für den Abo-Dienst (`GET /api/abo-token`), genau wie in
 * `themen-monitoring-client.tsx`. Kein Token heißt: der Dienst sieht uns als
 * anonymen Besucher — die Seite bleibt bedienbar, deshalb keine sichtbare
 * Meldung. Verschluckt wird trotzdem nichts.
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
