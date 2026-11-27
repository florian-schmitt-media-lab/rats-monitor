import { describe, expect, it } from "vitest";
import {
  hatVorgeladen,
  VORLADE_QUELLEN,
  nimmVorgeladen,
  verwirfVorgeladen,
  vorladeAdressen,
  vorladeSkript,
} from "./vorladen";
import { AKTUELL_TEILE } from "./explorer-teile";
import { GEBIETE, STANDARD_GEBIET } from "./regionen";
import { REGION_STORAGE_KEY } from "./region-spiegel";
import { SEARCH_URL } from "./search-url";

// Der Warmlauf holt die Explorer-Teile schon beim HTML-Parsen in den
// Browser-Cache, damit der Lader nach der Hydration sie dort findet.
describe("vorladeAdressen", () => {
  // Genau die Adressen, die lib/explorer-aktuell-laden.ts spaeter abruft —
  // eine Abweichung laedt alles doppelt.
  it("nennt jeden Teil eines Gebiets genau einmal", () => {
    const adressen = vorladeAdressen("sh");
    expect(adressen).toHaveLength(AKTUELL_TEILE);
    expect(new Set(adressen).size).toBe(AKTUELL_TEILE);
    expect(adressen[0]).toBe("/api/explorer-aktuell/sh/0");
    expect(adressen[AKTUELL_TEILE - 1]).toBe(`/api/explorer-aktuell/sh/${AKTUELL_TEILE - 1}`);
  });
});

// Das Skript im Browser laufen lassen: welche Adressen holt es? `weckAntwort`
// beantwortet den Weckruf an den Such-Dienst (sonst bleibt er offen), ein
// Error lässt ihn scheitern.
const geweckt: string[] = [];
let fenster: Record<string, unknown> = {};
function lauf(
  skript: string,
  gespiegelt: string | null | Error,
  weckAntwort: { ok: boolean; wartezeit: string | null } | Error | null = null,
) {
  const geholt: string[] = [];
  geweckt.length = 0;
  const w: Record<string, unknown> = {};
  fenster = w;
  const localStorage = {
    getItem: () => {
      if (gespiegelt instanceof Error) throw gespiegelt;
      return gespiegelt;
    },
  };
  const fetch = (u: string) => {
    if (u.startsWith(SEARCH_URL)) {
      geweckt.push(u);
      if (weckAntwort instanceof Error) return Promise.reject(weckAntwort);
      if (!weckAntwort) return new Promise(() => {});
      return Promise.resolve({ ok: weckAntwort.ok, headers: { get: () => weckAntwort.wartezeit } });
    }
    geholt.push(u);
    return new Promise(() => {});
  };
  new Function("window", "location", "localStorage", "fetch", skript)(
    w, { pathname: "/explorer" }, localStorage, fetch,
  );
  return geholt;
}

describe("vorladeSkript", () => {
  const skript = vorladeSkript();

  // Der Explorer laedt nur das Gebiet des Nutzers; der Warmlauf muss dasselbe
  // holen, sonst laedt der Lader alles ein zweites Mal. Vor dem Profil kennt
  // nur der Geraete-Spiegel das Gebiet (lib/region-spiegel.ts).
  it("holt die Teile des gespiegelten Gebiets", () => {
    expect(REGION_STORAGE_KEY).toBeTruthy();
    expect(lauf(skript, "sh")).toEqual(vorladeAdressen("sh"));
  });

  it("holt ohne Spiegel das Standard-Gebiet", () => {
    expect(lauf(skript, null)).toEqual(vorladeAdressen(STANDARD_GEBIET));
    expect(lauf(skript, "atlantis")).toEqual(vorladeAdressen(STANDARD_GEBIET));
    expect(lauf(skript, new Error("Privatmodus"))).toEqual(vorladeAdressen(STANDARD_GEBIET));
  });

  it("kennt jedes Gebiet", () => {
    for (const g of GEBIETE) expect(lauf(skript, g)).toEqual(vorladeAdressen(g));
  });

  it("laeuft nur auf der Startseite und dem Explorer", () => {
    expect(VORLADE_QUELLEN).toEqual(["/", "/explorer"]);
    expect(skript).toContain(JSON.stringify(VORLADE_QUELLEN));
  });

  it("holt die Teile mit niedriger Prioritaet", () => {
    expect(skript).toContain('priority:"low"');
  });

  // Der Lader ruft `fetch(url)` ohne Optionen; nur eine gleichartige Anfrage
  // trifft denselben Cache-Eintrag.
  it("schickt keine eigenen Kopfzeilen mit", () => {
    expect(skript).not.toContain("headers:");
  });

  // Das Skript reicht die laufenden Abrufe an den Lader weiter, statt auf
  // den Browser-Cache zu setzen: dessen Frist bestimmt auf Vercel nicht die
  // App, und ohne sie luede der Lader alles ein zweites Mal.
  it("legt die laufenden Abrufe fuer den Lader am window ab", () => {
    expect(skript).toContain("window.__explorerTeile");
  });


  // Vor der Hydration gibt es kein reportError: der Fehler wartet am window.
  // Danach meldet die App-Schale ihn direkt — die Downloads enden meist erst,
  // wenn sie laengst gemountet ist.
  it("verschluckt einen Fehlschlag nicht", () => {
    expect(skript).toContain("window.__vorladenFehler");
    expect(skript).toContain("window.__vorladenMelde");
  });

  // Der Such-Dienst skaliert auf null, sein Kaltstart kostet ~15 s (DB-Download,
  // docs/infra.md). Bisher weckte ihn erst der gemountete Explorer; wer auf
  // Heute landet und dann sucht, wartete. Jetzt beim HTML-Parsen der ersten
  // Seite.
  it("weckt den Such-Dienst schon beim HTML-Parsen", () => {
    lauf(skript, "sh");
    expect(geweckt).toEqual([`${SEARCH_URL}/warmup`]);
  });

  // Dieser erste Weckruf trifft den kalten Dienst am häufigsten. Die
  // Ladezeit-Messung (lib/analytics/ladezeit.ts) liest Dauer und
  // DB-Wartezeit hier ab, sonst sähe sie nur den warmen Folgeruf.
  it("hält Dauer und DB-Wartezeit des Weckrufs für die Ladezeit-Messung fest", async () => {
    lauf(skript, "sh", { ok: true, wartezeit: "3200" });
    const w = fenster.__suchWecken as { p: Promise<unknown> };
    await w.p;
    expect(fenster.__suchWecken).toMatchObject({
      t0: expect.any(Number), t1: expect.any(Number), wartezeit: "3200", ok: true,
    });
  });

  it("hält auch einen gescheiterten Weckruf fest", async () => {
    lauf(skript, "sh", new Error("offline"));
    const w = fenster.__suchWecken as { p: Promise<unknown> };
    await w.p;
    expect(fenster.__suchWecken).toMatchObject({ t1: expect.any(Number), ok: false });
  });

  it("holt die Explorer-Teile auch, wenn der Weckruf scheitert", () => {
    expect(lauf(skript, "sh", new Error("offline"))).toEqual(vorladeAdressen("sh"));
  });

  it("enthaelt kein schliessendes script-Tag (XSS-Ausbruch aus dem Inline-Skript)", () => {
    expect(skript.toLowerCase()).not.toContain("</script");
  });
});

describe("nimmVorgeladen", () => {
  const u = "/api/explorer-aktuell/osnabrueck/0";
  const p = Promise.resolve({ teil: 0 });

  it("gibt einen frischen Abruf genau einmal heraus", () => {
    const w = { __explorerTeile: { t: 1000, p: { [u]: p } } };
    expect(nimmVorgeladen(u, 300_000, 2000, w)).toBe(p);
    expect(nimmVorgeladen(u, 300_000, 2000, w)).toBeNull();
  });

  it("verwirft einen zu alten Abruf", () => {
    const w = { __explorerTeile: { t: 1000, p: { [u]: p } } };
    expect(nimmVorgeladen(u, 300_000, 1000 + 300_001, w)).toBeNull();
  });

  it("kommt ohne Warmlauf aus", () => {
    expect(nimmVorgeladen(u, 300_000, 2000, {})).toBeNull();
  });

  it("gibt nach dem Verwerfen nichts mehr heraus", () => {
    const w = { __explorerTeile: { t: 1000, p: { [u]: p } } };
    verwirfVorgeladen(w);
    expect(nimmVorgeladen(u, 300_000, 2000, w)).toBeNull();
  });
});

describe("hatVorgeladen", () => {
  // Für die Ladezeit-Messung: kam der Explorer-Bestand aus dem Vorladen?
  const w = (p: Record<string, Promise<unknown>>) =>
    ({ __explorerTeile: { t: 0, p } }) as unknown as Parameters<typeof hatVorgeladen>[1];
  const offen = Promise.resolve(null);

  it("ja, wenn für dieses Gebiet noch Abrufe bereitliegen", () => {
    expect(hatVorgeladen("osnabrueck", w({ "/api/explorer-aktuell/osnabrueck/0": offen }))).toBe(true);
  });
  it("nein, wenn das Vorladen ein anderes Gebiet geholt hat", () => {
    expect(hatVorgeladen("emsland", w({ "/api/explorer-aktuell/osnabrueck/0": offen }))).toBe(false);
  });
  it("nein, wenn die Abrufe schon abgenommen sind oder nie liefen", () => {
    expect(hatVorgeladen("osnabrueck", w({}))).toBe(false);
    expect(hatVorgeladen("osnabrueck", {} as Parameters<typeof hatVorgeladen>[1])).toBe(false);
  });
});
