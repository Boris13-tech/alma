"use client";

import type { EtatVocal } from "@/lib/useConversation";

/**
 * Retour visuel pendant la dictee. Voir ses mots s'ecrire au fur et a mesure evite la question
 * qui tue l'usage vocal: est-ce qu'elle m'entend ?
 */
export default function TranscriptionEnCours({
  etat,
  texte,
}: {
  etat: EtatVocal;
  texte: string;
}) {
  if (etat === "repos" || etat === "erreur") return null;
  const attentes: Partial<Record<EtatVocal, string>> = {
    ecoute: "Je t'ecoute...",
    reflexion: "Un instant...",
    attente_confirmation: "J'attends ton accord.",
  };
  const contenu = texte || attentes[etat] || "";
  if (!contenu) return null;

  return (
    <p
      aria-live="polite"
      className={`rounded-douce border-2 border-dashed border-sauge p-4 text-lg ${
        texte ? "text-encre" : "text-ardoise"
      }`}
    >
      {contenu}
    </p>
  );
}
