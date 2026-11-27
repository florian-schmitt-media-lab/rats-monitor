import { describe, it, expect } from "vitest";
import { safeHttpUrl } from "./safe-url";

describe("safeHttpUrl", () => {
  it("lässt http(s)-URLs durch", () => {
    expect(safeHttpUrl("https://example.com/x?y=1")).toBe("https://example.com/x?y=1");
    expect(safeHttpUrl("http://foo.bar")).toBe("http://foo.bar");
    expect(safeHttpUrl("HTTPS://Foo.Bar")).toBe("HTTPS://Foo.Bar");
  });

  it("blockt javascript: und andere gefährliche Schemata", () => {
    expect(safeHttpUrl("javascript:alert(1)")).toBeUndefined();
    expect(safeHttpUrl("  javascript:alert(1)")).toBeUndefined();
    expect(safeHttpUrl("data:text/html,<script>")).toBeUndefined();
    expect(safeHttpUrl("vbscript:msgbox")).toBeUndefined();
    expect(safeHttpUrl("file:///etc/passwd")).toBeUndefined();
  });

  it("liefert undefined für leere/fehlende Werte", () => {
    expect(safeHttpUrl(undefined)).toBeUndefined();
    expect(safeHttpUrl(null)).toBeUndefined();
    expect(safeHttpUrl("")).toBeUndefined();
    expect(safeHttpUrl("   ")).toBeUndefined();
  });
});
