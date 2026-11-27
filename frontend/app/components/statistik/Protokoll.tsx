// Der Protokoll-Teil von /statistik: was Nutzer eingegeben haben und was sie
// dabei bekommen haben.
//
// Server-Component ohne jedes Client-JS: Aufklappen macht `<details>`. Die
// Seite ist ein internes Werkzeug hinter dem Passwort-Gate; sie soll schnell
// laden und ohne Hydration funktionieren, nicht hübsch animieren.
//
// Absichtlich VOLLSTÄNDIG statt zusammengefasst: der Zweck der Seite ist,
// eine vergangene Vorschau nachvollziehen zu können, OHNE sie erneut zu
// fahren (ein Rechenlauf kostet Geld und liefert wegen des LLM ohnehin ein
// leicht anderes Ergebnis). Deshalb steht hier die Regel mit ihren Begriffen
// und die Trefferliste mit den Stellen des Inhaltsauszugs (Altbestand:
// Begründung und Fundstelle), nicht nur eine Zahl.

import {
  teileProtokoll,
  suchbegriffeGebuendelt,
  zeitLabel,
  pseudonymLabel,
  ART_LABELS,
  type ProtokollEintrag,
} from "@/lib/protokoll/ansicht";
import { normalisiereTreffer, rhythmusLabel, type AboTreffer } from "@/lib/abo";
import { trefferDoktypLabel, trefferStellen, trefferTitel, zitatEtikett } from "@/lib/abo-treffer";
import { KI_ETIKETT } from "@/lib/meldungen";

type Regel = {
  titel?: string;
  slugs?: string[];
  orte?: string[];
  any_of?: string[][];
  not?: string[];
  begruendung?: string;
  rueckfrage?: string;
};

// Über dieselbe Normalisierung wie die Abo-Seite: Titel, Doktyp und Stellen
// entscheidet lib/abo-treffer.ts für alle drei Ansichten.
function alsTreffer(wert: unknown): AboTreffer[] {
  return Array.isArray(wert) ? wert.map(normalisiereTreffer) : [];
}

function alsRegel(wert: unknown): Regel | null {
  return wert && typeof wert === "object" ? (wert as Regel) : null;
}

function zahl(wert: unknown): number | null {
  return typeof wert === "number" && Number.isFinite(wert) ? wert : null;
}

function text(wert: unknown): string {
  return typeof wert === "string" ? wert : "";
}

function TrefferListe({ treffer, titel }: { treffer: AboTreffer[]; titel: string }) {
  if (treffer.length === 0) return null;
  return (
    <details className="pxl-details">
      <summary>
        {titel} ({treffer.length})
      </summary>
      <ol className="pxl-treffer">
        {treffer.map((t, i) => (
          <li key={t.id || i}>
            <div className="pxl-treffer-kopf">
              {t.pdf_view_url ? (
                <a href={t.pdf_view_url} target="_blank" rel="noreferrer">
                  {trefferTitel(t)}
                </a>
              ) : (
                <span>{trefferTitel(t)}</span>
              )}
              {typeof t.konfidenz === "number" && (
                <span className="pxl-konf">{Math.round(t.konfidenz * 100)} %</span>
              )}
            </div>
            <div className="pxl-treffer-meta">
              {[t.kommune, t.gremium, trefferDoktypLabel(t), t.datum].filter(Boolean).join(" · ")}
            </div>
            {trefferStellen(t).map((s, j) => (
              <div key={j}>
                {s.top && <p className="abo-treffer-top">{s.top}</p>}
                <p className="pxl-treffer-text">
                  <span className="abo-treffer-etikett">{KI_ETIKETT}</span>
                  {s.zusammenfassung}
                </p>
                {s.zitat && (
            <>
              <span className="abo-treffer-etikett abo-treffer-zitat-etikett">{zitatEtikett(s)}</span>
              <blockquote className="pxl-treffer-zitat">{s.zitat}</blockquote>
            </>
          )}
              </div>
            ))}
          </li>
        ))}
      </ol>
    </details>
  );
}

function RegelChips({ regel }: { regel: Regel }) {
  const gruppen = (regel.any_of ?? []).filter((g) => g.length > 0);
  const hatNichts =
    gruppen.length === 0 &&
    (regel.orte ?? []).length === 0 &&
    (regel.slugs ?? []).length === 0 &&
    (regel.not ?? []).length === 0;
  if (hatNichts) return null;
  return (
    <div className="pxl-regel">
      {gruppen.map((gruppe, i) => (
        <span className="pxl-chipgruppe" key={i}>
          {gruppe.map((b) => (
            <span className="pxl-chip" key={b}>
              {b}
            </span>
          ))}
        </span>
      ))}
      {(regel.orte ?? []).length > 0 && (
        <span className="pxl-chipgruppe">
          <span className="pxl-chip-art">Orte</span>
          {(regel.orte ?? []).map((o) => (
            <span className="pxl-chip" key={o}>
              {o}
            </span>
          ))}
        </span>
      )}
      {(regel.slugs ?? []).length > 0 && (
        <span className="pxl-chipgruppe">
          <span className="pxl-chip-art">Kommunen</span>
          {(regel.slugs ?? []).map((s) => (
            <span className="pxl-chip" key={s}>
              {s}
            </span>
          ))}
        </span>
      )}
      {(regel.not ?? []).length > 0 && (
        <span className="pxl-chipgruppe">
          <span className="pxl-chip-art">Nicht</span>
          {(regel.not ?? []).map((n) => (
            <span className="pxl-chip is-not" key={n}>
              {n}
            </span>
          ))}
        </span>
      )}
    </div>
  );
}

function Eintrag({ eintrag }: { eintrag: ProtokollEintrag }) {
  const regel = alsRegel(eintrag.regel);
  const treffer = alsTreffer(eintrag.treffer);
  const knapp = alsTreffer(eintrag.knapp_daneben);
  const satz = text(eintrag.satz) || text(eintrag.titel);
  const hinweis = text(eintrag.hinweis);
  const meldung = text(eintrag.meldung);
  const kandidaten = zahl(eintrag.kandidaten);
  const geprueft = zahl(eintrag.geprueft);
  const dauer = zahl(eintrag.dauer_ms);

  const zahlen = [
    kandidaten !== null ? `${kandidaten} Kandidaten` : "",
    geprueft !== null ? `${geprueft} geprüft` : "",
    eintrag.art === "vorschau" || eintrag.art === "rueckblick"
      ? `${treffer.length} Treffer`
      : "",
    dauer !== null ? `${(dauer / 1000).toFixed(1)} s` : "",
  ].filter(Boolean);

  return (
    <article className={`pxl-eintrag is-${eintrag.art}`}>
      <header className="pxl-kopf">
        <span className="pxl-art">{ART_LABELS[eintrag.art] ?? eintrag.art}</span>
        <span className="pxl-zeit">{zeitLabel(eintrag.zeit)}</span>
        {/* Monospace, damit sich Hex-Kurzformen untereinander vergleichen
            lassen; im title steht das volle Pseudonym, weil man genau das für
            den Filter-Link und für die CLI-Auflösung kopieren muss. Keine
            eigene CSS-Klasse: globals.css gehört gerade jemand anderem. */}
        <span
          className="pxl-person"
          style={{ fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace" }}
          title={text(eintrag.pseudonym) || undefined}
        >
          {pseudonymLabel(eintrag)}
        </span>
        {text(eintrag.rhythmus) && (
          // Über rhythmusLabel, nicht roh: im Protokoll steht der technische
          // Wert ("woechentlich"), und der gehört nicht auf einen Bildschirm.
          <span className="pxl-person">{rhythmusLabel(text(eintrag.rhythmus))}</span>
        )}
      </header>

      {satz && <p className="pxl-satz">{satz}</p>}
      {hinweis && (
        <p className="pxl-hinweis">
          <b>Nachgeschärft:</b> {hinweis}
        </p>
      )}
      {meldung && (
        <p className="pxl-fehler">
          <b>Fehler:</b> {meldung}
        </p>
      )}

      {regel && <RegelChips regel={regel} />}
      {regel?.begruendung && <p className="pxl-warum">{regel.begruendung}</p>}

      {zahlen.length > 0 && <div className="pxl-zahlen">{zahlen.join(" · ")}</div>}

      <TrefferListe treffer={treffer} titel="Diese Dokumente kamen zurück" />
      <TrefferListe treffer={knapp} titel="Knapp verworfen" />
    </article>
  );
}

export default function Protokoll({ eintraege }: { eintraege: ProtokollEintrag[] }) {
  const { themen, suchen, anzahlVorschauen, anzahlAbos } = teileProtokoll(eintraege);
  const begriffe = suchbegriffeGebuendelt(suchen);
  const ohneTreffer = begriffe.filter((b) => b.treffer === 0).length;

  return (
    <>
      <section className="pxl-block">
        <h2 className="pxl-h2">Themen-Monitoring: was eingegeben wurde</h2>
        <p className="pxl-sub">
          Jede Eingabe auf /themen-monitoring mit der daraus gebauten Regel und
          den Dokumenten, die zurückkamen. {anzahlVorschauen} Vorschauen und{" "}
          {anzahlAbos} daraus angelegte Abos.
        </p>
        {themen.length === 0 ? (
          <p className="stx-empty">
            In diesem Zeitraum hat niemand etwas eingegeben.
          </p>
        ) : (
          <div className="pxl-liste">
            {themen.map((e) => (
              <Eintrag eintrag={e} key={e.id} />
            ))}
          </div>
        )}
      </section>

      <section className="pxl-block">
        <h2 className="pxl-h2">Explorer: wonach gesucht wurde</h2>
        <p className="pxl-sub">
          {begriffe.length} verschiedene Begriffe, davon {ohneTreffer} ohne
          Treffer. Begriffe ohne Treffer sind die interessantesten: dort fehlt
          entweder ein Dokument oder ein Synonym.
        </p>
        {begriffe.length === 0 ? (
          <p className="stx-empty">In diesem Zeitraum wurde nicht gesucht.</p>
        ) : (
          <div className="pxl-tabelle" role="table">
            <div className="pxl-zeile pxl-zeile-kopf" role="row">
              <span role="columnheader">Suchbegriff</span>
              <span role="columnheader">Mal</span>
              <span role="columnheader">Treffer</span>
              <span role="columnheader">zuletzt</span>
            </div>
            {begriffe.map((b) => (
              <div
                className={`pxl-zeile${b.treffer === 0 ? " is-leer" : ""}`}
                role="row"
                key={b.begriff}
              >
                <span role="cell">{b.begriff}</span>
                <span role="cell">{b.anzahl}</span>
                <span role="cell">{b.treffer}</span>
                <span role="cell">{zeitLabel(b.zuletzt)}</span>
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}
