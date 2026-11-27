// Sammelt den (fehlerfrei ableitbaren) Browser-/Umgebungs-Debug-Kontext, den
// sowohl das Error-Reporting (lib/error-reporting/reporter.ts) als auch das
// Redakteur-Feedback (app/components/FeedbackModal.tsx) an ihre Debug-Mail
// hängen. Ein Ort statt zwei divergierender Kopien.

export type ClientDebugContext = {
  environment: string;
  userAgent: string;
  viewport: { width: number; height: number };
  screen: { width: number; height: number };
  locale: string;
  timezone: string;
  connection?: string;
  build: { commitSha?: string; deployUrl?: string };
};

// Netzqualität als lesbarer String (effectiveType + downlink + rtt), soweit die
// (nicht überall verfügbare) Network Information API etwas liefert.
export function getConnectionInfo(): string | undefined {
  const conn = (
    navigator as unknown as {
      connection?: { effectiveType?: string; downlink?: number; rtt?: number };
    }
  ).connection;
  if (!conn) return undefined;
  const parts: string[] = [];
  if (conn.effectiveType) parts.push(conn.effectiveType);
  if (conn.downlink !== undefined) parts.push(`${conn.downlink} Mbps`);
  if (conn.rtt !== undefined) parts.push(`rtt=${conn.rtt}ms`);
  return parts.join(", ") || undefined;
}

export function getClientDebugContext(): ClientDebugContext {
  return {
    environment:
      process.env.NEXT_PUBLIC_VERCEL_ENV ||
      (process.env.NODE_ENV as string) ||
      "development",
    userAgent: navigator.userAgent,
    viewport: { width: window.innerWidth, height: window.innerHeight },
    screen: { width: window.screen.width, height: window.screen.height },
    locale: navigator.language,
    timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
    connection: getConnectionInfo(),
    build: {
      commitSha:
        process.env.NEXT_PUBLIC_VERCEL_GIT_COMMIT_SHA ||
        process.env.NEXT_PUBLIC_COMMIT_SHA,
      deployUrl: process.env.NEXT_PUBLIC_VERCEL_URL
        ? `https://${process.env.NEXT_PUBLIC_VERCEL_URL}`
        : undefined,
    },
  };
}
