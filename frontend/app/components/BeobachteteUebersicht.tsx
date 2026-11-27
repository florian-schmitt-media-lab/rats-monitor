"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { ArrowLeft, Bell } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { useBeobachtet } from "@/app/components/BeobachtetProvider";
import { baender, rueckwegText, sortiereBeobachtete } from "@/lib/beobachtet";
import { ausloeserText, type AboAusloeser } from "@/lib/abo-person";
import { ABO_SERVICE_URL, dienstKonfiguriert, rhythmusLabel } from "@/lib/abo";
import { initials, type PersonIndexEntry } from "@/lib/personen";
import { stammAusIndex, type PersonStamm, type StammKarte } from "@/lib/personen-stamm";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { formatDatum } from "@/lib/format-date";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import { meldeBeobachtung, meldePersonAusloeser } from "@/lib/analytics/call-sites";

// Die Startfläche des Mandatsträger-Bereichs, solange keine Person gewählt
// ist. Vorher stand hier ein Satz, der die Liste beschrieb — man las ihn
// einmal und nie wieder. Jetzt steht hier die einzige Stelle, an der jemand
// sieht und ändert, wen er beobachtet, ohne durch 1.703 Namen zu scrollen.
//
// Verwaltet wird direkt an der Karte: die zwei Auslöser sind Schalter, kein
// Formular mit Speichern-Knopf. Ein Fehlklick ist folgenlos umkehrbar, ein
// zusätzlicher Bearbeiten-Modus („Auslöser ändern" aus dem Entwurf) wäre ein
// Klick mehr für dasselbe Ergebnis.
//
// **Das gilt aber nur, solange man den Tags ansieht, dass sie Schalter sind.**
// In der ersten Fassung taten sie das nicht — sie sahen aus wie Etiketten, und
// damit war die Verwaltung unsichtbar. Deshalb tragen sie jetzt ein Häkchen-
// bzw. Kreis-Zeichen, einen sprechenden Titel und eine Zeile, die das Umstellen
// benennt. Der Link aufs Dossier steht zusätzlich als eigener Knopf in der
// Aktionszeile: der Name allein war als Link erst beim Darüberfahren zu
// erkennen.

// Seit 2026-10 steht dieselbe Übersicht auch auf /abos (Kachel „Mandatsträger").
// Dort gibt es keinen Personen-Index (1.668 Einträge gehen nicht an jeden
// Besucher); Foto, Fraktion und Kommune kommen dann über
// `/api/personen-stamm?ids=…`, Muster wie die Karte auf Heute. Fällt die Route
// aus, zeigt die Karte Initialen und lässt die Fraktion weg.
export function BeobachteteUebersicht({
  index,
  ohneKopf = false,
}: {
  index?: PersonIndexEntry[];
  /** Auf /abos trägt die Tafel den Kopf, die Übersicht lässt ihren weg. */
  ohneKopf?: boolean;
}) {
  const { session } = useAppChrome();
  const beobachtet = useBeobachtet();
  const aktiviere = beobachtet?.aktiviere;
  useEffect(() => {
    aktiviere?.();
  }, [aktiviere]);

  // Das „jetzt" der Bänder entsteht nach dem Mount. Die Seite ist ISR-
  // vorgerendert; ein serverseitiges Datum fröre im Seiten-Cache ein.
  const [jetzt, setJetzt] = useState<Date | null>(null);
  useEffect(() => setJetzt(new Date()), []);

  const personIds = useMemo(
    () =>
      (beobachtet?.abos ?? [])
        .map((a) => a.person?.person_id ?? "")
        .filter(Boolean)
        .sort()
        .join(","),
    [beobachtet?.abos],
  );
  const [geholt, setGeholt] = useState<StammKarte>({});
  useEffect(() => {
    if (index || !personIds) return;
    let abgebrochen = false;
    fetch(`/api/personen-stamm?ids=${encodeURIComponent(personIds)}`)
      .then((res) =>
        res.ok ? res.json() : Promise.reject(new Error(`GET /api/personen-stamm ${res.status}`)),
      )
      .then((karte: StammKarte) => {
        if (!abgebrochen) setGeholt(karte ?? {});
      })
      .catch((err) => {
        // Ohne Stammdaten bleibt die Karte benutzbar (Initialen, keine Fraktion).
        if (!isTransientNetworkError(err)) {
          reportError(err, { action: "abos-personen-stamm-laden" });
        }
      });
    return () => {
      abgebrochen = true;
    };
  }, [index, personIds]);
  const stammdaten: StammKarte = useMemo(
    () => (index ? stammAusIndex(index, personIds.split(",")) : geholt),
    [index, personIds, geholt],
  );

  if (!session?.email || !dienstKonfiguriert(ABO_SERVICE_URL)) return null;
  if (!beobachtet || !beobachtet.bereit) {
    return beobachtet?.fehler ? (
      <div className="leerraum">
        <b>Die beobachteten Personen ließen sich nicht laden.</b>
        {beobachtet.fehler}
      </div>
    ) : null;
  }

  const abos = sortiereBeobachtete(beobachtet.abos, jetzt ?? new Date(0));

  if (abos.length === 0 && ohneKopf) {
    // Auf /abos gibt es links keine Liste; der Weg führt über „Mandatsträger".
    return (
      <div className="leerraum">
        <b>Du beobachtest noch niemanden.</b>
        Unter „Mandatsträger“ öffnest du das Dossier einer Person und drückst auf „Person
        beobachten“. Danach kommt eine Mail, sobald ein neues Dokument den Namen nennt oder sich
        die Stammdaten ändern.
      </div>
    );
  }

  if (abos.length === 0) {
    return (
      <div className="leerraum">
        <b>Du beobachtest noch niemanden.</b>
        Wähle links eine Person und drücke im Dossier auf „Person beobachten“.
        Danach kommt eine Mail, sobald ein neues Dokument den Namen nennt oder
        sich die Stammdaten ändern. Hier stehen dann alle Beobachtungen
        beieinander.
      </div>
    );
  }

  return (
    <div className="beob">
      {!ohneKopf && (
        <div className="kachel-kopf beob-kopf">
          <div>
            <h2>Deine beobachteten Personen</h2>
            {/* Der Rhythmus steht bewusst NICHT hier, sondern an jeder Karte:
                er hängt am einzelnen Abo, und schon eine zweite Beobachtung mit
                anderem Takt machte diese Zeile zu einer falschen Behauptung
                (bei der Abnahme genau so aufgetreten). */}
            <p className="beob-sub">
              {abos.length === 1 ? "1 Person" : `${abos.length} Personen`} · Mails an{" "}
              <span className={PRIVAT}>{session.email}</span>
            </p>
          </div>
        </div>
      )}

      {beobachtet.fehler && (
        <p className="beob-fehler" role="alert">
          {beobachtet.fehler}
        </p>
      )}

      <ul className="beob-liste">
        {abos.map((abo) => (
          <BeobachteteKarte
            key={abo.id}
            aboId={abo.id}
            personId={abo.person?.person_id ?? ""}
            name={abo.person?.name || abo.titel}
            kommunen={abo.person?.kommunen ?? []}
            ausloeser={abo.person?.ausloeser ?? { dokumente: true, stammdaten: true }}
            erstellt={abo.erstellt}
            rhythmus={abo.rhythmus}
            baender={jetzt ? baender(abo, jetzt) : []}
            stammdaten={stammdaten[abo.person?.person_id ?? ""]}
            setzeAusloeser={beobachtet.setzeAusloeser}
            beende={beobachtet.beende}
          />
        ))}
      </ul>
    </div>
  );
}

/**
 * Der Rückweg aus einem offenen Dossier zu dieser Übersicht.
 *
 * Die Übersicht lebt auf `/personen` ohne `?p=`. Sobald ein Dossier offen war,
 * führte nur noch der Browser-Zurück-Knopf oder ein Klick auf den ohnehin
 * markierten Menüpunkt dorthin — beides fand niemand. Ohne Beobachtung
 * erscheint der Link nicht (s. `rueckwegText`).
 */
export function ZurUebersicht() {
  const beobachtet = useBeobachtet();
  const text = beobachtet?.bereit ? rueckwegText(beobachtet.abos) : null;
  if (!text) return null;
  return (
    <Link
      href="/personen"
      scroll={false}
      className="beob-rueckweg"
      onClick={() => addBreadcrumb("action", "beobachtet-rueckweg", {})}
    >
      <ArrowLeft className="ic" aria-hidden="true" />
      {text}
    </Link>
  );
}

function BeobachteteKarte({
  aboId,
  personId,
  name,
  kommunen,
  ausloeser,
  erstellt,
  rhythmus,
  baender: baenderListe,
  stammdaten,
  setzeAusloeser,
  beende,
}: {
  aboId: string;
  personId: string;
  name: string;
  kommunen: string[];
  ausloeser: AboAusloeser;
  erstellt: string;
  rhythmus: string;
  baender: { art: string; text: string }[];
  stammdaten: PersonStamm | undefined;
  setzeAusloeser: (aboId: string, ausloeser: AboAusloeser) => Promise<boolean>;
  beende: (aboId: string) => Promise<boolean>;
}) {
  const [laeuft, setLaeuft] = useState(false);
  // Zweistufig statt Modal: „Beenden" fragt an Ort und Stelle nach. Das Abo
  // ist danach samt seiner Liste des bereits Gemeldeten weg — ein Fehlklick
  // ließe sich nicht rückgängig machen.
  const [fragt, setFragt] = useState(false);
  const [hinweis, setHinweis] = useState<string | null>(null);

  async function schalte(feld: keyof AboAusloeser) {
    const naechster = { ...ausloeser, [feld]: !ausloeser[feld] };
    if (!naechster.dokumente && !naechster.stammdaten) {
      setHinweis(
        "Mindestens ein Auslöser muss an bleiben — sonst meldet die Beobachtung nie etwas."
      );
      return;
    }
    setHinweis(null);
    setLaeuft(true);
    if (await setzeAusloeser(aboId, naechster)) meldePersonAusloeser(personId, feld, naechster[feld]);
    setLaeuft(false);
  }

  // Die Fraktion folgt der angezeigten Kommune (stammAusIndex), nicht fraktionen[0].
  const fraktion = stammdaten?.fraktion;
  const ort = kommunen[0] || stammdaten?.kommune;

  return (
    <li className="beob-karte">
      <Link href={`/personen?p=${personId}`} scroll={false} className="beob-bild">
        {stammdaten?.foto ? (
          // Natives <img> wie in der Liste und im Dossier (bewusst kein
          // next/image, s. PersonFoto).
          // eslint-disable-next-line @next/next/no-img-element
          <img src={stammdaten.foto} alt="" loading="lazy" decoding="async" />
        ) : (
          <span aria-hidden="true">{initials(name)}</span>
        )}
      </Link>

      <div className="beob-b">
        <Link
          href={`/personen?p=${personId}`}
          scroll={false}
          className="beob-name"
          onClick={() => addBreadcrumb("action", "beobachtet-dossier", { person: personId })}
        >
          {name}
        </Link>
        <p className="beob-meta">
          {[fraktion, ort].filter(Boolean).join(" · ")}
          {erstellt ? ` · beobachtet seit ${formatDatum(erstellt)}` : ""}
          {` · ${rhythmusLabel(rhythmus).toLowerCase()}`}
        </p>

        <div className="beob-ausloeser">
          <Schalter
            an={ausloeser.dokumente}
            laeuft={laeuft}
            beschriftung="Neue Dokumente"
            titel={
              ausloeser.dokumente
                ? "Nicht mehr melden, wenn ein neues Dokument den Namen nennt"
                : "Wieder melden, wenn ein neues Dokument den Namen nennt"
            }
            onClick={() => void schalte("dokumente")}
          />
          <Schalter
            an={ausloeser.stammdaten}
            laeuft={laeuft}
            beschriftung="Stammdaten-Änderungen"
            titel={
              ausloeser.stammdaten
                ? "Stammdaten-Änderungen nicht mehr melden"
                : "Stammdaten-Änderungen wieder melden"
            }
            onClick={() => void schalte("stammdaten")}
          />
        </div>
        <p className="beob-ausloeser-text">Gemeldet werden {ausloeserText(ausloeser)}.</p>

        {baenderListe.map((band) => (
          <p key={band.art} className={`beob-band beob-band-${band.art}`}>
            <Bell className="ic" aria-hidden="true" />
            {band.text}
          </p>
        ))}

        {hinweis && (
          <p className="beob-hinweis" role="alert">
            {hinweis}
          </p>
        )}

        <div className="beob-aktionen">
          <Link
            href={`/personen?p=${personId}`}
            scroll={false}
            className="abo-btn abo-btn-klein"
            onClick={() => addBreadcrumb("action", "beobachtet-dossier", { person: personId })}
          >
            Dossier öffnen
          </Link>
          {fragt ? (
            <>
              <button
                type="button"
                className="abo-btn abo-btn-klein abo-btn-loeschen"
                disabled={laeuft}
                onClick={() => {
                  setLaeuft(true);
                  // Beenden auf /abos zählt wie im Dossier (PersonBeobachten).
                  void beende(aboId)
                    .then((ok) => {
                      if (ok) meldeBeobachtung(personId, false);
                    })
                    .finally(() => setLaeuft(false));
                }}
              >
                {laeuft ? "Wird beendet …" : `${name} nicht mehr beobachten`}
              </button>
              <button
                type="button"
                className="abo-btn abo-btn-klein"
                disabled={laeuft}
                onClick={() => setFragt(false)}
              >
                Abbrechen
              </button>
            </>
          ) : (
            <button
              type="button"
              className="abo-btn abo-btn-klein"
              disabled={laeuft}
              onClick={() => setFragt(true)}
            >
              Nicht mehr beobachten
            </button>
          )}
        </div>
      </div>
    </li>
  );
}

/**
 * Ein Auslöser als echter Schalter.
 *
 * Vorher stand hier eine Pille mit Häkchen. Sie war zwar bedienbar, sah aber
 * aus wie ein Etikett — an echten Nutzern gemessen kam niemand auf die Idee,
 * darauf zu drücken. Ein Schieber mit Bahn und Knopf ist das eine Bild, das
 * jeder ohne Erklärung als „an/aus, hier drücken" liest.
 *
 * `role="switch"` statt eines Ankreuzfeldes: Es gibt kein Formular und kein
 * Absenden — der Klick IST die Änderung.
 */
function Schalter({
  an,
  laeuft,
  beschriftung,
  titel,
  onClick,
}: {
  an: boolean;
  laeuft: boolean;
  beschriftung: string;
  titel: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={an}
      aria-label={beschriftung}
      title={titel}
      className={`beob-schalter${an ? " an" : ""}`}
      disabled={laeuft}
      onClick={onClick}
    >
      <span className="beob-schalter-bahn" aria-hidden="true">
        <span className="beob-schalter-knopf" />
      </span>
      <span className="beob-schalter-text">{beschriftung}</span>
    </button>
  );
}
