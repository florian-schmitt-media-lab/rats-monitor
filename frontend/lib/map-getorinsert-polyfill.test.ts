import { describe, it, expect, vi } from "vitest";
import { installGetOrInsertComputed } from "./map-getorinsert-polyfill";

// Faux-Map-Konstruktor ohne die native Methode, damit der Test auch auf
// modernen Engines (die getOrInsertComputed schon haben) das Verhalten des
// Polyfills prueft, statt die native Implementierung zu treffen.
function makeLegacyMapCtor() {
  class LegacyMap<K, V> extends Map<K, V> {}
  // sicherstellen, dass die Methode fehlt (simuliert iOS 18.7 Safari)
  delete (LegacyMap.prototype as unknown as Record<string, unknown>)
    .getOrInsertComputed;
  return LegacyMap;
}

describe("installGetOrInsertComputed", () => {
  it("berechnet und speichert den Wert, wenn der Key fehlt", () => {
    const Ctor = makeLegacyMapCtor();
    installGetOrInsertComputed(Ctor);
    const m = new Ctor<string, number>();
    const cb = vi.fn(() => 42);

    const result = (m as unknown as {
      getOrInsertComputed(k: string, f: () => number): number;
    }).getOrInsertComputed("a", cb);

    expect(result).toBe(42);
    expect(m.get("a")).toBe(42);
    expect(cb).toHaveBeenCalledTimes(1);
  });

  it("gibt den vorhandenen Wert zurueck, ohne den Callback zu rufen", () => {
    const Ctor = makeLegacyMapCtor();
    installGetOrInsertComputed(Ctor);
    const m = new Ctor<string, number>();
    m.set("a", 7);
    const cb = vi.fn(() => 99);

    const result = (m as unknown as {
      getOrInsertComputed(k: string, f: () => number): number;
    }).getOrInsertComputed("a", cb);

    expect(result).toBe(7);
    expect(cb).not.toHaveBeenCalled();
  });

  it("ueberschreibt eine bereits vorhandene (native) Methode nicht", () => {
    const native = function () {
      return "native";
    };
    class WithNative extends Map {}
    (WithNative.prototype as unknown as Record<string, unknown>)
      .getOrInsertComputed = native;

    installGetOrInsertComputed(WithNative);

    expect(
      (WithNative.prototype as unknown as Record<string, unknown>)
        .getOrInsertComputed
    ).toBe(native);
  });

  it("funktioniert auch fuer WeakMap", () => {
    class LegacyWeakMap extends WeakMap {}
    delete (LegacyWeakMap.prototype as unknown as Record<string, unknown>)
      .getOrInsertComputed;
    installGetOrInsertComputed(LegacyWeakMap);
    const wm = new LegacyWeakMap();
    const key = {};
    const cb = vi.fn(() => "v");

    const result = (wm as unknown as {
      getOrInsertComputed(k: object, f: () => string): string;
    }).getOrInsertComputed(key, cb);

    expect(result).toBe("v");
    expect(
      (wm as unknown as { get(k: object): string }).get(key)
    ).toBe("v");
  });
});
