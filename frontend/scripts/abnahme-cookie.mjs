#!/usr/bin/env node
// Stellt ein signiertes `rm_user`-Cookie für die Browser-Abnahme aus (Rezept:
// docs/zugang-und-login.md, „Abnahme im Browser"). Liest USER_SESSION_SECRET
// aus .env.local
// und gibt NUR das Token aus, nie das Secret.
//
//   node scripts/abnahme-cookie.mjs [email]   (Default: abnahme-claude@redaktion.example)
//
// Produktion nimmt dasselbe Secret, das Token gilt also auch auf der
// Live-Domain. Deshalb nur Test-Identitäten (`abnahme-…@`), nie die Adresse
// eines echten Menschen. Auf der Allowlist (lib/auth-allowlist.ts) kommt man
// damit rein, `abnahme-x@example.com` prüft die Abweisung.
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const email = process.argv[2] || "abnahme-claude@redaktion.example";
if (!/^abnahme-[^@]*@[^@]+$/.test(email)) {
  console.error("Nur Test-Identitäten: die Adresse muss mit abnahme- beginnen");
  process.exit(1);
}

const envPfad = fileURLToPath(new URL("../.env.local", import.meta.url));
const zeile = readFileSync(envPfad, "utf8")
  .split("\n")
  .find((l) => l.startsWith("USER_SESSION_SECRET="));
if (!zeile) {
  console.error("USER_SESSION_SECRET fehlt in .env.local");
  process.exit(1);
}
const secret = zeile.slice("USER_SESSION_SECRET=".length).trim().replace(/^["']|["']$/g, "");
// Dasselbe Format wie lib/user-session-core.ts signSession.
const payload = Buffer.from(
  JSON.stringify({ email, name: "Abnahme", iat: Date.now() }),
).toString("base64url");
process.stdout.write(`${payload}.${createHmac("sha256", secret).update(payload).digest("base64url")}`);
