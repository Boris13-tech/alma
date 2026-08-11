"use client";

import type { EtatVocal } from "@/lib/useConversation";

type Props = {
  etat: EtatVocal;
  disponible: boolean;
  mainsLibres: boolean;
  onAppui: () => void;
  onMainsLibres?: () => void;
  taille?: "grand" | "petit";
};

const LIBELLES: Record<EtatVocal, string> = {
  repos: "Parler",
  ecoute: "J'ecoute",
  reflexion: "Je reflechis",
  parole: "Je reponds",
};

const SYMBOLES: Record<EtatVocal, string> = {
  repos: "●",
  ecoute: "■",
  reflexion: "…",
  parole: "♪",
};

export default function BoutonParler({
  etat,
  disponible,
  mainsLibres,
  onAppui,
  onMainsLibres,
  taille = "grand",
}: Props) {
  const dimension = taille === "grand" ? "h-40 w-40 text-xl" : "h-20 w-20 text-xs";
  const occupe = etat === "reflexion" || etat === "parole";

  return (
    <div className="flex flex-col items-center gap-3">
      <div className="relative">
        {etat === "ecoute" && <span aria-hidden className="halo absolute inset-0 rounded-full" />}
        <button
          type="button"
          onClick={onAppui}
          disabled={!disponible || occupe}
          aria-pressed={etat === "ecoute"}
          aria-label={etat === "ecoute" ? "Arreter d'ecouter" : "Parler a Alma"}
          className={`${dimension} relative flex flex-col items-center justify-center gap-1 rounded-full
            shadow-carte transition disabled:opacity-60
            ${etat === "ecoute" ? "bg-miel text-encre" : "bg-encre text-papier enabled:hover:bg-[#164039]"}`}
        >
          <span aria-hidden className="text-3xl">{SYMBOLES[etat]}</span>
          <span>{LIBELLES[etat]}</span>
        </button>
      </div>

      {onMainsLibres && disponible && (
        <button
          type="button"
          onClick={onMainsLibres}
          aria-pressed={mainsLibres}
          className={`min-h-12 rounded-douce px-4 text-base ${
            mainsLibres ? "bg-sauge font-bold" : "underline underline-offset-4"
          }`}
        >
          {mainsLibres ? "Conversation continue activee" : "Conversation continue"}
        </button>
      )}

      {mainsLibres && (
        <p className="max-w-xs text-center text-sm text-ardoise">
          Parle quand tu veux, je reprends l&apos;ecoute apres chaque reponse.
        </p>
      )}

      {!disponible && (
        <p className="max-w-xs text-center text-sm text-ardoise">
          Ce navigateur ne gere pas la dictee. Ecris ton message, cela marche pareil.
        </p>
      )}
    </div>
  );
}
