// Mess-API der Ladezeiten (`ladezeit.ts`), getestet über die Seams wie der
// Journal-Tracker. Geprüft wird, was bei PostHog ankommt.
import { describe, it, expect, beforeEach } from "vitest";
import {
  beendeMessung, meldeGestoppt, meldeLadezeit, meldePfadwechsel, seitDokumentStart, starteMessung, stoppuhr, trennePosthog, verbindePosthog, verwirfMessung,
  __ladezeitTestApi as api,
} from "./ladezeit";

type Gesendet = { name: string; props: Record<string, unknown>; ts?: Date };
let gesendet: Gesendet[];
let jetzt: number;

const posthog = {
  capture: (name: string, props: Record<string, unknown>, o?: { timestamp?: Date }) => {
    gesendet.push({ name, props, ts: o?.timestamp });
  },
  register: () => {},
};

function neu(overrides: Parameters<typeof api.reset>[0] = {}) {
  gesendet = [];
  jetzt = 1_000;
  api.reset({
    now: () => jetzt,
    epoch: () => Date.parse("2026-09-24T10:00:00Z") + jetzt,
    sichtbar: () => true,
    sendenErlaubt: () => true,
    pfad: () => "/vorlage/melle/1",
    origin: () => "https://ratsmonitor.example",
    deploy: () => "3fb973e",
    netz: () => "4g",
    ...overrides,
  });
}

beforeEach(() => neu());

describe("Versand an PostHog", () => {
  it("gibt jedem PostHog-Ereignis den Deploy mit, auch den Web Vitals", () => {
    // Ohne ihn geht Vorher/Nachher bei `$web_vitals` nur nach Datum.
    const registriert: Record<string, unknown>[] = [];
    verbindePosthog({ ...posthog, register: (p) => { registriert.push(p); } });
    expect(Object.assign({}, ...registriert)).toMatchObject({ deploy: "3fb973e" });
  });

  it("registriert keinen leeren Deploy, wenn der Commit fehlt (lokal)", () => {
    neu({ deploy: () => undefined });
    const registriert: Record<string, unknown>[] = [];
    verbindePosthog({ ...posthog, register: (p) => { registriert.push(p); } });
    expect(registriert.some((p) => "deploy" in p)).toBe(false);
  });

  it("überschreibt die Adresse ohne Query: der Suchbegriff geht nie mit", () => {
    // posthog-js hängt sonst `$current_url` samt `?q=<Begriff>` an jedes Ereignis.
    verbindePosthog(posthog);
    meldeLadezeit("suche", 300, { lage: "warm" });
    expect(String(gesendet[0].props.$current_url)).not.toContain("?");
  });

  it("schickt ein Ereignis ladezeit mit art, Dauer und den gemeinsamen Angaben", () => {
    verbindePosthog(posthog);
    meldeLadezeit("anlagen", 812.4, { ergebnis: "ok" });
    expect(gesendet).toEqual([{
      name: "ladezeit",
      props: { art: "anlagen", dauer_ms: 812, ergebnis: "ok", route: "vorlage", deploy: "3fb973e", netz: "4g",
               $current_url: "https://ratsmonitor.example/vorlage/melle/1" },
      ts: expect.any(Date),
    }]);
  });

  it("lässt den Netztyp weg, wo der Browser ihn nicht kennt (Safari, Firefox)", () => {
    neu({ netz: () => undefined });
    verbindePosthog(posthog);
    meldeLadezeit("anlagen", 10);
    expect(gesendet[0].props).not.toHaveProperty("netz");
  });

  it("verwirft ungültige Dauern", () => {
    verbindePosthog(posthog);
    meldeLadezeit("anlagen", -3);
    meldeLadezeit("anlagen", 500_000);
    expect(gesendet).toEqual([]);
  });

  it("misst nichts in Preview und im Dev-Server", () => {
    neu({ sendenErlaubt: () => false });
    verbindePosthog(posthog);
    meldeLadezeit("anlagen", 10);
    expect(gesendet).toEqual([]);
  });
});

describe("Puffer bis PostHog läuft", () => {
  // PostHog startet erst nach /api/auth/me; der volle Seitenaufruf ist dann
  // längst gemessen.
  it("liefert frühe Messungen mit ihrem eigenen Zeitpunkt nach", () => {
    meldeLadezeit("dokument", 400);
    jetzt = 3_000;
    verbindePosthog(posthog);
    expect(gesendet).toHaveLength(1);
    expect(gesendet[0].ts?.toISOString()).toBe("2026-09-24T10:00:01.000Z");
  });

  it("hält höchstens 50 Messungen, die ältesten fliegen", () => {
    for (let i = 0; i < 60; i++) meldeLadezeit("suche", i);
    verbindePosthog(posthog);
    expect(gesendet).toHaveLength(50);
    expect(gesendet[0].props.dauer_ms).toBe(10);
  });

  it("puffert nach dem Abmelden wieder, statt an die alte Identität zu senden", () => {
    verbindePosthog(posthog);
    trennePosthog();
    meldeLadezeit("anlagen", 5);
    expect(gesendet).toEqual([]);
    expect(api.puffer()).toBe(1);
  });
});

describe("starteMessung / beendeMessung", () => {
  // Start und Ende liegen oft in verschiedenen Modulen (Aufklappen in der
  // Knopfleiste, erste Seite im PDF-Viewer); der Schlüssel verbindet sie.
  beforeEach(() => verbindePosthog(posthog));

  it("misst vom Start bis zum Ende und hängt die Angaben beider Enden an", () => {
    starteMessung("pdf_erste_seite", "/a.pdf", { weg: "inline" });
    jetzt = 1_750;
    expect(beendeMessung("pdf_erste_seite", "/a.pdf", { seiten: 12 })).toBe(true);
    expect(gesendet[0].props).toMatchObject({ art: "pdf_erste_seite", dauer_ms: 750, weg: "inline", seiten: 12 });
  });

  it("meldet ein Ende ohne Start nicht und sagt das dem Aufrufer", () => {
    expect(beendeMessung("pdf_erste_seite", "/a.pdf")).toBe(false);
    starteMessung("pdf_erste_seite", "/a.pdf");
    beendeMessung("pdf_erste_seite", "/a.pdf");
    expect(beendeMessung("pdf_erste_seite", "/a.pdf")).toBe(false);
    expect(gesendet).toHaveLength(1);
  });

  it("verwirft eine abgebrochene Messung (PDF vor der ersten Seite wieder zugeklappt)", () => {
    starteMessung("pdf_erste_seite", "/a.pdf");
    verwirfMessung("pdf_erste_seite", "/a.pdf");
    expect(beendeMessung("pdf_erste_seite", "/a.pdf")).toBe(false);
  });

  it("verwirft Messungen, die ein Tab im Hintergrund verbracht hat", () => {
    // Im Hintergrund drosselt der Browser Timer und Rendern: die Dauer sagte
    // nichts über die Ladezeit.
    starteMessung("anlagen", "v1");
    api.sichtbarkeit(false);
    api.sichtbarkeit(true);
    jetzt = 2_000;
    expect(beendeMessung("anlagen", "v1")).toBe(false);
    expect(gesendet).toEqual([]);
  });

  it("startet keine Messung in einem Tab, der gerade nicht sichtbar ist", () => {
    neu({ sichtbar: () => false });
    verbindePosthog(posthog);
    starteMessung("anlagen", "v1");
    expect(beendeMessung("anlagen", "v1")).toBe(false);
  });
});

describe("Seitenwechsel: Klick auf einen Link bis die neue Seite steht", () => {
  const ORIGIN = "https://ratsmonitor.example";
  const LINKS = { button: 0, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false };
  const link = (pfad: string) => ({ href: `${ORIGIN}${pfad}`, target: "", download: false });
  let registriert: Record<string, unknown>[];
  let adresse: string;

  beforeEach(() => {
    adresse = "/";
    neu({ origin: () => ORIGIN, pfad: () => adresse });
    registriert = [];
    verbindePosthog({ ...posthog, register: (p) => { registriert.push(p); } });
    meldePfadwechsel("/");
  });

  it("misst vom Klick in Heute bis zum Pfadwechsel und nennt Quelle und Ziel", () => {
    api.klick(LINKS, link("/vorlage/melle/1"));
    jetzt = 3_400;
    adresse = "/vorlage/melle/1";
    meldePfadwechsel("/vorlage/melle/1");
    expect(gesendet).toHaveLength(1);
    expect(gesendet[0].props).toMatchObject({
      art: "seitenwechsel", dauer_ms: 2_400, quelle: "heute", ziel: "vorlage", route: "vorlage",
    });
  });

  it("hängt den Server-Anteil an, wenn der RSC-Abruf im Resource-Timing steht", () => {
    neu({ origin: () => ORIGIN, ressourcen: () => [
      { name: `${ORIGIN}/vorlage/melle/1?_rsc=abc`, startTime: 1_020, duration: 1_900.2 },
    ] });
    verbindePosthog(posthog);
    meldePfadwechsel("/");
    api.klick(LINKS, link("/vorlage/melle/1"));
    jetzt = 3_000;
    meldePfadwechsel("/vorlage/melle/1");
    expect(gesendet[0].props.rsc_ms).toBe(1_900);
  });

  it("misst Zurück, Vor und Direktaufrufe nicht: da gab es keinen Klick", () => {
    meldePfadwechsel("/explorer");
    expect(gesendet).toEqual([]);
  });

  it("verwirft einen Klick, dessen Ziel nie erreicht wurde", () => {
    api.klick(LINKS, link("/vorlage/melle/1"));
    meldePfadwechsel("/person/2"); // z.B. Zurück-Taste während des Ladens
    expect(gesendet).toEqual([]);
  });

  it("der letzte Klick gewinnt", () => {
    api.klick(LINKS, link("/vorlage/melle/1"));
    jetzt = 1_500;
    api.klick(LINKS, link("/sitzung/melle/9"));
    jetzt = 2_000;
    meldePfadwechsel("/sitzung/melle/9");
    expect(gesendet[0].props).toMatchObject({ dauer_ms: 500, ziel: "sitzung" });
  });

  it("setzt die Seiten-Vorlage schon beim Start von PostHog", () => {
    // PostHog startet erst nach dem ersten Pfadwechsel; ohne das trügen die
    // Web Vitals der Einstiegsseite keine Vorlage.
    adresse = "/explorer";
    const frisch: Record<string, unknown>[] = [];
    verbindePosthog({ ...posthog, register: (p) => { frisch.push(p); } });
    expect(frisch[0]).toMatchObject({ route: "heute" }); // zuletzt gemeldeter Pfad "/"
  });

  it("gibt jedem PostHog-Ereignis die Seiten-Vorlage mit, auch den Web Vitals", () => {
    meldePfadwechsel("/person/7");
    expect(registriert.at(-1)).toEqual({ route: "person" });
  });
});

describe("Voller Seitenaufruf (dokument)", () => {
  const T0 = Date.parse("2026-09-24T10:00:00Z");
  const NAV = { responseStart: 380, domContentLoadedEventEnd: 610, loadEventEnd: 900,
                transferSize: 48_000, type: "navigate" };

  it("meldet TTFB, Etappen und ob die Seite frisch gerechnet wurde", () => {
    neu({ navigation: () => NAV, erzeugt: () => new Date(T0 + 100).toISOString(), zeitUrsprung: () => T0 });
    verbindePosthog(posthog);
    api.messeDokument();
    expect(gesendet[0].props).toMatchObject({
      art: "dokument", dauer_ms: 380, dom_bereit_ms: 610, cache: "frisch", sichtbar: true,
    });
  });

  it("zählt auch den im Hintergrund geöffneten Tab, markiert ihn aber", () => {
    // Mittelklick im Hintergrund ist Redaktionsalltag; TTFB hängt am Netz,
    // nicht am Rendern, bleibt also aussagekräftig.
    neu({ navigation: () => NAV, erzeugt: () => null, zeitUrsprung: () => T0, sichtbar: () => false });
    verbindePosthog(posthog);
    api.messeDokument();
    expect(gesendet[0].props).toMatchObject({ art: "dokument", sichtbar: false, cache: "unbekannt" });
  });

  it("ohne Navigation-Timing (alter Browser) meldet es nichts", () => {
    neu({ navigation: () => null });
    verbindePosthog(posthog);
    api.messeDokument();
    expect(gesendet).toEqual([]);
  });
});

describe("seitDokumentStart: Zeit seit Navigationsbeginn, nur auf der ersten Seite", () => {
  // Die PDF-Seite /pdf öffnet den Viewer direkt: der Start ist dann der
  // Seitenaufruf selbst.
  it("liefert die Zeit, solange kein Seitenwechsel war", () => {
    meldePfadwechsel("/pdf");
    jetzt = 2_345;
    expect(seitDokumentStart()).toBe(2_345);
  });
  it("liefert null, sobald der Tab einmal im Hintergrund war", () => {
    // PDF per Cmd-Klick im Hintergrund-Tab: gerendert wird erst beim Hinsehen.
    meldePfadwechsel("/pdf");
    api.sichtbarkeit(false);
    api.sichtbarkeit(true);
    expect(seitDokumentStart()).toBeNull();
  });
  it("liefert null nach einem Seitenwechsel im Router", () => {
    meldePfadwechsel("/");
    meldePfadwechsel("/pdf");
    expect(seitDokumentStart()).toBeNull();
  });
});

describe("Telemetrie stört die App nie", () => {
  it("wirft nicht, wenn eine Messquelle wirft", () => {
    neu({ pfad: () => { throw new Error("kaputt"); } });
    verbindePosthog(posthog);
    expect(() => meldeLadezeit("anlagen", 5)).not.toThrow();
    expect(() => meldePfadwechsel("/x")).not.toThrow();
  });
});

describe("Stoppuhr: Messungen mit Start und Ende an derselben Stelle", () => {
  // Suche, Anlagen, Explorer-Liste und Gebiet-Fenster messen selbst. Auch sie
  // dürfen keine Zeit im Hintergrund-Tab melden.
  beforeEach(() => verbindePosthog(posthog));

  it("meldet die Dauer seit dem Start", () => {
    const uhr = stoppuhr();
    jetzt = 1_420;
    meldeGestoppt("anlagen", uhr, { ergebnis: "ok" });
    expect(gesendet[0].props).toMatchObject({ art: "anlagen", dauer_ms: 420, ergebnis: "ok" });
  });

  it("verwirft die Messung, wenn der Tab zwischendurch im Hintergrund war", () => {
    const uhr = stoppuhr();
    api.sichtbarkeit(false);
    api.sichtbarkeit(true);
    jetzt = 9_000;
    meldeGestoppt("suche", uhr);
    expect(gesendet).toEqual([]);
  });

  it("verwirft die Messung, wenn der Tab schon beim Start verborgen war", () => {
    neu({ sichtbar: () => false });
    verbindePosthog(posthog);
    const uhr = stoppuhr();
    jetzt = 1_300;
    meldeGestoppt("suche", uhr);
    expect(gesendet).toEqual([]);
  });

  it("zählt einen früheren Hintergrund-Wechsel nicht gegen eine neue Messung", () => {
    api.sichtbarkeit(false);
    api.sichtbarkeit(true);
    const uhr = stoppuhr();
    jetzt = 1_100;
    meldeGestoppt("suche", uhr);
    expect(gesendet).toHaveLength(1);
  });
});

describe("Weckruf beim HTML-Parsen (vorladen.ts)", () => {
  beforeEach(() => verbindePosthog(posthog));

  it("meldet ihn als suche_wecken mit Lage aus der DB-Wartezeit", async () => {
    neu({ vorladeWecken: () => ({ t0: 50, t1: 4_550.4, ok: true, wartezeit: "4259", p: Promise.resolve() }) });
    verbindePosthog(posthog);
    await api.meldeVorladeWecken();
    expect(gesendet[0].props).toMatchObject({
      art: "suche_wecken", dauer_ms: 4_500, lage: "kalt", db_wartezeit_ms: 4_259, ergebnis: "ok", weg: "vorladen",
    });
  });

  it("wartet auf einen Weckruf, der beim Start der Messung noch läuft", async () => {
    const w: { t0: number; t1?: number; ok?: boolean; wartezeit?: string | null; p: Promise<void> } =
      { t0: 0, p: Promise.resolve() };
    w.p = new Promise<void>((fertig) => setTimeout(() => {
      w.t1 = 800; w.ok = true; w.wartezeit = "0"; fertig();
    }, 5));
    neu({ vorladeWecken: () => w });
    verbindePosthog(posthog);
    await api.meldeVorladeWecken();
    expect(gesendet[0].props).toMatchObject({ art: "suche_wecken", dauer_ms: 800, lage: "warm" });
  });

  it("meldet einen gescheiterten Weckruf als Fehler", async () => {
    neu({ vorladeWecken: () => ({ t0: 0, t1: 30_000, ok: false, p: Promise.resolve() }) });
    verbindePosthog(posthog);
    await api.meldeVorladeWecken();
    expect(gesendet[0].props).toMatchObject({ art: "suche_wecken", ergebnis: "fehler", lage: "unbekannt" });
  });

  it("meldet nichts auf Seiten ohne Weckruf", async () => {
    neu({ vorladeWecken: () => null });
    verbindePosthog(posthog);
    await api.meldeVorladeWecken();
    expect(gesendet).toEqual([]);
  });
});
