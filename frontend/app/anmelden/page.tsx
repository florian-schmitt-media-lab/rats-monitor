// analytics: nur Text und Außenlinks; vor der Anmeldung startet PostHog nicht (darfStarten braucht ein Pseudonym), die Ablehnung zählt der Login-Callback (login_abgelehnt)
import type { Metadata } from "next";
import { cookies } from "next/headers";
import { Landmark } from "lucide-react";
import { ABGELEHNT_COOKIE, parseAbgelehntCookie } from "@/lib/zugang-anfrage";
import { sicheresZiel } from "@/lib/login-ziel";
import { kommunenZahl } from "@/lib/kommunen-zahl-server";

export const metadata: Metadata = {
  title: "Anmelden · Ratsmonitor",
  robots: { index: false, follow: false },
};

/**
 * Die Anmeldeseite. Der einzige Ort der App, den man ohne Konto sieht.
 *
 * Sie liefert bewusst KEINEN Inhalt aus dem Bestand aus: der Hintergrund ist
 * ein statischer, abgedunkelter Screenshot der Heute-Ansicht. Er zeigt, was
 * einen erwartet, ohne vor der Anmeldung eine Zeile aus den Dokumenten
 * preiszugeben. Einzige Ausnahme ist die Kommunen-ZAHL in der Überschrift —
 * ein Aggregat, das ohnehin im Werbetext steht und das nun aus den Daten
 * kommt, statt als Konstante zu veralten (s. lib/kommunen-zahl-server.ts).
 *
 * Zwei Zustände über Query-Parameter, beide ruhig formuliert: `?abgelehnt=1`
 * (Adresse ausserhalb der Zugangs-Liste, das häufigste Missverständnis) und
 * `?fehler=1` (der Google-Rückweg ist schiefgegangen). Keine Fehlerseite, kein
 * Stacktrace — wer hier landet, hat nichts falsch gemacht.
 */
export default async function Page({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const einzeln = (k: string) => {
    const v = params[k];
    return Array.isArray(v) ? v[0] : v;
  };
  const ziel = sicheresZiel(einzeln("next") ?? null);
  const abgelehnt = einzeln("abgelehnt") === "1";
  const fehler = einzeln("fehler") === "1";
  // Welche Domain abgewiesen wurde, gibt der Callback per Cookie mit (nie die
  // Adresse in der URL). Fehlt es, steht der allgemeine Text da.
  const abgewiesen = abgelehnt
    ? parseAbgelehntCookie((await cookies()).get(ABGELEHNT_COOKIE)?.value)
    : null;

  const startHref = `/api/auth/google/start?next=${encodeURIComponent(ziel)}`;
  // Wohin sich jemand wendet, der trotz Redaktionsadresse nicht hereinkommt.
  // Ohne Env steht der Satz ohne Adresse da.
  const kontakt = process.env.ZUGANG_KONTAKT_EMAIL?.trim() || null;

  // Die einzige Zahl der Seite kommt aus den Daten, nicht aus dem Quelltext:
  // Hier stand „28", der Portal-Stand von einst — und damit eine andere Zahl
  // als im Explorer. Sie kostet nichts Nennenswertes (gecachte Ableitung, s.
  // lib/kommunen-zahl-server.ts) und wächst mit dem Bestand mit. Lässt sie sich
  // nicht ermitteln, steht der Satz ohne Zahl da; eine geratene wäre schlimmer
  // als keine.
  const kommunen = await kommunenZahl();

  return (
    <div className="anmelden">
      <div className="anmelden-bg" aria-hidden="true" />
      <div className="anmelden-schleier" aria-hidden="true" />

      <main className="anmelden-karte">
        <div className="anmelden-marke">
          <Landmark className="brand-mark" aria-hidden="true" />
          <span className="anmelden-titel">Ratsmonitor</span>
        </div>

        {abgewiesen && !abgewiesen.freemail ? (
          <>
            <h1>{abgewiesen.domain} ist noch nicht freigeschaltet</h1>
            <p>
              Du hast dich mit einer Adresse auf <strong>{abgewiesen.domain}</strong>{" "}
              angemeldet. Wer den Ratsmonitor bei euch betreut, ist informiert.
              Sobald die Domain freigeschaltet ist, bekommst du eine E-Mail.
            </p>
          </>
        ) : abgewiesen ? (
          <>
            <h1>Dieser Zugang ist für Redaktionsadressen</h1>
            <p>
              Du hast dich mit einer privaten Adresse bei{" "}
              <strong>{abgewiesen.domain}</strong> angemeldet. Melde dich mit
              der Adresse deiner Redaktion an.
            </p>
            <p>
              Wer den Ratsmonitor bei euch betreut, ist informiert. Wird deine
              Adresse freigeschaltet, bekommst du eine E-Mail.
            </p>
          </>
        ) : abgelehnt ? (
          <>
            <h1>Dieser Zugang ist für die Redaktion</h1>
            <p>
              Die Adresse, mit der du dich angemeldet hast, ist nicht
              freigeschaltet. Der Ratsmonitor steht der Lokalpolitik-Redaktion
              offen, deshalb braucht es eine Adresse eurer Organisation.
            </p>
            {kontakt ? (
              <p>
                Du gehörst zur Redaktion und kommst trotzdem nicht herein? Schreib
                kurz an <a href={`mailto:${kontakt}`}>{kontakt}</a>, dann wird die
                Adresse freigeschaltet.
              </p>
            ) : (
              <p>
                Du gehörst zur Redaktion und kommst trotzdem nicht herein? Sag
                kurz Bescheid bei der Person, die den Ratsmonitor bei euch betreut.
              </p>
            )}
          </>
        ) : (
          <>
            {/* Die Länder stehen in der ÜBERSCHRIFT, nicht im Fließtext
                darunter: „der Region" beantwortete die erste Frage nicht, die
                jemand vor der Anmeldung hat („welche Region?"). Die Zahl bleibt
                bewusst UNGETEILT: die schleswig-holsteinischen sind überwiegend
                kleine Mitgliedsgemeinden der Ämter, nach Ländern getrennt läse
                sich das wie ein Schwerpunkt, den es nicht gibt. */}
            <h1>
              {kommunen === null
                ? "Kommunalpolitik aus Niedersachsen und Schleswig-Holstein, an einer Stelle"
                : `${kommunen} Kommunen in Niedersachsen und Schleswig-Holstein, an einer Stelle`}
            </h1>
            <p>
              Der Ratsmonitor sammelt Vorlagen, Protokolle und Tagesordnungen aus
              ihren Ratsinformationssystemen und macht sie
              durchsuchbar. Er ist für die Lokalpolitik-Redaktion gebaut.
            </p>
            {fehler && (
              <p className="anmelden-hinweis">
                Die Anmeldung hat gerade nicht geklappt. Versuch es bitte noch
                einmal.
              </p>
            )}
          </>
        )}

        <a className="anmelden-knopf" href={startHref}>
          Mit Google anmelden
        </a>

        <p className="anmelden-fuss">programmiert von Florian Schmitt</p>
      </main>
    </div>
  );
}
