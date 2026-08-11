"use client";

import { useState } from "react";
import { api, type ActionEnAttente } from "@/lib/api";

type Props = {
  action: ActionEnAttente;
  onResolu: (message: string) => void;
};

export default function CarteConfirmation({ action, onResolu }: Props) {
  const [enCours, setEnCours] = useState(false);

  async function repondre(accepte: boolean) {
    setEnCours(true);
    try {
      const chemin = `/chat/pending/${action.id}/${accepte ? "confirm" : "reject"}`;
      const reponse = await api.post<{ status: string; message: string }>(chemin);
      onResolu(reponse.message);
    } catch (erreur) {
      onResolu(erreur instanceof Error ? erreur.message : "L'action n'a pas abouti.");
    } finally {
      setEnCours(false);
    }
  }

  return (
    <div className="rounded-douce border-2 border-miel bg-white p-4 shadow-carte">
      <p className="text-sm uppercase tracking-wide text-ardoise">Ton accord est necessaire</p>
      <p className="mt-1 text-lg">Je vais {action.summary}.</p>
      <div className="mt-4 flex gap-3">
        <button
          type="button"
          onClick={() => repondre(true)}
          disabled={enCours}
          className="min-h-14 flex-1 rounded-douce bg-encre px-4 text-papier disabled:opacity-50"
        >
          Oui, fais-le
        </button>
        <button
          type="button"
          onClick={() => repondre(false)}
          disabled={enCours}
          className="min-h-14 flex-1 rounded-douce border-2 border-encre px-4 disabled:opacity-50"
        >
          Non, annule
        </button>
      </div>
    </div>
  );
}
