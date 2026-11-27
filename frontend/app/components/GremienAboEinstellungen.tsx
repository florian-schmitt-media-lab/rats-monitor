"use client";
// analytics: Änderungen am Gremien-Abo protokolliert der Abo-Dienst (gremien_abo_geaendert)

import { useEffect, useId, useRef, useState } from "react";
import { Check, Mail, Plus, X } from "lucide-react";
import type { Abo } from "@/lib/abo";
import {
  adressenAusText,
  ausloeserFuer,
  ende,
  pilleFuerTakt,
  taktAusPille,
  taktHilfe,
  wochenAusTakt,
  type AusloeserSchluessel,
  type GremienAboTyp,
  type GremienAusloeser,
  type Takt,
  type TaktPille,
} from "@/lib/abo-gremien";
import { formatDatum } from "@/lib/format-date";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import type { AboErgebnis, GremienAboAenderung } from "@/app/components/BeobachtetProvider";

// Die Einstellungen eines Gremien- oder Sitzungs-Abos: ein Baustein für das
// Panel am Knopf (Gremium- und Sitzungsseite) und für „Bearbeiten" in der
// Zeile auf /abos (Entwurf variante-G.html, Bildschirme 3, 4 und 6).
//
// Jede Änderung gilt sofort und zeigt „Gespeichert" (Flow, Doherty); einen
// Speichern-Knopf gibt es nicht. Die Oberfläche zeigt die Änderung gleich an
// und nimmt sie zurück, wenn der Dienst ablehnt. Welche Werte gültig sind,
// entscheidet der Dienst; hier steht nur, was die Bedienung braucht.

const PILLEN: { wert: TaktPille; label: string }[] = [
  { wert: "sofort", label: "Sofort" },
  { wert: "taeglich", label: "Täglich" },
  { wert: "woechentlich", label: "Wöchentlich" },
  { wert: "seltener", label: "Seltener" },
];

/** Die Erklärung steht am Schalter, wo sie gebraucht wird (Paradox of the Active User). */
function ausloeserHilfe(typ: GremienAboTyp, schluessel: AusloeserSchluessel): string | null {
  switch (schluessel) {
    case "sitzung":
      return "Sobald ein Termin im Ratsinfo steht.";
    case "vorlagen":
      return typ === "sitzung"
        ? "Vorlagen, die in dieser Sitzung beraten werden."
        : "Vorlagen, die dieses Gremium beraten soll.";
    case "tagesordnung":
      return typ === "sitzung"
        ? "Neue, gestrichene oder verschobene Punkte bis zum Sitzungstag."
        : "Nur für anstehende Sitzungen.";
    case "anlagen":
      return "Pläne, Gutachten, Stellungnahmen. Oft viele auf einmal.";
    case "protokoll":
      return typ === "sitzung"
        ? "Auch Auszüge und zweite Fassungen. Protokolle kommen oft Wochen später, deshalb läuft das Abo noch 120 Tage nach der Sitzung."
        : "Auch Auszüge und zweite Fassungen. Das Abo selbst läuft unbegrenzt, jede seiner Sitzungen wird 120 Tage lang nachbeobachtet.";
  }
}

export function GremienAboEinstellungen({
  abo,
  eigeneEmail,
  andereMitTakt,
  vorschlaege,
  aendere,
  entwurf = false,
}: {
  abo: Abo;
  /** Abo gibt es noch nicht (Entwurf beim Hinzufügen): nichts ist gespeichert. */
  entwurf?: boolean;
  eigeneEmail: string;
  /** Wie viele andere laufende Gremien-Abos denselben Takt haben (Bündel-Hinweis). */
  andereMitTakt: (takt: Takt) => number;
  /** „Zuletzt genutzt": Adressen aus anderen Abos, die hier fehlen. */
  vorschlaege: string[];
  aendere: (aenderung: GremienAboAenderung) => Promise<AboErgebnis>;
}) {
  const d = abo.gremien!;
  const typ = abo.typ === "sitzung" ? "sitzung" : "gremium";
  const name = useId();

  // Angezeigter Stand: der des Abos, solange keine Änderung unterwegs ist.
  const [takt, setTakt] = useState<Takt>(d.takt);
  const [wochen, setWochen] = useState(wochenAusTakt(d.takt));
  const [ausloeser, setAusloeser] = useState<GremienAusloeser>(d.ausloeser);
  const [alleAdressen, setAlleAdressen] = useState<string[]>(d.empfaenger.map((e) => e.email));
  const [eingabe, setEingabe] = useState("");
  const [gespeichert, setGespeichert] = useState(false);
  const [minHinweis, setMinHinweis] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const zeitRef = useRef<number | null>(null);
  const minRef = useRef<number | null>(null);

  // Kommt ein neuer Stand vom Dienst (gespeichert oder neu geladen), gilt er.
  // Muster „State beim Prop-Wechsel anpassen": im Render, ohne Effekt.
  // Solange eigene Änderungen unterwegs sind, gilt die Anzeige: eine frühere
  // Antwort setzte sonst einen späteren Klick kurz zurück.
  const [unterwegs, setUnterwegs] = useState(0);
  const [quelle, setQuelle] = useState(d);
  if (quelle !== d && unterwegs === 0) {
    setQuelle(d);
    setTakt(d.takt);
    setWochen(wochenAusTakt(d.takt));
    setAusloeser(d.ausloeser);
    setAlleAdressen(d.empfaenger.map((e) => e.email));
  }

  useEffect(
    () => () => {
      if (zeitRef.current) window.clearTimeout(zeitRef.current);
      if (minRef.current) window.clearTimeout(minRef.current);
    },
    [],
  );

  // Abgemeldete Adressen stehen nicht als Chip da (sie bekommen nichts), bleiben
  // aber in der Liste an den Dienst: dort sperren sie die Adresse für dieses Abo.
  const abgemeldet = new Set(
    d.empfaenger.filter((e) => e.status === "abgemeldet").map((e) => e.email.toLowerCase()),
  );
  const zusatz = alleAdressen.filter((a) => !abgemeldet.has(a.toLowerCase()));
  const offene = adressenAusText(eingabe, [...zusatz, eigeneEmail]);
  const sichtbareVorschlaege = vorschlaege.filter(
    (v) => !alleAdressen.some((a) => a.toLowerCase() === v.toLowerCase()),
  );

  async function speichere(aenderung: GremienAboAenderung, zurueck: () => void) {
    setFehler(null);
    setGespeichert(false);
    setUnterwegs((n) => n + 1);
    const r = await aendere(aenderung).finally(() => setUnterwegs((n) => n - 1));
    if (!r.ok) {
      zurueck();
      setFehler(r.fehler);
      return;
    }
    setGespeichert(true);
    if (zeitRef.current) window.clearTimeout(zeitRef.current);
    zeitRef.current = window.setTimeout(() => setGespeichert(false), 2500);
  }

  function waehleTakt(neu: Takt) {
    if (neu === takt) return;
    const vorher = takt;
    setTakt(neu);
    void speichere({ takt: neu }, () => setTakt(vorher));
  }

  function schalte(schluessel: AusloeserSchluessel) {
    const neu = { ...ausloeser, [schluessel]: !ausloeser[schluessel] };
    const bleibt = ausloeserFuer(typ).some((e) => neu[e.schluessel]);
    if (!bleibt) {
      // Mindestens ein Auslöser bleibt an, sonst käme nie eine Mail.
      setMinHinweis(true);
      if (minRef.current) window.clearTimeout(minRef.current);
      minRef.current = window.setTimeout(() => setMinHinweis(false), 3500);
      return;
    }
    const vorher = ausloeser;
    setAusloeser(neu);
    void speichere({ ausloeser: neu }, () => setAusloeser(vorher));
  }

  function setzeAdressen(neu: string[]) {
    const vorher = alleAdressen;
    setAlleAdressen(neu);
    void speichere({ empfaenger: neu }, () => setAlleAdressen(vorher));
  }

  function eintragen(text: string) {
    const neu = adressenAusText(text, [...alleAdressen, eigeneEmail]);
    setEingabe("");
    if (neu.length > 0) setzeAdressen([...alleAdressen, ...neu]);
  }

  function entferne(adresse: string) {
    setzeAdressen(alleAdressen.filter((a) => a !== adresse));
  }

  const letzter = ende(d);
  const pille = pilleFuerTakt(takt);

  return (
    <div className="ga-konf">
      <div className="ga-block">
        <div className="ga-h">
          Wie oft
          {gespeichert && !entwurf && (
            <span className="ga-gespeichert" role="status">
              <Check className="ic" aria-hidden="true" />
              Gespeichert
            </span>
          )}
        </div>
        <div className="ansicht-wahl ga-takt" role="radiogroup" aria-label="Wie oft">
          {PILLEN.map((p) => (
            <label key={p.wert}>
              <input
                type="radio"
                name={name}
                value={p.wert}
                checked={pille === p.wert}
                onChange={() => waehleTakt(taktAusPille(p.wert, wochen))}
              />
              <span>{p.label}</span>
            </label>
          ))}
          {pille === "seltener" && (
            <select
              aria-label="Wie viele Wochen"
              value={wochen}
              onChange={(e) => {
                const w = Number(e.target.value);
                setWochen(w);
                waehleTakt(taktAusPille("seltener", w));
              }}
            >
              <option value={2}>alle 2 Wochen</option>
              <option value={3}>alle 3 Wochen</option>
              <option value={4}>alle 4 Wochen</option>
            </select>
          )}
        </div>
        <p className="ga-hilfe">{taktHilfe(takt, andereMitTakt(takt))}</p>
      </div>

      <div className="ga-block">
        <div className="ga-h">Wobei</div>
        <ol className="ga-zeitleiste">
          {(["vor", "nach"] as const).map((phase) => (
            <li key={phase} className="ga-phase">
              <span className="ga-phase-name">
                {phase === "vor"
                  ? "Vor der Sitzung"
                  : letzter
                    ? `Nach der Sitzung, bis ${formatDatum(letzter)}`
                    : "Nach der Sitzung"}
              </span>
              <ul className="ga-ausl">
                {ausloeserFuer(typ)
                  .filter((e) => e.phase === phase)
                  .map((e) => {
                    const hilfe = ausloeserHilfe(typ, e.schluessel);
                    return (
                      <li key={e.schluessel}>
                        <button
                          type="button"
                          role="switch"
                          aria-checked={ausloeser[e.schluessel]}
                          className={`beob-schalter${ausloeser[e.schluessel] ? " an" : ""}`}
                          onClick={() => schalte(e.schluessel)}
                        >
                          <span className="beob-schalter-bahn" aria-hidden="true">
                            <span className="beob-schalter-knopf" />
                          </span>
                          <span className="beob-schalter-text">{e.label}</span>
                        </button>
                        {hilfe && <span className="ga-ausl-hilfe">{hilfe}</span>}
                      </li>
                    );
                  })}
              </ul>
            </li>
          ))}
        </ol>
        {minHinweis && (
          <p className="ga-min" role="status">
            Mindestens ein Auslöser bleibt an, sonst käme nie eine Mail.
          </p>
        )}
      </div>

      <div className="ga-block">
        <div className="ga-h">An wen</div>
        <div className={`ga-empf ${PRIVAT}`}>
          <span className="ga-mail ga-mail-ich" title="Deine Adresse ist immer dabei">
            <Mail className="ic" aria-hidden="true" />
            Du · {eigeneEmail}
          </span>
          {zusatz.map((adresse) => (
            <span key={adresse} className="ga-mail">
              {adresse}
              <button type="button" aria-label={`${adresse} entfernen`} onClick={() => entferne(adresse)}>
                <X className="ic" aria-hidden="true" />
              </button>
            </span>
          ))}
          <input
            className="ga-empf-input"
            type="text"
            value={eingabe}
            placeholder="Weitere Adressen, auch mehrere auf einmal"
            aria-label="Weitere Empfänger"
            onChange={(e) => setEingabe(e.target.value)}
            onKeyDown={(e) => {
              if ((e.key === "Enter" || e.key === "," || e.key === ";") && offene.length > 0) {
                e.preventDefault();
                eintragen(eingabe);
              } else if (e.key === "Backspace" && !eingabe && zusatz.length > 0) {
                entferne(zusatz[zusatz.length - 1]);
              }
            }}
            onPaste={(e) => {
              // Postel: eingefügte Listen und „Name <a@b.de>" werden zerlegt.
              const text = e.clipboardData.getData("text");
              if (adressenAusText(text, []).length > 0) {
                e.preventDefault();
                eintragen(`${eingabe} ${text}`);
              }
            }}
          />
        </div>
        {/* Zeigarnik: eine getippte, nicht eingetragene Adresse bleibt sichtbar. */}
        {offene.length > 0 && (
          <p className={`ga-offen ${PRIVAT}`}>
            Noch nicht eingetragen: <b>{offene.join(", ")}</b>
            <button type="button" className="abo-linkbtn" onClick={() => eintragen(eingabe)}>
              Eintragen
            </button>
          </p>
        )}
        {sichtbareVorschlaege.length > 0 && (
          <p className={`ga-vorschlag ${PRIVAT}`}>
            Zuletzt genutzt:
            {sichtbareVorschlaege.map((v) => (
              <button
                key={v}
                type="button"
                className="chip chip-sub"
                onClick={() => setzeAdressen([...alleAdressen, v])}
              >
                <Plus className="ic" aria-hidden="true" />
                {v}
              </button>
            ))}
          </p>
        )}
        <p className="ga-hilfe">
          Mehrere Adressen gehen auf einmal, mit Komma, Zeilenumbruch oder direkt aus einer Mail
          kopiert. Keine Bestätigungsmail. Jede Adresse bekommt ihren eigenen Abmeldelink, der nur sie
          austrägt.
        </p>
      </div>

      {fehler && (
        <p className="abo-fehler" role="alert">
          {fehler}
        </p>
      )}
    </div>
  );
}
