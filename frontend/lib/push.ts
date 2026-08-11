"use client";

import { api } from "@/lib/api";

/**
 * Notifications Web Push cote navigateur.
 *
 * Le service worker est enregistre au premier chargement; l'abonnement, lui, n'est demande
 * qu'apres un geste explicite dans les Reglages. Demander l'autorisation des l'ouverture est le
 * moyen le plus sur de se la faire refuser definitivement.
 */

export type EtatNotifications =
  | "non_supporte" // navigateur sans service worker ou sans Push API
  | "non_configure" // le serveur n'a pas de cles VAPID
  | "refuse" // l'utilisatrice a bloque les notifications
  | "inactif" // possible, pas encore active
  | "actif";

type CleServeur = { enabled: boolean; public_key: string | null };

export function notificationsSupportees(): boolean {
  return (
    typeof window !== "undefined" &&
    "serviceWorker" in navigator &&
    "PushManager" in window &&
    "Notification" in window
  );
}

export async function enregistrerServiceWorker(): Promise<ServiceWorkerRegistration | null> {
  if (!notificationsSupportees()) return null;
  try {
    return await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  } catch {
    return null;
  }
}

function versTableauOctets(base64: string): Uint8Array {
  const rembourrage = "=".repeat((4 - (base64.length % 4)) % 4);
  const normalise = (base64 + rembourrage).replace(/-/g, "+").replace(/_/g, "/");
  const brut = window.atob(normalise);
  return Uint8Array.from([...brut].map((c) => c.charCodeAt(0)));
}

function nomAppareil(): string {
  const ua = navigator.userAgent;
  if (/iPhone|iPad/.test(ua)) return "iPhone ou iPad";
  if (/Android/.test(ua)) return "Telephone Android";
  if (/Mac/.test(ua)) return "Mac";
  if (/Windows/.test(ua)) return "Ordinateur Windows";
  return "Cet appareil";
}

export async function etatNotifications(): Promise<EtatNotifications> {
  if (!notificationsSupportees()) return "non_supporte";
  const cle = await api.get<CleServeur>("/push/key").catch(() => null);
  if (!cle?.enabled) return "non_configure";
  if (Notification.permission === "denied") return "refuse";
  const enregistrement = await navigator.serviceWorker.getRegistration();
  const abonnement = await enregistrement?.pushManager.getSubscription();
  return abonnement ? "actif" : "inactif";
}

export async function activerNotifications(): Promise<EtatNotifications> {
  if (!notificationsSupportees()) return "non_supporte";
  const cle = await api.get<CleServeur>("/push/key");
  if (!cle.enabled || !cle.public_key) return "non_configure";

  const permission = await Notification.requestPermission();
  if (permission !== "granted") return permission === "denied" ? "refuse" : "inactif";

  const enregistrement = (await navigator.serviceWorker.getRegistration()) ?? (await enregistrerServiceWorker());
  if (!enregistrement) return "non_supporte";
  await navigator.serviceWorker.ready;

  const abonnement =
    (await enregistrement.pushManager.getSubscription()) ??
    (await enregistrement.pushManager.subscribe({
      userVisibleOnly: true,
      applicationServerKey: versTableauOctets(cle.public_key),
    }));

  const donnees = abonnement.toJSON() as { endpoint?: string; keys?: Record<string, string> };
  await api.post("/push/subscribe", {
    endpoint: donnees.endpoint,
    p256dh: donnees.keys?.p256dh ?? "",
    auth: donnees.keys?.auth ?? "",
    appareil: nomAppareil(),
  });
  return "actif";
}

export async function desactiverNotifications(): Promise<EtatNotifications> {
  const enregistrement = await navigator.serviceWorker.getRegistration();
  const abonnement = await enregistrement?.pushManager.getSubscription();
  if (abonnement) {
    await api.post("/push/unsubscribe", { endpoint: abonnement.endpoint }).catch(() => undefined);
    await abonnement.unsubscribe();
  }
  return "inactif";
}

export async function envoyerNotificationDeTest(): Promise<string> {
  const reponse = await api.post<{ status: string; message: string }>("/push/test");
  return reponse.message;
}
