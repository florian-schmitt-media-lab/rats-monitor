"use client";
// analytics: Anlegen protokolliert der Abo-Dienst (abo_angelegt), Vorschau und Prüfen ebenso

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  DEFAULT_RHYTHMUS,
  RHYTHMEN,
  abonnierenMoeglich,
  emailPlausibel,
  normalisiereAbo,
  normalisiereEntwurf,
  sekundenText,
  type EntwurfAntwort,
} from "@/lib/abo";
import { aboGebietFuer } from "@/lib/abo-teilen";
import { erfolgHref } from "@/lib/themen-seite";
import { useAppChrome } from "@/app/components/AppChrome";
import { useAboDienst } from "../abo-dienst";
import { Ladeanzeige, RegelAnzeige, VorschauSpalte } from "../teile";

// Der Anlege-Flow, herausgelöst aus der Übersicht: Satz → Regel → Vorschau →
// Nachschärfen → Abonnieren. Regel und Stellschrauben stehen links, die
// Vorschau rechts DANEBEN statt darunter — beim Nachschärfen bleiben Regel und
// Treffer gleichzeitig sichtbar.
//
// Fachlogik liegt weiterhin komplett in Python; hier nur Formularzustand.

type Props = {
  serviceUrl: string;
  konfiguriert: boolean;
  satzAusUebersicht: string;
  /**
   * Wie viele Kommunen der Bestand umfasst — serverseitig aus dem Index
   * abgeleitet (lib/kommunen-zahl-server.ts), nicht als „28" hier
   * festgeschrieben. `null` = gerade nicht feststellbar, dann steht im Chip
   * „Alle Kommunen" ohne Zahl.
   */
  kommunenGesamt: number | null;
  /**
   * Slug -> Klarname des Portals, serverseitig aus dem Index abgeleitet
   * (lib/portal-namen-server.ts). Fehlt ein Slug (ganz neues Portal, noch
   * ohne Vorlage), zeigt `portalLabel` den verschönerten Slug.
   */
  portalNamen: Record<string, string>;
};

export default function NeuesThemaClient({
  serviceUrl,
  konfiguriert,
  satzAusUebersicht,
  kommunenGesamt,
  portalNamen,
}: Props) {
  const router = useRouter();
  const { ruf, starte, laufend, sekunden, gesperrt, fehler, meldung, setFehler } =
    useAboDienst(serviceUrl);
  const { session, gebiet, region } = useAppChrome();
  const email = session?.email ?? "";

  const [satz, setSatz] = useState(satzAusUebersicht);
  // Ohne Satz aus der Übersicht (Direktaufruf, Lesezeichen) beginnt der
  // Bildschirm bei Schritt 1 mit dem offenen Feld.
  const [bearbeiten, setBearbeiten] = useState(satzAusUebersicht.length === 0);
  const [hinweis, setHinweis] = useState("");
  const [entwurf, setEntwurf] = useState<EntwurfAntwort | null>(null);
  const [rhythmus, setRhythmus] = useState<string>(DEFAULT_RHYTHMUS);
  // Vorgabe „für die Redaktion sichtbar" ist AN. Das ist die
  // Produktentscheidung, und sie gehört in die Oberfläche: der Dienst nimmt ein
  // fehlendes Feld bewusst als „privat".
  const [teilen, setTeilen] = useState(true);

  // Entwurf erzeugen bzw. nachschärfen. Beim Nachschärfen geht die bisherige
  // Regel unverändert als `entwurf` zurück an den Dienst, der Änderungswunsch
  // als `hinweis`; `satz` bleibt in beiden Fällen Pflicht.
  async function pruefeThema(nachschaerfen: boolean) {
    const s = satz.trim();
    if (!s) {
      setFehler("Beschreibe zuerst dein Thema in einem Satz.");
      return;
    }
    const wunsch = hinweis.trim();
    if (nachschaerfen && !wunsch) {
      setFehler("Schreib in das Anpassen-Feld, was an der Regel anders werden soll.");
      return;
    }
    // Fürs Nutzungs-Protokoll (s. abo_protokoll.py): wer das war. Seit dem
    // Login-Zwang reicht dafür die Adresse — der Dienst pseudonymisiert sie
    // selbst. Die frühere zufällige Browser-Kennung ist entfallen; sie war der
    // Behelf aus der Zeit ohne Anmeldung.
    const wer = { email: email.trim() };
    setBearbeiten(false);
    const daten = await starte(
      "entwurf",
      undefined,
      () =>
        ruf(
          "/entwurf",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(
              nachschaerfen && entwurf
                ? { satz: s, entwurf: entwurf.regel, hinweis: wunsch, ...wer }
                : { satz: s, ...wer }
            ),
          },
          nachschaerfen ? "Das Nachschärfen ist fehlgeschlagen." : "Die Vorschau ist fehlgeschlagen."
        ),
      nachschaerfen ? "Das Nachschärfen ist fehlgeschlagen." : "Die Vorschau ist fehlgeschlagen.",
      nachschaerfen ? "abo-regel-nachschaerfen" : "abo-thema-pruefen",
      { satz_laenge: s.length, hinweis_laenge: wunsch.length }
    );
    if (!daten) return;
    setEntwurf(normalisiereEntwurf(daten));
    if (nachschaerfen) setHinweis("");
  }

  // Kommt der Satz von der Übersicht, läuft die Prüfung sofort los: der Klick
  // auf „Thema prüfen" ist dort schon gefallen, ein zweiter wäre eine Zumutung
  // vor einer Wartezeit von anderthalb Minuten. Nur EINMAL, auch im
  // Strict-Mode-Doppelmount der Entwicklung.
  const gestartet = useRef(false);
  useEffect(() => {
    if (!konfiguriert || gestartet.current || !satzAusUebersicht) return;
    gestartet.current = true;
    void pruefeThema(false);
    // Absichtlich nur an der Startbedingung: ein erneuter Lauf hinge sonst an
    // jedem Tastendruck im Satz-Feld.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [konfiguriert, satzAusUebersicht]);

  async function abonniere() {
    if (!entwurf) return;
    const adresse = email.trim();
    const daten = await starte(
      "abo",
      undefined,
      () =>
        ruf(
          "/abo",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              regel: entwurf.regel,
              email: adresse,
              rhythmus,
              geteilt: teilen,
              // Schnappschuss des persönlichen Gebiets. Wer es später ändert,
              // ändert damit NICHT rückwirkend, was seine Themen melden — die
              // Übersicht weist eine Abweichung stattdessen aus.
              //
              // Die GEBIETSGRENZE wandert mit in den Schnappschuss: Der
              // Abo-Dienst kennt keine Gebiete, für ihn hiesse „nie gewählt"
              // schlicht alle Kommunen überhaupt (s. `aboGebietFuer`).
              gebiet: aboGebietFuer(gebiet, region),
            }),
          },
          "Das Abo konnte nicht angelegt werden."
        ),
      "Das Abo konnte nicht angelegt werden.",
      "abo-anlegen",
      { rhythmus, titel: entwurf.regel.titel, geteilt: teilen }
    );
    if (!daten) return;
    const neu = normalisiereAbo((daten as { abo?: unknown }).abo ?? daten);
    // Zurück auf die Liste — dort gehört das neue Thema hin. Die Bestätigung
    // reist in der Adresse mit, weil sie den Seitenwechsel überleben muss.
    router.push(erfolgHref(neu.titel || entwurf.regel.titel));
  }

  if (!konfiguriert) {
    return (
      <div className="abo-hinweis">
        <b>Der Abo-Dienst ist hier nicht hinterlegt.</b>
        <p>
          Diese Seite spricht den Dienst direkt an, deshalb braucht sie seine Adresse in der
          Umgebungsvariablen <code>NEXT_PUBLIC_ABO_SERVICE_URL</code>.
        </p>
      </div>
    );
  }

  const kannAbonnieren = abonnierenMoeglich({ regel: entwurf?.regel ?? null, email, laufend });
  const schritt = entwurf ? 3 : 2;

  return (
    <div className="tm-anlegen">
      <ol className="tm-schritte">
        <SchrittPunkt nr={1} text="Beschreiben" zustand={bearbeiten ? "an" : "fertig"} />
        <SchrittPunkt
          nr={2}
          text="Prüfen und nachschärfen"
          zustand={bearbeiten ? "offen" : entwurf ? "fertig" : "an"}
        />
        <SchrittPunkt nr={3} text="Abonnieren" zustand={schritt === 3 && !bearbeiten ? "an" : "offen"} />
      </ol>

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

      <div className="tm-anlegen-raster">
        <div className="tm-anlegen-links">
          {/* Dein Satz ------------------------------------------------- */}
          <section className="abo-block">
            <div className="tm-block-kopf">
              <h2 className="abo-h2">Dein Satz</h2>
              {!bearbeiten && (
                <button type="button" className="abo-linkbtn" onClick={() => setBearbeiten(true)}>
                  ändern
                </button>
              )}
            </div>
            {bearbeiten ? (
              <>
                <label className="visually-hidden" htmlFor="tm-anlegen-satz">
                  Dein Thema in einem Satz
                </label>
                <textarea
                  id="tm-anlegen-satz"
                  className="abo-textarea"
                  rows={3}
                  placeholder="Zum Beispiel: Alles zum geplanten Windpark bei Glane, auch Bebauungspläne und Bürgerinitiativen dazu."
                  value={satz}
                  disabled={gesperrt}
                  onChange={(e) => setSatz(e.target.value)}
                />
                <p className="abo-help">
                  Je konkreter der Satz, desto brauchbarer die Regel. Ortsnamen,
                  Projektbezeichnungen und Abgrenzungen („aber nicht Solar“) helfen sehr.
                </p>
                <button
                  type="button"
                  className="abo-btn abo-btn-primary"
                  disabled={gesperrt || satz.trim().length === 0}
                  onClick={() => void pruefeThema(false)}
                >
                  {entwurf ? "Regel neu erzeugen" : "Thema prüfen"}
                </button>
              </>
            ) : (
              <blockquote className="tm-satz-zitat">„{satz}“</blockquote>
            )}
          </section>

          <Ladeanzeige laufend={laufend} sekunden={sekunden} />

          {entwurf && (
            <>
              {/* Die erzeugte Regel ------------------------------------ */}
              <section className="abo-block">
                <h2 className="abo-h2">Die erzeugte Regel</h2>
                <p className="abo-regel-titel">{entwurf.regel.titel || "Ohne Titel"}</p>

                <RegelAnzeige
                  regel={entwurf.regel}
                  kommunenGesamt={kommunenGesamt}
                  portalNamen={portalNamen}
                />

                <p className="abo-zahlen">
                  {entwurf.kandidaten.toLocaleString("de-DE")} Kandidaten,{" "}
                  {entwurf.gefiltert.toLocaleString("de-DE")} nach der vollen Regel,{" "}
                  {entwurf.geprueft.toLocaleString("de-DE")} einzeln geprüft. Dauer:{" "}
                  {sekundenText(Math.round(entwurf.dauer_ms / 1000))}.
                </p>
              </section>

              {/* Anpassen ---------------------------------------------- */}
              <section className="abo-block tm-anpassen-block">
                <h2 className="abo-h2">Anpassen</h2>
                <label className="abo-label" htmlFor="abo-hinweis">
                  Was soll an der Regel anders werden?
                </label>
                <div className="tm-anpassen-zeile">
                  <input
                    id="abo-hinweis"
                    className="abo-input"
                    placeholder="Zum Beispiel: Solarparks raus, dafür auch Netzanschluss und Umspannwerk rein."
                    value={hinweis}
                    disabled={gesperrt}
                    onChange={(e) => setHinweis(e.target.value)}
                  />
                  <button
                    type="button"
                    className="abo-btn"
                    disabled={gesperrt || hinweis.trim().length === 0}
                    onClick={() => void pruefeThema(true)}
                  >
                    Regel nachschärfen
                  </button>
                </div>
              </section>

              {/* Abonnieren -------------------------------------------- */}
              <section className="abo-block">
                <h2 className="abo-h2">Abonnieren</h2>
                <div className="abo-formzeile">
                  <div className="abo-feld">
                    <label className="abo-label" htmlFor="abo-email">
                      E-Mail
                    </label>
                    {/* Nicht eingebbar: die Adresse kommt aus der Anmeldung.
                        Das Feld bleibt sichtbar, damit man vor dem Abonnieren
                        sieht, wohin die Mails gehen. */}
                    <input
                      id="abo-email"
                      className="abo-input"
                      type="email"
                      value={email}
                      readOnly
                      aria-describedby="abo-email-hinweis"
                    />
                    <p className="abo-help" id="abo-email-hinweis">
                      Aus deiner Anmeldung übernommen.
                    </p>
                  </div>
                  <div className="abo-feld abo-feld-schmal">
                    <label className="abo-label" htmlFor="abo-rhythmus">
                      Rhythmus
                    </label>
                    <select
                      id="abo-rhythmus"
                      className="abo-input"
                      value={rhythmus}
                      disabled={gesperrt}
                      onChange={(e) => setRhythmus(e.target.value)}
                    >
                      {RHYTHMEN.map((r) => (
                        <option key={r.wert} value={r.wert}>
                          {r.label}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="abo-feld abo-feld-voll">
                    <label className="abo-kasten">
                      <input
                        type="checkbox"
                        checked={teilen}
                        disabled={gesperrt}
                        onChange={(e) => setTeilen(e.target.checked)}
                      />
                      <span>
                        Für die Redaktion sichtbar
                        <span className="abo-help">
                          Kolleginnen und Kollegen können das Thema sehen und übernehmen.
                        </span>
                      </span>
                    </label>
                  </div>
                </div>
                <p className="abo-help">
                  {RHYTHMEN.find((r) => r.wert === rhythmus)?.hinweis}
                  {email.length > 0 && !emailPlausibel(email)
                    ? " Die E-Mail-Adresse sieht noch unvollständig aus."
                    : ""}
                </p>
                <button
                  type="button"
                  className="abo-btn abo-btn-primary"
                  disabled={!kannAbonnieren}
                  onClick={() => void abonniere()}
                >
                  Thema abonnieren
                </button>
              </section>
            </>
          )}
        </div>

        {/* Vorschau — NEBEN der Regel, nicht darunter ------------------- */}
        <div className="tm-anlegen-rechts">
          <VorschauSpalte
            entwurf={entwurf}
            laufend={laufend}
            leerText="Beschreibe links dein Thema. Die gefundenen Dokumente stehen danach hier."
          />
        </div>
      </div>
    </div>
  );
}

function SchrittPunkt({
  nr,
  text,
  zustand,
}: {
  nr: number;
  text: string;
  zustand: "offen" | "an" | "fertig";
}) {
  return (
    <li className={`tm-schritt is-${zustand}`} aria-current={zustand === "an" ? "step" : undefined}>
      <span className="tm-schritt-punkt" aria-hidden="true">
        {zustand === "fertig" ? "✓" : nr}
      </span>
      {text}
    </li>
  );
}
