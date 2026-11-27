// Die beiden Abläufe rund um eine Zugangsanfrage, mit injizierten Speichern
// und Versand (Glue: lib/zugang-store.ts, die Routen):
// - vermerkeAblehnung: Login abgewiesen → Anfrage vermerken, den Betreiber mailen;
// - freischalten: Knopf auf der Bestätigungsseite → Freigabe schreiben,
//   Wartende benachrichtigen.

import {
  domainVon,
  reserviereVersand,
  schliesseVersandAb,
  vermerkeVersuch,
  wartende,
  type Anfragen,
  type FreigabeArt,
  type Versuch,
  type Wartend,
} from "./zugang-anfrage";
import { fuegeHinzu, type Freigaben } from "./zugang-freigaben";
import { anmeldeUrl, freischaltUrl, renderAnfrageMail, renderFreigabeMail, type Mail } from "./zugang-mail";
import { anfrageSchluessel, signiereZugangToken, type ZugangZiel } from "./zugang-token";

export type AblaufDeps = {
  secret: string;
  jetzt: () => Date;
  basis?: string;
  /** Empfänger der Anfrage-Mail: nur der Betreiber (ERROR_REPORT_TO), nie FEEDBACK_TO. */
  betreiber: string[];
  ladeAnfragen(): Promise<Anfragen>;
  aendereAnfragen(f: (a: Anfragen) => Anfragen | null): Promise<Anfragen>;
  aendereFreigaben(f: (f: Freigaben) => Freigaben | null): Promise<Freigaben>;
  /** Wirft, wenn die Mail nicht raus ist. */
  sende(m: Mail & { to: string }): Promise<void>;
  melden(err: unknown, step: string): void | Promise<void>;
};

/** Vermerkt einen abgewiesenen Login und mailt den Betreiber, wenn fällig. Gibt den Grund zurück (für das Journal). */
export async function vermerkeAblehnung(
  wer: { email: string; name: string },
  deps: AblaufDeps,
): Promise<Versuch["grund"] | "voll" | "fehler"> {
  const jetzt = deps.jetzt();
  let versuch: Versuch | null = null;
  const stand = await deps.aendereAnfragen((s) => {
    versuch = vermerkeVersuch(s, { email: wer.email, name: wer.name, jetzt: jetzt.toISOString() });
    return versuch?.stand ?? null;
  });
  const v = versuch as Versuch | null;
  if (!v) return "voll";
  if (!v.mailen) return v.grund;

  const email = wer.email.trim().toLowerCase();
  const anfrage = stand.adressen[email];
  try {
    const mail = renderAnfrageMail({
      email,
      name: anfrage.name,
      domain: anfrage.domain,
      freemail: anfrage.freemail,
      wartend: wartende(stand, { art: "domain", wert: anfrage.domain }, jetzt.getTime()).length,
      zeit: jetzt,
      linkDomain: anfrage.freemail
        ? null
        : freischaltUrl(signiereZugangToken({ art: "domain", wert: anfrage.domain }, deps.secret, jetzt.getTime()), deps.basis),
      linkAdresse: freischaltUrl(
        signiereZugangToken({ art: "adresse", wert: anfrageSchluessel(email, deps.secret) }, deps.secret, jetzt.getTime()),
        deps.basis,
      ),
    });
    for (const to of deps.betreiber) await deps.sende({ ...mail, to });
    return v.grund;
  } catch (err) {
    await deps.melden(err, "anfrage-mail");
    // Die Meldung gilt als nicht erfolgt: der nächste Versuch der Person mailt erneut.
    await deps.aendereAnfragen((s) => {
      const a = s.adressen[email];
      if (!a?.gemeldet_am) return null;
      const { gemeldet_am: _weg, ...rest } = a;
      return { ...s, adressen: { ...s.adressen, [email]: rest } };
    });
    return "fehler";
  }
}

/** Was ein Token meint, aufgelöst gegen die Anfragen: die Domain bzw. die Adresse im Klartext. */
export function loeseZiel(
  ziel: ZugangZiel,
  anfragen: Anfragen,
  secret: string,
): { art: FreigabeArt; wert: string; domain: string } | null {
  if (ziel.art === "domain") return { art: "domain", wert: ziel.wert, domain: ziel.wert };
  const email = Object.keys(anfragen.adressen).find((e) => anfrageSchluessel(e, secret) === ziel.wert);
  return email ? { art: "adresse", wert: email, domain: domainVon(email) } : null;
}

export type FreischaltErgebnis =
  | { status: "unbekannt" }
  | {
      status: "erledigt" | "schon";
      art: FreigabeArt;
      wert: string;
      wartend: number;
      benachrichtigt: number;
    };

/**
 * Schaltet frei und benachrichtigt, wer noch keine Freischalt-Mail hat. Ein
 * zweiter Klick ändert an der Freigabe nichts, holt aber gescheiterte
 * Benachrichtigungen nach; doppelt gemailt wird niemand.
 */
export async function freischalten(ziel: ZugangZiel, durch: string, deps: AblaufDeps): Promise<FreischaltErgebnis> {
  const aufgeloest = loeseZiel(ziel, await deps.ladeAnfragen(), deps.secret);
  if (!aufgeloest) return { status: "unbekannt" };
  const { art, wert } = aufgeloest;
  const jetzt = deps.jetzt().toISOString();

  let neu = false;
  await deps.aendereFreigaben((f) => {
    const r = fuegeHinzu(f, { art, wert, durch, jetzt });
    neu = r.neu;
    return r.neu ? r.freigaben : null;
  });

  // Erst sperren, dann senden, dann abschließen. Bricht der Lauf ab, verfällt
  // die Sperre (VERSAND_SPERRE_MS), und ein späterer Klick holt die Mail nach;
  // ein zweiter Klick währenddessen mailt niemanden doppelt.
  const jetztMs = Date.parse(jetzt);
  let offen: Wartend[] = [];
  await deps.aendereAnfragen((s) => {
    offen = wartende(s, { art, wert }, jetztMs);
    return offen.length ? reserviereVersand(s, offen.map((w) => w.email), jetzt) : null;
  });
  const erreicht: string[] = [];
  for (const w of offen) {
    try {
      await deps.sende({
        ...renderFreigabeMail({ email: w.email, art, domain: w.domain, anmeldeUrl: anmeldeUrl(deps.basis) }),
        to: w.email,
      });
      erreicht.push(w.email);
    } catch (err) {
      await deps.melden(err, "freigabe-mail");
    }
  }
  if (offen.length) {
    try {
      await deps.aendereAnfragen((s) => schliesseVersandAb(s, jetzt, erreicht, deps.jetzt().toISOString()));
    } catch (err) {
      // Die Sperre verfällt dann von selbst; Erreichte könnten später eine zweite Mail bekommen.
      await deps.melden(err, "freigabe-abschliessen");
    }
  }

  return {
    status: neu ? "erledigt" : "schon",
    art,
    wert,
    wartend: offen.length,
    benachrichtigt: erreicht.length,
  };
}
