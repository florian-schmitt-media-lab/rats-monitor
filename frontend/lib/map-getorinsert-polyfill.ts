// Polyfill fuer `Map.prototype.getOrInsertComputed` / `WeakMap.prototype.
// getOrInsertComputed` (TC39 "Upsert"-Proposal). pdfjs-dist >= 6 ruft die
// Methode intern auf; iOS < 26 Safari (z.B. 18.7) kennt sie noch nicht und
// wirft sonst `getOrInsertComputed is not a function` beim PDF-Rendern.
//
// Semantik laut Proposal: `map.getOrInsertComputed(key, callbackfn)` gibt den
// vorhandenen Wert zurueck, sonst berechnet es `callbackfn(key)`, setzt ihn ein
// und gibt ihn zurueck.

type Computable<K, V> = {
  has(key: K): boolean;
  get(key: K): V | undefined;
  set(key: K, value: V): unknown;
};

// Installiert die Methode nur, wenn sie fehlt (native Implementierung wird
// niemals ueberschrieben).
export function installGetOrInsertComputed(
  Ctor: { prototype: object }
): void {
  const proto = Ctor.prototype as Record<string, unknown>;
  if (typeof proto.getOrInsertComputed === "function") return;

  Object.defineProperty(proto, "getOrInsertComputed", {
    value: function <K, V>(this: Computable<K, V>, key: K, callbackFn: (key: K) => V): V {
      if (this.has(key)) return this.get(key) as V;
      const value = callbackFn(key);
      this.set(key, value);
      return value;
    },
    writable: true,
    configurable: true,
    enumerable: false,
  });
}
