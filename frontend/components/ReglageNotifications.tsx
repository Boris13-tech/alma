"use client";

import { useEffect, useState } from "react";
import {
  activerNotifications,
  desactiverNotifications,
  envoyerNotificationDeTest,
  etatNotifications,
  type EtatNotifications,
} from "@/lib/push";

const EXPLICATIONS: Record<EtatNotifications, string> = {
  non_supporte: "Ce navigateur ne gere pas les notifications. Sur iPhone, ajoute d'abord Alma a l'ecran d'accueil.",
  non_configure:
    "Les rappels sur cet appareil ne sont pas encore actives par la personne qui a installe Alma.",
  refuse: "Les notifications sont bloquees. Autorise-les dans les reglages du navigateur pour ce site.",
  inactif: "Active-les pour recevoir tes rappels a l'heure, meme quand l'application est fermee.",
  actif: "Tes rappels arrivent sur cet appareil, meme application fermee.",
};

export default function ReglageNotifications() {
  const [etat, setEtat] = useState<EtatNotifications>("inactif");
  const [charge, setCharge] = useState(true);
  const [occupe, setOccupe] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    void etatNotifications()
      .then(setEtat)
      .finally(() => setCharge(false));
  }, []);

  async function basculer() {
    setOccupe(true);
    setMessage(null);
    try {
      setEtat(etat === "actif" ? await desactiverNotifications() : await activerNotifications());
    } catch (erreur) {
      setMessage(erreur instanceof Error ? erreur.message : "L'operation n'a pas abouti.");
    } finally {
      setOccupe(false);
    }
  }

  async function tester() {
    setOccupe(true);
    try {
      setMessage(await envoyerNotificationDeTest());
    } catch (erreur) {
      setMessage(erreur instanceof Error ? erreur.message : "L'envoi de test a echoue.");
    } finally {
      setOccupe(false);
    }
  }

  const actionPossible = etat === "actif" || etat === "inactif";

  return (
    <section className="flex flex-col gap-3">
      <h2 className="font-titre text-2xl">Notifications</h2>
      <div className="flex flex-col gap-3 rounded-douce bg-white p-4 shadow-carte">
        <p>
          {charge ? "Verification en cours..." : EXPLICATIONS[etat]}
          {etat === "actif" && (
            <span className="mt-1 block text-sm text-ardoise">
              Elles ne contiennent que le texte du rappel, rien d&apos;autre.
            </span>
          )}
        </p>
        {actionPossible && (
          <button
            type="button"
            onClick={() => void basculer()}
            disabled={occupe || charge}
            className={`min-h-14 rounded-douce px-4 text-lg disabled:opacity-50 ${
              etat === "actif" ? "border-2 border-encre" : "bg-encre text-papier"
            }`}
          >
            {etat === "actif" ? "Desactiver sur cet appareil" : "Activer sur cet appareil"}
          </button>
        )}
        {etat === "actif" && (
          <button
            type="button"
            onClick={() => void tester()}
            disabled={occupe}
            className="min-h-14 rounded-douce border-2 border-sauge px-4 disabled:opacity-50"
          >
            Envoyer une notification de test
          </button>
        )}
        {message && <p aria-live="polite" className="text-sm text-ardoise">{message}</p>}
      </div>
    </section>
  );
}
