"use client";

import { useEffect, useRef, useState } from "react";
import { creerDictee, dicteeDisponible } from "@/lib/voix";

type Props = {
  onTexte: (texte: string) => void;
  taille?: "grand" | "petit";
  label?: string;
};

export default function BoutonParler({ onTexte, taille = "grand", label = "Parler" }: Props) {
  const [ecoute, setEcoute] = useState(false);
  const [erreur, setErreur] = useState<string | null>(null);
  const [disponible, setDisponible] = useState(true);
  const dictee = useRef<ReturnType<typeof creerDictee>>(null);

  useEffect(() => {
    setDisponible(dicteeDisponible());
  }, []);

  function basculer() {
    if (ecoute) {
      dictee.current?.stop();
      setEcoute(false);
      return;
    }
    const instance = creerDictee();
    if (!instance) {
      setErreur("La dictee n'est pas disponible dans ce navigateur. Utilise le clavier.");
      return;
    }
    dictee.current = instance;
    setErreur(null);
    instance.onresult = (event) => {
      const texte = event.results[0][0].transcript;
      if (texte) onTexte(texte);
    };
    instance.onerror = (event) => {
      setErreur(
        event.error === "not-allowed"
          ? "Le micro est bloque. Autorise-le dans les reglages du navigateur."
          : "La dictee s'est interrompue. Reessaie.",
      );
      setEcoute(false);
    };
    instance.onend = () => setEcoute(false);
    instance.start();
    setEcoute(true);
  }

  const dimension = taille === "grand" ? "h-40 w-40 text-xl" : "h-16 w-16 text-sm";

  return (
    <div className="flex flex-col items-center gap-3">
      <div className="relative">
        {ecoute && <span aria-hidden className="halo absolute inset-0 rounded-full" />}
        <button
          type="button"
          onClick={basculer}
          disabled={!disponible}
          aria-pressed={ecoute}
          aria-label={ecoute ? "Arreter la dictee" : label}
          className={`${dimension} relative rounded-full bg-encre text-papier shadow-carte transition
            enabled:hover:bg-[#164039] disabled:opacity-40 flex flex-col items-center justify-center gap-1`}
        >
          <span aria-hidden className="text-3xl">{ecoute ? "■" : "●"}</span>
          <span>{ecoute ? "J'ecoute" : label}</span>
        </button>
      </div>
      {erreur && <p className="max-w-xs text-center text-sm text-alerte">{erreur}</p>}
      {!disponible && (
        <p className="max-w-xs text-center text-sm text-ardoise">
          Ce navigateur ne gere pas la dictee. Ecris ton message, cela marche pareil.
        </p>
      )}
    </div>
  );
}
