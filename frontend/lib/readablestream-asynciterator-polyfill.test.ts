import { describe, it, expect } from "vitest";
import { installReadableStreamAsyncIterator } from "./readablestream-asynciterator-polyfill";

// Fake-Stream-Konstruktor OHNE Symbol.asyncIterator (simuliert iOS 18.7 Safari,
// wo native ReadableStreams nicht async-iterierbar sind). Der Polyfill braucht
// nur `getReader()`, daher genuegt hier ein minimaler Reader.
function makeLegacyStreamCtor(chunks: unknown[]) {
  class LegacyStream {
    getReader() {
      let i = 0;
      return {
        read: () =>
          Promise.resolve(
            i < chunks.length
              ? { done: false, value: chunks[i++] }
              : { done: true, value: undefined }
          ),
        releaseLock: () => {},
        cancel: () => Promise.resolve(),
      };
    }
  }
  return LegacyStream;
}

describe("installReadableStreamAsyncIterator", () => {
  it("macht einen Stream via for-await-of iterierbar", async () => {
    const Ctor = makeLegacyStreamCtor(["a", "b", "c"]);
    expect(
      (Ctor.prototype as unknown as Record<symbol, unknown>)[Symbol.asyncIterator]
    ).toBeUndefined();

    installReadableStreamAsyncIterator(
      Ctor as unknown as { prototype: object }
    );

    const stream = new Ctor();
    const collected: unknown[] = [];
    for await (const chunk of stream as unknown as AsyncIterable<unknown>) {
      collected.push(chunk);
    }
    expect(collected).toEqual(["a", "b", "c"]);
  });

  it("ueberschreibt eine vorhandene (native) Implementierung nicht", () => {
    // Node/Chromium haben Symbol.asyncIterator nativ auf ReadableStream.
    const native = (ReadableStream.prototype as unknown as Record<symbol, unknown>)[
      Symbol.asyncIterator
    ];
    // Wenn die Testumgebung es nativ hat, muss der Polyfill die Finger davon lassen.
    if (typeof native === "function") {
      installReadableStreamAsyncIterator(ReadableStream);
      expect(
        (ReadableStream.prototype as unknown as Record<symbol, unknown>)[
          Symbol.asyncIterator
        ]
      ).toBe(native);
    }
  });
});
