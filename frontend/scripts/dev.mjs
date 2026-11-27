// `npm run dev`: Next.js plus der lokale Abo-Dienst samt Testthemen.
//
// Ohne laufenden Abo-Dienst zeigt „Meine Themen" auf localhost nur eine
// Fehlermeldung und drei leere Reiter. Dieses Skript startet deshalb neben
// `next dev` den Python-Dienst (`abo_service.py`, Port aus
// NEXT_PUBLIC_ABO_SERVICE_URL) und füllt vorher den lokalen Speicher mit
// Testthemen (`abo_testdaten.py`, additiv) für die Adressen aus
// AUTH_ALLOWED_EMAILS, ABO_TESTDATEN_EMAILS und die Abnahme-Identität.
//
// Läuft auf dem Port schon etwas, wird es benutzt, nicht doppelt gestartet.
// Zeigt die Dienst-URL nicht auf localhost, startet nur Next.
// Der Dienst schreibt hier IMMER in die lokale Datei (ABO_STORE=lokal), auch
// wenn eine .env.local etwas anderes sagt: Testthemen gehören nie in GCS.

import { spawn } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import net from "node:net";
import path from "node:path";
import { fileURLToPath } from "node:url";

const frontend = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const root = path.resolve(frontend, "..");
const python = path.join(root, ".venv", "bin", "python");

function leseEnv(datei) {
  const env = {};
  if (!existsSync(datei)) return env;
  for (const zeile of readFileSync(datei, "utf8").split("\n")) {
    const z = zeile.trim();
    if (!z || z.startsWith("#") || !z.includes("=")) continue;
    const i = z.indexOf("=");
    env[z.slice(0, i).trim()] = z.slice(i + 1).trim().replace(/^["']|["']$/g, "");
  }
  return env;
}

function portBelegt(host, port) {
  return new Promise((resolve) => {
    const s = net.connect({ host, port });
    s.once("connect", () => { s.destroy(); resolve(true); });
    s.once("error", () => resolve(false));
  });
}

function laufe(befehl, args, opts) {
  return new Promise((resolve) => {
    const p = spawn(befehl, args, { stdio: "inherit", ...opts });
    p.on("exit", (code) => resolve(code ?? 1));
    p.on("error", () => resolve(1));
  });
}

const kinder = [];

async function starteAboDienst() {
  const env = { ...leseEnv(path.join(frontend, ".env.local")), ...process.env };
  let url;
  try {
    url = new URL(env.NEXT_PUBLIC_ABO_SERVICE_URL || "");
  } catch {
    return;
  }
  if (!["127.0.0.1", "localhost"].includes(url.hostname)) return;
  const port = Number(url.port || 80);
  if (await portBelegt("127.0.0.1", port)) {
    console.log(`[dev] Abo-Dienst läuft schon auf Port ${port}, wird mitbenutzt.`);
    return;
  }
  if (!existsSync(python)) {
    console.log(`[dev] ${python} fehlt, Abo-Dienst startet nicht (Meine Themen bleibt leer).`);
    return;
  }
  const dienstEnv = {
    ...process.env,
    ABO_AUTH_SECRET: env.ABO_AUTH_SECRET || "",
    ABO_PORT: String(port),
    ABO_STORE: "lokal",
  };
  // abnahme-claude@redaktion.example ist die Default-Identität von scripts/abnahme-cookie.mjs.
  const emails = [env.AUTH_ALLOWED_EMAILS, env.ABO_TESTDATEN_EMAILS, "abnahme-claude@redaktion.example"]
    .flatMap((s) => (s || "").split(","))
    .map((s) => s.trim())
    .filter((s) => s.includes("@"));
  if (emails.length) {
    await laufe(python, ["abo_testdaten.py", ...emails], { cwd: root, env: dienstEnv });
  }
  console.log(`[dev] Abo-Dienst startet auf Port ${port}.`);
  kinder.push(spawn(python, ["abo_service.py"], { cwd: root, env: dienstEnv, stdio: "inherit" }));
}

const next = spawn("next", ["dev", "--port", "3106", "--hostname", "127.0.0.1"], {
  cwd: frontend,
  stdio: "inherit",
});
kinder.push(next);

function beende() {
  for (const k of kinder) if (k.exitCode === null) k.kill("SIGTERM");
}
process.on("SIGINT", beende);
process.on("SIGTERM", beende);
next.on("exit", (code) => {
  beende();
  process.exit(code ?? 0);
});

starteAboDienst().catch((err) => console.error("[dev] Abo-Dienst nicht gestartet:", err));
