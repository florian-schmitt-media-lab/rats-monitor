import { describe, expect, it, vi } from "vitest";
import { modulCache } from "./modul-cache";

// Ein steuerbarer Lader: jeder Aufruf liefert ein Promise, das der Test von
// außen auflöst oder scheitern lässt.
function steuerbar<T>() {
  const laeufe: { resolve: (v: T) => void; reject: (e: unknown) => void }[] = [];
  const laden = vi.fn(
    () => new Promise<T>((resolve, reject) => laeufe.push({ resolve, reject }))
  );
  return { laden, laeufe };
}

describe("modulCache", () => {
  it("lädt beim ersten Zugriff und teilt einen laufenden Abruf", async () => {
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler: vi.fn(), jetzt: () => 0 });
    const a = c.get();
    const b = c.get();
    expect(laden).toHaveBeenCalledTimes(1);
    laeufe[0].resolve("v1");
    expect(await a).toBe("v1");
    expect(await b).toBe("v1");
  });

  it("liefert innerhalb der Frist aus dem Speicher", async () => {
    let t = 0;
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler: vi.fn(), jetzt: () => t });
    const p = c.get();
    laeufe[0].resolve("v1");
    await p;
    t = 999;
    expect(await c.get()).toBe("v1");
    expect(laden).toHaveBeenCalledTimes(1);
  });

  // Der Kern: Nach Ablauf der Frist wartet die Anfrage NICHT auf ~50 MB aus
  // GCS, sondern bekommt sofort den alten Stand; geladen wird im Hintergrund.
  it("liefert nach Ablauf den alten Stand sofort und lädt im Hintergrund nach", async () => {
    let t = 0;
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler: vi.fn(), jetzt: () => t });
    const p = c.get();
    laeufe[0].resolve("v1");
    await p;
    t = 1001;
    expect(await c.get()).toBe("v1");
    expect(laden).toHaveBeenCalledTimes(2);
    expect(await c.get()).toBe("v1"); // Abruf läuft noch: kein dritter
    expect(laden).toHaveBeenCalledTimes(2);
    laeufe[1].resolve("v2");
    await Promise.resolve();
    await Promise.resolve();
    expect(await c.get()).toBe("v2");
  });

  it("behält bei einem gescheiterten Hintergrund-Abruf den alten Stand und meldet", async () => {
    let t = 0;
    const fehler = vi.fn();
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler, jetzt: () => t });
    const p = c.get();
    laeufe[0].resolve("v1");
    await p;
    t = 1001;
    expect(await c.get()).toBe("v1");
    const kaputt = new Error("GCS 503");
    laeufe[1].reject(kaputt);
    await new Promise((r) => setTimeout(r, 0));
    expect(fehler).toHaveBeenCalledWith(kaputt);
    expect(await c.get()).toBe("v1");
    expect(laden).toHaveBeenCalledTimes(3); // der nächste Zugriff versucht es neu
  });

  // Bei einer GCS-Störung scheitert jedes Nachladen, und jede Anfrage stößt
  // das nächste an. Ohne Bremse wäre das eine Fehlermail je Seitenaufruf.
  it("meldet einen anhaltenden Hintergrund-Fehler höchstens einmal je Frist", async () => {
    let t = 0;
    const fehler = vi.fn();
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler, jetzt: () => t });
    const p = c.get();
    laeufe[0].resolve("v1");
    await p;
    const tick = () => new Promise((r) => setTimeout(r, 0));
    t = 1001;
    await c.get();
    laeufe[1].reject(new Error("GCS 503"));
    await tick();
    t = 1500;
    await c.get();
    laeufe[2].reject(new Error("GCS 503"));
    await tick();
    expect(laden).toHaveBeenCalledTimes(3);
    expect(fehler).toHaveBeenCalledTimes(1);
    t = 2002;
    await c.get();
    laeufe[3].reject(new Error("GCS 503"));
    await tick();
    expect(fehler).toHaveBeenCalledTimes(2);
  });

  it("wirft beim ersten Laden an den Aufrufer weiter (dort liegt dessen Rückfall)", async () => {
    const fehler = vi.fn();
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler, jetzt: () => 0 });
    const p = c.get();
    laeufe[0].reject(new Error("weg"));
    await expect(p).rejects.toThrow("weg");
    expect(fehler).not.toHaveBeenCalled();
  });

  // bust kommt vom Revalidate-Webhook nach einem Scrape: danach darf weder der
  // alte Stand noch ein vorher gestarteter Abruf gelten.
  it("bust verwirft den Stand und einen vorher gestarteten Abruf", async () => {
    let t = 0;
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler: vi.fn(), jetzt: () => t });
    const p = c.get();
    laeufe[0].resolve("v1");
    await p;
    t = 1001;
    await c.get(); // startet Hintergrund-Abruf laeufe[1]
    c.bust();
    const nachBust = c.get(); // wartet, statt v1 zu liefern
    expect(laden).toHaveBeenCalledTimes(3);
    laeufe[1].resolve("vor-bust");
    laeufe[2].resolve("nach-bust");
    expect(await nachBust).toBe("nach-bust");
    t = 1500;
    expect(await c.get()).toBe("nach-bust");
  });

  // Auf Vercel friert die Instanz nach der Antwort ein; ein losgelassenes
  // Promise bliebe mitten im Download stehen. Der Hintergrund-Abruf geht
  // deshalb über einen Planer (in den Loadern `after` aus next/server).
  it("reicht das Nachladen an den Planer, statt es lose zu starten", async () => {
    let t = 0;
    const jobs: (() => Promise<unknown>)[] = [];
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, {
      ttlMs: 1000,
      fehler: vi.fn(),
      jetzt: () => t,
      hintergrund: (job) => void jobs.push(job),
    });
    const p = c.get();
    laeufe[0].resolve("v1");
    await p;
    t = 1001;
    expect(await c.get()).toBe("v1");
    expect(laden).toHaveBeenCalledTimes(1); // noch nicht gestartet
    expect(jobs).toHaveLength(1);
    const job = jobs[0]();
    laeufe[1].resolve("v2");
    await job;
    expect(await c.get()).toBe("v2");
  });

  // Hängt ein Abruf (eingefrorene Instanz, tote Verbindung), soll nicht jede
  // weitere Anfrage für immer den alten Stand bekommen.
  it("startet neu, wenn ein Hintergrund-Abruf zu lange hängt", async () => {
    let t = 0;
    const { laden, laeufe } = steuerbar<string>();
    const c = modulCache(laden, { ttlMs: 1000, fehler: vi.fn(), jetzt: () => t, haengtNachMs: 60_000 });
    const p = c.get();
    laeufe[0].resolve("v1");
    await p;
    t = 1001;
    await c.get();
    expect(laden).toHaveBeenCalledTimes(2);
    t = 30_000;
    await c.get();
    expect(laden).toHaveBeenCalledTimes(2);
    t = 62_000;
    await c.get();
    expect(laden).toHaveBeenCalledTimes(3);
    laeufe[2].resolve("v3");
    await new Promise((r) => setTimeout(r, 0));
    expect(await c.get()).toBe("v3");
  });

  // Mehrere Loader melden einen Ladefehler selbst und liefern dann {} bzw. [].
  // Ein leerer Wert ersetzt nie einen gefüllten (Projektregel).
  it("behält einen gefüllten Stand, wenn das Nachladen leer zurückkommt", async () => {
    let t = 0;
    const { laden, laeufe } = steuerbar<string[]>();
    const c = modulCache(laden, {
      ttlMs: 1000,
      fehler: vi.fn(),
      jetzt: () => t,
      leer: (d) => d.length === 0,
    });
    const p = c.get();
    laeufe[0].resolve(["a"]);
    await p;
    t = 1001;
    await c.get();
    laeufe[1].resolve([]);
    await new Promise((r) => setTimeout(r, 0));
    expect(await c.get()).toEqual(["a"]);
    expect(laden).toHaveBeenCalledTimes(3); // abgelaufen: der nächste Zugriff versucht es wieder
  });

  it("nimmt einen leeren Stand, solange es keinen gefüllten gibt", async () => {
    const { laden, laeufe } = steuerbar<string[]>();
    const c = modulCache(laden, { ttlMs: 1000, fehler: vi.fn(), jetzt: () => 0, leer: (d) => d.length === 0 });
    const p = c.get();
    laeufe[0].resolve([]);
    expect(await p).toEqual([]);
    expect(await c.get()).toEqual([]);
    expect(laden).toHaveBeenCalledTimes(1);
  });
});
