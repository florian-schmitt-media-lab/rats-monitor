"use client";

// Kurz-Zusammenfassung eines Dokuments — gemeinsame Komponente von
// Explorer-Karte (app/explorer/explorer-client.tsx) und Heute-Feed
// (app/heute-client.tsx). Sie lag bis 2026-08-11 im Explorer und ist von dort
// unveraendert herausgeloest; Verhalten und Optik sind identisch.

import { Fragment, useEffect, useId, useRef, useState, type MouseEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { parseBold } from "@/lib/parse-bold";
import type { SummarySegment } from "@/lib/summary-person-links";
import { useAppChrome, type Session } from "@/app/components/AppChrome";
import {
  deuteErstellungsFehler,
  neuErstellbar,
  shouldShowRegenPanel,
  summaryAnsicht,
  type SummaryDoc,
} from "@/lib/summary-ui";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { aktuellLader } from "@/lib/explorer-aktuell-laden";
import { meldeZusammenfassungErzeugt } from "@/lib/analytics/call-sites";
import { reportError } from "@/lib/error-reporting/reporter";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import {
  DOPPELKLICK_FRIST_MS,
  kurzfassungKlick,
  type KurzfassungZiel,
} from "@/lib/kurzfassung-klick";
import { ChevronDown, ChevronRight, RotateCcw, Sparkles } from "lucide-react";

// Rendert die (serverseitig angereicherten) Summary-Segmente: verlinkte Namen
// als <Link> auf das Personenprofil (bestehende .person-link-Optik), der
// Fraktions-Zusatz direkt dahinter als gedaempftes " (CDU)". Bold bleibt erhalten
// (<strong> innerhalb des Links). parseBold-Segmente (Fallback) tragen kein
// personId/fraktionZusatz -> sie rendern wie bisher.
function renderSummarySegments(segs: SummarySegment[]) {
  return segs.map((s, i) => {
    const inner = s.bold ? <strong>{s.text}</strong> : s.text;
    return (
      <Fragment key={i}>
        {s.personId ? (
          <Link href={`/person/${s.personId}`} className="person-link">
            {inner}
          </Link>
        ) : (
          inner
        )}
        {s.fraktionZusatz ? (
          <span className="sum-fraktion"> ({s.fraktionZusatz})</span>
        ) : null}
      </Fragment>
    );
  });
}

// Nur der Text der Kurzzusammenfassung, ohne Erstellen-/Neu-erstellen-UI: für
// die Kompaktzeile der Vorlagen-Karte (VorlageCard), die ihn als Popover über
// dem PDF zeigt. Kennt eine in dieser Seite gerade neu erstellte Fassung nicht
// (die lebt im State von <Summary>), sondern zeigt den Server-Stand.
export function SummaryKurztext({
  text,
  segments,
}: {
  text: string;
  segments?: SummarySegment[];
}) {
  return <p className="sum-text">{renderSummarySegments(segments ?? parseBold(text))}</p>;
}

// Kurz-Zusammenfassung im Zitat-Stil (linke Akzent-Kante). Rendert die
// **fett**-Markierungen des generierten Textes als echte <strong>-Elemente
// (parseBold + React-Text-Children -> HTML-escaped, kein dangerouslySetInnerHTML).
//
// Drei Zustaende, entschieden von lib/summary-ui.summaryAnsicht:
//   "text"       — es gibt eine Zusammenfassung (bisheriges Verhalten).
//   "erstellbar" — es gibt keine, aber sie liesse sich erzeugen: ein Knopf.
//   "nichts"     — null, die Sektion erscheint gar nicht erst.
//
// Der Erstellen-Knopf ist die Ausnahme von einer Kostenentscheidung: der
// stuendliche Lauf laesst alles aelter als SUMMARY_MAX_ALTER_TAGE aus (rund
// 1.800 Archiv-Vorlagen), weil pauschal zusammenzufassen Geld kostet, das
// womoeglich niemand braucht. Wer im Archiv auf eine konkrete Vorlage stoesst,
// holt sie sich hier einzeln — dieselbe Route, derselbe Prompt, dasselbe Modell.
// Eingeloggte Google-Nutzer sehen zusätzlich ein optionales Feedback-Feld und
// einen "Erneut erstellen"-Button: POST /api/regenerate-summary generiert die
// Zusammenfassung serverseitig neu (Prompt/Modell der Pipeline), speichert sie
// für alle und protokolliert alt/neu/Feedback in /feedback. Der Client schickt
// nur vorlageId + feedback; die neue Fassung kommt direkt aus der Response.
// (session !== null impliziert bereits einen konfigurierten Login — /api/auth/me
// liefert user nur bei loginConfigured.)
export default function Summary({
  d,
  session,
  segments,
  ziel = null,
}: {
  // Vorlage-Id + Text. Eine volle `Vorlage` passt strukturell; ein Feed-Eintrag
  // wird per zusammenfassungsDoc (lib/summary-ui) uebersetzt.
  d: SummaryDoc;
  session: Session | null;
  // Serverseitig annotierte Segmente dieser Vorlage (Namen verlinkt +
  // Fraktions-Zusatz). Fehlt -> Fallback auf parseBold. Gilt NUR fuer den
  // Server-Text; nach einem Regenerate zaehlen die override.segments.
  segments?: SummarySegment[];
  // Wohin ein Klick auf den Text führt: dasselbe Ziel wie der Titel der Karte
  // (lib/kurzfassung-klick). Fehlt es, bleibt der Text passiv, etwa auf der
  // Vorlagenseite selbst, wo der Titel auch kein Link ist.
  ziel?: KurzfassungZiel | null;
}) {
  const router = useRouter();
  // Der aufgeschobene Weg eines schlichten Klicks (s. DOPPELKLICK_FRIST_MS).
  const wartet = useRef<number | null>(null);
  useEffect(
    () => () => {
      if (wartet.current !== null) window.clearTimeout(wartet.current);
    },
    []
  );
  // Nur die Abweichung vom Server-Stand als State (kein Prop-Duplikat): so
  // gewinnt ein frisches d.kurzzusammenfassung nach Revalidate wieder, solange
  // in dieser Instanz nicht regeneriert wurde. Enthaelt Text UND die dazu
  // passenden Segmente (die alten Prop-Segmente duerfen NIE auf den neuen Text).
  const [override, setOverride] = useState<{ text: string; segments: SummarySegment[] } | null>(
    null
  );
  const [feedback, setFeedback] = useState("");
  const [loading, setLoading] = useState(false);
  // `dauerhaft` heisst: ein zweiter Versuch bringt nichts (gescanntes PDF ohne
  // Texterkennung). Dann verschwindet der Knopf und nur der Hinweis bleibt.
  const [fehler, setFehler] = useState<{ dauerhaft: boolean; text: string } | null>(null);
  // Regenerier-Panel ist per Default ZU (es sass sonst offen auf jeder Karte).
  // Bewusst pro Karte und NICHT persistiert: kein localStorage, kein globaler
  // Zustand — der Nutzer klappt genau die eine Karte auf, die er meint.
  const [regenOpen, setRegenOpen] = useState(false);
  // Vor dem fruehen return: Hooks duerfen nicht konditional laufen.
  const panelId = useId();
  // Die Arten mit registriertem Prompt kommen aus /api/auth/me (s. dort, warum
  // nicht als Prop von der Seite): eine Liste je Seitenaufbau statt einer
  // Kopie je Karte, und die Detailseite bekommt sie ohne eigene Verdrahtung.
  const { zusammenfassbareArten, profilGeladen } = useAppChrome();

  const istSitzung = d.art === "sitzung";
  const text = override?.text ?? d.kurzzusammenfassung ?? "";
  const ansicht = summaryAnsicht(
    { id: d.id, kurzzusammenfassung: text, vorlagenart: d.vorlagenart },
    zusammenfassbareArten,
    Boolean(session),
    profilGeladen
  );
  if (ansicht === "nichts") return null;

  // Ein Handler fuer beide Anlaesse. Der Unterschied liegt allein im Bestand
  // (gibt es schon eine Zusammenfassung?), und den kennt der Server besser als
  // der Client: erzeugt ein Kollege sie zwischen Seitenaufbau und Klick, meldet
  // die Antwort `neuerstellung` und das Protokoll traegt korrekt alt/neu.
  async function handleErzeugen() {
    setLoading(true);
    setFehler(null);
    addBreadcrumb("action", "summary-erzeugen", {
      vorlageId: d.id,
      art: istSitzung ? "sitzung" : "vorlage",
      // Was der Client erwartet; die Wahrheit steht in der Antwort.
      anlassErwartet: ansicht === "erstellbar" ? "erstellung" : "neuerstellung",
      hasFeedback: Boolean(feedback.trim()),
    });
    try {
      // Zwei Routen, eine Oberflaeche. Welche zustaendig ist, sagt `d.art`:
      // bei einer Sitzung ist `d.id` eine SITZUNGS-Id, die die Vorlagen-Route
      // nicht aufloest (s. lib/summary-ui.zusammenfassungsDoc).
      const res = await fetch(
        istSitzung ? "/api/regenerate-sitzungs-summary" : "/api/regenerate-summary",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(
            istSitzung
              ? { sitzungId: d.id, feedback: feedback.trim() || undefined }
              : { vorlageId: d.id, feedback: feedback.trim() || undefined },
          ),
        },
      );
      const data = await res.json().catch(() => null);
      if (!res.ok || !data?.summary) {
        const gedeutet = deuteErstellungsFehler(res.status, data);
        setFehler(gedeutet);
        // Ein fehlender Volltext ist ein Sachverhalt, kein Defekt: das PDF ist
        // ein Scan, den die OCR-Bremse nie durch die Texterkennung geschickt
        // hat. Er steht sichtbar in der Oberflaeche, gehoert aber in keine
        // Fehler-Mail. Alles andere wird wie bisher gemeldet.
        if (!gedeutet.dauerhaft) {
          reportError(new Error(gedeutet.text), {
            action: "summary-erzeugen",
            vorlageId: d.id,
            status: res.status,
          });
        }
        return;
      }
      // Server liefert die zum neuen Text passenden Segmente mit; fehlen sie
      // (Annotation serverseitig uebersprungen), faellt der Client auf parseBold.
      const newSegments: SummarySegment[] = Array.isArray(data.segments)
        ? data.segments
        : parseBold(data.summary);
      setOverride({ text: data.summary, segments: newSegments });
      // Der Explorer haelt seinen Bestand im Modul-Cache (lib/explorer-
      // aktuell-laden.ts); ohne Verwerfen zeigte ein Zurueck zum Explorer bis
      // zu fuenf Minuten die alte Fassung — samt Erstellen-Knopf.
      aktuellLader.verwerfen();
      meldeZusammenfassungErzeugt(data.anlass === "erstellung" ? "erstellung" : "neuerstellung");
      setFeedback("");
      // Erfolg -> das Panel hat seinen Zweck erfuellt und macht wieder Platz.
      setRegenOpen(false);
    } catch (err) {
      if (!isTransientNetworkError(err)) {
        reportError(err, { action: "summary-erzeugen", vorlageId: d.id });
      }
      setFehler({ dauerhaft: false, text: err instanceof Error ? err.message : "Fehler" });
    } finally {
      setLoading(false);
    }
  }

  // Noch keine Zusammenfassung, aber sie liesse sich erzeugen: ein Knopf statt
  // der Sektion. Bewusst OHNE Feedback-Feld — vor dem ersten Ergebnis gibt es
  // nichts, worauf sich eine Rueckmeldung beziehen koennte; danach steht der
  // gewohnte "Neu erstellen"-Weg samt Textfeld zur Verfuegung.
  // Vor dem Login-Check derselbe Knopf unsichtbar als Platzhalter
  // (lib/summary-ui.summaryAnsicht, „vorbehalt").
  if (ansicht === "vorbehalt") {
    return (
      <div className="sum sum-erstellen platz-halter" aria-hidden="true">
        <span className="sum-regenerate-toggle">
          <Sparkles className="ic" />
          <span>Kurzzusammenfassung erstellen</span>
        </span>
      </div>
    );
  }
  if (ansicht === "erstellbar") {
    return (
      <div className="sum sum-erstellen">
        {!fehler?.dauerhaft && (
          <button
            type="button"
            className="sum-regenerate-toggle"
            onClick={handleErzeugen}
            disabled={loading}
          >
            <Sparkles className="ic" aria-hidden="true" />
            <span>{loading ? "Erstelle…" : "Kurzzusammenfassung erstellen"}</span>
          </button>
        )}
        {fehler && (
          <span className={fehler.dauerhaft ? "sum-erstellen-hinweis" : "sum-regenerate-err"}>
            {fehler.text}
          </span>
        )}
      </div>
    );
  }

  // Der Text benimmt sich wie ein Link auf `ziel`, ohne einer zu sein (s.
  // lib/kurzfassung-klick). Bewusst kein role="link"/tabIndex: der Titel der
  // Karte ist derselbe Weg und schon ein Tab-Stopp; ein zweiter wäre für
  // Tastatur und Screenreader nur Wiederholung.
  function beiKlick(ev: MouseEvent<HTMLParagraphElement>) {
    if (!ziel) return;
    // Der zweite Klick eines Doppelklicks nimmt den ersten zurück.
    if (ev.detail > 1 && wartet.current !== null) {
      window.clearTimeout(wartet.current);
      wartet.current = null;
    }
    const inneres = (ev.target as Element).closest?.(
      "a, button, input, textarea, select, label, summary"
    );
    const auswahl = window.getSelection();
    const wie = kurzfassungKlick({
      ziel,
      imInteraktiven: Boolean(inneres && ev.currentTarget.contains(inneres)),
      textAusgewaehlt: Boolean(auswahl && !auswahl.isCollapsed && auswahl.toString().trim()),
      klickZahl: ev.detail,
      taste: ev.button,
      meta: ev.metaKey,
      ctrl: ev.ctrlKey,
      shift: ev.shiftKey,
      alt: ev.altKey,
    });
    if (wie === "nichts") return;
    ev.preventDefault();
    addBreadcrumb("action", "kurzfassung-klick", { id: d.id, wie });
    if (wie === "neuer-tab") {
      window.open(ziel.href, "_blank", "noopener");
      return;
    }
    const href = ziel.href;
    wartet.current = window.setTimeout(() => {
      wartet.current = null;
      router.push(href);
    }, DOPPELKLICK_FRIST_MS);
  }

  // Segment-Quelle: nach Regenerate die override.segments (zum neuen Text),
  // sonst die Server-Prop-Segmente, sonst der parseBold-Fallback.
  const segs: SummarySegment[] = override ? override.segments : segments ?? parseBold(text);
  const panelOffen = shouldShowRegenPanel(regenOpen, fehler?.text ?? null);
  // Kein Knopf fuer Arten ohne Prompt im Artefakt: die Route lehnte ab.
  // Ohne Vorlagenart (Sitzungsseite) faengt die Route den Fall mit
  // `kein_prompt` ab; danach verschwindet der Knopf wie beim fehlenden Volltext.
  const nachziehbar =
    Boolean(session) &&
    !fehler?.dauerhaft &&
    (istSitzung || neuErstellbar(d.vorlagenart, zusammenfassbareArten));
  // Bis Anmeldung und Artenliste feststehen, hält ein unsichtbarer Zwilling
  // den Platz des Knopfs: er kam sonst auf jeder Karte erst nach
  // /api/auth/me dazu und schob alles darunter nach unten (Layout Shift).
  const nachziehbarVorbehalt = !profilGeladen && !nachziehbar && !fehler?.dauerhaft;
  return (
    <div className="sum sum-quote">
      <p
        className={ziel ? "sum-text sum-text-ziel" : "sum-text"}
        onClick={ziel ? beiKlick : undefined}
        onAuxClick={ziel ? beiKlick : undefined}
        // Ohne das startet Chrome unter Windows beim Mittelklick zusätzlich
        // den Autoscroll; bei einem echten <a> unterdrückt er ihn selbst.
        onMouseDown={
          ziel
            ? (ev) => {
                if (ev.button === 1) ev.preventDefault();
              }
            : undefined
        }
      >
        {renderSummarySegments(segs)}
      </p>
      {nachziehbarVorbehalt && (
        <span className="sum-regenerate-toggle platz-halter" aria-hidden="true">
          <RotateCcw className="ic" />
          <span>Neu erstellen</span>
          <ChevronRight className="ic" />
        </span>
      )}
      {nachziehbar && (
        <>
          <button
            type="button"
            className="sum-regenerate-toggle"
            aria-expanded={panelOffen}
            aria-controls={panelId}
            onClick={() => setRegenOpen((o) => !o)}
          >
            <RotateCcw className="ic" aria-hidden="true" />
            <span>Neu erstellen</span>
            {panelOffen ? (
              <ChevronDown className="ic" aria-hidden="true" />
            ) : (
              <ChevronRight className="ic" aria-hidden="true" />
            )}
          </button>
          {/* Nur die ANZEIGE haengt am Zustand — feedback/fehler bleiben im
              State, damit ein versehentliches Zuklappen den getippten Text
              nicht verwirft. */}
          {panelOffen && (
            <div className="sum-regenerate" id={panelId}>
              <textarea
                className="sum-feedback"
                value={feedback}
                onChange={(e) => setFeedback(e.target.value)}
                placeholder="Was soll die KI anders machen? (optional)"
                rows={2}
                maxLength={2000}
                disabled={loading}
              />
              <button
                type="button"
                className="sum-regenerate-btn"
                onClick={handleErzeugen}
                disabled={loading}
              >
                {loading ? "Erstelle…" : "Neue Zusammenfassung erstellen"}
              </button>
              {fehler && <span className="sum-regenerate-err">{fehler.text}</span>}
            </div>
          )}
        </>
      )}
      {fehler?.dauerhaft && <span className="sum-erstellen-hinweis">{fehler.text}</span>}
    </div>
  );
}
