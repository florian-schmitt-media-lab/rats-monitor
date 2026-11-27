"use client";

import { useEffect, useId, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { Bell, BellRing, ChevronDown, CircleCheck } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { useAbos } from "@/app/components/BeobachtetProvider";
import { GremienAboEinstellungen } from "@/app/components/GremienAboEinstellungen";
import { ABO_SERVICE_URL, dienstKonfiguriert } from "@/lib/abo";
import {
  aktiveZusatzAdressen,
  baueGremienAboNutzlast,
  erledigtSatz,
  letzteMeldungText,
  panelSatz,
  taktEtikett,
  vorabSatz,
  vorschlagsAdressen,
  type GremienAboTyp,
  type GremiumRef,
  type SitzungRef,
} from "@/lib/abo-gremien";
import { andereMitTakt, artHref, gremienTafel } from "@/lib/abos-uebersicht";
import { isoDatumInBerlin } from "@/lib/format-date";
import { meldeGremienAbo, type GremienAboWeg } from "@/lib/analytics/call-sites";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";

// Der Abo-Einstieg im Kopf von Gremium- und Sitzungsseite (Entwurf
// variante-G.html, Bildschirme 2 bis 5).
//
// Jakob: ein Klick legt das Abo an, danach heißt der Knopf „Abonniert" mit
// Glocke, Takt und Pfeil, und darüber erreicht man die Einstellungen. Direkt
// nach dem Klick steht „Anpassen" schon offen, damit man sieht, dass sich
// Takt, Auslöser und Empfänger einstellen lassen; wer das Panel später wieder
// öffnet, bekommt es zugeklappt. Von Restorff: blau ist nur die nächste Handlung (vorher der Knopf,
// danach „Fertig"), der Knopf selbst wird nach dem Klick grau.
//
// Die Seiten sind ISR-vorgerendert und wissen nicht, wer angemeldet ist. Bis
// der Abo-Stand im Browser da ist, hält ein unsichtbarer Zwilling den Platz
// (frontend/CLAUDE.md, kein Layout Shift).
//
// `variante="kompakt"`: derselbe Ablauf an einer Station der Beratungsfolge
// (BeratungsSpalte). Kleiner, grauer Knopf statt der Primärfarbe (dort steht er
// in bis zu 400 Karten), der Vorab-Satz als Tooltip statt als Zeile, und die
// Einstellungen bleiben nach dem Klick hinter „Anpassen" zu: offen wären sie
// in der Spalte rund 700 px hoch und verdeckten mehrere Karten.

export function GremienAboKnopf({
  typ: typGewuenscht,
  gremium,
  sitzung = null,
  variante = "kopf",
  weg = "knopf",
}: {
  typ: GremienAboTyp;
  /** Beim Sitzungs-Abo das gematchte Gremium; `id: null`, wenn keins sicher passt. */
  gremium: GremiumRef;
  sitzung?: SitzungRef | null;
  variante?: "kopf" | "kompakt";
  /** Wo das Abo angelegt wird (Analytics). */
  weg?: GremienAboWeg;
}) {
  const kompakt = variante === "kompakt";
  const { session } = useAppChrome();
  const abos = useAbos();
  const aktiviere = abos?.aktiviere;
  useEffect(() => {
    aktiviere?.();
  }, [aktiviere]);

  const [montiert, setMontiert] = useState(false);
  useEffect(() => setMontiert(true), []);

  const [offen, setOffen] = useState(false);
  const [frisch, setFrisch] = useState(false);
  const [anpassen, setAnpassen] = useState(false);
  const [fragtBeenden, setFragtBeenden] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const [alternative, setAlternative] = useState<string | null>(null);
  const huelle = useRef<HTMLDivElement>(null);
  const vorabId = useId();

  const konfiguriert = dienstKonfiguriert(ABO_SERVICE_URL);
  // Die eigene Adresse geht nur als Prop weiter; angezeigt wird sie in den
  // Einstellungen, dort mit PRIVAT.
  const eigeneAdresse = session?.email ?? "";
  const sitzungsAbo =
    abos && montiert
      ? typGewuenscht === "sitzung"
        ? sitzung
          ? abos.aboFuerSitzung(sitzung.id)
          : null
        : gremium.id
          ? abos.aboFuerGremium(gremium.id)
          : null
      : null;
  const gremiumAbo = abos && gremium.id ? abos.aboFuerGremium(gremium.id) : null;
  // In der Karte zählt beim Überfliegen, ob man das schon verfolgt: ist das
  // ganze Gremium abonniert, steht an der Sitzung dessen Abo statt eines
  // zweiten Knopfs.
  const ueberGremium = kompakt && !sitzungsAbo && montiert && !!gremiumAbo;
  const abo = ueberGremium ? gremiumAbo : sitzungsAbo;
  const typ: GremienAboTyp = ueberGremium ? "gremium" : typGewuenscht;

  // Das Panel schließt bei Esc und bei einem Klick daneben, wie ein Menü.
  useEffect(() => {
    if (!offen) return;
    const taste = (e: KeyboardEvent) => {
      if (e.key === "Escape") schliesse();
    };
    const klick = (e: MouseEvent) => {
      if (huelle.current && !huelle.current.contains(e.target as Node)) schliesse();
    };
    document.addEventListener("keydown", taste);
    document.addEventListener("mousedown", klick);
    return () => {
      document.removeEventListener("keydown", taste);
      document.removeEventListener("mousedown", klick);
    };
  }, [offen]);

  const heute = useMemo(() => (montiert ? isoDatumInBerlin(new Date()) : ""), [montiert]);
  const laufend = useMemo(
    () => (abos && heute ? gremienTafel(abos.abos, heute).laufend : []),
    [abos, heute],
  );

  if (!konfiguriert) return null;

  const bereit = montiert && !!eigeneAdresse && !!abos && (abos.bereit || !!abos.fehler);
  if (!bereit) {
    // Platzhalter gleicher Höhe: Knopf und Satz, unsichtbar und nicht bedienbar.
    return (
      <div className={`ga-abo platz-halter${kompakt ? " ga-abo-kompakt" : ""}`} aria-hidden="true">
        <span className={`btn ${kompakt ? "btn-sm" : "btn-primary"} ga-abo-knopf`}>
          <Bell className="ic" aria-hidden="true" />
          {typ === "sitzung" ? "Sitzung abonnieren" : "Gremium abonnieren"}
        </span>
        {!kompakt && <p className="ga-abo-vorab">{vorabSatz(typ)}</p>}
      </div>
    );
  }

  function schliesse() {
    setOffen(false);
    setFrisch(false);
    setAnpassen(false);
    setFragtBeenden(false);
  }

  async function abonniere() {
    if (!abos) return;
    setLaeuft(true);
    setFehler(null);
    const r = await abos.legeGremienAboAn(baueGremienAboNutzlast({ typ, gremium, sitzung }));
    setLaeuft(false);
    if (!r.ok) {
      setFehler(r.fehler);
      return;
    }
    // Erst nach der bestätigten Antwort zählen: ein Versuch ist kein Abo.
    meldeGremienAbo(true, typ, gremium.slug, weg);
    setFrisch(true);
    setAnpassen(!kompakt);
    setOffen(true);
  }

  async function ganzesGremium() {
    if (!abos || !gremium.id) return;
    setLaeuft(true);
    const r = await abos.legeGremienAboAn(baueGremienAboNutzlast({ typ: "gremium", gremium }));
    setLaeuft(false);
    if (!r.ok) {
      setAlternative(r.fehler);
      return;
    }
    meldeGremienAbo(true, "gremium", gremium.slug, "alternative");
    setAlternative("Das ganze Gremium ist jetzt abonniert. Einstellen lässt es sich unter „Abos“.");
  }

  async function beende() {
    if (!abos || !abo) return;
    setLaeuft(true);
    const ok = await abos.beende(abo.id);
    setLaeuft(false);
    if (!ok) {
      setFehler(abos.fehler ?? "Das Abo ließ sich nicht beenden.");
      return;
    }
    meldeGremienAbo(false, typ, gremium.slug, weg);
    schliesse();
  }

  const huellenKlasse = `ga-abo${kompakt ? " ga-abo-kompakt" : ""}`;
  if (!abo) {
    return (
      <div className={huellenKlasse} ref={huelle}>
        <button
          type="button"
          className={`btn ${kompakt ? "btn-sm" : "btn-primary"} ga-abo-knopf`}
          disabled={laeuft}
          title={kompakt ? vorabSatz(typ) : undefined}
          aria-describedby={kompakt ? vorabId : undefined}
          onClick={() => void abonniere()}
        >
          <Bell className="ic" aria-hidden="true" />
          {laeuft ? "Wird abonniert …" : typ === "sitzung" ? "Sitzung abonnieren" : "Gremium abonnieren"}
        </button>
        {kompakt ? (
          <span id={vorabId} className="visually-hidden">
            {vorabSatz(typ)}
          </span>
        ) : (
          <p className="ga-abo-vorab">{vorabSatz(typ)}</p>
        )}
        {fehler && (
          <p className="abo-fehler" role="alert">
            {fehler}
          </p>
        )}
      </div>
    );
  }

  const d = abo.gremien!;
  const zusatz = aktiveZusatzAdressen(d.empfaenger);
  const lm = d.stand?.letzte_meldung;

  return (
    <div className={huellenKlasse} ref={huelle}>
      {/* Der Anker trägt Knopf und Panel, damit die Spitze am Knopf hängt und
          der Satz darunter stehen bleiben kann (die Seite springt nicht). */}
      <div className="ga-anker">
        <button
          type="button"
          className="btn ga-abo-knopf ist-abo"
          aria-expanded={offen}
          onClick={() => {
            addBreadcrumb("action", "gremien-abo-panel", { abo: abo.id, offen: !offen });
            if (offen) schliesse();
            else setOffen(true);
          }}
        >
          <BellRing className="ic" aria-hidden="true" />
          <span>Abonniert</span>
          <span className="ga-takt-etikett">{taktEtikett(d.takt)}</span>
          <ChevronDown className="ic ga-chev" aria-hidden="true" />
        </button>

        {offen && (
          <div className="ga-panel" role="dialog" aria-label="Abo-Einstellungen">
            {frisch && (
              <p className="ga-erledigt" role="status">
                <CircleCheck className="ic" aria-hidden="true" />
                <span>
                  <b>Abonniert.</b> {erledigtSatz(d)}
                </span>
              </p>
            )}
            <p className="ga-satz">{panelSatz(typ, d.takt, zusatz, d.ausloeser)}</p>

            {typ === "sitzung" && gremium.id && (
              <p className="ga-alternative">
                {alternative ??
                  (gremiumAbo ? (
                    "Das ganze Gremium hast du schon abonniert."
                  ) : (
                    <>
                      Lieber jede Sitzung dieses Gremiums?{" "}
                      <button
                        type="button"
                        className="abo-linkbtn"
                        disabled={laeuft}
                        onClick={() => void ganzesGremium()}
                      >
                        Ganzes Gremium abonnieren
                      </button>
                      , dann endet das Abo nicht von selbst.
                    </>
                  ))}
              </p>
            )}

            {anpassen && (
              <GremienAboEinstellungen
                abo={abo}
                eigeneEmail={eigeneAdresse}
                andereMitTakt={(t) => andereMitTakt(laufend, t, abo.id)}
                vorschlaege={vorschlagsAdressen(
                  laufend.filter((a) => a.id !== abo.id),
                  d.empfaenger.map((e) => e.email),
                )}
                aendere={(aenderung) => abos!.aendereGremienAbo(abo.id, aenderung)}
              />
            )}

            {fehler && (
              <p className="abo-fehler" role="alert">
                {fehler}
              </p>
            )}

            <div className="ga-panel-fuss">
              <button
                type="button"
                className="btn btn-sm btn-ghost ga-anpassen"
                aria-expanded={anpassen}
                onClick={() => setAnpassen(!anpassen)}
              >
                <ChevronDown className="ic" aria-hidden="true" />
                <span>{anpassen ? "Weniger zeigen" : "Anpassen"}</span>
              </button>
              {!frisch &&
                (fragtBeenden ? (
                  <>
                    <button
                      type="button"
                      className="btn btn-sm ga-beenden"
                      disabled={laeuft}
                      onClick={() => void beende()}
                    >
                      {laeuft ? "Wird beendet …" : "Ja, Abo beenden"}
                    </button>
                    <button type="button" className="btn btn-sm btn-ghost" onClick={() => setFragtBeenden(false)}>
                      Abbrechen
                    </button>
                  </>
                ) : (
                  <button
                    type="button"
                    className="btn btn-sm btn-ghost ga-beenden"
                    onClick={() => setFragtBeenden(true)}
                  >
                    Abo beenden
                  </button>
                ))}
              <span className="ga-rechts">
                <button type="button" className="btn btn-sm btn-primary" onClick={schliesse}>
                  Fertig
                </button>
              </span>
            </div>
          </div>
        )}
      </div>
      {!kompakt && (
        <p className="ga-abo-vorab">
          {lm ? `Zuletzt gemeldet: ${letzteMeldungText(lm)} ` : ""}
          Alle Abos stehen unter <Link href={artHref("gremien")}>Abos</Link>.
        </p>
      )}
    </div>
  );
}
