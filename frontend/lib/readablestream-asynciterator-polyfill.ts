// Polyfill fuer die Async-Iteration von ReadableStreams
// (`ReadableStream.prototype[Symbol.asyncIterator]` / `.values()`).
// iOS < ~18.4 Safari (getestet iOS 18.7.5) kann native ReadableStreams NICHT
// per `for await (const x of stream)` iterieren -> pdfjs-dist >= 6 wirft dann in
// `getTextContent` "undefined is not a function". Implementierung folgt der
// WHATWG-Streams-Spec (async iterator ueber getReader()).

type Readerish = {
  read(): Promise<{ done: boolean; value: unknown }>;
  releaseLock(): void;
  cancel(reason?: unknown): Promise<void>;
};
type Streamish = { getReader(): Readerish };

// Installiert die Methode nur, wenn sie fehlt (native Impl wird nie ueberschrieben).
export function installReadableStreamAsyncIterator(Ctor: {
  prototype: object;
}): void {
  const proto = Ctor.prototype as Record<PropertyKey, unknown>;
  if (typeof proto[Symbol.asyncIterator] === "function") return;

  function values(
    this: Streamish,
    { preventCancel = false }: { preventCancel?: boolean } = {}
  ): AsyncIterableIterator<unknown> {
    const reader = this.getReader();
    return {
      next() {
        return reader.read().then(
          (result) => {
            if (result.done) reader.releaseLock();
            return result;
          },
          (reason) => {
            reader.releaseLock();
            throw reason;
          }
        );
      },
      return(value?: unknown) {
        if (preventCancel) {
          reader.releaseLock();
          return Promise.resolve({ done: true, value });
        }
        return reader.cancel(value).then(() => {
          reader.releaseLock();
          return { done: true, value };
        });
      },
      [Symbol.asyncIterator]() {
        return this;
      },
    } as AsyncIterableIterator<unknown>;
  }

  if (typeof proto.values !== "function") {
    Object.defineProperty(proto, "values", {
      value: values,
      writable: true,
      configurable: true,
      enumerable: false,
    });
  }
  Object.defineProperty(proto, Symbol.asyncIterator, {
    value: proto.values,
    writable: true,
    configurable: true,
    enumerable: false,
  });
}
