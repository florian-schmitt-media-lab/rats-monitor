import { describe, it, expect } from "vitest";
import {
  merkeTopNav,
  mitSitzungsKontext,
  pfeilRichtung,
  topNavTexte,
  topNavFuerVorlage,
  topNavKontext,
} from "./top-navigation";
import type { SitzungsTop } from "./sitzungen";

const top = (over: Partial<SitzungsTop> = {}): SitzungsTop => ({
  nummer: null,
  betreff: null,
  oeffentlich: true,
  reihenfolge: 0,
  vorlage_source_id: null,
  vorlagennummer: null,
  vorlage_id: null,
  beschlussart: null,
  bemerkung: null,
  ...over,
});

/** Ein Tab-lokaler Speicher wie `sessionStorage`, nur als Map. */
function speicher() {
  const m = new Map<string, string>();
  return {
    getItem: (k: string) => m.get(k) ?? null,
    setItem: (k: string, v: string) => void m.set(k, v),
    groesse: () => m.size,
  };
}

const RAT = { id: "musterstadt:9100370", gremium: "Rat der Stadt", sitzungsdatum: "2026-10-06" };

const TAGESORDNUNG: SitzungsTop[] = [
  top({ nummer: "Ö 1", betreff: "Eröffnung", reihenfolge: 0 }),
  top({ nummer: "Ö 2", betreff: "Radweg Lindenallee", reihenfolge: 1, vorlage_id: "musterstadt:9100518" }),
  top({ nummer: "Ö 3", betreff: "Anfragen", reihenfolge: 2 }),
  top({ nummer: "Ö 4", betreff: "Kita Sonnenblume", reihenfolge: 3, vorlage_id: "musterstadt:9100555" }),
  top({ nummer: "Ö 5", betreff: "Hallenbad", reihenfolge: 4, vorlage_id: "musterstadt:9100592" }),
];

function gemerkt(tops = TAGESORDNUNG, sitzung: Parameters<typeof topNavKontext>[0] = RAT) {
  const s = speicher();
  const k = topNavKontext(sitzung, tops);
  if (k) merkeTopNav(s, k);
  return s;
}

describe("Sitzung merkt sich ihre Vorlagen-TOPs, die Vorlage findet sich darin", () => {
  it("zählt nur Vorlagen-TOPs und kennt die Nachbarn", () => {
    const s = gemerkt();
    const pos = topNavFuerVorlage(s, "?aus=musterstadt%3A9100370", "musterstadt:9100555");
    expect(pos).not.toBeNull();
    expect(pos!.nummer).toBe(2);
    expect(pos!.gesamt).toBe(3);
    expect(pos!.aktuell.nummer).toBe("Ö 4");
    expect(pos!.voriger?.betreff).toBe("Radweg Lindenallee");
    expect(pos!.voriger?.href).toBe("/vorlage/musterstadt/9100518?aus=musterstadt%3A9100370");
    expect(pos!.naechster?.href).toBe("/vorlage/musterstadt/9100592?aus=musterstadt%3A9100370");
    expect(pos!.sitzungHref).toBe("/sitzung/musterstadt/9100370");
  });
});

describe("ohne sicheren Kontext keine Leiste (lieber schweigen als raten)", () => {
  it("Direktaufruf ohne ?aus", () => {
    expect(topNavFuerVorlage(gemerkt(), "", "musterstadt:9100555")).toBeNull();
  });

  it("?aus zeigt auf eine Sitzung, die dieser Tab nie geöffnet hat", () => {
    expect(topNavFuerVorlage(gemerkt(), "?aus=musterstadt%3A1", "musterstadt:9100555")).toBeNull();
  });

  it("die Vorlage steht nicht auf der gemerkten Tagesordnung", () => {
    expect(
      topNavFuerVorlage(gemerkt(), "?aus=musterstadt%3A9100370", "musterstadt:999"),
    ).toBeNull();
  });

  it("ein Eintrag in fremder oder alter Form wird ignoriert, nicht gedeutet", () => {
    const s = speicher();
    s.setItem("ratsmonitor:top-nav:musterstadt:9100370", JSON.stringify({ v: 0, tops: [] }));
    expect(
      topNavFuerVorlage(s, "?aus=musterstadt%3A9100370", "musterstadt:9100555"),
    ).toBeNull();
  });

  it("eine Sitzung ohne Vorlagen-TOP legt nichts ab", () => {
    const s = gemerkt([top({ nummer: "Ö 1", betreff: "Eröffnung" })]);
    expect(s.groesse()).toBe(0);
  });
});

describe("Ränder und mehrere Sitzungen", () => {
  it("der erste TOP hat keinen vorigen, der letzte keinen nächsten", () => {
    const s = gemerkt();
    const erster = topNavFuerVorlage(s, "?aus=musterstadt%3A9100370", "musterstadt:9100518");
    const letzter = topNavFuerVorlage(s, "?aus=musterstadt%3A9100370", "musterstadt:9100592");
    expect(erster!.voriger).toBeNull();
    expect(erster!.naechster?.nummer).toBe("Ö 4");
    expect(letzter!.naechster).toBeNull();
    expect(letzter!.nummer).toBe(3);
  });

  it("dieselbe Vorlage in zwei Sitzungen: ?aus entscheidet, welche Nachbarn gelten", () => {
    const s = speicher();
    merkeTopNav(s, topNavKontext(RAT, TAGESORDNUNG)!);
    const ausschuss = { id: "musterstadt:9100259", gremium: "Ausschuss für Stadtentwicklung", sitzungsdatum: "2026-09-15" };
    merkeTopNav(
      s,
      topNavKontext(ausschuss, [
        top({ nummer: "Ö 7", betreff: "Kita Sonnenblume", vorlage_id: "musterstadt:9100555" }),
        top({ nummer: "Ö 8", betreff: "Bebauungsplan 20", reihenfolge: 1, vorlage_id: "musterstadt:9100481" }),
      ])!,
    );
    const imRat = topNavFuerVorlage(s, "?aus=musterstadt%3A9100370", "musterstadt:9100555");
    const imAusschuss = topNavFuerVorlage(s, "?aus=musterstadt%3A9100259", "musterstadt:9100555");
    expect(imRat!.gesamt).toBe(3);
    expect(imAusschuss!.gesamt).toBe(2);
    expect(imAusschuss!.voriger).toBeNull();
    expect(imAusschuss!.naechster?.href).toBe("/vorlage/musterstadt/9100481?aus=musterstadt%3A9100259");
    expect(imAusschuss!.gremium).toBe("Ausschuss für Stadtentwicklung");
  });

  it("steht eine Vorlage zweimal auf der Tagesordnung, zählt sie einmal (erster TOP)", () => {
    const s = gemerkt([
      ...TAGESORDNUNG,
      top({ nummer: "Ö 9", betreff: "Radweg Lindenallee (Wiedervorlage)", reihenfolge: 9, vorlage_id: "musterstadt:9100518" }),
    ]);
    const pos = topNavFuerVorlage(s, "?aus=musterstadt%3A9100370", "musterstadt:9100592");
    expect(pos!.gesamt).toBe(3);
    expect(pos!.naechster).toBeNull();
  });
});

describe("Pfeiltasten blättern nur, wenn niemand tippt", () => {
  const taste = (key: string, mehr: Partial<Parameters<typeof pfeilRichtung>[0]> = {}) => ({
    key,
    altKey: false,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    defaultPrevented: false,
    zielTippt: false,
    dialogOffen: false,
    ...mehr,
  });

  it("links = voriger, rechts = nächster", () => {
    expect(pfeilRichtung(taste("ArrowLeft"))).toBe("voriger");
    expect(pfeilRichtung(taste("ArrowRight"))).toBe("naechster");
    expect(pfeilRichtung(taste("ArrowDown"))).toBeNull();
    expect(pfeilRichtung(taste("j"))).toBeNull();
  });

  it("nicht im Eingabefeld, nicht mit Modifier, nicht bei offenem Dialog", () => {
    expect(pfeilRichtung(taste("ArrowRight", { zielTippt: true }))).toBeNull();
    // Alt+Pfeil ist „Zurück/Vor" des Browsers, Shift+Pfeil erweitert eine Auswahl.
    expect(pfeilRichtung(taste("ArrowLeft", { altKey: true }))).toBeNull();
    expect(pfeilRichtung(taste("ArrowLeft", { shiftKey: true }))).toBeNull();
    expect(pfeilRichtung(taste("ArrowLeft", { metaKey: true }))).toBeNull();
    expect(pfeilRichtung(taste("ArrowLeft", { ctrlKey: true }))).toBeNull();
    expect(pfeilRichtung(taste("ArrowLeft", { dialogOffen: true }))).toBeNull();
    expect(pfeilRichtung(taste("ArrowLeft", { defaultPrevented: true }))).toBeNull();
  });
});

describe("Texte der Leiste", () => {
  const pos = () =>
    topNavFuerVorlage(gemerkt(), "?aus=musterstadt%3A9100370", "musterstadt:9100555")!;

  it("nennt TOP-Nummer, Stelle unter den Vorlagen und die Sitzung", () => {
    const t = topNavTexte(pos());
    // „2 von 3" zählt die Vorlagen, nicht die TOPs: sonst läse sich „TOP 2 von
    // 3" wie die Nummer auf der Tagesordnung (dort ist es Ö 4).
    expect(t.position).toBe("TOP Ö 4 · Vorlage 2 von 3");
    expect(t.sitzung).toBe("Rat der Stadt, 06.10.2026");
    expect(t.voriger).toBe("TOP Ö 2: Radweg Lindenallee");
    expect(t.naechster).toBe("TOP Ö 5: Hallenbad");
  });

  it("was die Quelle nicht hergibt, fehlt, statt geraten zu werden", () => {
    const s = gemerkt(
      [
        top({ vorlage_id: "musterstadt:1", betreff: null }),
        top({ vorlage_id: "musterstadt:2", reihenfolge: 1, nummer: "3", betreff: "Haushalt" }),
      ],
      { id: "musterstadt:5", gremium: null, sitzungsdatum: null },
    );
    const t = topNavTexte(topNavFuerVorlage(s, "?aus=musterstadt%3A5", "musterstadt:2")!);
    expect(t.position).toBe("TOP 3 · Vorlage 2 von 2");
    expect(t.sitzung).toBe("Sitzung");
    expect(t.voriger).toBe("Vorlage ohne Betreff");
    const erster = topNavTexte(topNavFuerVorlage(s, "?aus=musterstadt%3A5", "musterstadt:1")!);
    expect(erster.position).toBe("Vorlage 1 von 2");
    expect(erster.voriger).toBeNull();
  });
});
