"use client";

/**
 * Reconnaissance et synthese vocales via l'API Web Speech du navigateur.
 * Aucun service externe n'est appele: la voix reste sur l'appareil.
 * Chrome, Edge et Safari recents supportent la dictee; Firefox non (le clavier prend le relais).
 */

type Recognition = {
  lang: string;
  continuous: boolean;
  interimResults: boolean;
  start: () => void;
  stop: () => void;
  onresult: ((event: { results: { transcript: string }[][] }) => void) | null;
  onerror: ((event: { error: string }) => void) | null;
  onend: (() => void) | null;
};

export function dicteeDisponible(): boolean {
  if (typeof window === "undefined") return false;
  const w = window as unknown as Record<string, unknown>;
  return Boolean(w.SpeechRecognition || w.webkitSpeechRecognition);
}

export function creerDictee(): Recognition | null {
  if (!dicteeDisponible()) return null;
  const w = window as unknown as Record<string, new () => Recognition>;
  const Constructeur = w.SpeechRecognition || w.webkitSpeechRecognition;
  const dictee = new Constructeur();
  dictee.lang = "fr-FR";
  dictee.continuous = false;
  dictee.interimResults = false;
  return dictee;
}

export function lire(texte: string): void {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const enonce = new SpeechSynthesisUtterance(texte);
  enonce.lang = "fr-FR";
  enonce.rate = 0.98;
  window.speechSynthesis.speak(enonce);
}

export function stopperLecture(): void {
  if (typeof window !== "undefined" && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
  }
}
