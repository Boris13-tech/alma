"use client";

import { useEffect } from "react";
import { enregistrerServiceWorker } from "@/lib/push";

/**
 * Enregistre le service worker au chargement. Cela suffit a rendre l'application installable
 * et a preparer la reception des notifications. L'autorisation, elle, n'est jamais demandee ici:
 * elle vient d'un geste explicite dans les Reglages.
 */
export default function EnregistrementServiceWorker() {
  useEffect(() => {
    void enregistrerServiceWorker();
  }, []);
  return null;
}
