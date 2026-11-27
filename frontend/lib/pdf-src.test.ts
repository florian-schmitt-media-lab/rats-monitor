import { describe, it, expect } from "vitest";
import { resolvePdfSrc } from "./pdf-src";

const BASE = "https://storage.googleapis.com/example-ratsmonitor-data";

describe("resolvePdfSrc", () => {
  it("accepts a full trusted GCS PDF url and returns it unchanged", () => {
    const url = `${BASE}/melle/vorlagen/VO_2026_9660-01/00_vorlage.pdf`;
    expect(resolvePdfSrc(url, BASE)).toBe(url);
  });

  it("rejects a pdf url on a foreign host", () => {
    expect(resolvePdfSrc("https://evil.example.com/x.pdf", BASE)).toBeNull();
  });

  it("accepts a bare object key and prefixes the trusted base", () => {
    expect(resolvePdfSrc("melle/vorlagen/12345.pdf", BASE)).toBe(
      `${BASE}/melle/vorlagen/12345.pdf`
    );
  });

  it("rejects path traversal in the key", () => {
    expect(resolvePdfSrc("melle/../../etc/passwd.pdf", BASE)).toBeNull();
  });

  it("rejects percent-encoded path traversal that would escape the bucket", () => {
    // %2e%2e wird vom Browser-URL-Parser zu ".." normalisiert -> wuerde sonst
    // auf ein fremdes public-GCS-Objekt auf demselben Host zeigen.
    expect(
      resolvePdfSrc("%2e%2e/%2e%2e/other-bucket/evil.pdf", BASE)
    ).toBeNull();
  });

  it("rejects a protocol-relative url", () => {
    expect(resolvePdfSrc("//evil.example.com/x.pdf", BASE)).toBeNull();
  });

  it("rejects a full trusted-host url that escapes the bucket via ..", () => {
    expect(
      resolvePdfSrc(`${BASE}/../other-bucket/evil.pdf`, BASE)
    ).toBeNull();
  });

  it("rejects a non-pdf object", () => {
    expect(resolvePdfSrc(`${BASE}/melle/data.json`, BASE)).toBeNull();
  });

  it("rejects empty or missing input", () => {
    expect(resolvePdfSrc("", BASE)).toBeNull();
    expect(resolvePdfSrc(null, BASE)).toBeNull();
    expect(resolvePdfSrc(undefined, BASE)).toBeNull();
  });
});
