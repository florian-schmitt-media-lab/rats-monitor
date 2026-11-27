"use client";

// Eine Themen-Karte auf „Meine Themen" (Entwurf: Variante D in
// `mockups/meine-themen-bearbeiten-varianten.html`, dort mit der Tabelle,
// welches Laws-of-UX-Gesetz welche Stelle begründet).
//
//   - Kopf rechts: „Bearbeiten" sichtbar, die selteneren Aktionen im Menü „…".
//     Bis 2026-10 lagen alle fünf in der Fußzeile der AUFGEKLAPPTEN Karte,
//     unter der ganzen Dokumentenliste.
//   - Die Trefferzahl ist selbst der Aufklapper; ohne Rückblick steht dort der
//     nächste Schritt („90-Tage-Rückblick berechnen"), während einer Rechnung
//     der Laufhinweis, auch zugeklappt.
//
// Kein `<details>` mehr: Link, Menü und „angleichen" im Kopf wären in einem
// `<summary>` verschachtelte Bedienelemente, und jeder Klick klappte die Karte
// mit auf. Der Leib wird nur offen gerendert, eine Karte trägt bis zu 60 Treffer.

import { useEffect, useId, useRef, useState } from "react";
import Link from "next/link";
import { ChevronDown, Mail, Pencil, RefreshCw, Trash2, Users } from "lucide-react";
import type { Rueckblick } from "@/lib/abo";
import {
  loeschfrageText,
  rueckblickAktionText,
  rueckblickStandText,
  sortiereNeuesteZuerst,
  trefferzeile,
} from "@/lib/themen-karte";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { meldeThemenAktion } from "@/lib/analytics/call-sites";
import { AktionsMenue, MenuePunkt, MenueSchalter, MenueTrenner } from "@/app/components/AktionsMenue";
import { TrefferKarte } from "./teile";

/** Was eine eigene Karte bedienen kann. Beispiele bekommen keine Werkzeuge. */
export type ThemenWerkzeuge = {
  bearbeitenHref: string;
  geteilt: boolean;
  gesperrt: boolean;
  onRueckblick: () => void;
  onTestmail: () => void;
  onTeilen: () => void;
  onLoeschen: () => void;
};

export function ThemenKarte({
  aboId,
  titel,
  satz,
  meta,
  warnung,
  rueckblick,
  laufText = null,
  geaendert = false,
  werkzeuge,
}: {
  aboId: string;
  titel: string;
  satz: string;
  meta: React.ReactNode;
  warnung?: React.ReactNode;
  rueckblick: Rueckblick | null | undefined;
  /** Laufhinweis eines Rückblicks dieser Karte (`kartenLaufText`), sonst null. */
  laufText?: string | null;
  /** Gerade auf dem Bearbeiten-Bildschirm gespeichert: Chip und Akzentkante. */
  geaendert?: boolean;
  werkzeuge?: ThemenWerkzeuge;
}) {
  const [offen, setOffen] = useState(false);
  const leibId = useId();
  const karte = useRef<HTMLElement | null>(null);
  const aufKnopf = useRef<HTMLButtonElement | null>(null);
  const zeile = trefferzeile(rueckblick);
  const kannAuf = zeile.art === "treffer" && !!rueckblick;

  // Ein neu gerechneter Rückblick ohne Treffer hat nichts mehr zum Zeigen.
  useEffect(() => {
    if (!kannAuf) setOffen(false);
  }, [kannAuf]);

  function umschalten(neu: boolean) {
    addBreadcrumb("action", neu ? "themen-karte-auf" : "themen-karte-zu", { abo: aboId });
    setOffen(neu);
  }

  function zuklappen() {
    umschalten(false);
    // Nach einer langen Liste soll der Kopf der Karte wieder im Bild stehen.
    aufKnopf.current?.focus({ preventScroll: true });
    karte.current?.scrollIntoView({ block: "nearest" });
  }

  return (
    <article
      ref={karte}
      className={`tm-karte${offen ? " is-offen" : ""}${geaendert ? " is-geaendert" : ""}`}
    >
      <div className="tm-karte-kopf">
        <div className="tm-karte-b">
          <div className="tm-titelzeile">
            <h3 className="tm-karte-titel">{titel}</h3>
            {geaendert && <span className="chip tm-chip tm-chip-geaendert">gerade geändert</span>}
          </div>
          {satz && <span className="tm-karte-satz">{satz}</span>}
          <span className="tm-karte-meta">{meta}</span>
          <span className="tm-trefferzeile">
            {zeile.art === "treffer" && (
              <button
                ref={aufKnopf}
                type="button"
                className="tm-linkknopf"
                aria-expanded={offen}
                aria-controls={leibId}
                onClick={() => umschalten(!offen)}
              >
                {zeile.text}
                <ChevronDown className="ic tm-pfeil" aria-hidden="true" />
              </button>
            )}
            {zeile.art === "leer" && <span className="tm-ohne">{zeile.text}</span>}
            {zeile.art === "ohne" && !laufText && (
              <>
                <span className="tm-ohne">Noch keine Dokumente.</span>
                {werkzeuge && (
                  <button
                    type="button"
                    className="tm-linkknopf"
                    disabled={werkzeuge.gesperrt}
                    onClick={werkzeuge.onRueckblick}
                  >
                    <RefreshCw className="ic" aria-hidden="true" />
                    {rueckblickAktionText(false)}
                  </button>
                )}
              </>
            )}
            {laufText && (
              <span className="tm-laeuft" role="status">
                <span className="abo-spinner" aria-hidden="true" />
                {laufText}
              </span>
            )}
          </span>
          {warnung}
        </div>
        {werkzeuge && (
          <Werkzeuge aboId={aboId} titel={titel} hatRueckblick={!!rueckblick} w={werkzeuge} />
        )}
      </div>
      <div id={leibId} className="tm-karte-leib" hidden={!offen}>
        {offen && rueckblick && (
          <>
            <p className="tm-stand">{rueckblickStandText(rueckblick)}</p>
            <ul className="abo-treffer">
              {sortiereNeuesteZuerst(rueckblick.treffer).map((t, i) => (
                <TrefferKarte key={t.id || `t${i}`} treffer={t} />
              ))}
            </ul>
            <p className="tm-ende">
              <button type="button" className="tm-linkknopf" onClick={zuklappen}>
                Zuklappen
                <ChevronDown className="ic tm-pfeil-hoch" aria-hidden="true" />
              </button>
            </p>
          </>
        )}
      </div>
    </article>
  );
}

function Werkzeuge({
  aboId,
  titel,
  hatRueckblick,
  w,
}: {
  aboId: string;
  titel: string;
  hatRueckblick: boolean;
  w: ThemenWerkzeuge;
}) {
  const [menueOffen, setMenueOffen] = useState(false);
  const [loeschfrage, setLoeschfrage] = useState(false);
  const abbrechen = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (loeschfrage) abbrechen.current?.focus();
  }, [loeschfrage]);

  function menue(offen: boolean) {
    addBreadcrumb("action", offen ? "themen-menue-auf" : "themen-menue-zu", { abo: aboId });
    setMenueOffen(offen);
    if (!offen) setLoeschfrage(false);
  }

  // Jede Aktion schließt das Menü: während sie läuft, ist der Dienst gesperrt,
  // und der neue Stand (etwa „geteilt") kommt erst mit der neu geladenen Liste.
  function und(aktion: () => void) {
    return () => {
      menue(false);
      aktion();
    };
  }

  return (
    <div className="tm-werkzeug">
      <Link
        href={w.bearbeitenHref}
        prefetch={false}
        className="abo-btn tm-bearbeiten"
        title="Satz, Suchregel, Titel und Rhythmus ändern"
        onClick={() => {
          addBreadcrumb("action", "abo-bearbeiten-oeffnen", { abo: aboId });
          meldeThemenAktion("bearbeiten");
        }}
      >
        <Pencil className="ic" aria-hidden="true" />
        Bearbeiten
      </Link>
      <AktionsMenue
        label={`Weitere Aktionen zu ${titel}`}
        offen={menueOffen}
        onOffenChange={menue}
        knopfClassName="abo-btn tm-mehr"
        fuss={
          loeschfrage && (
            <div className="aktionsmenue-frage" role="group" aria-label="Löschen bestätigen">
              <p>{loeschfrageText(titel)}</p>
              <div>
                <button
                  type="button"
                  className="abo-btn abo-btn-klein aktionsmenue-frage-ja"
                  disabled={w.gesperrt}
                  onClick={und(w.onLoeschen)}
                >
                  Löschen
                </button>
                <button
                  ref={abbrechen}
                  type="button"
                  className="abo-btn abo-btn-klein"
                  onClick={() => {
                    // Schließt das ganze Menü: der Fokus kehrt so zum Knopf „…"
                    // zurück. Nur die Frage wegzunehmen ließe ihn auf <body>
                    // fallen, mit einem offenen Menü ohne Tastaturbedienung.
                    addBreadcrumb("action", "abo-loeschen-abbruch", { abo: aboId });
                    menue(false);
                  }}
                >
                  Abbrechen
                </button>
              </div>
            </div>
          )
        }
      >
        <MenuePunkt
          icon={RefreshCw}
          text={rueckblickAktionText(hatRueckblick)}
          hinweis="Dauert bis zu anderthalb Minuten"
          disabled={w.gesperrt}
          onClick={und(w.onRueckblick)}
        />
        <MenuePunkt
          icon={Mail}
          text="Beispielmail schicken"
          hinweis="So sähe die nächste Mail an dich aus"
          disabled={w.gesperrt}
          onClick={und(w.onTestmail)}
        />
        <MenueTrenner />
        <MenueSchalter
          icon={Users}
          text="Für die Redaktion sichtbar"
          hinweis="Kolleginnen und Kollegen können es übernehmen"
          an={w.geteilt}
          disabled={w.gesperrt}
          onClick={und(w.onTeilen)}
        />
        <MenueTrenner />
        <MenuePunkt
          icon={Trash2}
          text="Thema löschen"
          gefaehrlich
          disabled={w.gesperrt}
          onClick={() => {
            addBreadcrumb("action", "abo-loeschen-frage", { abo: aboId });
            setLoeschfrage(true);
          }}
        />
      </AktionsMenue>
    </div>
  );
}
