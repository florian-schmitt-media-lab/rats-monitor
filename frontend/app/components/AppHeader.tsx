"use client";
// analytics: Navigation und Menüs öffnen; Seitenaufrufe zählt der Tracker, das Feedback meldet FeedbackModal

// Die Kopfleiste: Marke, Bereichs-Navigation, „Was ist neu?", Feedback,
// Ansicht (Textgröße, Farbschema) und Konto. Umsetzung von
// mockups/heute-luft-varianten.html, Variante A „Ruhige Leiste" (seit 2026-09-29).
//
// Die Leiste selbst hält keinen Zustand — Anmeldung und Feedback kommen aus
// <AppChrome>, die Bereichsliste und die Aktiv-Erkennung aus lib/navigation.ts
// (dort mit Vitest geprüft). Hier steht nur, wie das aussieht.

import { useEffect, useRef } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Bell, BellRing, Flame, FolderClosed, Landmark, MessageSquare, Siren, Sparkles, Users } from "lucide-react";
import { useAppChrome } from "@/app/components/AppChrome";
import WhatsNew from "@/app/components/WhatsNew";
import AnsichtMenue from "@/app/components/AnsichtMenue";
import KontoMenue from "@/app/components/KontoMenue";
import { istAktiv, NAV_BEREICHE, type NavBereich } from "@/lib/navigation";

const ICONS = {
  flame: Flame,
  sparkles: Sparkles,
  folder: FolderClosed,
  siren: Siren,
  bell: Bell,
  "bell-ring": BellRing,
  users: Users,
} as const;

function NavIcon({ name }: { name: NavBereich["icon"] }) {
  const Icon = ICONS[name];
  return <Icon className="ic" aria-hidden="true" />;
}

export default function AppHeader() {
  const pathname = usePathname() ?? "/";
  const { session, loginConfigured, abmelden, oeffneFeedback } = useAppChrome();
  const navRef = useRef<HTMLElement>(null);

  // Fünf Reiter passen bei Handybreite nicht in die Zeile, die Leiste scrollt
  // seitlich. Der aktive Reiter rollt ins Bild, sonst stünde man auf
  // „Mandatsträger“ und sähe die Markierung nicht. `block: "nearest"`: die
  // Leiste klebt oben und ist immer im Bild, die Seite scrollt also nicht mit.
  useEffect(() => {
    const aktiv = navRef.current?.querySelector<HTMLElement>("a.on");
    aktiv?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }, [pathname]);

  return (
    <header className="app-head">
      <div className="app-head-in">
        {/* Wortmarke: Bildmarke (Lucide-Icon) und Name. */}
        <Link className="brand" href="/">
          <Landmark className="brand-logo" aria-hidden="true" />
          <span className="brand-name">Ratsmonitor</span>
        </Link>

        <nav className="nav" aria-label="Bereiche" ref={navRef}>
          {NAV_BEREICHE.map((b) =>
            b.href ? (
              <Link
                key={b.label}
                href={b.href}
                className={istAktiv(b.href, pathname) ? "on" : undefined}
                aria-current={istAktiv(b.href, pathname) ? "page" : undefined}
              >
                <NavIcon name={b.icon} />
                {b.label}
              </Link>
            ) : (
              <span key={b.label} className="nav-bald" aria-disabled="true">
                <NavIcon name={b.icon} />
                {b.label}
                <span className="nav-bald-tag">bald</span>
              </span>
            )
          )}
        </nav>

        <div className="head-right">
          <WhatsNew />
          <button
            type="button"
            className="head-btn head-btn-text"
            onClick={oeffneFeedback}
            aria-label="Feedback geben"
            title="Fehler oder Wunsch melden"
          >
            <MessageSquare className="ic" aria-hidden="true" />
            <span className="head-btn-label">Feedback</span>
          </button>
          <AnsichtMenue />
          {loginConfigured &&
            (session ? (
              <>
                <span className="head-trenner" aria-hidden="true" />
                <KontoMenue session={session} onAbmelden={abmelden} />
              </>
            ) : (
              <a className="head-btn head-btn-rahmen" href="/api/auth/google/start">
                Anmelden
              </a>
            ))}
        </div>
      </div>
    </header>
  );
}
