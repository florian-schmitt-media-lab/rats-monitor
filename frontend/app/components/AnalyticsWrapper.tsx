"use client";

import { Analytics } from "@vercel/analytics/react";
import { useEffect, useState } from "react";
import { OPT_OUT_STORAGE_KEY, resolveOptOut } from "@/lib/analytics/opt-out";

export function AnalyticsWrapper() {
  const [optedOut, setOptedOut] = useState<boolean | null>(null);

  useEffect(() => {
    const { optedOut: next, persist } = resolveOptOut(
      window.location.search,
      localStorage.getItem(OPT_OUT_STORAGE_KEY),
    );
    if (persist === "set") localStorage.setItem(OPT_OUT_STORAGE_KEY, "1");
    else if (persist === "clear") localStorage.removeItem(OPT_OUT_STORAGE_KEY);
    setOptedOut(next);
  }, []);

  if (optedOut === null) return null;

  const analyticsUrl = process.env.NEXT_PUBLIC_VERCEL_ANALYTICS_URL;

  const badgeStyle = {
    position: "fixed" as const,
    top: 8,
    right: 8,
    zIndex: 9999,
    background: "rgba(0,0,0,0.7)",
    color: "#fff",
    fontSize: 11,
    padding: "4px 8px",
    borderRadius: 4,
    opacity: 0.6,
    textDecoration: "none" as const,
  };

  return (
    <>
      {!optedOut && <Analytics />}
      {optedOut &&
        (analyticsUrl ? (
          <a
            href={analyticsUrl}
            target="_blank"
            rel="noopener noreferrer"
            style={badgeStyle}
          >
            no tracking
          </a>
        ) : (
          <div style={{ ...badgeStyle, pointerEvents: "none" }}>no tracking</div>
        ))}
    </>
  );
}
