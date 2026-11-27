import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

// Nur der `@/`-Alias aus tsconfig.json, damit Tests auch Module mit
// App-Importen laden können (z.B. `proxy.ts` in `lib/analytics/kanal.test.ts`).
export default defineConfig({
  resolve: { alias: { "@": fileURLToPath(new URL(".", import.meta.url)) } },
});
