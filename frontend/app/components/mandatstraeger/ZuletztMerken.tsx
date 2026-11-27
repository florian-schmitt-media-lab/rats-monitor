"use client";

// Legt ein geöffnetes Dossier vorn in „Zuletzt angesehen" (Konto, lib/
// preferences.mandZuletzt). Steht in PersonProfile und damit an allen drei
// Wegen ins Dossier: /personen?p=, /person/<id> und dem Modal aus dem
// Explorer. Rendert nichts.

import { useContext, useEffect } from "react";
import { ChromeKontext } from "@/app/components/AppChrome";

export default function ZuletztMerken({ personId }: { personId: string }) {
  const chrome = useContext(ChromeKontext);
  const profilGeladen = chrome?.profilGeladen ?? false;
  const angemeldet = !!chrome?.session;
  const merke = chrome?.merkeAngesehen;
  useEffect(() => {
    if (profilGeladen && angemeldet && merke) merke(personId);
  }, [profilGeladen, angemeldet, merke, personId]);
  return null;
}
