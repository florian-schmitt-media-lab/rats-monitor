// Prüfstelle 3 (2026-09-23): Anfragen an PostHog laufen über einen
// eigenen Pfad und tragen NIE das Login-Cookie mit.
import { describe, it, expect } from "vitest";
import { NextRequest } from "next/server";
import { kanalZiel } from "./kanal";
import { proxy } from "../../proxy";

describe("kanalZiel", () => {
  it("leitet Ereignisse an den EU-Endpunkt", () => {
    expect(kanalZiel("/kanal/e/", "?ip=0")).toBe("https://eu.i.posthog.com/e/?ip=0");
    expect(kanalZiel("/kanal/flags/", "?v=2")).toBe("https://eu.i.posthog.com/flags/?v=2");
  });
  it("leitet statische Dateien an den EU-Asset-Host", () => {
    expect(kanalZiel("/kanal/static/recorder.js", "")).toBe(
      "https://eu-assets.i.posthog.com/static/recorder.js");
    expect(kanalZiel("/kanal/array/phc_x/config.js", "")).toBe(
      "https://eu-assets.i.posthog.com/array/phc_x/config.js");
  });
  it("ist für alle anderen Pfade nicht zuständig", () => {
    expect(kanalZiel("/explorer", "")).toBeNull();
    expect(kanalZiel("/kanalarbeiten", "")).toBeNull();
  });
});

describe("proxy auf /kanal", () => {
  function anfrage(pfad: string) {
    return new NextRequest(`https://ratsmonitor.example${pfad}`, {
      method: "POST",
      headers: { cookie: "rm_user=geheimes-session-token; rmfb_auth=x", "content-type": "text/plain",
                 "x-forwarded-for": "203.0.113.7", "x-vercel-ip-city": "Osnabr%C3%BCck",
                 authorization: "Bearer x" },
    });
  }

  it("schreibt ohne Anmeldeprüfung auf PostHog um", () => {
    const res = proxy(anfrage("/kanal/e/?compression=gzip-js"));
    expect(res.headers.get("x-middleware-rewrite")).toBe(
      "https://eu.i.posthog.com/e/?compression=gzip-js");
  });

  it("reicht das Login-Cookie nicht an PostHog weiter", () => {
    const res = proxy(anfrage("/kanal/e/"));
    const ueberschrieben = (res.headers.get("x-middleware-override-headers") ?? "").split(",");
    // Next behält nach dem Proxy NUR die hier gelisteten Anfrage-Header und
    // löscht alle anderen (server/lib/router-utils/resolve-routes.js). Das
    // Cookie fehlt in der Liste, also geht die Anfrage ohne Cookie nach oben.
    expect(ueberschrieben).toContain("content-type");
    expect(ueberschrieben).not.toContain("cookie");
    expect(res.headers.get("x-middleware-request-cookie")).toBeNull();
    expect(JSON.stringify([...res.headers])).not.toContain("geheimes-session-token");
  });

  it("reicht nur die Header weiter, die PostHog zum Lesen braucht", () => {
    // Allowlist statt Blocklist: auf Vercel hängen IP, Stadt und Koordinaten als
    // Header an jeder Anfrage (Gegenlesen 2026-09-23).
    const ueberschrieben = (proxy(anfrage("/kanal/e/")).headers.get("x-middleware-override-headers") ?? "").split(",");
    expect(ueberschrieben.sort()).toEqual(["content-type", "host"]);
  });
});

// `skipTrailingSlashRedirect` (next.config.ts): Next leitete `/kanal/e/` sonst
// per 308 auf `/kanal/e` um, ein zweiter Roundtrip je Ereignis. Den Redirect
// für alle anderen Pfade übernimmt seitdem der Proxy.
describe("Schrägstrich am Ende", () => {
  const get = (pfad: string) => proxy(new NextRequest(`https://ratsmonitor.example${pfad}`));

  it("bleibt auf /kanal stehen und geht unverändert zu PostHog", () => {
    const res = get("/kanal/e/?ip=0");
    expect(res.status).not.toBe(308);
    expect(res.headers.get("x-middleware-rewrite")).toBe("https://eu.i.posthog.com/e/?ip=0");
  });

  it("wird überall sonst per 308 entfernt, samt Query", () => {
    const res = get("/explorer/?q=Windpark");
    expect(res.status).toBe(308);
    expect(res.headers.get("location")).toBe("https://ratsmonitor.example/explorer?q=Windpark");
    expect(get("/vorlage/ahornfeld/BV-2026-036//").headers.get("location"))
      .toBe("https://ratsmonitor.example/vorlage/ahornfeld/BV-2026-036");
  });

  it("lässt die Startseite in Ruhe", () => {
    expect(get("/").status).not.toBe(308);
  });
});
