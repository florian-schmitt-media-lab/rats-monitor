// Kopieren nach: app/api/report-error/route.ts
//
// Empfängt POST-Requests vom Client mit Error-Details + Breadcrumbs + Custom-Context
// und verschickt eine ausführliche Debug-Mail via Resend.
//
// Hat ein simples In-Memory-Dedup (60s Window), damit 500 gleichzeitige User
// nicht 500 Mails auslösen.

import { NextRequest, NextResponse } from 'next/server';
import { Resend } from 'resend';
import { renderErrorEmail, type ErrorReportPayload } from '@/lib/error-reporting/email-template';

const FROM_EMAIL = process.env.ERROR_REPORT_FROM || 'errors@example.org';
const TO_EMAIL = process.env.ERROR_REPORT_TO || 'absender@example.org';
const APP_NAME = process.env.NEXT_PUBLIC_APP_NAME || 'Ratsmonitor Explorer';

// Dedup-Cache: key = `${message}::${url}`, value = { count, firstSeen, lastSeen }
// In Serverless-Umgebungen gilt der Cache nur pro Instanz — das ist OK,
// weil Resend-Quota pro Account zählt und ein paar Duplikate zwischen Instanzen
// akzeptabel sind.
const dedupCache = new Map<string, { count: number; firstSeen: number; lastSeen: number }>();
const DEDUP_WINDOW_MS = 60_000;

// Globaler Notbremsen-Schutz gegen Cost-Amplification: Diese Route ist
// zwangsläufig öffentlich (Client-Error-Boundaries posten ohne Auth), und das
// Per-Message-Dedup oben lässt sich durch Variieren der Message umgehen. Ein
// Angreifer könnte so beliebig viele Resend-Mails (= Kosten + Inbox-Flut)
// auslösen. Deshalb zusätzlich ein hartes globales Limit über ALLE Keys:
// max. N gesendete Mails pro rollendem Fenster, darüber still verworfen.
// (Pro Serverless-Instanz — reicht, weil mehr Instanzen = mehr legit Traffic,
// und die Resend-Quota ohnehin accountweit greift.)
const MAX_MAILS_PER_WINDOW = 20;
const RATE_WINDOW_MS = 10 * 60_000; // 10 Minuten
const sentTimestamps: number[] = [];

// Obergrenzen für die (unauthentifizierte) Eingabe, damit weder die Mail noch
// die Verarbeitung durch riesige Payloads aufgebläht werden kann.
const MAX_BODY_BYTES = 64 * 1024; // 64 KB
const MAX_MESSAGE_LEN = 2_000;
const MAX_BREADCRUMBS = 50;

function globalRateOk(): boolean {
  const now = Date.now();
  while (sentTimestamps.length && now - sentTimestamps[0] > RATE_WINDOW_MS) {
    sentTimestamps.shift();
  }
  if (sentTimestamps.length >= MAX_MAILS_PER_WINDOW) return false;
  sentTimestamps.push(now);
  return true;
}

function shouldSend(key: string): { send: boolean; duplicateCount: number } {
  const now = Date.now();
  const existing = dedupCache.get(key);

  // Cache aufräumen (alle Einträge älter als Window entfernen)
  for (const [k, v] of dedupCache.entries()) {
    if (now - v.lastSeen > DEDUP_WINDOW_MS) dedupCache.delete(k);
  }

  if (!existing) {
    dedupCache.set(key, { count: 1, firstSeen: now, lastSeen: now });
    return { send: true, duplicateCount: 0 };
  }

  existing.count += 1;
  existing.lastSeen = now;
  // Nur die erste Mail senden, dann 60s lang schlucken
  return { send: false, duplicateCount: existing.count };
}

export async function POST(request: NextRequest) {
  try {
    // Body-Größe begrenzen (öffentlicher Endpoint) — große Payloads früh abweisen.
    const raw = await request.text();
    if (raw.length > MAX_BODY_BYTES) {
      return NextResponse.json({ ok: false, reason: 'payload-too-large' }, { status: 413 });
    }

    let payload: ErrorReportPayload;
    try {
      payload = JSON.parse(raw) as ErrorReportPayload;
    } catch {
      return NextResponse.json({ ok: false, reason: 'invalid-json' }, { status: 400 });
    }

    if (!payload?.error?.message || typeof payload.error.message !== 'string') {
      return NextResponse.json({ ok: false, reason: 'invalid-payload' }, { status: 400 });
    }

    // Eingabe kappen, damit Mail-Größe + Dedup-Key beschränkt bleiben.
    payload.error.message = payload.error.message.slice(0, MAX_MESSAGE_LEN);
    if (Array.isArray(payload.breadcrumbs) && payload.breadcrumbs.length > MAX_BREADCRUMBS) {
      payload.breadcrumbs = payload.breadcrumbs.slice(-MAX_BREADCRUMBS);
    }

    const apiKey = process.env.RESEND_API_KEY;
    if (!apiKey) {
      console.error('[error-reporting] RESEND_API_KEY not set — skipping mail');
      return NextResponse.json({ ok: false, reason: 'not-configured' }, { status: 200 });
    }

    const dedupKey = `${payload.error.message}::${payload.url ?? ''}`;
    const { send, duplicateCount } = shouldSend(dedupKey);
    if (!send) {
      return NextResponse.json({ ok: true, deduplicated: true, duplicateCount });
    }

    // Harte globale Notbremse gegen Spam/Cost-Amplification über variierende Messages.
    if (!globalRateOk()) {
      console.warn('[error-reporting] global rate limit hit — dropping report');
      return NextResponse.json({ ok: true, rateLimited: true });
    }

    const resend = new Resend(apiKey);
    const { subject, html, text } = renderErrorEmail(payload, { appName: APP_NAME });

    const { error } = await resend.emails.send({
      from: FROM_EMAIL,
      to: TO_EMAIL,
      subject,
      html,
      text,
    });

    if (error) {
      console.error('[error-reporting] Resend failed:', error);
      return NextResponse.json({ ok: false, reason: 'send-failed' }, { status: 200 });
    }

    return NextResponse.json({ ok: true });
  } catch (err) {
    // Ironisch — der Error-Reporter selbst crasht. Nur in Server-Logs, nicht an Client.
    console.error('[error-reporting] route handler crashed:', err);
    return NextResponse.json({ ok: false, reason: 'handler-error' }, { status: 200 });
  }
}

// Für Server-Code, der direkt senden will (z.B. aus Server Actions),
// ohne über den HTTP-Endpoint zu gehen:
export async function sendErrorEmail(payload: ErrorReportPayload) {
  const apiKey = process.env.RESEND_API_KEY;
  if (!apiKey) return { ok: false, reason: 'not-configured' as const };

  const resend = new Resend(apiKey);
  const { subject, html, text } = renderErrorEmail(payload, { appName: APP_NAME });

  const { error } = await resend.emails.send({
    from: FROM_EMAIL,
    to: TO_EMAIL,
    subject,
    html,
    text,
  });

  return error ? { ok: false, reason: 'send-failed' as const, error } : { ok: true as const };
}
