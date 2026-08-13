"use client";

import type { EtatVocal } from "@/lib/useConversation";

type Props = {
  etat: EtatVocal;
  disponible: boolean;
  mainsLibres: boolean;
  onAppui: () => void;
  onInterrompre?: () => void;
  onMainsLibres?: () => void;
  taille?: "grand" | "petit";
};

type Apparence = { libelle: string; symbole: string; couleur: string; annonce: string };

/** Un etat, une couleur, une phrase. La personne doit savoir en un coup d'oeil ou on en est. */
const APPARENCES: Record<EtatVocal, Apparence> = {
  repos: {
    libelle: "Parler",
    symbole: "●",
    couleur: "bg-encre text-papier enabled:hover:bg-[#164039]",
    annonce: "Alma est prete.",
  },
  ecoute: {
    libelle: "J'ecoute",
    symbole: "■",
    couleur: "bg-miel text-encre",
    annonce: "Alma ecoute.",
  },
  reflexion: {
    libelle: "Je reflechis",
    symbole: "…",
    couleur: "bg-ardoise text-papier",
    annonce: "Alma reflechit.",
  },
  parole: {
    libelle: "Je reponds",
    symbole: "♪",
    couleur: "bg-encre text-papier",
    annonce: "Alma repond.",
  },
  attente_confirmation: {
    libelle: "Ton accord",
    symbole: "!",
    couleur: "bg-miel text-encre",
    annonce: "Alma attend ton accord.",
  },
  erreur: {
    libelle: "Reessayer",
    symbole: "↻",
    couleur: "bg-alerte text-papier",
    annonce: "Quelque chose n'a pas marche.",
  },
};

export default function BoutonParler({
  etat,
  disponible,
  mainsLibres,
  onAppui,
  onInterrompre,
  onMainsLibres,
  taille = "grand",
}: Props) {
  const dimension = taille === "grand" ? "h-40 w-40 text-xl" : "h-20 w-20 text-xs";
  const apparence = APPARENCES[etat];
  const bloque = etat === "reflexion" || etat === "attente_confirmation";

  return (
    <div className="flex flex-col items-center gap-3">
      <p className="sr-only" aria-live="polite">
        {apparence.annonce}
      </p>

      <div className="relative">
        {etat === "ecoute" && <span aria-hidden className="halo absolute inset-0 rounded-full" />}
        <button
          type="button"
          onClick={onAppui}
          disabled={!disponible || bloque}
          aria-pressed={etat === "ecoute"}
          aria-label={etat === "ecoute" ? "Arreter d'ecouter" : "Parler a Alma"}
          className={`${dimension} ${apparence.couleur} relative flex flex-col items-center justify-center
            gap-1 rounded-full shadow-carte transition disabled:opacity-60`}
        >
          <span aria-hidden className="text-3xl">{apparence.symbole}</span>
          <span>{apparence.libelle}</span>
        </button>
      </div>

      {etat === "parole" && onInterrompre && (
        <button
          type="button"
          onClick={onInterrompre}
          className="min-h-12 rounded-douce border-2 border-encre px-4 text-base"
        >
          Arrete de parler
        </button>
      )}

      {etat === "attente_confirmation" && (
        <p className="max-w-xs text-center text-base text-ardoise">
          Reponds oui ou non avec les boutons ci-dessous.
        </p>
      )}

      {onMainsLibres && disponible && etat !== "attente_confirmation" && (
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
