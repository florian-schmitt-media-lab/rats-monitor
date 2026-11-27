"use client";

import { useRouter } from "next/navigation";
import Popover from "./Popover";

// Client-Overlay für das Intercepting-Modal: Backdrop/Escape/Schließen laufen
// über die geteilte Popover-Komponente (Backdrop + Scroll-Lock + Portal);
// einziger Unterschied ist das Schließen per router.back() (Modal zu, kein
// Kontextverlust im Explorer).
export function PersonModal({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  return (
    <Popover
      className="person-modal"
      ariaLabel="Personenprofil"
      onClose={() => router.back()}
    >
      {children}
    </Popover>
  );
}
