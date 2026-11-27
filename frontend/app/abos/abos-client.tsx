"use client";

import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import Link from "next/link";
import {
  Archive,
  CalendarDays,
  ChevronDown,
  CircleAlert,
  Clock,
  Inbox,
  Landmark,
  Mail,
  Plus,
  Search,
  Siren,
  Tag,
  Users,
} from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import { useAbos } from "@/app/components/BeobachtetProvider";
import { BeobachteteUebersicht } from "@/app/components/BeobachteteUebersicht";
import { GremienAboEinstellungen } from "@/app/components/GremienAboEinstellungen";
import { ThemenListe } from "@/app/themen-monitoring/themen-liste";
import { StoryalarmAboDialog } from "@/app/storyalarm/components/StoryalarmAboKnopf";
import { normalisiereAbo, type Abo } from "@/lib/abo";
import {
  aboSatz,
  abweichungen,
  abweichungSatz,
  aktiveZusatzAdressen,
  baueGremienAboNutzlast,
  bilanz,
  entwurfAendern,
  entwurfDaten,
  type GremienAboDaten,
  empfaengerSatz,
  panelSatz,
  taktLabel,
  verlauf,
  vorschlagsAdressen,
  wochentagKurz,
  zeileZusatz,
} from "@/lib/abo-gremien";
import {
  ABO_ARTEN,
  andereMitTakt,
  artHref,
  buendelSatz,
  gremienTafel,
  kachelGremien,
  kachelPersonen,
  kachelStoryalarm,
  kachelThemen,
  startArt,
  zahlWort,
  type AboArt,
  type KachelStand,
} from "@/lib/abos-uebersicht";
import type { GremiumTreffer } from "@/lib/gremien-suche";
import { gremiumPfad } from "@/lib/gremium-detail";
import { sitzungPfad } from "@/lib/sitzung-detail";
import { cityColor } from "@/lib/city-colors";
import { isoDatumInBerlin } from "@/lib/format-date";
import { meldeAbosArt, meldeGremienAbo } from "@/lib/analytics/call-sites";
import { meldeStoryalarmAbo } from "@/lib/analytics/storyalarm-meldung";
import { PRIVAT } from "@/lib/analytics/posthog-config";
import { addBreadcrumb } from "@/lib/error-reporting/breadcrumbs";
import { isTransientNetworkError } from "@/lib/error-reporting/filter-noise";
import { reportError } from "@/lib/error-reporting/reporter";
import { PERSON_SUCHEN_HREF } from "@/lib/mandatstraeger-url";
import { aboSatz as storyalarmSatz, taktSatz } from "@/lib/abo-storyalarm";

// Der Bereich „Abos" (Entwurf mockups/src/gremien-abos/variante-G.html). Was die
// Kacheln zählen und wie die Liste geordnet ist, steht in
// lib/abos-uebersicht.ts; die Sätze der Zeilen in lib/abo-gremien.ts. Hier wird
// nur gerendert und bedient.
//
// Alles, was vom heutigen Datum abhängt (nächste Mail, Verlauf, Abgeschlossen),
// entsteht nach dem Mount: der Server kennt weder die Abos noch den Moment des
// Besuchs.

const KACHELN: { art: AboArt; name: string; Icon: typeof Landmark; label: string }[] = [
  { art: "gremien", name: "Gremien & Sitzungen", Icon: Landmark, label: "Gremien und Sitzungen" },
  { art: "themen", name: "Themen", Icon: Tag, label: "Themen" },
  { art: "personen", name: "Mandatsträger", Icon: Users, label: "Mandatsträger" },
  { art: "storyalarm", name: "Storyalarm", Icon: Siren, label: "Storyalarm" },
];

export default function AbosClient({
  start,
  serviceUrl,
  konfiguriert,
}: {
  start: AboArt | null;
  serviceUrl: string;
  konfiguriert: boolean;
}) {
  const { session, profilGeladen, aboArt, setzeAboArt } = useAppChrome();
  const abos = useAbos();
  const aktiviere = abos?.aktiviere;
  useEffect(() => {
    aktiviere?.();
  }, [aktiviere]);

  // Ohne `?art=` steht die Kachel erst mit dem Profil fest (zuletzt gewählt).
  // Bis dahin ist keine gewählt, statt kurz Gremien zu zeigen und umzuspringen.
  const [gewaehlt, setArt] = useState<AboArt | null>(start);
  const art = gewaehlt ?? (profilGeladen ? startArt(null, aboArt) : null);
  const [jetzt, setJetzt] = useState<Date | null>(null);
  useEffect(() => setJetzt(new Date()), []);
  const heute = jetzt ? isoDatumInBerlin(jetzt) : null;
  const knoepfe = useRef<(HTMLButtonElement | null)[]>([]);

  const bereit = !!abos?.bereit && !!jetzt && !!heute;
  const liste = abos?.abos ?? [];
  const kacheln = useMemo(() => {
    if (!bereit) return null;
    return {
      gremien: kachelGremien(liste, jetzt!, heute!),
      themen: kachelThemen(liste, jetzt!),
      personen: kachelPersonen(liste, jetzt!),
      storyalarm: kachelStoryalarm(liste),
    };
  }, [bereit, liste, jetzt, heute]);

  if (!konfiguriert) {
    return (
      <div className="abo-hinweis ga-meldung">
        <b>Der Abo-Dienst ist hier nicht hinterlegt.</b>
        <p>
          Diese Seite spricht den Dienst direkt an, deshalb braucht sie seine Adresse in der
          Umgebungsvariablen <code>NEXT_PUBLIC_ABO_SERVICE_URL</code>. Sobald sie gesetzt und die
          Seite neu gebaut ist, erscheinen hier die Abos.
        </p>
      </div>
    );
  }

  function waehle(neu: AboArt) {
    if (neu === art) return;
    addBreadcrumb("action", "abos-art", { art: neu });
    meldeAbosArt(neu);
    setArt(neu);
    setzeAboArt(neu);
    // Flow: die Kachel wechselt die Liste ohne Laden; die Adresse zieht mit,
    // damit Neuladen und geteilte Links dieselbe Liste zeigen.
    window.history.replaceState(null, "", artHref(neu));
  }

  function taste(e: KeyboardEvent<HTMLButtonElement>, i: number) {
    const schritt = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!schritt) return;
    e.preventDefault();
    const ziel = (i + schritt + ABO_ARTEN.length) % ABO_ARTEN.length;
    knoepfe.current[ziel]?.focus();
    waehle(ABO_ARTEN[ziel]);
  }

  return (
    <>
      <div className="ga-kacheln sa-abo-vier" role="group" aria-label="Abo-Arten">
        {KACHELN.map((k, i) => (
          <Kachel
            key={k.art}
            ref={(el) => {
              knoepfe.current[i] = el;
            }}
            name={k.name}
            Icon={k.Icon}
            gewaehlt={art === k.art}
            stand={kacheln?.[k.art] ?? null}
            abmeldungen={k.art === "gremien" ? (kacheln?.gremien.abmeldungen ?? 0) : 0}
            onClick={() => waehle(k.art)}
            onKeyDown={(e) => taste(e, i)}
          />
        ))}
      </div>

      {art === "gremien" && (
        <GremienTafelAnsicht
          abos={liste}
          bereit={bereit}
          fehler={abos?.bereit ? null : (abos?.fehler ?? null)}
          heute={heute}
          eigeneEmail={session?.email ?? ""}
        />
      )}

      {art === "themen" && (
        <section className="kachel ga-tafel" aria-label="Themen">
          <div className="ga-tafel-innen">
            <ThemenListe
              serviceUrl={serviceUrl}
              konfiguriert={konfiguriert}
              onGeaendert={abos?.ladeNeu}
            />
          </div>
        </section>
      )}

      {art === "personen" && (
        <section className="kachel ga-tafel" aria-label="Mandatsträger">
          <div className="kachel-kopf ga-tafel-kopf">
            <p className="ga-buendel">
              <Users className="ic" aria-hidden="true" />
              <span>Personen beobachtest du in ihrem Dossier unter Mandatsträger.</span>
            </p>
            <span className="rechts">
              <Link className="btn btn-sm" href={PERSON_SUCHEN_HREF}>
                <Search className="ic" aria-hidden="true" />
                Person suchen
              </Link>
            </span>
          </div>
          <div className="ga-tafel-innen">
            <BeobachteteUebersicht ohneKopf />
          </div>
        </section>
      )}

      {art === "storyalarm" && (
        <StoryalarmTafel
          abo={abos?.storyalarmAbo ?? null}
          bereit={bereit}
          fehler={abos?.bereit ? null : (abos?.fehler ?? null)}
          adresse={session?.email ?? ""}
        />
      )}
    </>
  );
}

// ---------------------------------------------------- Storyalarm-Tafel

/**
 * Die Tafel „Storyalarm": das eine Abo der Adresse als Zeile mit „ändern“,
 * das denselben Dialog öffnet wie der Knopf auf /storyalarm. Ohne Abo führt
 * sie zum Reiter, wo man es anlegt (dort steht auch, was der Storyalarm ist).
 */
function StoryalarmTafel({
  abo,
  bereit,
  fehler,
  adresse,
}: {
  abo: Abo | null;
  bereit: boolean;
  fehler: string | null;
  adresse: string;
}) {
  const { region } = useAppChrome();
  const abos = useAbos();
  const [offen, setOffen] = useState(false);
  const [meldung, setMeldung] = useState<string | null>(null);
  const [beendet, setBeendet] = useState<Abo | null>(null);
  const daten = abo?.storyalarm ?? null;

  async function rueckgaengig() {
    if (!abos || !beendet) return;
    const erg = await abos.aendereStoryalarmAbo(beendet.id, { aktiv: true });
    if (erg.ok) {
      const d = erg.abo.storyalarm;
      meldeStoryalarmAbo({
        aktion: "angelegt",
        takt: d?.takt.art ?? "sofort",
        nur_stark: d?.nurStark ?? false,
        gebiete_n: d?.gebiete.length ?? 0,
        mit_wunsch: false,
      });
      setBeendet(null);
      setMeldung(null);
    } else {
      setMeldung(erg.fehler);
    }
  }
  return (
    <section className="kachel ga-tafel" aria-label="Storyalarm">
      <div className="kachel-kopf ga-tafel-kopf">
        <p className="ga-buendel">
          <Mail className="ic" aria-hidden="true" />
          <span>Ein Abo je Adresse, für alle Gebiete und Kategorien zusammen.</span>
        </p>
        <span className="rechts">
          <Link className="btn btn-sm" href="/storyalarm">
            <Siren className="ic" aria-hidden="true" />
            Zum Storyalarm
          </Link>
        </span>
      </div>
      <div className="ga-tafel-innen">
        {fehler && <p className="abo-fehler">{fehler}</p>}
        {!bereit ? (
          <p className="sa-abo-zeile platz-halter" aria-hidden="true">
            Storyalarm
          </p>
        ) : daten && abo ? (
          <div className="sa-abo-zeile">
            <div className="sa-abo-zeile-text">
              <b>Storyalarm, {taktSatz(daten.takt)}</b>
              <span>{storyalarmSatz(daten)}</span>
            </div>
            <button type="button" className="btn btn-sm" aria-haspopup="dialog" onClick={() => setOffen(true)}>
              ändern
            </button>
          </div>
        ) : (
          <p className="sa-abo-leer" role="status">
            {beendet ? (
              <>
                {meldung && <span className="abo-fehler sa-abo-teilfehler">{meldung} </span>}
                Abo beendet.{" "}
                <button type="button" className="abo-linkbtn sa-abo-link" onClick={rueckgaengig}>
                  Rückgängig
                </button>
              </>
            ) : (
              <>
                {meldung ?? "Du hast den Storyalarm noch nicht abonniert."}{" "}
                <Link href="/storyalarm">Storyalarm öffnen</Link>
              </>
            )}
          </p>
        )}
      </div>
      {offen && abo && (
        <StoryalarmAboDialog
          abo={abo}
          aktuell={region ?? null}
          adresse={adresse}
          aufAbos
          onClose={() => setOffen(false)}
          onAngelegt={() => setMeldung(null)}
          onBeendet={(alt) => setBeendet(alt)}
          onWunschFehler={setMeldung}
        />
      )}
    </section>
  );
}

// -------------------------------------------------------------- Kachel

function Kachel({
  ref,
  name,
  Icon,
  gewaehlt,
  stand,
  abmeldungen,
  onClick,
  onKeyDown,
}: {
  ref: (el: HTMLButtonElement | null) => void;
  name: string;
  Icon: typeof Landmark;
  gewaehlt: boolean;
  stand: KachelStand | null;
  abmeldungen: number;
  onClick: () => void;
  onKeyDown: (e: KeyboardEvent<HTMLButtonElement>) => void;
}) {
  // Bis die Abos da sind, halten unsichtbare Zeilen den Platz der Kachel.
  const laedt = stand === null;
  return (
    <button
      ref={ref}
      type="button"
      className="ga-kachel"
      aria-pressed={gewaehlt}
      onClick={onClick}
      onKeyDown={onKeyDown}
    >
      <span className="ga-k-kopf">
        <span className="ga-k-ic">
          <Icon className="ic" aria-hidden="true" />
        </span>
        <span className="ga-k-name">{name}</span>
      </span>
      <span className={`ga-k-zahl${laedt ? " platz-halter" : ""}`}>
        <b>{stand?.anzahl ?? 0}</b>
        <span>{zahlWort(stand?.anzahl ?? 0)}</span>
        {abmeldungen > 0 && (
          // Selective Attention: die Abweichung meldet auch die Kachel, damit
          // sie auffällt, wenn eine andere Liste offen ist.
          <span className="ga-k-warn" title={`${abmeldungen} ${abmeldungen === 1 ? "Abmeldung" : "Abmeldungen"}`}>
            <CircleAlert className="ic" aria-hidden="true" />
            <span>{abmeldungen}</span>
            <span className="ga-k-warn-wort">{abmeldungen === 1 ? "Abmeldung" : "Abmeldungen"}</span>
          </span>
        )}
      </span>
      <span className={`ga-k-status${laedt ? " platz-halter" : ""}`}>
        <span className="ga-k-zeile ga-k-naechste">
          <Clock className="ic" aria-hidden="true" />
          {stand?.naechste ?? "Nächste Mail"}
        </span>
        {(laedt || stand?.zuletzt) && (
          <span className="ga-k-zeile">
            <Inbox className="ic" aria-hidden="true" />
            {stand?.zuletzt ?? "Zuletzt"}
          </span>
        )}
      </span>
    </button>
  );
}

// ------------------------------------------------------- Gremien-Tafel

function GremienTafelAnsicht({
  abos,
  bereit,
  fehler,
  heute,
  eigeneEmail,
}: {
  abos: Abo[];
  bereit: boolean;
  fehler: string | null;
  heute: string | null;
  eigeneEmail: string;
}) {
  const [suche, setSuche] = useState(false);
  const [meldung, setMeldung] = useState<string | null>(null);
  const tafel = useMemo(
    () => (bereit && heute ? gremienTafel(abos, heute) : { laufend: [], abgeschlossen: [] }),
    [abos, bereit, heute],
  );
  const satz = buendelSatz(tafel.laufend);

  return (
    <section className="kachel ga-tafel" aria-label="Gremien und Sitzungen">
      <div className="kachel-kopf ga-tafel-kopf">
        <p className="ga-buendel">
          <Mail className="ic" aria-hidden="true" />
          <span>{satz || "Gleicher Takt heißt eine gemeinsame Mail."}</span>
        </p>
        <span className="rechts">
          <button
            type="button"
            className="btn btn-sm"
            aria-expanded={suche}
            onClick={() => {
              setMeldung(null);
              setSuche(!suche);
            }}
          >
            <Plus className="ic" aria-hidden="true" />
            Gremium hinzufügen
          </button>
        </span>
      </div>

      {suche && (
        <GremiumSuche
          eigeneEmail={eigeneEmail}
          laufend={tafel.laufend}
          onAbbrechen={() => setSuche(false)}
          onAbonniert={(name, satz) => {
            setSuche(false);
            setMeldung(`„${name}“ abonniert. ${satz} Ändern über „Bearbeiten“.`);
          }}
        />
      )}
      {meldung && (
        <p className="abo-ok ga-tafel-meldung" role="status">
          {meldung}
        </p>
      )}

      {fehler ? (
        <p className="abo-fehler ga-tafel-meldung" role="alert">
          {fehler}
        </p>
      ) : !bereit ? (
        <p className="ga-tafel-leer">Die Abos werden geladen …</p>
      ) : tafel.laufend.length === 0 ? (
        <p className="ga-tafel-leer">
          Noch kein Gremium und keine Sitzung abonniert. Auf jeder Gremien- und Sitzungsseite steht
          oben „Abonnieren“, oder du fügst hier ein Gremium hinzu.
        </p>
      ) : (
        <ul className="ga-liste">
          {tafel.laufend.map((abo) => (
            <GremienZeile
              key={abo.id}
              abo={abo}
              heute={heute!}
              laufend={tafel.laufend}
              eigeneEmail={eigeneEmail}
            />
          ))}
        </ul>
      )}

      {tafel.abgeschlossen.length > 0 && (
        <details className="ga-archiv">
          <summary>
            <Archive className="ic" aria-hidden="true" />
            Abgeschlossen ({tafel.abgeschlossen.length})
            <ChevronDown className="ic ga-chev" aria-hidden="true" />
          </summary>
          <ul className="ga-liste">
            {tafel.abgeschlossen.map((abo) => (
              <AbgeschlosseneZeile key={abo.id} abo={abo} />
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}

/** Name samt Link und Kommune, für laufende und abgeschlossene Zeilen gleich. */
function ZeilenTitel({ abo }: { abo: Abo }) {
  const d = abo.gremien!;
  const ziel = d.sitzung ? sitzungPfad(d.sitzung.id) : d.gremium.id ? gremiumPfad(d.gremium.id) : null;
  const ort = d.gremium.kommune || d.gremium.stadt;
  return (
    <div className="ga-zeile-titel">
      {ziel ? (
        <Link href={ziel} prefetch={false}>
          {d.gremium.name}
        </Link>
      ) : (
        <span>{d.gremium.name}</span>
      )}
      {d.sitzung && (
        <span className="ga-typ">
          Sitzung {wochentagKurz(d.sitzung.sitzungsdatum)}
          {d.sitzung.sitzungsdatum.slice(0, 4)}
        </span>
      )}
      {ort && (
        <span className="city" style={{ color: cityColor(ort) }}>
          {ort}
        </span>
      )}
    </div>
  );
}

function GremienZeile({
  abo,
  heute,
  laufend,
  eigeneEmail,
}: {
  abo: Abo;
  heute: string;
  laufend: Abo[];
  eigeneEmail: string;
}) {
  const abos = useAbos();
  const [offen, setOffen] = useState(false);
  const [fragtBeenden, setFragtBeenden] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const d = abo.gremien!;
  const typ = abo.typ === "sitzung" ? "sitzung" : "gremium";
  const zusatz = aktiveZusatzAdressen(d.empfaenger);
  const zusatzText = zeileZusatz(d);
  const schritte = verlauf(d, heute);

  async function quittiere(email: string) {
    if (!abos) return;
    setFehler(null);
    const r = await abos.quittiere(abo.id, email);
    if (!r.ok) setFehler(r.fehler);
  }

  async function beende() {
    if (!abos) return;
    setLaeuft(true);
    const ok = await abos.beende(abo.id);
    setLaeuft(false);
    if (!ok) {
      setFehler(abos.fehler ?? "Das Abo ließ sich nicht beenden.");
      return;
    }
    meldeGremienAbo(false, typ, d.gremium.slug, "abos");
  }

  return (
    <li className={`ga-zeile${offen ? " is-offen" : ""}`}>
      <span className="ga-art">
        {d.sitzung ? (
          <CalendarDays className="ic" aria-hidden="true" />
        ) : (
          <Landmark className="ic" aria-hidden="true" />
        )}
      </span>
      <div className="ga-zeile-b">
        <ZeilenTitel abo={abo} />
        <p className={`ga-zeile-was${offen ? ` ${PRIVAT}` : ""}`}>
          {offen ? panelSatz(typ, d.takt, zusatz, d.ausloeser) : aboSatz(typ, d.ausloeser)}
        </p>
        {!offen && (
          <p className={`ga-zeile-wie ${PRIVAT}`}>
            <b>{taktLabel(d.takt)}</b>
            <span>{empfaengerSatz(zusatz, "zeile")}</span>
            {zusatzText && <span>{zusatzText}</span>}
          </p>
        )}
        {abweichungen(d.empfaenger).map((a) => (
          <p key={a.email} className={`ga-abweichung ${PRIVAT}`}>
            <CircleAlert className="ic" aria-hidden="true" />
            <span>{abweichungSatz(a)}</span>
            <button type="button" className="abo-linkbtn" onClick={() => void quittiere(a.email)}>
              Verstanden
            </button>
          </p>
        ))}
        {schritte.length > 0 && (
          <ol className="ga-verlauf" aria-label="Verlauf des Sitzungs-Abos">
            {schritte.map((s) => (
              <li key={s.titel} className={s.zustand === "offen" ? undefined : s.zustand}>
                <b>{s.titel}</b>
                {s.text}
              </li>
            ))}
          </ol>
        )}
        {fehler && !offen && (
          <p className="abo-fehler" role="alert">
            {fehler}
          </p>
        )}
      </div>
      <button
        type="button"
        className="btn btn-sm ga-bearbeiten"
        aria-expanded={offen}
        onClick={() => {
          addBreadcrumb("action", "gremien-abo-bearbeiten", { abo: abo.id, offen: !offen });
          setOffen(!offen);
          setFragtBeenden(false);
        }}
      >
        {offen ? "Zuklappen" : "Bearbeiten"}
      </button>

      {offen && abos && (
        <div className="ga-zeile-einst">
          <GremienAboEinstellungen
            abo={abo}
            eigeneEmail={eigeneEmail}
            andereMitTakt={(t) => andereMitTakt(laufend, t, abo.id)}
            vorschlaege={vorschlagsAdressen(
              laufend.filter((a) => a.id !== abo.id),
              d.empfaenger.map((e) => e.email),
            )}
            aendere={(aenderung) => abos.aendereGremienAbo(abo.id, aenderung)}
          />
          {fehler && (
            <p className="abo-fehler" role="alert">
              {fehler}
            </p>
          )}
          <div className="ga-panel-fuss">
            {fragtBeenden ? (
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
              <button type="button" className="btn btn-sm btn-ghost ga-beenden" onClick={() => setFragtBeenden(true)}>
                Abo beenden
              </button>
            )}
            <span className="ga-rechts">
              <button type="button" className="btn btn-sm btn-primary" onClick={() => setOffen(false)}>
                Fertig
              </button>
            </span>
          </div>
        </div>
      )}
    </li>
  );
}

function AbgeschlosseneZeile({ abo }: { abo: Abo }) {
  const abos = useAbos();
  const [fragt, setFragt] = useState(false);
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const d = abo.gremien!;

  async function loesche() {
    if (!abos) return;
    setLaeuft(true);
    const ok = await abos.beende(abo.id);
    setLaeuft(false);
    if (!ok) setFehler(abos.fehler ?? "Das Abo ließ sich nicht löschen.");
    else meldeGremienAbo(false, abo.typ === "sitzung" ? "sitzung" : "gremium", d.gremium.slug, "abos");
  }

  return (
    <li className="ga-zeile">
      <span className="ga-art">
        {d.sitzung ? (
          <CalendarDays className="ic" aria-hidden="true" />
        ) : (
          <Landmark className="ic" aria-hidden="true" />
        )}
      </span>
      <div className="ga-zeile-b">
        <ZeilenTitel abo={abo} />
        <p className="ga-zeile-was">{bilanz(abo)}</p>
        {fehler && (
          <p className="abo-fehler" role="alert">
            {fehler}
          </p>
        )}
      </div>
      {fragt ? (
        <span className="ga-bearbeiten ga-rueckfrage">
          <button type="button" className="btn btn-sm ga-beenden" disabled={laeuft} onClick={() => void loesche()}>
            {laeuft ? "Wird gelöscht …" : "Ja, löschen"}
          </button>
          <button type="button" className="btn btn-sm btn-ghost" onClick={() => setFragt(false)}>
            Abbrechen
          </button>
        </span>
      ) : (
        <button type="button" className="btn btn-sm ga-bearbeiten" onClick={() => setFragt(true)}>
          Löschen
        </button>
      )}
    </li>
  );
}

// ------------------------------------------------------ Gremium suchen

/**
 * „Gremium hinzufügen": Suche über `/api/gremien-suche`, Ergebnis als Liste in
 * der Tafel (kein Dialog). Ein Klick auf einen Treffer legt NICHT sofort an,
 * sondern öffnet die Einstellungen als Entwurf; erst „Abonnieren" legt das Abo
 * mit den gewählten Werten an (2026-10-07). Auf der Gremiumseite
 * bleibt der Ein-Klick-Weg.
 */
function GremiumSuche({
  eigeneEmail,
  laufend,
  onAbbrechen,
  onAbonniert,
}: {
  eigeneEmail: string;
  laufend: Abo[];
  onAbbrechen: () => void;
  onAbonniert: (name: string, satz: string) => void;
}) {
  const abos = useAbos();
  const [q, setQ] = useState("");
  const [treffer, setTreffer] = useState<GremiumTreffer[] | null>(null);
  const [auswahl, setAuswahl] = useState<GremiumTreffer | null>(null);
  const [fehler, setFehler] = useState<string | null>(null);
  const feld = useRef<HTMLInputElement>(null);
  useEffect(() => feld.current?.focus(), []);

  useEffect(() => {
    const anfrage = q.trim();
    if (anfrage.length < 2) {
      setTreffer(null);
      return;
    }
    let abgebrochen = false;
    const t = window.setTimeout(() => {
      fetch(`/api/gremien-suche?q=${encodeURIComponent(anfrage)}`)
        .then((res) =>
          res.ok ? res.json() : Promise.reject(new Error(`GET /api/gremien-suche ${res.status}`)),
        )
        .then((body: { treffer?: GremiumTreffer[] }) => {
          if (abgebrochen) return;
          setTreffer(Array.isArray(body?.treffer) ? body.treffer : []);
          setFehler(null);
        })
        .catch((err) => {
          if (abgebrochen) return;
          setFehler("Die Suche ist gerade nicht erreichbar. Bitte gleich noch einmal versuchen.");
          if (!isTransientNetworkError(err)) reportError(err, { action: "gremien-suche" });
        });
    }, 250);
    return () => {
      abgebrochen = true;
      window.clearTimeout(t);
    };
  }, [q]);

  if (auswahl) {
    return (
      <GremiumEntwurf
        treffer={auswahl}
        eigeneEmail={eigeneEmail}
        laufend={laufend}
        onZurueck={() => setAuswahl(null)}
        onAbbrechen={onAbbrechen}
        onAbonniert={onAbonniert}
      />
    );
  }

  return (
    <div className="ga-suche">
      <label className="visually-hidden" htmlFor="ga-suche-feld">
        Gremium suchen
      </label>
      <input
        id="ga-suche-feld"
        ref={feld}
        className="ga-suche-feld"
        type="search"
        value={q}
        placeholder="Gremium oder Kommune, zum Beispiel: Bauausschuss Melle"
        onChange={(e) => setQ(e.target.value)}
      />
      {fehler && (
        <p className="abo-fehler ga-suche-hinweis" role="alert">
          {fehler}
        </p>
      )}
      {treffer && treffer.length === 0 && <p className="ga-suche-hinweis">Kein Gremium gefunden.</p>}
      {treffer && treffer.length > 0 && (
        <ul className="ga-suche-liste">
          {treffer.map((t) => {
            const schon = !!abos?.aboFuerGremium(t.id);
            return (
              <li key={t.id}>
                <button
                  type="button"
                  className="ga-suche-treffer"
                  disabled={schon}
                  onClick={() => {
                    addBreadcrumb("action", "gremien-abo-entwurf", { gremium: t.id });
                    setAuswahl(t);
                  }}
                >
                  <span>{t.name}</span>
                  <small>
                    {[t.kommune || t.stadt, t.art].filter(Boolean).join(" · ")}
                    {schon ? " · schon abonniert" : ""}
                  </small>
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {treffer && treffer.length >= 20 && (
        <p className="ga-suche-hinweis">Die ersten 20 Treffer. Ein weiteres Wort grenzt ein.</p>
      )}
    </div>
  );
}

/** Der Entwurf als Abo-Objekt, damit derselbe Einstellungs-Baustein ihn zeigt. */
function entwurfAlsAbo(d: GremienAboDaten, eigeneEmail: string): Abo {
  return normalisiereAbo({
    id: "entwurf",
    typ: "gremium",
    titel: d.gremium.name,
    email: eigeneEmail,
    aktiv: true,
    gremium: d.gremium,
    sitzung: null,
    takt: d.takt,
    ausloeser: d.ausloeser,
    empfaenger: d.empfaenger,
  });
}

/**
 * Ein gewähltes Gremium, noch nicht abonniert: dieselben Einstellungen wie beim
 * Bearbeiten, gespeichert wird erst mit „Abonnieren".
 */
function GremiumEntwurf({
  treffer,
  eigeneEmail,
  laufend,
  onZurueck,
  onAbbrechen,
  onAbonniert,
}: {
  treffer: GremiumTreffer;
  eigeneEmail: string;
  laufend: Abo[];
  onZurueck: () => void;
  onAbbrechen: () => void;
  onAbonniert: (name: string, satz: string) => void;
}) {
  const abos = useAbos();
  const [d, setD] = useState(() =>
    entwurfDaten("gremium", {
      slug: treffer.slug,
      stadt: treffer.stadt,
      id: treffer.id,
      name: treffer.name,
      kommune: treffer.kommune,
    }),
  );
  const [laeuft, setLaeuft] = useState(false);
  const [fehler, setFehler] = useState<string | null>(null);
  const abo = useMemo(() => entwurfAlsAbo(d, eigeneEmail), [d, eigeneEmail]);
  const zusatz = aktiveZusatzAdressen(d.empfaenger);

  async function abonnieren() {
    if (!abos) return;
    setLaeuft(true);
    setFehler(null);
    const r = await abos.legeGremienAboAn(
      baueGremienAboNutzlast({ typ: "gremium", gremium: d.gremium, einstellungen: d }),
    );
    setLaeuft(false);
    if (!r.ok) {
      setFehler(r.fehler);
      return;
    }
    meldeGremienAbo(true, "gremium", d.gremium.slug, "abos");
    const g = r.abo.gremien ?? d;
    onAbonniert(d.gremium.name, panelSatz("gremium", g.takt, aktiveZusatzAdressen(g.empfaenger), g.ausloeser));
  }

  return (
    <div className="ga-entwurf">
      <div className="ga-zeile is-offen">
        <span className="ga-art">
          <Landmark className="ic" aria-hidden="true" />
        </span>
        <div className="ga-zeile-b">
          <ZeilenTitel abo={abo} />
          <p className={`ga-zeile-was ${PRIVAT}`}>{panelSatz("gremium", d.takt, zusatz, d.ausloeser)}</p>
        </div>
        <button type="button" className="btn btn-sm ga-bearbeiten" onClick={onZurueck}>
          Anderes Gremium
        </button>
        <div className="ga-zeile-einst">
          <GremienAboEinstellungen
            abo={abo}
            entwurf
            eigeneEmail={eigeneEmail}
            andereMitTakt={(t) => andereMitTakt(laufend, t, "entwurf")}
            vorschlaege={vorschlagsAdressen(laufend, d.empfaenger.map((e) => e.email))}
            aendere={async (aenderung) => {
              const neu = entwurfAendern(d, aenderung);
              setD(neu);
              return { ok: true, abo: entwurfAlsAbo(neu, eigeneEmail) };
            }}
          />
          {fehler && (
            <p className="abo-fehler" role="alert">
              {fehler}
            </p>
          )}
          <div className="ga-panel-fuss">
            <button type="button" className="btn btn-sm btn-ghost" onClick={onAbbrechen}>
              Abbrechen
            </button>
            <span className="ga-rechts">
              <button
                type="button"
                className="btn btn-sm btn-primary"
                disabled={laeuft}
                onClick={() => void abonnieren()}
              >
                {laeuft ? "Wird abonniert …" : "Abonnieren"}
              </button>
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
