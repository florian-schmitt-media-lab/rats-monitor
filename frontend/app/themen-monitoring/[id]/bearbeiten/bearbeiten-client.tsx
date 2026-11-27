"use client";
// analytics: Speichern protokolliert der Abo-Dienst (abo_geaendert), Vorschau und Prüfen ebenso

import { useCallback, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  RHYTHMEN,
  abosPfad,
  normalisiereAbo,
  normalisiereAbos,
  normalisiereEntwurf,
  sekundenText,
  type Abo,
  type AboRegel,
  type EntwurfAntwort,
} from "@/lib/abo";
import { istPersonAbo } from "@/lib/abo-person";
import { istGremienAbo } from "@/lib/abo-gremien";
import { geaendertHref, THEMEN_UEBERSICHT } from "@/lib/themen-seite";
import {
  hatAenderung,
  satzWurdeNichtFortgeschrieben,
  speichernMoeglich,
  uebernimmModellTitel,
  type ThemaStand,
} from "@/lib/themen-bearbeiten";
import { useAppChrome } from "@/app/components/AppChrome";
import { useAboDienst } from "../../abo-dienst";
import { Ladeanzeige, RegelAnzeige, VorschauSpalte } from "../../teile";

// Ein bestehendes Thema ändern: Satz, Regel, Titel, Rhythmus.
//
// Die natürlichsprachliche Bearbeitung ist derselbe Weg wie beim Anlegen —
// `POST /entwurf` mit der GESPEICHERTEN Regel als `entwurf` und dem
// Änderungswunsch als `hinweis`. Neu ist nur, dass das Ergebnis danach an ein
// vorhandenes Abo geschrieben wird (`POST /abo/<id>/aendern`).
//
// Fachlogik liegt weiterhin komplett in Python; hier nur Formularzustand.

type Props = {
  aboId: string;
  serviceUrl: string;
  konfiguriert: boolean;
  kommunenGesamt: number | null;
  portalNamen: Record<string, string>;
};

/** Der Formularstand, wie ihn ein geladenes Abo vorgibt. */
function standAus(abo: Abo): ThemaStand {
  return {
    satz: abo.regel?.satz || "",
    titel: abo.titel,
    rhythmus: abo.rhythmus,
    regel: abo.regel,
  };
}

export default function BearbeitenClient({
  aboId,
  serviceUrl,
  konfiguriert,
  kommunenGesamt,
  portalNamen,
}: Props) {
  const router = useRouter();
  const { ruf, starte, behandleFehler, laufend, sekunden, gesperrt, fehler, meldung, setFehler } =
    useAboDienst(serviceUrl);
  const { session } = useAppChrome();
  const email = session?.email ?? "";

  // `null` = noch nicht geladen, `false` = geladen und nicht gefunden.
  const [abo, setAbo] = useState<Abo | null | false>(null);
  const [ausgang, setAusgang] = useState<ThemaStand | null>(null);
  const [satz, setSatz] = useState("");
  const [satzBearbeiten, setSatzBearbeiten] = useState(false);
  const [titel, setTitel] = useState("");
  const [rhythmus, setRhythmus] = useState("");
  const [regel, setRegel] = useState<AboRegel | null>(null);
  const [hinweis, setHinweis] = useState("");
  const [letzterHinweis, setLetzterHinweis] = useState("");
  const [entwurf, setEntwurf] = useState<EntwurfAntwort | null>(null);
  const [gespeichert, setGespeichert] = useState(false);

  const lade = useCallback(async () => {
    try {
      const body = await ruf(
        abosPfad(email),
        { method: "GET" },
        "Das Thema konnte nicht geladen werden."
      );
      const treffer = normalisiereAbos(body).find((a) => a.id === aboId);
      if (!treffer) {
        setAbo(false);
        return;
      }
      setAbo(treffer);
      const stand = standAus(treffer);
      setAusgang(stand);
      setSatz(stand.satz);
      setTitel(stand.titel);
      setRhythmus(stand.rhythmus);
      setRegel(stand.regel);
    } catch (err) {
      setAbo(false);
      behandleFehler(err, "abo-bearbeiten-laden", "Das Thema konnte nicht geladen werden.", {
        abo: aboId,
      });
    }
  }, [ruf, behandleFehler, email, aboId]);

  useEffect(() => {
    if (!konfiguriert) return;
    void lade();
  }, [konfiguriert, lade]);

  /**
   * Regel prüfen. `nachschaerfen` schickt die aktuelle Regel als `entwurf` und
   * den Änderungswunsch als `hinweis` mit; dann schreibt der Dienst auch den
   * Themensatz fort. Ohne Nachschärfen wird die Regel aus dem (von Hand
   * geänderten) Satz komplett neu erzeugt.
   */
  async function pruefe(nachschaerfen: boolean) {
    const s = satz.trim();
    if (!s) {
      setFehler("Ohne Satz gibt es nichts zu prüfen. Beschreib dein Thema in einem Satz.");
      return;
    }
    const wunsch = hinweis.trim();
    if (nachschaerfen && !wunsch) {
      setFehler("Schreib in das Anpassen-Feld, was an der Regel anders werden soll.");
      return;
    }
    // Fürs Nutzungs-Protokoll (abo_protokoll.py): Die Adresse geht dort als
    // Pseudonym ein. Eine zusätzliche Browser-Kennung braucht es seit dem
    // Login-Zwang nicht mehr, die Adresse liegt in jedem Schritt vor.
    const wer = { email: email.trim() };
    setSatzBearbeiten(false);
    const daten = await starte(
      "entwurf",
      aboId,
      () =>
        ruf(
          "/entwurf",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(
              nachschaerfen && regel
                ? { satz: s, entwurf: regel, hinweis: wunsch, ...wer }
                : { satz: s, ...wer }
            ),
          },
          nachschaerfen
            ? "Das Nachschärfen ist fehlgeschlagen."
            : "Die Prüfung ist fehlgeschlagen."
        ),
      nachschaerfen ? "Das Nachschärfen ist fehlgeschlagen." : "Die Prüfung ist fehlgeschlagen.",
      nachschaerfen ? "abo-regel-nachschaerfen" : "abo-regel-neu-erzeugen",
      { abo: aboId, satz_laenge: s.length, hinweis_laenge: wunsch.length }
    );
    if (!daten) return;
    const neu = normalisiereEntwurf(daten);
    setEntwurf(neu);
    setRegel(neu.regel);
    // Der Dienst kann den Satz beim Nachschärfen fortgeschrieben haben. Ab
    // hier gilt der zurückgegebene: eine zweite Wahrheit im Formular hieße,
    // dass Vorschau und gespeicherter Satz auseinanderlaufen.
    setSatz(neu.regel.satz || s);
    setTitel((bisher) => uebernimmModellTitel(bisher, regel?.titel ?? "", neu.regel.titel));
    setLetzterHinweis(nachschaerfen ? wunsch : "");
    if (nachschaerfen) setHinweis("");
  }

  /**
   * Speichern, und bei geänderter Regel gleich den Rückblick neu rechnen.
   *
   * Zwei Aufrufe statt eines: Das Speichern ist schnell und soll sicher sein,
   * der Rückblick dauert anderthalb Minuten, hängt am Tageskontingent und kann
   * scheitern. In einem Aufruf wäre nach einem Fehler unklar, ob die Änderung
   * drin ist. So ist sie es immer — und der Dienst hat den überholten
   * Rückblick beim Speichern schon geleert, sodass nirgends eine Trefferliste
   * zur alten Regel stehen bleibt (auch nicht bei Kolleginnen und Kollegen,
   * die das Thema übernommen sehen).
   */
  async function speichern() {
    if (!regel) return;
    const antwort = await starte(
      "abo",
      aboId,
      () =>
        ruf(
          `/abo/${aboId}/aendern`,
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              regel: { ...regel, satz: satz.trim() },
              titel: titel.trim(),
              rhythmus,
            }),
          },
          "Die Änderung konnte nicht gespeichert werden."
        ),
      "Die Änderung konnte nicht gespeichert werden.",
      "abo-aendern",
      { abo: aboId, rhythmus }
    );
    if (!antwort) return;
    const gesichert = normalisiereAbo((antwort as { abo?: unknown }).abo ?? antwort);
    setGespeichert(true);
    const regelNeu = (antwort as { regel_geaendert?: boolean }).regel_geaendert === true;
    if (!regelNeu) {
      router.push(geaendertHref(gesichert.titel || titel, aboId));
      return;
    }
    const rb = await starte(
      "rueckblick",
      aboId,
      () =>
        ruf(
          `/abo/${aboId}/rueckblick`,
          { method: "POST" },
          "Der Rückblick konnte nicht neu gerechnet werden."
        ),
      "Der Rückblick konnte nicht neu gerechnet werden.",
      "abo-rueckblick",
      { abo: aboId }
    );
    // Der Rückblick ist die Kür. Scheitert er (Tageskontingent, Netz), bleibt
    // die Änderung gespeichert; der Hinweis unten sagt, wie es weitergeht.
    if (!rb) return;
    router.push(geaendertHref(gesichert.titel || titel, aboId));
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

  if (abo === null) {
    return <p className="abo-leer">Das Thema wird geladen.</p>;
  }

  if (abo === false) {
    return (
      <div className="abo-hinweis">
        <b>Dieses Thema ist hier nicht zu finden.</b>
        <p>
          Vielleicht wurde es gelöscht, oder es gehört zu einer anderen Anmeldung.{" "}
          <a className="person-link" href={THEMEN_UEBERSICHT}>
            Zurück zu den Themen-Abos
          </a>
        </p>
      </div>
    );
  }

  if (abo.beispiel || istPersonAbo(abo) || istGremienAbo(abo) || !ausgang) {
    return (
      <div className="abo-hinweis">
        <b>Dieses Thema lässt sich nicht bearbeiten.</b>
        <p>
          {abo.beispiel
            ? "Es ist ein Beispiel und gehört niemandem. Übernimm es als eigene Kopie, dann kannst du es ändern."
            : istGremienAbo(abo)
              ? "Gremien- und Sitzungs-Abos haben keine Regel. Ihre Einstellungen änderst du unter „Abos“."
              : "Beobachtete Personen haben keine Regel. Ihre Auslöser stellst du im Bereich Mandatsträger um."}{" "}
          <a className="person-link" href={THEMEN_UEBERSICHT}>
            Zurück zu den Themen-Abos
          </a>
        </p>
      </div>
    );
  }

  const aktuell: ThemaStand = { satz, titel, rhythmus, regel };
  const kannSpeichern = speichernMoeglich({ ausgang, aktuell, laufend });
  const satzHaengt = satzWurdeNichtFortgeschrieben(ausgang.satz, satz, letzterHinweis);

  return (
    <div className="tm-anlegen">
      {fehler && (
        <div className="abo-fehler" role="alert">
          {fehler}
          {gespeichert && (
            <>
              {" "}
              Die Änderung selbst ist gespeichert. Den Rückblick kannst du in der Übersicht mit
              „90-Tage-Rückblick“ nachholen.
            </>
          )}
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
              {!satzBearbeiten && (
                <button
                  type="button"
                  className="abo-linkbtn"
                  disabled={gesperrt}
                  onClick={() => setSatzBearbeiten(true)}
                >
                  ändern
                </button>
              )}
            </div>
            {satzBearbeiten ? (
              <>
                <label className="visually-hidden" htmlFor="tm-bearbeiten-satz">
                  Dein Thema in einem Satz
                </label>
                <textarea
                  id="tm-bearbeiten-satz"
                  className="abo-textarea"
                  rows={3}
                  value={satz}
                  disabled={gesperrt}
                  onChange={(e) => setSatz(e.target.value)}
                />
                <p className="abo-help">
                  Gegen diesen Satz wird später jedes gefundene Dokument einzeln geprüft. Was er
                  nicht sagt, wird nicht gemeldet.
                </p>
                <button
                  type="button"
                  className="abo-btn"
                  disabled={gesperrt || satz.trim().length === 0}
                  onClick={() => void pruefe(false)}
                >
                  Regel neu erzeugen
                </button>
              </>
            ) : (
              <blockquote className="tm-satz-zitat">„{satz}“</blockquote>
            )}
            {satzHaengt && (
              <p className="abo-rueckfrage">
                <b>Der Satz ist gleich geblieben.</b> Gegen ihn wird jedes Dokument geprüft, nicht
                gegen die Regel. Passt er noch zu dem, was du melden lassen willst? Sonst schreib
                ihn über „ändern“ selbst um.
              </p>
            )}
          </section>

          <Ladeanzeige laufend={laufend} sekunden={sekunden} />

          {/* Die Regel ---------------------------------------------- */}
          {regel && (
            <section className="abo-block">
              <h2 className="abo-h2">{entwurf ? "Die geänderte Regel" : "Die gültige Regel"}</h2>
              <RegelAnzeige
                regel={regel}
                kommunenGesamt={kommunenGesamt}
                portalNamen={portalNamen}
              />
              {entwurf && (
                <p className="abo-zahlen">
                  {entwurf.kandidaten.toLocaleString("de-DE")} Kandidaten,{" "}
                  {entwurf.gefiltert.toLocaleString("de-DE")} nach der vollen Regel,{" "}
                  {entwurf.geprueft.toLocaleString("de-DE")} einzeln geprüft. Dauer:{" "}
                  {sekundenText(Math.round(entwurf.dauer_ms / 1000))}.
                </p>
              )}
            </section>
          )}

          {/* Anpassen ---------------------------------------------- */}
          <section className="abo-block tm-anpassen-block">
            <h2 className="abo-h2">Anpassen</h2>
            <label className="abo-label" htmlFor="tm-bearbeiten-hinweis">
              Was soll an der Regel anders werden?
            </label>
            <div className="tm-anpassen-zeile">
              <input
                id="tm-bearbeiten-hinweis"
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
                onClick={() => void pruefe(true)}
              >
                Regel nachschärfen
              </button>
            </div>
            <p className="abo-help">
              Sag es in eigenen Worten. Die Regel und dein Satz werden zusammen fortgeschrieben,
              und du siehst rechts sofort, was dabei herauskommt.
            </p>
          </section>

          {/* Speichern ---------------------------------------------- */}
          <section className="abo-block">
            <h2 className="abo-h2">Speichern</h2>
            <div className="abo-formzeile">
              <div className="abo-feld">
                <label className="abo-label" htmlFor="tm-bearbeiten-titel">
                  Titel
                </label>
                <input
                  id="tm-bearbeiten-titel"
                  className="abo-input"
                  value={titel}
                  disabled={gesperrt}
                  maxLength={80}
                  onChange={(e) => setTitel(e.target.value)}
                />
                <p className="abo-help">Steht in deiner Liste und im Betreff der Mails.</p>
              </div>
              <div className="abo-feld abo-feld-schmal">
                <label className="abo-label" htmlFor="tm-bearbeiten-rhythmus">
                  Rhythmus
                </label>
                <select
                  id="tm-bearbeiten-rhythmus"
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
            </div>
            <p className="abo-help">
              {hatAenderung(ausgang, aktuell)
                ? "Nach dem Speichern wird der 90-Tage-Rückblick neu gerechnet, sobald sich die Regel geändert hat. Das dauert noch einmal bis zu anderthalb Minuten."
                : "Noch ist nichts geändert."}
            </p>
            <button
              type="button"
              className="abo-btn abo-btn-primary"
              disabled={!kannSpeichern}
              onClick={() => void speichern()}
            >
              Änderungen speichern
            </button>
          </section>
        </div>

        {/* Vorschau — NEBEN der Regel, nicht darunter ------------------- */}
        <div className="tm-anlegen-rechts">
          <VorschauSpalte
            entwurf={entwurf}
            laufend={laufend}
            leerText="Die Regel gilt unverändert. Schärf sie links nach, dann stehen hier die Dokumente, die sie jetzt finden würde."
          />
        </div>
      </div>
    </div>
  );
}
