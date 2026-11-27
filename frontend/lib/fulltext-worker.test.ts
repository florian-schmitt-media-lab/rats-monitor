import { describe, it, expect, vi, afterEach, beforeEach } from "vitest";
import { searchFulltext } from "./fulltext-worker";
import { __setzeKennungZurueck } from "./analytics/such-kennung";
import { verbindePosthog, __ladezeitTestApi as ladezeitApi } from "./analytics/ladezeit";
import type { Hit } from "./fulltext-search";

// Baut n Fake-Hits als JSON-Antwort des Such-Service.
function fakeHits(n: number): Hit[] {
  return Array.from({ length: n }, (_, i) => ({
    id: i, doc_id: null, slug: "s", stadt: null, vorlagennummer: `VL-${i}`,
    rolle: null, label: null, detail_url: null, pdf_view_url: null,
    gremium: null, sitzungsdatum: null, sitzung_id: null, snip: "", rank: -1,
  }));
}

// Die Suche holt seit dem Analytics-Umbau zuerst eine signierte Such-Kennung
// (/api/nutzung/kennung) und haengt sie als &nk= an. Der Fake beantwortet beide
// Aufrufe; `suchAufruf` fischt den heraus, um den es hier geht.
function mockFetch(rows: Hit[], kennung: string | null = null) {
  const fn = vi.fn(async (url: unknown, init?: RequestInit) => {
    void init;
    if (String(url).includes("/api/nutzung/kennung")) {
      return { ok: true, status: 200, json: async () => ({ kennung }) };
    }
    return { ok: true, status: 200, json: async () => rows };
  });
  vi.stubGlobal("fetch", fn);
  return fn;
}

function suchAufruf(fn: ReturnType<typeof mockFetch>): string {
  const treffer = fn.mock.calls
    .map((c) => String(c[0]))
    .filter((u) => u.includes("/search?"));
  expect(treffer).toHaveLength(1);
  return treffer[0];
}

beforeEach(() => {
  // Die Kennung liegt im Modul-Scope gecacht — ohne das Zuruecksetzen liefe der
  // zweite Test mit der Kennung des ersten.
  __setzeKennungZurueck();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("searchFulltext", () => {
  it("leerer Begriff -> keine Treffer, ohne Netzaufruf", async () => {
    const fn = mockFetch([]);
    const r = await searchFulltext("   ");
    expect(r).toEqual({ hits: [], truncated: false });
    // Auch keine Kennung: ohne Suche gibt es nichts zu beglaubigen.
    expect(fn).not.toHaveBeenCalled();
  });

  it("fragt limit+1 als Lookahead an (Default-Limit 50 -> limit=51)", async () => {
    const fn = mockFetch(fakeHits(51));
    await searchFulltext("klima");
    const url = suchAufruf(fn);
    expect(url).toContain("/search?q=klima");
    expect(url).toContain("limit=51");
  });

  it("uebernimmt ein custom limit und fragt limit+1 an", async () => {
    const fn = mockFetch(fakeHits(10));
    await searchFulltext("klima", 100);
    expect(suchAufruf(fn)).toContain("limit=101");
  });

  it("truncated=true und schneidet auf das Limit, wenn limit+1 zurueckkommt", async () => {
    mockFetch(fakeHits(51));
    const r = await searchFulltext("klima", 50);
    expect(r.truncated).toBe(true);
    expect(r.hits).toHaveLength(50);
  });

  it("truncated=false, wenn weniger als limit+1 zurueckkommt", async () => {
    mockFetch(fakeHits(20));
    const r = await searchFulltext("klima", 50);
    expect(r.truncated).toBe(false);
    expect(r.hits).toHaveLength(20);
  });

  it("wirft bei HTTP-Fehler des Service", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => ({ ok: false, status: 503 })));
    await expect(searchFulltext("klima")).rejects.toThrow(/503/);
  });

  it("schickt die Such-Kennung als HEADER, nie in der URL", async () => {
    // Cloud Run loggt die vollstaendige requestUrl. Stuende die Kennung dort,
    // laege die Verknuepfung Suchbegriff-zu-Pseudonym in den Request-Logs.
    const fn = mockFetch(fakeHits(3), "abc.def");
    await searchFulltext("klima");
    expect(suchAufruf(fn)).not.toContain("nk=");
    const aufruf = fn.mock.calls.find((c) => String(c[0]).includes("/search?"))!;
    const init = aufruf[1] as { headers?: Record<string, string> };
    expect(init.headers).toEqual({ "X-Nutzungs-Kennung": "abc.def" });
  });

  it("sucht auch dann, wenn die Kennung nicht zu holen ist", async () => {
    // Telemetrie darf die Suche nie kippen: 401 nach abgelaufener Session,
    // fehlendes Secret, Netzfehler — die Suche laeuft ohne Zaehlung weiter.
    const fn = vi.fn(async (url: unknown, init?: RequestInit) => {
      void init;
      if (String(url).includes("/api/nutzung/kennung")) throw new Error("offline");
      return { ok: true, status: 200, json: async () => fakeHits(2) };
    });
    vi.stubGlobal("fetch", fn);
    const r = await searchFulltext("klima");
    expect(r.hits).toHaveLength(2);
    const aufruf = fn.mock.calls.find((c) => String(c[0]).includes("/search?"))!;
    expect((aufruf[1] as { headers?: unknown }).headers).toBeUndefined();
  });
});

describe("Ladezeit der Suche", () => {
  // Gerade die schlimmsten Kaltstarts enden im Fehler (503 beim DB-Laden,
  // Timeout); ohne Messung fielen sie aus p75/p90 heraus.
  let gemeldet: Record<string, unknown>[];
  beforeEach(() => {
    gemeldet = [];
    ladezeitApi.reset({ sendenErlaubt: () => true, sichtbar: () => true, pfad: () => "/explorer",
                        origin: () => "https://x", deploy: () => undefined, netz: () => undefined });
    verbindePosthog({ capture: (_n, p) => { gemeldet.push(p); }, register: () => {} });
  });

  it("meldet eine erfolgreiche Suche mit Trefferzahl, ohne den Suchbegriff", async () => {
    mockFetch(fakeHits(3));
    await searchFulltext("kita");
    expect(gemeldet).toHaveLength(1);
    expect(gemeldet[0]).toMatchObject({ art: "suche", ergebnis: "ok", treffer: 3, lage: "unbekannt" });
    expect(JSON.stringify(gemeldet[0])).not.toContain("kita");
  });

  it("meldet auch die gescheiterte Suche und wirft den Fehler weiter", async () => {
    vi.stubGlobal("fetch", vi.fn(async (url: unknown) =>
      String(url).includes("/api/nutzung/kennung")
        ? { ok: true, status: 200, json: async () => ({ kennung: null }) }
        : { ok: false, status: 503, json: async () => ({}) }));
    await expect(searchFulltext("kita")).rejects.toThrow("503");
    expect(gemeldet).toHaveLength(1);
    expect(gemeldet[0]).toMatchObject({ art: "suche", ergebnis: "fehler" });
  });
});
